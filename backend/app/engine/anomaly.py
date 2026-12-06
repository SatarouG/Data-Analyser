"""Anomaly detection.

Univariate: robust z-score (median/MAD) corroborated by Tukey's extreme IQR fences.
Temporal:   residuals from a rolling-median baseline on the aggregated series.
Multivariate: consensus of Isolation Forest, Local Outlier Factor and PCA
reconstruction error (a row is reported only when >=2 methods agree).
Threshold / data-quality checks are reported separately.

Flagged values are *statistical* anomalies, not confirmed faults.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .. import config
from .format import fmt_num

MAD_K = 1.4826


def _robust_z(v: np.ndarray) -> tuple[np.ndarray, float, float]:
    med = np.nanmedian(v)
    mad = np.nanmedian(np.abs(v - med)) * MAD_K
    if mad == 0 or not np.isfinite(mad):
        # fall back to mean absolute deviation scaled
        mad = np.nanmean(np.abs(v - med)) * 1.2533
    if mad == 0 or not np.isfinite(mad):
        return np.zeros_like(v), med, 0.0
    return (v - med) / mad, med, mad


def _sev(rz: float) -> str:
    a = abs(rz)
    return "high" if a >= 8 else "medium" if a >= 5 else "low"


def _row_label(df, i, tcol):
    if tcol is not None:
        t = df[tcol].iloc[i]
        if pd.notna(t):
            return pd.Timestamp(t).isoformat()
    return None


def univariate(df: pd.DataFrame, cols: list[str], infos, tcol: str | None, per_col: int = 5) -> list[dict]:
    out = []
    for c in cols:
        v = df[c].to_numpy(dtype=float)
        ok = ~np.isnan(v)
        if ok.sum() < 20 or np.nanstd(v) == 0:
            continue
        rz, med, mad = _robust_z(v)
        q1, q3 = np.nanpercentile(v, [25, 75])
        iqr = q3 - q1
        lo, hi = q1 - 3 * iqr, q3 + 3 * iqr
        flag = ok & (np.abs(rz) > 3.5) & ((v < lo) | (v > hi))
        idx = np.where(flag)[0]
        if not len(idx):
            continue
        frac = len(idx) / ok.sum()
        order = idx[np.argsort(-np.abs(rz[idx]))][:per_col]
        unit = infos[c].unit or ""
        for i in order:
            out.append({
                "category": "Statistical outlier", "severity": _sev(rz[i]), "column": c, "row": int(i) + 1,
                "timestamp": _row_label(df, i, tcol), "value": float(v[i]), "expected": float(med),
                "deviation": float(v[i] - med), "score": float(abs(rz[i])),
                "method": "Robust z-score (MAD) + IQR extreme fence",
                "explanation": (f"{c} = {fmt_num(v[i], unit)} is {abs(rz[i]):.1f} robust standard deviations "
                                f"{'above' if rz[i] > 0 else 'below'} the median ({fmt_num(med, unit)}) and outside the "
                                f"3×IQR fence [{fmt_num(lo, unit)}, {fmt_num(hi, unit)}]."
                                + (f" {len(idx):,} values ({frac * 100:.2f}%) in this column are similarly extreme." if len(idx) > 1 else "")),
            })
    return out


def temporal(series: dict[str, pd.Series], infos, window: int = 7) -> list[dict]:
    out = []
    for c, y in series.items():
        y = y.dropna()
        if len(y) < max(20, 3 * window):
            continue
        base = y.rolling(window, center=True, min_periods=max(3, window // 2)).median()
        resid = (y - base).dropna()
        rz, _, mad = _robust_z(resid.to_numpy())
        if mad == 0:
            continue
        unit = infos[c].unit or ""
        hits = np.where(np.abs(rz) > 4.0)[0]
        for k in hits[np.argsort(-np.abs(rz[hits]))][:4]:
            t = resid.index[k]
            out.append({
                "category": "Unusual change", "severity": _sev(rz[k]), "column": c, "row": None,
                "timestamp": pd.Timestamp(t).isoformat(), "value": float(y.loc[t]), "expected": float(base.loc[t]),
                "deviation": float(y.loc[t] - base.loc[t]), "score": float(abs(rz[k])),
                "method": f"Rolling-median ({window}-period) residual, robust z > 4",
                "explanation": (f"Period value {fmt_num(y.loc[t], unit)} deviates from the local baseline "
                                f"{fmt_num(base.loc[t], unit)} by {abs(rz[k]):.1f} robust SDs of typical period-to-period residuals."),
            })
    return out


def multivariate(df: pd.DataFrame, cols: list[str], tcol: str | None, top: int = 8) -> tuple[list[dict], dict]:
    from sklearn.decomposition import PCA
    from sklearn.ensemble import IsolationForest
    from sklearn.neighbors import LocalOutlierFactor
    from sklearn.preprocessing import RobustScaler

    meta = {"applied": False}
    if len(cols) < 2:
        meta["reason"] = "Needs at least two numeric columns."
        return [], meta
    X = df[cols].copy()
    keep = X.notna().all(axis=1)
    X = X[keep]
    if len(X) < 100:
        meta["reason"] = "Needs at least 100 complete rows."
        return [], meta
    rows = np.where(keep.to_numpy())[0]
    if len(X) > config.ANOMALY_MAX_ROWS:
        sel = np.random.default_rng(0).choice(len(X), config.ANOMALY_MAX_ROWS, replace=False)
        sel.sort()
        X, rows = X.iloc[sel], rows[sel]
        meta["sampled"] = int(config.ANOMALY_MAX_ROWS)
    Z = RobustScaler().fit_transform(X.to_numpy(float))
    Z = np.clip(Z, -50, 50)
    cont = 0.01
    k = max(1, int(len(Z) * cont))
    iso = IsolationForest(n_estimators=150, contamination=cont, random_state=0, n_jobs=-1).fit(Z)
    s_if = -iso.score_samples(Z)
    flags = {"Isolation Forest": set(np.argsort(-s_if)[:k])}
    if len(Z) <= 20000:
        lof = LocalOutlierFactor(n_neighbors=min(35, len(Z) - 1), contamination=cont)
        lof.fit(Z)
        s_lof = -lof.negative_outlier_factor_
        flags["Local Outlier Factor"] = set(np.argsort(-s_lof)[:k])
    nc = max(1, min(len(cols) - 1, int(np.ceil(len(cols) * 0.6))))
    pca = PCA(n_components=nc).fit(Z)
    recon = pca.inverse_transform(pca.transform(Z))
    s_pca = ((Z - recon) ** 2).sum(axis=1)
    flags["PCA reconstruction error"] = set(np.argsort(-s_pca)[:k])
    votes: dict[int, list[str]] = {}
    for m, s in flags.items():
        for i in s:
            votes.setdefault(i, []).append(m)
    consensus = [i for i, v in votes.items() if len(v) >= 2]
    consensus.sort(key=lambda i: -s_if[i])
    meta.update({"applied": True, "methods": list(flags), "candidates_per_method": k, "consensus": len(consensus),
                 "columns": cols})
    out = []
    med = np.median(Z, axis=0)
    for i in consensus[:top]:
        contrib = np.abs(Z[i] - med)
        order = np.argsort(-contrib)[:2]
        drivers = ", ".join(f"{cols[j]} = {fmt_num(X.iloc[i, j])}" for j in order)
        r = int(rows[i])
        out.append({
            "category": "Multivariate anomaly", "severity": "high" if len(votes[i]) == len(flags) else "medium",
            "column": ", ".join(cols[j] for j in order), "row": r + 1, "timestamp": _row_label(df, r, tcol),
            "value": None, "expected": None, "deviation": None, "score": float(s_if[i]),
            "method": " + ".join(votes[i]),
            "explanation": f"Unusual combination of values (flagged by {len(votes[i])} of {len(flags)} methods). Largest contributors: {drivers}.",
        })
    return out, meta


def thresholds(df: pd.DataFrame, infos) -> list[dict]:
    out = []
    for c, info in infos.items():
        if info.kind != "numeric":
            continue
        v = df[c].dropna()
        if len(v) < 10:
            continue
        if info.unit == "%" and not any(k in c.lower() for k in ("growth", "change", "delta", "return", "diff")):
            bad = v[(v < 0) | (v > 100)]
            if 0 < len(bad) < len(v) * 0.5:
                out.append({"category": "Threshold violation", "severity": "medium", "column": c, "row": int(bad.index[0]) + 1,
                            "timestamp": None, "value": float(bad.iloc[0]), "expected": None, "deviation": None, "score": float(len(bad)),
                            "method": "Domain bound check (0-100%)",
                            "explanation": f"{len(bad):,} value(s) of this percentage column fall outside 0-100%."})
        neg = v[v < 0]
        if 0 < len(neg) <= 0.005 * len(v):
            out.append({"category": "Threshold violation", "severity": "low", "column": c, "row": int(neg.index[0]) + 1,
                        "timestamp": None, "value": float(neg.iloc[0]), "expected": None, "deviation": None, "score": float(len(neg)),
                        "method": "Sign consistency check",
                        "explanation": f"{len(neg):,} negative value(s) in a column that is otherwise non-negative (>99.5% ≥ 0). Possibly a data-entry issue or a legitimate reversal."})
    return out


def quality_alerts(profile: dict) -> list[dict]:
    out = []
    for q in profile["quality_issues"]:
        if q["severity"] == "low" and q["type"] == "Missing values":
            continue
        out.append({"category": "Data quality", "severity": q["severity"], "column": q["column"], "row": None, "timestamp": None,
                    "value": None, "expected": None, "deviation": None, "score": 0.0, "method": "Data profiling",
                    "explanation": f"{q['type']}: {q['detail']}"})
    return out


SEV_RANK = {"high": 0, "medium": 1, "low": 2}


def run_all(df, infos, num_cols, tcol, agg_series, profile, m_window=7) -> dict:
    items = []
    items += univariate(df, num_cols[:10], infos, tcol)
    items += temporal(agg_series, infos, window=max(5, min(m_window, 25)))
    mv, meta = multivariate(df, num_cols[:12], tcol)
    items += mv
    items += thresholds(df, infos)
    items += quality_alerts(profile)
    items.sort(key=lambda a: (SEV_RANK[a["severity"]], -(a["score"] or 0)))
    for k, a in enumerate(items):
        a["id"] = k + 1
    counts = {s: sum(1 for a in items if a["severity"] == s) for s in ("high", "medium", "low")}
    return {"items": items, "counts": counts, "multivariate": meta,
            "note": "Anomalies are statistical observations, not confirmed operational faults. Review them in context."}
