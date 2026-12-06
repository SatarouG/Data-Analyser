"""AI Data Assistant.

Answers are computed by the mathematical engine (pandas / SciPy / statsmodels) from
the user's actual dataset. A deterministic intent parser maps questions to engine
computations. When an Anthropic API key is configured AND the user has consented to
external processing, an LLM is used only to (a) choose which engine tools to call and
(b) phrase the answer — it receives aggregated tool results, never the raw file, and
is instructed not to introduce numbers that are not in those results.
"""
from __future__ import annotations

import difflib
import json
import logging
import re

import numpy as np
import pandas as pd
from scipy import stats as sps

from . import config
from .engine import timeseries as ts
from .engine.format import fmt_num

log = logging.getLogger("assistant")


class DataContext:
    def __init__(self, df: pd.DataFrame, infos, analysis: dict):
        self.df, self.infos, self.a = df, infos, analysis
        self.tcol = analysis["dataset"]["time_column"]
        self.num = [c for c, i in infos.items() if i.kind == "numeric"]
        self.cat = [c for c, i in infos.items() if i.kind in ("categorical", "boolean")]

    def fmt(self, c, v):
        i = self.infos.get(c)
        return fmt_num(v, i.unit if i else None, i.currency if i else None)

    def agg(self, c):
        return "sum" if self.infos[c].additive else "mean"


# ------------------------------------------------------------------ column matching
def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9%]+", " ", s.lower()).strip()


def find_columns(q: str, cols: list[str]) -> list[str]:
    """Columns mentioned in the question, in order of appearance."""
    nq = " " + _norm(q) + " "
    hits = []
    for c in sorted(cols, key=lambda x: -len(x)):
        nc = _norm(c)
        base = re.sub(r"\s*\(.*?\)\s*", " ", c)
        nb = _norm(base)
        pos = -1
        for cand in {nc, nb}:
            if cand and f" {cand} " in nq:
                pos = nq.index(f" {cand} ")
                break
        if pos < 0 and nb:
            toks = nb.split()
            words = nq.split()
            # fuzzy token match for single-word names (e.g. "salaries" -> "salary")
            if len(toks) == 1 and len(toks[0]) >= 4:
                m = difflib.get_close_matches(toks[0], words, n=1, cutoff=0.82)
                if m:
                    pos = nq.index(" " + m[0] + " ")
            elif len(toks) > 1 and all(difflib.get_close_matches(t, words, n=1, cutoff=0.85) for t in toks if len(t) > 2):
                pos = min(nq.find(difflib.get_close_matches(t, words, n=1, cutoff=0.85)[0]) for t in toks if len(t) > 2)
        if pos >= 0 and not any(_norm(c) in _norm(h) for _, h in hits):
            hits.append((pos, c))
    hits.sort()
    return [c for _, c in hits]


def find_values(q: str, ctx: DataContext) -> list[tuple[str, str]]:
    nq = " " + _norm(q) + " "
    out = []
    for c in ctx.cat:
        if ctx.infos[c].unique > 500:
            continue
        for v in ctx.df[c].dropna().astype(str).unique():
            nv = _norm(v)
            if len(nv) >= 2 and f" {nv} " in nq:
                out.append((c, v))
    return out


# ------------------------------------------------------------------ engine tools
def tool_rank(ctx, metric: str | None, by: str, order: str = "desc", agg: str | None = None, n: int = 5) -> dict:
    if metric is None:
        g = ctx.df[by].astype("string").value_counts()
        g = g if order == "desc" else g.sort_values()
        rows = [{"group": str(k), "value": int(v), "display": f"{v:,} records"} for k, v in g.head(n).items()]
        return {"tool": "rank", "by": by, "metric": "record count", "agg": "count", "rows": rows, "groups": int(g.size)}
    agg = agg or ctx.agg(metric)
    g = ctx.df.groupby(by, observed=True)[metric].agg(agg).dropna().sort_values(ascending=(order == "asc"))
    tot = ctx.df[metric].sum()
    rows = [{"group": str(k), "value": float(v), "display": ctx.fmt(metric, v),
             "share_pct": float(v / tot * 100) if agg == "sum" and tot else None} for k, v in g.head(n).items()]
    return {"tool": "rank", "by": by, "metric": metric, "agg": agg, "rows": rows, "groups": int(g.size)}


