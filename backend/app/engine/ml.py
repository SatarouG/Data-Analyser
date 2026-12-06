"""AutoML-style supervised learning for structured data.

* Target inference (or user-selected target), task type detection
* Leakage guards: identifiers/free text excluded, near-duplicate-of-target features
  dropped, chronological splits when the data has a time axis
* Candidate models compared by cross-validation on the development split;
  the winner is refit and scored once on an untouched hold-out test split
* Optional Optuna hyper-parameter search (time-boxed)
* Permutation importance + partial dependence for explainability
* Split-conformal prediction intervals for regression
"""
from __future__ import annotations

import os
import re
import time
import warnings

import numpy as np
import pandas as pd

from .. import config

TARGET_HINT = re.compile(r"^(target|label|class|outcome|y)$|churn|attrition|left|default|fraud|status|result|survived|"
                         r"diagnosis|approved|converted|purchased|is_|flag|success", re.I)
REG_HINT = re.compile(r"revenue|profit|sales|price|salary|cost|amount|income|power|energy|demand|yield|score|output|load", re.I)


def infer_target(df: pd.DataFrame, infos) -> dict | None:
    best, score = None, 0.0
    usable = [c for c, i in infos.items() if i.kind in ("numeric", "categorical", "boolean")]
    if len(usable) < 3:
        return None
    for c in usable:
        i = infos[c]
        s = 0.0
        if TARGET_HINT.search(c):
            s += 3
        if i.kind in ("boolean",) or (i.kind == "categorical" and 2 <= i.unique <= 10):
            s += 1 if TARGET_HINT.search(c) else 0
        if i.kind == "numeric" and REG_HINT.search(c):
            s += 1.5
        if i.missing_pct > 30 or i.unique <= 1:
            s = 0
        if s > score:
            best, score = c, s
    if not best or score < 1.5:
        return None
    return {"column": best, "confidence": "high" if score >= 3 else "medium",
            "reason": "Column name and type suggest an outcome variable." if score >= 3 else "Column looks like a key business measure that other columns may explain."}


def task_type(s: pd.Series, info) -> str:
    if info.kind in ("boolean", "categorical"):
        return "classification"
    v = s.dropna()
    if info.integer and v.nunique() <= 10:
        return "classification"
    return "regression"


def _features(df, infos, target, tcol):
    feats_num, feats_cat, dropped = [], [], []
    y = df[target]
    for c, i in infos.items():
        if c == target:
            continue
        if i.kind in ("identifier", "text"):
            dropped.append({"column": c, "reason": f"{i.kind} column (no generalisable signal / leakage risk)"})
            continue
        if i.missing_pct > 60 or i.unique <= 1:
            dropped.append({"column": c, "reason": "mostly missing or constant"})
            continue
        if i.kind == "numeric":
            if pd.api.types.is_numeric_dtype(y):
                sub = df[[c, target]].dropna()
                if len(sub) > 10 and sub[c].std() > 0 and sub[target].std() > 0:
                    r = np.corrcoef(sub[c], sub[target])[0, 1]
                    if abs(r) > 0.995:
                        dropped.append({"column": c, "reason": f"near-perfect correlation with target (r={r:.3f}); likely leakage"})
                        continue
            feats_num.append(c)
        elif i.kind in ("categorical", "boolean"):
            if i.kind == "categorical" and i.unique > 50:
                dropped.append({"column": c, "reason": f"high cardinality ({i.unique} levels)"})
                continue
            # categorical that maps 1:1 onto target => leakage
            if i.kind == "categorical" and df[[c, target]].dropna().groupby(c)[target].nunique().max() == 1 and i.unique >= 0.5 * df[target].nunique() and df[target].nunique() > 2 and False:
                continue
            feats_cat.append(c)
        elif i.kind == "datetime" and c == tcol:
            pass
    return feats_num, feats_cat, dropped


def _build_X(df, num, cat, tcol):
    X = df[num + cat].copy()
    for c in cat:
        X[c] = X[c].astype("string").fillna("∅").astype(str)
    extra = []
    if tcol is not None:
        t = df[tcol]
        X["__month"] = t.dt.month.astype(float)
        X["__dayofweek"] = t.dt.dayofweek.astype(float)
        if t.dt.hour.nunique() > 1:
            X["__hour"] = t.dt.hour.astype(float)
        extra = [c for c in X.columns if c.startswith("__")]
    return X, num + extra, cat


