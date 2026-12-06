import React, { useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { api, DEMO } from "../api";
import { I, Logo } from "../components/Icons";
import { useAuth } from "../state";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
const REQS: [string, (s: string) => boolean][] = [
  ["8+ characters", (s) => s.length >= 8], ["Uppercase letter", (s) => /[A-Z]/.test(s)], ["Lowercase letter", (s) => /[a-z]/.test(s)],
  ["Number", (s) => /\d/.test(s)], ["Symbol", (s) => /[^A-Za-z0-9]/.test(s)],
];

function Shell({ title, sub, children }: { title: string; sub: string; children: React.ReactNode }) {
  return (
    <main className="auth">
      <div className="grid-bg" />
      <div className="acard">
        <div className="brand"><Logo /><div className="brand-name"><b>Data</b><span>Analyser</span></div></div>
        <h2>{title}</h2>
        <p className="sub">{sub}</p>
        {children}
      </div>
    </main>
  );
}

export function PasswordInput({ value, onChange, placeholder, id, autoComplete }: { value: string; onChange: (v: string) => void; placeholder?: string; id?: string; autoComplete?: string }) {
  const [show, setShow] = useState(false);
  return (
    <div className="pw">
      <input id={id} className="input" type={show ? "text" : "password"} value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} autoComplete={autoComplete} maxLength={128} />
      <button type="button" onClick={() => setShow((s) => !s)} aria-label={show ? "Hide password" : "Show password"}>{show ? <I.eyeOff /> : <I.eye />}</button>
    </div>
  );
}

export function StrengthMeter({ pw }: { pw: string }) {
  const score = REQS.filter(([, f]) => f(pw)).length;
  const col = score <= 2 ? "#ef4444" : score <= 4 ? "#f59e0b" : "#22c55e";
  return (
    <>
      <div className="strength" aria-hidden="true">{REQS.map((_, i) => <i key={i} style={{ background: i < score ? col : undefined }} />)}</div>
      <div className="reqs">{REQS.map(([l, f]) => <span key={l} className={f(pw) ? "met" : ""}>{f(pw) ? "✓" : "○"} {l}</span>)}</div>
    </>
  );
}
export const strong = (pw: string) => REQS.every(([, f]) => f(pw));

export function Login() {
  const { setUser } = useAuth();
  const nav = useNavigate();
  const loc = useLocation() as any;
  const [email, setEmail] = useState("");
  const [pw, setPw] = useState("");
  const [remember, setRemember] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    if (!EMAIL_RE.test(email.trim())) return setErr("Enter a valid email address.");
    if (!pw) return setErr("Enter your password.");
    setBusy(true);
    try {
      const r = await api("/api/auth/login", { body: { email: email.trim(), password: pw, remember }, quiet401: true });
      setUser(r.user);
      nav(loc.state?.from || "/", { replace: true });
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  return (
    <Shell title="Welcome back" sub="Sign in to your Data Analyser workspace">
      <form onSubmit={submit} noValidate>
        {DEMO && <div className="alert i small"><b>Offline demo</b>: sign in with any email and password. The sample datasets were analysed beforehand by the real engine.</div>}
        {loc.state?.msg && <div className="alert s">{loc.state.msg}</div>}
        {err && <div className="alert e" role="alert">{err}</div>}
        <label className="field" htmlFor="email">Email address
          <input id="email" className="input" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@company.com" maxLength={254} />
        </label>
        <label className="field" htmlFor="pw">Password
          <PasswordInput id="pw" value={pw} onChange={setPw} placeholder="Your password" autoComplete="current-password" />
        </label>
        <div className="row">
          <label className="check"><input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} /> Remember me</label>
          <span className="sp" />
          <Link to="/forgot-password" style={{ fontSize: 13.5 }}>Forgot password?</Link>
        </div>
        <button className="btn primary" style={{ height: 44, justifyContent: "center" }} disabled={busy}>{busy ? <span className="spinner" /> : null} {busy ? "Signing in…" : "Sign in"}</button>
      </form>
      <div className="afoot">New to Data Analyser? <Link to="/signup">Create Account</Link></div>
    </Shell>
  );
}