def tool_stat(ctx, metric: str, stat: str, filt: list[tuple[str, str]] | None = None) -> dict:
    d = ctx.df
    for c, v in filt or []:
        d = d[d[c].astype(str) == v]
    s = d[metric].dropna()
    if s.empty:
        return {"tool": "stat", "metric": metric, "stat": stat, "value": None, "n": 0}
    fn = {"mean": s.mean, "sum": s.sum, "median": s.median, "min": s.min, "max": s.max, "std": s.std, "count": s.count}[stat]
    v = float(fn())
    return {"tool": "stat", "metric": metric, "stat": stat, "value": v, "display": ctx.fmt(metric, v) if stat != "count" else f"{int(v):,}",
            "n": int(s.size), "filter": [f"{c} = {v}" for c, v in (filt or [])]}


def tool_corr(ctx, a: str, b: str) -> dict:
    sub = ctx.df[[a, b]].dropna()
    if len(sub) < 5 or sub[a].std() == 0 or sub[b].std() == 0:
        return {"tool": "correlation", "a": a, "b": b, "available": False}
    pr = sps.pearsonr(sub[a], sub[b])
    sr = sps.spearmanr(sub[a], sub[b])
    slope, inter = np.polyfit(sub[a], sub[b], 1)
    r = float(pr.statistic)
    strength = ("very strong" if abs(r) >= .8 else "strong" if abs(r) >= .6 else "moderate" if abs(r) >= .4 else "weak" if abs(r) >= .2 else "negligible")
    return {"tool": "correlation", "a": a, "b": b, "available": True, "pearson": r, "pearson_p": float(pr.pvalue),
            "spearman": float(sr.statistic), "spearman_p": float(sr.pvalue), "n": int(len(sub)), "slope": float(slope),
            "strength": strength, "direction": "positive" if r > 0 else "negative"}


def tool_trend(ctx, metric: str) -> dict:
    if ctx.tcol is None:
        return {"tool": "trend", "metric": metric, "available": False, "reason": "The dataset has no date/time column."}
    rule = ts.display_rule(ctx.df[ctx.tcol], ts.detect_frequency(ctx.df[ctx.tcol])[0], 400)
    s = ts.aggregate(ctx.df, ctx.tcol, [metric], rule, {metric: ctx.agg(metric)})[metric]
    t = ts.trend_test(s.to_numpy())
    half = len(s) // 2
    return {"tool": "trend", "metric": metric, "available": True, "frequency": ts.rule_meta(rule)[0], "test": t,
            "first": ctx.fmt(metric, s.dropna().iloc[0]) if s.notna().any() else None,
            "last": ctx.fmt(metric, s.dropna().iloc[-1]) if s.notna().any() else None,
            "first_half_mean": ctx.fmt(metric, s.iloc[:half].mean()), "second_half_mean": ctx.fmt(metric, s.iloc[half:].mean()),
            "peak": ctx.fmt(metric, s.max()), "peak_at": str(s.idxmax().date()) if s.notna().any() else None,
            "series": [{"t": a.isoformat(), "v": None if pd.isna(b) else float(b)} for a, b in s.items()][-60:]}


def tool_forecast(ctx, metric: str) -> dict:
    if ctx.tcol is None:
        return {"tool": "forecast", "metric": metric, "available": False, "reason": "The dataset has no date/time column, so no time-series forecast is possible."}
    tr = ctx.a.get("trend") or {}
    if tr.get("metric") == metric and tr.get("forecast"):
        fc = tr["forecast"]
    else:
        base, _, _ = ts.detect_frequency(ctx.df[ctx.tcol])
        rule = ts.display_rule(ctx.df[ctx.tcol], base, 400)
        _, m = ts.rule_meta(rule)
        s = ts.aggregate(ctx.df, ctx.tcol, [metric], rule, {metric: ctx.agg(metric)})[metric]
        fc = ts.forecast_series(s, rule, m, time_budget_s=25)
    return {"tool": "forecast", "metric": metric, **fc}


