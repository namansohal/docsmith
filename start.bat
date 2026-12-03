@echo off
title DocSmith
cd /d "%~dp0"

where py >nul 2>nul && (set PY=py -3) || (set PY=python)

if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  %PY% -m venv .venv || (echo Python 3.10+ is required: https://www.python.org/downloads/ & pause & exit /b 1)
)

rem reinstall packages only when requirements.txt changed
fc /b requirements.txt .venv\.installed >nul 2>nul
if errorlevel 1 (
  echo Installing packages, first run takes a minute...
  ".venv\Scripts\python.exe" -m pip install --upgrade pip -q
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt -q || (echo Package install failed & pause & exit /b 1)
  copy /y requirements.txt .venv\.installed >nul
)

start "" "http://docsmith.localhost:7070"
".venv\Scripts\python.exe" -m app.main
pause
