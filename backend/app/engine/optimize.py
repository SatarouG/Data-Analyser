"""Mathematical optimisation (LP / MILP via SciPy's HiGHS interface).

* solve_problem(): user-defined objective, decision variables, bounds and constraints
* suggest(): data-driven resource-allocation problems derived from the dataset

Optimality claims are only made when the solver proves optimality for a linear
(convex) or mixed-integer linear formulation.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def solve_problem(spec: dict) -> dict:
    from scipy.optimize import Bounds, LinearConstraint, milp
    vars_ = spec.get("variables") or []
    if not vars_:
        return {"status": "error", "message": "Define at least one decision variable."}
    if len(vars_) > 500:
        return {"status": "error", "message": "At most 500 decision variables are supported in the UI solver."}
    n = len(vars_)
    c = np.array([float(v.get("objective", 0) or 0) for v in vars_])
    sense = spec.get("sense", "max")
    obj = -c if sense == "max" else c
    lb = np.array([float(v["lower"]) if v.get("lower") not in (None, "") else 0.0 for v in vars_])
    ub = np.array([float(v["upper"]) if v.get("upper") not in (None, "") else np.inf for v in vars_])
    integ = np.array([1 if v.get("integer") else 0 for v in vars_])
    cons = []
    for k in spec.get("constraints") or []:
        a = np.array([float(x or 0) for x in k["coeffs"]])
        if a.shape[0] != n:
            return {"status": "error", "message": f"Constraint '{k.get('name', '')}' has {a.shape[0]} coefficients; expected {n}."}
        rhs = float(k["rhs"])
        op = k.get("op", "<=")
        lo, hi = (-np.inf, rhs) if op == "<=" else (rhs, np.inf) if op == ">=" else (rhs, rhs)
        cons.append(LinearConstraint(a[None, :], [lo], [hi]))
    res = milp(obj, integrality=integ, bounds=Bounds(lb, ub), constraints=cons or None,
               options={"time_limit": 20, "mip_rel_gap": 1e-6})
    kind = "Mixed-Integer Linear Program" if integ.any() else "Linear Program"
    status_map = {0: "optimal", 1: "iteration/time limit reached", 2: "infeasible", 3: "unbounded", 4: "other"}
    out = {"problem_type": kind, "solver": "HiGHS (scipy.optimize.milp)", "status": status_map.get(res.status, "unknown"),
           "message": res.message}
    if res.x is not None:
        out["values"] = [{"name": v["name"], "value": float(x)} for v, x in zip(vars_, res.x)]
        out["objective_value"] = float(c @ res.x)
        cons_report = []
        for k in spec.get("constraints") or []:
            lhs = float(np.dot([float(x or 0) for x in k["coeffs"]], res.x))
            cons_report.append({"name": k.get("name", ""), "lhs": lhs, "op": k.get("op", "<="), "rhs": float(k["rhs"]),
                                "binding": bool(abs(lhs - float(k["rhs"])) <= 1e-6 * max(1, abs(float(k["rhs"]))))})
        out["constraints"] = cons_report
    if res.status == 0:
        out["optimality"] = ("Proven globally optimal: the problem is linear (convex), so a solver-certified optimum is global."
                             if not integ.any() else
                             "Proven optimal within a relative MIP gap of 1e-6 (branch-and-bound certificate).")
    elif res.status == 1:
        out["optimality"] = "Best solution found within the time limit; optimality is NOT proven."
    return out


def suggest(df: pd.DataFrame, infos, cat_cols: list[str], num_cols: list[str]) -> list[dict]:
    """Suggest resource-allocation LPs: re-allocate a resource column across categories to maximise an outcome column."""
    additive = [c for c in num_cols if infos[c].additive and (df[c].dropna() >= 0).all()]
    out = []
    if len(additive) < 2 or not cat_cols:
        return out
    cat = cat_cols[0]
    # outcome = the additive column most associated with "value"; resource = most "cost-like"
    import re
    res_rx = re.compile(r"cost|expense|spend|budget|hours|energy|consumption|input|resource|investment|units", re.I)
    val_rx = re.compile(r"revenue|sales|profit|income|output|production|value|orders|conversions|gross", re.I)
    resource = next((c for c in additive if res_rx.search(c)), None)
    outcome = next((c for c in additive if val_rx.search(c) and c != resource), None)
    if not resource or not outcome:
        return out
    g = df.groupby(cat, observed=True)[[resource, outcome]].sum()
    g = g[(g[resource] > 0)]
    g = g.sort_values(outcome, ascending=False).head(25)
    if len(g) < 2:
        return out
    eff = (g[outcome] / g[resource]).to_numpy()
    cur = g[resource].to_numpy()
    variables = [{"name": str(k), "objective": float(e), "lower": float(0.5 * r), "upper": float(1.5 * r), "integer": False,
                  "current": float(r)} for k, e, r in zip(g.index, eff, cur)]
    spec = {"title": f"Re-allocate {resource} across {cat} to maximise {outcome}", "sense": "max", "variables": variables,
            "constraints": [{"name": f"Total {resource} ≤ current total", "coeffs": [1.0] * len(variables), "op": "<=",
                             "rhs": float(cur.sum())}],
            "assumptions": [f"Each {cat} returns {outcome} in proportion to {resource} at its historical average rate (linear returns).",
                            f"Each {cat}'s allocation may move between 50% and 150% of its current level.",
                            "Diminishing returns, capacity limits and interactions not in the data are ignored."]}
    sol = solve_problem(spec)
    current_obj = float((eff * cur).sum())
    if sol.get("objective_value") is not None:
        sol["current_objective"] = current_obj
        sol["improvement_pct"] = float((sol["objective_value"] / current_obj - 1) * 100) if current_obj else None
    out.append({"spec": spec, "solution": sol})
    return out
