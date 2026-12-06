"""Time-series utilities: frequency detection, aggregation, trend & seasonality tests,
and a forecasting model-selection pipeline with rolling-origin (walk-forward) validation.

Prediction intervals are *prediction* intervals (for future observations), calibrated
empirically from out-of-sample walk-forward errors (split-conformal style), and their
empirical coverage is reported on a held-out origin.
"""
from __future__ import annotations

import math
import time
import warnings
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats as sps

FREQS = [  # (pandas rule, seconds, label, seasonal period candidates)
    ("s", 1, "second", 60),
    ("min", 60, "minute", 60),
    ("5min", 300, "5-minute", 12),
    ("15min", 900, "15-minute", 96),
    ("h", 3600, "hourly", 24),
    ("D", 86400, "daily", 7),
    ("W", 7 * 86400, "weekly", 52),
    ("MS", 30.44 * 86400, "monthly", 12),
    ("QS", 91.3 * 86400, "quarterly", 4),
    ("YS", 365.25 * 86400, "yearly", 1),
]
HORIZON = {"s": 60, "min": 60, "5min": 24, "15min": 24, "h": 24, "D": 14, "W": 8, "MS": 6, "QS": 4, "YS": 3}


def pick_time_column(df: pd.DataFrame, infos) -> str | None:
    best, score = None, -1.0
    for name, info in infos.items():
        if info.kind != "datetime":
            continue
        s = df[name]
        nn = s.notna().mean()
        uq = s.nunique()
        if uq < 3:
            continue
        sc = nn * 2 + math.log1p(uq)
        if any(k in name.lower() for k in ("date", "time", "timestamp", "period")):
            sc += 1
        if sc > score:
            best, score = name, sc
    return best


def detect_frequency(ts: pd.Series) -> tuple[str, str, int]:
    u = pd.Series(ts.dropna().unique()).sort_values()
    if len(u) < 3:
        return "D", "daily", 7
    d = u.diff().dropna().dt.total_seconds()
    d = d[d > 0]
    med = float(d.median()) if len(d) else 86400
    best = min(FREQS, key=lambda f: abs(math.log(max(med, 1)) - math.log(f[1])))
    return best[0], best[2], best[3]


def coarser(rule: str) -> str | None:
    order = [f[0] for f in FREQS]
    i = order.index(rule)
    # skip to a natural aggregation level
    nxt = {"s": "min", "min": "h", "5min": "h", "15min": "h", "h": "D", "D": "W", "W": "MS", "MS": "QS", "QS": "YS"}
    return nxt.get(rule) if i < len(order) - 1 else None


def rule_meta(rule: str) -> tuple[str, int]:
    for r, _, label, m in FREQS:
        if r == rule:
            return label, m
    return rule, 1


def aggregate(df: pd.DataFrame, tcol: str, cols: list[str], rule: str, how: dict[str, str]) -> pd.DataFrame:
    d = df[[tcol] + cols].dropna(subset=[tcol]).set_index(tcol).sort_index()
    agg = {c: how.get(c, "mean") for c in cols}
    r = d.resample(rule).agg(agg)
    # sums of empty periods are 0 in pandas -> mark as NaN where no observations
    counts = d[cols].resample(rule).count()
    for c in cols:
        r.loc[counts[c] == 0, c] = np.nan
    return r


def display_rule(ts: pd.Series, base_rule: str, max_points: int = 240) -> str:
    rule = base_rule
    span = (ts.max() - ts.min()).total_seconds() if ts.notna().any() else 0
    while True:
        secs = dict((f[0], f[1]) for f in FREQS)[rule]
        if span / secs <= max_points:
            return rule
        nxt = coarser(rule)
        if not nxt:
            return rule
        rule = nxt


