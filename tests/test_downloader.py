"""Request handling and yt-dlp options. Nothing here uses the network."""

import errno
from collections import namedtuple

import pytest
import yt_dlp

import downloader
from models import DownloadRequest, VideoInfoRequest, normalize_youtube_url

URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"


def request(**kwargs):
    return DownloadRequest(url=URL, **kwargs)


ALL_ACTIONS = [
    {"action": "selected", "format_id": "140"},
    {"action": "merge", "format_id": "137"},
    {"action": "best"},
    {"action": "best_mp4"},
    {"action": "audio_only"},
]


@pytest.mark.parametrize("url, expected", [
    ("youtu.be/abc", "https://youtu.be/abc"),
    ("https://m.youtube.com/watch?v=abc", "https://m.youtube.com/watch?v=abc"),
    ("https://www.youtube.com/watch?list=PL1&v=abc", "https://www.youtube.com/watch?list=PL1&v=abc"),
    ("https://www.youtube.com/@Blender", "https://www.youtube.com/@Blender/videos"),
    ("https://www.youtube.com/@Blender/featured", "https://www.youtube.com/@Blender/videos"),
    ("youtube.com/channel/UC123?si=x", "https://youtube.com/channel/UC123/videos"),
    ("https://www.youtube.com/@Blender/shorts", "https://www.youtube.com/@Blender/shorts"),
])
def test_accepts_youtube_urls(url, expected):
    assert normalize_youtube_url(url) == expected


@pytest.mark.parametrize("url", [
    "", "hello", "https://example.com/watch?v=abc", "file:///etc/passwd",
    "https://example.com/?u=youtube.com/watch?v=abc", "https://youtube.com.evil.com/watch?v=a",
])
def test_rejects_other_urls(url):
    with pytest.raises(ValueError):
        DownloadRequest(url=url)


def test_search_is_only_for_info():
    assert VideoInfoRequest(url="ytsearch20:cats").url == "ytsearch20:cats"
    with pytest.raises(ValueError):
        DownloadRequest(url="ytsearch20:cats")


@pytest.mark.parametrize("action", ALL_ACTIONS)
@pytest.mark.parametrize("extra", [
    {},
    {"subtitle_lang": "en", "subtitle_auto": True, "audio_lang": "en"},
    {"start_time": "00:00:02", "end_time": "00:00:06"},
    {"max_height": 720, "compatible": True, "remove_sponsors": True},
])
def test_every_action_works_with_every_option(action, extra):
    """"Download Selected" once crashed because it didn't accept every option."""
    opts = downloader.build_ydl_opts(request(**action, **extra), "job")
    with yt_dlp.YoutubeDL(opts) as ydl:  # Also checks the post-processor settings
        ydl.build_format_selector(opts["format"])


def test_different_downloads_get_different_names():
    variants = [
        {"action": "best_mp4"},
        {"action": "audio_only"},
        {"action": "best_mp4", "start_time": "2", "end_time": "6"},
        {"action": "best_mp4", "start_time": "2", "end_time": "7"},
        {"action": "best_mp4", "subtitle_lang": "en"},
        {"action": "best_mp4", "subtitle_lang": "en", "subtitle_auto": True},
        {"action": "best_mp4", "remove_sponsors": True},
    ]
    names = {downloader.build_ydl_opts(request(**v), "job")["outtmpl"] for v in variants}
    assert len(names) == len(variants)


def test_clip_validation():
    assert downloader._clip_range(request(start_time="1:02:03")) == (3723, None)
    with pytest.raises(ValueError):
        downloader._clip_range(request(start_time="10", end_time="5"))


def test_sponsors_are_not_removed_from_clips():
    keys = lambda req: [p["key"] for p in downloader.build_ydl_opts(req, "job")["postprocessors"]]
    assert "SponsorBlock" in keys(request(action="best", remove_sponsors=True))
    assert "SponsorBlock" not in keys(request(action="best", remove_sponsors=True, end_time="5"))


def fmt(format_id, **kwargs):
    return {"format_id": format_id, "url": "https://example.com/x", "protocol": "https", **kwargs}


VIDEO = {
    "id": "jNQXAC9IVRw", "title": "Test", "duration": 100, "extractor": "youtube",
    "extractor_key": "Youtube", "webpage_url": URL,
    "formats": [
        fmt("140", ext="m4a", vcodec="none", acodec="mp4a.40.2", filesize=1_000_000, abr=128),
        fmt("251", ext="webm", vcodec="none", acodec="opus", filesize=1_200_000, abr=130),
        fmt("137", ext="mp4", vcodec="avc1.640028", acodec="none", filesize=10_000_000, height=1080, width=1920),
        fmt("401", ext="mp4", vcodec="av01.0.12M.08", acodec="none", filesize=50_000_000, height=2160, width=3840),
    ],
}


@pytest.fixture
def cached_video():
    downloader._remember_info(URL, VIDEO)
    yield
    downloader._info_cache.clear()


def test_size_estimates(cached_video):
    best = downloader.estimate_size(request(action="best"))
    assert (best.height, best.size) == (2160, 51_200_000)

    compatible = downloader.estimate_size(request(action="best", compatible=True))
    assert (compatible.height, compatible.size) == (1080, 11_000_000)
    assert compatible.vcodec.startswith("avc1")

    limited = downloader.estimate_size(request(action="best_mp4", max_height=1080))
    assert limited.height == 1080

    clip = downloader.estimate_size(request(action="best", start_time="0", end_time="50"))
    assert clip.size == 25_600_000

    assert downloader.estimate_size(request(action="audio_only")).size == 4_000_000


def test_warns_when_disk_is_nearly_full(cached_video, monkeypatch):
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(downloader.shutil, "disk_usage", lambda _: usage(0, 0, 60_000_000))
    assert not downloader.estimate_size(request(action="best")).enough_space  # Needs room to merge
    assert downloader.estimate_size(request(action="best", compatible=True)).enough_space


def test_estimate_without_cached_video():
    result = downloader.estimate_size(request(action="best"))
    assert result.size is None and result.enough_space


@pytest.mark.parametrize("error, kind", [
    (Exception("ERROR: [youtube] abc: Private video. Sign in"), "private"),
    (Exception("ERROR: Unable to download video subtitles for 'en': HTTP Error 429"), "rate_limited"),
    (Exception("Unable to communicate with SponsorBlock API: timed out"), "sponsorblock"),
    (OSError(errno.ENOSPC, "x"), "disk_full"),
    (Exception("ERROR: [youtube] abc: This video is unavailable"), "unavailable"),
])
def test_friendly_errors(error, kind):
    assert downloader.friendly_error(error)[0] == kind


def test_subtitles_put_the_original_language_first():
    info = downloader._build_video_info({
        "subtitles": {"en": [], "live_chat": []},
        "automatic_captions": {"af": [], "hi-orig": [], "hi": []},
    })
    assert info.subtitles == ["en"]
    assert info.auto_subtitles[0] == "hi-orig"
