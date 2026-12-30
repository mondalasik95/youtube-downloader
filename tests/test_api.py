"""HTTP endpoints and opening files on each operating system."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import downloader
import main
import platform_utils
from models import DownloadRequest, Job


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "HISTORY_DIR", tmp_path / "history")
    return TestClient(main.app)  # Not started, so nothing is downloaded


def test_page_and_assets_load_from_any_folder(client, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    assert "YT Downloader" in client.get("/").text
    assert client.get("/static/app.js").status_code == 200


def test_every_element_the_script_uses_exists():
    import re
    script = (main.STATIC_DIR / "app.js").read_text(encoding="utf-8")
    page = (main.STATIC_DIR / "index.html").read_text(encoding="utf-8")
    unused = {"close-merge-modal", "btn-confirm-merge", "merge-video-codec", "merge-audio-codec"}
    ids = set(re.findall(r"\$\('([\w-]+)'\)", script)) - unused
    assert [i for i in sorted(ids) if f'id="{i}"' not in page] == []


def test_invalid_requests(client):
    assert client.post("/api/info", json={"url": "https://example.com"}).status_code == 422
    url = "https://youtu.be/abc"
    assert client.post("/api/download", json={"url": url, "action": "selected"}).status_code == 400
    bad_clip = {"url": url, "action": "best", "start_time": "9", "end_time": "3"}
    assert client.post("/api/download", json=bad_clip).status_code == 400
    assert client.post("/api/jobs/missing/cancel").status_code == 404


def test_other_websites_are_blocked(client):
    headers = {"origin": "https://evil.example"}
    assert client.post("/api/jobs/clear", headers=headers).status_code == 403
    assert client.post("/api/jobs/clear", headers={"origin": "http://testserver"}).status_code == 200


def test_files_open_only_from_the_download_folder(client, download_dir, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(platform_utils, "play_file", opened.append)
    video, secret = download_dir / "a, b [x].mp4", tmp_path / "secret.txt"
    video.write_text("x")
    secret.write_text("x")
    play = lambda path: client.post("/api/files/play", json={"path": str(path)}).status_code
    assert play(video) == 200
    assert opened == [video]
    assert play(secret) == 404
    assert play(download_dir / ".." / "secret.txt") == 404


def test_other_devices_cannot_open_files(monkeypatch, download_dir):
    remote = TestClient(main.app, client=("192.168.1.20", 5000))
    assert remote.post("/api/files/play", json={"path": "x"}).status_code == 403
    assert remote.post("/api/ytdlp/update").status_code == 403


def test_history_keeps_each_version_of_a_video(client, download_dir):
    for name in ("video.mp4", "audio.mp3", "video.mp4"):
        (download_dir / name).write_text("x")
        main._save_history(Job(
            id="1", filepath=str(download_dir / name),
            request=DownloadRequest(url="https://youtu.be/abc", title="Tëst 日本"),
        ))
    (download_dir / "audio.mp3").unlink()
    items = client.get("/api/history").json()[0]["items"]
    assert [(Path(i["filepath"]).name, i["exists"]) for i in items] == [
        ("video.mp4", True), ("audio.mp3", False),
    ]


@pytest.mark.parametrize("system, expected", [
    ("windows", 'explorer /select,"{path}"'),
    ("mac", ["open", "-R", "{path}"]),
    ("linux", ["xdg-open", "{parent}"]),
])
def test_reveal_command(system, expected, monkeypatch, download_dir):
    commands = []
    monkeypatch.setattr(platform_utils, "IS_WINDOWS", system == "windows")
    monkeypatch.setattr(platform_utils, "IS_MAC", system == "mac")
    monkeypatch.setattr(platform_utils, "_spawn", commands.append)
    monkeypatch.setattr(platform_utils.shutil, "which", lambda name: name if name == "xdg-open" else None)
    path = download_dir / "a, b.mp4"
    platform_utils.reveal_file(path)
    fill = lambda text: text.format(path=path, parent=path.parent)
    assert commands == [fill(expected) if isinstance(expected, str) else [fill(e) for e in expected]]
