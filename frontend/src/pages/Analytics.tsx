import React, { useCallback, useEffect, useRef, useState } from "react";
import { I } from "../components/Icons";
import { ChartPanel, Empty } from "../components/common";
import { AXIS_LABEL, SPLIT, TOOLTIP } from "../components/EChart";
import { barsOption, PAL } from "../charts";
import { api, fmtNum } from "../api";
import { pollJob, useData } from "../state";
import { NeedData, PageHead } from "./shared";

/* ---------------- Data overview with virtualised table */
function VirtualTable({ a }: { a: any }) {
  const ROW = 28, PAGE = 200;
  const [cols, setCols] = useState<string[]>([]);
  const [total, setTotal] = useState(0);
  const pages = useRef<Map<number, any[][]>>(new Map());
  const [, force] = useState(0);
  const [top, setTop] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const fetchPage = useCallback(async (p: number) => {
    if (pages.current.has(p)) return;
    pages.current.set(p, []);
    const r = await api(`/api/datasets/${a.dataset.id}/preview?sheet=${encodeURIComponent(a.dataset.sheet)}&offset=${p * PAGE}&limit=${PAGE}`);
    setCols(r.columns); setTotal(r.total);
    pages.current.set(p, r.rows); force((x) => x + 1);
  }, [a]);
  useEffect(() => { pages.current = new Map(); fetchPage(0); }, [fetchPage]);
  const h = 400, first = Math.floor(top / ROW), count = Math.ceil(h / ROW) + 6;
  const rows: { i: number; r: any[] | undefined }[] = [];
  for (let i = first; i < Math.min(total, first + count); i++) {
    const p = Math.floor(i / PAGE);
    const pg = pages.current.get(p);
    if (!pg) fetchPage(p);
    rows.push({ i, r: pg?.[i - p * PAGE] });
  }
  return (
    <div className="vtable" style={{ height: h }} ref={box} onScroll={(e) => setTop((e.target as HTMLDivElement).scrollTop)}>
      <table><thead><tr><th>#</th>{cols.map((c) => <th key={c}>{c}</th>)}</tr></thead>
        <tbody>
          {first > 0 && <tr><td className="spc" colSpan={cols.length + 1} style={{ height: first * ROW }} /></tr>}
          {rows.map(({ i, r }) => <tr key={i}><td className="muted">{i + 1}</td>{cols.map((_, j) => <td key={j}>{r ? (r[j] === null ? <span className="muted">∅</span> : String(r[j])) : "…"}</td>)}</tr>)}
          {total - first - rows.length > 0 && <tr><td className="spc" colSpan={cols.length + 1} style={{ height: (total - first - rows.length) * ROW }} /></tr>}
        </tbody></table>
    </div>
  );
}

function Overview({ a }: { a: any }) {
  const p = a.profile;
  return (
    <div className="stack">
      <div className="metric-grid">
        <div className="metric"><span>Rows</span><b>{p.rows.toLocaleString()}</b></div>
        <div className="metric"><span>Columns</span><b>{p.columns}</b></div>
        <div className="metric"><span>Worksheets</span><b>{p.sheets}</b></div>
        <div className="metric"><span>Missing cells</span><b>{p.missing_pct}%</b></div>
        <div className="metric"><span>Duplicate rows</span><b>{(p.duplicates ?? 0).toLocaleString()}</b></div>
        <div className="metric"><span>Quality score</span><b>{p.quality_score}/100</b></div>
      </div>
      <div className="card"><h3><I.cpu /> Analyses selected for this dataset</h3><div className="chips">{a.dataset.analysis_tasks.map((t: string) => <span className="chip" key={t}>{t}</span>)}</div>
        <div className="small muted mt">Column types: {Object.entries(p.kinds).map(([k, v]) => `${v} ${k}`).join(" · ")}{a.dataset.time_column ? ` · time axis “${a.dataset.time_column}” (${a.dataset.frequency})` : " · no time axis"}</div></div>
      <div className="card"><h3><I.warn /> Data quality</h3>
        {p.quality_issues.length ? <table className="t"><thead><tr><th>Severity</th><th>Column</th><th>Issue</th><th>Detail</th></tr></thead>
          <tbody>{p.quality_issues.map((q: any, i: number) => <tr key={i}><td>{q.severity}</td><td>{q.column || "—"}</td><td>{q.type}</td><td className="small">{q.detail}</td></tr>)}</tbody></table>
          : <span className="okmsg">No data-quality issues detected.</span>}</div>
      <div className="card"><h3><I.table /> Data preview (virtualised — scroll through all {p.rows.toLocaleString()} rows)</h3><VirtualTable a={a} /></div>
    </div>
  );
}

