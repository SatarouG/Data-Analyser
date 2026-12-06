// Usage: node tests/ui_shot.js <sampleFile> <outPng> [path] [width] [height]
const { chromium } = require("playwright");
const path = require("path");
(async () => {
  const [file, out, route = "/", w = "1600", h = "900"] = process.argv.slice(2);
  const base = process.env.BASE || "http://localhost:8000";
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: +w, height: +h }, deviceScaleFactor: +(process.env.DSF || 1) });
  const p = await ctx.newPage();
  const errs = [];
  p.on("pageerror", (e) => errs.push(e.message));
  p.on("console", (m) => m.type() === "error" && errs.push(m.text()));
  const email = process.env.EMAIL || `ui${Date.now()}@example.com`, pw = "Str0ng!Passw0rd";
  const H = { "X-Requested-With": "DataAnalyser" };
  await p.request.post(base + "/api/auth/signup", { headers: H, data: { full_name: "Sam Kumar", email, password: pw } });
  await p.goto(base + "/login");
  await p.fill("#email", email); await p.fill("#pw", pw);
  await p.click("button.btn.primary");
  await p.waitForURL(base + "/");
  if (file) {
    await p.waitForSelector(".modal");
    await p.setInputFiles(".modal input[type=file]", path.resolve(__dirname, "../samples", file));
    await p.waitForSelector("text=Analyse data");
    await p.waitForSelector(".vtable table", { timeout: 60000 });
    await p.click("text=Analyse data");
    await p.waitForSelector(".kpi .kv", { timeout: 180000 });
    await p.waitForSelector(".modal", { state: "detached", timeout: 30000 });
  }
  if (route !== "/") { await p.click(`.nav a[href="${route}"]`); }
  await p.waitForTimeout(2500);
  if (process.env.TAB) { await p.click(`.tabs button:has-text("${process.env.TAB}")`); await p.waitForTimeout(+(process.env.WAIT || 2500)); }
  if (process.env.ASK) {
    await p.fill(".ask input", process.env.ASK); await p.click(".ask button");
    await p.waitForTimeout(4000);
  }
  await p.screenshot({ path: out, fullPage: process.env.FULL === "1" });
  if (errs.length) console.log("PAGE ERRORS:", errs.slice(0, 5));
  await b.close();
})();
