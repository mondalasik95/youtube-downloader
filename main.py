"""FastAPI application — YouTube Downloader local server."""

from __future__ import annotations

import asyncio
import importlib.metadata
import json
import logging
import os
import subprocess
import sys
import threading
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any, AsyncGenerator
from urllib.parse import urlsplit

import uvicorn
import yt_dlp
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sse_starlette.sse import EventSourceResponse

import downloader
import platform_utils
from jobs import JobManager
from models import DownloadRequest, FileRequest, HistoryItem, Job, VideoInfoRequest

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
HISTORY_DIR = BASE_DIR / "history"
QUEUE_FILE = BASE_DIR / "queue.json"

YTDLP_MAX_AGE_DAYS = 60

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
)
logger = logging.getLogger("youtube-downloader")

# ---------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------

_history_lock = threading.Lock()


def _load_history_file(path: Path) -> list[dict[str, Any]]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _save_history(job: Job) -> None:
    now = datetime.now()
    item = HistoryItem(
        title=job.request.title or "Unknown Title",
        url=job.request.url,
        thumbnail=job.request.thumbnail or "",
        filepath=job.filepath,
        download_date=now.strftime("%Y-%m-%d %H:%M:%S"),
    )
    with _history_lock:
        HISTORY_DIR.mkdir(exist_ok=True)
        path = HISTORY_DIR / f"{now:%Y-%m-%d}.json"
        # Downloading the same file again moves it to the top
        items = [h for h in _load_history_file(path) if h.get("filepath") != item.filepath]
        items.insert(0, item.model_dump())
        path.write_text(json.dumps(items), encoding="utf-8")


def _read_history() -> list[dict[str, Any]]:
    grouped = []
    for path in sorted(HISTORY_DIR.glob("*.json"), reverse=True):  # Newest first
        items = _load_history_file(path)
        for item in items:
            item["exists"] = _find_download(item.get("filepath", "")) is not None
        if items:
            grouped.append({"date": path.stem, "items": items})
    return grouped


def _find_download(path: str) -> Path | None:
    """Return a downloaded file, or None if it's missing or outside our folder."""
    if not path:
        return None
    try:
        resolved = Path(path).resolve()
        if resolved.is_relative_to(downloader.DOWNLOAD_DIR.resolve()) and resolved.is_file():
            return resolved
    except (OSError, ValueError):
        pass
    return None


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

def _worker_count() -> int:
    try:
        return int(os.environ.get("MAX_DOWNLOADS", "2"))
    except ValueError:
        return 2


manager = JobManager(QUEUE_FILE, workers=_worker_count(), on_complete=_save_history)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    manager.start()
    yield
    manager.stop()


