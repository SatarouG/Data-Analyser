"""Dashboard assembly: turns a profiled dataset into the content of every dashboard
panel (KPIs, trend & forecast, distribution, key metrics, comparison, multi-parameter
trend, anomalies, summary, assistant briefing). Every number is computed from the data.
"""
from __future__ import annotations

import math
import re
import time
from typing import Callable

import numpy as np
import pandas as pd

from . import anomaly as anom
from . import multivariate as mv
from . import optimize as opt
from . import timeseries as ts
from .format import fmt_num
from .ml import infer_target
from .profile import ADDITIVE_RE, INTENSIVE_RE, infer_types, profile

BAD_UP = re.compile(r"cost|expense|attrition|churn|defect|error|fail|downtime|latency|loss|complaint|return|delay|debt|"
                    r"absen|incident|outage|reject|scrap|waste|overdue|lead.?time|bounce|cancel|mortality|death", re.I)
GOOD_UP = re.compile(r"revenue|sales|profit|income|margin|availability|uptime|satisfaction|score|growth|conversion|"
                     r"retention|yield|efficiency|orders|production|accuracy|rating", re.I)
POSITIVE_CLASS = {"yes", "true", "1", "y", "t", "active", "pass", "left", "churned", "attrited", "default", "fraud", "positive", "success"}

SLOT_COLORS = ["blue", "green", "orange", "purple", "green"]
SLOT_ICONS = ["activity", "gauge", "chart", "layers", "shield"]


def icon_for(name: str, unit: str | None, currency: str | None, kind: str = "measure") -> str | None:
    n = name.lower()
    if kind == "count":
        return "users" if re.search(r"employee|staff|customer|patient|student|user|member|person|people", n) else "rows"
    if kind == "rate":
        return "shield"
    if currency is not None or re.search(r"revenue|sales|profit|price|cost|salary|income|expense|amount", n):
        return "dollar"
    if re.search(r"power|(?<![a-z])kw(?![a-z])|watt|(?<![a-z])load", n):
        return "bolt" if "load" not in n else "gauge"
    if re.search(r"energy|kwh|mwh|volt|amp|(?<![a-z])current(?![a-z])", n):
        return "bolt"
    if re.search(r"temp", n):
        return "thermometer"
    if re.search(r"humid|water|rain|moisture", n):
        return "droplet"
    if re.search(r"availability|uptime|health|quality|safety", n):
        return "shield"
    if re.search(r"order|cart|purchase|sold|units|quantity|qty", n):
        return "cart"
    if re.search(r"stock|inventory|item|product|sku", n):
        return "box"
    if re.search(r"(?<![a-z])(time|duration|tenure|hours|age|days|latency)(?![a-z])", n):
        return "clock"
    if unit == "%":
        return "gauge"
    return None


def polarity(name: str) -> int | None:
    if BAD_UP.search(name):
        return -1
    if GOOD_UP.search(name):
        return 1
    return None


def nice_label(c: str) -> str:
    s = re.sub(r"[_]+", " ", c).strip()
    return s[:1].upper() + s[1:] if s else c


class Ctx:
    """Holds the typed frame and metadata for one analysis run."""

    def __init__(self, df: pd.DataFrame, infos, tcol, rule, m, prev_df: pd.DataFrame | None):
        self.df, self.infos, self.tcol, self.rule, self.m, self.prev_df = df, infos, tcol, rule, m, prev_df
        self.num = [c for c, i in infos.items() if i.kind == "numeric"]
        self.cat = [c for c, i in infos.items() if i.kind in ("categorical", "boolean")]

    def agg_name(self, c):
        return "sum" if self.infos[c].additive else "mean"

    def agg_value(self, c, df=None):
        d = self.df if df is None else df
        s = d[c].dropna()
        if s.empty:
            return None
        return float(s.sum() if self.infos[c].additive else s.mean())

    def fmt(self, c, v, digits=None):
        i = self.infos[c]
        return fmt_num(v, i.unit, i.currency, digits)

    def series(self, c, rule=None):
        r = ts.aggregate(self.df, self.tcol, [c], rule or self.rule, {c: self.agg_name(c)})[c]
        return r


# ---------------------------------------------------------------- measure ranking
def rank_measures(ctx: Ctx) -> list[str]:
    scores = []
    n = len(ctx.df)
    for c in ctx.num:
        i = ctx.infos[c]
        st = i.stats or {}
        if not st or st.get("std", 0) == 0 or i.unique <= 1:
            continue
        s = 0.0
        if ADDITIVE_RE.search(c):
            s += 2.0
        if INTENSIVE_RE.search(c):
            s += 1.2
        if i.unit or i.currency is not None:
            s += 0.6
        if i.note and "ordinal" in i.note:
            s -= 1.5
        if re.search(r"lat|lon|latitude|longitude|zip|postal|phone|year|month|day|week|hour|code", c, re.I):
            s -= 2.0
        if re.search(r"revenue|sales|profit|power|energy|amount|load|output|production|demand|salary", c, re.I):
            s += 0.6
        cv = abs(st.get("cv") or 0)
        s += min(0.6, cv * 2)
        s += (1 - i.missing_pct / 100) * 0.8
        s += min(1.0, math.log10(max(2, i.unique)) / 3)
        scores.append((s, ctx.num.index(c), c))
    scores.sort(key=lambda t: (-t[0], t[1]))
    ranked = [c for _, _, c in scores]
    # de-duplicate near-identical measures
    out = []
    for c in ranked:
        dup = False
        for o in out:
            sub = ctx.df[[c, o]].dropna()
            if len(sub) > 10 and sub[c].std() > 0 and sub[o].std() > 0 and abs(np.corrcoef(sub[c], sub[o])[0, 1]) > 0.995:
                dup = True
                break
        if not dup:
            out.append(c)
    return out


