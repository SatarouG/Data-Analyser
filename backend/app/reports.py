"""Report generation from actual analysis results: PDF, Excel summary, CSV exports."""
from __future__ import annotations

import io
from datetime import datetime

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle  # noqa: E402

from .engine.format import fmt_num  # noqa: E402

NAVY = colors.HexColor("#0b1326")
BLUE = colors.HexColor("#2f8cff")
GRID = colors.HexColor("#d5dbe6")


def _esc(s) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _chart_trend(a: dict) -> io.BytesIO | None:
    tr = a.get("trend") or {}
    fig, ax = plt.subplots(figsize=(7.2, 2.8), dpi=150)
    if tr.get("kind") == "forecast":
        s = pd.DataFrame(tr["series"])
        s["t"] = pd.to_datetime(s["t"])
        ax.plot(s["t"], s["v"], color="#2f8cff", lw=1.4, label=f"Actual {tr['metric']}")
        fc = tr["forecast"]
        if fc.get("available"):
            f = pd.DataFrame(fc["forecast"])
            f["t"] = pd.to_datetime(f["t"])
            ax.fill_between(f["t"], f["lo80"], f["hi80"], color="#a855f7", alpha=0.25, label="80% prediction interval")
            ax.plot(f["t"], f["yhat"], color="#a855f7", lw=1.4, ls="--", label=f"Forecast ({fc['model']})")
        ax.set_title(tr["title"], fontsize=10, loc="left")
    elif tr.get("kind") == "histogram":
        b = tr["bins"]
        ax.bar([x["x0"] for x in b], [x["count"] for x in b], width=[x["x1"] - x["x0"] for x in b], align="edge", color="#2f8cff")
        ax.set_title(tr["title"], fontsize=10, loc="left")
    else:
        plt.close(fig)
        return None
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7, loc="upper left")
    ax.tick_params(labelsize=7)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    return buf


def _chart_dist(a: dict) -> io.BytesIO | None:
    d = a.get("distribution") or {}
    if d.get("kind") != "donut":
        return None
    fig, ax = plt.subplots(figsize=(3.4, 2.6), dpi=150)
    pal = ["#2f8cff", "#a855f7", "#22c55e", "#f59e0b", "#06b6d4"]
    ax.pie([i["value"] for i in d["items"]], labels=[i["label"][:18] for i in d["items"]], colors=pal[: len(d["items"])],
           wedgeprops=dict(width=0.35), textprops={"fontsize": 6}, autopct="%1.0f%%", pctdistance=0.8)
    ax.set_title(d["title"], fontsize=8)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    return buf


