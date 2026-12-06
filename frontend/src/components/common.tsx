import React, { useRef } from "react";
import EChart, { EChartHandle } from "./EChart";
import { I } from "./Icons";
import { saveBlob } from "../api";

/** Minimal, safe markdown subset (bold, bullets, numbered lists, paragraphs) rendered as React nodes. */
export function Md({ text }: { text: string }) {
  const inline = (s: string, k: number) =>
    s.split(/(\*\*[^*]+\*\*)/g).map((p, i) => (p.startsWith("**") && p.endsWith("**") ? <b key={`${k}-${i}`}>{p.slice(2, -2)}</b> : <React.Fragment key={`${k}-${i}`}>{p}</React.Fragment>));
  const blocks: React.ReactNode[] = [];
  let list: React.ReactNode[] = [];
  let ordered = false;
  const flush = () => {
    if (list.length) blocks.push(ordered ? <ol key={blocks.length}>{list}</ol> : <ul key={blocks.length}>{list}</ul>);
    list = [];
  };
  text.split("\n").forEach((line, i) => {
    const t = line.trim();
    if (!t) { flush(); return; }
    const b = /^[•\-*]\s+(.*)/.exec(t);
    const n = /^\d+\.\s+(.*)/.exec(t);
    if (b || n) {
      if (list.length && ordered !== !!n) flush();
      ordered = !!n;
      list.push(<li key={i}>{inline((b || n)![1], i)}</li>);
    } else { flush(); blocks.push(<p key={i}>{inline(t, i)}</p>); }
  });
  flush();
  return <div className="md">{blocks}</div>;
}

export function Delta({ v, polarity, digits = 1, label }: { v: number | null | undefined; polarity?: number | null; digits?: number; label?: string | null }) {
  if (v === null || v === undefined) return <span className="neutral">{label ?? ""}</span>;
  const flat = Math.abs(v) < 0.05;
  const good = polarity === -1 ? v < 0 : v > 0;
  const cls = flat ? "flat" : polarity === -1 ? (good ? "up" : "bad") : good ? "up" : "down";
  const arrow = flat ? "→" : v > 0 ? "↑" : "↓";
  return <span className={cls}>{arrow} {flat ? (0).toFixed(digits) : (v > 0 ? "+" : "") + v.toFixed(digits)}%{label ? <small>{label}</small> : null}</span>;
}

export function ChartPanel({ title, icon, right, children, option, className = "", style, fileName }: {
  title: string; icon?: React.ReactNode; right?: React.ReactNode; children?: React.ReactNode; option?: any; className?: string; style?: React.CSSProperties; fileName?: string;
}) {
  const ref = useRef<EChartHandle>(null);
  const png = () => {
    const url = ref.current?.png();
    if (!url) return;
    fetch(url).then((r) => r.blob()).then((b) => saveBlob(b, `${(fileName || title).replace(/[^\w\- ]+/g, "")}.png`));
  };
  return (
    <section className={`panel ${className}`} style={style}>
      <div className="ph">
        {icon}
        <h3 title={title}>{title}</h3>
        <span className="grow" />
        {option && <span className="tools"><button className="tbtn" title="Export chart as PNG" aria-label="Export chart as PNG" onClick={png}><I.image /></button></span>}
        {right}
      </div>
      {option ? <div style={{ position: "absolute", left: 0, right: 0, top: 46, bottom: 0 }}><EChart ref={ref} option={option} /></div> : children}
    </section>
  );
}

export function Empty({ children, icon = true }: { children: React.ReactNode; icon?: boolean }) {
  return <div className="empty"><div>{icon && <I.info />}<div>{children}</div></div></div>;
}

export function Spinner() {
  return <span className="spinner" />;
}