# ------------------------------------------------------------------ deterministic answering
def _pick_metric(ctx, cols):
    for c in cols:
        if c in ctx.num:
            return c
    return None


def _pick_cat(ctx, cols, q):
    for c in cols:
        if c in ctx.cat:
            return c
    m = re.search(r"\b(?:by|per|which|each|what)\s+([a-z][a-z0-9 _%-]{2,30})", q.lower())
    if m:
        cand = find_columns(m.group(1), ctx.cat)
        if cand:
            return cand[0]
    return None


def answer_deterministic(ctx: DataContext, q: str) -> dict:
    ql = q.lower().strip()
    a = ctx.a
    cols = find_columns(q, list(ctx.infos))
    metric = _pick_metric(ctx, cols)
    cat = _pick_cat(ctx, cols, q)
    vals = find_values(q, ctx)
    primary = a["dataset"]["primary_measure"]

    # executive summary / overview
    if re.search(r"executive|summar|overview|describe (the |this )?data|tell me about|what is (in )?(this|the) data", ql) and not metric:
        return executive_summary(ctx)
    if re.search(r"\bcolumns?\b|fields|schema|parameters? (are|in)|what data", ql) and not metric:
        rows = [f"• **{i['name']}** — {i['kind']}" + (f" ({i['unit']})" if i.get('unit') else "") for i in a["profile"]["column_info"]]
        return {"answer": f"The dataset has {a['profile']['rows']:,} rows and {a['profile']['columns']} columns:\n" + "\n".join(rows[:40]), "insights": []}
    if re.search(r"anomal|outlier|unusual|spike|alert|abnormal", ql):
        items = a["alerts"]["items"]
        if metric:
            items = [x for x in items if x.get("column") and metric in x["column"]]
        if not items:
            return {"answer": "No significant anomalies were detected" + (f" in {metric}." if metric else ".") + " (Robust z-score/IQR, rolling-residual and Isolation Forest/LOF/PCA consensus checks.)", "insights": []}
        lines = [f"• [{x['severity'].upper()}] {x['category']} — {x['column'] or 'dataset'}"
                 + (f" @ {x['timestamp'][:16].replace('T', ' ')}" if x.get('timestamp') else (f" (row {x['row']})" if x.get('row') else ""))
                 + f": {x['explanation']}" for x in items[:6]]
        c = a["alerts"]["counts"]
        return {"answer": f"{len(items)} anomalies flagged ({c['high']} high, {c['medium']} medium, {c['low']} low). Top items:\n" + "\n".join(lines)
                + "\n\nThese are statistical anomalies, not confirmed faults.", "insights": []}
    if re.search(r"correlat|relationship|related|associat", ql):
        nums = [c for c in cols if c in ctx.num]
        if len(nums) >= 2:
            r = tool_corr(ctx, nums[0], nums[1])
            if not r["available"]:
                return {"answer": f"Correlation between {nums[0]} and {nums[1]} cannot be determined (too few paired values or no variation).", "insights": []}
            return {"answer": (f"{r['a']} and {r['b']} have a **{r['strength']} {r['direction']}** linear correlation: Pearson r = {r['pearson']:.3f} "
                               f"(p = {r['pearson_p']:.2g}), Spearman ρ = {r['spearman']:.3f}, n = {r['n']:,}. "
                               f"On average {r['b']} changes by {fmt_num(r['slope'])} per unit of {r['a']}. "
                               "Correlation does not establish causation."), "insights": [], "facts": r}
        top = a["correlations"].get("top_pairs", [])[:5] if a["correlations"].get("available") else []
        if not top:
            return {"answer": "Correlation analysis needs at least two numeric columns, which this dataset does not have.", "insights": []}
        return {"answer": "Strongest relationships in the data:\n" + "\n".join(f"• {p['a']} × {p['b']}: r = {p['pearson']:.2f} ({p['strength']})" for p in top)
                + "\n\nCorrelation does not establish causation.", "insights": []}
    if re.search(r"forecast|predict|projection|will .* (increase|decrease|rise|fall|grow)|next (week|month|quarter|year|period)|future", ql):
        m = metric or primary
        if not m:
            return {"answer": "There is no numeric measure to forecast in this dataset.", "insights": []}
        fc = tool_forecast(ctx, m)
        if not fc.get("available"):
            return {"answer": f"A forecast for {m} cannot be produced: {fc.get('reason')}", "insights": []}
        last = fc["forecast"][-1]
        first = fc["forecast"][0]
        met = fc["metrics"]
        acc = f"walk-forward MAE {ctx.fmt(m, met['mae'])}, MASE {met['mase']:.2f}" + (f", sMAPE {met['smape']:.1f}%" if met.get("smape") is not None else "")
        return {"answer": (f"**{m} forecast ({fc['frequency']}, {fc['horizon']} periods)** using **{fc['model']}**, selected from "
                           f"{sum(1 for b in fc['leaderboard'] if b['status'] == 'ok')} candidates by rolling-origin validation ({acc}).\n"
                           f"• Next period: {ctx.fmt(m, first['yhat'])} (80% PI {ctx.fmt(m, first['lo80'])} – {ctx.fmt(m, first['hi80'])})\n"
                           f"• End of horizon ({last['t'][:10]}): {ctx.fmt(m, last['yhat'])} (80% PI {ctx.fmt(m, last['lo80'])} – {ctx.fmt(m, last['hi80'])})\n"
                           + (f"• Held-out 80% interval coverage: {fc['interval_coverage_80_pct']:.0f}%\n" if fc.get('interval_coverage_80_pct') is not None else "")
                           + "Limitations: " + " ".join(fc["limitations"])), "insights": [], "chart": {"type": "forecast", "metric": m, "forecast": fc["forecast"]}}
    if re.search(r"trend|over time|increas|decreas|growth|grow|changing|change over", ql):
        m = metric or primary
        if not m:
            return {"answer": "There is no numeric measure to analyse for trends.", "insights": []}
        t = tool_trend(ctx, m)
        if not t["available"]:
            return {"answer": f"A time trend for {m} cannot be determined: {t['reason']}", "insights": []}
        tt = t["test"]
        if tt["direction"] == "insufficient data":
            return {"answer": f"There are too few time periods to test a trend in {m}.", "insights": []}
        return {"answer": (f"**{m}** ({t['frequency']} {ctx.agg(m)}) is **{tt['direction']}**"
                           + (f" — {tt['change_over_window_pct']:+.1f}% over the period" if tt.get("change_over_window_pct") is not None else "")
                           + f" (Mann-Kendall τ = {tt['kendall_tau']:.2f}, p = {tt['p_value']:.2g}; Theil-Sen slope {fmt_num(tt['slope_per_period'])} per period). "
                           f"First-half average {t['first_half_mean']} vs second-half {t['second_half_mean']}; peak {t['peak']} on {t['peak_at']}. "
                           f"Volatility is {tt['volatility']}."), "insights": [], "chart": {"type": "line", "metric": m, "series": t["series"]}}
    rank_kw = re.search(r"highest|lowest|most|least|top|bottom|best|worst|largest|smallest|biggest|max|min|rank|which", ql)
    if rank_kw and (cat or (ctx.cat and not metric)):
        by = cat or a["dataset"]["categories"][0] if (cat or a["dataset"]["categories"]) else None
        if by:
            order = "asc" if re.search(r"lowest|least|bottom|worst|smallest|min", ql) else "desc"
            agg = "mean" if re.search(r"average|avg|mean|per ", ql) else ("sum" if re.search(r"total|sum|overall", ql) else None)
            binc = next((c for c in cols if c in ctx.cat and c != by and ctx.infos[c].unique == 2), None)
            if binc and not metric:
                from .engine.analyze import POSITIVE_CLASS
                sv = ctx.df[binc].dropna()
                pos = next((v for v in sv.unique() if str(v).strip().lower() in POSITIVE_CLASS), sv.mode().iloc[0])
                g = ctx.df.dropna(subset=[binc]).groupby(by, observed=True)[binc].apply(lambda x: float((x == pos).mean() * 100))
                g = g.sort_values(ascending=(order == "asc"))
                cnt = ctx.df.groupby(by, observed=True)[binc].count()
                lines = "\n".join(f"{k + 1}. {i}: {v:.1f}% ({int(cnt[i]):,} records)" for k, (i, v) in enumerate(g.head(6).items()))
                word = "highest" if order == "desc" else "lowest"
                return {"answer": f"**{g.index[0]}** has the {word} {binc} rate ({binc} = '{pos}'): {g.iloc[0]:.1f}% vs {float((sv == pos).mean() * 100):.1f}% overall.\n{lines}",
                        "insights": [], "chart": {"type": "bar", "labels": [str(x) for x in g.head(6).index], "values": [float(v) for v in g.head(6)]}}
            m = metric if metric != by else None
            if m is None and re.search(r"revenue|sales|profit|cost|power|salary|amount|value", ql):
                m = primary
            r = tool_rank(ctx, m, by, order, agg)
            if not r["rows"]:
                return {"answer": f"No values available to rank {by}.", "insights": []}
            top = r["rows"][0]
            word = "highest" if order == "desc" else "lowest"
            lines = "\n".join(f"{k + 1}. {x['group']}: {x['display']}" + (f" ({x['share_pct']:.1f}% of total)" if x.get("share_pct") else "") for k, x in enumerate(r["rows"]))
            return {"answer": f"**{top['group']}** has the {word} {(r['agg'] + ' ') if r['agg'] != 'count' else ''}{r['metric']} by {by} ({top['display']}). Ranking across {r['groups']} groups:\n{lines}",
                    "insights": [], "chart": {"type": "bar", "labels": [x["group"] for x in r["rows"]], "values": [x["value"] for x in r["rows"]]}}
    stat_map = [("average|avg|mean", "mean"), ("total|sum|overall", "sum"), ("median", "median"), ("maximum|max|highest|peak", "max"),
                ("minimum|min|lowest", "min"), ("std|standard deviation|variability|spread", "std"), ("how many|count|number of", "count")]
    if metric:
        stat = next((s for rx, s in stat_map if re.search(rx, ql)), None)
        if cat and not stat:
            r = tool_rank(ctx, metric, cat, "desc")
            lines = "\n".join(f"• {x['group']}: {x['display']}" for x in r["rows"])
            return {"answer": f"{r['agg'].title()} of {metric} by {cat}:\n{lines}", "insights": []}
        if stat:
            if cat and stat in ("mean", "sum", "median"):
                r = tool_rank(ctx, metric, cat, "desc", stat)
                lines = "\n".join(f"• {x['group']}: {x['display']}" for x in r["rows"])
                return {"answer": f"{stat.title()} of {metric} by {cat}:\n{lines}", "insights": []}
            filt = [v for v in vals if v[0] != metric][:2]
            r = tool_stat(ctx, metric, stat, filt)
            if r["value"] is None:
                return {"answer": f"No values of {metric} match that request.", "insights": []}
            f = f" for {', '.join(r['filter'])}" if r["filter"] else ""
            return {"answer": f"The {stat} of **{metric}**{f} is **{r['display']}** (computed over {r['n']:,} values).", "insights": []}
        st = ctx.infos[metric].stats
        if len(vals) >= 2 and vals[0][0] == vals[1][0]:
            c = vals[0][0]
            parts = [f"• {v}: {ctx.fmt(metric, ctx.df.loc[ctx.df[c].astype(str) == v, metric].agg(ctx.agg(metric)))} ({ctx.agg(metric)})" for _, v in vals[:4]]
            return {"answer": f"Comparison of {metric} across {c}:\n" + "\n".join(parts), "insights": []}
        return {"answer": (f"**{metric}** summary: mean {ctx.fmt(metric, st['mean'])}, median {ctx.fmt(metric, st['median'])}, "
                           f"min {ctx.fmt(metric, st['min'])}, max {ctx.fmt(metric, st['max'])}, std {ctx.fmt(metric, st['std'])}, "
                           f"total {ctx.fmt(metric, st['sum'])} across {st['count']:,} values ({ctx.infos[metric].missing:,} missing)."), "insights": []}
    if cat and re.search(r"how many|count|number of|distribution|breakdown|split", ql):
        r = tool_rank(ctx, None, cat, "desc", n=10)
        return {"answer": f"{cat} has {r['groups']} distinct values. Breakdown:\n" + "\n".join(f"• {x['group']}: {x['display']}" for x in r["rows"]), "insights": []}
    if re.search(r"how many (rows|records)|row count|size of", ql):
        return {"answer": f"The dataset (current selection) has {len(ctx.df):,} rows and {len(ctx.infos)} columns.", "insights": []}
    if re.search(r"kpi|card|metric.*mean|explain", ql):
        lines = [f"• **{k['label']}** = {k['display']}: {k['explanation']}" + (f" Change {k['delta_pct']:+.1f}% {k['delta_label']}." if k.get("delta_pct") is not None else "") for k in a["kpis"]]
        return {"answer": "The KPI cards were selected automatically from this dataset:\n" + "\n".join(lines), "insights": []}
    if re.search(r"recommend|suggest|optimi|improve|what should", ql):
        return recommendations(ctx)
    return {"answer": ("I couldn't map that question to columns in this dataset. I can compute rankings (\"which <category> has the highest <measure>\"), "
                       "statistics (\"average <measure> for <value>\"), trends, forecasts, correlations, anomalies and summaries. "
                       f"Columns available: {', '.join(list(ctx.infos)[:15])}{'…' if len(ctx.infos) > 15 else ''}."), "insights": []}


