"""Column type detection, unit detection, data profiling and data-quality checks.

Typing uses dtype, value patterns, cardinality and (only as a soft hint) the column
name. Nothing here requires any particular domain.
"""
from __future__ import annotations

import re
import warnings
from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd

CURRENCY_RE = re.compile(r"^\s*[-+(]?\s*([$€£¥₹]|USD|EUR|GBP|INR|Rs\.?)\s*", re.I)
NUM_CLEAN_RE = re.compile(r"[,\s$€£¥₹%]|USD|EUR|GBP|INR|Rs\.?", re.I)

ID_NAME_RE = re.compile(r"(^|[\s_\-])(id|uuid|guid|key|code|no|number|#|sku|serial|ref|reference)$|^id[\s_]", re.I)
DATE_NAME_RE = re.compile(r"date|time|timestamp|day|month|period|week|dt$|datetime|created|updated|year", re.I)

B = r"(?<![a-z])"
E = r"(?![a-z])"
ADDITIVE_RE = re.compile(
    r"revenue|sales|amount|total|profit|cost|expense|spend|income|turnover|quantity|qty|units|volume|"
    + B + r"(count|net|tax|fees?|value|sold|hours|calls|visits|orders|clicks|tickets|cases|deaths)" + E + "|"
    r"energy|kwh|mwh|transactions|impressions|downloads|bookings|shipments|production|output|consumption|payment|budget|gross",
    re.I,
)
INTENSIVE_RE = re.compile(
    B + r"(rates?|ratio|pct|percent|avg|average|mean|age|current|price|score|rating|margin|load|index|level|grade|bmi|"
    r"lat|lon|speed|weight|height|power|kw|frequency|factor|util|utili[sz]ation|duration|tenure|density)" + E + "|%|"
    r"temp|humid|voltage|pressure|efficiency|latitude|longitude|satisfaction|probability|salary|wage",
    re.I,
)

UNIT_PATTERNS = [
    (re.compile(r"\b(kwh)\b|_kwh|\(kwh\)", re.I), "kWh"),
    (re.compile(r"\b(mwh)\b|_mwh|\(mwh\)", re.I), "MWh"),
    (re.compile(r"\b(kw)\b|_kw$|\(kw\)", re.I), "kW"),
    (re.compile(r"\b(mw)\b|\(mw\)", re.I), "MW"),
    (re.compile(r"\bwatts?\b|\(w\)", re.I), "W"),
    (re.compile(r"volt|\(v\)|_v$", re.I), "V"),
    (re.compile(r"amp|\(a\)|current", re.I), "A"),
    (re.compile(r"°c|celsius|\(c\)|temp.*c$|_c$", re.I), "°C"),
    (re.compile(r"°f|fahrenheit|\(f\)", re.I), "°F"),
    (re.compile(r"temp", re.I), "°"),
    (re.compile(r"humid", re.I), "%"),
    (re.compile(r"%|percent|pct|_rate$|\brate\b|ratio|margin|utili[sz]ation|availability", re.I), "%"),
    (re.compile(r"\(hz\)|frequency", re.I), "Hz"),
    (re.compile(r"\bkg\b|\(kg\)|_kg", re.I), "kg"),
    (re.compile(r"\bkm\b|\(km\)", re.I), "km"),
    (re.compile(r"\bhours?\b|\(h\)|hrs", re.I), "h"),
    (re.compile(r"\bminutes?\b|\(min\)|mins", re.I), "min"),
    (re.compile(r"\bseconds?\b|\(s\)|secs|latency_s", re.I), "s"),
    (re.compile(r"\bms\b|\(ms\)|latency", re.I), "ms"),
    (re.compile(r"\byears?\b|tenure|age", re.I), "yrs"),
]
CURRENCY_NAME_RE = re.compile(
    r"revenue|sales|price|cost|expense|profit|income|salary|wage|amount|spend|budget|payment|fee|usd|eur|gbp|inr|\$|€|£|₹|value|gross|net",
    re.I,
)
SYMBOL_FROM_NAME = [(re.compile(r"usd|\$", re.I), "$"), (re.compile(r"eur|€", re.I), "€"),
                    (re.compile(r"gbp|£", re.I), "£"), (re.compile(r"inr|₹|rs\b|rupee", re.I), "₹")]


