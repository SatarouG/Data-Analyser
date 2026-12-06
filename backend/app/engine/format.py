"""Number formatting shared by the engine (explanations, KPIs, reports)."""
from __future__ import annotations

import math


def compact(v: float) -> tuple[float, str]:
    a = abs(v)
    for div, suf in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if a >= div * 10 or (a >= div and suf != "K"):
            return v / div, suf
    return v, ""


def fmt_num(v, unit: str | None = "", currency: str | None = None, digits: int | None = None, compact_ok: bool = True) -> str:
    if v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))):
        return "—"
    v = float(v)
    suf = ""
    if compact_ok and abs(v) >= 10000:
        v, suf = compact(v)
    if digits is None:
        a = abs(v)
        digits = 0 if (a >= 1000 and not suf) else 1 if a >= 100 else (1 if (unit or currency is not None) else 2) if a >= 1 else 3 if a >= 0.01 else 4
        if a == 0:
            digits = 0
    s = f"{v:,.{digits}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".") if digits > 1 and not suf else s
    s += suf
    if currency is not None and currency != "":
        return f"{'-' if s.startswith('-') else ''}{currency}{s.lstrip('-')}"
    if unit:
        return f"{s}%" if unit == "%" else f"{s} {unit}"
    return s
