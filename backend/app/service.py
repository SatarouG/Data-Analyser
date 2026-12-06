"""Dataset storage (per-user, isolated), background jobs and result caching."""
from __future__ import annotations

import json
import logging
import pickle
import shutil
import threading
import time
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
from fastapi import HTTPException

from . import config
from .db import get_conn
from .engine.analyze import analyze
from .engine import ml as mlmod
from .engine.profile import infer_types
from .parsing import list_sheets, read_sheet

log = logging.getLogger("service")
executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="analysis")


# ---------------------------------------------------------------- storage
def user_dir(uid: str) -> Path:
    d = config.UPLOAD_DIR / uid
    d.mkdir(parents=True, exist_ok=True)
    return d


def ds_dir(uid: str, did: str) -> Path:
    return user_dir(uid) / did


def get_dataset(uid: str, did: str) -> dict:
    """Fetch dataset metadata, enforcing ownership (other users' datasets are invisible)."""
    with get_conn() as c:
        r = c.execute("SELECT * FROM datasets WHERE id=? AND user_id=?", (did, uid)).fetchone()
    if not r:
        raise HTTPException(404, "Dataset not found.")
    d = dict(r)
    d["sheets"] = json.loads(d["sheets"])
    return d


def list_datasets(uid: str) -> list[dict]:
    with get_conn() as c:
        rows = c.execute("SELECT * FROM datasets WHERE user_id=? ORDER BY created_at DESC", (uid,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["sheets"] = json.loads(d["sheets"])
        out.append(d)
    return out


def register_dataset(uid: str, did: str, name: str, size: int, ext: str, sheets: list[str]) -> dict:
    with get_conn() as c:
        n = c.execute("SELECT COUNT(*) FROM datasets WHERE user_id=?", (uid,)).fetchone()[0]
        if n >= config.MAX_DATASETS_PER_USER:
            old = c.execute("SELECT id FROM datasets WHERE user_id=? ORDER BY created_at ASC LIMIT 1", (uid,)).fetchone()
            if old:
                _remove(uid, old["id"], c)
        c.execute("INSERT INTO datasets(id,user_id,name,size_bytes,ext,sheets,created_at) VALUES(?,?,?,?,?,?,?)",
                  (did, uid, name, size, ext, json.dumps(sheets), datetime.now(timezone.utc).isoformat()))
    return get_dataset(uid, did)


def _remove(uid, did, conn):
    conn.execute("DELETE FROM datasets WHERE id=? AND user_id=?", (did, uid))
    shutil.rmtree(ds_dir(uid, did), ignore_errors=True)
    cache.drop_prefix(f"{uid}:{did}:")


def delete_dataset(uid: str, did: str) -> None:
    get_dataset(uid, did)
    with get_conn() as c:
        _remove(uid, did, c)


def delete_user_data(uid: str) -> None:
    shutil.rmtree(config.UPLOAD_DIR / uid, ignore_errors=True)
    cache.drop_prefix(f"{uid}:")


def purge_expired() -> None:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=config.DATASET_TTL_DAYS)).isoformat()
    with get_conn() as c:
        for r in c.execute("SELECT id, user_id FROM datasets WHERE created_at < ?", (cutoff,)).fetchall():
            _remove(r["user_id"], r["id"], c)


# ---------------------------------------------------------------- cache
class LRU:
    def __init__(self, cap: int):
        self.cap, self.d, self.lock = cap, OrderedDict(), threading.Lock()

    def get(self, k):
        with self.lock:
            if k in self.d:
                self.d.move_to_end(k)
                return self.d[k]
        return None

    def put(self, k, v):
        with self.lock:
            self.d[k] = v
            self.d.move_to_end(k)
            while len(self.d) > self.cap:
                self.d.popitem(last=False)

    def drop_prefix(self, p):
        with self.lock:
            for k in [k for k in self.d if k.startswith(p)]:
                del self.d[k]


cache = LRU(24)        # analysis results + typed frames
frames = LRU(6)        # raw parsed frames (memory heavy)


def raw_frame(uid: str, ds: dict, sheet: str) -> pd.DataFrame:
    if sheet not in ds["sheets"]:
        raise HTTPException(400, "Unknown sheet.")
    key = f"{uid}:{ds['id']}:raw:{sheet}"
    f = frames.get(key)
    if f is not None:
        return f
    d = ds_dir(uid, ds["id"])
    pk = d / f"sheet_{ds['sheets'].index(sheet)}.pkl"
    if pk.exists():
        f = pd.read_pickle(pk)  # written by this server only
    else:
        f = read_sheet(d / f"original{ds['ext']}", ds["ext"], sheet)
        f.to_pickle(pk)
    frames.put(key, f)
    return f


# ---------------------------------------------------------------- jobs
jobs: dict[str, dict] = {}
jobs_lock = threading.Lock()


def _new_job(uid, kind, key) -> dict:
    j = {"id": uuid.uuid4().hex, "user_id": uid, "kind": kind, "key": key, "status": "queued", "stage": "Queued", "progress": 0.0,
         "error": None, "created": time.time()}
    with jobs_lock:
        # drop old finished jobs
        for k in [k for k, v in jobs.items() if time.time() - v["created"] > 3600]:
            del jobs[k]
        jobs[j["id"]] = j
    return j


