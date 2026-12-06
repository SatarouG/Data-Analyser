"""Data Analyser — FastAPI application."""
from __future__ import annotations

import json
import logging
import uuid
import os
from pathlib import Path

from fastapi import Body, Depends, FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import assistant, auth, config, reports, service
from .db import get_conn, init_db
from .engine import optimize as optmod
from .engine import timeseries as ts
from .engine.analyze import _clean
from .parsing import ParseError, list_sheets, sniff_magic

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")

app = FastAPI(title="Data Analyser API", version="1.0.0", docs_url="/api/docs", openapi_url="/api/openapi.json")
if config.ALLOWED_ORIGINS:
    app.add_middleware(CORSMiddleware, allow_origins=config.ALLOWED_ORIGINS, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"])


@app.on_event("startup")
def _startup():
    init_db()
    service.purge_expired()


CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")


@app.middleware("http")
async def security(request: Request, call_next):
    # CSRF defence in depth: state-changing API calls must carry a custom header
    # (cannot be sent cross-site without a CORS pre-flight) on top of SameSite=Strict cookies.
    if request.url.path.startswith("/api/") and request.method in ("POST", "PUT", "PATCH", "DELETE"):
        if request.headers.get("x-requested-with") != "DataAnalyser":
            return JSONResponse({"detail": "Missing CSRF header."}, status_code=403)
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if not request.url.path.startswith("/api/docs"):
        resp.headers.setdefault("Content-Security-Policy", CSP)
    if request.url.path.startswith("/api/"):
        resp.headers.setdefault("Cache-Control", "no-store")
    return resp


# ================================================================ auth
class SignupIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=100)
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)
    remember: bool = False


@app.post("/api/auth/signup", status_code=201)
def signup(body: SignupIn, request: Request):
    auth.rate_limit(f"signup:{request.client.host if request.client else '?'}", config.SIGNUP_LIMIT_PER_HOUR, 3600)
    u = auth.create_user(body.full_name, body.email, body.password)
    return {"user": auth.public_user(u), "message": "Account created. You can now sign in."}


@app.post("/api/auth/login")
def login(body: LoginIn, request: Request, response: Response):
    ip = request.client.host if request.client else "?"
    key = f"login:{ip}:{body.email.strip().lower()}"
    auth.rate_limit(key, 8, 900)
    u = auth.authenticate(body.email, body.password)
    auth.clear_rate(key)
    auth.issue_session(response, u, body.remember)
    return {"user": auth.public_user(u)}


@app.post("/api/auth/logout")
def logout(response: Response, request: Request):
    try:
        u = auth.current_user(request)
        if request.query_params.get("all") == "1":
            auth.revoke_all_sessions(u["id"])
    except HTTPException:
        pass
    auth.clear_session(response)
    return {"ok": True}


@app.get("/api/auth/me")
def me(user=Depends(auth.current_user)):
    return {"user": auth.public_user(user)}


class ForgotIn(BaseModel):
    email: str = Field(max_length=254)


@app.post("/api/auth/forgot-password")
def forgot(body: ForgotIn, request: Request):
    auth.rate_limit(f"forgot:{request.client.host if request.client else '?'}", 5, 900)
    link = auth.start_password_reset(body.email)
    out = {"message": "If an account exists for that email, a reset link has been sent."}
    if config.EXPOSE_RESET_LINK_IN_DEV and link:
        out["dev_reset_link"] = link
    return out


class ResetIn(BaseModel):
    token: str = Field(max_length=200)
    password: str = Field(max_length=128)


@app.post("/api/auth/reset-password")
def reset(body: ResetIn, request: Request):
    auth.rate_limit(f"reset:{request.client.host if request.client else '?'}", 10, 900)
    auth.complete_password_reset(body.token, body.password)
    return {"message": "Password updated. Please sign in with your new password."}


