"""Pydantic data models for the YouTube Downloader API."""

from __future__ import annotations

import re
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator

# ---------------------------------------------------------------------------
# URL handling
# ---------------------------------------------------------------------------

_YOUTUBE_URL = re.compile(
    r"^(https?://)?"
    r"(((www|m|music)\.)?youtube\.com/"
    r"(watch\?|shorts/|live/|embed/|playlist\?|@|channel/|c/|user/)"
    r"|youtu\.be/)\S+$",
    re.IGNORECASE,
)
_CHANNEL_URL = re.compile(
    r"^(https?://((www|m)\.)?youtube\.com/(@[^/?#]+|(channel|c|user)/[^/?#]+))"
    r"(/(featured/?)?)?([?#].*)?$",
    re.IGNORECASE,
)


def normalize_youtube_url(url: str) -> str:
    """Validate a YouTube URL and return it with a scheme."""
    url = url.strip()
    if not _YOUTUBE_URL.match(url):
        raise ValueError("Invalid YouTube URL")
    if not url.lower().startswith(("http://", "https://")):
        url = f"https://{url}"
    # A bare channel link lists its tabs, so go straight to the videos.
    channel = _CHANNEL_URL.match(url)
    return f"{channel.group(1)}/videos" if channel else url


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class FormatType(str, Enum):
    VIDEO_AUDIO = "Video + Audio"
    VIDEO_ONLY = "Video Only"
    AUDIO_ONLY = "Audio Only"


class DownloadAction(str, Enum):
    SELECTED = "selected"
    BEST = "best"
    BEST_MP4 = "best_mp4"
    AUDIO_ONLY = "audio_only"
    MERGE = "merge"


class DownloadStatus(str, Enum):
    QUEUED = "queued"
    DOWNLOADING = "downloading"
    PROCESSING = "processing"
    COMPLETE = "complete"
    ERROR = "error"
    CANCELLED = "cancelled"


ACTIVE_STATUSES = {
    DownloadStatus.QUEUED,
    DownloadStatus.DOWNLOADING,
    DownloadStatus.PROCESSING,
}

# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

_LANG = r"^[A-Za-z0-9_-]{1,40}$"
_TIME = r"^\d{1,3}(:\d{1,2}){0,2}$"


class VideoInfoRequest(BaseModel):
    url: str = Field(..., description="YouTube URL, or ytsearchN:query")

    @field_validator("url")
    @classmethod
    def validate_url(cls, v: str) -> str:
        if re.match(r"^ytsearch\d*:.*\S", v.strip()):
            return v.strip()
        return normalize_youtube_url(v)


class DownloadRequest(BaseModel):
    url: str
    action: DownloadAction = DownloadAction.SELECTED
    format_id: Optional[str] = Field(None, pattern=r"^[A-Za-z0-9_.-]+$")
    start_time: Optional[str] = Field(None, pattern=_TIME)
    end_time: Optional[str] = Field(None, pattern=_TIME)
    subtitle_lang: Optional[str] = Field(None, pattern=_LANG)
    subtitle_auto: bool = False
    audio_lang: Optional[str] = Field(None, pattern=_LANG)
    max_height: Optional[int] = Field(None, ge=144, le=4320)
    compatible: bool = False
    remove_sponsors: bool = False
    title: Optional[str] = None
    thumbnail: Optional[str] = None

    @field_validator("url")
    @classmethod
    def validate_url(cls, v: str) -> str:
        return normalize_youtube_url(v)


class FileRequest(BaseModel):
    path: str


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------

class FormatInfo(BaseModel):
    format_id: str
    resolution: str = "N/A"
    container: str = "N/A"
    filesize: Optional[int] = None
    filesize_approx: Optional[int] = None
    vcodec: str = "none"
    acodec: str = "none"
    fps: Optional[float] = None
    type_label: FormatType = FormatType.VIDEO_AUDIO
    tbr: Optional[float] = None
    abr: Optional[float] = None
    vbr: Optional[float] = None
    width: Optional[int] = None
    height: Optional[int] = None


class VideoInfoResponse(BaseModel):
    id: Optional[str] = None
    title: str
    thumbnail: str
    duration: int = 0
    duration_string: str = "0:00"
    channel: str = "Unknown"
    view_count: Optional[int] = None
    upload_date: Optional[str] = None
    subtitles: list[str] = []
    auto_subtitles: list[str] = []
    audio_langs: list[str] = []
    formats: list[FormatInfo] = []
    url: Optional[str] = None  # To track the URL in playlists


class PlaylistResponse(BaseModel):
    title: str
    entries: list[VideoInfoResponse] = []
    extractor: Optional[str] = None
    id: Optional[str] = None


class SizeEstimate(BaseModel):
    """Expected result of a download, worked out without downloading it."""
    size: Optional[int] = None
    needed: Optional[int] = None  # Includes temporary files
    free: int
    enough_space: bool = True
    height: Optional[int] = None
    vcodec: Optional[str] = None


class Job(BaseModel):
    """One entry in the download queue."""
    id: str
    request: DownloadRequest
    status: DownloadStatus = DownloadStatus.QUEUED
    percentage: float = 0.0
    speed: str = ""
    eta: str = ""
    message: str = "Waiting…"
    filepath: str = ""
    created: float = 0.0

    def public(self) -> dict[str, Any]:
        data = self.model_dump(mode="json", exclude={"request"})
        data.update(
            title=self.request.title or self.request.url,
            thumbnail=self.request.thumbnail or "",
            url=self.request.url,
            action=self.request.action.value,
        )
        return data


class ErrorResponse(BaseModel):
    error: str
    error_type: str = "unknown"


class HistoryItem(BaseModel):
    title: str
    url: str
    thumbnail: str
    filepath: str
    download_date: str