def executive_summary(ctx: DataContext) -> dict:
    a = ctx.a
    d = a["dataset"]
    p = a["profile"]
    parts = [f"**Dataset:** {d['name']} ({d['sheet']}) — {p['rows']:,} rows × {p['columns']} columns; data-quality score {p['quality_score']}/100."]
    if d["time_column"]:
        parts.append(f"**Period:** {d['time_range']['min'][:10]} to {d['time_range']['max'][:10]} ({d['frequency']} aggregation).")
    parts.append("**Headline KPIs:** " + "; ".join(f"{k['label']} {k['display']}" + (f" ({k['delta_pct']:+.1f}%)" if k.get('delta_pct') is not None else "") for k in a["kpis"]) + ".")
    tr = a["trend"]
    if tr.get("kind") == "forecast":
        t = tr["trend"]
        if t.get("direction") not in (None, "insufficient data"):
            parts.append(f"**Trend:** {tr['metric']} is {t['direction']}" + (f" ({t['change_over_window_pct']:+.1f}% over the period)." if t.get('change_over_window_pct') is not None else "."))
        fc = tr["forecast"]
        if fc.get("available"):
            last = fc["forecast"][-1]
            parts.append(f"**Outlook:** {fc['model']} projects {ctx.fmt(tr['metric'], last['yhat'])} at {last['t'][:10]} (80% PI {ctx.fmt(tr['metric'], last['lo80'])}–{ctx.fmt(tr['metric'], last['hi80'])}); validation MASE {fc['metrics']['mase']:.2f}.")
    di = a["distribution"]
    if di.get("kind") == "donut" and di.get("category"):
        parts.append(f"**Composition:** {di['items'][0]['label']} is the largest {di['category']} ({di['items'][0]['pct']:.1f}% {di['basis']}).")
    c = a["alerts"]["counts"]
    parts.append(f"**Risks:** {c['high']} high / {c['medium']} medium anomalies; {len(p['quality_issues'])} data-quality notes.")
    if a["correlations"].get("available") and a["correlations"]["top_pairs"]:
        tp = a["correlations"]["top_pairs"][0]
        parts.append(f"**Relationships:** strongest association {tp['a']} × {tp['b']} (r = {tp['pearson']:.2f}).")
    rec = recommendations(ctx)["answer"]
    return {"answer": "\n".join(parts) + "\n\n" + rec, "insights": []}