function Stats({ a }: { a: any }) {
  const cols = a.profile.column_info;
  return (
    <div className="card" style={{ padding: 0 }}><div className="scroll" style={{ maxHeight: 640 }}>
      <table className="t"><thead><tr><th>Column</th><th>Type</th><th>Unit</th><th className="n">Missing</th><th className="n">Unique</th><th className="n">Mean</th><th className="n">Median</th><th className="n">Std</th><th className="n">Variance</th><th className="n">Min</th><th className="n">P5</th><th className="n">P25</th><th className="n">P75</th><th className="n">P95</th><th className="n">Max</th><th className="n">Skew</th><th>Top values / notes</th></tr></thead>
        <tbody>{cols.map((c: any) => {
          const s = c.stats || {}, f = (v: any) => fmtNum(v, c.unit, c.currency);
          const num = c.kind === "numeric";
          return <tr key={c.name}><td><b>{c.name}</b></td><td>{c.kind}</td><td>{c.currency || c.unit || ""}</td><td className="n">{c.missing_pct}%</td><td className="n">{c.unique.toLocaleString()}</td>
            {["mean", "median", "std", "variance", "min", "p5", "p25", "p75", "p95", "max"].map((k) => <td className="n" key={k}>{num ? f(s[k]) : ""}</td>)}
            <td className="n">{num && s.skew !== undefined ? s.skew.toFixed(2) : ""}</td>
            <td className="small">{c.kind === "datetime" ? `${(s.min || "").slice(0, 10)} → ${(s.max || "").slice(0, 10)}` : (c.top_values || []).slice(0, 3).map((t: any) => `${t.value} (${t.pct}%)`).join(", ")}{c.note ? <div className="muted">{c.note}</div> : null}</td></tr>;
        })}</tbody></table></div></div>
  );
}

function Correlations({ a }: { a: any }) {
  const c = a.correlations;
  const [m, setM] = useState<"pearson" | "spearman" | "kendall">("pearson");
  if (!c.available) return <div className="card"><Empty>{c.reason}</Empty></div>;
  const cols: string[] = c.columns;
  const mat = c[m] || c.pearson;
  const data: any[] = [];
  mat.forEach((row: any[], i: number) => row.forEach((v, j) => data.push([j, i, v === null ? "-" : +v.toFixed(2)])));
  const heat = {
    tooltip: { ...TOOLTIP, formatter: (p: any) => `${cols[p.value[1]]} × ${cols[p.value[0]]}<br/><b>${p.value[2]}</b>` },
    grid: { left: 130, right: 70, top: 10, bottom: 100 },
    xAxis: { type: "category", data: cols, axisLabel: { ...AXIS_LABEL, rotate: 40, fontSize: 11, formatter: (s: string) => (s.length > 16 ? s.slice(0, 15) + "…" : s) } },
    yAxis: { type: "category", inverse: true, data: cols, axisLabel: { ...AXIS_LABEL, fontSize: 11, formatter: (s: string) => (s.length > 18 ? s.slice(0, 17) + "…" : s) } },
    visualMap: { min: -1, max: 1, calculable: true, orient: "vertical", right: 0, top: "center", textStyle: { color: "#c3ccdc" }, inRange: { color: ["#f59e0b", "#0c1529", "#2f8cff"] } },
    series: [{ type: "heatmap", data, label: { show: cols.length <= 10, color: "#fff", fontSize: 10 } }],
  };
  const pca = a.pca;
  return (
    <div className="stack">
      <div className="row"><div className="tabs" style={{ marginBottom: 0, border: 0 }}>{(["pearson", "spearman", "kendall"] as const).filter((k) => c[k]).map((k) => <button key={k} className={m === k ? "on" : ""} onClick={() => setM(k)}>{k[0].toUpperCase() + k.slice(1)}</button>)}</div><span className="muted small">{c.note}</span></div>
      <ChartPanel title={`Correlation heatmap (${m})`} icon={<I.layers className="pi" style={{ color: "#2f8cff" }} />} option={heat} style={{ height: Math.max(380, cols.length * 34 + 140) }} />
      <div className="card"><h3><I.chart /> Strongest relationships</h3>
        <table className="t"><thead><tr><th>Pair</th><th className="n">Pearson r</th><th className="n">Spearman ρ</th><th className="n">p-value</th><th className="n">n</th><th>Strength</th></tr></thead>
          <tbody>{c.top_pairs.map((p: any) => <tr key={p.a + p.b}><td>{p.a} × {p.b}</td><td className="n">{p.pearson.toFixed(3)}</td><td className="n">{p.spearman.toFixed(3)}</td><td className="n">{p.p_value === null ? "—" : p.p_value < 0.001 ? "<0.001" : p.p_value.toFixed(3)}</td><td className="n">{p.n.toLocaleString()}</td><td>{p.strength}</td></tr>)}</tbody></table></div>
      {pca.available && <div className="grid2">
        <ChartPanel title="PCA — explained variance" icon={<I.bars className="pi" style={{ color: "#a855f7" }} />} style={{ height: 300 }}
          option={barsOption(pca.explained_variance_pct.map((_: any, i: number) => `PC${i + 1}`), [{ name: "Explained variance", values: pca.explained_variance_pct, displays: pca.explained_variance_pct.map((v: number) => `${v.toFixed(1)}%`), color: "#a77bff", color2: "#7b4dea", unit: "%" }])} />
        <div className="card"><h3><I.layers /> Principal components</h3><p className="small muted">{pca.components_for_90pct} component(s) explain 90% of the variance (standardised data).</p>
          {pca.loadings.map((l: any) => <div key={l.component} className="small" style={{ marginBottom: 8 }}><b>{l.component}</b> ({l.explained_pct.toFixed(1)}%): {l.top.map((t: any) => `${t.column} (${t.loading > 0 ? "+" : ""}${t.loading.toFixed(2)})`).join(", ")}</div>)}</div>
      </div>}
    </div>
  );
}

