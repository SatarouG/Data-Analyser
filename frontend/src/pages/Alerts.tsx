import React, { useMemo, useState } from "react";
import { I } from "../components/Icons";
import { Empty } from "../components/common";
import { download, fmtNum } from "../api";
import { useData } from "../state";
import { NeedData, PageHead } from "./shared";

function AlertsView({ a }: { a: any }) {
  const d = useData();
  const [sev, setSev] = useState("all");
  const [cat, setCat] = useState("all");
  const items = a.alerts.items as any[];
  const cats = useMemo(() => Array.from(new Set(items.map((x) => x.category))), [items]);
  const shown = items.filter((x) => (sev === "all" || x.severity === sev) && (cat === "all" || x.category === cat));
  const c = a.alerts.counts;
  return (
    <div className="stack">
      <div className="metric-grid">
        <div className="metric"><span>High severity</span><b style={{ color: "#f87171" }}>{c.high}</b></div>
        <div className="metric"><span>Medium severity</span><b style={{ color: "#facc15" }}>{c.medium}</b></div>
        <div className="metric"><span>Low severity</span><b style={{ color: "#7dbbff" }}>{c.low}</b></div>
        <div className="metric"><span>Multivariate check</span><b style={{ fontSize: 13, fontWeight: 400 }}>{a.alerts.multivariate.applied ? `${a.alerts.multivariate.methods.join(", ")} (consensus ≥2)` : a.alerts.multivariate.reason}</b></div>
      </div>
      <div className="alert i small">{a.alerts.note} Statistical outliers are flagged when a value is &gt;3.5 robust SDs (median/MAD) from the median <i>and</i> outside Tukey's 3×IQR fence; temporal changes use residuals from a rolling-median baseline.</div>
      <div className="row">
        <select className="input" value={sev} onChange={(e) => setSev(e.target.value)} aria-label="Severity filter"><option value="all">All severities</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option></select>
        <select className="input" value={cat} onChange={(e) => setCat(e.target.value)} aria-label="Type filter"><option value="all">All types</option>{cats.map((x) => <option key={x}>{x}</option>)}</select>
        <span className="sp" />
        <button className="btn" onClick={() => download(`/api/datasets/${a.dataset.id}/export/anomalies?sheet=${encodeURIComponent(a.dataset.sheet)}&date_range=${a.dataset.date_range}`, "anomalies.csv").catch((e) => d.toast(e.message, "bad"))}><I.download /> Export anomaly report (CSV)</button>
      </div>
      <div className="card" style={{ padding: 0 }}>
        {shown.length ? (
          <div className="scroll"><table className="t"><thead><tr><th>Severity</th><th>Type</th><th>Parameter</th><th>When / where</th><th>Actual</th><th>Expected</th><th>Deviation</th><th>Method</th><th>Explanation</th></tr></thead>
            <tbody>{shown.map((x) => (
              <tr key={x.id}><td><span className={`sev ${x.severity}`} style={{ display: "inline-grid", marginRight: 6 }}>{x.severity === "high" ? "A" : x.severity === "medium" ? "!" : "i"}</span>{x.severity}</td>
                <td>{x.category}</td><td>{x.column || "—"}</td><td style={{ whiteSpace: "nowrap" }}>{x.timestamp ? x.timestamp.slice(0, 16).replace("T", " ") : x.row ? `Row ${x.row.toLocaleString()}` : "Dataset"}</td>
                <td className="n">{fmtNum(x.value)}</td><td className="n">{fmtNum(x.expected)}</td><td className="n">{x.deviation !== null ? (x.deviation > 0 ? "+" : "") + fmtNum(x.deviation) : "—"}</td>
                <td className="small muted">{x.method}</td><td className="small" style={{ minWidth: 280 }}>{x.explanation}</td></tr>
            ))}</tbody></table></div>
        ) : <Empty>No significant anomalies detected{sev !== "all" || cat !== "all" ? " for this filter" : ""}.</Empty>}
      </div>
    </div>
  );
}

export default function Alerts() {
  return <div className="page"><PageHead title="Alerts & Events" icon={<I.bell style={{ width: 24, height: 24, color: "var(--blue)" }} />} /><NeedData>{(a) => <AlertsView a={a} />}</NeedData></div>;
}