app = FastAPI(title="YouTube Downloader", version="2.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.middleware("http")
async def block_other_websites(request: Request, call_next: Any) -> Any:
    """Stop other websites open in the browser from controlling this app."""
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD") and origin:
        if urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": {"error": "Request blocked"}}, status_code=403)
    return await call_next(request)


def _is_local(request: Request) -> bool:
    host = request.client.host if request.client else ""
    return host in ("127.0.0.1", "::1", "::ffff:127.0.0.1", "testclient")


def require_local(request: Request) -> None:
    """Only the computer running the app may open files or install updates."""
    if not _is_local(request):
        raise HTTPException(403, {"error": "Only available on the computer running the app."})


@app.exception_handler(KeyError)
async def job_not_found(request: Request, exc: KeyError) -> JSONResponse:
    return JSONResponse({"detail": {"error": "Download not found"}}, status_code=404)


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html", media_type="text/html")


# ---------------------------------------------------------------------------
# System
# ---------------------------------------------------------------------------

def _ytdlp_age_days() -> int:
    try:
        year, month, day = map(int, yt_dlp.version.__version__.split(".")[:3])
        return (date.today() - date(year, month, day)).days
    except ValueError:
        return 0


@app.get("/api/check-deps")
def check_deps(request: Request) -> dict[str, Any]:
    return {
        "ffmpeg": downloader.check_ffmpeg(),
        "js_runtime": downloader.check_js_runtime(),
        "ffmpeg_hint": platform_utils.FFMPEG_HINT,
        "js_hint": platform_utils.JS_HINT,
        "file_manager": platform_utils.FILE_MANAGER,
        "is_local": _is_local(request),
        "ytdlp_version": yt_dlp.version.__version__,
        "ytdlp_outdated": _ytdlp_age_days() > YTDLP_MAX_AGE_DAYS,
        "download_dir": str(downloader.DOWNLOAD_DIR),
    }


_update_lock = threading.Lock()


@app.post("/api/ytdlp/update", dependencies=[Depends(require_local)])
def update_ytdlp() -> dict[str, Any]:
    """Install the latest yt-dlp. It takes effect after a restart."""
    if sys.prefix == sys.base_prefix:
        raise HTTPException(400, {"error": "Run the setup script first, so that updates stay inside this project."})
    if not _update_lock.acquire(blocking=False):
        raise HTTPException(409, {"error": "An update is already running."})
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--upgrade",
             "--disable-pip-version-check", "yt-dlp[default]"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(504, {"error": "The update took too long. Check your internet connection."})
    finally:
        _update_lock.release()
    if result.returncode != 0:
        logger.error("yt-dlp update failed:\n%s", result.stderr)
        raise HTTPException(500, {"error": "The update failed. See the terminal window for details."})

    installed = importlib.metadata.version("yt-dlp")

    def as_numbers(version: str) -> list[str]:  # 2026.08.19 and 2026.8.19 are the same
        return [part.lstrip("0") for part in version.split(".")]

    return {
        "version": installed,
        "restart_needed": as_numbers(installed) != as_numbers(yt_dlp.version.__version__),
    }


# ---------------------------------------------------------------------------
# Video information
# ---------------------------------------------------------------------------

@app.post("/api/info")
def video_info(req: VideoInfoRequest) -> dict[str, Any]:
    """Fetch metadata for a video, playlist, channel or search."""
    try:
        return downloader.fetch_video_info(req.url).model_dump()
    except ValueError as exc:
        error_type, _, message = str(exc).rpartition("::")
        raise HTTPException(400, {"error": message, "error_type": error_type or "validation"})
    except Exception as exc:
        logger.exception("Error fetching video info")
        raise HTTPException(500, {"error": str(exc), "error_type": "unknown"})


@app.post("/api/estimate")
def estimate(req: DownloadRequest) -> dict[str, Any]:
    """Estimate the size of a download and compare it with the free disk space."""
    try:
        return downloader.estimate_size(req).model_dump()
    except ValueError as exc:
        raise HTTPException(400, {"error": str(exc)})


# ---------------------------------------------------------------------------
# Downloads
# ---------------------------------------------------------------------------

@app.post("/api/download")
def start_download(req: DownloadRequest) -> dict[str, str]:
    """Add a download to the queue."""
    try:
        downloader.build_ydl_opts(req, "check")  # Reject impossible requests right away
    except ValueError as exc:
        raise HTTPException(400, {"error": str(exc)})
    return {"task_id": manager.add(req).id}


@app.get("/api/jobs")
def list_jobs() -> list[dict[str, Any]]:
    return manager.snapshot()[1]


@app.get("/api/jobs/stream")
async def stream_jobs(request: Request) -> EventSourceResponse:
    """Send the whole queue whenever it changes (Server-Sent Events)."""

    async def events() -> AsyncGenerator[dict[str, str], None]:
        last = -1
        while not manager.stopping and not await request.is_disconnected():
            version, jobs = manager.snapshot()
            if version != last:
                last = version
                yield {"data": json.dumps(jobs)}
            await asyncio.sleep(0.4)

    return EventSourceResponse(events())


@app.post("/api/jobs/clear")
def clear_jobs() -> dict[str, str]:
    manager.clear_finished()
    return {"status": "ok"}


@app.post("/api/jobs/cancel-all")
def cancel_all_jobs() -> dict[str, str]:
    manager.cancel_all()
    return {"status": "ok"}


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str) -> dict[str, str]:
    manager.cancel(job_id)
    return {"status": "ok"}


@app.post("/api/jobs/{job_id}/retry")
def retry_job(job_id: str) -> dict[str, str]:
    manager.retry(job_id)
    return {"status": "ok"}


@app.delete("/api/jobs/{job_id}")
def remove_job(job_id: str) -> dict[str, str]:
    manager.remove(job_id)
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# History and files
# ---------------------------------------------------------------------------

@app.get("/api/history")
def get_history() -> list[dict[str, Any]]:
    """Return download history grouped by date."""
    return _read_history()


def _open(req: FileRequest, action: Any) -> dict[str, str]:
    path = _find_download(req.path)
    if path is None:
        raise HTTPException(404, {"error": "The file was moved or deleted."})
    try:
        action(path)
    except (OSError, RuntimeError) as exc:
        raise HTTPException(500, {"error": f"Could not open the file: {exc}"})
    return {"status": "ok"}


@app.post("/api/files/play", dependencies=[Depends(require_local)])
def play_file(req: FileRequest) -> dict[str, str]:
    return _open(req, platform_utils.play_file)


@app.post("/api/files/reveal", dependencies=[Depends(require_local)])
def reveal_file(req: FileRequest) -> dict[str, str]:
    return _open(req, platform_utils.reveal_file)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    uvicorn.run(
        app,
        # Local only by default. Set HOST=0.0.0.0 to allow other devices on your network.
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "8000")),
        log_level="info",
        timeout_graceful_shutdown=3,
    )