def recommendations(ctx: DataContext) -> dict:
    a = ctx.a
    recs = []
    c = a["alerts"]["counts"]
    if c["high"]:
        recs.append(f"Investigate the {c['high']} high-severity anomalies first (Alerts & Events) to confirm whether they are data errors or real events.")
    for q in a["profile"]["quality_issues"][:2]:
        if q["severity"] != "low":
            recs.append(f"Data quality — {q['type']} in {q['column'] or 'the dataset'}: {q['detail']}")
    for t in a.get("trends", [])[:3]:
        tt = t["trend"]
        if tt.get("direction") in ("increasing", "decreasing") and tt.get("change_over_window_pct") is not None and abs(tt["change_over_window_pct"]) > 5:
            recs.append(f"{t['metric']} is {tt['direction']} ({tt['change_over_window_pct']:+.1f}%); plan capacity/budget against the forecast range rather than the point estimate.")
    if a.get("optimization"):
        o = a["optimization"][0]
        s = o["solution"]
        if s.get("improvement_pct") is not None:
            recs.append(f"Optimisation model suggests re-allocating resources could raise the objective by {s['improvement_pct']:.1f}% under its stated linear assumptions (see Analytics → Optimisation).")
    if a.get("target_suggestion"):
        recs.append(f"Use the Analytics → Machine Learning panel to see which factors drive {a['target_suggestion']['column']}.")
    if not recs:
        recs.append("No pressing issues were detected; monitor KPIs and re-run the analysis as new data arrives.")
    return {"answer": "**Recommendations (data-driven):**\n" + "\n".join(f"• {r}" for r in recs[:5]), "insights": []}