def rank_categories(ctx: Ctx) -> list[str]:
    sc = []
    for c in ctx.cat:
        i = ctx.infos[c]
        u = i.unique
        if u < 2 or i.missing_pct > 50:
            continue
        s = 3 - abs(math.log(u / 5)) if u <= 60 else -5
        if u == 2:
            s -= 0.8
        if re.search(r"department|category|region|product|segment|type|group|class|zone|site|unit|team|channel|row|rack|location|branch|store|country|city|status", c, re.I):
            s += 1
        if i.kind == "boolean":
            s -= 1.2
        sc.append((s, c))
    sc.sort(key=lambda t: -t[0])
    return [c for _, c in sc]


# ---------------------------------------------------------------- deltas & sparks
def period_frames(ctx: Ctx):
    """Return (current, previous, label) frames for change computation."""
    if ctx.tcol is None:
        return None, None, None
    if ctx.prev_df is not None and len(ctx.prev_df) > 0:
        return ctx.df, ctx.prev_df, "vs previous period"
    t = ctx.df[ctx.tcol]
    if t.notna().sum() < 4:
        return None, None, None
    mid = t.min() + (t.max() - t.min()) / 2
    return ctx.df[t > mid], ctx.df[t <= mid], "vs first half of period"


def pct_change(cur, prev):
    if cur is None or prev is None or prev == 0 or not np.isfinite(prev):
        return None
    return float((cur - prev) / abs(prev) * 100)


def spark_for(ctx: Ctx, c: str, n: int = 36) -> dict:
    if ctx.tcol is not None:
        r = ts.display_rule(ctx.df[ctx.tcol], ctx.rule, n)
        s = ctx.series(c, r).dropna()
        if len(s) >= 3:
            return {"kind": "time", "values": [float(v) for v in s.to_numpy()[-n:]]}
    v = ctx.df[c].dropna().to_numpy(float)
    if len(v) >= 5 and np.std(v) > 0:
        lo, hi = np.percentile(v, [1, 99])
        if hi <= lo:
            lo, hi = v.min(), v.max()
        h, _ = np.histogram(np.clip(v, lo, hi), bins=24)
        k = np.array([1, 2, 3, 2, 1]) / 9
        return {"kind": "distribution", "values": [float(x) for x in np.convolve(h, k, mode="same")]}
    return {"kind": "none", "values": []}


