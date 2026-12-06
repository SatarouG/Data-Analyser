import React, { useState } from "react";
import { I } from "../components/Icons";
import { Md } from "../components/common";
import { api, download } from "../api";
import { useData } from "../state";
import { NeedData, PageHead } from "./shared";

const EXPORTS = [
  { k: "pdf", t: "Analysis report (PDF)", d: "KPIs, trend & forecast chart, model validation, statistics, anomalies, correlations, data quality.", icon: I.report },
  { k: "xlsx", t: "Summary workbook (Excel)", d: "KPIs, column statistics, anomalies, forecast & model leaderboard, correlation matrix, group tables.", icon: I.table },
  { k: "csv", t: "Processed data (CSV)", d: "Cleaned, typed data for the current selection (numbers parsed, dates normalised).", icon: I.db },
  { k: "statistics", t: "Statistical summary (CSV)", d: "Per-column type, missing values, mean, median, std, percentiles, skew, kurtosis.", icon: I.chart },
  { k: "anomalies", t: "Anomaly report (CSV)", d: "Every flagged anomaly with value, expected value, deviation, method and explanation.", icon: I.bell },
  { k: "forecast", t: "Forecast (CSV)", d: "Point forecasts with 80% and 95% prediction intervals for the primary measure.", icon: I.trend },
];

function ReportsView({ a }: { a: any }) {
  const d = useData();
  const [busy, setBusy] = useState<string | null>(null);
  const [summary, setSummary] = useState<string | null>(null);
  const [sumBusy, setSumBusy] = useState(false);
  const q = `sheet=${encodeURIComponent(a.dataset.sheet)}&date_range=${a.dataset.date_range}`;
  const fcOk = a.trend?.forecast?.available;
  const run = async (k: string) => {
    setBusy(k);
    try { await download(`/api/datasets/${a.dataset.id}/export/${k}?${q}`, `export.${k}`); d.toast("Export downloaded."); }
    catch (e: any) { d.toast(e.message, "bad"); } finally { setBusy(null); }
  };
  const gen = async () => {
    setSumBusy(true);
    try {
      const r = await api(`/api/datasets/${a.dataset.id}/chat`, { body: { sheet: a.dataset.sheet, date_range: a.dataset.date_range, message: "Give me an executive summary" } });
      setSummary(r.answer);
    } catch (e: any) { d.toast(e.message, "bad"); } finally { setSumBusy(false); }
  };
  return (
    <div className="stack">
      <div className="grid3">
        {EXPORTS.map((x) => {
          const disabled = x.k === "forecast" && !fcOk;
          return (
            <div className="card" key={x.k}>
              <h3><x.icon style={{ color: "var(--blue)" }} /> {x.t}</h3>
              <p className="muted small" style={{ minHeight: 36 }}>{disabled ? "No forecast is available for this dataset (insufficient or no time-series data)." : x.d}</p>
              <button className="btn primary" disabled={!!busy || disabled} onClick={() => run(x.k)}>{busy === x.k ? <span className="spinner" /> : <I.download />} Download</button>
            </div>
          );
        })}
      </div>
      <div className="card">
        <h3><I.sparkle style={{ width: 24, height: 24 }} /> Executive summary</h3>
        <p className="muted small">Generated from the engine's computed results for <b>{a.dataset.name}</b> ({a.dataset.sheet}). Individual charts can be exported as PNG from the image button on each dashboard panel.</p>
        <div className="row"><button className="btn primary" onClick={gen} disabled={sumBusy}>{sumBusy ? <span className="spinner" /> : <I.sparkle style={{ width: 16, height: 16 }} />} Generate executive summary</button>
          {summary && <button className="btn" onClick={() => navigator.clipboard?.writeText(summary.replace(/\*\*/g, "")).then(() => d.toast("Copied to clipboard"))}>Copy text</button>}</div>
        {summary && <div className="mt card" style={{ background: "rgba(8,15,31,.5)" }}><Md text={summary} /></div>}
      </div>
    </div>
  );
}

export default function Reports() {
  return <div className="page"><PageHead title="Reports" icon={<I.report style={{ width: 24, height: 24, color: "var(--blue)" }} />} /><NeedData>{(a) => <ReportsView key={a.dataset.id + a.dataset.sheet + a.dataset.date_range} a={a} />}</NeedData></div>;
}