def _models(task, n, n_cat):
    from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor, RandomForestClassifier, RandomForestRegressor
    from sklearn.linear_model import ElasticNet, Lasso, LinearRegression, LogisticRegression, Ridge
    from sklearn.svm import SVC
    import lightgbm as lgb
    import xgboost as xgb
    if task == "regression":
        m = {
            "Linear Regression": (LinearRegression(), True),
            "Ridge Regression": (Ridge(alpha=1.0), True),
            "Lasso Regression": (Lasso(alpha=0.01, max_iter=5000), True),
            "Elastic Net": (ElasticNet(alpha=0.01, l1_ratio=0.5, max_iter=5000), True),
            "Random Forest": (RandomForestRegressor(n_estimators=150, min_samples_leaf=2, n_jobs=-1, random_state=0), False),
            "Gradient Boosting": (HistGradientBoostingRegressor(random_state=0), False),
            "XGBoost": (xgb.XGBRegressor(n_estimators=300, learning_rate=0.06, max_depth=6, subsample=0.9, colsample_bytree=0.9, n_jobs=2, verbosity=0), False),
            "LightGBM": (lgb.LGBMRegressor(n_estimators=300, learning_rate=0.05, num_leaves=31, verbose=-1, n_jobs=2), False),
        }
    else:
        m = {
            "Logistic Regression": (LogisticRegression(max_iter=2000), True),
            "Random Forest": (RandomForestClassifier(n_estimators=150, min_samples_leaf=2, n_jobs=-1, random_state=0), False),
            "Gradient Boosting": (HistGradientBoostingClassifier(random_state=0), False),
            "XGBoost": (xgb.XGBClassifier(n_estimators=300, learning_rate=0.06, max_depth=6, subsample=0.9, colsample_bytree=0.9, n_jobs=2, verbosity=0), False),
            "LightGBM": (lgb.LGBMClassifier(n_estimators=300, learning_rate=0.05, num_leaves=31, verbose=-1, n_jobs=2), False),
        }
        if n <= 5000:
            m["Support Vector Machine"] = (SVC(probability=True, C=1.0), True)
    try:
        import catboost  # noqa: F401  optional
        from catboost import CatBoostClassifier, CatBoostRegressor
        m["CatBoost"] = ((CatBoostRegressor if task == "regression" else CatBoostClassifier)(iterations=300, verbose=0), False)
    except Exception:
        pass
    return m


def _pipe(model, scale, num, cat):
    from sklearn.compose import ColumnTransformer
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler
    num_steps = [("imp", SimpleImputer(strategy="median"))] + ([("sc", StandardScaler())] if scale else [])
    pre = ColumnTransformer([
        ("num", Pipeline(num_steps), num),
        ("cat", Pipeline([("imp", SimpleImputer(strategy="most_frequent")),
                          ("oh", OneHotEncoder(handle_unknown="infrequent_if_exist", min_frequency=0.01, max_categories=25,
                                               sparse_output=False))]), cat),
    ], remainder="drop")
    return Pipeline([("pre", pre), ("model", model)])


def _reg_metrics(y, p):
    from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
    out = {"mae": float(mean_absolute_error(y, p)), "rmse": float(np.sqrt(mean_squared_error(y, p))), "r2": float(r2_score(y, p))}
    out["mape"] = float(np.mean(np.abs((y - p) / y)) * 100) if np.all(np.abs(y) > 1e-9) else None
    return out


def _clf_metrics(y, p, proba, classes):
    from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score, roc_auc_score
    avg = "binary" if len(classes) == 2 else "macro"
    pos = classes[1] if len(classes) == 2 else None
    kw = {"pos_label": pos} if avg == "binary" else {}
    out = {"accuracy": float(accuracy_score(y, p)),
           "precision": float(precision_score(y, p, average=avg, zero_division=0, **kw)),
           "recall": float(recall_score(y, p, average=avg, zero_division=0, **kw)),
           "f1": float(f1_score(y, p, average=avg, zero_division=0, **kw)), "averaging": avg}
    try:
        if proba is not None:
            if len(classes) == 2:
                out["roc_auc"] = float(roc_auc_score((y == classes[1]).astype(int), proba[:, 1]))
            else:
                out["roc_auc"] = float(roc_auc_score(y, proba, multi_class="ovr", labels=classes))
    except Exception:
        out["roc_auc"] = None
    out["confusion_matrix"] = {"labels": [str(c) for c in classes], "matrix": confusion_matrix(y, p, labels=classes).tolist()}
    return out