# ------------------------------------------------------------------ optional LLM layer
LLM_TOOLS = [
    {"name": "rank_groups", "description": "Aggregate a numeric metric by a categorical column and rank groups. metric may be null to rank by record count.",
     "input_schema": {"type": "object", "properties": {"metric": {"type": ["string", "null"]}, "by": {"type": "string"},
                                                        "order": {"type": "string", "enum": ["desc", "asc"]}, "agg": {"type": ["string", "null"], "enum": ["sum", "mean", "median", "max", "min", "count", None]}},
                      "required": ["by"]}},
    {"name": "column_stat", "description": "Compute a statistic of a numeric column, optionally filtered by categorical equality filters.",
     "input_schema": {"type": "object", "properties": {"metric": {"type": "string"}, "stat": {"type": "string", "enum": ["mean", "sum", "median", "min", "max", "std", "count"]},
                                                        "filters": {"type": "array", "items": {"type": "object", "properties": {"column": {"type": "string"}, "value": {"type": "string"}}}}},
                      "required": ["metric", "stat"]}},
    {"name": "correlation", "description": "Pearson and Spearman correlation between two numeric columns.",
     "input_schema": {"type": "object", "properties": {"a": {"type": "string"}, "b": {"type": "string"}}, "required": ["a", "b"]}},
    {"name": "trend", "description": "Mann-Kendall trend test and summary of a numeric column over time.",
     "input_schema": {"type": "object", "properties": {"metric": {"type": "string"}}, "required": ["metric"]}},
    {"name": "forecast", "description": "Validated time-series forecast with prediction intervals for a numeric column.",
     "input_schema": {"type": "object", "properties": {"metric": {"type": "string"}}, "required": ["metric"]}},
]