# ---------------------------------------------------------------- KPIs
def build_kpis(ctx: Ctx, measures: list[str], cats: list[str]) -> list[dict]:
    cur, prev, dlabel = period_frames(ctx)
    kpis = []
    used = set()

    def add(label, value, display, *, col=None, kind="measure", delta=None, polarity_=None, spark=None, explanation="", icon=None):
        kpis.append({"label": label, "value": value, "display": display, "column": col, "kind": kind,
                     "delta_pct": delta, "delta_label": dlabel if delta is not None else None,
                     "polarity": polarity_, "spark": spark or {"kind": "none", "values": []},
                     "explanation": explanation, "icon": icon})

    def measure_kpi(c):
        i = ctx.infos[c]
        agg = ctx.agg_name(c)
        v = ctx.agg_value(c)
        label = (f"Total {nice_label(c)}" if agg == "sum" and not re.match(r"(?i)total", c) else
                 nice_label(c) if agg == "sum" else
                 (nice_label(c) if re.match(r"(?i)avg|average|mean", c) else f"Avg. {nice_label(c)}"))
        d = pct_change(ctx.agg_value(c, cur), ctx.agg_value(c, prev)) if cur is not None else None
        add(label, v, ctx.fmt(c, v), col=c, delta=d, polarity_=polarity(c), spark=spark_for(ctx, c),
            explanation=f"{'Sum' if agg == 'sum' else 'Mean'} of '{c}' over {int(ctx.df[c].notna().sum()):,} non-missing values.",
            icon=icon_for(c, i.unit, i.currency))
        used.add(c)

    # 1. primary measure
    if measures:
        measure_kpi(measures[0])

    # 2. derived margin (profit / revenue) when both exist
    lower = {c.lower(): c for c in ctx.num}
    prof = next((c for c in ctx.num if re.search(r"profit|net income", c, re.I) and ctx.infos[c].additive), None)
    rev = next((c for c in ctx.num if re.search(r"revenue|sales|turnover", c, re.I) and ctx.infos[c].additive and c != prof), None)
    if prof and rev:
        R, P = ctx.df[rev].sum(), ctx.df[prof].sum()
        if R:
            m = P / R * 100
            d = None
            if cur is not None and cur[rev].sum() and prev[rev].sum():
                d = pct_change(cur[prof].sum() / cur[rev].sum(), prev[prof].sum() / prev[rev].sum())
            add(f"{nice_label(prof)} Margin", m, fmt_num(m, "%", digits=1), kind="ratio", delta=d, polarity_=1,
                explanation=f"Σ {prof} ÷ Σ {rev} × 100.", icon="gauge")

    # 3. binary rate (e.g. attrition rate) from a boolean / 2-level categorical
    for c in cats:
        i = ctx.infos[c]
        if i.unique != 2:
            continue
        s = ctx.df[c].dropna()
        vals = [str(v).strip().lower() for v in s.unique()]
        pos = next((v for v in s.unique() if str(v).strip().lower() in POSITIVE_CLASS), None)
        if pos is None:
            continue
        rate = float((s == pos).mean() * 100)
        d = None
        if cur is not None:
            a, b = cur[c].dropna(), prev[c].dropna()
            if len(a) and len(b):
                d = pct_change(float((a == pos).mean()), float((b == pos).mean()))
        add(f"{nice_label(c)} Rate", rate, fmt_num(rate, "%", digits=1), col=c, kind="rate", delta=d, polarity_=polarity(c),
            explanation=f"Share of records where '{c}' = '{pos}'.", icon="shield")
        break

    # 4. other measures
    for c in measures[1:]:
        if len(kpis) >= 4:
            break
        measure_kpi(c)

    # 5. record count (entities) — only meaningful when rows are entities/events
    ident = next((c for c, i in ctx.infos.items() if i.kind == "identifier"), None)
    n = len(ctx.df)
    one_row_per_period = ctx.tcol is not None and ctx.df[ctx.tcol].nunique() >= 0.98 * n
    remaining = [c for c in measures if c not in used]
    if len(kpis) < 5 and (ident or not remaining or (ctx.tcol is None and len(kpis) + len(remaining) < 5) or (not one_row_per_period and len(remaining) == 0)):
        if ident and ctx.infos[ident].unique >= 0.95 * n:
            ent = re.sub(r"(?i)[\s_\-]*(id|no|number|code|key|#)$", "", ident).strip() or "Record"
            label = f"Total {nice_label(ent)}s" if not ent.lower().endswith("s") else f"Total {nice_label(ent)}"
            v = ctx.infos[ident].unique
        else:
            label, v = "Total Records", n
        d = pct_change(len(cur), len(prev)) if cur is not None else None
        add(label, v, f"{v:,}", kind="count", delta=d, explanation="Number of rows (distinct identifiers where available).",
            icon=icon_for(label, None, None, "count"))

    # 6. remaining measures
    for c in measures:
        if len(kpis) >= 5:
            break
        if c not in used:
            measure_kpi(c)

    # 7. top category by primary measure
    if len(kpis) < 5 and cats:
        c = cats[0]
        if measures:
            g = ctx.df.groupby(c, observed=True)[measures[0]].agg(ctx.agg_name(measures[0])).dropna().sort_values(ascending=False)
            if len(g):
                top = g.index[0]
                share = g.iloc[0] / g.sum() * 100 if ctx.infos[measures[0]].additive and g.sum() else None
                add(f"Top {nice_label(c)}", None, str(top), kind="category",
                    explanation=f"{c} with the highest {ctx.agg_name(measures[0])} of {measures[0]} ({ctx.fmt(measures[0], g.iloc[0])}"
                                + (f", {share:.1f}% of total)" if share else ")"), icon="star")
        else:
            vc = ctx.df[c].value_counts()
            add(f"Most Common {nice_label(c)}", None, str(vc.index[0]), kind="category",
                explanation=f"{vc.iloc[0]:,} records ({vc.iloc[0] / n * 100:.1f}%).", icon="star")
    # 8. distinct counts of categories (categorical-only datasets)
    for c in cats[1:]:
        if len(kpis) >= 5:
            break
        u = ctx.infos[c].unique
        add(f"Distinct {nice_label(c)}", u, f"{u:,}", kind="distinct", explanation=f"Number of distinct values of '{c}'.", icon="layers")

    for k, kp in enumerate(kpis[:5]):
        kp["color"] = SLOT_COLORS[k]
        kp["icon"] = kp["icon"] or SLOT_ICONS[k]
    return kpis[:5]


# ---------------------------------------------------------------- panels
def build_trend(ctx: Ctx, primary: str | None, fc_budget: float) -> dict:
    if primary is None:
        return {"kind": "none", "title": "Trend & Forecast", "message": "No numeric measure is available to plot a trend."}
    i = ctx.infos[primary]
    if ctx.tcol is None:
        v = ctx.df[primary].dropna().to_numpy(float)
        lo, hi = np.percentile(v, [0.5, 99.5]) if len(v) > 50 else (v.min(), v.max())
        bins = np.histogram_bin_edges(np.clip(v, lo, hi), bins="auto")
        if len(bins) > 41:
            bins = np.linspace(lo, hi, 41)
        h, e = np.histogram(np.clip(v, lo, hi), bins=bins)
        return {"kind": "histogram", "title": f"{nice_label(primary)} Distribution", "metric": primary, "unit": i.unit,
                "currency": i.currency, "bins": [{"x0": float(a), "x1": float(b), "count": int(c)} for a, b, c in zip(e[:-1], e[1:], h)],
                "stats": {k: (i.stats or {}).get(k) for k in ("mean", "median", "p5", "p95")},
                "message": "No date/time column was found, so the distribution of the primary measure is shown instead of a time trend."}
    y = ctx.series(primary)
    fc = ts.forecast_series(y, ctx.rule, ctx.m, time_budget_s=fc_budget)
    return {"kind": "forecast", "title": f"{nice_label(primary)} Trend & Forecast", "metric": primary, "unit": i.unit,
            "currency": i.currency, "agg": ctx.agg_name(primary), "frequency": ts.rule_meta(ctx.rule)[0],
            "series": [{"t": t.isoformat(), "v": (None if pd.isna(v) else float(v))} for t, v in y.items()],
            "forecast": fc, "trend": ts.trend_test(y.to_numpy())}


