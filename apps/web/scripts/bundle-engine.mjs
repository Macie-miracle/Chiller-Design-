// Packs the Python engine (and openpyxl for Excel export) into JSON bundles that the
// in-browser Pyodide worker writes into its virtual file system. Also copies the
// Pyodide runtime so the demo is self-hosted.
import { readdirSync, readFileSync, writeFileSync, mkdirSync, statSync, copyFileSync, existsSync } from "node:fs";
import { join, relative } from "node:path";
import { execSync } from "node:child_process";

const root = new URL("../../../", import.meta.url).pathname;
const engineDir = join(root, "services/engine/chillerdesign");
const out = new URL("../public/", import.meta.url).pathname;
mkdirSync(join(out, "engine"), { recursive: true });

function walk(dir, base, acc = {}) {
  for (const f of readdirSync(dir)) {
    const p = join(dir, f);
    if (f === "__pycache__") continue;
    if (statSync(p).isDirectory()) walk(p, base, acc);
    else if (/\.(py|json)$/.test(f)) acc[relative(base, p)] = readFileSync(p, "utf8");
  }
  return acc;
}

const files = walk(engineDir, join(root, "services/engine"));
delete files["chillerdesign/server.py"]; // FastAPI is not needed in the browser
writeFileSync(join(out, "engine/engine-bundle.json"), JSON.stringify(files));
console.log(`engine bundle: ${Object.keys(files).length} files`);

// openpyxl + et_xmlfile (pure Python) for Excel export, loaded on demand
const xl = join(out, "engine/openpyxl-bundle.json");
if (!existsSync(xl)) {
  const tmp = "/tmp/cd-wheels";
  execSync(`rm -rf ${tmp} && mkdir -p ${tmp} && python3 -m pip download --quiet --no-deps --only-binary=:all: -d ${tmp} openpyxl et_xmlfile && cd ${tmp} && for w in *.whl; do python3 -m zipfile -e "$w" site; done`);
  const acc = {};
  for (const pkg of ["openpyxl", "et_xmlfile"]) walk(join(tmp, "site", pkg), join(tmp, "site"), acc);
  writeFileSync(xl, JSON.stringify(acc));
  console.log(`openpyxl bundle: ${Object.keys(acc).length} files`);
}

// Self-host the Pyodide runtime
const pyo = new URL("../node_modules/pyodide/", import.meta.url).pathname;
mkdirSync(join(out, "pyodide"), { recursive: true });
for (const f of ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]) {
  copyFileSync(join(pyo, f), join(out, "pyodide", f));
}
