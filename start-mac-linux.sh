#!/usr/bin/env bash
# Data Analyser - one-click start for macOS / Linux (full app with your own files).
# Needs Python 3.11+ and Node.js 18+.
set -e
cd "$(dirname "$0")"
command -v python3 >/dev/null || { echo "Install Python 3.11+ from https://www.python.org/downloads/"; exit 1; }
command -v npm >/dev/null || { echo "Install Node.js from https://nodejs.org/"; exit 1; }

if [ ! -d backend/.venv ]; then
  echo "[1/3] Installing Python packages (first run only)..."
  python3 -m venv backend/.venv
  backend/.venv/bin/pip install --upgrade pip
  backend/.venv/bin/pip install -r backend/requirements.txt
fi
if [ ! -f frontend/dist/index.html ]; then
  echo "[2/3] Building the web interface (first run only)..."
  (cd frontend && npm ci && npm run build)
fi
echo "[3/3] Starting Data Analyser at http://localhost:8000  (Ctrl+C to stop)"
( sleep 3; (command -v open >/dev/null && open http://localhost:8000) || (command -v xdg-open >/dev/null && xdg-open http://localhost:8000) || true ) &
cd backend
DA_DEV_EXPOSE_RESET_LINK=true exec .venv/bin/python -m uvicorn app.main:app --port 8000