@dataclass
class ColumnInfo:
    name: str
    kind: str  # numeric | categorical | datetime | boolean | identifier | text
    dtype: str
    missing: int
    missing_pct: float
    unique: int
    unit: str | None = None
    currency: str | None = None
    additive: bool = False
    integer: bool = False
    note: str | None = None
    stats: dict = field(default_factory=dict)
    top_values: list = field(default_factory=list)


def _to_numeric(s: pd.Series) -> tuple[pd.Series, float, str | None, bool]:
    """Try to coerce a series to numbers. Returns (numeric, success_ratio, currency, had_percent)."""
    nonnull = s.dropna()
    if nonnull.empty:
        return pd.to_numeric(s, errors="coerce"), 0.0, None, False
    st = nonnull.astype(str).str.strip()
    sample = st.head(2000)
    cur = None
    m = sample.str.extract(CURRENCY_RE, expand=False).dropna()
    if len(m) > 0.5 * len(sample):
        sym = m.mode().iloc[0]
        cur = {"USD": "$", "EUR": "€", "GBP": "£", "INR": "₹", "Rs": "₹", "Rs.": "₹"}.get(sym, sym)
    pct = sample.str.endswith("%").mean() > 0.5
    full = s.astype("string").str.strip()
    neg_paren = full.str.match(r"^\(.*\)$", na=False)
    cleaned = full.str.replace(NUM_CLEAN_RE, "", regex=True).str.replace(r"^\((.*)\)$", r"\1", regex=True)
    num = pd.to_numeric(cleaned, errors="coerce")
    num = num.where(~neg_paren, -num)
    ratio = float(num.notna().sum()) / max(1, int(s.notna().sum()))
    return num.astype("float64"), ratio, cur, bool(pct)


def _to_datetime(s: pd.Series) -> tuple[pd.Series, float]:
    nonnull = s.dropna()
    if nonnull.empty:
        return s, 0.0
    sample = nonnull.astype(str).head(500)
    # avoid treating pure numbers as dates
    if pd.to_numeric(sample, errors="coerce").notna().mean() > 0.8:
        return s, 0.0
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        best, best_ratio = None, 0.0
        for kw in ({"format": "ISO8601"}, {"format": "mixed"}, {"format": "mixed", "dayfirst": True}):
            try:
                p = pd.to_datetime(sample, errors="coerce", **kw)
                r = float(p.notna().mean())
            except (ValueError, TypeError):
                continue
            if r > best_ratio:
                best, best_ratio = kw, r
            if r > 0.98:
                break
        if best is None or best_ratio < 0.9:
            return s, best_ratio
        full = pd.to_datetime(s.astype("string"), errors="coerce", **best)
    return full, float(full.notna().sum()) / max(1, int(s.notna().sum()))


BOOL_MAP = {"true": True, "false": False, "yes": True, "no": False, "y": True, "n": False, "t": True, "f": False,
            "1": True, "0": False, "active": True, "inactive": False, "pass": True, "fail": False}


def _infer_unit(name: str) -> str | None:
    for rx, u in UNIT_PATTERNS:
        if rx.search(name):
            return u
    return None