def build_distribution(ctx: Ctx, primary: str | None, cats: list[str], measures: list[str]) -> dict:
    n = len(ctx.df)
    if cats:
        c = cats[0]
        additive = primary is not None and ctx.infos[primary].additive
        if additive:
            g = ctx.df.groupby(c, observed=True)[primary].sum().sort_values(ascending=False)
            basis = f"share of total {primary}"
        elif primary is not None and (ctx.df[primary].dropna() >= 0).all() and ctx.infos[c].unique <= 12:
            g = ctx.df.groupby(c, observed=True)[primary].mean().dropna().sort_values(ascending=False)
            basis = f"relative average {primary}"
        else:
            g = ctx.df[c].astype("string").value_counts()
            basis = "share of records"
        g = g[g > 0]
        tot = float(g.sum())
        mean_basis = basis.startswith("relative average")
        top = g.head(5 if mean_basis else 4)
        items = [{"label": str(k), "value": float(v), "pct": float(v / tot * 100)} for k, v in top.items()]
        if len(g) > 5 and mean_basis:
            tot = float(top.sum())
            for it in items:
                it["pct"] = it["value"] / tot * 100
        if len(g) > 4 and not mean_basis:
            rest = float(g.iloc[4:].sum())
            items.append({"label": f"Other ({len(g) - 4})", "value": rest, "pct": rest / tot * 100})
        if primary is not None:
            center_v = ctx.agg_value(primary)
            center = {"display": ctx.fmt(primary, center_v), "label": ("Total " if additive else "Avg ") + nice_label(primary)}
            if not additive:
                means = ctx.df.groupby(c, observed=True)[primary].mean()
                for it in items:
                    if it["label"] in means.index.astype(str):
                        mv_ = means[means.index.astype(str) == it["label"]].iloc[0]
                        it["metric_display"] = ctx.fmt(primary, mv_)
        else:
            center = {"display": f"{g.size}", "label": f"{nice_label(c)} groups"}
        sub = None
        sub_cat = cats[1] if len(cats) > 1 else None
        if sub_cat and primary is not None:
            gg = ctx.df.groupby(sub_cat, observed=True)[primary].agg(ctx.agg_name(primary)).dropna().sort_values(ascending=False).head(4)
            sub = {"title": f"{nice_label(primary)} by {nice_label(sub_cat)}", "unit": ctx.infos[primary].unit,
                   "items": [{"label": str(k), "value": float(v), "display": ctx.fmt(primary, v)} for k, v in gg.items()]}
        elif sub_cat:
            vc = ctx.df[sub_cat].astype("string").value_counts().head(4)
            sub = {"title": f"Records by {nice_label(sub_cat)}", "unit": None,
                   "items": [{"label": str(k), "value": float(v), "display": f"{v:,}"} for k, v in vc.items()]}
        elif len(measures) > 1:
            m2 = measures[1]
            gg = ctx.df.groupby(c, observed=True)[m2].agg(ctx.agg_name(m2)).dropna().sort_values(ascending=False).head(4)
            sub = {"title": f"{nice_label(m2)} by {nice_label(c)}", "unit": ctx.infos[m2].unit,
                   "items": [{"label": str(k), "value": float(v), "display": ctx.fmt(m2, v)} for k, v in gg.items()]}
        return {"kind": "donut", "title": f"{nice_label(c)} Distribution", "category": c, "basis": basis, "center": center,
                "items": items, "sub": sub, "groups": int(g.size)}
    if primary is not None:
        v = ctx.df[primary].dropna()
        edges = np.linspace(v.min(), v.max(), 5)
        cnt, _ = np.histogram(v, bins=edges)
        items = [{"label": f"{ctx.fmt(primary, a)} – {ctx.fmt(primary, b)}", "value": float(k), "pct": float(k / max(1, cnt.sum()) * 100)}
                 for a, b, k in zip(edges[:-1], edges[1:], cnt)]
        return {"kind": "donut", "title": f"{nice_label(primary)} Range Distribution", "category": None, "basis": "share of records in equal-width ranges",
                "center": {"display": ctx.fmt(primary, ctx.agg_value(primary)), "label": ("Total " if ctx.infos[primary].additive else "Avg ") + nice_label(primary)},
                "items": items, "sub": None, "groups": 4}
    return {"kind": "none", "title": "Distribution", "message": "No categorical or numeric column suitable for a distribution."}


def build_key_metrics(ctx: Ctx, measures: list[str], kpi_cols: set, cats: list[str]) -> dict:
    cur, prev, dlabel = period_frames(ctx)
    items = []
    for c in [m for m in measures if m not in kpi_cols] + [m for m in measures if m in kpi_cols]:
        if len(items) >= 4:
            break
        i = ctx.infos[c]
        agg = ctx.agg_name(c)
        v = ctx.agg_value(c)
        d = pct_change(ctx.agg_value(c, cur), ctx.agg_value(c, prev)) if cur is not None else None
        items.append({"label": f"{nice_label(c)} ({'Total' if agg == 'sum' else 'Avg'})", "display": ctx.fmt(c, v), "value": v,
                      "delta_pct": d, "polarity": polarity(c), "icon": icon_for(c, i.unit, i.currency) or "activity",
                      "detail": f"median {ctx.fmt(c, i.stats.get('median'))}, range {ctx.fmt(c, i.stats.get('min'))} – {ctx.fmt(c, i.stats.get('max'))}" if i.stats else ""})
    for c in cats:
        if len(items) >= 4:
            break
        vc = ctx.df[c].astype("string").value_counts()
        if vc.empty:
            continue
        items.append({"label": f"Most Frequent {nice_label(c)}", "display": f"{vc.index[0]}", "value": None, "delta_pct": None, "polarity": None,
                      "icon": "layers", "detail": f"{vc.iloc[0] / vc.sum() * 100:.1f}% of {vc.sum():,} records · {len(vc)} distinct"})
    if len(items) < 4:
        p = ctx.df.notna().mean().mean() * 100
        items.append({"label": "Data Completeness", "display": f"{p:.1f}%", "value": p, "delta_pct": None, "polarity": None, "icon": "shield",
                      "detail": "Share of non-missing cells"})
    return {"title": "Key Metrics", "items": items[:4], "delta_label": dlabel}


