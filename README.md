# YouTube Downloader

A local web-based YouTube video downloader. Runs entirely on your machine — no cloud, no accounts, no tracking. Now built with advanced bypass techniques to unlock 8K (4320p) AV1 streams without requiring authentication.

## Features

- 🎬 **Download up to 8K**: Automatically bypasses YouTube's SABR streaming blocks using the latest yt-dlp heuristics to unlock 4K and 8K AV1 streams out of the box!
- 🔍 **Native YouTube Search**: Just type a query directly into the URL bar to search and browse YouTube without leaving the app!
- 🎚️ **Max Quality Limit**: Cap Best Quality, Best MP4 and playlist downloads at 8K, 4K, 1440p, 1080p, 720p or 480p to save disk space.
- 📱 **Plays Anywhere Option**: Choose H.264 video for QuickTime, phones and older TVs (up to 1080p).
- 📏 **Size Before You Download**: See the estimated size and free disk space, with a warning when space is short.
- ✂️ **Video Clipping**: Download part of a video by dragging the clip range slider.
- 📝 **Subtitle Embedding**: Add the uploader's subtitles, or YouTube's automatic ones, to your video files.
- ⏭️ **Sponsor Removal**: Optionally cut out sponsor segments using the [SponsorBlock](https://sponsor.ajay.app) community database.
- 🖼️ **Thumbnail & Metadata Magic**: Every downloaded MP4 and MP3 automatically receives the official YouTube thumbnail embedded as its Cover Art!
- 🗂️ **Download History Gallery**: Your downloads are saved chronologically by date in a sleek gallery, allowing for single-click redownloads.
- 📂 **Playlists and Channels**: Paste a playlist or channel link, then pick the videos you want. Channels list their 60 latest videos.
- 📥 **Download Queue**: Add as many videos as you like. Two download at a time, each with its own progress.
- 🔄 **Resumes After a Restart**: Close the app mid-download and it carries on next time.
- ▶️ **Play and Show Buttons**: Open finished files, or find them in Finder, File Explorer or your Linux file manager.
- ⏹ **Clean Cancel**: Cancel downloads without leaving partial files behind. During an FFmpeg step, it stops when that step ends.
- 🔀 **Automatic Audio Merging**: YouTube separates audio and video for high resolutions. This app automatically downloads the best audio and perfectly merges it with your selected high-res video using FFmpeg.
- 🎵 **Extract audio as MP3**: Single-click audio extraction.
- 📊 **Real-time Download Progress**: See live speed, ETA, and download percentages via Server-Sent Events (SSE).
- 🌙 **Premium dark-mode UI**: Sleek, glassmorphism design.

## Prerequisites

| | Windows | macOS | Ubuntu / Debian |
|---|---|---|---|
| **Python 3.12+** | `winget install Python.Python.3.13` | `brew install python` | `sudo apt install python3 python3-venv` |
| **FFmpeg** | `winget install Gyan.FFmpeg` | `brew install ffmpeg` | `sudo apt install ffmpeg` |
| **Node.js 22+** or **Deno** | `winget install OpenJS.NodeJS.LTS` | `brew install node` | [nodejs.org](https://nodejs.org/en/download) or [deno.com](https://deno.com) |

YouTube extraction needs a JavaScript runtime (Node.js or Deno). Without one, some formats may be missing. On Windows, open a new window after installing these so that they are found.

## Installation

1. Clone or download this project to your machine.
2. Open a terminal (or command prompt) inside the `youtube-downloader` folder.
3. Run the setup script for your operating system:

**macOS / Linux:**
```bash
chmod +x setup.sh
./setup.sh
```

**Windows:**
Double-click `setup.bat` or run it from the command prompt:
```cmd
setup.bat
```

The setup script will automatically install all Python dependencies (including FastAPI, uvicorn, and yt-dlp) and verify your environment.

## Usage

**macOS / Linux:**
```bash
./start.sh
```

**Windows:** double-click `start.bat`.

Open your browser to: **http://localhost:8000**

1. **Fetch or Search**: Paste a video, playlist or channel link, or type a search and click **Search / Fetch**.
2. **Set the options**: Choose the quality, clip range, subtitles and so on. The estimated size updates as you go.
3. **Download**:
   - **Download Selected:** the exact format you picked from the table.
   - **Best Quality:** the best video and audio, merged.
   - **Best MP4:** the best streams made for the MP4 container.
   - **Audio Only (MP3):** the best audio, converted to MP3.

### Settings
Set these as environment variables before starting the app:

| Variable | Default | Purpose |
|---|---|---|
| `DOWNLOAD_DIR` | `Downloads/YTDownloader` in your home folder | Where files are saved |
| `MAX_DOWNLOADS` | `2` | Downloads to run at the same time |
| `PORT` | `8000` | Port to use |
| `HOST` | `127.0.0.1` | `0.0.0.0` lets other devices on your network use the app. Anyone on that network can then start downloads. |

### Download Location
All files are saved to a folder created automatically on your machine:
```
~/Downloads/YTDownloader/
```

## Project Structure

```
youtube-downloader/
├── main.py              # FastAPI server and endpoints
├── jobs.py              # Download queue
├── downloader.py        # yt-dlp wrapper (metadata, sizes, downloads)
├── platform_utils.py    # Windows, macOS and Linux differences
├── models.py            # Pydantic data models
├── static/              # The web page
├── tests/               # Automated tests
├── setup.sh, start.sh   # macOS and Linux
└── setup.bat, start.bat # Windows
```

## Tests

The tests run without a network connection. GitHub Actions also runs them on Windows, macOS and Linux.

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

## Troubleshooting

| Issue | Solution |
|-------|----------|
| **FFmpeg not found** | Ensure FFmpeg is installed and added to your system's PATH variable. |
| **Downloads fail or formats are missing** | YouTube changes often. Click **Update yt-dlp** at the bottom of the page, then restart the app. |
| **Port 8000 in use** | Stop whatever is using it, or set the `PORT` variable, e.g. `PORT=8001 ./start.sh`. On Windows: `set PORT=8001`, then `start.bat`. |

## Acknowledgments
This project is built upon the shoulders of giants. Special thanks to:
- **[yt-dlp](https://github.com/yt-dlp/yt-dlp)** for the incredibly powerful media extraction engine.
- **[FFmpeg](https://ffmpeg.org/)** for the flawless audio and video merging capabilities.
- **[FastAPI](https://fastapi.tiangolo.com/)** for providing a lightning-fast Python web framework.

## License
This project is licensed under the MIT License. See the [LICENSE](LICENSE) file for details.

## Disclaimer
Users are responsible for complying with YouTube's Terms of Service and applicable copyright laws. This project is provided for educational and personal-use purposes only.