class ChangePwIn(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(max_length=128)


@app.post("/api/auth/change-password")
def change_pw(body: ChangePwIn, response: Response, user=Depends(auth.current_user)):
    auth.change_password(user, body.current_password, body.new_password)
    fresh = auth.get_user(user["id"])
    auth.issue_session(response, fresh, False)
    return {"message": "Password changed. Other sessions have been signed out."}


class ProfileIn(BaseModel):
    full_name: str | None = Field(default=None, max_length=100)
    ai_consent: bool | None = None
    preferences: dict | None = None


@app.patch("/api/auth/me")
def update_me(body: ProfileIn, user=Depends(auth.current_user)):
    with get_conn() as c:
        if body.full_name is not None:
            if not body.full_name.strip():
                raise HTTPException(422, "Name cannot be empty.")
            c.execute("UPDATE users SET full_name=? WHERE id=?", (body.full_name.strip(), user["id"]))
        if body.ai_consent is not None:
            c.execute("UPDATE users SET ai_consent=? WHERE id=?", (int(body.ai_consent), user["id"]))
        if body.preferences is not None:
            prefs = json.dumps(body.preferences)[:4000]
            c.execute("UPDATE users SET preferences=? WHERE id=?", (prefs, user["id"]))
    return {"user": auth.public_user(auth.get_user(user["id"]))}


class DeleteAccountIn(BaseModel):
    password: str = Field(max_length=128)


@app.post("/api/auth/delete-account")
def delete_account(body: DeleteAccountIn, response: Response, user=Depends(auth.current_user)):
    try:
        auth.ph.verify(user["password_hash"], body.password)
    except Exception:
        raise HTTPException(400, "Password is incorrect.")
    service.delete_user_data(user["id"])
    with get_conn() as c:
        c.execute("DELETE FROM users WHERE id=?", (user["id"],))
    auth.clear_session(response)
    return {"ok": True}


@app.get("/api/config")
def public_config():
    return {"max_upload_bytes": config.MAX_UPLOAD_BYTES, "allowed_extensions": sorted(config.ALLOWED_EXTENSIONS),
            "llm_available": bool(config.ANTHROPIC_API_KEY), "dataset_ttl_days": config.DATASET_TTL_DAYS}


# ================================================================ datasets
@app.post("/api/datasets", status_code=201)
async def upload(request: Request, file: UploadFile = File(...), user=Depends(auth.current_user)):
    name = Path(file.filename or "upload").name[:200]
    ext = Path(name).suffix.lower()
    if ext not in config.ALLOWED_EXTENSIONS:
        raise HTTPException(415, f"Unsupported file type '{ext or 'unknown'}'. Supported: {', '.join(sorted(config.ALLOWED_EXTENSIONS))}.")
    cl = request.headers.get("content-length")
    if cl and int(cl) > config.MAX_UPLOAD_BYTES + 1024 * 1024:
        raise HTTPException(413, "File exceeds the maximum size of 100 MB.")
    did = uuid.uuid4().hex
    d = service.ds_dir(user["id"], did)
    d.mkdir(parents=True, exist_ok=True)
    target = d / f"original{ext}"
    size = 0
    try:
        with target.open("wb") as fh:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > config.MAX_UPLOAD_BYTES:
                    raise HTTPException(413, "File exceeds the maximum size of 100 MB.")
                fh.write(chunk)
        if size == 0:
            raise HTTPException(400, "The file is empty.")
        if not sniff_magic(target, ext):
            raise HTTPException(415, f"File content does not match the {ext} format.")
        try:
            sheets = list_sheets(target, ext)
        except ParseError as e:
            raise HTTPException(422, str(e))
        if not sheets:
            raise HTTPException(422, "The workbook has no sheets.")
    except HTTPException:
        import shutil
        shutil.rmtree(d, ignore_errors=True)
        raise
    ds = service.register_dataset(user["id"], did, name, size, ext, sheets)
    return {"dataset": ds}


@app.get("/api/datasets")
def datasets(user=Depends(auth.current_user)):
    return {"datasets": service.list_datasets(user["id"])}


@app.delete("/api/datasets/{did}")
def remove(did: str, user=Depends(auth.current_user)):
    service.delete_dataset(user["id"], did)
    return {"ok": True}


@app.get("/api/datasets/{did}/preview")
def preview(did: str, sheet: str, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500), user=Depends(auth.current_user)):
    ds = service.get_dataset(user["id"], did)
    try:
        df = service.raw_frame(user["id"], ds, sheet)
    except ParseError as e:
        raise HTTPException(422, str(e))
    part = df.iloc[offset: offset + limit]
    rows = part.astype(object).where(part.notna(), None).map(lambda v: v if isinstance(v, (int, float, str, bool)) or v is None else str(v))
    return {"columns": list(df.columns), "rows": rows.values.tolist(), "offset": offset, "total": int(len(df))}


