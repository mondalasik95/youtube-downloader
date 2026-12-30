@echo off
setlocal
cd /d "%~dp0"
echo ==========================================
echo      YouTube Downloader - Windows Setup
echo ==========================================
echo.

echo [1/4] Checking Python...
rem "python" can be a Microsoft Store shortcut or an old version, so test each one.
set "PY="
for %%P in ("py -3" "python" "python3") do (
    if not defined PY (
        %%~P -c "import sys; sys.exit(sys.version_info < (3, 12))" >nul 2>&1 && set "PY=%%~P"
    )
)
rem The Store shortcut can hide a Python that is installed, so look in its folders too.
if not defined PY (
    for /d %%D in ("%LOCALAPPDATA%\Python\bin" "%LOCALAPPDATA%\Programs\Python\Python3*" "%ProgramFiles%\Python3*") do (
        if not defined PY if exist "%%~D\python.exe" (
            "%%~D\python.exe" -c "import sys; sys.exit(sys.version_info < (3, 12))" >nul 2>&1 && set PY="%%~D\python.exe"
        )
    )
)
if not defined PY (
    echo   [X] Python 3.12 or newer not found.
    echo       Install it with: winget install Python.Python.3.13
    echo       Then open a new window and run this script again.
    goto :failed
)
%PY% -c "import platform; print('  [+] Python', platform.python_version(), 'found.')"

echo.
echo [2/4] Checking FFmpeg and a JavaScript runtime...
where ffmpeg >nul 2>&1
if errorlevel 1 (
    echo   [X] FFmpeg not found.
    echo       Install it with: winget install Gyan.FFmpeg
    echo       Then open a new window and run this script again.
    goto :failed
)
echo   [+] FFmpeg found.
set "JS="
for %%J in (node deno bun qjs) do where %%J >nul 2>&1 && set "JS=%%J"
if defined JS (
    echo   [+] %JS% found.
) else (
    echo   [!] No JavaScript runtime found, so some formats may be missing.
    echo       Install one with: winget install OpenJS.NodeJS.LTS
)

echo.
echo [3/4] Installing Python packages...
if not exist .venv\Scripts\python.exe %PY% -m venv .venv
if not exist .venv\Scripts\python.exe goto :failed
.venv\Scripts\python.exe -m pip install --quiet --upgrade pip
.venv\Scripts\python.exe -m pip install --quiet --upgrade -r requirements.txt
if errorlevel 1 (
    echo   [X] Could not install the packages.
    goto :failed
)
echo   [+] All packages installed.

echo.
echo [4/4] Checking yt-dlp...
.venv\Scripts\python.exe -c "import yt_dlp; print('  [+] yt-dlp', yt_dlp.version.__version__, 'found.')"
if errorlevel 1 goto :failed

echo.
echo ==========================================
echo  Setup complete!
echo ==========================================
echo To start the app, double-click start.bat
echo Then open your browser to: http://localhost:8000
echo.
if not defined NO_PAUSE pause
exit /b 0

:failed
echo.
echo Setup did not finish.
if not defined NO_PAUSE pause
exit /b 1
