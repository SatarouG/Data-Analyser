"""File parsing: CSV/TSV/Excel (xlsx, xlsm, xls)/ODS/JSON -> pandas DataFrames.

Includes header-row detection (skips title rows above the table) and column-name
cleaning. Parsing happens server-side because the analytical engine is Python.
"""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import numpy as np
import pandas as pd

MAX_SCAN_ROWS = 30


class ParseError(Exception):
    pass


def _sniff_delimiter(sample: str, default: str = ",") -> str:
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        counts = {d: sample.count(d) for d in [",", ";", "\t", "|"]}
        best = max(counts, key=counts.get)
        return best if counts[best] else default


def _decode_head(path: Path, n: int = 65536) -> str:
    raw = path.open("rb").read(n)
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def _detect_encoding(path: Path) -> str:
    raw = path.open("rb").read(1 << 20)
    for enc in ("utf-8-sig", "cp1252"):
        try:
            raw.decode(enc)
            return enc
        except UnicodeDecodeError:
            continue
    return "latin-1"


def _looks_like_header(row: list) -> float:
    vals = [v for v in row if v is not None and not (isinstance(v, float) and np.isnan(v)) and str(v).strip() != ""]
    if not vals:
        return 0.0
    strs = 0
    for v in vals:
        s = str(v).strip()
        try:
            float(s.replace(",", ""))
        except ValueError:
            strs += 1
    uniq = len(set(map(str, vals))) / len(vals)
    return (strs / len(vals)) * uniq


def detect_header_row(raw: pd.DataFrame) -> int:
    """Pick the header row among the first rows of a header-less frame."""
    if raw.empty:
        return 0
    head = raw.head(MAX_SCAN_ROWS)
    widths = head.notna().sum(axis=1)
    maxw = widths.max()
    if maxw == 0:
        return 0
    for i in range(len(head)):
        if widths.iloc[i] >= max(1, 0.6 * maxw) and _looks_like_header(head.iloc[i].tolist()) >= 0.6:
            return i
    return 0


def clean_columns(cols) -> list[str]:
    out, seen = [], {}
    for i, c in enumerate(cols):
        name = "" if c is None or (isinstance(c, float) and np.isnan(c)) else str(c).strip()
        name = " ".join(name.split())
        if not name or name.lower().startswith("unnamed:"):
            name = f"Column {i + 1}"
        base = name
        k = seen.get(base, 0)
        if k:
            name = f"{base} ({k + 1})"
        seen[base] = k + 1
        out.append(name)
    return out


def _finalize(df: pd.DataFrame) -> pd.DataFrame:
    df = df.dropna(axis=0, how="all").dropna(axis=1, how="all")
    df.columns = clean_columns(df.columns)
    df = df.reset_index(drop=True)
    return df


def _frame_from_raw(raw: pd.DataFrame) -> pd.DataFrame:
    raw = raw.dropna(axis=0, how="all").dropna(axis=1, how="all").reset_index(drop=True)
    if raw.empty:
        return raw
    h = detect_header_row(raw)
    header = raw.iloc[h].tolist()
    if _looks_like_header(header) < 0.5:
        # no textual header at all -> generic names
        df = raw.copy()
        df.columns = [f"Column {i + 1}" for i in range(df.shape[1])]
        return _finalize(df)
    df = raw.iloc[h + 1:].copy()
    df.columns = header
    return _finalize(df)


def list_sheets(path: Path, ext: str) -> list[str]:
    if ext in (".xlsx", ".xlsm", ".xls", ".ods"):
        engine = {".xls": "xlrd", ".ods": "odf"}.get(ext, "openpyxl")
        try:
            xl = pd.ExcelFile(path, engine=engine)
        except Exception as e:
            raise ParseError(f"Could not open the workbook: {e}") from e
        return [str(s) for s in xl.sheet_names]
    return ["Data"]


def read_sheet(path: Path, ext: str, sheet: str | None = None) -> pd.DataFrame:
    try:
        if ext in (".csv", ".tsv"):
            sample = _decode_head(path)
            sep = "\t" if ext == ".tsv" else _sniff_delimiter(sample)
            enc = _detect_encoding(path)
            # read without header first on a small sample to find the header row
            probe = pd.read_csv(path, sep=sep, header=None, nrows=MAX_SCAN_ROWS, encoding=enc,
                                dtype=str, on_bad_lines="skip", engine="python")
            h = detect_header_row(probe.dropna(axis=1, how="all"))
            try:
                df = pd.read_csv(path, sep=sep, header=0, skiprows=h, encoding=enc, engine="pyarrow")
            except Exception:
                df = pd.read_csv(path, sep=sep, header=0, skiprows=h, encoding=enc, low_memory=False,
                                 on_bad_lines="skip")
            if _looks_like_header(list(df.columns)) < 0.5:
                df = pd.read_csv(path, sep=sep, header=None, encoding=enc, low_memory=False, on_bad_lines="skip")
                df.columns = [f"Column {i + 1}" for i in range(df.shape[1])]
            return _finalize(df)
        if ext in (".xlsx", ".xlsm", ".xls", ".ods"):
            engine = {".xls": "xlrd", ".ods": "odf"}.get(ext, "openpyxl")
            raw = pd.read_excel(path, sheet_name=sheet or 0, header=None, engine=engine)
            return _frame_from_raw(raw)
        if ext == ".json":
            with path.open("rb") as f:
                data = json.load(f)
            if isinstance(data, dict):
                # common shapes: {"data":[...]} or {"col":[...]}
                list_vals = [v for v in data.values() if isinstance(v, list) and v and isinstance(v[0], dict)]
                if list_vals:
                    data = max(list_vals, key=len)
                elif all(isinstance(v, list) for v in data.values()):
                    return _finalize(pd.DataFrame(data))
                else:
                    data = [data]
            if not isinstance(data, list):
                raise ParseError("JSON must contain an array of records.")
            return _finalize(pd.json_normalize(data, max_level=1))
    except ParseError:
        raise
    except Exception as e:
        raise ParseError(f"Could not read the file: {e}") from e
    raise ParseError("Unsupported file type.")


def sniff_magic(path: Path, ext: str) -> bool:
    """Verify file content matches its extension (basic server-side type validation)."""
    head = path.open("rb").read(8)
    if ext in (".xlsx", ".xlsm", ".ods"):
        return head.startswith(b"PK\x03\x04")
    if ext == ".xls":
        return head.startswith(b"\xd0\xcf\x11\xe0") or head.startswith(b"PK\x03\x04")
    if ext in (".csv", ".tsv", ".json"):
        chunk = path.open("rb").read(4096)
        return b"\x00" not in chunk.replace(b"\x00\x00", b"")[:4096] or chunk.startswith(b"\xff\xfe")
    return False
