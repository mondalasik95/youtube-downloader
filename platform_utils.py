"""Everything that differs between Windows, macOS and Linux."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

if IS_WINDOWS:
    FILE_MANAGER = "File Explorer"
    FFMPEG_HINT = "winget install Gyan.FFmpeg"
    JS_HINT = "winget install OpenJS.NodeJS.LTS"
elif IS_MAC:
    FILE_MANAGER = "Finder"
    FFMPEG_HINT = "brew install ffmpeg"
    JS_HINT = "brew install node"
else:
    FILE_MANAGER = "folder"
    FFMPEG_HINT = "install the ffmpeg package, e.g. sudo apt install ffmpeg"
    JS_HINT = "install Node.js 22+ from nodejs.org or Deno from deno.com"


def _spawn(args: list[str] | str) -> None:
    """Start a desktop program without waiting for it."""
    subprocess.Popen(
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=not IS_WINDOWS,
    )


def _xdg_open(path: Path) -> None:
    if not shutil.which("xdg-open"):
        raise RuntimeError("xdg-open was not found. Install the xdg-utils package.")
    _spawn(["xdg-open", str(path)])


def play_file(path: Path) -> None:
    """Open a file in the default player."""
    if IS_WINDOWS:
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif IS_MAC:
        _spawn(["open", str(path)])
    else:
        _xdg_open(path)


def reveal_file(path: Path) -> None:
    """Show a file in the system's file manager, selected where possible."""
    if IS_WINDOWS:
        # Explorer needs the quotes around the path only, which a list of
        # arguments can't express. Windows filenames can't contain quotes.
        _spawn(f'explorer /select,"{path}"')
    elif IS_MAC:
        _spawn(["open", "-R", str(path)])
    else:
        if shutil.which("dbus-send"):
            # Commas separate array items in dbus-send, so they must be escaped.
            uri = path.as_uri().replace(",", "%2C")
            try:
                done = subprocess.run(
                    [
                        "dbus-send", "--session", "--print-reply", "--reply-timeout=3000",
                        "--dest=org.freedesktop.FileManager1",
                        "/org/freedesktop/FileManager1",
                        "org.freedesktop.FileManager1.ShowItems",
                        f"array:string:{uri}", "string:",
                    ],
                    capture_output=True,
                    timeout=5,
                )
                if done.returncode == 0:
                    return
            except (OSError, subprocess.TimeoutExpired):
                pass
        _xdg_open(path.parent)