def infer_types(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, ColumnInfo]]:
    """Return a cleaned frame (coerced dtypes) and column metadata."""
    out = {}
    infos: dict[str, ColumnInfo] = {}
    n = len(df)
    for col in df.columns:
        s = df[col]
        name = str(col)
        nonnull = int(s.notna().sum())
        missing = n - nonnull
        kind = "text"
        unit = None
        currency = None
        series = s
        note = None
        lname = name.lower()

        if pd.api.types.is_bool_dtype(s):
            kind = "boolean"
        elif pd.api.types.is_datetime64_any_dtype(s):
            kind = "datetime"
            series = pd.to_datetime(s, errors="coerce")
            try:
                if series.dt.tz is not None:
                    series = series.dt.tz_convert(None)
            except AttributeError:
                pass
        elif pd.api.types.is_numeric_dtype(s):
            kind = "numeric"
            series = pd.to_numeric(s, errors="coerce").astype("float64")
        else:
            uniq_lower = set(s.dropna().astype(str).str.strip().str.lower().unique()[:50])
            if 0 < len(uniq_lower) <= 2 and uniq_lower <= set(BOOL_MAP):
                kind = "boolean"
                series = s.astype(str).str.strip().str.lower().map(BOOL_MAP).where(s.notna())
            else:
                num, r, cur, pct = _to_numeric(s)
                if r >= 0.95 and nonnull > 0:
                    kind, series, currency = "numeric", num, cur
                    if pct:
                        unit = "%"
                else:
                    dt, rd = _to_datetime(s)
                    if rd >= 0.9:
                        kind, series = "datetime", dt
                    else:
                        series = s.astype("string").str.strip()
                        kind = "text"

        nunique = int(series.nunique(dropna=True))
        info = ColumnInfo(name=name, kind=kind, dtype=str(series.dtype), missing=missing,
                          missing_pct=round(100 * missing / n, 2) if n else 0.0, unique=nunique)

        if kind == "numeric":
            vals = series.dropna()
            info.integer = bool(len(vals) and np.all(np.mod(vals.values[:5000], 1) == 0))
            # year-like integer columns named "year" are a time axis
            if info.integer and re.search(r"\byear\b|^year|yr$", lname) and len(vals) and vals.between(1800, 2200).all():
                kind = "datetime"
                series = pd.to_datetime(series.astype("Int64").astype("string") + "-01-01", errors="coerce")
                note = "Integer years interpreted as a time axis."
            elif info.integer and (ID_NAME_RE.search(name) and nunique >= 0.9 * max(1, len(vals))):
                kind = "identifier"
            elif info.integer and nunique == len(vals) and len(vals) > 20 and vals.is_monotonic_increasing and (vals.diff().dropna() == 1).all():
                kind = "identifier"
                note = "Sequential row number."
            elif info.integer and nunique <= 12 and len(vals) > 50 and not ADDITIVE_RE.search(name) and not INTENSIVE_RE.search(name) and vals.min() >= 0 and vals.max() <= 20:
                # small coded integers (e.g. rating 1-5, class labels) remain numeric but flag as ordinal
                note = "Low-cardinality integer (may be an ordinal code)."
            if kind == "numeric":
                unit = unit or _infer_unit(name)
                if not currency and CURRENCY_NAME_RE.search(name) and unit in (None,):
                    for rx, sym in SYMBOL_FROM_NAME:
                        if rx.search(name):
                            currency = sym
                            break
                    else:
                        currency = "" if re.search(r"revenue|sales|price|cost|expense|profit|income|salary|wage|amount|spend|budget|payment|fee", lname) else None
                if unit == "%" and len(vals) and vals.abs().max() <= 1.0 and not str(s.dtype).startswith("string") and "%" not in name:
                    note = (note or "") + " Fractions (0-1) shown as percentages."
                    series = series * 100.0
                additive = bool(ADDITIVE_RE.search(name)) and not bool(re.search(r"avg|average|mean|rate|ratio|pct|percent|%|price", lname))
                if unit in ("%", "°C", "°F", "°", "V", "A", "Hz") and not re.search(r"energy|kwh|mwh", lname):
                    additive = False
                info.additive = additive
        elif kind in ("text",):
            ratio = nunique / max(1, nonnull)
            avg_len = float(series.dropna().astype(str).str.len().head(5000).mean() or 0)
            if ID_NAME_RE.search(name) and ratio > 0.9:
                kind = "identifier"
            elif nunique <= 1 and nonnull:
                kind = "categorical"
                note = "Constant column."
            elif avg_len <= 40 and (nunique <= 50 or ratio <= 0.2 or (nunique <= 200 and ratio <= 0.5)):
                kind = "categorical"
            elif ratio > 0.95 and avg_len <= 40 and nonnull > 20:
                kind = "identifier"
            else:
                kind = "text"
        elif kind == "boolean":
            pass

        info.kind = kind
        info.unit = unit if kind == "numeric" else None
        info.currency = currency if kind == "numeric" else None
        info.note = note.strip() if note else None
        info.dtype = str(series.dtype)
        out[name] = series
        infos[name] = info

    clean = pd.DataFrame(out, index=df.index)
    return clean, infos