def _run_tool(ctx, name, args):
    def col(x, pool):
        if x in pool:
            return x
        m = difflib.get_close_matches(x or "", pool, n=1, cutoff=0.6)
        if not m:
            raise ValueError(f"Unknown column '{x}'. Available: {pool[:30]}")
        return m[0]
    if name == "rank_groups":
        r = tool_rank(ctx, col(args["metric"], ctx.num) if args.get("metric") else None, col(args["by"], ctx.cat), args.get("order", "desc"), args.get("agg"))
    elif name == "column_stat":
        filt = [(col(f["column"], ctx.cat), f["value"]) for f in args.get("filters") or []]
        r = tool_stat(ctx, col(args["metric"], ctx.num), args["stat"], filt)
    elif name == "correlation":
        r = tool_corr(ctx, col(args["a"], ctx.num), col(args["b"], ctx.num))
    elif name == "trend":
        r = tool_trend(ctx, col(args["metric"], ctx.num))
        r.pop("series", None)
    elif name == "forecast":
        r = tool_forecast(ctx, col(args["metric"], ctx.num))
        r = {k: v for k, v in r.items() if k not in ("leaderboard",)}
        if "forecast" in r:
            r["forecast"] = r["forecast"][:3] + r["forecast"][-1:]
    else:
        raise ValueError("unknown tool")
    return r


