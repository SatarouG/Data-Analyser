import React, { useEffect, useState } from "react";
import EChart from "../components/EChart";
import { I } from "../components/Icons";
import { ChartPanel, Empty } from "../components/common";
import { trendOption } from "../charts";
import { api, fmtNum } from "../api";
import { NeedData, PageHead } from "./shared";

function ForecastView({ a }: { a: any }) {
  const nums: string[] = a.dataset.measures.length ? a.dataset.measures : a.dataset.numeric_columns;
  const [metric, setMetric] = useState<string>(a.trend?.metric || nums[0] || "");
  const [horizon, setHorizon] = useState<number | "">("");
  const [res, setRes] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const run = async () => {
    setBusy(true); setErr(null);
    try {
      setRes(await api(`/api/datasets/${a.dataset.id}/forecast`, { body: { sheet: a.dataset.sheet, date_range: a.dataset.date_range, metric, horizon: horizon || null } }));
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  useEffect(() => { if (a.dataset.time_column && metric) run(); }, []); // eslint-disable-line
  if (!a.dataset.time_column) return <div className="card"><Empty>This dataset has no date/time column, so time-series forecasting is not applicable. Forecasting is never fabricated for non-temporal data. Use Analytics → Machine Learning to predict a target variable from other columns instead.</Empty></div>;
  const u = res?.unit, c = res?.currency;
  return (
    <div className="stack">
      <div className="card row">
        <label className="field" style={{ minWidth: 240 }}>Parameter to forecast
          <select className="input" value={metric} onChange={(e) => setMetric(e.target.value)}>{nums.map((n) => <option key={n}>{n}</option>)}</select></label>
        <label className="field" style={{ width: 160 }}>Horizon (periods)
          <input className="input" type="number" min={1} max={365} placeholder="auto" value={horizon} onChange={(e) => setHorizon(e.target.value ? +e.target.value : "")} /></label>
        <button className="btn primary" style={{ alignSelf: "flex-end" }} onClick={run} disabled={busy || !metric}>{busy ? <span className="spinner" /> : <I.trend />} Run model selection</button>
        <span className="muted small" style={{ alignSelf: "flex-end", maxWidth: 420 }}>Candidates: naive, seasonal naive, drift, moving average, SES, Holt, Holt-Winters, ARIMA, SARIMA, LightGBM — compared by rolling-origin validation.</span>
      </div>
      {err && <div className="alert e">{err}</div>}
      {busy && !res && <div className="card"><span className="spinner" /> Training and validating candidate models…</div>}
      {res && !res.available && <div className="card"><Empty>Forecast not produced: {res.reason}</Empty></div>}
      {res?.available && (
        <>
          <ChartPanel title={`${res.metric} — ${res.model} forecast (${res.frequency}, ${res.horizon} periods)`} icon={<I.trend className="pi" style={{ color: "#f5b301" }} />}
            option={trendOption({ ...res, series: res.series, forecast: res, frequency: res.frequency, metric: res.metric, unit: u, currency: c }, {})} style={{ height: 380 }} />
          <div className="grid2">
            <div className="card">
              <h3><I.target /> Validation (out-of-sample)</h3>
              <div className="metric-grid">
                <div className="metric"><span>MAE</span><b>{fmtNum(res.metrics.mae, u, c)}</b></div>
                <div className="metric"><span>RMSE</span><b>{fmtNum(res.metrics.rmse, u, c)}</b></div>
                <div className="metric"><span>MASE</span><b>{res.metrics.mase?.toFixed(3) ?? "—"}</b></div>
                <div className="metric"><span>sMAPE</span><b>{res.metrics.smape?.toFixed(2)}%</b></div>
                <div className="metric"><span>MAPE</span><b>{res.metrics.mape !== null ? `${res.metrics.mape.toFixed(2)}%` : "n/a (zeros)"}</b></div>
                <div className="metric"><span>80% PI coverage</span><b>{res.interval_coverage_80_pct !== null ? `${res.interval_coverage_80_pct.toFixed(0)}%` : "—"}</b></div>
                <div className="metric"><span>Skill vs naive</span><b>{res.skill_vs_naive_pct !== null ? `${res.skill_vs_naive_pct.toFixed(0)}%` : "—"}</b></div>
                <div className="metric"><span>Seasonality</span><b>{res.seasonal_period ? `period ${res.seasonal_period}` : "none detected"}</b></div>
              </div>
              <p className="muted small">{res.validation}</p>
              <p className="muted small">{res.interval_note}</p>
              <div className="alert i small">{res.limitations.map((l: string, i: number) => <div key={i}>• {l}</div>)}</div>
            </div>
            <div className="card">
              <h3><I.layers /> Model leaderboard</h3>
              <div className="scroll"><table className="t"><thead><tr><th>Model</th><th className="n">MASE</th><th className="n">MAE</th><th className="n">RMSE</th><th className="n">sMAPE</th></tr></thead>
                <tbody>{res.leaderboard.map((b: any) => (
                  <tr key={b.model} className={b.selected ? "sel" : ""}><td>{b.selected ? "★ " : ""}{b.model}{b.status !== "ok" && <span className="muted small"> — {b.status}</span>}</td>
                    <td className="n">{b.mase?.toFixed(3) ?? "—"}</td><td className="n">{b.mae !== undefined ? fmtNum(b.mae, u, c) : "—"}</td><td className="n">{b.rmse !== undefined ? fmtNum(b.rmse, u, c) : "—"}</td><td className="n">{b.smape !== undefined ? `${b.smape.toFixed(2)}%` : "—"}</td></tr>
                ))}</tbody></table></div>
              <p className="muted small">Selected by lowest out-of-sample MASE (not training fit).</p>
            </div>
          </div>
          <div className="card">
            <h3><I.table /> Forecast values</h3>
            <div className="scroll" style={{ maxHeight: 320 }}><table className="t"><thead><tr><th>Period</th><th className="n">Point forecast</th><th className="n">80% PI low</th><th className="n">80% PI high</th><th className="n">95% PI low</th><th className="n">95% PI high</th></tr></thead>
              <tbody>{res.forecast.map((p: any) => <tr key={p.t}><td>{p.t.slice(0, 16).replace("T", " ")}</td><td className="n">{fmtNum(p.yhat, u, c)}</td><td className="n">{fmtNum(p.lo80, u, c)}</td><td className="n">{fmtNum(p.hi80, u, c)}</td><td className="n">{fmtNum(p.lo95, u, c)}</td><td className="n">{fmtNum(p.hi95, u, c)}</td></tr>)}</tbody></table></div>
          </div>
        </>
      )}
    </div>
  );
}

export default function Forecasting() {
  return <div className="page"><PageHead title="Forecasting" icon={<I.trend style={{ width: 24, height: 24, color: "var(--blue)" }} />} /><NeedData>{(a) => <ForecastView key={a.dataset.id + a.dataset.sheet + a.dataset.date_range} a={a} />}</NeedData></div>;
}