def numeric_stats(s: pd.Series) -> dict:
    v = s.dropna().to_numpy(dtype=float)
    if v.size == 0:
        return {}
    q = np.percentile(v, [1, 5, 25, 50, 75, 95, 99])
    from scipy import stats as sps
    res = {
        "count": int(v.size), "mean": float(v.mean()), "median": float(q[3]), "min": float(v.min()),
        "max": float(v.max()), "std": float(v.std(ddof=1)) if v.size > 1 else 0.0,
        "variance": float(v.var(ddof=1)) if v.size > 1 else 0.0, "range": float(v.max() - v.min()),
        "p1": float(q[0]), "p5": float(q[1]), "p25": float(q[2]), "p75": float(q[4]), "p95": float(q[5]), "p99": float(q[6]),
        "iqr": float(q[4] - q[2]), "sum": float(v.sum()),
        "zeros": int((v == 0).sum()), "negatives": int((v < 0).sum()),
    }
    if v.size > 2 and res["std"] > 0:
        res["skew"] = float(sps.skew(v))
        res["kurtosis"] = float(sps.kurtosis(v))
        res["cv"] = float(res["std"] / abs(res["mean"])) if res["mean"] != 0 else None
    return res


def profile(df: pd.DataFrame, infos: dict[str, ColumnInfo], raw_rows: int, sheets: int) -> dict:
    n = len(df)
    dup = int(df.duplicated().sum()) if n <= 2_000_000 else None
    issues = []
    for name, info in infos.items():
        s = df[name]
        if info.kind == "numeric":
            info.stats = numeric_stats(s)
        elif info.kind in ("categorical", "boolean", "text", "identifier"):
            vc = s.astype("string").value_counts(dropna=True).head(10)
            info.top_values = [{"value": str(k), "count": int(c), "pct": round(100 * c / max(1, n), 2)} for k, c in vc.items()]
        elif info.kind == "datetime":
            v = s.dropna()
            if len(v):
                info.stats = {"min": v.min().isoformat(), "max": v.max().isoformat(), "count": int(len(v))}
        if info.missing_pct >= 20:
            issues.append({"severity": "high" if info.missing_pct >= 50 else "medium", "column": name, "type": "Missing values",
                           "detail": f"{info.missing_pct:.1f}% of values are missing ({info.missing:,} rows)."})
        elif info.missing > 0:
            issues.append({"severity": "low", "column": name, "type": "Missing values",
                           "detail": f"{info.missing:,} missing values ({info.missing_pct:.2f}%)."})
        if info.unique <= 1 and n > 1:
            issues.append({"severity": "low", "column": name, "type": "Constant column", "detail": "All non-missing values are identical; it carries no analytical information."})
        if info.kind == "text" and info.unique and s.notna().sum():
            num, r, _, _ = _to_numeric(s)
            if 0.5 <= r < 0.95:
                issues.append({"severity": "medium", "column": name, "type": "Mixed types",
                               "detail": f"{r * 100:.0f}% of values are numeric; the rest are text, so it was not treated as a number."})
    if dup:
        issues.append({"severity": "medium" if dup / max(1, n) > 0.01 else "low", "column": None, "type": "Duplicate records",
                       "detail": f"{dup:,} fully duplicated rows ({100 * dup / max(1, n):.2f}%)."})
    kinds = {}
    for i in infos.values():
        kinds[i.kind] = kinds.get(i.kind, 0) + 1
    total_cells = n * max(1, len(infos))
    miss_cells = sum(i.missing for i in infos.values())
    return {
        "rows": n, "raw_rows": raw_rows, "columns": len(infos), "sheets": sheets, "duplicates": dup,
        "missing_cells": int(miss_cells), "missing_pct": round(100 * miss_cells / max(1, total_cells), 2),
        "kinds": kinds, "quality_issues": issues,
        "quality_score": round(max(0.0, 100 - 100 * miss_cells / max(1, total_cells) - (100 * (dup or 0) / max(1, n)) * 0.5), 1),
        "column_info": [asdict(i) for i in infos.values()],
    }
