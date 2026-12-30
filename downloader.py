"""yt-dlp wrapper — metadata extraction, size estimates, and downloads."""

from __future__ import annotations

import copy
import errno
import logging
import os
import re
import shutil
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable, Optional

import yt_dlp

from models import (
    DownloadAction,
    DownloadRequest,
    FormatInfo,
    FormatType,
    PlaylistResponse,
    SizeEstimate,
    VideoInfoResponse,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DOWNLOAD_DIR = Path(
    os.environ.get("DOWNLOAD_DIR") or Path.home() / "Downloads" / "YTDownloader"
).expanduser().resolve()

# Unfinished downloads live here, one folder each, until they are complete.
PARTIAL_DIR_NAME = ".partial"

# How many of a channel's latest videos to list.
CHANNEL_LIMIT = 60

# YouTube extraction needs a JavaScript runtime. yt-dlp only enables Deno by
# default, so allow the other supported ones too; it uses whichever is installed.
JS_RUNTIMES = {"deno": "deno", "node": "node", "bun": "bun", "quickjs": "qjs"}
COMMON_YDL_OPTS: dict[str, Any] = {
    "quiet": True,
    "no_warnings": True,
    "noprogress": True,
    "color": "no_color",
    "js_runtimes": {name: {} for name in JS_RUNTIMES},
}

SPONSOR_CATEGORIES = ["sponsor", "selfpromo", "interaction"]
MP3_KBPS = 320

ANSI_ESCAPE = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")


def ensure_download_dir() -> Path:
    """Create the download directory if it doesn't exist."""
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    return DOWNLOAD_DIR


def partial_dir(job_id: str) -> Path:
    return DOWNLOAD_DIR / PARTIAL_DIR_NAME / job_id


def remove_partial(job_id: str) -> None:
    """Delete the temporary files of one download."""
    shutil.rmtree(partial_dir(job_id), ignore_errors=True)
    try:
        (DOWNLOAD_DIR / PARTIAL_DIR_NAME).rmdir()  # Only succeeds when empty
    except OSError:
        pass


def remove_orphaned_partials(keep: set[str]) -> None:
    """Delete temporary files that no longer belong to a queued download."""
    root = DOWNLOAD_DIR / PARTIAL_DIR_NAME
    if root.is_dir():
        for folder in list(root.iterdir()):
            if folder.name not in keep:
                remove_partial(folder.name)


# ---------------------------------------------------------------------------
# Dependency checks
# ---------------------------------------------------------------------------

def check_ffmpeg() -> bool:
    """Return True if FFmpeg is available on the system."""
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def check_js_runtime() -> bool:
    """Return True if a JavaScript runtime that yt-dlp can use is installed."""
    return any(shutil.which(exe) for exe in JS_RUNTIMES.values())


# ---------------------------------------------------------------------------
# Metadata extraction
# ---------------------------------------------------------------------------

def classify_format(fmt: dict[str, Any]) -> FormatType:
    """Determine whether a format is Video+Audio, Video Only, or Audio Only."""
    has_video = (fmt.get("vcodec") or "none") != "none"
    has_audio = (fmt.get("acodec") or "none") != "none"
    if has_video:
        return FormatType.VIDEO_AUDIO if has_audio else FormatType.VIDEO_ONLY
    return FormatType.AUDIO_ONLY


def _parse_resolution(fmt: dict[str, Any]) -> str:
    """Build a human-readable resolution string."""
    height, width, abr = fmt.get("height"), fmt.get("width"), fmt.get("abr")
    if height and width:
        return f"{width}x{height}"
    if height:
        return f"{height}p"
    if abr:
        return f"{int(abr)}kbps"
    return "N/A"


def _build_format_info(fmt: dict[str, Any]) -> FormatInfo:
    """Convert a raw yt-dlp format dict into a FormatInfo model."""
    plain = ("filesize", "filesize_approx", "fps", "tbr", "abr", "vbr", "width", "height")
    return FormatInfo(
        format_id=str(fmt.get("format_id", "")),
        resolution=_parse_resolution(fmt),
        container=fmt.get("ext") or "N/A",
        vcodec=fmt.get("vcodec") or "none",
        acodec=fmt.get("acodec") or "none",
        type_label=classify_format(fmt),
        **{key: fmt.get(key) for key in plain},
    )


def _format_duration(seconds: int) -> str:
    minutes, secs = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def _build_video_info(info: dict[str, Any]) -> VideoInfoResponse:
    raw_formats = info.get("formats") or []
    duration = int(info.get("duration") or 0)

    # "live_chat" is a chat replay, not a subtitle track
    subtitles = sorted(set(info.get("subtitles") or {}) - {"live_chat"})
    # The original spoken language first, then the automatic translations
    auto = sorted(
        info.get("automatic_captions") or {},
        key=lambda lang: (not lang.endswith("-orig"), lang),
    )
    audio_langs = sorted({
        f["language"] for f in raw_formats
        if f.get("language") and classify_format(f) == FormatType.AUDIO_ONLY
    })

    return VideoInfoResponse(
        id=info.get("id"),
        title=info.get("title") or "Unknown",
        thumbnail=info.get("thumbnail") or "",
        duration=duration,
        duration_string=_format_duration(duration),
        channel=info.get("channel") or info.get("uploader") or "Unknown",
        view_count=info.get("view_count"),
        upload_date=info.get("upload_date"),
        subtitles=subtitles,
        auto_subtitles=auto,
        audio_langs=audio_langs,
        formats=[_build_format_info(f) for f in raw_formats if f.get("format_id")],
        url=info.get("webpage_url") or info.get("url"),
    )


# Recently fetched videos, so that size estimates don't contact YouTube again.
_info_cache: OrderedDict[str, dict[str, Any]] = OrderedDict()
_info_lock = threading.Lock()
_INFO_CACHE_SIZE = 20


def _remember_info(url: str, info: dict[str, Any]) -> None:
    with _info_lock:
        _info_cache[url] = info
        _info_cache.move_to_end(url)
        while len(_info_cache) > _INFO_CACHE_SIZE:
            _info_cache.popitem(last=False)


def fetch_video_info(url: str) -> VideoInfoResponse | PlaylistResponse:
    """Extract metadata for a video, playlist, channel or search."""
    ydl_opts: dict[str, Any] = {
        **COMMON_YDL_OPTS,
        "skip_download": True,
        "extract_flat": "in_playlist",
    }
    if re.search(r"youtube\.com/(@|channel/|c/|user/)", url, re.IGNORECASE):
        ydl_opts["playlistend"] = CHANNEL_LIMIT

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if info is None:
                raise ValueError("Could not extract video information")
            if info.get("_type") == "playlist":
                return PlaylistResponse(
                    title=info.get("title") or "Unknown Playlist",
                    entries=[_build_video_info(e) for e in info.get("entries") or [] if e],
                    extractor=info.get("extractor"),
                    id=info.get("id"),
                )
            _remember_info(url, ydl.sanitize_info(info))
    except yt_dlp.utils.DownloadError as exc:
        error_type, message = friendly_error(exc)
        raise ValueError(f"{error_type}::{message}") from exc

    return _build_video_info(info)


# ---------------------------------------------------------------------------
# Download options
# ---------------------------------------------------------------------------

def _parse_time(value: str | None) -> int | None:
    """Convert "HH:MM:SS", "MM:SS" or "SS" to seconds."""
    if not value:
        return None
    seconds = 0
    for part in value.split(":"):
        seconds = seconds * 60 + int(part)
    return seconds


def _clip_range(req: DownloadRequest) -> tuple[int, int | None] | None:
    start, end = _parse_time(req.start_time), _parse_time(req.end_time)
    if start is None and end is None:
        return None
    if end is not None and end <= (start or 0):
        raise ValueError("The clip must end after it starts.")
    return start or 0, end


def _removes_sponsors(req: DownloadRequest) -> bool:
    # SponsorBlock times refer to the full video, so they don't fit a clip.
    # "Selected" saves a format exactly as YouTube provides it.
    return (
        req.remove_sponsors
        and req.action != DownloadAction.SELECTED
        and _clip_range(req) is None
    )


def _format_selector(req: DownloadRequest) -> str:
    lang = f"[language={req.audio_lang}]" if req.audio_lang else ""

    if req.action in (DownloadAction.SELECTED, DownloadAction.MERGE):
        if not req.format_id:
            raise ValueError("No format selected.")
        if req.action == DownloadAction.SELECTED:
            return req.format_id
        return f"{req.format_id}+bestaudio{lang}/{req.format_id}+bestaudio"

    if req.action == DownloadAction.AUDIO_ONLY:
        return f"bestaudio{lang}/bestaudio/best"

    choices = []
    if req.compatible:
        choices += [
            f"bestvideo[vcodec^=avc1]+bestaudio[acodec^=mp4a]{lang}",
            "best[vcodec^=avc1][acodec^=mp4a]",
        ]
    if req.action == DownloadAction.BEST_MP4:
        choices += [f"bestvideo[ext=mp4]+bestaudio[ext=m4a]{lang}", "best[ext=mp4]"]
    choices += [f"bestvideo+bestaudio{lang}", "bestvideo+bestaudio", "best"]
    return "/".join(choices)


def _output_name(req: DownloadRequest) -> str:
    """Name files after everything that makes them different, so that several
    downloads of one video never overwrite or get mistaken for each other."""
    kind = "mp3 " if req.action == DownloadAction.AUDIO_ONLY else "%(height&{}p |)s"
    tags = [f"[{kind}%(format_id)s]"]
    clip = _clip_range(req)
    if clip:
        tags.append(f"[clip {clip[0]}-{'end' if clip[1] is None else clip[1]}s]")
    if req.subtitle_lang and req.action != DownloadAction.AUDIO_ONLY:
        tags.append(f"[subs {req.subtitle_lang}{' auto' if req.subtitle_auto else ''}]")
    if _removes_sponsors(req):
        tags.append("[no sponsors]")
    return f"%(title).120B [%(id)s] {' '.join(tags)}.%(ext)s"


def build_ydl_opts(req: DownloadRequest, job_id: str) -> dict[str, Any]:
    """Translate a download request into yt-dlp options."""
    audio_only = req.action == DownloadAction.AUDIO_ONLY
    raw = req.action == DownloadAction.SELECTED
    subtitles = req.subtitle_lang if not audio_only else None

    opts: dict[str, Any] = {
        **COMMON_YDL_OPTS,
        "format": _format_selector(req),
        "outtmpl": _output_name(req),
        "paths": {"home": str(DOWNLOAD_DIR), "temp": str(partial_dir(job_id))},
        "noplaylist": True,
        "overwrites": True,
        "continuedl": True,
        "retries": 10,
        "fragment_retries": 10,
    }
    if req.max_height and req.action in (DownloadAction.BEST, DownloadAction.BEST_MP4):
        # Sorting (not filtering) handles vertical videos correctly and still
        # finds something when the video has no version this small.
        opts["format_sort"] = [f"res:{req.max_height}"]
    if not audio_only and not raw:
        opts["merge_output_format"] = "mp4"

    # The order matters: convert, embed subtitles, cut, then add metadata and
    # cover art. This is the order yt-dlp's own command line uses.
    post: list[dict[str, Any]] = []
    if _removes_sponsors(req):
        post.append({
            "key": "SponsorBlock",
            "categories": SPONSOR_CATEGORIES,
            "when": "after_filter",
        })
    if subtitles:
        opts["writesubtitles"] = not req.subtitle_auto
        opts["writeautomaticsub"] = req.subtitle_auto
        opts["subtitleslangs"] = [subtitles]
        post.append({"key": "FFmpegSubtitlesConvertor", "format": "srt", "when": "before_dl"})
    if audio_only:
        post.append({
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": str(MP3_KBPS),
        })
    elif not raw:
        post.append({"key": "FFmpegVideoRemuxer", "preferedformat": "mp4"})
    if subtitles:
        post.append({"key": "FFmpegEmbedSubtitle"})
    if _removes_sponsors(req):
        post.append({"key": "ModifyChapters", "remove_sponsor_segments": SPONSOR_CATEGORIES})
    post.append({"key": "FFmpegMetadata", "add_metadata": True})
    if not raw:  # WebM can't hold cover art
        opts["writethumbnail"] = True
        post.append({"key": "EmbedThumbnail", "already_have_thumbnail": False})
    opts["postprocessors"] = post

    clip = _clip_range(req)
    if clip:
        end = float("inf") if clip[1] is None else clip[1]
        opts["download_ranges"] = yt_dlp.utils.download_range_func(None, [(clip[0], end)])
        opts["force_keyframes_at_cuts"] = True
    return opts


# ---------------------------------------------------------------------------
# Size estimates
# ---------------------------------------------------------------------------

def free_space() -> int:
    return shutil.disk_usage(ensure_download_dir()).free


def estimate_size(req: DownloadRequest) -> SizeEstimate:
    """Work out how big a download will be, using already fetched metadata."""
    result = SizeEstimate(free=free_space())
    with _info_lock:
        info = copy.deepcopy(_info_cache.get(req.url))
    if info is None:
        return result

    opts = {
        key: value for key, value in build_ydl_opts(req, "estimate").items()
        if key in COMMON_YDL_OPTS or key in ("format", "format_sort", "merge_output_format")
    }
    try:
        with yt_dlp.YoutubeDL({**opts, "skip_download": True}) as ydl:
            chosen = ydl.process_ie_result(info, download=False)
    except yt_dlp.utils.YoutubeDLError as exc:
        logger.info("Could not estimate size: %s", exc)
        return result

    parts = chosen.get("requested_formats") or [chosen]
    duration = chosen.get("duration") or 0
    clip = _clip_range(req)
    length = duration
    if clip:
        length = max(0, min(clip[1] or duration, duration) - clip[0])
    share = length / duration if duration else 1

    sizes = [p.get("filesize") or p.get("filesize_approx") for p in parts]
    source = int(sum(sizes) * share) if all(sizes) else None
    if req.action == DownloadAction.AUDIO_ONLY:
        result.size = int(length * MP3_KBPS * 1000 / 8) or None
        result.needed = (result.size + source) if result.size and source else result.size
    else:
        result.size = source
        # FFmpeg writes a second copy when it merges or adds metadata
        result.needed = source * 2 if source else None
        result.height = chosen.get("height")
        result.vcodec = chosen.get("vcodec")
    if result.needed:
        result.enough_space = result.needed < result.free
    return result


# ---------------------------------------------------------------------------
# Download
# ---------------------------------------------------------------------------

ProgressCallback = Callable[[dict[str, Any]], None]

_PROCESSING_MESSAGES = {
    "Merger": "Merging video and audio…",
    "ExtractAudio": "Converting to MP3…",
    "EmbedSubtitle": "Adding subtitles…",
    "ModifyChapters": "Removing sponsor segments…",
    "SponsorBlock": "Looking up sponsor segments…",
}


def _clean(text: str | None) -> str:
    text = ANSI_ESCAPE.sub("", text or "").strip()
    return "" if text.startswith("Unknown") or text == "N/A" else text


def _progress_hook(callback: ProgressCallback) -> Callable[[dict[str, Any]], None]:
    def hook(d: dict[str, Any]) -> None:
        info = d.get("info_dict") or {}
        kind = classify_format(info)
        label = {
            FormatType.VIDEO_ONLY: "video",
            FormatType.AUDIO_ONLY: "audio",
        }.get(kind, "video")

        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            callback({
                "status": "downloading",
                "percentage": min(100.0, round(done / total * 100, 1)) if total else 0.0,
                "speed": _clean(d.get("_speed_str")),
                "eta": _clean(d.get("_eta_str")),
                "message": f"Downloading {label}…",
            })
        elif d.get("status") == "finished":
            callback({
                "status": "processing",
                "percentage": 100.0,
                "speed": "",
                "eta": "",
                "message": "Processing…",
            })

    return hook


def _postprocessor_hook(callback: ProgressCallback) -> Callable[[dict[str, Any]], None]:
    def hook(d: dict[str, Any]) -> None:
        if d.get("status") == "started":
            message = _PROCESSING_MESSAGES.get(d.get("postprocessor", ""), "Processing…")
            callback({"status": "processing", "message": message})

    return hook


def download(req: DownloadRequest, job_id: str, callback: ProgressCallback) -> str:
    """Download a video and return the path of the finished file.

    *callback* receives progress updates. It can raise
    ``yt_dlp.utils.DownloadCancelled`` to stop the download.
    """
    ensure_download_dir()
    opts = build_ydl_opts(req, job_id)
    opts["progress_hooks"] = [_progress_hook(callback)]
    opts["postprocessor_hooks"] = [_postprocessor_hook(callback)]

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(req.url, download=True)

    downloads = (info or {}).get("requested_downloads") or []
    if not downloads or not downloads[0].get("filepath"):
        raise RuntimeError("The download finished without producing a file.")
    path = Path(downloads[0]["filepath"])
    os.utime(path, (time.time(), time.time()))  # Sort by download date, not upload date
    return str(path)


# ---------------------------------------------------------------------------
# Error helpers
# ---------------------------------------------------------------------------

_ERROR_PATTERNS: list[tuple[str, str, str]] = [
    (r"no space left|not enough space|errno 28|winerror 112", "Your disk is full. Free up some space and try again.", "disk_full"),
    (r"sponsorblock", "Could not reach SponsorBlock. Try again, or turn off sponsor removal.", "sponsorblock"),
    (r"subtitles?.*429|429.*subtitles?", "YouTube is limiting subtitle downloads. Wait a while, or download without subtitles.", "rate_limited"),
    (r"\b429\b|too many requests", "YouTube is limiting your requests. Wait a while and try again.", "rate_limited"),
    (r"confirm you.?re not a bot", "YouTube is asking for a sign-in to prove you're not a bot. Wait a while and try again.", "bot_check"),
    (r"private video|video is private", "This video is private and cannot be accessed.", "private"),
    (r"age.?restrict|confirm your age", "This video is age-restricted.", "age_restricted"),
    (r"geo.?restrict|in your country", "This video is not available in your region.", "geo_restricted"),
    (r"requested format is not available", "This format is no longer available. Fetch the video again and pick another.", "format"),
    (r"copyright", "This video is blocked due to copyright.", "copyright"),
    (r"live event|premieres", "Live events cannot be downloaded until they finish.", "live"),
    (r"getaddrinfo|name resolution|nodename nor servname|network is unreachable|failed to resolve", "Could not connect. Check your internet connection.", "network"),
    (r"video (is )?unavailable|not available|been removed|does not exist", "This video is unavailable or has been removed.", "unavailable"),
    (r"ffmpeg.*not found|ffprobe.*not found", "FFmpeg is not installed.", "ffmpeg"),
]


def friendly_error(exc: BaseException) -> tuple[str, str]:
    """Return an error type and a readable message for a failed operation."""
    if isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
        return _ERROR_PATTERNS[0][2], _ERROR_PATTERNS[0][1]
    text = ANSI_ESCAPE.sub("", str(exc))
    for pattern, message, error_type in _ERROR_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            return error_type, message
    return "ytdlp_error", re.sub(r"^ERROR:\s*", "", text) or type(exc).__name__
