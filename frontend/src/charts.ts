import { AXIS_LABEL, SPLIT, TOOLTIP, grad } from "./components/EChart";
import { fmtDate, fmtNum } from "./api";

export const PAL = ["#2f8cff", "#a855f7", "#22c55e", "#f59e0b", "#22d3ee", "#f472b6", "#facc15", "#60a5fa"];
export const unitFmt = (unit?: string | null, currency?: string | null) => (v: number) => fmtNum(v, unit, currency);
const axisUnit = (v: number, unit?: string | null, currency?: string | null) => {
  const s = fmtNum(v, null, currency);
  return unit && unit !== "%" ? `${s}${unit.length <= 3 ? unit : ""}` : unit === "%" ? `${s}%` : s;
};

/** Main trend & forecast chart (actual area + dashed forecast + prediction band + badge). */
export function trendOption(tr: any, opts: { compact?: boolean; zoom?: boolean } = {}) {
  const freq = tr.frequency;
  const actual = tr.series as { t: string; v: number | null }[];
  const fc = tr.forecast?.available ? (tr.forecast.forecast as any[]) : [];
  const x = [...actual.map((p) => p.t), ...fc.map((p) => p.t)];
  const n = actual.length;
  const lastActual = [...actual].reverse().find((p) => p.v !== null);
  const pad = (arr: (number | null)[], before: number) => [...Array(before).fill(null), ...arr];
  const fcLine = fc.length ? pad([lastActual?.v ?? null, ...fc.map((p) => p.yhat)], n - 1) : [];
  const lo = fc.length ? pad([lastActual?.v ?? null, ...fc.map((p) => p.lo80)], n - 1) : [];
  const band = fc.length ? pad([0, ...fc.map((p) => p.hi80 - p.lo80)], n - 1) : [];
  const hi = fc.length ? pad([lastActual?.v ?? null, ...fc.map((p) => p.hi80)], n - 1) : [];
  const f = unitFmt(tr.unit, tr.currency);
  const last = fc[fc.length - 1];
  return {
    grid: { left: opts.compact ? 48 : 64, right: 20, top: 34, bottom: 30 },
    tooltip: {
      ...TOOLTIP, trigger: "axis", axisPointer: { type: "line", lineStyle: { color: "rgba(150,180,255,.35)" } },
      formatter: (ps: any[]) => {
        const i = ps[0].dataIndex;
        const head = `<b>${fmtDate(x[i], freq)}${freq === "daily" || freq === "weekly" ? " " + new Date(x[i]).getFullYear() : ""}</b>`;
        if (i < n) return `${head}<br/>Actual ${tr.metric}: <b>${f(actual[i].v as number)}</b>`;
        const p = fc[i - n];
        return `${head}<br/>Forecast: <b>${f(p.yhat)}</b><br/><span style="color:#c4b5fd">80% PI: ${f(p.lo80)} – ${f(p.hi80)}</span><br/><span style="color:#9aa5ba">95% PI: ${f(p.lo95)} – ${f(p.hi95)}</span>`;
      },
    },
    dataZoom: opts.zoom === false ? [] : [{ type: "inside", zoomOnMouseWheel: "shift", moveOnMouseMove: true, moveOnMouseWheel: false }],
    xAxis: {
      type: "category", data: x, boundaryGap: false, axisLine: { show: false }, axisTick: { show: false },
      axisLabel: { ...AXIS_LABEL, margin: 12, hideOverlap: true, formatter: (v: string) => fmtDate(v, freq), interval: Math.max(0, Math.floor(x.length / 5) - 1) },
      splitLine: { show: true, interval: Math.max(0, Math.floor(x.length / 5) - 1), lineStyle: { color: "rgba(120,140,180,.13)" } },
    },
    yAxis: { type: "value", scale: (() => { const v = actual.map((p) => p.v).filter((x): x is number => x !== null); const mn = Math.min(...v), mx = Math.max(...v); return mn < 0 || (mx > 0 && (mx - mn) / mx < 0.3); })(), splitNumber: 4, axisLabel: { ...AXIS_LABEL, formatter: (v: number) => axisUnit(v, tr.unit, tr.currency) }, splitLine: SPLIT },
    series: [
      { name: "Actual", type: "line", data: [...actual.map((p) => p.v), ...Array(fc.length).fill(null)], smooth: 0.35, symbol: "none", connectNulls: true,
        lineStyle: { color: "#2f8cff", width: 2.2, shadowColor: "rgba(47,140,255,.6)", shadowBlur: 8 },
        areaStyle: { color: grad("rgba(47,140,255,.45)", "rgba(47,140,255,.02)") } },
      ...(fc.length ? [
        { name: "lo", type: "line", data: lo, stack: "band", symbol: "none", lineStyle: { opacity: 0 }, silent: true },
        { name: "band", type: "line", data: band, stack: "band", symbol: "none", lineStyle: { opacity: 0 }, areaStyle: { color: "rgba(168,85,247,.28)" }, silent: true },
        { name: "hi", type: "line", data: hi, symbol: "none", lineStyle: { color: "#c084fc", width: 1.4, type: "dashed", opacity: 0.85 }, silent: true },
        { name: "lo2", type: "line", data: lo, symbol: "none", lineStyle: { color: "#c084fc", width: 1.4, type: "dashed", opacity: 0.85 }, silent: true },
        { name: "Forecast", type: "line", data: fcLine, symbol: "circle", symbolSize: (v: any, p: any) => (p.dataIndex === n - 1 || p.dataIndex === x.length - 1 ? 7 : 0),
          itemStyle: { color: "#e9d5ff", borderColor: "#c084fc" }, lineStyle: { color: "#d8b4fe", width: 2, type: "dashed" },
          markPoint: last ? {
            symbol: "roundRect", symbolSize: [Math.max(58, f(last.yhat).length * 8.4), 24], symbolOffset: [-Math.max(58, f(last.yhat).length * 8.4) / 2 + 4, -18],
            itemStyle: { color: "#1b3f8a", borderColor: "#3b82f6", borderWidth: 1 },
            label: { color: "#fff", fontWeight: 600, fontSize: 13, formatter: () => f(last.yhat) },
            data: [{ coord: [x.length - 1, last.hi80] }],
          } : undefined },
      ] : []),
    ],
  };
}