def trend_test(y: np.ndarray) -> dict:
    y = np.asarray(y, float)
    y = y[~np.isnan(y)]
    n = len(y)
    if n < 6:
        return {"direction": "insufficient data", "n": n}
    x = np.arange(n)
    tau, p = sps.kendalltau(x, y)
    slope, intercept, lo, hi = sps.theilslopes(y, x)
    mean = np.mean(y)
    rel = slope * n / abs(mean) if mean != 0 else None
    fitted = intercept + slope * x
    resid = y - fitted
    cv = float(np.std(resid) / abs(mean)) if mean != 0 else None
    if p < 0.05 and rel is not None and abs(rel) >= 0.02:
        direction = "increasing" if slope > 0 else "decreasing"
    elif p < 0.05 and rel is None:
        direction = "increasing" if slope > 0 else "decreasing"
    else:
        direction = "stable"
    volatility = "high" if (cv or 0) > 0.25 else "moderate" if (cv or 0) > 0.08 else "low"
    return {"direction": direction, "kendall_tau": float(tau), "p_value": float(p), "slope_per_period": float(slope),
            "change_over_window_pct": float(rel * 100) if rel is not None else None, "volatility": volatility,
            "residual_cv": cv, "n": n, "method": "Mann-Kendall (Kendall's tau) test with Theil-Sen slope"}


def seasonality_test(y: np.ndarray, m: int) -> dict:
    y = np.asarray(y, float)
    y = y[~np.isnan(y)]
    if m <= 1 or len(y) < 2 * m + 2:
        return {"seasonal": False, "period": m, "reason": "series too short for this period" if m > 1 else "no natural period"}
    from statsmodels.tsa.stattools import acf
    yd = y - pd.Series(y).rolling(m, center=True, min_periods=1).mean().to_numpy()
    try:
        a = acf(yd, nlags=m, fft=True)
    except Exception:
        return {"seasonal": False, "period": m}
    r = float(a[m])
    thr = 2 / math.sqrt(len(y))
    return {"seasonal": bool(r > max(0.3, thr)), "period": m, "acf_at_period": r, "threshold": max(0.3, thr)}


# ------------------------------------------------------------------ forecasting
def _fill(y: pd.Series) -> pd.Series:
    return y.interpolate(limit_direction="both")


def m_naive(train, h, m):
    return np.repeat(train[-1], h)


def m_snaive(train, h, m):
    last = train[-m:]
    return np.array([last[i % m] for i in range(h)])


def m_drift(train, h, m):
    n = len(train)
    slope = (train[-1] - train[0]) / max(1, n - 1)
    return train[-1] + slope * np.arange(1, h + 1)