def _schema_context(ctx: DataContext) -> str:
    a = ctx.a
    cols = [{"name": i["name"], "kind": i["kind"], "unit": i.get("unit"), "missing_pct": i["missing_pct"],
             **({"mean": i["stats"].get("mean"), "min": i["stats"].get("min"), "max": i["stats"].get("max")} if i["kind"] == "numeric" and i.get("stats") else {}),
             **({"top_values": [t["value"] for t in i["top_values"][:6]]} if i.get("top_values") else {})} for i in a["profile"]["column_info"]]
    brief = {"dataset": a["dataset"], "kpis": [{k: v for k, v in kp.items() if k != "spark"} for kp in a["kpis"]],
             "anomaly_counts": a["alerts"]["counts"], "top_anomalies": [{k: x.get(k) for k in ("category", "severity", "column", "timestamp", "explanation")} for x in a["alerts"]["items"][:5]],
             "correlations_top": (a["correlations"].get("top_pairs") or [])[:5], "columns": cols}
    if a["trend"].get("kind") == "forecast":
        brief["primary_trend"] = a["trend"]["trend"]
        fc = a["trend"]["forecast"]
        brief["primary_forecast"] = {k: fc.get(k) for k in ("available", "reason", "model", "horizon", "metrics", "interval_coverage_80_pct", "limitations")}
    return json.dumps(brief, default=str)[:24000]


def answer_llm(ctx: DataContext, q: str, history: list[dict]) -> dict | None:
    if not config.ANTHROPIC_API_KEY:
        return None
    try:
        import anthropic
    except ImportError:
        return None
    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    system = ("You are the AI Data Assistant inside the 'Data Analyser' application. You explain results computed by a mathematical engine. "
              "STRICT RULES: Only state numbers, categories, dates, trends or predictions that appear in the provided DATASET CONTEXT or in tool results. "
              "Never estimate or invent values; call a tool to compute anything not already given. If the data cannot answer the question, say so. "
              "Do not claim causation from correlation. Call prediction intervals 'prediction intervals'. Be concise (under 180 words), use short bullet points where helpful.\n\n"
              f"DATASET CONTEXT (aggregated, computed by the engine):\n{_schema_context(ctx)}")
    msgs = [{"role": m["role"], "content": m["content"]} for m in history[-6:] if m.get("role") in ("user", "assistant") and m.get("content")]
    msgs.append({"role": "user", "content": q})
    try:
        for _ in range(5):
            resp = client.messages.create(model=config.ANTHROPIC_MODEL, max_tokens=900, system=system, tools=LLM_TOOLS, messages=msgs)
            if resp.stop_reason == "tool_use":
                msgs.append({"role": "assistant", "content": [b.model_dump() for b in resp.content]})
                results = []
                for b in resp.content:
                    if b.type == "tool_use":
                        try:
                            out = _run_tool(ctx, b.name, b.input)
                            results.append({"type": "tool_result", "tool_use_id": b.id, "content": json.dumps(out, default=str)[:12000]})
                        except Exception as e:
                            results.append({"type": "tool_result", "tool_use_id": b.id, "content": f"error: {e}", "is_error": True})
                msgs.append({"role": "user", "content": results})
                continue
            text = "".join(b.text for b in resp.content if b.type == "text").strip()
            return {"answer": text, "insights": [], "source": "llm+engine"}
    except Exception as e:
        log.warning("LLM assistant failed, falling back: %s", e)
    return None


def answer(df, infos, analysis, q: str, history: list[dict], use_llm: bool) -> dict:
    ctx = DataContext(df, infos, analysis)
    if use_llm:
        r = answer_llm(ctx, q, history)
        if r and r.get("answer"):
            return r
    r = answer_deterministic(ctx, q)
    r["source"] = "engine"
    return r