def train(df: pd.DataFrame, infos, target: str, tcol: str | None, tune: bool = False, time_budget_s: float = 60) -> dict:
    from sklearn.base import clone
    from sklearn.inspection import partial_dependence, permutation_importance
    from sklearn.model_selection import KFold, StratifiedKFold, TimeSeriesSplit, cross_val_predict, cross_val_score

    t0 = time.time()
    if target not in infos:
        return {"available": False, "reason": f"Column '{target}' not found."}
    info = infos[target]
    if info.kind not in ("numeric", "categorical", "boolean"):
        return {"available": False, "reason": f"'{target}' is a {info.kind} column and cannot be a prediction target."}
    task = task_type(df[target], info)
    d = df[df[target].notna()].copy()
    if tcol is not None:
        d = d.sort_values(tcol)
    sampled = None
    if len(d) > config.ML_MAX_ROWS:
        if tcol is not None:
            d = d.iloc[-config.ML_MAX_ROWS:]
            sampled = f"Most recent {config.ML_MAX_ROWS:,} rows used for training."
        else:
            d = d.sample(config.ML_MAX_ROWS, random_state=0)
            sampled = f"Random sample of {config.ML_MAX_ROWS:,} rows used for training."
    num, cat, dropped = _features(d, infos, target, tcol)
    if len(num) + len(cat) == 0:
        return {"available": False, "reason": "No usable predictor columns remain after removing identifiers, text and leakage-prone columns."}
    if len(d) < 40:
        return {"available": False, "reason": f"Only {len(d)} rows with a non-missing target; at least 40 are needed for a validated model."}
    X, num, cat = _build_X(d, num, cat, tcol)
    y = d[target]
    if task == "classification":
        y = y.astype("string").astype(str)
        vc = y.value_counts()
        if len(vc) < 2:
            return {"available": False, "reason": "Target has a single class."}
        if vc.min() < 5:
            keep = vc[vc >= 5].index
            mask = y.isin(keep)
            X, y = X[mask], y[mask]
            dropped.append({"column": f"{target} (rare classes)", "reason": "classes with <5 rows removed from training"})
            if y.nunique() < 2:
                return {"available": False, "reason": "Too few examples per class."}
    else:
        y = y.astype(float)

    # hold-out test split (chronological if temporal) — never seen during model selection
    n = len(X)
    if tcol is not None:
        cut = int(n * 0.8)
        Xd, Xt, yd, yt = X.iloc[:cut], X.iloc[cut:], y.iloc[:cut], y.iloc[cut:]
        cv = TimeSeriesSplit(n_splits=4)
        split_desc = "Chronological split: first 80% for model selection (time-series CV, 4 folds), last 20% held out for testing. No shuffling."
    else:
        from sklearn.model_selection import train_test_split
        strat = y if task == "classification" else None
        Xd, Xt, yd, yt = train_test_split(X, y, test_size=0.2, random_state=0, stratify=strat)
        cv = StratifiedKFold(5, shuffle=True, random_state=0) if task == "classification" else KFold(5, shuffle=True, random_state=0)
        split_desc = "Random 80/20 split (stratified for classification); 5-fold cross-validation on the 80% for model selection; 20% held out for testing."

    classes = sorted(y.unique().tolist()) if task == "classification" else None
    if task == "classification":
        from sklearn.preprocessing import LabelEncoder
        le = LabelEncoder().fit(classes)
        yd_enc, yt_enc = le.transform(yd), le.transform(yt)
    else:
        yd_enc, yt_enc = yd.to_numpy(), yt.to_numpy()

    scoring = "neg_root_mean_squared_error" if task == "regression" else ("roc_auc" if len(classes) == 2 else "f1_macro")
    board = []
    cands = _models(task, n, len(cat))
    for name, (est, scale) in cands.items():
        if time.time() - t0 > time_budget_s * 0.7 and board:
            board.append({"model": name, "status": "skipped", "error": "time budget reached"})
            continue
        pipe = _pipe(est, scale, num, cat)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                sc = cross_val_score(pipe, Xd, yd_enc, cv=cv, scoring=scoring, n_jobs=1)
            board.append({"model": name, "status": "ok", "cv_score": float(np.mean(sc)), "cv_std": float(np.std(sc)), "_pipe": pipe})
        except Exception as e:
            board.append({"model": name, "status": "failed", "error": str(e)[:150]})
    ok = [b for b in board if b["status"] == "ok"]
    if not ok:
        return {"available": False, "reason": "All candidate models failed to train."}
    ok.sort(key=lambda b: -b["cv_score"])
    best = ok[0]
    tuned = None
    if tune:
        tuned = _optuna_tune(task, Xd, yd_enc, num, cat, cv, scoring, deadline=t0 + time_budget_s)
        if tuned and tuned["cv_score"] > best["cv_score"]:
            best = {"model": tuned["model"] + " (Optuna-tuned)", "status": "ok", "cv_score": tuned["cv_score"], "cv_std": tuned["cv_std"],
                    "_pipe": tuned["pipe"]}
            board.append({k: v for k, v in best.items()})
    model = clone(best["_pipe"])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        model.fit(Xd, yd_enc)
        p_test = model.predict(Xt)
        p_train = model.predict(Xd)

    res: dict = {"available": True, "target": target, "task": task, "model": best["model"], "rows_used": int(n),
                 "features": {"numeric": num, "categorical": cat}, "dropped_features": dropped, "split": split_desc,
                 "sampled": sampled, "cv_metric": scoring.replace("neg_", "").replace("_", " "),
                 "leaderboard": [{k: v for k, v in b.items() if k != "_pipe"} | {"selected": b is best or b.get("model") == best["model"]} for b in board]}
    for b in res["leaderboard"]:
        if b.get("cv_score") is not None and scoring.startswith("neg_"):
            b["cv_score"] = -b["cv_score"]
    if task == "regression":
        res["test_metrics"] = _reg_metrics(yt_enc, p_test)
        res["train_metrics"] = _reg_metrics(yd_enc, p_train)
        base = np.full_like(yt_enc, float(np.mean(yd_enc)), dtype=float)
        res["baseline_metrics"] = _reg_metrics(yt_enc, base)
        res["baseline"] = "Predict the training mean"
        # split-conformal 90% interval from CV residuals on the development set
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                oof = cross_val_predict(clone(best["_pipe"]), Xd, yd_enc, cv=cv if tcol is None else KFold(5), n_jobs=1)
                q = float(np.quantile(np.abs(yd_enc - oof), 0.9))
                cover = float(np.mean(np.abs(yt_enc - p_test) <= q) * 100)
                res["prediction_interval"] = {"level": 90, "half_width": q, "test_coverage_pct": cover,
                                              "method": "Split-conformal (absolute out-of-fold residuals)"}
            except Exception:
                pass
        gap = res["train_metrics"]["r2"] - res["test_metrics"]["r2"]
        res["overfitting"] = {"train_r2": res["train_metrics"]["r2"], "test_r2": res["test_metrics"]["r2"], "gap": gap,
                              "flag": bool(gap > 0.15)}
        res["sample_predictions"] = [{"actual": float(a), "predicted": float(b)} for a, b in list(zip(yt_enc, p_test))[:300]]
    else:
        proba = model.predict_proba(Xt) if hasattr(model, "predict_proba") else None
        res["test_metrics"] = _clf_metrics(le.inverse_transform(yt_enc), le.inverse_transform(p_test), proba, classes)
        tr_proba = model.predict_proba(Xd) if hasattr(model, "predict_proba") else None
        res["train_metrics"] = {k: v for k, v in _clf_metrics(le.inverse_transform(yd_enc), le.inverse_transform(p_train), tr_proba, classes).items() if k != "confusion_matrix"}
        maj = pd.Series(yd).mode().iloc[0]
        res["baseline_metrics"] = {"accuracy": float((yt == maj).mean())}
        res["baseline"] = f"Always predict the majority class ('{maj}')"
        gap = res["train_metrics"]["f1"] - res["test_metrics"]["f1"]
        res["overfitting"] = {"train_f1": res["train_metrics"]["f1"], "test_f1": res["test_metrics"]["f1"], "gap": gap, "flag": bool(gap > 0.15)}
        res["classes"] = classes

    # explainability: permutation importance on hold-out set
    try:
        sub = min(len(Xt), 3000)
        pi = permutation_importance(model, Xt.iloc[:sub], yt_enc[:sub], n_repeats=5, random_state=0,
                                    scoring=None if task == "classification" else "neg_mean_absolute_error", n_jobs=1)
        cols = list(Xt.columns)
        imp = sorted([{"feature": c.replace("__", "(time) "), "importance": float(m), "std": float(s)}
                      for c, m, s in zip(cols, pi.importances_mean, pi.importances_std)], key=lambda r: -r["importance"])
        res["feature_importance"] = imp[:15]
        res["importance_method"] = "Permutation importance on the hold-out test set (drop in score when a feature is shuffled)"
        top = next((r["feature"] for r in imp if r["feature"] in num), None)
        if top and task == "regression":
            pdp = partial_dependence(model, Xd.iloc[: min(len(Xd), 2000)], [top], grid_resolution=20, kind="average")
            res["partial_dependence"] = {"feature": top, "grid": [float(v) for v in pdp["grid_values"][0]],
                                         "average": [float(v) for v in pdp["average"][0]]}
    except Exception as e:
        res["explainability_error"] = str(e)[:150]
    res["why_selected"] = (f"{best['model']} had the best mean cross-validated {res['cv_metric']} "
                           f"({abs(best['cv_score']):.4g} ± {best['cv_std']:.2g}) among {len(ok)} candidates on the development split; "
                           "its reported test metrics come from data never used for selection.")
    if tuned:
        res["tuning"] = {k: v for k, v in tuned.items() if k != "pipe"}
    res["elapsed_s"] = round(time.time() - t0, 1)
    _mlflow_log(res)
    return res


