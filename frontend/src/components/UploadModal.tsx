import React, { useRef, useState } from "react";
import { api, EXTS, fmtBytes, MAX_BYTES, uploadFile } from "../api";
import { Dataset, pollJob, useData } from "../state";
import { I } from "./Icons";

type Phase = "select" | "uploading" | "review" | "processing" | "done";

export default function UploadModal({ onClose }: { onClose: () => void }) {
  const d = useData();
  const [phase, setPhase] = useState<Phase>("select");
  const [file, setFile] = useState<File | null>(null);
  const [pct, setPct] = useState(0);
  const [err, setErr] = useState<string | null>(null);
  const [ds, setDs] = useState<Dataset | null>(null);
  const [sheet, setSheet] = useState<string>("");
  const [preview, setPreview] = useState<{ columns: string[]; rows: any[][]; total: number } | null>(null);
  const [pErr, setPErr] = useState<string | null>(null);
  const [stage, setStage] = useState({ s: "", p: 0 });
  const [over, setOver] = useState(false);
  const abortRef = useRef<() => void>();
  const input = useRef<HTMLInputElement>(null);

  const validate = (f: File): string | null => {
    const ext = f.name.slice(f.name.lastIndexOf(".")).toLowerCase();
    if (!EXTS.includes(ext)) return `Unsupported file type "${ext}". Supported formats: ${EXTS.join(", ")}.`;
    if (f.size > MAX_BYTES) return `"${f.name}" is ${fmtBytes(f.size)}. Maximum file size: 100 MB.`;
    if (f.size === 0) return "The file is empty.";
    return null;
  };

  const loadPreview = async (dset: Dataset, sh: string) => {
    setPreview(null); setPErr(null);
    try {
      setPreview(await api(`/api/datasets/${dset.id}/preview?sheet=${encodeURIComponent(sh)}&limit=50`));
    } catch (e: any) { setPErr(e.message); }
  };

  const start = async (f: File) => {
    setErr(null);
    const v = validate(f);
    if (v) { setErr(v); return; }
    if (ds) { await api(`/api/datasets/${ds.id}`, { method: "DELETE" }).catch(() => null); setDs(null); }
    setFile(f); setPhase("uploading"); setPct(0);
    const { promise, abort } = uploadFile(f, setPct);
    abortRef.current = abort;
    try {
      const r = await promise;
      const dset: Dataset = r.dataset;
      setDs(dset); setSheet(dset.sheets[0]); setPhase("review");
      d.toast(`Uploaded ${f.name} (${fmtBytes(f.size)})`);
      d.reloadDatasets();
      loadPreview(dset, dset.sheets[0]);
    } catch (e: any) {
      setErr(e.message); setPhase("select"); setFile(null);
      d.toast(e.message, "bad");
    }
  };

  const remove = async () => {
    if (ds) { await api(`/api/datasets/${ds.id}`, { method: "DELETE" }).catch(() => null); d.reloadDatasets(); }
    setDs(null); setFile(null); setPreview(null); setPhase("select");
  };

  const process = async () => {
    if (!ds) return;
    setPhase("processing"); setStage({ s: "Queued", p: 0 });
    try {
      const j0 = await api(`/api/datasets/${ds.id}/analyze`, { body: { sheet, date_range: "all" } });
      const j = j0.status === "done" ? j0 : await pollJob(j0.id, (x) => setStage({ s: x.stage, p: x.progress }));
      if (j.status === "error") throw new Error(j.error || "Analysis failed");
      setStage({ s: "Complete", p: 1 });
      await d.runAnalysis(ds, sheet);
      setPhase("done");
      d.toast("Analysis complete — dashboard updated.");
      setTimeout(onClose, 500);
    } catch (e: any) {
      setErr(e.message); setPhase("review");
      d.toast(e.message, "bad");
    }
  };

  const stepCls = (k: Phase[]) => (k.includes(phase) ? "on" : "");
  const order: Phase[] = ["select", "uploading", "review", "processing", "done"];
  const doneCls = (k: Phase) => (order.indexOf(phase) > order.indexOf(k) ? "done" : "");

  return (
    <div className="overlay" role="dialog" aria-modal="true" aria-label="Upload data" onMouseDown={(e) => e.target === e.currentTarget && phase !== "uploading" && phase !== "processing" && onClose()}>
      <div className="modal">
        <div className="row">
          <h2><I.upload style={{ width: 22, height: 22, color: "var(--blue)" }} /> Upload data</h2>
          <span className="sp" />
          <button className="tbtn" aria-label="Close" onClick={onClose} disabled={phase === "uploading" || phase === "processing"}><I.x /></button>
        </div>
        <div className="muted small">Excel (.xlsx, .xls, .xlsm), CSV, TSV, ODS or JSON · <b style={{ color: "var(--text)" }}>Maximum file size: 100 MB</b></div>
        <div className="steps">
          <div className={`${stepCls(["select"])} ${doneCls("select")}`}>1 · Select file</div>
          <div className={`${stepCls(["uploading"])} ${doneCls("uploading")}`}>2 · Upload</div>
          <div className={`${stepCls(["review"])} ${doneCls("review")}`}>3 · Review & sheet</div>
          <div className={`${stepCls(["processing"])} ${doneCls("processing")}`}>4 · Process & analyse</div>
        </div>

        {phase === "select" && (
          <div className={`drop ${over ? "over" : ""}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
            onDrop={(e) => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files[0]; if (f) start(f); }}>
            <I.upload />
            <div style={{ fontSize: 16, marginTop: 8, fontWeight: 500 }}>Drag & drop your data file here</div>
            <div className="muted small" style={{ margin: "6px 0 14px" }}>or</div>
            <button className="btn primary" onClick={() => input.current?.click()}><I.file /> Browse files</button>
            <input ref={input} type="file" hidden accept={EXTS.join(",")} onChange={(e) => { const f = e.target.files?.[0]; if (f) start(f); e.target.value = ""; }} />
            <div className="muted small" style={{ marginTop: 14 }}>Maximum file size: 100 MB</div>
          </div>
        )}
        {err && <div className="alert e mt">{err}</div>}

        {file && phase !== "select" && (
          <div className="filebox">
            <I.file />
            <div style={{ flex: 1, minWidth: 0 }}>
              <div style={{ fontWeight: 500, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{file.name}</div>
              <div className="muted small">{fmtBytes(file.size)}{ds ? ` · ${ds.sheets.length} sheet${ds.sheets.length > 1 ? "s" : ""}` : ""}</div>
              {phase === "uploading" && (<><div className="progress mt" style={{ marginTop: 8 }}><div style={{ width: `${pct * 100}%` }} /></div>
                <div className="muted small" style={{ marginTop: 4 }}>Uploading… {Math.round(pct * 100)}%{pct >= 1 ? " — validating file on server" : ""}</div></>)}
              {phase === "processing" && (<><div className="progress proc" style={{ marginTop: 8 }}><div style={{ width: `${Math.max(4, stage.p * 100)}%` }} /></div>
                <div className="muted small" style={{ marginTop: 4 }}>Processing: {stage.s} ({Math.round(stage.p * 100)}%)</div></>)}
              {phase === "review" && <div className="okmsg small" style={{ marginTop: 4 }}>✓ Upload complete. Choose a worksheet and start the analysis.</div>}
            </div>
            {phase === "uploading" && <button className="btn" onClick={() => abortRef.current?.()}>Cancel</button>}
            {phase === "review" && (<>
              <button className="btn" onClick={() => input.current?.click()} title="Replace file"><I.refresh /> Replace</button>
              <button className="btn danger" onClick={remove} title="Remove file"><I.trash /> Remove</button>
              <input ref={input} type="file" hidden accept={EXTS.join(",")} onChange={(e) => { const f = e.target.files?.[0]; if (f) start(f); e.target.value = ""; }} />
            </>)}
          </div>
        )}

        {phase === "review" && ds && (
          <>
            {ds.sheets.length > 1 && (
              <label className="field mt">Worksheet
                <select className="input" value={sheet} onChange={(e) => { setSheet(e.target.value); loadPreview(ds, e.target.value); }}>
                  {ds.sheets.map((s) => <option key={s}>{s}</option>)}
                </select>
              </label>
            )}
            <div className="mt small muted">Data preview {preview ? `(first ${preview.rows.length} of ${preview.total.toLocaleString()} rows · ${preview.columns.length} columns)` : ""}</div>
            <div className="vtable" style={{ height: 230, marginTop: 6 }}>
              {pErr ? <div className="empty">{pErr}</div> : !preview ? <div className="empty"><span className="spinner" /> Reading file…</div> : (
                <table><thead><tr>{preview.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
                  <tbody>{preview.rows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j}>{v === null ? <span className="muted">∅</span> : String(v)}</td>)}</tr>)}</tbody></table>
              )}
            </div>
            <div className="row mt">
              <span className="muted small">Files are processed on this application's server by its analytics engine and stored only for your account (auto-deleted after the retention period).</span>
              <span className="sp" />
              <button className="btn primary" onClick={process} disabled={!!pErr || !preview}><I.cpu /> Analyse data</button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