def build_comparison(ctx: Ctx, measures: list[str], cats: list[str], corr: dict) -> dict:
    if cats and measures:
        c = cats[0]
        ms = measures[:2]
        g = ctx.df.groupby(c, observed=True)[ms].agg({m: ctx.agg_name(m) for m in ms})
        g = g.sort_values(ms[0], ascending=False).head(6)
        return {"kind": "grouped", "title": f"{nice_label(c)}-wise Performance", "category": c, "categories": [str(x) for x in g.index],
                "metrics": [{"name": m, "label": f"{nice_label(m)} ({'Total' if ctx.agg_name(m) == 'sum' else 'Avg'})",
                             "unit": ctx.infos[m].unit, "currency": ctx.infos[m].currency,
                             "values": [None if pd.isna(v) else float(v) for v in g[m]],
                             "displays": [ctx.fmt(m, v) for v in g[m]]} for m in ms],
                "note": f"Top {len(g)} {c} values by {ms[0]}." if ctx.infos[c].unique > 6 else None}
    if len(measures) >= 2 and corr.get("available") and corr["top_pairs"]:
        pairs = corr["top_pairs"][:6]
        return {"kind": "corrbars", "title": "Parameter Relationships", "categories": [f"{p['a']} × {p['b']}" for p in pairs],
                "metrics": [{"name": "Pearson r", "label": "Pearson r", "unit": None, "values": [p["pearson"] for p in pairs],
                             "displays": [f"{p['pearson']:.2f}" for p in pairs]},
                            {"name": "Spearman ρ", "label": "Spearman ρ", "unit": None, "values": [p["spearman"] for p in pairs],
                             "displays": [f"{p['spearman']:.2f}" for p in pairs]}],
                "note": "No categorical column found; strongest pairwise correlations are compared instead. Correlation ≠ causation."}
    if len(cats) >= 2:
        a, b = cats[0], cats[1]
        top_a = ctx.df[a].astype("string").value_counts().head(6).index
        top_b = ctx.df[b].astype("string").value_counts().head(2).index
        sub = ctx.df[ctx.df[a].astype("string").isin(top_a)]
        ct = pd.crosstab(sub[a].astype("string"), sub[b].astype("string")).reindex(index=top_a)
        return {"kind": "grouped", "title": f"{nice_label(a)} by {nice_label(b)}", "category": a, "categories": [str(x) for x in top_a],
                "metrics": [{"name": str(lv), "label": f"{b} = {lv}", "unit": None, "values": [float(v) for v in ct.get(lv, pd.Series(0, index=top_a)).fillna(0)],
                             "displays": [f"{int(v):,}" for v in ct.get(lv, pd.Series(0, index=top_a)).fillna(0)]} for lv in top_b],
                "note": "Record counts (cross-tabulation)."}
    if cats:
        c = cats[0]
        vc = ctx.df[c].astype("string").value_counts().head(6)
        return {"kind": "grouped", "title": f"{nice_label(c)} Frequency", "category": c, "categories": [str(x) for x in vc.index],
                "metrics": [{"name": "Records", "label": "Records", "unit": None, "values": [float(v) for v in vc], "displays": [f"{v:,}" for v in vc]}]}
    if measures:
        st = [(m, ctx.infos[m].stats) for m in measures[:6]]
        return {"kind": "grouped", "title": "Parameter Variability", "categories": [m for m, _ in st],
                "metrics": [{"name": "CV", "label": "Coefficient of variation (%)", "unit": "%",
                             "values": [float((s.get("cv") or 0) * 100) for _, s in st], "displays": [f"{(s.get('cv') or 0) * 100:.1f}%" for _, s in st]}]}
    return {"kind": "none", "title": "Comparison", "message": "Not enough structure for a comparison."}


