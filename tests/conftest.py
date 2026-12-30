import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import downloader  # noqa: E402


@pytest.fixture(autouse=True)
def download_dir(tmp_path, monkeypatch):
    """Never touch the real download folder."""
    folder = tmp_path / "downloads"
    folder.mkdir()
    monkeypatch.setattr(downloader, "DOWNLOAD_DIR", folder.resolve())
    return folder.resolve()