export function Signup() {
  const nav = useNavigate();
  const [f, setF] = useState({ name: "", email: "", pw: "", pw2: "" });
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [touched, setTouched] = useState(false);
  const errs = {
    name: !f.name.trim() ? "Full name is required." : "",
    email: !EMAIL_RE.test(f.email.trim()) ? "Enter a valid email address." : "",
    pw: !strong(f.pw) ? "Password does not meet the requirements." : "",
    pw2: f.pw2 !== f.pw || !f.pw2 ? "Passwords do not match." : "",
  };
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setTouched(true); setErr(null);
    if (Object.values(errs).some(Boolean)) return;
    setBusy(true);
    try {
      await api("/api/auth/signup", { body: { full_name: f.name.trim(), email: f.email.trim(), password: f.pw } });
      setOk("Account created successfully. Redirecting to sign in…");
      setTimeout(() => nav("/login", { replace: true, state: { msg: "Account created. Please sign in." } }), 1200);
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  const fe = (k: keyof typeof errs) => touched && errs[k] ? <span className="err">{errs[k]}</span> : null;
  return (
    <Shell title="Create Account" sub="Start analysing your data in minutes">
      <form onSubmit={submit} noValidate>
        {err && <div className="alert e" role="alert">{err}</div>}
        {ok && <div className="alert s" role="status">{ok}</div>}
        <label className="field">Full Name<input className="input" autoComplete="name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Jane Doe" maxLength={100} />{fe("name")}</label>
        <label className="field">Email Address<input className="input" type="email" autoComplete="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} placeholder="you@company.com" maxLength={254} />{fe("email")}</label>
        <label className="field">Password<PasswordInput value={f.pw} onChange={(v) => setF({ ...f, pw: v })} placeholder="Create a strong password" autoComplete="new-password" /><StrengthMeter pw={f.pw} /></label>
        <label className="field">Confirm Password<PasswordInput value={f.pw2} onChange={(v) => setF({ ...f, pw2: v })} placeholder="Re-enter password" autoComplete="new-password" />{fe("pw2")}</label>
        <button className="btn primary" style={{ height: 44, justifyContent: "center" }} disabled={busy || !!ok}>{busy && <span className="spinner" />} {busy ? "Creating account…" : "Create Account"}</button>
      </form>
      <div className="afoot">Already have an account? <Link to="/login">Sign in</Link></div>
    </Shell>
  );
}

export function Forgot() {
  const [email, setEmail] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [dev, setDev] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    if (!EMAIL_RE.test(email.trim())) return setErr("Enter a valid email address.");
    setBusy(true);
    try {
      const r = await api("/api/auth/forgot-password", { body: { email: email.trim() } });
      setMsg(r.message); setDev(r.dev_reset_link || null);
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  return (
    <Shell title="Reset your password" sub="We'll email you a secure, single-use reset link">
      <form onSubmit={submit} noValidate>
        {err && <div className="alert e">{err}</div>}
        {msg && <div className="alert s">{msg}</div>}
        {dev && <div className="alert i">Development mode: <a href={dev.replace(/^https?:\/\/[^/]+/, "")}>open reset link</a></div>}
        <label className="field">Email address<input className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@company.com" /></label>
        <button className="btn primary" style={{ height: 44, justifyContent: "center" }} disabled={busy}>{busy && <span className="spinner" />} Send reset link</button>
      </form>
      <div className="afoot"><Link to="/login">← Back to sign in</Link></div>
    </Shell>
  );
}

export function Reset() {
  const [sp] = useSearchParams();
  const nav = useNavigate();
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const token = sp.get("token") || "";
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    if (!strong(pw)) return setErr("Password does not meet the requirements.");
    if (pw !== pw2) return setErr("Passwords do not match.");
    setBusy(true);
    try {
      await api("/api/auth/reset-password", { body: { token, password: pw } });
      nav("/login", { replace: true, state: { msg: "Password updated. Please sign in." } });
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  return (
    <Shell title="Choose a new password" sub="Your reset link is valid for 30 minutes">
      <form onSubmit={submit} noValidate>
        {!token && <div className="alert e">This reset link is missing its token.</div>}
        {err && <div className="alert e">{err}</div>}
        <label className="field">New password<PasswordInput value={pw} onChange={setPw} autoComplete="new-password" /><StrengthMeter pw={pw} /></label>
        <label className="field">Confirm new password<PasswordInput value={pw2} onChange={setPw2} autoComplete="new-password" /></label>
        <button className="btn primary" style={{ height: 44, justifyContent: "center" }} disabled={busy || !token}>{busy && <span className="spinner" />} Update password</button>
      </form>
      <div className="afoot"><Link to="/login">← Back to sign in</Link></div>
    </Shell>
  );
}
