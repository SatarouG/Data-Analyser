import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { I } from "../components/Icons";
import { api, fmtBytes } from "../api";
import { useAuth, useData } from "../state";
import { PasswordInput, StrengthMeter, strong } from "./Auth";
import { PageHead } from "./shared";
import { RANGES } from "../components/Layout";

export default function Settings() {
  const { user, setUser, logout } = useAuth();
  const d = useData();
  const nav = useNavigate();
  const [name, setName] = useState(user?.full_name || "");
  const [cfg, setCfg] = useState<any>(null);
  const [pw, setPw] = useState({ cur: "", n: "", n2: "" });
  const [pwMsg, setPwMsg] = useState<{ ok: boolean; m: string } | null>(null);
  const [del, setDel] = useState("");
  useEffect(() => { api("/api/config").then(setCfg).catch(() => null); }, []);
  if (!user) return null;
  const save = async (patch: any, msg = "Saved.") => {
    try { const r = await api("/api/auth/me", { method: "PATCH", body: patch }); setUser(r.user); d.toast(msg); }
    catch (e: any) { d.toast(e.message, "bad"); }
  };
  const changePw = async (e: React.FormEvent) => {
    e.preventDefault(); setPwMsg(null);
    if (!strong(pw.n)) return setPwMsg({ ok: false, m: "New password does not meet the requirements." });
    if (pw.n !== pw.n2) return setPwMsg({ ok: false, m: "Passwords do not match." });
    try { const r = await api("/api/auth/change-password", { body: { current_password: pw.cur, new_password: pw.n } }); setPwMsg({ ok: true, m: r.message }); setPw({ cur: "", n: "", n2: "" }); }
    catch (e: any) { setPwMsg({ ok: false, m: e.message }); }
  };
  return (
    <div className="page">
      <PageHead title="Settings" icon={<I.gear style={{ width: 24, height: 24, color: "var(--blue)" }} />} />
      <div className="grid2">
        <div className="stack">
          <div className="card">
            <h3><I.user /> Profile & account</h3>
            <div className="stack" style={{ gap: 10 }}>
              <label className="field">Full name<div className="row"><input className="input" style={{ flex: 1 }} value={name} onChange={(e) => setName(e.target.value)} maxLength={100} />
                <button className="btn primary" disabled={!name.trim() || name === user.full_name} onClick={() => save({ full_name: name })}>Save</button></div></label>
              <div className="field">Email<div className="input" style={{ display: "flex", alignItems: "center", opacity: .8 }}>{user.email}</div></div>
              <div className="muted small">Member since {new Date(user.created_at).toLocaleDateString()}</div>
              <div className="row"><button className="btn" onClick={async () => { await logout(); nav("/login", { replace: true }); }}><I.logout /> Sign out</button>
                <button className="btn" onClick={async () => { await api("/api/auth/logout?all=1", { method: "POST" }); await logout(); nav("/login", { replace: true }); }}>Sign out of all devices</button></div>
            </div>
          </div>
          <div className="card">
            <h3><I.lock /> Change password</h3>
            <form className="stack" style={{ gap: 10 }} onSubmit={changePw}>
              {pwMsg && <div className={`alert ${pwMsg.ok ? "s" : "e"}`}>{pwMsg.m}</div>}
              <label className="field">Current password<PasswordInput value={pw.cur} onChange={(v) => setPw({ ...pw, cur: v })} autoComplete="current-password" /></label>
              <label className="field">New password<PasswordInput value={pw.n} onChange={(v) => setPw({ ...pw, n: v })} autoComplete="new-password" /><StrengthMeter pw={pw.n} /></label>
              <label className="field">Confirm new password<PasswordInput value={pw.n2} onChange={(v) => setPw({ ...pw, n2: v })} autoComplete="new-password" /></label>
              <div><button className="btn primary" disabled={!pw.cur || !pw.n}>Update password</button></div>
            </form>
          </div>
        </div>
        <div className="stack">
          <div className="card">
            <h3><I.db /> Dataset preferences</h3>
            <label className="field">Default date range when opening a dataset
              <select className="input" value={user.preferences?.default_range || "all"} onChange={(e) => save({ preferences: { ...user.preferences, default_range: e.target.value } })}>
                {RANGES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
            <div className="mt small muted">Your datasets ({d.datasets.length}) — files are retained for {cfg?.dataset_ttl_days ?? 7} days, then deleted automatically.</div>
            <div className="scroll mt" style={{ maxHeight: 220 }}><table className="t"><tbody>{d.datasets.map((x) => (
              <tr key={x.id}><td>{x.name}<div className="muted small">{fmtBytes(x.size_bytes)} · {x.sheets.length} sheet(s) · {new Date(x.created_at).toLocaleString()}</div></td>
                <td className="n"><button className="btn danger" onClick={() => d.removeDataset(x.id).then(() => d.toast("Dataset deleted."))}><I.trash /> Delete</button></td></tr>
            ))}</tbody></table></div>
            <div className="mt small muted">Theme: dark (the dashboard is designed for a dark enterprise theme).</div>
          </div>
          <div className="card">
            <h3><I.shield /> Data privacy</h3>
            <ul className="small" style={{ paddingLeft: 18, lineHeight: 1.6, margin: 0 }}>
              <li>Uploaded files are sent to <b>this application's server</b> and processed by its Python analytics engine (they are not processed only in your browser).</li>
              <li>Each dataset is stored in a folder private to your account; other users cannot list or access it.</li>
              <li>Statistics, forecasts, anomaly detection and models are computed on the server — no external AI service is used for calculations.</li>
              <li>Deleting a dataset or your account removes the stored file and cached results.</li>
            </ul>
            <div className="mt card" style={{ background: "rgba(8,15,31,.5)", padding: 12 }}>
              <label className="check" style={{ alignItems: "flex-start" }}>
                <input type="checkbox" checked={user.ai_consent} disabled={!cfg?.llm_available} onChange={(e) => save({ ai_consent: e.target.checked }, e.target.checked ? "External AI phrasing enabled." : "External AI phrasing disabled.")} />
                <span>Allow the AI Data Assistant to send <b>aggregated results</b> (column names, summary statistics and computed answers — never the raw file) to the Anthropic API to phrase answers in natural language.
                  <div className="muted small" style={{ marginTop: 4 }}>{cfg?.llm_available ? "Off by default. When off, answers are produced entirely by the built-in engine." : "Not configured on this server (no ANTHROPIC_API_KEY); the assistant uses the built-in engine only."}</div></span>
              </label>
            </div>
          </div>
          <div className="card">
            <h3 style={{ color: "#fca5a5" }}><I.trash /> Delete account</h3>
            <p className="small muted">Permanently deletes your account, all datasets and results. Enter your password to confirm.</p>
            <div className="row"><div style={{ flex: 1 }}><PasswordInput value={del} onChange={setDel} placeholder="Password" autoComplete="current-password" /></div>
              <button className="btn danger" disabled={!del} onClick={async () => {
                if (!confirm("Delete your account and all data permanently?")) return;
                try { await api("/api/auth/delete-account", { body: { password: del } }); setUser(null); nav("/login", { replace: true }); } catch (e: any) { d.toast(e.message, "bad"); }
              }}>Delete account</button></div>
          </div>
        </div>
      </div>
    </div>
  );
}
