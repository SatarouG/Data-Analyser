/* Offline demo backend.
 * Used only by the standalone build (VITE_DEMO=1). It replays responses that the real
 * Python engine produced for the bundled sample files (see tests/record_demo.py).
 * Nothing here computes or invents results. Anything that needs the server, such as
 * uploading your own file, says so plainly. */
import REC from "./recorded.json";

const R: any = REC;
const SKEY = "da.demo.user";
const now = new Date().toISOString();
let list: any[] = JSON.parse(JSON.stringify(R.list.datasets)).reverse(); // electrical sample first
let users: Record<string, any> = {};
try { users = JSON.parse(localStorage.getItem("da.demo.users") || "{}"); } catch { /* ignore */ }

export const DEMO_NOTE = "This is the offline demo. It needs the full app (Python server) to do that.";

class DemoError extends Error {
  status: number;
  constructor(status: number, m: string) { super(m); this.status = status; }
}
const fail = (status: number, m: string): never => { throw new DemoError(status, m); };

function me(): any {
  try { return JSON.parse(sessionStorage.getItem(SKEY) || "null"); } catch { return null; }
}
function setMe(u: any) {
  try { u ? sessionStorage.setItem(SKEY, JSON.stringify(u)) : sessionStorage.removeItem(SKEY); } catch { /* ignore */ }
}
function saveUsers() { try { localStorage.setItem("da.demo.users", JSON.stringify(users)); } catch { /* ignore */ } }
function mkUser(email: string, name: string) {
  return { id: "demo-user", email, full_name: name || email.split("@")[0], created_at: now, ai_consent: false, preferences: {} };
}

const done = (result: any = null) => ({ id: "demo", status: "done", stage: "Complete", progress: 1, error: null, result });

function ds(id: string) {
  const d = R.datasets[id];
  if (!d || !list.find((x) => x.id === id)) fail(404, "Dataset not found.");
  return d;
}

export async function demoApi(path: string, method: string, body: any): Promise<any> {
  await new Promise((r) => setTimeout(r, 120)); // keep UI transitions natural
  const url = new URL(path, "http://demo");
  const p = url.pathname, q = url.searchParams;

  // ---- auth (local to this browser; no real accounts in the offline demo)
  if (p === "/api/config") return R.config;
  if (p === "/api/auth/me" && method === "GET") return me() ? { user: me() } : fail(401, "Not authenticated.");
  if (p === "/api/auth/me" && method === "PATCH") {
    const u = { ...me(), ...body, preferences: body.preferences ?? me().preferences };
    setMe(u); return { user: u };
  }
  if (p === "/api/auth/signup") {
    users[body.email.toLowerCase()] = { password: body.password, name: body.full_name }; saveUsers();
    return { user: mkUser(body.email, body.full_name), message: "Account created. You can now sign in." };
  }
  if (p === "/api/auth/login") {
    const known = users[body.email.toLowerCase()];
    if (known && known.password !== body.password) fail(401, "Incorrect email or password.");
    const u = mkUser(body.email, known?.name || "");
    setMe(u); return { user: u };
  }
  if (p === "/api/auth/logout") { setMe(null); return { ok: true }; }
  if (p === "/api/auth/forgot-password") return { message: "Offline demo: no email is sent. In the full app a single-use reset link is emailed (valid 30 minutes)." };
  if (p.startsWith("/api/auth/")) fail(400, DEMO_NOTE);

  if (!me()) fail(401, "Not authenticated.");

  // ---- datasets
  if (p === "/api/datasets" && method === "GET") return { datasets: list };
  if (p === "/api/optimize") {
    for (const d of Object.values<any>(R.datasets))
      for (const sh of Object.values<any>(d.analysis)) {
        const s = sh.all?.optimization?.[0];
        if (s && JSON.stringify(s.spec) === JSON.stringify(body)) return s.solution;
      }
    fail(400, "Offline demo: the pre-computed solution is available for the suggested problem only. Editing and re-solving needs the full app (HiGHS solver on the server).");
  }
  if (p.startsWith("/api/jobs/")) return done();

  const m = /^\/api\/datasets\/([^/]+)(?:\/(.*))?$/.exec(p);
  if (!m) fail(404, "Not found.");
  const [, id, sub] = m as RegExpExecArray;
  if (!sub && method === "DELETE") { list = list.filter((x) => x.id !== id); return { ok: true }; }
  const d = ds(id);
  const sheet = (body?.sheet ?? q.get("sheet")) || d.meta.sheets[0];
  const rng = (body?.date_range ?? q.get("date_range")) || "all";
  const forSheet = d.analysis[sheet] || fail(404, "Sheet not found.");
  const an = forSheet[rng] || forSheet.all;

  switch (sub) {
    case "analyze": return done();
    case "analysis": return an;
    case "preview": {
      const pv = d.preview[sheet];
      const off = +(q.get("offset") || 0), lim = +(q.get("limit") || 100);
      return { ...pv, rows: pv.rows.slice(off, off + lim), offset: off };
    }
    case "forecast": {
      const f = d.forecast[`${sheet}|${body.metric}`];
      if (f && !body.horizon) return f;
      return fail(400, `Offline demo: forecasts are pre-computed for each measure at the default horizon only. ${body.horizon ? "A custom horizon" : "This metric"} needs the full app.`);
    }
    case "chat": {
      const key = `${sheet}|${rng}|${String(body.message).trim().toLowerCase()}`;
      const hit = d.chat[key] || d.chat[`${sheet}|all|${String(body.message).trim().toLowerCase()}`];
      if (hit) return hit;
      const qs = an.assistant.suggestions.slice(0, 4).map((s: string) => `• ${s}`).join("\n");
      return { answer: `This **offline demo** can't compute new answers, because the assistant runs on the Python engine. Here are questions it has pre-computed answers for:\n${qs}\n• Give me an executive summary\n• What anomalies were found?\n• What are the strongest correlations?\n• What do you recommend?\n\nRun the full app to ask anything about your data.`, source: "demo" };
    }
    case "ml": {
      const job = d.ml?.job;
      if (method === "GET") return d.ml;
      const tgt = job?.key?.split(":")[4];
      if (job && body.target === tgt && !body.tune && sheet === d.meta.sheets[0]) return job;
      return fail(400, `Offline demo: the model results are pre-computed for target “${tgt ?? "—"}” without tuning. Training other targets, or Optuna tuning, needs the full app.`);
    }
    default:
      if (sub?.startsWith("export")) fail(400, "Offline demo: exports (PDF, Excel, CSV) are generated by the server. Run the full app to download them.");
      return fail(404, "Not found.");
  }
}