class AnalyzeIn(BaseModel):
    sheet: str
    date_range: str | None = "all"
    force: bool = False


@app.post("/api/datasets/{did}/analyze")
def analyze_ds(did: str, body: AnalyzeIn, user=Depends(auth.current_user)):
    ds = service.get_dataset(user["id"], did)
    if body.date_range not in (None, "all", "7d", "30d", "90d", "365d"):
        raise HTTPException(422, "Invalid date range.")
    j = service.start_analysis(user["id"], ds, body.sheet, body.date_range, body.force)
    return service.get_job(user["id"], j["id"])


@app.get("/api/jobs/{jid}")
def job(jid: str, user=Depends(auth.current_user)):
    return service.get_job(user["id"], jid)


def _need_analysis(user, did, sheet, rng):
    ds = service.get_dataset(user["id"], did)
    got = service.get_analysis(user["id"], ds, sheet, rng)
    if not got:
        raise HTTPException(409, "Analysis not available yet. Run the analysis first.")
    return ds, got


@app.get("/api/datasets/{did}/analysis")
def analysis(did: str, sheet: str, date_range: str = "all", user=Depends(auth.current_user)):
    _, (res, _, _) = _need_analysis(user, did, sheet, date_range)
    return res


class ChatIn(BaseModel):
    sheet: str
    date_range: str = "all"
    message: str = Field(min_length=1, max_length=2000)
    history: list[dict] = []


@app.post("/api/datasets/{did}/chat")
def chat(did: str, body: ChatIn, user=Depends(auth.current_user)):
    _, (res, df, infos) = _need_analysis(user, did, body.sheet, body.date_range)
    use_llm = bool(config.ANTHROPIC_API_KEY) and bool(user["ai_consent"])
    out = assistant.answer(df, infos, res, body.message, body.history[-8:], use_llm)
    return _clean(out)


class ForecastIn(BaseModel):
    sheet: str
    date_range: str = "all"
    metric: str
    horizon: int | None = Field(default=None, ge=1, le=365)


@app.post("/api/datasets/{did}/forecast")
def forecast(did: str, body: ForecastIn, user=Depends(auth.current_user)):
    _, (res, df, infos) = _need_analysis(user, did, body.sheet, body.date_range)
    tcol = res["dataset"]["time_column"]
    if tcol is None:
        return {"available": False, "reason": "The dataset has no date/time column, so time-series forecasting does not apply."}
    if body.metric not in infos or infos[body.metric].kind != "numeric":
        raise HTTPException(422, "Choose a numeric column.")
    base, _, _ = ts.detect_frequency(df[tcol])
    rule = ts.display_rule(df[tcol], base, 400)
    _, m = ts.rule_meta(rule)
    how = "sum" if infos[body.metric].additive else "mean"
    y = ts.aggregate(df, tcol, [body.metric], rule, {body.metric: how})[body.metric]
    fc = ts.forecast_series(y, rule, m, horizon=body.horizon, time_budget_s=45)
    fc["metric"] = body.metric
    fc["agg"] = how
    fc["unit"] = infos[body.metric].unit
    fc["currency"] = infos[body.metric].currency
    fc["series"] = [{"t": t.isoformat(), "v": None if v != v else float(v)} for t, v in y.items()]
    fc["trend"] = ts.trend_test(y.to_numpy())
    return _clean(fc)


