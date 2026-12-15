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
  acceptState: (s: State) => void;
  // simulation
  runs: Record<string, any>; runSim: (mode: string, opts?: object) => Promise<any>; simBusy: string;
  selected: Sel | null; select: (s: Sel | null) => void;
  layers: Set<string>; toggleLayer: (l: string) => void;
  simT: number; setSimT: (i: number) => void;
};

export type Sel = { kind: "pipe" | "component"; id: string };

const C = createContext<Ctx>(null as unknown as Ctx);
export const useApp = () => useContext(C);

export function get(obj: any, path: string): any {
  return path.split(".").reduce((o, k) => (o == null ? undefined : o[k]), obj);
}

export const sessionId = { current: "" };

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
  const [runs, setRuns] = useState<Record<string, any>>({});
  const [simBusy, setSimBusy] = useState("");
  const [selected, select] = useState<Sel | null>(null);
  const [layers, setLayers] = useState<Set<string>>(new Set(["fluid"]));
  const [simT, setSimT] = useState(0);

  const accept = (s: State) => {
    if (sid.current && sid.current !== s.session) setRuns({});
    sid.current = s.session;
    sessionId.current = s.session;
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
    if (s.revisions?.length) {  // keep revisions across reloads: store the whole project file
      engine.exportProject(s.session).then((p) => {
        try { localStorage.setItem("chillerdesign.model", JSON.stringify(p)); } catch { /* storage full */ }
      }).catch(() => undefined);
    }
  };

  const refreshInfo = useCallback(async () => setInfo(await engine.info()), []);

  const load = useCallback(async (model: object | null) => {
    setBusy(true);
    try { accept(await engine.open(model)); } catch (e) { setError(String((e as Error).message)); }
    setBusy(false);
  }, []);

  const loadSample = useCallback(async (name: string) => {
    setBusy(true);
    try { accept(await engine.openSample(name)); } catch (e) { setError(String((e as Error).message)); }
    setBusy(false);
  }, []);

  const flush = useCallback(async (note = "") => {
    const patches = queue.current;
    queue.current = [];
    if (!patches.length || !sid.current) return;
    // results of earlier runs no longer describe the design: clear them so nothing stale is shown
    if (patches.some((p) => !/^(layout|meta|drawings)\./.test(p.path))) setRuns({});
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

  const runSim = useCallback(async (mode: string, opts: object = {}) => {
    if (!sid.current) return null;
    setSimBusy(mode);
    try {
      const r = await engine.simulate(sid.current, mode, opts);
      setRuns((x) => ({ ...x, [mode]: r }));
      if (mode === "dynamic") setSimT(0);
      setError("");
      return r;
    } catch (e) { setError(String((e as Error).message)); return null; } finally { setSimBusy(""); }
  }, []);

  const toggleLayer = useCallback((l: string) => setLayers((s) => {
    const n = new Set(s);
    if (n.has(l)) n.delete(l); else n.add(l);
    return n;
  }), []);

  const prefs: UnitPrefs = state?.model?.project?.units ?? { system: "SI", capacity: "TR" };
  return (
    <C.Provider value={{ state, busy, error, ms, prefs, expert, setExpert, update, updateMany, load, loadSample,
      explain, explaining, flash, info, refreshInfo, acceptState: accept, runs, runSim, simBusy, selected, select,
      layers, toggleLayer, simT, setSimT }}>
      {children}
    </C.Provider>
  );
}