def get_job(uid: str, jid: str) -> dict:
    j = jobs.get(jid)
    if not j or j["user_id"] != uid:
        raise HTTPException(404, "Job not found.")
    return {k: v for k, v in j.items() if k not in ("user_id",)}


def analysis_key(uid, did, sheet, rng):
    return f"{uid}:{did}:analysis:{sheet}:{rng or 'all'}"


def get_analysis(uid: str, ds: dict, sheet: str, rng: str | None):
    """Return (analysis, typed_df, infos) from cache or disk, or None if not computed."""
    key = analysis_key(uid, ds["id"], sheet, rng)
    hit = cache.get(key)
    if hit:
        return hit
    p = ds_dir(uid, ds["id"]) / f"analysis_{ds['sheets'].index(sheet)}_{rng or 'all'}.pkl"
    if p.exists():
        try:
            with p.open("rb") as fh:
                hit = pickle.load(fh)  # written by this server only
            cache.put(key, hit)
            return hit
        except Exception:
            p.unlink(missing_ok=True)
    return None


def start_analysis(uid: str, ds: dict, sheet: str, rng: str | None, force: bool = False) -> dict:
    key = analysis_key(uid, ds["id"], sheet, rng)
    if not force and get_analysis(uid, ds, sheet, rng):
        j = _new_job(uid, "analysis", key)
        j.update(status="done", stage="Complete (cached)", progress=1.0)
        return j
    with jobs_lock:
        for j in jobs.values():
            if j["key"] == key and j["status"] in ("queued", "running"):
                return j
    j = _new_job(uid, "analysis", key)

    def run():
        j["status"] = "running"
        try:
            j.update(stage="Parsing file", progress=0.03)
            raw = raw_frame(uid, ds, sheet)
            if raw.empty:
                raise ValueError("The selected sheet contains no tabular data.")

            def prog(stage, f):
                j.update(stage=stage, progress=f)
            res, df, infos = analyze(raw, name=ds["name"], sheet=sheet, sheets=len(ds["sheets"]), date_range=rng, progress=prog)
            res["dataset"]["id"] = ds["id"]
            res["dataset"]["size_bytes"] = ds["size_bytes"]
            res["dataset"]["sheets"] = ds["sheets"]
            payload = (res, df, infos)
            cache.put(key, payload)
            p = ds_dir(uid, ds["id"]) / f"analysis_{ds['sheets'].index(sheet)}_{rng or 'all'}.pkl"
            with p.open("wb") as fh:
                pickle.dump(payload, fh, protocol=pickle.HIGHEST_PROTOCOL)
            j.update(status="done", stage="Complete", progress=1.0)
            # follow-up: automatic model training when a target is inferred
            if res.get("target_suggestion") and (rng in (None, "all")):
                start_ml(uid, ds, sheet, res["target_suggestion"]["column"], tune=False)
        except Exception as e:
            log.exception("analysis failed")
            j.update(status="error", error=str(e)[:400], stage="Failed")

    executor.submit(run)
    return j


def ml_key(uid, did, sheet, target, tune):
    return f"{uid}:{did}:ml:{sheet}:{target}:{int(tune)}"


def start_ml(uid: str, ds: dict, sheet: str, target: str, tune: bool) -> dict:
    key = ml_key(uid, ds["id"], sheet, target, tune)
    hit = cache.get(key)
    if hit:
        j = _new_job(uid, "ml", key)
        j.update(status="done", stage="Complete (cached)", progress=1.0, result=hit)
        return j
    with jobs_lock:
        for j in jobs.values():
            if j["key"] == key and j["status"] in ("queued", "running"):
                return j
    j = _new_job(uid, "ml", key)

    def run():
        j.update(status="running", stage="Training candidate models", progress=0.2)
        try:
            got = get_analysis(uid, ds, sheet, None)
            if got:
                _, df, infos = got
            else:
                df, infos = infer_types(raw_frame(uid, ds, sheet))
            from .engine.timeseries import pick_time_column
            tcol = pick_time_column(df, infos)
            res = mlmod.train(df, infos, target, tcol, tune=tune, time_budget_s=90 if tune else 45)
            from .engine.analyze import _clean
            res = _clean(res)
            cache.put(key, res)
            j.update(status="done", stage="Complete", progress=1.0, result=res)
        except Exception as e:
            log.exception("ml failed")
            j.update(status="error", error=str(e)[:400], stage="Failed")

    executor.submit(run)
    return j


def latest_ml(uid: str, did: str, sheet: str) -> dict | None:
    with jobs_lock:
        cands = [j for j in jobs.values() if j["user_id"] == uid and j["kind"] == "ml" and j["key"].startswith(f"{uid}:{did}:ml:{sheet}:")]
    if not cands:
        return None
    j = max(cands, key=lambda x: x["created"])
    return {k: v for k, v in j.items() if k != "user_id"}
