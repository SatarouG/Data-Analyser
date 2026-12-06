import React from "react";
import { I } from "../components/Icons";
import { ChartPanel, Empty } from "../components/common";
import { AXIS_LABEL, SPLIT, TOOLTIP, grad } from "../components/EChart";
import { fmtDate, fmtNum } from "../api";
import { NeedData, PageHead, sig } from "./shared";

function TrendCard({ t, freq }: { t: any; freq: string }) {
  const x = t.points.map((p: any) => p.t);
  const f = (v: number) => fmtNum(v, t.unit, t.currency);
  const opt = {
    grid: { left: 58, right: 16, top: 16, bottom: 28 },
    tooltip: { ...TOOLTIP, trigger: "axis", formatter: (ps: any[]) => `<b>${fmtDate(x[ps[0].dataIndex], freq)}</b>` + ps.map((p) => `<br/>${p.marker}${p.seriesName}: <b>${f(p.value)}</b>`).join("") },
    dataZoom: [{ type: "inside", zoomOnMouseWheel: "shift" }],
    xAxis: { type: "category", data: x, boundaryGap: false, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { ...AXIS_LABEL, formatter: (v: string) => fmtDate(v, freq), hideOverlap: true } },
    yAxis: { type: "value", scale: true, splitNumber: 3, axisLabel: { ...AXIS_LABEL, formatter: (v: number) => fmtNum(v, t.unit === "%" ? "%" : null, t.currency) }, splitLine: SPLIT },
    series: [
      { name: `${t.metric} (${t.agg})`, type: "line", data: t.points.map((p: any) => p.v), smooth: 0.3, symbol: "none", connectNulls: true, lineStyle: { color: "#2f8cff", width: 1.6 }, areaStyle: { color: grad("rgba(47,140,255,.3)", "rgba(47,140,255,0)") } },
      { name: `${t.ma_window}-period moving avg`, type: "line", data: t.points.map((p: any) => p.ma), smooth: 0.3, symbol: "none", lineStyle: { color: "#f59e0b", width: 2, shadowColor: "#f59e0b", shadowBlur: 6 } },
    ],
  };
  const tr = t.trend;
  const col = tr.direction === "increasing" ? "up" : tr.direction === "decreasing" ? "down" : "flat";
  return (
    <div className="stack" style={{ gap: 8 }}>
      <ChartPanel title={`${t.label} (${t.agg === "sum" ? "total" : "average"} per period)`} icon={<I.chart className="pi" style={{ color: "#2f8cff" }} />} option={opt} style={{ height: 270 }}
        right={<span className={`pill ${tr.direction === "stable" ? "gray" : "blue"}`}>{tr.direction}</span>} />
      <div className="card small" style={{ padding: "10px 14px" }}>
        <span className={col}>{tr.direction === "insufficient data" ? "Insufficient data" : `${tr.direction[0].toUpperCase()}${tr.direction.slice(1)}`}</span>
        {tr.change_over_window_pct !== null && tr.change_over_window_pct !== undefined && <> · change over window {tr.change_over_window_pct > 0 ? "+" : ""}{tr.change_over_window_pct.toFixed(1)}%</>}
        {tr.kendall_tau !== undefined && <> · Kendall τ {tr.kendall_tau.toFixed(2)} ({sig(tr.p_value)}) · Theil-Sen slope {fmtNum(tr.slope_per_period)} / period · volatility {tr.volatility}</>}
        <> · first half avg {f(t.first_half_mean)} → second half {f(t.second_half_mean)}</>
        {t.seasonality && <> · seasonality (period {t.seasonality.period}): {t.seasonality.seasonal ? `detected (ACF ${t.seasonality.acf_at_period?.toFixed(2)})` : "not detected"}</>}
      </div>
    </div>
  );
}

export default function Trends() {
  return (
    <div className="page">
      <PageHead title="Trends" icon={<I.bars style={{ width: 24, height: 24, color: "var(--blue)" }} />} />
      <NeedData>{(a) => !a.trends.length ? (
        <div className="card"><Empty>{a.dataset.time_column ? "No numeric parameters to trend." : "This dataset has no date/time column, so time trends cannot be computed. See Analytics for distributions and relationships instead."}</Empty></div>
      ) : (
        <>
          <p className="muted small" style={{ marginTop: -6 }}>Trend direction uses the Mann-Kendall test (α = 0.05) with a Theil-Sen slope on {a.dataset.frequency} aggregates of “{a.dataset.time_column}”. A trend is reported only when statistically significant and ≥2% over the window.</p>
          <div className="grid2">{a.trends.map((t: any) => <TrendCard key={t.metric} t={t} freq={a.dataset.frequency} />)}</div>
        </>
      )}</NeedData>
    </div>
  );
}
