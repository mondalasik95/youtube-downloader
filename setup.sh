#!/usr/bin/env bash
# ==========================================================================
# YouTube Downloader — Setup Script for macOS and Linux
# ==========================================================================
set -e
cd "$(dirname "$0")"

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color
BOLD='\033[1m'

echo ""
echo -e "${BOLD}╔══════════════════════════════════════════╗${NC}"
echo -e "${BOLD}║     YouTube Downloader — Setup           ║${NC}"
echo -e "${BOLD}╚══════════════════════════════════════════╝${NC}"
echo ""

# --------------------------------------------------------------------------
# 1. Python check
# --------------------------------------------------------------------------
echo -e "${BOLD}[1/4] Checking Python…${NC}"

# "python3" can be an older system version (macOS ships 3.9), so look for a
# suitable one instead of using the first match.
PYTHON=""
for candidate in python3 python3.15 python3.14 python3.13 python3.12 /opt/homebrew/bin/python3 /usr/local/bin/python3; do
    if "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 12))' &>/dev/null; then
        PYTHON="$candidate"
        break
    fi
done

if [ -z "$PYTHON" ]; then
    echo -e "  ${RED}✗${NC} Python 3.12 or newer not found. Please install it (e.g. via brew, apt, or python.org)"
    exit 1
fi
echo -e "  ${GREEN}✔${NC} $("$PYTHON" --version) found"

# --------------------------------------------------------------------------
# 2. FFmpeg check
# --------------------------------------------------------------------------
echo -e "${BOLD}[2/4] Checking FFmpeg…${NC}"

if command -v ffmpeg &>/dev/null; then
    FF_VERSION=$(ffmpeg -version 2>&1 | head -1 | awk '{print $3}')
    echo -e "  ${GREEN}✔${NC} FFmpeg $FF_VERSION found"
else
    echo -e "  ${RED}✗${NC} FFmpeg not found."
    echo -e "  Please install FFmpeg (e.g. via ${BOLD}brew install ffmpeg${NC} on macOS or ${BOLD}apt install ffmpeg${NC} on Linux)"
    exit 1
fi

# --------------------------------------------------------------------------
# 3. Install Python dependencies
# --------------------------------------------------------------------------
echo -e "${BOLD}[3/4] Installing Python dependencies…${NC}"

# Use a virtual environment: Homebrew and most Linux distributions block
# installing packages into the system Python.
if [ ! -x .venv/bin/python ] && ! "$PYTHON" -m venv .venv; then
    rm -rf .venv
    echo -e "  ${RED}✗${NC} Could not create a virtual environment."
    echo -e "  On Debian or Ubuntu, run ${BOLD}sudo apt install python3-venv${NC} and try again."
    exit 1
fi
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet --upgrade -r requirements.txt

echo -e "  ${GREEN}✔${NC} All dependencies installed"

# --------------------------------------------------------------------------
# 4. Verify yt-dlp
# --------------------------------------------------------------------------
echo -e "${BOLD}[4/4] Checking yt-dlp…${NC}"

if .venv/bin/python -c "import yt_dlp" 2>/dev/null; then
    YT_VERSION=$(.venv/bin/python -c "import yt_dlp; print(yt_dlp.version.__version__)")
    echo -e "  ${GREEN}✔${NC} yt-dlp $YT_VERSION found"
else
    echo -e "  ${RED}✗${NC} yt-dlp import failed"
    exit 1
fi

if ! command -v node &>/dev/null && ! command -v deno &>/dev/null && ! command -v bun &>/dev/null && ! command -v qjs &>/dev/null; then
    echo -e "  ${YELLOW}⚠${NC} No JavaScript runtime found. Install Node.js 22+ or Deno, or some formats may be missing."
fi

# --------------------------------------------------------------------------
# Done
# --------------------------------------------------------------------------
echo ""
echo -e "${GREEN}${BOLD}✅ Setup complete!${NC}"
echo ""
echo -e "Run the application with:"
echo -e "  ${BOLD}./start.sh${NC}"
echo ""
echo -e "Then open: ${BOLD}http://localhost:8000${NC}"
echo ""
