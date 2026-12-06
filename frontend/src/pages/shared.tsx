import React from "react";
import { I } from "../components/Icons";
import { useData } from "../state";

export function NeedData({ children }: { children: (a: any) => React.ReactNode }) {
  const d = useData();
  if (d.analysis) return <>{children(d.analysis)}</>;
  return (
    <div className="card" style={{ display: "grid", placeItems: "center", minHeight: 360, textAlign: "center" }}>
      {d.job ? (
        <div style={{ width: 360, maxWidth: "90%" }}><div className="row" style={{ justifyContent: "center" }}><span className="spinner" /> <b>Processing data…</b></div>
          <div className="progress proc mt"><div style={{ width: `${Math.max(4, (d.job.progress || 0) * 100)}%` }} /></div><div className="muted small mt">{d.job.stage}</div></div>
      ) : d.error ? <div className="alert e">{d.error}</div> : (
        <div><I.upload style={{ width: 40, height: 40, color: "var(--blue)" }} /><div style={{ margin: "8px 0 12px" }}>Upload and analyse a dataset to see this page.</div>
          <button className="btn primary" onClick={() => d.setUploadOpen(true)}><I.upload /> Upload data</button></div>
      )}
    </div>
  );
}

export function PageHead({ title, icon, children }: { title: string; icon?: React.ReactNode; children?: React.ReactNode }) {
  return <div className="pagehead">{icon}<h2>{title}</h2><span className="sp" />{children}</div>;
}

export const sig = (p: number | null | undefined) => (p === null || p === undefined ? "—" : p < 0.001 ? "p < 0.001" : `p = ${p.toFixed(3)}`);