function MLView({ a }: { a: any }) {
  const d = useData();
  const cands = a.profile.column_info.filter((c: any) => ["numeric", "categorical", "boolean"].includes(c.kind)).map((c: any) => c.name);
  const [target, setTarget] = useState<string>(a.target_suggestion?.column || "");
  const [job, setJob] = useState<any>(null);
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    api(`/api/datasets/${a.dataset.id}/ml?sheet=${encodeURIComponent(a.dataset.sheet)}`).then(async (r) => {
      if (!r.job) return;
      setTarget(r.job.key.split(":")[4] || target);
      if (r.job.status === "done") setRes(r.job.result);
      else if (r.job.status !== "error") { setJob(r.job); const j = await pollJob(r.job.id, setJob); setJob(null); j.status === "done" ? setRes(j.result) : setErr(j.error); }
    }).catch(() => null);
  }, [a.dataset.id, a.dataset.sheet]); // eslint-disable-line
  const train = async (tune: boolean) => {
    setErr(null); setRes(null);
    try {
      const j0 = await api(`/api/datasets/${a.dataset.id}/ml`, { body: { sheet: a.dataset.sheet, target, tune } });
      setJob(j0);
      const j = j0.status === "done" ? j0 : await pollJob(j0.id, setJob);
      setJob(null);
      if (j.status === "error") setErr(j.error); else setRes(j.result);
    } catch (e: any) { setErr(e.message); setJob(null); }
  };
  const tm = res?.test_metrics;
  return (
    <div className="stack">
      <div className="card row">
        <label className="field" style={{ minWidth: 260 }}>Target variable to predict
          <select className="input" value={target} onChange={(e) => setTarget(e.target.value)}><option value="">Select a column…</option>{cands.map((c: string) => <option key={c}>{c}</option>)}</select></label>
        <button className="btn primary" style={{ alignSelf: "flex-end" }} disabled={!target || !!job} onClick={() => train(false)}><I.cpu /> Train & compare models</button>
        <button className="btn" style={{ alignSelf: "flex-end" }} disabled={!target || !!job} onClick={() => train(true)}>+ Optuna tuning</button>
        <span className="small muted" style={{ alignSelf: "flex-end", maxWidth: 420 }}>{a.target_suggestion ? `Suggested: ${a.target_suggestion.column} (${a.target_suggestion.reason})` : "No target could be inferred reliably — choose one."}</span>
      </div>
      {job && <div className="card"><div className="row"><span className="spinner" /> {job.stage}…</div><div className="progress proc mt"><div style={{ width: `${Math.max(8, job.progress * 100)}%` }} /></div></div>}
      {err && <div className="alert e">{err}</div>}
      {res && !res.available && <div className="card"><Empty>{res.reason}</Empty></div>}
      {res?.available && (<>
        <div className="card"><h3><I.target /> {res.task === "regression" ? "Regression" : "Classification"} of “{res.target}” — selected: {res.model}</h3>
          <p className="small">{res.why_selected}</p><p className="small muted">{res.split}{res.sampled ? ` ${res.sampled}` : ""}</p>
          <div className="metric-grid">
            {res.task === "regression" ? (<>
              <div className="metric"><span>Test MAE</span><b>{fmtNum(tm.mae)}</b></div><div className="metric"><span>Test RMSE</span><b>{fmtNum(tm.rmse)}</b></div>
              <div className="metric"><span>Test R²</span><b>{tm.r2.toFixed(3)}</b></div><div className="metric"><span>Baseline R² / MAE</span><b>{res.baseline_metrics.r2.toFixed(2)} / {fmtNum(res.baseline_metrics.mae)}</b></div>
              {res.prediction_interval && <div className="metric"><span>90% PI (± conformal)</span><b>±{fmtNum(res.prediction_interval.half_width)}</b></div>}
              {res.prediction_interval && <div className="metric"><span>PI test coverage</span><b>{res.prediction_interval.test_coverage_pct.toFixed(0)}%</b></div>}
            </>) : (<>
              <div className="metric"><span>Accuracy</span><b>{(tm.accuracy * 100).toFixed(1)}%</b></div><div className="metric"><span>Precision</span><b>{tm.precision.toFixed(3)}</b></div>
              <div className="metric"><span>Recall</span><b>{tm.recall.toFixed(3)}</b></div><div className="metric"><span>F1 ({tm.averaging})</span><b>{tm.f1.toFixed(3)}</b></div>
              <div className="metric"><span>ROC-AUC</span><b>{tm.roc_auc ? tm.roc_auc.toFixed(3) : "—"}</b></div><div className="metric"><span>Baseline accuracy</span><b>{(res.baseline_metrics.accuracy * 100).toFixed(1)}%</b></div>
            </>)}
            <div className="metric"><span>Overfitting check</span><b style={{ fontSize: 14, color: res.overfitting.flag ? "#fca5a5" : "#86efac" }}>{res.overfitting.flag ? "Train ≫ test: overfitting" : "No material overfitting"}</b></div>
          </div>
          {res.dropped_features.length > 0 && <p className="small muted mt">Excluded features (leakage / quality guards): {res.dropped_features.map((f: any) => `${f.column} — ${f.reason}`).join("; ")}.</p>}
          {res.tuning && <p className="small muted">Optuna {res.tuning.sampler}: {res.tuning.trials} trials, best CV {res.tuning.cv_score.toFixed(4)}.</p>}
        </div>
        <div className="grid2">
          {res.feature_importance && <ChartPanel title="Feature importance (permutation, hold-out)" icon={<I.bars className="pi" style={{ color: "#2f8cff" }} />} style={{ height: 340 }}
            option={{ ...barsOption(res.feature_importance.slice(0, 10).map((f: any) => f.feature), [{ name: "Importance", values: res.feature_importance.slice(0, 10).map((f: any) => f.importance), displays: res.feature_importance.slice(0, 10).map((f: any) => f.importance.toFixed(3)), color: "#3aa0ff", color2: "#1d6ef2" }], { labelTop: false, grid: { left: 130, right: 20, top: 10, bottom: 20 } }),
              xAxis: { type: "value", axisLabel: AXIS_LABEL, splitLine: SPLIT }, yAxis: { type: "category", inverse: true, data: res.feature_importance.slice(0, 10).map((f: any) => f.feature), axisLabel: { ...AXIS_LABEL, fontSize: 11, formatter: (s: string) => (s.length > 18 ? s.slice(0, 17) + "…" : s) } } }} />}
          <div className="card"><h3><I.layers /> Model leaderboard (cross-validated {res.cv_metric})</h3>
            <table className="t"><thead><tr><th>Model</th><th className="n">CV score</th><th className="n">± std</th><th>Status</th></tr></thead>
              <tbody>{res.leaderboard.map((b: any, i: number) => <tr key={i} className={b.model === res.model ? "sel" : ""}><td>{b.model === res.model ? "★ " : ""}{b.model}</td><td className="n">{b.cv_score !== undefined ? b.cv_score.toFixed(4) : "—"}</td><td className="n">{b.cv_std !== undefined ? b.cv_std.toFixed(4) : ""}</td><td className="small muted">{b.status}{b.error ? `: ${b.error}` : ""}</td></tr>)}</tbody></table>
            {res.importance_method && <p className="small muted">{res.importance_method}.</p>}</div>
        </div>
        {res.partial_dependence && <ChartPanel title={`Partial dependence: ${res.partial_dependence.feature} → ${res.target}`} icon={<I.chart className="pi" style={{ color: "#22c55e" }} />} style={{ height: 280 }}
          option={{ grid: { left: 60, right: 20, top: 20, bottom: 40 }, tooltip: { ...TOOLTIP, trigger: "axis" }, xAxis: { type: "category", data: res.partial_dependence.grid.map((v: number) => fmtNum(v)), axisLabel: AXIS_LABEL, name: res.partial_dependence.feature, nameLocation: "middle", nameGap: 26 }, yAxis: { type: "value", scale: true, axisLabel: AXIS_LABEL, splitLine: SPLIT }, series: [{ type: "line", smooth: true, data: res.partial_dependence.average, lineStyle: { color: "#22c55e", width: 2 }, symbol: "none" }] }} />}
        {res.task === "classification" && tm.confusion_matrix && <div className="card"><h3><I.table /> Confusion matrix (hold-out test set)</h3>
          <table className="t" style={{ width: "auto" }}><thead><tr><th>Actual ↓ / Predicted →</th>{tm.confusion_matrix.labels.map((l: string) => <th key={l}>{l}</th>)}</tr></thead>
            <tbody>{tm.confusion_matrix.matrix.map((row: number[], i: number) => <tr key={i}><td><b>{tm.confusion_matrix.labels[i]}</b></td>{row.map((v, j) => <td key={j} className="n" style={{ background: i === j ? "rgba(34,197,94,.12)" : undefined }}>{v}</td>)}</tr>)}</tbody></table></div>}
      </>)}
      {!res && !job && !err && <div className="card"><Empty>Select a target variable and train to compare Linear/Ridge/Lasso/Elastic Net, Random Forest, Gradient Boosting, XGBoost and LightGBM (regression) or Logistic Regression, SVM and tree ensembles (classification).</Empty></div>}
    </div>
  );
}