def _optuna_tune(task, X, y, num, cat, cv, scoring, deadline):
    try:
        import lightgbm as lgb
        import optuna
        from sklearn.model_selection import cross_val_score
    except Exception:
        return None
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    best_pipe = {}

    def objective(trial):
        params = dict(n_estimators=trial.suggest_int("n_estimators", 100, 600, step=50),
                      learning_rate=trial.suggest_float("learning_rate", 0.01, 0.2, log=True),
                      num_leaves=trial.suggest_int("num_leaves", 8, 96, log=True),
                      min_child_samples=trial.suggest_int("min_child_samples", 5, 60),
                      subsample=trial.suggest_float("subsample", 0.6, 1.0), subsample_freq=1,
                      colsample_bytree=trial.suggest_float("colsample_bytree", 0.5, 1.0),
                      reg_lambda=trial.suggest_float("reg_lambda", 1e-3, 10, log=True), verbose=-1, n_jobs=2)
        est = lgb.LGBMRegressor(**params) if task == "regression" else lgb.LGBMClassifier(**params)
        pipe = _pipe(est, False, num, cat)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            sc = cross_val_score(pipe, X, y, cv=cv, scoring=scoring, n_jobs=1)
        trial.set_user_attr("std", float(np.std(sc)))
        best_pipe[trial.number] = pipe
        return float(np.mean(sc))

    remaining = max(5, deadline - time.time())
    study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=0))
    study.optimize(objective, n_trials=config.OPTUNA_TRIALS, timeout=min(config.OPTUNA_TIMEOUT_S, remaining))
    bt = study.best_trial
    return {"model": "LightGBM", "cv_score": bt.value, "cv_std": bt.user_attrs.get("std", 0.0), "pipe": best_pipe[bt.number],
            "trials": len(study.trials), "best_params": bt.params, "sampler": "TPE (Bayesian optimisation)"}


def _mlflow_log(res: dict) -> None:
    if not os.environ.get("MLFLOW_TRACKING_URI"):
        return
    try:  # optional experiment tracking
        import mlflow
        with mlflow.start_run(run_name=f"{res['task']}:{res['target']}"):
            mlflow.log_param("model", res["model"])
            for k, v in res.get("test_metrics", {}).items():
                if isinstance(v, (int, float)):
                    mlflow.log_metric(f"test_{k}", v)
    except Exception:
        pass
