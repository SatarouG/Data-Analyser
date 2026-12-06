// Electron shell: starts the local Python engine, opens it in a window.
// All uploaded data and the account database live in this user's own app-data folder
// (Windows: %APPDATA%/Data Analyser/data, macOS: ~/Library/Application Support/Data Analyser/data).
const { app, BrowserWindow, dialog, shell, Menu } = require("electron");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const http = require("http");

let child = null, win = null;
const dataDir = path.join(app.getPath("userData"), "data");

function backendCommand() {
  const exe = process.platform === "win32" ? "data-analyser-backend.exe" : "data-analyser-backend";
  const packaged = path.join(process.resourcesPath || "", "backend-bin", exe);
  if (app.isPackaged && fs.existsSync(packaged)) return { cmd: packaged, args: [], cwd: path.dirname(packaged) };
  // development: run from source with the project's virtualenv / system python
  const root = path.resolve(__dirname, "..", "backend");
  const venvPy = process.platform === "win32" ? path.join(root, ".venv", "Scripts", "python.exe") : path.join(root, ".venv", "bin", "python");
  return { cmd: fs.existsSync(venvPy) ? venvPy : "python3", args: ["desktop_entry.py"], cwd: root };
}

function startBackend() {
  return new Promise((resolve, reject) => {
    fs.mkdirSync(dataDir, { recursive: true });
    const b = backendCommand();
    child = spawn(b.cmd, b.args, {
      cwd: b.cwd,
      env: { ...process.env, DA_DATA_DIR: dataDir, DA_COOKIE_SECURE: "false", DA_DEV_EXPOSE_RESET_LINK: "false" },
      stdio: ["ignore", "pipe", "pipe"],
    });
    let port = null, log = "";
    child.stdout.on("data", (d) => { const m = /DA_READY port=(\d+)/.exec(String(d)); if (m && !port) { port = +m[1]; waitHealthy(port).then(() => resolve(port), reject); } });
    child.stderr.on("data", (d) => { log += String(d); });
    child.on("error", (e) => reject(new Error("Could not start the analysis engine: " + e.message)));
    child.on("exit", (c) => { if (!port) reject(new Error("Analysis engine exited (" + c + ").\n" + log.slice(-1500))); });
  });
}

function waitHealthy(port, tries = 120) {
  return new Promise((resolve, reject) => {
    const t = () => http.get({ host: "127.0.0.1", port, path: "/api/health" }, (r) => { r.resume(); r.statusCode === 200 ? resolve() : retry(); }).on("error", retry);
    const retry = () => (--tries <= 0 ? reject(new Error("Engine did not start in time.")) : setTimeout(t, 500));
    t();
  });
}

async function createWindow() {
  Menu.setApplicationMenu(null);
  win = new BrowserWindow({ width: 1600, height: 900, minWidth: 1000, minHeight: 650, backgroundColor: "#060d1c", title: "Data Analyser", autoHideMenuBar: true, webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true } });
  win.loadURL("data:text/html,<body style='background:%23060d1c;color:%238c98b0;font:16px sans-serif;display:grid;place-items:center;height:100vh'>Starting Data Analyser…</body>");
  try {
    const port = await startBackend();
    const origin = `http://127.0.0.1:${port}`;
    win.webContents.setWindowOpenHandler(({ url }) => { shell.openExternal(url); return { action: "deny" }; });
    win.webContents.on("will-navigate", (e, url) => { if (!url.startsWith(origin)) { e.preventDefault(); shell.openExternal(url); } });
    win.loadURL(origin);
  } catch (e) { dialog.showErrorBox("Data Analyser", String(e.message || e)); app.quit(); }
}

if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on("second-instance", () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
  app.whenReady().then(createWindow);
  app.on("window-all-closed", () => app.quit());
  app.on("quit", () => { if (child) child.kill(); });
}
