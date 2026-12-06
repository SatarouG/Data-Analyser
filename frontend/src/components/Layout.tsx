import React, { useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { I, Logo } from "./Icons";
import UploadModal from "./UploadModal";
import { useAuth, useData } from "../state";

const NAV = [
  { to: "/", label: "Dashboard", icon: I.home, end: true },
  { to: "/analytics", label: "Analytics", icon: I.bolt },
  { to: "/trends", label: "Trends", icon: I.bars },
  { to: "/categories", label: "Group Analysis", icon: I.pie },
  { to: "/alerts", label: "Alerts & Events", icon: I.bell, badge: true },
  { to: "/reports", label: "Reports", icon: I.report },
  { to: "/forecasting", label: "Forecasting", icon: I.trend },
  { to: "/settings", label: "Settings", icon: I.gear },
];

export const RANGES: [string, string][] = [["all", "All Data"], ["7d", "Last 7 Days"], ["30d", "Last 30 Days"], ["90d", "Last 90 Days"], ["365d", "Last 12 Months"]];

function useOutside(ref: React.RefObject<HTMLElement>, cb: () => void) {
  useEffect(() => {
    const h = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && cb();
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, [ref, cb]);
}

function Dropdown({ button, children, className = "" }: { button: (open: boolean) => React.ReactNode; children: (close: () => void) => React.ReactNode; className?: string }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useOutside(ref, () => setOpen(false));
  return (
    <div ref={ref} style={{ position: "relative" }} className={className}>
      <div onClick={() => setOpen((o) => !o)}>{button(open)}</div>
      {open && <div className="menu">{children(() => setOpen(false))}</div>}
    </div>
  );
}

function shortName(n: string) {
  return n.replace(/\.[^.]+$/, "");
}

export default function Layout() {
  const { user, logout } = useAuth();
  const d = useData();
  const nav = useNavigate();
  const loc = useLocation();
  const [mob, setMob] = useState(false);
  useEffect(() => setMob(false), [loc.pathname]);
  const a = d.analysis;
  const alertCount = a ? a.alerts.counts.high + a.alerts.counts.medium : 0;
  const initials = (user?.full_name || "?").split(/\s+/).map((s) => s[0]).slice(0, 2).join("").toUpperCase();
  const hasTime = !!a?.dataset?.time_column;
  const rangeLabel = RANGES.find((r) => r[0] === d.range)?.[1] || "All Data";
  const subtitle = d.current
    ? `Data Monitoring & Intelligence for ${shortName(d.current.name)}${d.current.sheets.length > 1 && d.sheet ? ` · ${d.sheet}` : ""}`
    : "Data Monitoring & Intelligence";

  return (
    <div className={`shell ${mob ? "open" : ""}`}>
      <div className="scrim" onClick={() => setMob(false)} />
      <aside className="sidebar" aria-label="Main navigation">
        <div className="brand">
          <Logo />
          <div className="brand-name"><b>Data</b><span>Analyser</span></div>
        </div>
        <nav className="nav">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => (isActive ? "active" : "")}>
              <n.icon />
              <span>{n.label}</span>
              {n.badge && alertCount > 0 && <span className="badge">{alertCount > 99 ? "99+" : alertCount}</span>}
            </NavLink>
          ))}
        </nav>
        <div className="side-visual">
          <div className="tag">Smarter Insights.<br />Better Decisions.</div>
        </div>
        <div className="side-foot">© {new Date().getFullYear()} Data Analyser</div>
      </aside>

      <div className="main">
        <header className="header">
          <button className="hbtn icon mob-menu" aria-label="Open menu" onClick={() => setMob(true)}><I.menu /></button>
          <div className="htitle">
            <h1>Data <em>Analyser</em></h1>
            <p title={subtitle}>{subtitle}</p>
          </div>
          <div className="hctl">
            <Dropdown button={() => (
              <button className="hbtn date" disabled={!d.current} title={hasTime ? "Filter by date range" : "No date/time column in this dataset"}>
                <I.calendar /> <span>{hasTime ? rangeLabel : "All Data"}</span> <I.chevron className="chev" />
              </button>
            )}>
              {(close) => hasTime ? (
                <>
                  {RANGES.map(([k, l]) => (
                    <button key={k} className={d.range === k ? "sel" : ""} onClick={() => { close(); d.setRange(k); }}>{l}</button>
                  ))}
                  <hr />
                  <div className="sub" style={{ padding: "4px 10px" }}>Relative to the latest timestamp in the data<br />({a?.dataset?.time_range?.max?.slice(0, 10)})</div>
                </>
              ) : <div className="sub" style={{ padding: 10 }}>{a ? "This dataset has no date/time column, so date filtering is not available." : "Upload a dataset first."}</div>}
            </Dropdown>
            <Dropdown button={() => (
              <button className="hbtn ds" title={d.current?.name || "Select dataset"}>
                <span>{d.current ? shortName(d.current.name) : "Dataset"}</span> <I.chevron className="chev" />
              </button>
            )}>
              {(close) => (
                <div style={{ maxHeight: 380, overflowY: "auto" }}>
                  {d.datasets.map((x) => (
                    <button key={x.id} className={x.id === d.current?.id ? "sel" : ""} onClick={() => { close(); d.select(x.id); }}>
                      <I.file /> <span style={{ minWidth: 0 }}><div style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", maxWidth: 220 }}>{x.name}</div>
                        <div className="sub">{x.sheets.length} sheet{x.sheets.length > 1 ? "s" : ""} · {new Date(x.created_at).toLocaleDateString()}</div></span>
                    </button>
                  ))}
                  {d.current && d.current.sheets.length > 1 && (<><hr /><div className="sub" style={{ padding: "2px 10px" }}>Worksheet</div>
                    {d.current.sheets.map((s) => <button key={s} className={s === d.sheet ? "sel" : ""} onClick={() => { close(); d.setSheet(s); }}><I.table /> {s}</button>)}</>)}
                  {d.datasets.length > 0 && <hr />}
                  <button onClick={() => { close(); d.setUploadOpen(true); }}><I.upload /> Upload new file…</button>
                </div>
              )}
            </Dropdown>
            <button className="hbtn icon" aria-label="Upload data file" title="Upload data file (max 100 MB)" onClick={() => d.setUploadOpen(true)}><I.upload /></button>
            <Dropdown button={() => <button className="avatar" aria-label="Account menu" title={user?.full_name}>{initials}</button>}>
              {(close) => (
                <>
                  <div style={{ padding: "8px 10px" }}><b style={{ fontSize: 14 }}>{user?.full_name}</b><div className="sub">{user?.email}</div></div>
                  <hr />
                  <button onClick={() => { close(); nav("/settings"); }}><I.gear /> Settings</button>
                  <button onClick={async () => { close(); await logout(); nav("/login", { replace: true }); }}><I.logout /> Sign out</button>
                </>
              )}
            </Dropdown>
          </div>
        </header>
        <Outlet />
      </div>
      {d.uploadOpen && <UploadModal onClose={() => d.setUploadOpen(false)} />}
    </div>
  );
}
