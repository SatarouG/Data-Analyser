"""Correlation (Pearson/Spearman/Kendall), covariance, mutual information, PCA and clustering."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats as sps


def correlations(df: pd.DataFrame, cols: list[str], max_rows: int = 200_000) -> dict:
    if len(cols) < 2:
        return {"available": False, "reason": "Needs at least two numeric columns."}
    X = df[cols]
    if len(X) > max_rows:
        X = X.sample(max_rows, random_state=0)
    pear = X.corr(method="pearson", min_periods=10)
    spear = X.corr(method="spearman", min_periods=10)
    kend = X.sample(min(len(X), 5000), random_state=0).corr(method="kendall", min_periods=10) if len(cols) <= 15 else None
    cov = X.cov(min_periods=10)
    pairs = []
    for i, a in enumerate(cols):
        for b in cols[i + 1:]:
            r = pear.loc[a, b]
            if pd.isna(r):
                continue
            sub = X[[a, b]].dropna()
            n = len(sub)
            p = float(sps.pearsonr(sub[a], sub[b]).pvalue) if n > 3 and sub[a].std() > 0 and sub[b].std() > 0 else None
            pairs.append({"a": a, "b": b, "pearson": float(r), "spearman": float(spear.loc[a, b]), "n": int(n), "p_value": p,
                          "strength": _strength(r)})
    pairs.sort(key=lambda d: -abs(d["pearson"]))

    def m(df_):
        return None if df_ is None else [[None if pd.isna(x) else round(float(x), 4) for x in row] for row in df_.to_numpy()]
    return {"available": True, "columns": cols, "pearson": m(pear), "spearman": m(spear), "kendall": m(kend),
            "covariance": m(cov), "top_pairs": pairs[:15],
            "note": "Correlation measures association, not causation."}


def _strength(r: float) -> str:
    a = abs(r)
    s = "very strong" if a >= 0.8 else "strong" if a >= 0.6 else "moderate" if a >= 0.4 else "weak" if a >= 0.2 else "negligible"
    return f"{s} {'positive' if r > 0 else 'negative'}" if a >= 0.2 else s


def pca(df: pd.DataFrame, cols: list[str]) -> dict:
    from sklearn.decomposition import PCA
    from sklearn.preprocessing import StandardScaler
    X = df[cols].dropna()
    if len(cols) < 3 or len(X) < 20:
        return {"available": False, "reason": "PCA needs at least three numeric columns and 20 complete rows."}
    if len(X) > 100_000:
        X = X.sample(100_000, random_state=0)
    Z = StandardScaler().fit_transform(X)
    k = min(len(cols), 8)
    p = PCA(n_components=k).fit(Z)
    ev = p.explained_variance_ratio_
    n90 = int(np.searchsorted(np.cumsum(ev), 0.9) + 1)
    loadings = [{"component": f"PC{i + 1}", "explained_pct": float(ev[i] * 100),
                 "top": sorted([{"column": c, "loading": float(p.components_[i][j])} for j, c in enumerate(cols)],
                               key=lambda d: -abs(d["loading"]))[:4]} for i in range(min(k, 4))]
    proj = p.transform(Z[: min(len(Z), 1500)])[:, :2]
    return {"available": True, "explained_variance_pct": [float(e * 100) for e in ev], "components_for_90pct": n90,
            "loadings": loadings, "projection": proj.round(4).tolist()}


def mutual_info(df: pd.DataFrame, target: str, features: list[str], kind: str) -> list[dict]:
    from sklearn.feature_selection import mutual_info_classif, mutual_info_regression
    d = df[features + [target]].dropna()
    if len(d) < 30 or not features:
        return []
    if len(d) > 20000:
        d = d.sample(20000, random_state=0)
    X = d[features].to_numpy(float)
    y = d[target]
    fn = mutual_info_regression if kind == "regression" else mutual_info_classif
    mi = fn(X, y if kind == "regression" else y.astype(str), random_state=0)
    return sorted([{"feature": f, "mi": float(v)} for f, v in zip(features, mi)], key=lambda r: -r["mi"])


def clustering(df: pd.DataFrame, cols: list[str]) -> dict:
    from sklearn.cluster import KMeans
    from sklearn.decomposition import PCA
    from sklearn.metrics import silhouette_score
    from sklearn.preprocessing import StandardScaler
    X = df[cols].dropna()
    if len(cols) < 2 or len(X) < 30:
        return {"available": False, "reason": "Clustering needs at least two numeric columns and 30 complete rows."}
    fit = X.sample(min(len(X), 20000), random_state=0)
    sc = StandardScaler().fit(fit)
    Z = sc.transform(fit)
    best = None
    scores = []
    for k in range(2, 7):
        if k >= len(Z):
            break
        km = KMeans(n_clusters=k, n_init=5, random_state=0).fit(Z)
        sub = np.random.default_rng(0).choice(len(Z), min(len(Z), 4000), replace=False)
        s = float(silhouette_score(Z[sub], km.labels_[sub]))
        scores.append({"k": k, "silhouette": s})
        if best is None or s > best[0]:
            best = (s, k, km)
    s, k, km = best
    labels = km.labels_
    prof = []
    for c in range(k):
        mask = labels == c
        prof.append({"cluster": c + 1, "size": int(mask.sum()), "share_pct": float(mask.mean() * 100),
                     "means": {col: float(fit[col].to_numpy()[mask].mean()) for col in cols}})
    p2 = PCA(n_components=2).fit(Z)
    proj = p2.transform(Z[:1500])
    quality = "well-separated" if s >= 0.5 else "moderately separated" if s >= 0.3 else "weakly separated"
    return {"available": True, "k": k, "silhouette": s, "quality": quality, "scores": scores, "profiles": prof,
            "points": [[float(a), float(b), int(l)] for (a, b), l in zip(proj, labels[:1500])],
            "method": "K-Means on standardised features; k chosen by silhouette score (2-6)."}
