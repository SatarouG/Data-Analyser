"""Entry point for the desktop build. Starts the API on 127.0.0.1 only, on a free port,
and prints the port so the Electron shell can open it. All data goes to DA_DATA_DIR,
which the shell points at the user's own OS app-data folder."""
import os, socket, sys
from pathlib import Path

if getattr(sys, "frozen", False):  # PyInstaller bundle: frontend is bundled next to the exe
    os.environ.setdefault("DA_FRONTEND_DIST", str(Path(sys._MEIPASS) / "frontend_dist"))
os.environ.setdefault("MPLBACKEND", "Agg")

import uvicorn  # noqa: E402


def free_port() -> int:
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


if __name__ == "__main__":
    port = int(os.environ.get("DA_PORT") or free_port())
    os.environ["DA_APP_URL"] = f"http://127.0.0.1:{port}"
    print(f"DA_READY port={port}", flush=True)
    from app.main import app
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
