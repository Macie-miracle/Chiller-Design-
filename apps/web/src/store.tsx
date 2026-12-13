import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { engine, lastMs } from "./engine/client";
import type { State } from "./types";
import type { UnitPrefs } from "./units";

type Ctx = {
  state: State | null; busy: boolean; error: string; ms: number;
  prefs: UnitPrefs; expert: boolean; setExpert: (b: boolean) => void;
  update: (path: string, value: unknown) => void;
  updateMany: (patches: { path: string; value: unknown }[], note?: string) => Promise<void>;
  load: (model: object | null) => Promise<void>;
  loadSample: (name: string) => Promise<void>;
  explain: (key: string | null) => void; explaining: string | null;
  flash: Set<string>;
  info: any; refreshInfo: () => Promise<void>;
};

const C = createContext<Ctx>(null as unknown as Ctx);
export const useApp = () => useContext(C);

export function get(obj: any, path: string): any {
  return path.split(".").reduce((o, k) => (o == null ? undefined : o[k]), obj);
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [ms, setMs] = useState(0);
  const [expert, setExpert] = useState(false);
  const [explaining, explain] = useState<string | null>(null);
  const [flash, setFlash] = useState<Set<string>>(new Set());
  const [info, setInfo] = useState<any>(null);
  const queue = useRef<{ path: string; value: unknown }[]>([]);
  const timer = useRef<number | undefined>(undefined);
  const sid = useRef<string>("");

  const accept = (s: State) => {
    sid.current = s.session;
    setState(s);
    setMs(lastMs);
    setError("");
    if (s.changed?.length) {
      setFlash(new Set(s.changed));
      window.setTimeout(() => setFlash(new Set()), 1600);
    }
    try {
      localStorage.setItem("chillerdesign.model", JSON.stringify(s.model));
    } catch { /* storage full or disabled */ }
  };

  const refreshInfo = useCallback(async () => setInfo(await engine.info()), []);

  const load = useCallback(async (model: object | null) => {
    setBusy(true);
    try { accept(await engine.open(model)); } catch (e) { setError(String((e as Error).message)); }
    setBusy(false);
  }, []);

  const loadSample = useCallback(async (name: string) => load(await engine.sample(name)), [load]);

  const flush = useCallback(async (note = "") => {
    const patches = queue.current;
    queue.current = [];
    if (!patches.length || !sid.current) return;
    setBusy(true);
    try { accept(await engine.patch(sid.current, patches, note)); } catch (e) { setError(String((e as Error).message)); }
    setBusy(false);
  }, []);

  const update = useCallback((path: string, value: unknown) => {
    queue.current = queue.current.filter((p) => p.path !== path).concat({ path, value });
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => flush(), 180);
  }, [flush]);

  const updateMany = useCallback(async (patches: { path: string; value: unknown }[], note = "") => {
    queue.current = queue.current.concat(patches);
    window.clearTimeout(timer.current);
    await flush(note);
  }, [flush]);

  useEffect(() => {
    let saved: object | null = null;
    try { saved = JSON.parse(localStorage.getItem("chillerdesign.model") || "null"); } catch { saved = null; }
    refreshInfo().then(() => load(saved)).catch((e) => { setError(String(e.message)); setBusy(false); });
  }, [load, refreshInfo]);

  const prefs: UnitPrefs = state?.model?.project?.units ?? { system: "SI", capacity: "TR" };
  return (
    <C.Provider value={{ state, busy, error, ms, prefs, expert, setExpert, update, updateMany, load, loadSample,
      explain, explaining, flash, info, refreshInfo }}>
      {children}
    </C.Provider>
  );
}