def pdf_report(a: dict, user_name: str) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=18 * mm, bottomMargin=16 * mm,
                            title="Data Analyser Report", author="Data Analyser")
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Title"], textColor=NAVY, fontSize=20, alignment=0, spaceAfter=4)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], textColor=BLUE, fontSize=12.5, spaceBefore=10, spaceAfter=4)
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=9, leading=12.5)
    small = ParagraphStyle("s", parent=body, fontSize=7.5, textColor=colors.HexColor("#5b6578"))
    d = a["dataset"]
    p = a["profile"]
    el = [Paragraph("Data Analyser — Analysis Report", h1),
          Paragraph(f"Dataset <b>{_esc(d['name'])}</b> · sheet {_esc(d['sheet'])} · generated {datetime.now():%Y-%m-%d %H:%M} for {_esc(user_name)}", small),
          Spacer(1, 6)]

    def table(rows, widths=None, header=True):
        t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
        st = [("FONT", (0, 0), (-1, -1), "Helvetica", 8), ("GRID", (0, 0), (-1, -1), 0.3, GRID),
              ("VALIGN", (0, 0), (-1, -1), "TOP"), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f4f6fb")])]
        if header:
            st += [("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8)]
        t.setStyle(TableStyle(st))
        return t

    el.append(Paragraph("Executive summary", h2))
    el.append(table([["Rows", "Columns", "Sheets", "Missing cells", "Duplicates", "Quality score"],
                     [f"{p['rows']:,}", p["columns"], p["sheets"], f"{p['missing_pct']}%", f"{p['duplicates'] or 0:,}", f"{p['quality_score']}/100"]]))
    if d.get("time_column"):
        el.append(Paragraph(f"Time axis: <b>{_esc(d['time_column'])}</b> from {d['time_range']['min'][:10]} to {d['time_range']['max'][:10]} ({d['frequency']} aggregation); range filter: {d['date_range']}.", body))
    el.append(Paragraph("Analyses performed: " + ", ".join(_esc(x) for x in d["analysis_tasks"]) + ".", body))
    el.append(Spacer(1, 4))
    el.append(Paragraph("Key performance indicators", h2))
    el.append(table([["KPI", "Value", "Change", "Definition"]] +
                    [[Paragraph(_esc(k["label"]), body), _esc(k["display"]),
                      (f"{k['delta_pct']:+.2f}% {k['delta_label']}" if k.get("delta_pct") is not None else "—"), Paragraph(_esc(k["explanation"]), small)]
                     for k in a["kpis"]], widths=[45 * mm, 30 * mm, 38 * mm, 65 * mm]))
    img = _chart_trend(a)
    if img:
        el.append(Paragraph("Trend & forecast", h2))
        el.append(Image(img, width=178 * mm, height=69 * mm))
    fc = (a.get("trend") or {}).get("forecast") or {}
    if fc.get("available"):
        m = fc["metrics"]
        el.append(Paragraph(f"Selected model: <b>{_esc(fc['model'])}</b> — {_esc(fc['validation'])} MAE {fmt_num(m['mae'])}, RMSE {fmt_num(m['rmse'])}, "
                            f"MASE {m['mase']:.3f}, sMAPE {m['smape']:.2f}%" + (f", MAPE {m['mape']:.2f}%" if m.get('mape') is not None else "")
                            + (f". Held-out 80% PI coverage: {fc['interval_coverage_80_pct']:.0f}%." if fc.get('interval_coverage_80_pct') is not None else "."), body))
        el.append(Paragraph(_esc(fc["interval_note"]), small))
        lb = [["Model", "MAE", "RMSE", "MASE", "sMAPE %", "Selected"]] + [
            [b["model"], fmt_num(b.get("mae")), fmt_num(b.get("rmse")), f"{b['mase']:.3f}" if b.get("mase") is not None else "—",
             f"{b['smape']:.2f}" if b.get("smape") is not None else "—", "✓" if b.get("selected") else ("failed" if b["status"] != "ok" else "")]
            for b in fc["leaderboard"]]
        el.append(table(lb))
        el.append(Paragraph("Limitations: " + _esc(" ".join(fc["limitations"])), small))
    elif fc:
        el.append(Paragraph("Forecast not produced: " + _esc(fc.get("reason", "")), body))
    dimg = _chart_dist(a)
    if dimg:
        el.append(Paragraph("Distribution", h2))
        el.append(Image(dimg, width=88 * mm, height=67 * mm))
    el.append(PageBreak())
    el.append(Paragraph("Statistical summary", h2))
    rows = [["Column", "Type", "Missing", "Mean", "Median", "Std", "Min", "Max"]]
    for c in p["column_info"][:60]:
        st = c.get("stats") or {}
        if c["kind"] == "numeric":
            u, cur = c.get("unit"), c.get("currency")
            rows.append([Paragraph(_esc(c["name"]), small), c["kind"], f"{c['missing_pct']}%"] + [fmt_num(st.get(k), u, cur) for k in ("mean", "median", "std", "min", "max")])
        else:
            tv = ", ".join(f"{t['value']} ({t['pct']}%)" for t in c.get("top_values", [])[:3])
            rows.append([Paragraph(_esc(c["name"]), small), c["kind"], f"{c['missing_pct']}%", Paragraph(_esc(f"{c['unique']:,} unique · {tv}"), small), "", "", "", ""])
    t = table(rows, widths=[38 * mm, 20 * mm, 15 * mm, 21 * mm, 21 * mm, 21 * mm, 21 * mm, 21 * mm])
    el.append(t)
    el.append(Paragraph("Anomalies & events", h2))
    items = a["alerts"]["items"][:25]
    if items:
        el.append(table([["Severity", "Type", "Column", "When/where", "Explanation"]] +
                        [[x["severity"].upper(), x["category"], Paragraph(_esc(x["column"] or "—"), small),
                          (x["timestamp"] or "")[:16].replace("T", " ") or (f"row {x['row']}" if x.get("row") else "—"),
                          Paragraph(_esc(x["explanation"]) + f" <i>[{_esc(x['method'])}]</i>", small)] for x in items],
                        widths=[17 * mm, 28 * mm, 30 * mm, 27 * mm, 76 * mm]))
        el.append(Paragraph(_esc(a["alerts"]["note"]), small))
    else:
        el.append(Paragraph("No significant anomalies detected.", body))
    corr = a.get("correlations") or {}
    if corr.get("available"):
        el.append(Paragraph("Strongest correlations", h2))
        el.append(table([["Pair", "Pearson r", "Spearman ρ", "p-value", "n", "Strength"]] +
                        [[Paragraph(_esc(f"{x['a']} × {x['b']}"), small), f"{x['pearson']:.3f}", f"{x['spearman']:.3f}",
                          f"{x['p_value']:.2g}" if x.get("p_value") is not None else "—", f"{x['n']:,}", x["strength"]] for x in corr["top_pairs"][:10]]))
        el.append(Paragraph("Correlation indicates association, not causation.", small))
    if p["quality_issues"]:
        el.append(Paragraph("Data quality", h2))
        el.append(table([["Severity", "Column", "Issue", "Detail"]] +
                        [[q["severity"], Paragraph(_esc(q["column"] or "—"), small), q["type"], Paragraph(_esc(q["detail"]), small)] for q in p["quality_issues"][:30]],
                        widths=[18 * mm, 40 * mm, 30 * mm, 90 * mm]))

    def footer(canvas, doc_):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#7a8599"))
        canvas.drawString(16 * mm, 9 * mm, "Data Analyser · computed from the uploaded dataset")
        canvas.drawRightString(A4[0] - 16 * mm, 9 * mm, f"Page {doc_.page}")
        canvas.restoreState()
    doc.build(el, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def excel_summary(a: dict, df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        pd.DataFrame([{"KPI": k["label"], "Value": k["value"], "Display": k["display"], "Change %": k.get("delta_pct"),
                       "Change basis": k.get("delta_label"), "Definition": k["explanation"]} for k in a["kpis"]]).to_excel(w, sheet_name="KPIs", index=False)
        rows = []
        for c in a["profile"]["column_info"]:
            r = {"Column": c["name"], "Type": c["kind"], "Unit": c.get("unit"), "Missing": c["missing"], "Missing %": c["missing_pct"], "Unique": c["unique"]}
            r.update({k: v for k, v in (c.get("stats") or {}).items() if not isinstance(v, str)})
            rows.append(r)
        pd.DataFrame(rows).to_excel(w, sheet_name="Statistics", index=False)
        pd.DataFrame(a["alerts"]["items"]).to_excel(w, sheet_name="Anomalies", index=False)
        fc = (a.get("trend") or {}).get("forecast") or {}
        if fc.get("available"):
            pd.DataFrame(fc["forecast"]).rename(columns={"t": "Period", "yhat": "Forecast", "lo80": "PI 80% low", "hi80": "PI 80% high",
                                                          "lo95": "PI 95% low", "hi95": "PI 95% high"}).to_excel(w, sheet_name="Forecast", index=False)
            pd.DataFrame(fc["leaderboard"]).to_excel(w, sheet_name="Forecast models", index=False)
        if a["correlations"].get("available"):
            cols = a["correlations"]["columns"]
            pd.DataFrame(a["correlations"]["pearson"], index=cols, columns=cols).to_excel(w, sheet_name="Correlation (Pearson)")
        for e in a.get("category_analysis", [])[:3]:
            for m in e["metrics"][:2]:
                pd.DataFrame(m["rows"]).to_excel(w, sheet_name=f"{e['category'][:12]}-{m['metric'][:12]}".replace("/", "_")[:31], index=False)
        pd.DataFrame(a["profile"]["quality_issues"]).to_excel(w, sheet_name="Data quality", index=False)
    return buf.getvalue()


def csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode("utf-8-sig")