def m_movavg(train, h, m):
    w = max(3, min(m if m > 1 else 7, len(train) // 3))
    return np.repeat(np.mean(train[-w:]), h)


def m_ses(train, h, m):
    from statsmodels.tsa.holtwinters import SimpleExpSmoothing
    return SimpleExpSmoothing(train, initialization_method="estimated").fit().forecast(h)


def m_holt(train, h, m):
    from statsmodels.tsa.holtwinters import ExponentialSmoothing
    return ExponentialSmoothing(train, trend="add", damped_trend=True, initialization_method="estimated").fit().forecast(h)


def m_hw(train, h, m):
    from statsmodels.tsa.holtwinters import ExponentialSmoothing
    return ExponentialSmoothing(train, trend="add", damped_trend=True, seasonal="add", seasonal_periods=m,
                                initialization_method="estimated").fit().forecast(h)


def m_arima(train, h, m):
    from statsmodels.tsa.arima.model import ARIMA
    best, best_aic = None, np.inf
    for order, trend in (((1, 1, 1), "n"), ((0, 1, 1), "n"), ((2, 1, 1), "n"), ((1, 0, 0), "c"), ((1, 0, 1), "c")):
        try:
            res = ARIMA(train, order=order, trend=trend).fit()
            if res.aic < best_aic:
                best, best_aic = res, res.aic
        except Exception:
            continue
    if best is None:
        raise RuntimeError("ARIMA failed")
    return best.forecast(h)


def m_sarima(train, h, m):
    from statsmodels.tsa.statespace.sarimax import SARIMAX
    res = SARIMAX(train, order=(1, 0, 1), seasonal_order=(0, 1, 1, m), trend="c",
                  enforce_stationarity=False, enforce_invertibility=False).fit(disp=False, maxiter=60)
    return res.forecast(h)


def _lag_frame(y: np.ndarray, lags: int):
    X = np.column_stack([y[lags - k - 1: len(y) - k - 1] for k in range(lags)])
    roll = np.array([y[i - lags:i].mean() for i in range(lags, len(y))])
    return np.column_stack([X, roll]), y[lags:]


def m_gbm(train, h, m):
    import lightgbm as lgb
    lags = int(min(max(m, 7) if m > 1 else 7, max(3, len(train) // 4), 28))
    X, t = _lag_frame(np.asarray(train, float), lags)
    model = lgb.LGBMRegressor(n_estimators=200, learning_rate=0.05, num_leaves=15, min_child_samples=5,
                              subsample=0.9, colsample_bytree=0.9, verbose=-1)
    model.fit(X, t)
    hist = list(train)
    out = []
    for _ in range(h):
        last = np.array(hist[-lags:])
        feat = np.concatenate([last[::-1], [last.mean()]])[None, :]
        p = float(model.predict(feat)[0])
        out.append(p)
        hist.append(p)
    return np.array(out)


MODELS = {
    "Naive": m_naive, "Seasonal Naive": m_snaive, "Drift": m_drift, "Moving Average": m_movavg,
    "Simple Exponential Smoothing": m_ses, "Holt (damped trend)": m_holt, "Holt-Winters": m_hw,
    "ARIMA": m_arima, "SARIMA": m_sarima, "LightGBM (lag features)": m_gbm,
}


@dataclass
class FcResult:
    ok: bool
    reason: str | None = None


def _metrics(actual: np.ndarray, pred: np.ndarray, scale: float) -> dict:
    e = actual - pred
    mae = float(np.mean(np.abs(e)))
    rmse = float(np.sqrt(np.mean(e ** 2)))
    denom = np.abs(actual) + np.abs(pred)
    smape = float(np.mean(np.where(denom == 0, 0, 2 * np.abs(e) / np.where(denom == 0, 1, denom))) * 100)
    mape = float(np.mean(np.abs(e / actual)) * 100) if np.all(np.abs(actual) > 1e-9) else None
    mase = float(mae / scale) if scale > 0 else None
    return {"mae": mae, "rmse": rmse, "smape": smape, "mape": mape, "mase": mase}


def forecast_series(y: pd.Series, rule: str, m: int, horizon: int | None = None, time_budget_s: float = 30.0,
                    candidates: list[str] | None = None) -> dict:
    """Select a model via rolling-origin CV and produce a forecast with prediction intervals."""
    y = y.copy()
    t0 = time.time()
    obs = int(y.notna().sum())
    n = len(y)
    if obs < 12 or n < 12:
        return {"available": False, "reason": f"Only {obs} time periods with data; at least 12 are needed for a validated forecast."}
    if y.isna().mean() > 0.3:
        return {"available": False, "reason": "More than 30% of time periods have no data; the series is too sparse to forecast reliably."}
    if y.nunique() <= 1:
        return {"available": False, "reason": "The series is constant; there is nothing to forecast."}
    yf = _fill(y).to_numpy(dtype=float)
    h = horizon or HORIZON.get(rule, 12)
    h = int(max(1, min(h, n // 4)))
    seasonal_info = seasonality_test(yf, m) if m > 1 else {"seasonal": False, "period": m}
    seasonal = seasonal_info.get("seasonal", False)

    names = candidates or ["Naive", "Drift", "Moving Average", "Simple Exponential Smoothing", "Holt (damped trend)", "ARIMA"]
    if candidates is None:
        if m > 1 and n >= 2 * m + h:
            names.insert(1, "Seasonal Naive")
        if seasonal and n >= 2 * m + 2 * h and m <= 52:
            names.append("Holt-Winters")
            if m <= 24 and n <= 1500:
                names.append("SARIMA")
        if n >= 60:
            names.append("LightGBM (lag features)")
        if n > 3000:
            names = [x for x in names if x not in ("ARIMA", "SARIMA")]

    # rolling origins
    n_folds = int(min(5, max(2, (n - max(2 * h, 10)) // h)))
    origins = [n - h * (k + 1) for k in range(n_folds)][::-1]
    origins = [o for o in origins if o >= max(8, (2 * m if "Seasonal Naive" in names else 8))]
    if len(origins) < 2:
        return {"available": False, "reason": "Not enough history for walk-forward validation of a forecast."}
    sm = m if (m > 1 and n > 2 * m) else 1
    scale_train = yf[: origins[0]]
    scale = float(np.mean(np.abs(scale_train[sm:] - scale_train[:-sm]))) if len(scale_train) > sm else 0.0
    if scale == 0:
        scale = float(np.mean(np.abs(np.diff(yf)))) or 1.0

    board = []
    errors: dict[str, list[np.ndarray]] = {}
    for name in names:
        if time.time() - t0 > time_budget_s:
            break
        fn = MODELS[name]
        fold_metrics, fold_err = [], []
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                for o in origins:
                    tr, te = yf[:o], yf[o:o + h]
                    p = np.asarray(fn(tr, len(te), m), float)
                    if not np.all(np.isfinite(p)):
                        raise ValueError("non-finite forecast")
                    fold_metrics.append(_metrics(te, p, scale))
                    fold_err.append(te - p)
        except Exception as e:  # model not applicable to this series
            board.append({"model": name, "status": "failed", "error": str(e)[:120]})
            continue
        agg = {k: (float(np.mean([f[k] for f in fold_metrics])) if all(f[k] is not None for f in fold_metrics) else None)
               for k in fold_metrics[0]}
        board.append({"model": name, "status": "ok", **agg, "folds": len(fold_metrics)})
        errors[name] = fold_err

    ok = [b for b in board if b["status"] == "ok"]
    if not ok:
        return {"available": False, "reason": "No forecasting model could be fitted to this series."}
    ok.sort(key=lambda b: (b["mase"] if b["mase"] is not None else b["rmse"]))
    best = ok[0]
    for b in board:
        b["selected"] = b is best

    # prediction intervals from out-of-sample errors (scaled by sqrt(step) to pool steps)
    errs = errors[best["model"]]
    calib = errs[:-1] if len(errs) >= 3 else errs
    pooled = np.concatenate([np.abs(e) / np.sqrt(np.arange(1, len(e) + 1)) for e in calib])
    q80 = float(np.quantile(pooled, 0.80))
    q95 = float(np.quantile(pooled, 0.95))
    coverage = None
    if len(errs) >= 3:
        last = errs[-1]
        steps = np.sqrt(np.arange(1, len(last) + 1))
        coverage = float(np.mean(np.abs(last) <= q80 * steps) * 100)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            fc = np.asarray(MODELS[best["model"]](yf, h, m), float)
        except Exception:
            fc = m_naive(yf, h, m)
    steps = np.sqrt(np.arange(1, h + 1))
    idx = y.index
    future = pd.date_range(idx[-1], periods=h + 1, freq=idx.freq or pd.infer_freq(idx) or rule)[1:]
    nonneg = bool(np.nanmin(yf) >= 0)
    lo80 = fc - q80 * steps
    lo95 = fc - q95 * steps
    if nonneg:
        lo80, lo95, fc = np.maximum(lo80, 0), np.maximum(lo95, 0), np.maximum(fc, 0)

    naive_row = next((b for b in ok if b["model"] == "Naive"), None)
    skill = None
    if naive_row and naive_row["mase"] and best["mase"] is not None:
        skill = float((1 - best["mase"] / naive_row["mase"]) * 100)
    limitations = []
    if obs < 30:
        limitations.append("Short history (<30 periods): estimates are uncertain.")
    if best["mase"] is not None and best["mase"] >= 1:
        limitations.append("Selected model does not beat a naive baseline by a meaningful margin (MASE ≥ 1); treat the forecast as a baseline.")
    if coverage is not None and coverage < 60:
        limitations.append(f"80% intervals covered only {coverage:.0f}% of held-out values; uncertainty may be underestimated.")
    limitations.append("Forecasts assume past patterns continue and do not account for external events not present in the data.")

    return {
        "available": True,
        "model": best["model"], "horizon": h, "frequency": rule_meta(rule)[0], "rule": rule,
        "seasonal_period": m if seasonal else None, "seasonality": seasonal_info,
        "metrics": {k: best[k] for k in ("mae", "rmse", "mase", "smape", "mape")},
        "skill_vs_naive_pct": skill,
        "interval_coverage_80_pct": coverage,
        "validation": f"Rolling-origin (walk-forward) validation: {len(origins)} origins × {h}-step horizon; no shuffling.",
        "leaderboard": board,
        "forecast": [{"t": t.isoformat(), "yhat": float(v), "lo80": float(a), "hi80": float(v + q80 * s),
                      "lo95": float(b), "hi95": float(v + q95 * s)}
                     for t, v, a, b, s in zip(future, fc, lo80, lo95, steps)],
        "interval_note": "Prediction intervals (80% and 95%) for future observations, calibrated from out-of-sample walk-forward errors. They are not confidence intervals for the mean.",
        "limitations": limitations,
        "elapsed_s": round(time.time() - t0, 2),
    }
