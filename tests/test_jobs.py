"""The download queue, with a fake downloader instead of yt-dlp."""

import json
import threading
import time

import pytest

import downloader
from jobs import JobManager
from models import DownloadRequest

REQUEST = DownloadRequest(url="https://youtu.be/abc", action="best", title="Test")


def wait_for(condition, timeout=5):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if condition():
            return
        time.sleep(0.01)
    raise AssertionError("Timed out")


class FakeDownloads:
    """Downloads that keep reporting progress until they are released."""

    def __init__(self):
        self.release = threading.Event()
        self.started = []
        self.error = None

    def __call__(self, req, job_id, callback):
        self.started.append(job_id)
        folder = downloader.partial_dir(job_id)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "video.part").write_text("x")
        while not self.release.is_set():
            callback({"status": "downloading", "percentage": 50.0})
            time.sleep(0.01)
        if self.error:
            raise self.error
        path = downloader.DOWNLOAD_DIR / f"{job_id}.mp4"
        path.write_text("video")
        return str(path)


@pytest.fixture
def fake(monkeypatch):
    fake = FakeDownloads()
    monkeypatch.setattr(downloader, "download", fake)
    yield fake
    fake.release.set()


@pytest.fixture
def make_manager(tmp_path):
    managers = []

    def make(**kwargs):
        manager = JobManager(tmp_path / "queue.json", **kwargs)
        manager.start()
        managers.append(manager)
        return manager

    yield make
    for manager in managers:
        manager.stop()


def status(manager, job):
    return next(j["status"] for j in manager.snapshot()[1] if j["id"] == job.id)


def test_completes_and_cleans_up(fake, make_manager):
    done = []
    manager = make_manager(on_complete=done.append)
    job = manager.add(REQUEST)
    fake.release.set()
    wait_for(lambda: done)
    assert status(manager, job) == "complete"
    assert not downloader.partial_dir(job.id).exists()


def test_limits_simultaneous_downloads(fake, make_manager):
    manager = make_manager(workers=2)
    jobs = [manager.add(REQUEST) for _ in range(3)]
    wait_for(lambda: len(fake.started) == 2)
    time.sleep(0.1)
    assert status(manager, jobs[2]) == "queued"
    fake.release.set()
    wait_for(lambda: status(manager, jobs[2]) == "complete")


def test_cancel_removes_partial_files(fake, make_manager):
    manager = make_manager(workers=1)
    running, waiting = manager.add(REQUEST), manager.add(REQUEST)
    wait_for(lambda: downloader.partial_dir(running.id).exists())
    manager.cancel_all()
    wait_for(lambda: status(manager, running) == "cancelled")
    assert status(manager, waiting) == "cancelled"
    assert not (downloader.DOWNLOAD_DIR / downloader.PARTIAL_DIR_NAME).exists()


def test_failed_download_can_be_retried(fake, make_manager):
    manager = make_manager()
    fake.error = RuntimeError("boom")
    fake.release.set()
    job = manager.add(REQUEST)
    wait_for(lambda: status(manager, job) == "error")
    fake.error = None
    manager.retry(job.id)
    wait_for(lambda: status(manager, job) == "complete")


def test_unfinished_downloads_resume_after_a_restart(fake, make_manager):
    first = make_manager(workers=1)
    running, waiting = first.add(REQUEST), first.add(REQUEST)
    wait_for(lambda: downloader.partial_dir(running.id).exists())
    first.stop()
    wait_for(lambda: not first._running)
    assert downloader.partial_dir(running.id).exists()  # Kept, so it can continue

    fake.release.set()
    second = make_manager(workers=1)
    wait_for(lambda: status(second, waiting) == "complete")
    assert status(second, running) == "complete"
    assert fake.started.count(running.id) == 2


def test_survives_a_damaged_queue_file(make_manager, tmp_path):
    (tmp_path / "queue.json").write_text("{not json")
    assert make_manager().snapshot()[1] == []


def test_removing_a_job_keeps_the_file(fake, make_manager, tmp_path):
    manager = make_manager()
    fake.release.set()
    job = manager.add(REQUEST)
    wait_for(lambda: status(manager, job) == "complete")
    manager.remove(job.id)
    assert manager.snapshot()[1] == []
    assert (downloader.DOWNLOAD_DIR / f"{job.id}.mp4").exists()
    assert json.loads((tmp_path / "queue.json").read_text()) == []
