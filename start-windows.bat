@echo off
REM Data Analyser - one-click start for Windows (full app with your own files).
REM Needs Python 3.11+ and Node.js 18+ installed (python.org, nodejs.org).
cd /d "%~dp0"

where python >nul 2>nul || (echo Python is not installed. Get it from https://www.python.org/downloads/ & pause & exit /b 1)
where npm >nul 2>nul || (echo Node.js is not installed. Get it from https://nodejs.org/ & pause & exit /b 1)

if not exist backend\.venv (
  echo [1/3] Installing Python packages - first run only, takes a few minutes...
  python -m venv backend\.venv || (pause & exit /b 1)
  backend\.venv\Scripts\python -m pip install --upgrade pip
  backend\.venv\Scripts\pip install -r backend\requirements.txt || (pause & exit /b 1)
)

if not exist frontend\dist\index.html (
  echo [2/3] Building the web interface - first run only...
  pushd frontend
  call npm ci || (popd & pause & exit /b 1)
  call npm run build || (popd & pause & exit /b 1)
  popd
)

echo [3/3] Starting Data Analyser at http://localhost:8000  (close this window to stop)
set DA_DEV_EXPOSE_RESET_LINK=true
start "" http://localhost:8000
cd backend
.venv\Scripts\python -m uvicorn app.main:app --port 8000
pause