function Clusters({ a }: { a: any }) {
  const c = a.clustering;
  if (!c.available) return <div className="card"><Empty>{c.reason}</Empty></div>;
  const cols = Object.keys(c.profiles[0].means);
  const opt = {
    tooltip: { ...TOOLTIP, formatter: (p: any) => `Cluster ${p.value[2] + 1}` }, grid: { left: 50, right: 20, top: 20, bottom: 40 },
    xAxis: { type: "value", name: "PC1", nameLocation: "middle", nameGap: 26, axisLabel: AXIS_LABEL, splitLine: SPLIT }, yAxis: { type: "value", name: "PC2", axisLabel: AXIS_LABEL, splitLine: SPLIT },
    series: Array.from({ length: c.k }, (_, k) => ({ type: "scatter", name: `Cluster ${k + 1}`, symbolSize: 5, data: c.points.filter((p: number[]) => p[2] === k), itemStyle: { color: PAL[k % PAL.length], opacity: 0.75 } })),
  };
  return (
    <div className="stack">
      <div className="card small">{c.method} Selected k = {c.k}, silhouette = {c.silhouette.toFixed(3)} ({c.quality}). Scores: {c.scores.map((s: any) => `k=${s.k}: ${s.silhouette.toFixed(2)}`).join(", ")}.</div>
      <div className="grid2">
        <ChartPanel title="Clusters (projected on first two principal components)" icon={<I.layers className="pi" style={{ color: "#a855f7" }} />} option={opt} style={{ height: 360 }} />
        <div className="card"><h3><I.table /> Cluster profiles (means)</h3><div className="scroll"><table className="t"><thead><tr><th>Cluster</th><th>Size</th>{cols.map((x) => <th key={x}>{x}</th>)}</tr></thead>
          <tbody>{c.profiles.map((p: any) => <tr key={p.cluster}><td><span style={{ color: PAL[(p.cluster - 1) % PAL.length] }}>●</span> {p.cluster}</td><td className="n">{p.size.toLocaleString()} ({p.share_pct.toFixed(0)}%)</td>{cols.map((x) => <td key={x} className="n">{fmtNum(p.means[x])}</td>)}</tr>)}</tbody></table></div></div>
      </div>
    </div>
  );
}

