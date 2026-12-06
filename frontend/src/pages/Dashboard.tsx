import React, { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import EChart, { AXIS_LABEL, SPLIT, TOOLTIP, grad } from "../components/EChart";
import { I, KPI_ICON } from "../components/Icons";
import { ChartPanel, Delta, Empty, Md } from "../components/common";
import { PAL, barsOption, sparkOption, trendOption } from "../charts";
import { api, fmtDate, fmtNum } from "../api";
import { useData } from "../state";

const KCOL: Record<string, string> = { blue: "#2f8cff", green: "#22c55e", orange: "#f59e0b", purple: "#a78bfa" };
const KICON: Record<string, string> = { blue: "#3b8cff", green: "#22c55e", orange: "#f59e0b", purple: "#c4b5fd" };

function KpiCard({ k, first }: { k: any; first: boolean }) {
  const Icon = I[KPI_ICON[k.icon] || "activity"];
  const opt = useMemo(() => (k.spark?.values?.length ? sparkOption(k.spark.values, KCOL[k.color]) : null), [k]);
  return (
    <div className={`kpi ${k.color}`} title={k.explanation}>
      <Icon className="ki" style={{ color: KICON[k.color], filter: `drop-shadow(0 0 8px ${KCOL[k.color]}66)` }} />
      <div className="kl">{k.label}</div>
      <div className="kv" title={k.display}>{k.display}</div>
      <div className="kd">
        {k.delta_pct !== null && k.delta_pct !== undefined
          ? <Delta v={k.delta_pct} polarity={k.polarity} label={first ? (k.delta_label || "").replace(" of period", "") : null} />
          : <span className="neutral" style={{ fontWeight: 400 }}>{k.spark?.kind === "distribution" ? "Distribution of values" : k.kind === "category" ? "By leading total" : "Across all records"}</span>}
      </div>
      {opt && <div className="spark" title={k.spark.kind === "distribution" ? "Shape of the value distribution" : "Trend over time"}><EChart option={opt} /></div>}
    </div>
  );
}

function KpiRow({ kpis }: { kpis: any[] }) {
  const cells = [...kpis];
  const colors = ["blue", "green", "orange", "purple", "green"];
  return (
    <div className="kpis">
      {cells.map((k, i) => <KpiCard key={i} k={k} first={i === 0} />)}
      {Array.from({ length: 5 - cells.length }).map((_, i) => (
        <div key={`e${i}`} className={`kpi ${colors[cells.length + i]} empty-k`}><span className="small">No further meaningful KPI in this dataset</span></div>
      ))}
    </div>
  );
}

function TrendPanel({ a }: { a: any }) {
  const tr = a.trend;
  const nav = useNavigate();
  if (tr.kind === "forecast") {
    const fc = tr.forecast;
    const opt = trendOption(tr);
    return (
      <ChartPanel title={tr.title} icon={<I.trend className="pi" style={{ color: "#f5b301" }} />} option={opt}
        right={<div className="legend">
          <span title={`Actual ${tr.metric}`}><i style={{ background: "#2f8cff" }} />Actual</span>
          {fc.available && <span><i className="dash" />Forecast ({modelShort(fc.model)})</span>}
          {fc.available && <span title="80% prediction interval"><i className="sq" style={{ background: "rgba(168,85,247,.55)" }} />Prediction Range</span>}
          {!fc.available && <span className="neutral" title={fc.reason} style={{ cursor: "help" }} onClick={() => nav("/forecasting")}>No forecast: insufficient data ⓘ</span>}
        </div>} />
    );
  }
  if (tr.kind === "histogram") {
    const b = tr.bins as any[];
    const opt = {
      grid: { left: 56, right: 20, top: 22, bottom: 30 },
      tooltip: { ...TOOLTIP, trigger: "axis", formatter: (p: any[]) => { const x = b[p[0].dataIndex]; return `${fmtNum(x.x0, tr.unit, tr.currency)} – ${fmtNum(x.x1, tr.unit, tr.currency)}<br/><b>${x.count.toLocaleString()}</b> records`; } },
      xAxis: { type: "category", data: b.map((x) => fmtNum((x.x0 + x.x1) / 2, null, tr.currency)), axisLabel: { ...AXIS_LABEL, hideOverlap: true }, axisTick: { show: false }, axisLine: { show: false } },
      yAxis: { type: "value", splitNumber: 4, axisLabel: AXIS_LABEL, splitLine: SPLIT },
      series: [{ type: "bar", data: b.map((x) => x.count), barCategoryGap: "8%", itemStyle: { color: grad("#3b9bff", "rgba(29,110,242,.25)"), borderRadius: [2, 2, 0, 0] } }],
    };
    return <ChartPanel title={tr.title} icon={<I.bars className="pi" style={{ color: "#f5b301" }} />} option={opt}
      right={<div className="legend"><span><i style={{ background: "#2f8cff" }} />Record count</span><span className="neutral" title={tr.message}>No time column ⓘ</span></div>} />;
  }
  return <ChartPanel title="Trend & Forecast" icon={<I.trend className="pi" style={{ color: "#f5b301" }} />}><Empty>{tr.message}</Empty></ChartPanel>;
}

const legendName = (l: string) => { const s = l.replace(/ \((Total|Avg)\)$/, ""); return s.length > 13 ? s.slice(0, 12) + "…" : s; };
const short = (s: string) => (s.length > 22 ? s.slice(0, 21) + "…" : s);
const modelShort = (m: string) => m.replace("Simple Exponential Smoothing", "SES").replace(" (damped trend)", "").replace(" (lag features)", "");

function DistPanel({ a }: { a: any }) {
  const d = a.distribution;
  if (d.kind !== "donut") return <ChartPanel title={d.title} icon={<I.pie className="pi" style={{ color: "#f5b301" }} />}><Empty>{d.message}</Empty></ChartPanel>;
  const pie = {
    tooltip: { ...TOOLTIP, trigger: "item", formatter: (p: any) => `${p.name}<br/><b>${p.percent.toFixed(1)}%</b> (${d.basis})${d.items[p.dataIndex].metric_display ? `<br/>Avg: ${d.items[p.dataIndex].metric_display}` : ""}` },
    series: [{ type: "pie", radius: ["72%", "96%"], center: ["50%", "50%"], startAngle: 90, avoidLabelOverlap: false, label: { show: false }, padAngle: 0,
      itemStyle: { borderColor: "#0c1529", borderWidth: 0 },
      emphasis: { scale: true, scaleSize: 4 },
      data: d.items.map((it: any, i: number) => ({ name: it.label, value: it.value, itemStyle: { color: PAL[i % PAL.length], shadowColor: PAL[i % PAL.length], shadowBlur: 6 } })) }],
  };
  const sub = d.sub;
  const subOpt = sub ? {
    grid: { left: 42, right: 8, top: 18, bottom: 22 },
    tooltip: { ...TOOLTIP, trigger: "axis", axisPointer: { type: "shadow", shadowStyle: { color: "rgba(47,140,255,.06)" } }, formatter: (p: any[]) => `${p[0].name}<br/><b>${sub.items[p[0].dataIndex].display}</b>` },
    xAxis: { type: "category", data: sub.items.map((x: any) => x.label), axisLine: { lineStyle: { color: "rgba(120,140,180,.25)" } }, axisTick: { show: false }, axisLabel: { ...AXIS_LABEL, interval: 0, formatter: (s: string) => (s.length > 10 ? s.slice(0, 9) + "…" : s) } },
    yAxis: { type: "value", min: 0, splitNumber: 2, axisLabel: { ...AXIS_LABEL, formatter: (v: number) => fmtNum(v, sub.unit === "%" ? "%" : null) }, splitLine: SPLIT },
    series: [{ type: "bar", barWidth: sub.items.length <= 2 ? "42%" : "46%", data: sub.items.map((x: any, i: number) => ({ value: x.value, itemStyle: { color: grad(i % 2 ? "#a77bff" : "#3a9bff", i % 2 ? "#7b4dea" : "#1d6ef2") } })),
      label: { show: true, position: "top", color: "#eef2f9", fontSize: 12.5, formatter: (p: any) => sub.items[p.dataIndex].display } }],
  } : null;
  return (
    <section className="panel">
      <div className="ph"><I.pie className="pi" style={{ color: "#f5b301" }} /><h3 title={d.title}>{d.title}</h3></div>
      <div className="dist" style={{ height: sub ? 168 : 240 }}>
        <div style={{ position: "relative" }}>
          <EChart option={pie} />
          <div style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", pointerEvents: "none", textAlign: "center" }}>
            <div><div style={{ fontSize: d.center.display.length > 8 ? 18 : 23, fontWeight: 600 }}>{d.center.display}</div>
              <div style={{ fontSize: 12.5, color: "#c9d2e3", marginTop: 3, maxWidth: 92, lineHeight: 1.2 }}>{d.center.label.length > 24 ? d.center.label.slice(0, 23) + "…" : d.center.label}</div></div>
          </div>
        </div>
        <div className="dlegend">
          {d.items.map((it: any, i: number) => (
            <div key={i} title={`${it.label}: ${it.pct.toFixed(2)}% ${d.basis}`}><i style={{ background: PAL[i % PAL.length], boxShadow: `0 0 6px ${PAL[i % PAL.length]}` }} /><span>{it.label}</span><b>{it.metric_display ?? `${it.pct.toFixed(1)}%`}</b></div>
          ))}
        </div>
      </div>
      {sub && subOpt && (
        <div className="dsub">
          <h4 title={sub.title}>{sub.title.length > 38 ? sub.title.slice(0, 37) + "…" : sub.title}</h4>
          <div style={{ height: 96 }}><EChart option={subOpt} /></div>
        </div>
      )}
    </section>
  );
}

function KeyParams({ a }: { a: any }) {
  const km = a.key_metrics;
  const ic: Record<string, any> = { dollar: I.dollar, bolt: I.bolt, gauge: I.gauge, thermometer: I.thermo, droplet: I.droplet, shield: I.shield, cart: I.cart, box: I.box, clock: I.clock, activity: I.activity, layers: I.layers, users: I.users };
  return (
    <section className="panel">
      <div className="ph"><I.thermo className="pi" style={{ color: "#f59e0b" }} /><h3>{km.title}</h3><span className="grow" /><span className="pill" title="Computed from the current dataset selection">Live</span></div>
      <div className="kp-list">
        {km.items.map((it: any, i: number) => {
          const Ic = ic[it.icon] || I.activity;
          return (
            <div className="kp-row" key={i} title={it.detail}>
              <span className="ic"><Ic /></span>
              <span className="lab">{it.label}</span>
              <span className="val">{it.display}</span>
              <span className="dl">{it.delta_pct !== null && it.delta_pct !== undefined ? <Delta v={it.delta_pct} polarity={it.polarity} /> : <span className="neutral">—</span>}</span>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function ComparisonPanel({ a }: { a: any }) {
  const c = a.comparison;
  if (c.kind === "none") return <ChartPanel title={c.title} icon={<I.bars className="pi" style={{ color: "#2f8cff" }} />}><Empty>{c.message}</Empty></ChartPanel>;
  const cols = [["#3aa0ff", "#1d6ef2"], ["#fbb13c", "#f59e0b"], ["#a77bff", "#7b4dea"]];
  const ms = c.metrics.slice(0, 2);
  const opt = barsOption(c.categories, ms.map((m: any, i: number) => ({ name: m.label, values: m.values, displays: m.displays, color: cols[i][0], color2: cols[i][1], unit: m.unit, currency: m.currency, axis: c.kind === "grouped" && ms.length > 1 && i === 1 ? 1 : 0 })),
    { yAxes: ms.length > 1 && c.kind === "grouped" ? 2 : 1, grid: { left: 46, right: 10, top: 30, bottom: 24 } });
  return (
    <ChartPanel title={c.title} icon={<I.bars className="pi" style={{ color: "#2f8cff" }} />} option={opt}
      right={<div className="legend">{ms.map((m: any, i: number) => <span key={i} title={m.label}><i style={{ background: cols[i][1] }} />{legendName(m.label)}</span>)}</div>} />
  );
}

function MultiPanel({ a }: { a: any }) {
  const m = a.multi_trend;
  const title = m.title.length > 46 ? m.title.slice(0, 45) + "…" : m.title;
  if (m.kind === "time") {
    const s = m.series as any[];
    const cols = ["#f59e0b", "#22c55e"];
    const x = s[0].points.map((p: any) => p.t);
    const opt = {
      grid: { left: 44, right: s.length > 1 ? 52 : 18, top: 26, bottom: 28 },
      tooltip: { ...TOOLTIP, trigger: "axis", formatter: (ps: any[]) => `<b>${fmtDate(x[ps[0].dataIndex], m.frequency)}</b>` + ps.map((p) => `<br/>${p.marker}${p.seriesName}: <b>${fmtNum(p.value, s[p.seriesIndex]?.unit, s[p.seriesIndex]?.currency)}</b>`).join("") },
      dataZoom: [{ type: "inside", zoomOnMouseWheel: "shift" }],
      xAxis: { type: "category", data: x, boundaryGap: false, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { ...AXIS_LABEL, formatter: (v: string) => fmtDate(v, m.frequency), interval: Math.max(0, Math.floor(x.length / 5) - 1), hideOverlap: true } },
      yAxis: s.map((ser, i) => ({ type: "value", scale: true, splitNumber: 2, position: i ? "right" : "left",
        axisLine: { show: true, lineStyle: { color: cols[i], width: 2 } }, splitLine: i ? { show: false } : SPLIT,
        axisLabel: { ...AXIS_LABEL, formatter: (v: number) => fmtNum(v, ser.unit === "%" ? "%" : null, ser.currency) } })),
      series: s.map((ser, i) => ({ name: ser.label, type: "line", yAxisIndex: i, data: ser.points.map((p: any) => p.v), smooth: 0.3, symbol: "none", connectNulls: true,
        lineStyle: { color: cols[i], width: 2, shadowColor: cols[i], shadowBlur: 8 } }))
        .concat(s.length === 1 && s[0].moving_avg ? [{ name: "7-period moving average", type: "line", yAxisIndex: 0, data: s[0].moving_avg, smooth: 0.3, symbol: "none", lineStyle: { color: "#22c55e", width: 2, shadowColor: "#22c55e", shadowBlur: 8 } } as any] : []),
    };
    return <ChartPanel title={title} fileName={m.title} icon={<I.thermo className="pi" style={{ color: "#7dbbff" }} />} option={opt}
      right={<div className="legend">{s.map((ser, i) => <span key={i} title={ser.label}><i style={{ background: cols[i] }} />{legendName(ser.label)}</span>)}{s.length === 1 && <span><i style={{ background: "#22c55e" }} />Moving avg</span>}</div>} />;
  }
  if (m.kind === "scatter") {
    const xs = m.points.map((p: number[]) => p[0]);
    const x0 = Math.min(...xs), x1 = Math.max(...xs);
    const opt = {
      grid: { left: 52, right: 18, top: 22, bottom: 34 },
      tooltip: { ...TOOLTIP, trigger: "item", formatter: (p: any) => p.seriesIndex === 0 ? `${m.x}: <b>${fmtNum(p.value[0], m.x_unit)}</b><br/>${m.y}: <b>${fmtNum(p.value[1], m.y_unit)}</b>` : "Least-squares fit" },
      xAxis: { type: "value", scale: true, name: m.x, nameLocation: "middle", nameGap: 22, nameTextStyle: { color: "#8c98b0", fontSize: 11 }, axisLabel: AXIS_LABEL, splitLine: SPLIT },
      yAxis: { type: "value", scale: true, splitNumber: 3, axisLabel: AXIS_LABEL, splitLine: SPLIT },
      series: [{ type: "scatter", data: m.points, symbolSize: 4, itemStyle: { color: "rgba(245,158,11,.55)" } },
        { type: "line", data: [[x0, m.fit.intercept + m.fit.slope * x0], [x1, m.fit.intercept + m.fit.slope * x1]], symbol: "none", lineStyle: { color: "#22c55e", width: 2, shadowColor: "#22c55e", shadowBlur: 8 } }],
    };
    return <ChartPanel title={title} fileName={m.title} icon={<I.chart className="pi" style={{ color: "#7dbbff" }} />} option={opt}
      right={<div className="legend"><span><i style={{ background: "#f59e0b" }} />Records</span><span><i style={{ background: "#22c55e" }} />r = {m.pearson.toFixed(2)}</span></div>} />;
  }
  if (m.kind === "box") {
    const q = m.quartiles;
    const opt = {
      grid: { left: 90, right: 24, top: 20, bottom: 30 },
      tooltip: { ...TOOLTIP, trigger: "item", formatter: () => ["Min", "Q1", "Median", "Q3", "Max"].map((l, i) => `${l}: <b>${fmtNum(q[i], m.unit)}</b>`).join("<br/>") },
      xAxis: { type: "value", scale: true, axisLabel: AXIS_LABEL, splitLine: SPLIT },
      yAxis: { type: "category", data: [m.metric.length > 12 ? m.metric.slice(0, 11) + "…" : m.metric], axisLabel: AXIS_LABEL },
      series: [{ type: "boxplot", data: [q], itemStyle: { color: "rgba(245,158,11,.25)", borderColor: "#f59e0b", borderWidth: 2 }, boxWidth: [20, 46] }],
    };
    return <ChartPanel title={title} icon={<I.chart className="pi" style={{ color: "#7dbbff" }} />} option={opt} right={<div className="legend"><span className="neutral" title={m.message}>Five-number summary ⓘ</span></div>} />;
  }
  if (m.kind === "bars") {
    const opt = barsOption(m.categories, [{ name: "Records", values: m.values, color: "#fbb13c", color2: "#f59e0b" }]);
    return <ChartPanel title={title} icon={<I.bars className="pi" style={{ color: "#7dbbff" }} />} option={opt} />;
  }
  return <ChartPanel title={m.title} icon={<I.thermo className="pi" style={{ color: "#7dbbff" }} />}><Empty>{m.message}</Empty></ChartPanel>;
}

function AlertsPanel({ a }: { a: any }) {
  const nav = useNavigate();
  const items = a.alerts.items.slice(0, 3);
  const when = (x: any) => x.timestamp ? `${fmtDate(x.timestamp, "daily")}, ${x.timestamp.slice(11, 16) || "00:00"}` : x.row ? `Row ${x.row.toLocaleString()}` : "Dataset";
  const sym: Record<string, string> = { high: "A", medium: "!", low: "i" };
  const title = (x: any) => {
    if (x.category === "Statistical outlier") return `${x.column} – ${x.value > x.expected ? "high" : "low"} outlier (${fmtNum(x.value)})`;
    if (x.category === "Unusual change") return `${x.column} – unusual ${x.deviation > 0 ? "spike" : "drop"}`;
    if (x.category === "Multivariate anomaly") return `Unusual combination – ${x.column}`;
    if (x.category === "Threshold violation") return `${x.column} – ${x.method.replace(/ check.*/, "")}`;
    return `${x.explanation.split(":")[0]}${x.column ? ` – ${x.column}` : ""}`;
  };
  return (
    <section className="panel">
      <div className="ph"><I.bell className="pi" style={{ color: "#f5b301" }} /><h3>Anomalies & Events</h3><span className="grow" />
        <button className="viewall" onClick={() => nav("/alerts")}>View All <I.right /></button></div>
      {items.length ? (
        <div className="alist">
          {items.map((x: any) => (
            <div className="arow" key={x.id} title={`${x.explanation}\nMethod: ${x.method}`}>
              <span className={`sev ${x.severity}`}>{sym[x.severity]}</span>
              <span className="t">{title(x)}</span>
              <span className="w">{when(x)}</span>
            </div>
          ))}
        </div>
      ) : <div className="empty" style={{ height: 70 }}><span className="okmsg">✓ No significant anomalies detected.</span></div>}
    </section>
  );
}

function SummaryPanel({ a }: { a: any }) {
  const s = a.summary;
  const b = s.bars;
  const opt = b ? {
    grid: { left: 0, right: 0, top: 4, bottom: 0 },
    tooltip: { ...TOOLTIP, trigger: "axis", axisPointer: { type: "shadow", shadowStyle: { color: "rgba(34,197,94,.06)" } }, formatter: (p: any[]) => `${b.time ? fmtDate(b.labels[p[0].dataIndex], "daily") : b.labels[p[0].dataIndex]}<br/><b>${fmtNum(p[0].value, b.unit, b.currency)}</b>` },
    xAxis: { type: "category", data: b.labels, show: false },
    yAxis: { type: "value", show: false, min: (v: any) => (v.min > 0 ? Math.max(0, v.min - (v.max - v.min) * 0.8) : v.min) },
    series: [{ type: "bar", data: b.values, barWidth: "48%", itemStyle: { color: grad("#4ade80", "rgba(22,163,74,.35)"), borderRadius: [2, 2, 0, 0], shadowColor: "rgba(34,197,94,.7)", shadowBlur: 8 } }],
  } : null;
  return (
    <section className="panel">
      <div className="ph"><I.leaf className="pi" style={{ color: "#22c55e" }} /><h3 title={s.title}>{s.title}</h3></div>
      <div className="summ">
        {s.stats.map((st: any, i: number) => (
          <div className="st" key={i}>{st.label.length > 24 ? st.label.slice(0, 23) + "…" : st.label}<b>{st.display}</b>
            <div className="kd">{st.delta_pct !== null && st.delta_pct !== undefined ? <Delta v={st.delta_pct} /> : <span className="neutral" style={{ fontWeight: 400, fontSize: 12.5 }}>{i === 0 ? "Whole selection" : ""}</span>}</div></div>
        ))}
        {opt && <div title={b.title} style={{ minWidth: 0 }}><EChart option={opt} /></div>}
      </div>
    </section>
  );
}

/* ---------------------------------------------------------------- assistant */
type Msg = { role: "user" | "assistant"; content: string; insights?: string[]; source?: string };

export function AssistantPanel({ a }: { a: any }) {
  const d = useData();
  const key = `da.chat.${a.dataset.id}.${a.dataset.sheet}.${a.dataset.date_range}`;
  const [msgs, setMsgs] = useState<Msg[]>(() => { try { return JSON.parse(sessionStorage.getItem(key) || "[]"); } catch { return []; } });
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const chatRef = useRef<HTMLDivElement>(null);
  useEffect(() => { try { setMsgs(JSON.parse(sessionStorage.getItem(key) || "[]")); } catch { setMsgs([]); } }, [key]);
  useEffect(() => { try { sessionStorage.setItem(key, JSON.stringify(msgs.slice(-30))); } catch { /* ignore */ } chatRef.current?.scrollTo({ top: 1e6, behavior: "smooth" }); }, [msgs, key]);
  const brief = a.assistant;
  const send = async (text: string) => {
    if (!text.trim() || busy) return;
    const hist = msgs.map((m) => ({ role: m.role, content: m.content }));
    setMsgs((m) => [...m, { role: "user", content: text }]);
    setQ(""); setBusy(true);
    try {
      const r = await api(`/api/datasets/${a.dataset.id}/chat`, { body: { sheet: a.dataset.sheet, date_range: a.dataset.date_range, message: text, history: hist } });
      setMsgs((m) => [...m, { role: "assistant", content: r.answer, source: r.source }]);
    } catch (e: any) {
      setMsgs((m) => [...m, { role: "assistant", content: `Sorry — ${e.message}` }]);
    } finally { setBusy(false); }
  };
  const mini = brief.mini_forecast;
  const miniOpt = useMemo(() => {
    if (!mini) return null;
    const xs = [...mini.history.map((p: any) => p.t), ...mini.forecast.map((p: any) => p.t)];
    const h = mini.history.length;
    const vals = [...mini.history.map((p: any) => p.v), ...mini.forecast.map((p: any) => p.yhat)];
    return {
      grid: { left: 40, right: 12, top: 8, bottom: 18 },
      tooltip: { ...TOOLTIP, trigger: "axis", formatter: (p: any[]) => `${fmtDate(xs[p[0].dataIndex], a.trend.frequency)}<br/>${p[0].dataIndex >= h ? "Forecast" : "Actual"}: <b>${fmtNum(p[0].value, a.trend.unit, a.trend.currency)}</b>` },
      xAxis: { type: "category", data: xs, boundaryGap: false, axisLine: { lineStyle: { color: "rgba(120,140,180,.3)" } }, axisTick: { show: false }, axisLabel: { ...AXIS_LABEL, fontSize: 10.5, interval: Math.floor(xs.length / 2) - 1, formatter: (v: string) => fmtDate(v, a.trend.frequency) } },
      yAxis: { type: "value", scale: true, splitNumber: 1, axisLabel: { ...AXIS_LABEL, fontSize: 10.5, formatter: (v: number) => fmtNum(v, a.trend.unit === "%" ? "%" : null, a.trend.currency) }, splitLine: { show: false } },
      series: [{ type: "line", data: vals, smooth: 0.3, symbol: "none", lineStyle: { color: "#a855f7", width: 1.8, shadowColor: "#a855f7", shadowBlur: 8 },
        markLine: { silent: true, symbol: "none", data: [{ xAxis: h - 1 }], lineStyle: { color: "rgba(192,132,252,.5)", type: "dashed" }, label: { show: false } } }],
    };
  }, [mini, a]);
  return (
    <section className="panel asst">
      <div className="ph"><I.sparkle className="pi" style={{ width: 28, height: 28 }} /><h3>AI Data Assistant</h3><span className="grow" /><span className="pill">Online</span></div>
      <div className="chat" ref={chatRef}>
        <div className="msg-a">
          <I.sparkle />
          <div className="body">
            <p>{brief.text}</p>
            {brief.insights?.length > 0 && (<>
              <div className="ki-head"><I.check style={{ color: "#22c55e" }} /> Key Insights:</div>
              <ul>{brief.insights.map((s: string, i: number) => <li key={i}>{s}</li>)}</ul>
            </>)}
          </div>
        </div>
        {msgs.map((m, i) => m.role === "user" ? (
          <div className="msg-u" key={i}><div className="bub">{m.content}</div><I.user /></div>
        ) : (
          <div className="msg-a" key={i}><I.sparkle /><div className="body"><Md text={m.content} />{m.source && <div className="note">{m.source === "llm+engine" ? "Phrased by AI from engine-computed results" : "Computed by the analytics engine"}</div>}</div></div>
        ))}
        {busy && <div className="msg-a"><I.sparkle /><div className="body typing"><span /><span /><span /></div></div>}
      </div>
      {msgs.length === 0 && <div className="sugg">{brief.suggestions.slice(0, 2).map((s: string) => <button key={s} onClick={() => send(s)}>{s}</button>)}</div>}
      {mini && miniOpt && (
        <div className="mini"><h5>{mini.title}</h5><span className="bdg" title="Forecast at end of horizon">~{mini.badge}</span><div style={{ height: 66 }}><EChart option={miniOpt} /></div></div>
      )}
      <form className="ask" onSubmit={(e) => { e.preventDefault(); send(q); }}>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask anything about your data..." aria-label="Ask the AI Data Assistant" maxLength={2000} />
        <button type="submit" aria-label="Send" disabled={busy || !q.trim()}><I.send /></button>
      </form>
    </section>
  );
}

/* ---------------------------------------------------------------- page */
function Skeleton({ job, error, onUpload, hasDs }: { job: any; error: string | null; onUpload: () => void; hasDs: boolean }) {
  const colors = ["blue", "green", "orange", "purple", "green"];
  const center = error ? (
    <div className="alert e" style={{ maxWidth: 420 }}>{error}</div>
  ) : job ? (
    <div style={{ width: 360, maxWidth: "90%" }}>
      <div className="row"><span className="spinner" /> <b>Processing data</b></div>
      <div className="progress proc mt"><div style={{ width: `${Math.max(4, (job.progress || 0) * 100)}%` }} /></div>
      <div className="muted small" style={{ marginTop: 6 }}>{job.stage}…</div>
    </div>
  ) : (
    <div style={{ textAlign: "center" }}>
      <I.upload style={{ width: 40, height: 40, color: "var(--blue)" }} />
      <div style={{ fontSize: 16, margin: "8px 0 4px", color: "var(--text)" }}>{hasDs ? "Select a dataset to analyse" : "Upload a data file to build your dashboard"}</div>
      <div className="small muted" style={{ marginBottom: 12 }}>Excel, CSV, TSV, ODS or JSON · Maximum file size: 100 MB</div>
      <button className="btn primary" onClick={onUpload}><I.upload /> Upload data</button>
    </div>
  );
  return (
    <div className="dash">
      <div className="kpis">{colors.map((c, i) => <div key={i} className={`kpi ${c} empty-k`}><span className="small">—</span></div>)}</div>
      <div className="left">
        <div className="row2">
          <section className="panel"><div className="ph"><I.trend className="pi" style={{ color: "#f5b301" }} /><h3>Trend & Forecast</h3></div><div className="empty">{center}</div></section>
          <section className="panel"><div className="ph"><I.pie className="pi" style={{ color: "#f5b301" }} /><h3>Distribution</h3></div><div className="empty">Waiting for data</div></section>
        </div>
        <div className="row34">
          <section className="panel"><div className="ph"><I.bars className="pi" style={{ color: "#2f8cff" }} /><h3>Category-wise Performance</h3></div><div className="empty">Waiting for data</div></section>
          <section className="panel"><div className="ph"><I.thermo className="pi" style={{ color: "#7dbbff" }} /><h3>Parameter Trend</h3></div><div className="empty">Waiting for data</div></section>
        </div>
        <div className="row34">
          <section className="panel"><div className="ph"><I.bell className="pi" style={{ color: "#f5b301" }} /><h3>Anomalies & Events</h3></div></section>
          <section className="panel"><div className="ph"><I.leaf className="pi" style={{ color: "#22c55e" }} /><h3>Dataset Summary</h3></div></section>
        </div>
      </div>
      <div className="right">
        <section className="panel"><div className="ph"><I.thermo className="pi" style={{ color: "#f59e0b" }} /><h3>Key Metrics</h3></div><div className="empty">Waiting for data</div></section>
        <section className="panel"><div className="ph"><I.sparkle className="pi" style={{ width: 28, height: 28 }} /><h3>AI Data Assistant</h3><span className="grow" /><span className="pill gray">Idle</span></div>
          <div className="empty">The assistant answers questions about your uploaded dataset once it has been analysed.</div></section>
      </div>
    </div>
  );
}

export default function Dashboard() {
  const d = useData();
  const a = d.analysis;
  if (!a) return <Skeleton job={d.job} error={d.error} onUpload={() => d.setUploadOpen(true)} hasDs={d.datasets.length > 0} />;
  return (
    <div className="dash" key={`${a.dataset.id}-${a.dataset.sheet}-${a.dataset.date_range}`}>
      {d.job && <div style={{ position: "fixed", top: 0, left: 0, right: 0, height: 3, zIndex: 90 }}><div className="progress proc" style={{ height: 3, borderRadius: 0 }}><div style={{ width: `${(d.job.progress || 0.05) * 100}%` }} /></div></div>}
      <KpiRow kpis={a.kpis} />
      <div className="left">
        <div className="row2"><TrendPanel a={a} /><DistPanel a={a} /></div>
        <div className="row34"><ComparisonPanel a={a} /><MultiPanel a={a} /></div>
        <div className="row34"><AlertsPanel a={a} /><SummaryPanel a={a} /></div>
      </div>
      <div className="right"><KeyParams a={a} /><AssistantPanel a={a} /></div>
    </div>
  );
}
