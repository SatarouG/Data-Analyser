const { chromium } = require("playwright");
(async () => {
  const out = process.argv[2];
  const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: 1600, height: 900 } });
  const errs = []; p.on("pageerror", (e) => errs.push(String(e))); p.on("console", (m) => m.type() === "error" && errs.push(m.text()));
  await p.goto("file://" + require("path").resolve("demo-build/index.html"));
  await p.waitForTimeout(1500); await p.screenshot({ path: out + "/demo_login.png" });
  await p.fill("#email", "me@test.com"); await p.fill("#pw", "anything");
  await p.click("form button.btn.primary");
  await p.waitForSelector(".kpi", { timeout: 20000 }); await p.waitForTimeout(2500);
  await p.screenshot({ path: out + "/demo_dash.png" });
  await p.click(".sugg button"); await p.waitForTimeout(1500);
  await p.screenshot({ path: out + "/demo_chat.png" });
  for (const r of ["analytics", "forecasting", "categories", "alerts", "reports", "trends", "settings"]) {
    await p.goto("file://" + require("path").resolve("demo-build/index.html") + "#/" + r); await p.waitForTimeout(2500);
    await p.screenshot({ path: out + `/demo_${r}.png`, fullPage: true });
  }
  console.log("errors:", JSON.stringify(errs)); await b.close();
})();