function Optimisation({ a }: { a: any }) {
  const sug = a.optimization?.[0];
  const blank = { title: "Custom problem", sense: "max", variables: [{ name: "x1", objective: 1, lower: 0, upper: "", integer: false }, { name: "x2", objective: 1, lower: 0, upper: "", integer: false }], constraints: [{ name: "c1", coeffs: [1, 1], op: "<=", rhs: 10 }] };
  const [spec, setSpec] = useState<any>(() => JSON.parse(JSON.stringify(sug?.spec || blank)));
  const [sol, setSol] = useState<any>(sug?.solution || null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const solve = async () => {
    setBusy(true); setErr(null);
    try { setSol(await api("/api/optimize", { body: spec })); } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  const setVar = (i: number, k: string, v: any) => setSpec((s: any) => { const n = { ...s, variables: s.variables.map((x: any, j: number) => (j === i ? { ...x, [k]: v } : x)) }; return n; });
  const addVar = () => setSpec((s: any) => ({ ...s, variables: [...s.variables, { name: `x${s.variables.length + 1}`, objective: 0, lower: 0, upper: "", integer: false }], constraints: s.constraints.map((c: any) => ({ ...c, coeffs: [...c.coeffs, 0] })) }));
  const addCon = () => setSpec((s: any) => ({ ...s, constraints: [...s.constraints, { name: `c${s.constraints.length + 1}`, coeffs: s.variables.map(() => 0), op: "<=", rhs: 0 }] }));
  const num = (v: string) => (v === "" ? "" : Number(v));
  return (
    <div className="stack">
      {sug ? <div className="alert i small"><b>Suggested from your data:</b> {sug.spec.title}. Assumptions: {sug.spec.assumptions.join(" ")}</div>
        : <div className="alert i small">No resource-allocation problem could be derived automatically (needs a category plus additive cost-like and value-like columns). Define your own linear / mixed-integer problem below.</div>}
      <div className="card">
        <div className="row"><h3 style={{ margin: 0 }}><I.target /> Problem definition</h3><span className="sp" />
          <select className="input" value={spec.sense} onChange={(e) => setSpec({ ...spec, sense: e.target.value })}><option value="max">Maximise</option><option value="min">Minimise</option></select>
          <button className="btn" onClick={() => { setSpec(JSON.parse(JSON.stringify(blank))); setSol(null); }}>New blank problem</button></div>
        <div className="scroll mt"><table className="t"><thead><tr><th>Decision variable</th><th>Objective coeff.</th><th>Lower</th><th>Upper</th><th>Integer</th>{spec.constraints.map((c: any, k: number) => <th key={k}><input className="input" style={{ height: 30, width: 150 }} value={c.name} onChange={(e) => setSpec({ ...spec, constraints: spec.constraints.map((x: any, j: number) => (j === k ? { ...x, name: e.target.value } : x)) })} /></th>)}</tr></thead>
          <tbody>{spec.variables.map((v: any, i: number) => (
            <tr key={i}><td><input className="input" style={{ height: 30 }} value={v.name} onChange={(e) => setVar(i, "name", e.target.value)} /></td>
              <td><input className="input" style={{ height: 30, width: 110 }} type="number" value={v.objective} onChange={(e) => setVar(i, "objective", num(e.target.value))} /></td>
              <td><input className="input" style={{ height: 30, width: 100 }} type="number" value={v.lower ?? ""} onChange={(e) => setVar(i, "lower", num(e.target.value))} /></td>
              <td><input className="input" style={{ height: 30, width: 100 }} type="number" placeholder="∞" value={v.upper ?? ""} onChange={(e) => setVar(i, "upper", num(e.target.value))} /></td>
              <td><input type="checkbox" checked={!!v.integer} onChange={(e) => setVar(i, "integer", e.target.checked)} /></td>
              {spec.constraints.map((c: any, k: number) => <td key={k}><input className="input" style={{ height: 30, width: 90 }} type="number" value={c.coeffs[i]} onChange={(e) => setSpec({ ...spec, constraints: spec.constraints.map((x: any, j: number) => (j === k ? { ...x, coeffs: x.coeffs.map((cc: any, t: number) => (t === i ? num(e.target.value) : cc)) } : x)) })} /></td>)}</tr>
          ))}
            <tr><td colSpan={5} className="muted small">Constraint: Σ coeff × variable (op) RHS</td>{spec.constraints.map((c: any, k: number) => <td key={k}><div className="row" style={{ gap: 4, flexWrap: "nowrap" }}>
              <select className="input" style={{ height: 30, padding: "0 4px" }} value={c.op} onChange={(e) => setSpec({ ...spec, constraints: spec.constraints.map((x: any, j: number) => (j === k ? { ...x, op: e.target.value } : x)) })}><option>{"<="}</option><option>{">="}</option><option>=</option></select>
              <input className="input" style={{ height: 30, width: 90 }} type="number" value={c.rhs} onChange={(e) => setSpec({ ...spec, constraints: spec.constraints.map((x: any, j: number) => (j === k ? { ...x, rhs: num(e.target.value) } : x)) })} /></div></td>)}</tr>
          </tbody></table></div>
        <div className="row mt"><button className="btn" onClick={addVar}>+ Variable</button><button className="btn" onClick={addCon}>+ Constraint</button><span className="sp" />
          <button className="btn primary" onClick={solve} disabled={busy}>{busy ? <span className="spinner" /> : <I.cpu />} Solve (HiGHS)</button></div>
        {err && <div className="alert e mt">{err}</div>}
      </div>
      {sol && <div className="card"><h3><I.check style={{ color: "#22c55e" }} /> Solution — {sol.status}</h3>
        <p className="small">{sol.problem_type} · {sol.solver}. {sol.optimality || sol.message}</p>
        {sol.objective_value !== undefined && <div className="metric-grid"><div className="metric"><span>Objective value</span><b>{fmtNum(sol.objective_value)}</b></div>
          {sol.current_objective !== undefined && <div className="metric"><span>Current (historical allocation)</span><b>{fmtNum(sol.current_objective)}</b></div>}
          {sol.improvement_pct !== undefined && sol.improvement_pct !== null && <div className="metric"><span>Modelled improvement</span><b className="up">{sol.improvement_pct > 0 ? "+" : ""}{sol.improvement_pct.toFixed(1)}%</b></div>}</div>}
        {sol.values && <table className="t mt"><thead><tr><th>Variable</th><th>Optimal value</th>{spec.variables[0]?.current !== undefined && <th>Current</th>}</tr></thead>
          <tbody>{sol.values.map((v: any, i: number) => <tr key={v.name}><td>{v.name}</td><td className="n">{fmtNum(v.value)}</td>{spec.variables[i]?.current !== undefined && <td className="n">{fmtNum(spec.variables[i].current)}</td>}</tr>)}</tbody></table>}
        {sol.constraints && <p className="small muted mt">{sol.constraints.map((c: any) => `${c.name}: ${fmtNum(c.lhs)} ${c.op} ${fmtNum(c.rhs)}${c.binding ? " (binding)" : ""}`).join(" · ")}</p>}
      </div>}
    </div>
  );
}

const TABS = ["Data Overview", "Statistics", "Correlations & PCA", "Machine Learning", "Clustering", "Optimisation"];

function AnalyticsView({ a }: { a: any }) {
  const [t, setT] = useState(0);
  return (
    <>
      <div className="tabs">{TABS.map((x, i) => <button key={x} className={i === t ? "on" : ""} onClick={() => setT(i)}>{x}</button>)}</div>
      {t === 0 && <Overview a={a} />}{t === 1 && <Stats a={a} />}{t === 2 && <Correlations a={a} />}{t === 3 && <MLView a={a} />}{t === 4 && <Clusters a={a} />}{t === 5 && <Optimisation a={a} />}
    </>
  );
}

export default function Analytics() {
  return <div className="page"><PageHead title="Analytics" icon={<I.bolt style={{ width: 24, height: 24, color: "var(--blue)" }} />} /><NeedData>{(a) => <AnalyticsView key={a.dataset.id + a.dataset.sheet + a.dataset.date_range} a={a} />}</NeedData></div>;
}