def build_multi(ctx: Ctx, measures: list[str], primary: str | None, corr: dict, cats: list[str]) -> dict:
    if ctx.tcol is not None and measures:
        def r_with_primary(m):
            if primary is None or m == primary:
                return 1.0
            sub = ctx.df[[m, primary]].dropna()
            if len(sub) < 10 or sub[m].std() == 0 or sub[primary].std() == 0:
                return 0.0
            return abs(float(np.corrcoef(sub[m], sub[primary])[0, 1]))
        cand = [m for m in measures if m != primary]
        others = [m for m in cand if r_with_primary(m) < 0.8][:2] or cand[:2] or measures[:1]
        r = ts.display_rule(ctx.df[ctx.tcol], ctx.rule, 100)
        out = []
        for m in others:
            s = ctx.series(m, r)
            out.append({"name": m, "label": nice_label(m), "unit": ctx.infos[m].unit, "currency": ctx.infos[m].currency,
                        "agg": ctx.agg_name(m), "points": [{"t": t.isoformat(), "v": None if pd.isna(v) else float(v)} for t, v in s.items()],
                        "moving_avg": [None if pd.isna(v) else float(v) for v in s.rolling(7, min_periods=3).mean()] if len(others) == 1 else None})
        title = " & ".join(nice_label(m) for m in others) + " Trend"
        return {"kind": "time", "title": title, "series": out, "frequency": ts.rule_meta(r)[0]}
    if len(measures) >= 2 and corr.get("available") and corr["top_pairs"]:
        p = corr["top_pairs"][0]
        sub = ctx.df[[p["a"], p["b"]]].dropna()
        if len(sub) > 1500:
            sub = sub.sample(1500, random_state=0)
        x, y = sub[p["a"]].to_numpy(float), sub[p["b"]].to_numpy(float)
        slope, inter = np.polyfit(x, y, 1) if np.std(x) > 0 else (0.0, float(np.mean(y)))
        return {"kind": "scatter", "title": f"{nice_label(p['a'])} vs {nice_label(p['b'])}", "x": p["a"], "y": p["b"],
                "x_unit": ctx.infos[p["a"]].unit, "y_unit": ctx.infos[p["b"]].unit,
                "points": [[float(a), float(b)] for a, b in zip(x, y)], "fit": {"slope": float(slope), "intercept": float(inter)},
                "pearson": p["pearson"], "spearman": p["spearman"], "p_value": p["p_value"], "strength": p["strength"],
                "message": "No time column: showing the strongest relationship between two parameters instead of a time trend."}
    if measures:
        m = measures[0]
        v = ctx.df[m].dropna().to_numpy(float)
        q = np.percentile(v, [0, 25, 50, 75, 100])
        return {"kind": "box", "title": f"{nice_label(m)} Spread", "metric": m, "unit": ctx.infos[m].unit, "quartiles": [float(x) for x in q],
                "mean": float(v.mean()), "message": "Single numeric parameter: five-number summary shown."}
    if cats:
        c = cats[1] if len(cats) > 1 else cats[0]
        vc = ctx.df[c].astype("string").value_counts().head(8)
        return {"kind": "bars", "title": f"{nice_label(c)} Frequency", "categories": [str(k) for k in vc.index], "values": [int(v) for v in vc],
                "message": "No numeric or time columns: category frequencies shown."}
    return {"kind": "none", "title": "Parameter Trend", "message": "Not enough information for this panel."}


def build_summary(ctx: Ctx, primary: str | None, cats: list[str]) -> dict:
    if primary is None:
        n = len(ctx.df)
        stats = [{"label": "Total Records", "display": f"{n:,}", "delta_pct": None},
                 {"label": "Columns", "display": f"{len(ctx.infos)}", "delta_pct": None}]
        bars = None
        if cats:
            vc = ctx.df[cats[0]].astype("string").value_counts().head(16)
            bars = {"labels": [str(k) for k in vc.index], "values": [int(v) for v in vc], "title": f"Records by {cats[0]}"}
        return {"title": "Dataset Summary", "stats": stats, "bars": bars}
    i = ctx.infos[primary]
    cur, prev, dlabel = period_frames(ctx)
    stats = []
    if i.additive:
        stats.append({"label": f"Total {nice_label(primary)}", "display": ctx.fmt(primary, ctx.df[primary].sum()),
                      "delta_pct": pct_change(cur[primary].sum(), prev[primary].sum()) if cur is not None else None})
    else:
        stats.append({"label": f"Avg {nice_label(primary)}", "display": ctx.fmt(primary, ctx.df[primary].mean()),
                      "delta_pct": pct_change(cur[primary].mean(), prev[primary].mean()) if cur is not None else None})
    bars = None
    if ctx.tcol is not None:
        r = ts.display_rule(ctx.df[ctx.tcol], ctx.rule, 400)
        per = ctx.series(primary, r).dropna()
        label, _ = ts.rule_meta(r)
        per_word = {"daily": "Daily", "hourly": "Hourly", "weekly": "Weekly", "monthly": "Monthly", "quarterly": "Quarterly", "yearly": "Yearly"}.get(label, label.title())
        if len(per):
            half = len(per) // 2
            d = pct_change(per.iloc[half:].mean(), per.iloc[:half].mean()) if half >= 1 else None
            stats.append({"label": f"Avg {per_word} {nice_label(primary)}" if i.additive else f"Peak {per_word} Avg",
                          "display": ctx.fmt(primary, per.mean() if i.additive else per.max()), "delta_pct": d if i.additive else None})
            last = per.iloc[-20:]
            bars = {"labels": [t.isoformat() for t in last.index], "values": [float(v) for v in last], "title": f"{per_word} {nice_label(primary)} (last {len(last)})",
                    "unit": i.unit, "currency": i.currency, "time": True}
    else:
        st = i.stats
        stats.append({"label": "Median", "display": ctx.fmt(primary, st.get("median")), "delta_pct": None})
        if cats:
            g = ctx.df.groupby(cats[0], observed=True)[primary].agg(ctx.agg_name(primary)).dropna().sort_values(ascending=False).head(16)
            bars = {"labels": [str(k) for k in g.index], "values": [float(v) for v in g], "title": f"{nice_label(primary)} by {cats[0]}",
                    "unit": i.unit, "currency": i.currency}
        else:
            v = ctx.df[primary].dropna()
            h, e = np.histogram(v, bins=16)
            bars = {"labels": [ctx.fmt(primary, x) for x in e[:-1]], "values": [int(x) for x in h], "title": "Histogram (counts)"}
    return {"title": f"{nice_label(primary)} Summary", "stats": stats[:2], "bars": bars, "delta_label": dlabel}


