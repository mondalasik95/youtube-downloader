"""Download queue — runs downloads in the background and survives restarts."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from yt_dlp.utils import DownloadCancelled

import downloader
from models import ACTIVE_STATUSES, DownloadRequest, DownloadStatus, Job

logger = logging.getLogger(__name__)

MAX_FINISHED = 50  # Finished downloads to keep in the list


class JobManager:
    """Thread-safe download queue.

    Worker threads are daemons so that a long FFmpeg step can't keep the app
    from closing. Whatever was unfinished resumes at the next start.
    """

    def __init__(
        self,
        state_file: Path,
        workers: int = 2,
        on_complete: Callable[[Job], None] | None = None,
    ) -> None:
        self._state_file = state_file
        self._workers = max(1, workers)
        self._on_complete = on_complete
        self._jobs: dict[str, Job] = {}  # Oldest first
        self._running: set[str] = set()
        self._cancelled: set[str] = set()
        self._changed = threading.Condition(threading.RLock())
        self._stopping = False
        self._version = 0

    # -- Lifecycle ----------------------------------------------------------

    def start(self) -> None:
        with self._changed:
            self._load()
            downloader.remove_orphaned_partials(set(self._jobs))
        for number in range(self._workers):
            threading.Thread(target=self._work, name=f"download-{number}", daemon=True).start()

    def stop(self) -> None:
        with self._changed:
            self._stopping = True
            self._save()
            self._changed.notify_all()

    @property
    def stopping(self) -> bool:
        return self._stopping

    def _load(self) -> None:
        try:
            saved = json.loads(self._state_file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError):
            logger.exception("Could not read %s", self._state_file)
            return
        for item in saved:
            try:
                job = Job.model_validate(item)
            except ValueError:
                logger.warning("Skipping an unreadable entry in %s", self._state_file)
                continue
            if job.status in ACTIVE_STATUSES:
                job = job.model_copy(update={
                    "status": DownloadStatus.QUEUED,
                    "speed": "", "eta": "", "message": "Resuming…",
                })
            self._jobs[job.id] = job

    def _save(self) -> None:
        """Write the queue to disk. Call with the lock held."""
        data = [job.model_dump(mode="json") for job in self._jobs.values()]
        temp = self._state_file.with_suffix(".tmp")
        try:
            temp.write_text(json.dumps(data), encoding="utf-8")
            os.replace(temp, self._state_file)
        except OSError:
            logger.exception("Could not save the download queue")

    def _touch(self, save: bool = True) -> None:
        self._version += 1
        if save:
            self._save()
        self._changed.notify_all()

    # -- Public operations --------------------------------------------------

    def snapshot(self) -> tuple[int, list[dict[str, Any]]]:
        """Return a version number and all jobs, newest first."""
        with self._changed:
            return self._version, [job.public() for job in reversed(self._jobs.values())]

    def add(self, request: DownloadRequest) -> Job:
        with self._changed:
            job = Job(id=uuid.uuid4().hex[:12], request=request, created=time.time())
            self._jobs[job.id] = job
            finished = [j.id for j in self._jobs.values() if j.status not in ACTIVE_STATUSES]
            for job_id in finished[:-MAX_FINISHED]:
                self._forget(job_id)
            self._touch()
            return job

    def cancel(self, job_id: str) -> None:
        with self._changed:
            job = self._jobs[job_id]
            if job.status not in ACTIVE_STATUSES:
                return
            if job_id in self._running:
                self._cancelled.add(job_id)
                job.message = "Cancelling…"
                self._touch(save=False)
            else:
                self._finish_cancel(job)

    def cancel_all(self) -> None:
        with self._changed:
            for job_id in list(self._jobs):
                self.cancel(job_id)

    def retry(self, job_id: str) -> None:
        with self._changed:
            job = self._jobs[job_id]
            if job.status not in (DownloadStatus.ERROR, DownloadStatus.CANCELLED):
                return
            job.status = DownloadStatus.QUEUED
            job.percentage = 0.0
            job.message = "Waiting…"
            self._touch()

    def remove(self, job_id: str) -> None:
        """Remove a finished job from the list. The downloaded file is kept."""
        with self._changed:
            if self._jobs[job_id].status not in ACTIVE_STATUSES:
                self._forget(job_id)
                self._touch()

    def clear_finished(self) -> None:
        with self._changed:
            for job in list(self._jobs.values()):
                if job.status not in ACTIVE_STATUSES:
                    self._forget(job.id)
            self._touch()

    # -- Worker -------------------------------------------------------------

    def _forget(self, job_id: str) -> None:
        self._jobs.pop(job_id, None)
        downloader.remove_partial(job_id)

    def _finish_cancel(self, job: Job) -> None:
        downloader.remove_partial(job.id)
        self._cancelled.discard(job.id)
        job.status = DownloadStatus.CANCELLED
        job.speed = job.eta = ""
        job.message = "Cancelled"
        self._touch()

    def _next(self) -> Job | None:
        """Wait for a queued job. Returns None when the app is closing."""
        with self._changed:
            while not self._stopping:
                for job in self._jobs.values():
                    if job.status == DownloadStatus.QUEUED and job.id not in self._running:
                        self._running.add(job.id)
                        job.status = DownloadStatus.DOWNLOADING
                        job.message = "Starting…"
                        self._touch()
                        return job
                self._changed.wait()
            return None

    def _work(self) -> None:
        while (job := self._next()) is not None:
            self._run(job)

    def _run(self, job: Job) -> None:
        def on_progress(update: dict[str, Any]) -> None:
            with self._changed:
                if self._stopping or job.id in self._cancelled:
                    raise DownloadCancelled()
                job.status = DownloadStatus(update.pop("status"))
                for key, value in update.items():
                    setattr(job, key, value)
                self._touch(save=False)

        filepath, error = "", None
        try:
            filepath = downloader.download(job.request, job.id, on_progress)
        except DownloadCancelled:
            pass
        except Exception as exc:  # A failed download must not end the worker
            error = downloader.friendly_error(exc)[1]
            logger.warning("Download %s failed: %s", job.id, exc)

        with self._changed:
            self._running.discard(job.id)
            if filepath:
                self._cancelled.discard(job.id)
                downloader.remove_partial(job.id)
                job.status = DownloadStatus.COMPLETE
                job.percentage = 100.0
                job.filepath = filepath
                job.message = "Complete"
            elif job.id in self._cancelled:
                self._finish_cancel(job)
                return
            elif self._stopping:
                return  # Still saved as unfinished, so it resumes next time
            else:
                job.status = DownloadStatus.ERROR
                job.message = error or "Download failed"
            job.speed = job.eta = ""
            self._touch()

        if filepath and self._on_complete:
            try:
                self._on_complete(job)
            except Exception:
                logger.exception("Could not record a finished download")