class MLIn(BaseModel):
    sheet: str
    target: str
    tune: bool = False


@app.post("/api/datasets/{did}/ml")
def ml(did: str, body: MLIn, user=Depends(auth.current_user)):
    ds = service.get_dataset(user["id"], did)
    j = service.start_ml(user["id"], ds, body.sheet, body.target, body.tune)
    return service.get_job(user["id"], j["id"])


@app.get("/api/datasets/{did}/ml")
def ml_latest(did: str, sheet: str, user=Depends(auth.current_user)):
    service.get_dataset(user["id"], did)
    return {"job": service.latest_ml(user["id"], did, sheet)}


@app.post("/api/optimize")
def optimize(spec: dict = Body(...), user=Depends(auth.current_user)):
    try:
        return _clean(optmod.solve_problem(spec))
    except (KeyError, ValueError, TypeError) as e:
        raise HTTPException(422, f"Invalid problem definition: {e}")


@app.get("/api/datasets/{did}/export/{kind}")
def export(did: str, kind: str, sheet: str, date_range: str = "all", user=Depends(auth.current_user)):
    ds, (res, df, infos) = _need_analysis(user, did, sheet, date_range)
    stem = Path(ds["name"]).stem[:60].replace('"', "")
    if kind == "pdf":
        data, mt, fn = reports.pdf_report(res, user["full_name"]), "application/pdf", f"{stem} - analysis report.pdf"
    elif kind == "xlsx":
        data, mt, fn = reports.excel_summary(res, df), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", f"{stem} - summary.xlsx"
    elif kind == "csv":
        data, mt, fn = reports.csv_bytes(df), "text/csv", f"{stem} - processed.csv"
    elif kind == "anomalies":
        import pandas as pd
        data, mt, fn = reports.csv_bytes(pd.DataFrame(res["alerts"]["items"])), "text/csv", f"{stem} - anomalies.csv"
    elif kind == "statistics":
        import pandas as pd
        rows = [{"column": c["name"], "type": c["kind"], "unit": c.get("unit"), "missing": c["missing"], "unique": c["unique"],
                 **{k: v for k, v in (c.get("stats") or {}).items()}} for c in res["profile"]["column_info"]]
        data, mt, fn = reports.csv_bytes(pd.DataFrame(rows)), "text/csv", f"{stem} - statistics.csv"
    elif kind == "forecast":
        import pandas as pd
        fc = (res.get("trend") or {}).get("forecast") or {}
        if not fc.get("available"):
            raise HTTPException(404, "No forecast is available for this dataset.")
        data, mt, fn = reports.csv_bytes(pd.DataFrame(fc["forecast"])), "text/csv", f"{stem} - forecast.csv"
    else:
        raise HTTPException(404, "Unknown export type.")
    from urllib.parse import quote
    return Response(data, media_type=mt, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(fn)}"})


@app.get("/api/health")
def health():
    return {"ok": True}


# ================================================================ SPA
DIST = Path(os.environ["DA_FRONTEND_DIST"]) if os.environ.get("DA_FRONTEND_DIST") else Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    if path.startswith("api/"):
        raise HTTPException(404)
    f = (DIST / path).resolve()
    if path and f.is_file() and DIST in f.parents:
        return FileResponse(f)
    idx = DIST / "index.html"
    if idx.exists():
        return FileResponse(idx, headers={"Cache-Control": "no-cache"})
    return JSONResponse({"detail": "Frontend not built. Run `npm run build` in frontend/."}, status_code=404)
