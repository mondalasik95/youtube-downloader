@echo off
rem Starts the app on Windows. Runs the setup first if needed.
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe call setup.bat
if not exist .venv\Scripts\python.exe exit /b 1
.venv\Scripts\python.exe main.py
if errorlevel 1 pause
