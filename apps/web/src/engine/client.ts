// One interface, two back ends: the FastAPI server (VITE_API_URL) or Pyodide in a Web Worker.
import type { State, Option, BrandRow } from "../types";

type Call = <T>(fn: string, ...args: unknown[]) => Promise<T>;

const API = import.meta.env.VITE_API_URL as string | undefined;

let worker: Worker | null = null;
let seq = 0;
const pending = new Map<number, { resolve: (v: any) => void; reject: (e: Error) => void }>();
export let lastMs = 0;

function workerCall<T>(fn: string, ...args: unknown[]): Promise<T> {
  if (!worker) {
    worker = new Worker(new URL("./worker.ts", import.meta.url), { type: "module" });
    worker.onmessage = (ev) => {
      const { id, ok, result, error, ms } = ev.data;
      const p = pending.get(id);
      if (!p) return;
      pending.delete(id);
      lastMs = ms ?? 0;
      ok ? p.resolve(result) : p.reject(new Error(error));
    };
    worker.postMessage({ base: new URL(import.meta.env.BASE_URL, location.href).href });
  }
  const id = ++seq;
  return new Promise<T>((resolve, reject) => {
    pending.set(id, { resolve, reject });
    worker!.postMessage({ id, fn, args });
  });
}

async function rpc<T>(fn: string, ...args: unknown[]): Promise<T> {
  const t0 = performance.now();
  const r = await fetch(API + "/api/rpc", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ fn, args }),
  });
  lastMs = performance.now() - t0;
  if (!r.ok) throw new Error((await r.json()).detail || r.statusText);
  return r.json();
}

const call: Call = API ? rpc : workerCall;

export const mode = API ? "server" : "browser";

export const engine = {
  info: () => call<any>("info"),
  sample: (name: string) => call<any>("sample", name),
  open: (model: object | null) => call<State>("open_project", model),
  patch: (sid: string, patches: { path: string; value: unknown }[], note = "") => call<State>("patch", sid, patches, note),
  options: (sid: string) => call<Option[]>("options", sid),
  compareBrands: (sid: string) => call<BrandRow[]>("compare_brands", sid),
  saveRevision: (sid: string, label: string, description = "") => call<any>("save_revision", sid, label, description),
  compare: (sid: string, a: string, b?: string) => call<any>("compare", sid, a, b ?? null),
  importLibrary: (pkg: object) => call<{ loaded: number; errors: string[] }>("import_library", pkg),
  addBrand: (name: string) => call<{ id: string; name: string }>("add_brand", name),
  boqXlsx: (sid: string) => call<string>("boq_xlsx_b64", sid),
  simulate: (sid: string, mode: string, opts: object = {}) => call<any>("simulate", sid, mode, opts),
  cfdImport: (sid: string, result: object) => call<{ validation: any; state: State | null }>("cfd_import", sid, result),
  cfdClear: (sid: string) => call<State>("cfd_clear", sid),
  weatherImport: (sid: string, epw: string) => call<State>("weather_import", sid, epw),
  simPresets: () => call<any[]>("sim_presets"),
  simCompare: (sid: string, alternatives: object[], timestep = 60) => call<any>("sim_compare", sid, alternatives, timestep),
  verify: (sid: string) => call<any>("verify", sid),
  calcNotes: (sid: string, fmt = "html") => call<string>("calc_notes", sid, fmt),
  annualCsv: (sid: string) => call<string>("annual_csv", sid),
  drawingsIndex: (sid: string) => call<any>("drawings_index", sid),
  drawingSvg: (sid: string, code: string) => call<any>("drawing_svg", sid, code),
  drawingsPdf: (sid: string, codes: string[] | null = null) => call<string>("drawings_pdf_b64", sid, codes),
  drawingDxf: (sid: string, code: string) => call<string>("drawing_dxf", sid, code),
  drawingsDxfZip: (sid: string) => call<string>("drawings_dxf_zip_b64", sid),
  modelIfc: (sid: string) => call<string>("model_ifc", sid),
  openSample: (name: string) => call<State>("open_sample", name),
  exportProject: (sid: string) => call<any>("export_project", sid),
  controlsDoc: (sid: string, fmt = "html") => call<string>("controls_doc", sid, fmt),
  pointsCsv: (sid: string) => call<string>("points_csv", sid),
};
