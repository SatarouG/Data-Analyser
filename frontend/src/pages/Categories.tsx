import React, { useState } from "react";
import { I } from "../components/Icons";
import { ChartPanel, Empty } from "../components/common";
import { barsOption } from "../charts";
import { fmtNum } from "../api";
import { NeedData, PageHead, sig } from "./shared";

function CatView({ a }: { a: any }) {
  const cats = a.category_analysis as any[];
  const [ci, setCi] = useState(0);
  if (!cats.length) return <div className="card"><Empty>No categorical columns suitable for grouping were found in this dataset.</Empty></div>;
  const e = cats[ci];
  return (
    <div className="stack">
      <div className="tabs">{cats.map((c, i) => <button key={c.category} className={i === ci ? "on" : ""} onClick={() => setCi(i)}>{c.category} <span className="muted">({c.levels})</span></button>)}</div>
      <div className="grid2">
        <ChartPanel title={`Records by ${e.category}`} icon={<I.pie className="pi" style={{ color: "#f5b301" }} />} style={{ height: 300 }}
          option={barsOption(e.counts.slice(0, 10).map((c: any) => c.label), [{ name: "Records", values: e.counts.slice(0, 10).map((c: any) => c.count), displays: e.counts.slice(0, 10).map((c: any) => `${c.count.toLocaleString()} (${c.pct.toFixed(1)}%)`), color: "#a77bff", color2: "#7b4dea" }])} />
        {e.metrics[0] ? (
          <ChartPanel title={`${e.metrics[0].metric} by ${e.category} (${e.metrics[0].agg})`} icon={<I.bars className="pi" style={{ color: "#2f8cff" }} />} style={{ height: 300 }}
            option={barsOption(e.metrics[0].rows.slice(0, 10).map((r: any) => r.label), [{ name: e.metrics[0].metric, values: e.metrics[0].rows.slice(0, 10).map((r: any) => r[e.metrics[0].agg]), displays: e.metrics[0].rows.slice(0, 10).map((r: any) => fmtNum(r[e.metrics[0].agg], e.metrics[0].unit, e.metrics[0].currency)), color: "#3aa0ff", color2: "#1d6ef2" }])} />
        ) : <div className="card"><Empty>No numeric measure to compare across groups.</Empty></div>}
      </div>
      {e.metrics.map((m: any) => (
        <div className="card" key={m.metric}>
          <h3><I.table /> {m.metric} by {e.category}</h3>
          {m.test && <p className="small" style={{ marginTop: -4 }}>{m.test.test} test across groups: H = {m.test.statistic.toFixed(2)}, {sig(m.test.p_value)} — {m.test.significant ? <span className="up">differences between groups are statistically significant</span> : <span className="muted">no significant difference between groups</span>}.</p>}
          <div className="scroll"><table className="t"><thead><tr><th>{e.category}</th><th className="n">Count</th><th className="n">Total</th><th className="n">Mean</th><th className="n">Median</th><th className="n">Std</th><th className="n">Min</th><th className="n">Max</th></tr></thead>
            <tbody>{m.rows.map((r: any) => <tr key={r.label}><td>{r.label}</td><td className="n">{r.count?.toLocaleString()}</td>
              {["sum", "mean", "median", "std", "min", "max"].map((k) => <td key={k} className="n">{fmtNum(r[k], m.unit, m.currency)}</td>)}</tr>)}</tbody></table></div>
        </div>
      ))}
    </div>
  );
}

export default function Categories() {
  return <div className="page"><PageHead title="Group Analysis" icon={<I.pie style={{ width: 24, height: 24, color: "var(--blue)" }} />} /><NeedData>{(a) => <CatView key={a.dataset.id + a.dataset.sheet} a={a} />}</NeedData></div>;
}