def build_trends(ctx: Ctx, measures: list[str]) -> list[dict]:
    if ctx.tcol is None:
        return []
    out = []
    for m in measures[:8]:
        s = ctx.series(m)
        t = ts.trend_test(s.to_numpy())
        seas = ts.seasonality_test(s.interpolate(limit_direction="both").to_numpy(), ctx.m) if ctx.m > 1 else None
        w = max(3, min(ctx.m if ctx.m > 1 else 7, max(3, len(s) // 6)))
        ma = s.rolling(w, min_periods=max(2, w // 2)).mean()
        half = len(s) // 2
        out.append({"metric": m, "label": nice_label(m), "unit": ctx.infos[m].unit, "currency": ctx.infos[m].currency, "agg": ctx.agg_name(m),
                    "trend": t, "seasonality": seas, "ma_window": w,
                    "first_half_mean": float(s.iloc[:half].mean()) if half else None, "second_half_mean": float(s.iloc[half:].mean()) if half else None,
                    "points": [{"t": a.isoformat(), "v": None if pd.isna(b) else float(b), "ma": None if pd.isna(c) else float(c)} for (a, b), c in zip(s.items(), ma)]})
    return out


def build_category_analysis(ctx: Ctx, cats: list[str], measures: list[str]) -> list[dict]:
    from scipy import stats as sps
    out = []
    for c in cats[:4]:
        entry = {"category": c, "levels": int(ctx.infos[c].unique), "metrics": []}
        vc = ctx.df[c].astype("string").value_counts()
        entry["counts"] = [{"label": str(k), "count": int(v), "pct": float(v / vc.sum() * 100)} for k, v in vc.head(15).items()]
        for m in measures[:3]:
            g = ctx.df.groupby(c, observed=True)[m]
            tab = g.agg(["count", "sum", "mean", "median", "std", "min", "max"]).sort_values("sum" if ctx.infos[m].additive else "mean", ascending=False)
            groups = [x.dropna().to_numpy(float) for _, x in g if x.notna().sum() >= 3]
            test = None
            if 2 <= len(groups) <= 50:
                try:
                    k = sps.kruskal(*groups)
                    test = {"test": "Kruskal-Wallis H", "statistic": float(k.statistic), "p_value": float(k.pvalue),
                            "significant": bool(k.pvalue < 0.05)}
                except Exception:
                    pass
            entry["metrics"].append({"metric": m, "unit": ctx.infos[m].unit, "currency": ctx.infos[m].currency, "agg": ctx.agg_name(m), "test": test,
                                     "rows": [{"label": str(idx), **{k: (None if pd.isna(v) else float(v)) for k, v in row.items()}} for idx, row in tab.head(15).iterrows()]})
        out.append(entry)
    return out


def _period_word(freq: str, n: int) -> str:
    w = {"daily": "day", "hourly": "hour", "weekly": "week", "monthly": "month", "quarterly": "quarter", "yearly": "year"}.get(freq, "period")
    return w + ("s" if n != 1 else "")


def assistant_brief(ctx: Ctx, kpis, trend, dist, alerts, primary, cats, corr) -> dict:
    lines = []
    insights = []
    if primary and trend.get("kind") == "forecast":
        t = trend["trend"]
        if t.get("direction") in ("increasing", "decreasing"):
            lines.append(f"{nice_label(primary)} is {t['direction']} ({t['change_over_window_pct']:+.1f}% over the period).")
            insights.append(f"Trend is statistically significant (Mann-Kendall p = {t['p_value']:.2g}).")
        elif t.get("direction") == "stable":
            lines.append(f"{nice_label(primary)} is stable over the period (no significant trend); volatility is {t.get('volatility')}.")
        fc = trend["forecast"]
        if fc.get("available"):
            last = fc["forecast"][-1]
            lines.append(f"Based on the validated {fc['model']} forecast, it is expected to reach {ctx.fmt(primary, last['yhat'])} "
                         f"in {fc['horizon']} {_period_word(fc['frequency'], fc['horizon'])} (80% PI {ctx.fmt(primary, last['lo80'])} – {ctx.fmt(primary, last['hi80'])}).")
            insights.append(f"Forecast skill vs naive: {fc['skill_vs_naive_pct']:+.0f}% (MASE {fc['metrics']['mase']:.2f})." if fc.get("skill_vs_naive_pct") is not None else f"Forecast model: {fc['model']}")
        else:
            insights.append(f"No forecast: {fc.get('reason')}")
    if dist.get("kind") == "donut" and dist.get("items") and dist.get("category"):
        top = dist["items"][0]
        if dist["basis"].startswith("relative average"):
            insights.append(f"Highest average {primary} by {dist['category']}: {top['label']} ({top.get('metric_display', '')}).")
        else:
            insights.append(f"{top['label']} leads {dist['category']} with {top['pct']:.1f}% ({dist['basis']}).")
    hi = alerts["counts"]["high"]
    md = alerts["counts"]["medium"]
    insights.append(f"{hi} high and {md} medium-severity anomalies flagged." if (hi or md) else "No significant anomalies detected.")
    if corr.get("available") and corr["top_pairs"]:
        p = corr["top_pairs"][0]
        if abs(p["pearson"]) >= 0.4:
            insights.append(f"{p['a']} and {p['b']}: {p['strength']} correlation (r = {p['pearson']:.2f}).")
    if not lines:
        lines.append(f"Dataset has {len(ctx.df):,} rows and {len(ctx.infos)} columns" + (f"; the main measure is {primary}." if primary else "."))
    mini = None
    if trend.get("kind") == "forecast" and trend["forecast"].get("available"):
        hist = [p for p in trend["series"] if p["v"] is not None][-30:]
        mini = {"title": f"{nice_label(primary)} Forecast", "history": hist, "forecast": trend["forecast"]["forecast"],
                "badge": ctx.fmt(primary, trend["forecast"]["forecast"][-1]["yhat"])}
    sugg = []
    if primary and cats:
        sugg.append(f"Which {cats[0]} has the highest {primary}?")
    if primary and ctx.tcol:
        sugg.append(f"What is the trend of {primary}?")
        sugg.append(f"Forecast {primary}")
    if len(ctx.num) >= 2:
        sugg.append(f"Is there a correlation between {ctx.num[0]} and {ctx.num[1]}?")
    sugg += ["Summarise this dataset", "Show anomalies", "Give me an executive summary"]
    return {"text": " ".join(lines), "insights": insights[:4], "mini_forecast": mini, "suggestions": sugg[:6]}


# ---------------------------------------------------------------- main entry
def analyze(raw_df: pd.DataFrame, *, name: str, sheet: str, sheets: int, date_range: str | None = None,
            progress: Callable[[str, float], None] | None = None) -> tuple[dict, pd.DataFrame, dict]:
    t0 = time.time()
    p = progress or (lambda s, f: None)
    p("Detecting column types", 0.08)
    df, infos = infer_types(raw_df)
    tcol = ts.pick_time_column(df, infos)
    full_df = df
    prev_df = None
    t_range = None
    if tcol is not None:
        tmin, tmax = df[tcol].min(), df[tcol].max()
        t_range = {"min": tmin.isoformat(), "max": tmax.isoformat()}
        if date_range and date_range != "all":
            days = {"7d": 7, "30d": 30, "90d": 90, "365d": 365}.get(date_range)
            if days:
                start = tmax - pd.Timedelta(days=days)
                df = full_df[full_df[tcol] > start].reset_index(drop=True)
                prev = full_df[(full_df[tcol] > start - pd.Timedelta(days=days)) & (full_df[tcol] <= start)]
                prev_df = prev if len(prev) else None
    if len(df) == 0:
        raise ValueError("No rows fall within the selected date range.")
    p("Profiling data", 0.15)
    prof = profile(df, infos, raw_rows=len(raw_df), sheets=sheets)
    base_rule, m = ("D", 7)
    if tcol is not None:
        base_rule, _, m = ts.detect_frequency(df[tcol])
        rule = ts.display_rule(df[tcol], base_rule, 400)
        _, m = ts.rule_meta(rule)
    else:
        rule = None
    ctx = Ctx(df, infos, tcol, rule, m, prev_df)
    measures = rank_measures(ctx)
    cats = rank_categories(ctx)
    primary = measures[0] if measures else None

    p("Computing KPIs", 0.25)
    kpis = build_kpis(ctx, measures, cats)
    p("Correlation & multivariate analysis", 0.35)
    corr = mv.correlations(df, measures[:15]) if len(measures) >= 2 else {"available": False, "reason": "Needs at least two numeric columns."}
    p("Forecasting (walk-forward model selection)", 0.45)
    trend = build_trend(ctx, primary, fc_budget=40)
    p("Building panels", 0.6)
    dist = build_distribution(ctx, primary, cats, measures)
    keym = build_key_metrics(ctx, measures, {k["column"] for k in kpis if k.get("column")}, cats)
    comp = build_comparison(ctx, measures, cats, corr)
    multi = build_multi(ctx, measures, primary, corr, cats)
    summ = build_summary(ctx, primary, cats)
    p("Detecting anomalies", 0.7)
    agg_series = {}
    if tcol is not None:
        for c in measures[:5]:
            agg_series[c] = ctx.series(c)
    alerts = anom.run_all(df, infos, measures, tcol, agg_series, prof, m_window=m if m > 1 else 7)
    p("Trend, category & cluster analysis", 0.8)
    trends = build_trends(ctx, measures)
    cat_an = build_category_analysis(ctx, cats, measures)
    pca = mv.pca(df, measures[:12])
    clus = mv.clustering(df, measures[:8]) if len(measures) >= 2 else {"available": False, "reason": "Needs at least two numeric columns."}
    p("Optimisation suggestions", 0.9)
    try:
        optim = opt.suggest(df, infos, cats, measures)
    except Exception as e:  # never block the dashboard on optional analysis
        optim = []
    target = infer_target(df, infos)
    brief = assistant_brief(ctx, kpis, trend, dist, alerts, primary, cats, corr)

    tasks = ["Descriptive statistics", "Exploratory data analysis", "Data quality analysis", "Anomaly detection"]
    if tcol is not None and trend.get("kind") == "forecast" and trend["forecast"].get("available"):
        tasks.append("Time-series forecasting")
    if corr.get("available"):
        tasks += ["Correlation analysis"]
    if pca.get("available"):
        tasks.append("Multivariate analysis (PCA)")
    if clus.get("available"):
        tasks.append("Clustering")
    if target:
        tasks.append("Regression / classification (target: %s)" % target["column"])
    if optim:
        tasks.append("Mathematical optimisation")

    result = {
        "dataset": {"name": name, "sheet": sheet, "rows": len(df), "total_rows": len(full_df), "columns": len(infos),
                    "time_column": tcol, "time_range": t_range, "date_range": date_range or "all",
                    "frequency": ts.rule_meta(rule)[0] if rule else None,
                    "primary_measure": primary, "measures": measures, "categories": cats,
                    "numeric_columns": ctx.num, "analysis_tasks": tasks},
        "profile": prof, "kpis": kpis, "trend": trend, "distribution": dist, "key_metrics": keym, "comparison": comp,
        "multi_trend": multi, "alerts": alerts, "summary": summ, "assistant": brief, "trends": trends,
        "category_analysis": cat_an, "correlations": corr, "pca": pca, "clustering": clus, "optimization": optim,
        "target_suggestion": target, "elapsed_s": round(time.time() - t0, 2),
    }
    return _clean(result), df, infos


def _clean(o):
    """Make the result JSON-safe (no NaN/inf, numpy scalars converted)."""
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        f = float(o)
        return None if (math.isnan(f) or math.isinf(f)) else f
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, (pd.Timestamp,)):
        return o.isoformat()
    return o
