/// <reference lib="webworker" />
// Runs the Python engine inside the browser with Pyodide (no server needed for the demo).
import { loadPyodide, type PyodideInterface } from "pyodide";

let py: PyodideInterface | null = null;
let xlLoaded = false;
let base = "";

async function writeBundle(url: string) {
  const files: Record<string, string> = await (await fetch(url)).json();
  for (const [p, src] of Object.entries(files)) {
    const full = "/engine/" + p;
    py!.FS.mkdirTree(full.substring(0, full.lastIndexOf("/")));
    py!.FS.writeFile(full, src);
  }
}

let resolveBase: (b: string) => void;
const baseReady = new Promise<string>((r) => (resolveBase = r));

async function init() {
  base = await baseReady;
  py = await loadPyodide({ indexURL: base + "pyodide/" });
  await writeBundle(base + "engine/engine-bundle.json");
  py.runPython("import sys, json; sys.path.insert(0, '/engine'); from chillerdesign import api");
}

const ready = init();

self.onmessage = async (ev: MessageEvent) => {
  if (ev.data.base) { resolveBase(ev.data.base); return; }
  const { id, fn, args } = ev.data as { id: number; fn: string; args: unknown[] };
  try {
    await ready;
    if (fn === "boq_xlsx_b64" && !xlLoaded) {
      await writeBundle(base + "engine/openpyxl-bundle.json");
      xlLoaded = true;
    }
    py!.globals.set("_args_json", JSON.stringify(args));
    const t0 = performance.now();
    const out = py!.runPython(`json.dumps(api.${fn}(*json.loads(_args_json)))`) as string;
    (self as unknown as Worker).postMessage({ id, ok: true, result: JSON.parse(out), ms: performance.now() - t0 });
  } catch (e) {
    const msg = String((e as Error).message || e).split("\n").filter(Boolean).slice(-1)[0];
    (self as unknown as Worker).postMessage({ id, ok: false, error: msg });
  }
};
