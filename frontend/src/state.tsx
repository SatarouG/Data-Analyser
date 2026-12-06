import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api, setUnauthorizedHandler } from "./api";

export type User = { id: string; email: string; full_name: string; created_at: string; ai_consent: boolean; preferences: Record<string, any> };
type AuthCtx = { user: User | null | undefined; setUser: (u: User | null) => void; logout: () => Promise<void>; refresh: () => Promise<void> };
const A = createContext<AuthCtx>(null as any);
export const useAuth = () => useContext(A);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null | undefined>(undefined);
  const refresh = useCallback(async () => {
    try {
      const r = await api<{ user: User }>("/api/auth/me", { quiet401: true });
      setUser(r.user);
    } catch {
      setUser(null);
    }
  }, []);
  useEffect(() => {
    refresh();
    setUnauthorizedHandler(() => setUser(null));
  }, [refresh]);
  const logout = useCallback(async () => {
    try { await api("/api/auth/logout", { method: "POST" }); } catch { /* ignore */ }
    setUser(null);
    sessionStorage.clear();
  }, []);
  return <A.Provider value={{ user, setUser, logout, refresh }}>{children}</A.Provider>;
}

/* ------------------------------------------------------------------ data */
export type Dataset = { id: string; name: string; size_bytes: number; ext: string; sheets: string[]; created_at: string };
export type Job = { id: string; status: "queued" | "running" | "done" | "error"; stage: string; progress: number; error: string | null; result?: any };

type DataCtx = {
  datasets: Dataset[];
  current: Dataset | null;
  sheet: string | null;
  range: string;
  analysis: any | null;
  job: Job | null;
  error: string | null;
  uploadOpen: boolean;
  setUploadOpen: (b: boolean) => void;
  reloadDatasets: () => Promise<Dataset[]>;
  select: (id: string | null, sheet?: string | null) => void;
  setSheet: (s: string) => void;
  setRange: (r: string) => void;
  runAnalysis: (ds: Dataset, sheet: string, force?: boolean) => Promise<boolean>;
  removeDataset: (id: string) => Promise<void>;
  toast: (msg: string, kind?: "ok" | "bad") => void;
};
const D = createContext<DataCtx>(null as any);
export const useData = () => useContext(D);

export async function pollJob(id: string, onUpdate: (j: Job) => void): Promise<Job> {
  for (;;) {
    const j = await api<Job>(`/api/jobs/${id}`);
    onUpdate(j);
    if (j.status === "done" || j.status === "error") return j;
    await new Promise((r) => setTimeout(r, 600));
  }
}

const SS = "da.sel";

export function DataProvider({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [currentId, setCurrentId] = useState<string | null>(null);
  const [sheet, setSheetS] = useState<string | null>(null);
  const [range, setRangeS] = useState<string>("all");
  const [analysis, setAnalysis] = useState<any | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [toastMsg, setToast] = useState<{ m: string; k: string } | null>(null);
  const reqId = useRef(0);
  const current = datasets.find((d) => d.id === currentId) || null;

  const toast = useCallback((m: string, k: "ok" | "bad" = "ok") => {
    setToast({ m, k });
    setTimeout(() => setToast(null), 4200);
  }, []);

  const reloadDatasets = useCallback(async () => {
    const r = await api<{ datasets: Dataset[] }>("/api/datasets");
    setDatasets(r.datasets);
    return r.datasets;
  }, []);

  const load = useCallback(async (ds: Dataset, sh: string, rng: string, force = false) => {
    const my = ++reqId.current;
    setError(null);
    setJob({ id: "", status: "queued", stage: "Starting analysis", progress: 0, error: null });
    try {
      const j0 = await api<Job>(`/api/datasets/${ds.id}/analyze`, { body: { sheet: sh, date_range: rng, force } });
      const j = j0.status === "done" ? j0 : await pollJob(j0.id, (x) => my === reqId.current && setJob(x));
      if (my !== reqId.current) return false;
      if (j.status === "error") {
        setError(j.error || "Analysis failed.");
        setJob(j);
        setAnalysis(null);
        return false;
      }
      const a = await api(`/api/datasets/${ds.id}/analysis?sheet=${encodeURIComponent(sh)}&date_range=${rng}`);
      if (my !== reqId.current) return false;
      setAnalysis(a);
      setJob(null);
      return true;
    } catch (e: any) {
      if (my === reqId.current) {
        setError(e.message);
        setJob(null);
      }
      return false;
    }
  }, []);

  // initial load after login
  useEffect(() => {
    if (!user) {
      setDatasets([]); setCurrentId(null); setAnalysis(null);
      return;
    }
    (async () => {
      const list = await reloadDatasets().catch(() => []);
      let saved: any = null;
      try { saved = JSON.parse(sessionStorage.getItem(SS) || "null"); } catch { /* ignore */ }
      const pref = user.preferences?.default_range || "all";
      const ds = list.find((d) => d.id === saved?.id) || list[0];
      if (ds) {
        const sh = saved?.id === ds.id && ds.sheets.includes(saved?.sheet) ? saved.sheet : ds.sheets[0];
        const rg = saved?.id === ds.id ? saved?.range || pref : pref;
        setCurrentId(ds.id); setSheetS(sh); setRangeS(rg);
        load(ds, sh, rg);
      } else setUploadOpen(true);
    })();
  }, [user?.id]); // eslint-disable-line

  useEffect(() => {
    if (currentId && sheet) {
      try { sessionStorage.setItem(SS, JSON.stringify({ id: currentId, sheet, range })); } catch { /* ignore */ }
    }
  }, [currentId, sheet, range]);

  const select = useCallback((id: string | null, sh?: string | null) => {
    if (!id) { setCurrentId(null); setAnalysis(null); return; }
    const ds = datasets.find((d) => d.id === id);
    if (!ds) return;
    const s = sh && ds.sheets.includes(sh) ? sh : ds.sheets[0];
    setCurrentId(id); setSheetS(s); setRangeS("all"); setAnalysis(null);
    load(ds, s, "all");
  }, [datasets, load]);

  const setSheet = useCallback((s: string) => {
    if (!current) return;
    setSheetS(s); setRangeS("all"); setAnalysis(null);
    load(current, s, "all");
  }, [current, load]);

  const setRange = useCallback((r: string) => {
    if (!current || !sheet) return;
    setRangeS(r);
    load(current, sheet, r);
  }, [current, sheet, load]);

  const runAnalysis = useCallback(async (ds: Dataset, sh: string, force = false) => {
    setDatasets((prev) => (prev.find((d) => d.id === ds.id) ? prev : [ds, ...prev]));
    setCurrentId(ds.id); setSheetS(sh); setRangeS("all"); setAnalysis(null);
    return load(ds, sh, "all", force);
  }, [load]);

  const removeDataset = useCallback(async (id: string) => {
    await api(`/api/datasets/${id}`, { method: "DELETE" });
    const list = await reloadDatasets();
    if (id === currentId) {
      setAnalysis(null);
      if (list[0]) { setCurrentId(list[0].id); setSheetS(list[0].sheets[0]); setRangeS("all"); load(list[0], list[0].sheets[0], "all"); }
      else { setCurrentId(null); }
    }
  }, [currentId, reloadDatasets, load]);

  return (
    <D.Provider value={{ datasets, current, sheet, range, analysis, job, error, uploadOpen, setUploadOpen, reloadDatasets, select, setSheet, setRange, runAnalysis, removeDataset, toast }}>
      {children}
      {toastMsg && <div className={`toast ${toastMsg.k}`} role="status">{toastMsg.m}</div>}
    </D.Provider>
  );
}