export function sparkOption(values: number[], color: string) {
  return {
    animation: false,
    grid: { left: 0, right: 0, top: 6, bottom: 0 },
    xAxis: { type: "category", show: false, boundaryGap: false, data: values.map((_, i) => i) },
    yAxis: { type: "value", show: false, scale: true },
    series: [{ type: "line", data: values, smooth: 0.4, symbol: "none", lineStyle: { color, width: 2, shadowColor: color, shadowBlur: 10 },
      areaStyle: { color: grad(color + "55", color + "00") } }],
  };
}

export function barsOption(labels: string[], series: { name: string; values: (number | null)[]; displays?: string[]; color: string; color2: string; unit?: string | null; currency?: string | null; axis?: number }[], opts: { yAxes?: number; showRight?: boolean; labelTop?: boolean; xFmt?: (s: string) => string; grid?: any; barWidth?: number } = {}) {
  return {
    grid: opts.grid || { left: 46, right: opts.showRight ? 46 : 14, top: 26, bottom: 26 },
    tooltip: { ...TOOLTIP, trigger: "axis", axisPointer: { type: "shadow", shadowStyle: { color: "rgba(47,140,255,.06)" } },
      valueFormatter: undefined,
      formatter: (ps: any[]) => `<b>${labels[ps[0].dataIndex]}</b>` + ps.map((p) => `<br/>${p.marker}${p.seriesName}: <b>${series[p.seriesIndex].displays?.[p.dataIndex] ?? fmtNum(p.value)}</b>`).join("") },
    xAxis: { type: "category", data: labels, axisLine: { lineStyle: { color: "rgba(120,140,180,.25)" } }, axisTick: { show: false },
      axisLabel: { ...AXIS_LABEL, interval: 0, hideOverlap: true, formatter: opts.xFmt || ((s: string) => (s.length > 14 ? s.slice(0, 13) + "…" : s)) } },
    yAxis: Array.from({ length: opts.yAxes || 1 }, (_, k) => ({
      type: "value", show: k === 0 || !!opts.showRight, splitNumber: 3, splitLine: k === 0 ? SPLIT : { show: false },
      axisLabel: { ...AXIS_LABEL, formatter: (v: number) => fmtNum(v, series.find((s) => (s.axis || 0) === k)?.unit === "%" ? "%" : null, series.find((s) => (s.axis || 0) === k)?.currency) },
    })),
    series: series.map((s) => ({
      name: s.name, type: "bar", data: s.values, yAxisIndex: s.axis || 0, barWidth: opts.barWidth ?? (series.length > 1 ? "28%" : "42%"), barGap: "8%",
      itemStyle: { color: grad(s.color, s.color2), borderRadius: [2, 2, 0, 0], shadowColor: s.color + "66", shadowBlur: 6 },
      label: opts.labelTop === false ? { show: false } : { show: true, position: "top", distance: 3, color: "#eef2f9", fontSize: 11.5, fontWeight: 500,
        formatter: (p: any) => (series.length > 1 ? fmtNum(p.value, s.unit === "%" ? "%" : null, s.currency, Math.abs(p.value) < 1000 ? 1 : undefined) : s.displays?.[p.dataIndex] ?? fmtNum(p.value)) },
    })),
  };
}
