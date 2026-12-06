# Desktop build

Electron shell + the Python engine packaged with PyInstaller. The app listens on
127.0.0.1 only (never on the network) and stores everything in the user's own profile.

Installers are built by `.github/workflows/desktop.yml` (Windows, macOS, Linux).
Local dev: `cd desktop && npm install && npm start` (needs `backend/.venv` and `frontend/dist`).
