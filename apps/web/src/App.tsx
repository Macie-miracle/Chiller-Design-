import { useEffect, useState } from "react";
import { Explain } from "./components/Explain";
import { Schematic } from "./components/Schematic";
import { V } from "./components/Value";
import { Warnings } from "./components/Warnings";
import { engine, mode } from "./engine/client";
import { useApp } from "./store";
import { BoqTab } from "./tabs/BoqTab";
import { BrandTab, ProjectTab } from "./tabs/BrandTab";
import { CalcsTab } from "./tabs/CalcsTab";
import { LoadsTab } from "./tabs/LoadsTab";
import { PlantTab } from "./tabs/PlantTab";
import { ControlsTab } from "./tabs/ControlsTab";
import { DrawingsTab } from "./tabs/DrawingsTab";
import { RevisionsTab } from "./tabs/RevisionsTab";
import { NotesTab } from "./tabs/NotesTab";
import { SimTab } from "./tabs/SimTab";
import { money } from "./units";

const TABS = [
  ["brand", "Brand"], ["project", "Project"], ["loads", "Loads"], ["plant", "Plant"], ["calcs", "Calculations"],
  ["sim", "Simulation"], ["controls", "Controls"], ["drawings", "Drawings"], ["notes", "Calc Notes"], ["boq", "BOQ"],
  ["revisions", "Revisions"],
] as const;
const LATER: Record<string, string> = {};

export default function App() {
  const { state, busy, error, ms, expert, setExpert, update, load, loadSample, info } = useApp();
  const [tab, setTab] = useState<string>("plant");
  const [dark, setDark] = useState(() => window.matchMedia?.("(prefers-color-scheme: dark)").matches);
  useEffect(() => { document.documentElement.dataset.theme = dark ? "dark" : "light"; }, [dark]);

  if (!state) {
    return (
      <div className="splash">
        <h1>ChillerDesign</h1>
        <p>{error ? `Could not start the engine: ${error}` : mode === "browser"
          ? "Starting the calculation engine in your browser (first load takes a few seconds)…" : "Connecting to the engine…"}</p>
      </div>
    );
  }
  const d = state.results.data;
  const u = state.model.project.units;
  return (
    <div className="app">
      <header className="top">
        <div className="brand-mark"><b>ChillerDesign</b> <span className="muted small">v{info?.version} · Phase 5 · controls and revisions</span></div>
        <input type="text" className="proj-name" defaultValue={state.model.meta.name} key={state.model.meta.name}
          onBlur={(e) => e.target.value !== state.model.meta.name && update("meta.name", e.target.value)} aria-label="Project name" />
        <div className="top-tools">
          <select value="" onChange={(e) => {
            const v = e.target.value;
            if (v === "new") load(null); else if (v) loadSample(v);
          }} aria-label="Open project">
            <option value="">Open…</option>
            <option value="new">New project</option>
            <option value="office">Sample: office</option>
            <option value="hospital">Sample: hospital</option>
            <option value="data_center">Sample: data centre</option>
            <option value="reference">Reference plant (1,000 kW acceptance test)</option>
          </select>
          <button className="small" onClick={async () => {
            const project = await engine.exportProject(state.session);  // model + revisions + change log
            const blob = new Blob([JSON.stringify(project, null, 1)], { type: "application/json" });
            const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = `${state.model.meta.name}.chiller.json`; a.click();
          }}>Save file</button>
          <label className="small file-btn">Open file<input type="file" accept=".json" hidden onChange={async (e) => {
            const f = e.target.files?.[0];
            if (!f) return;
            e.target.value = "";
            try {
              const m = JSON.parse(await f.text());
              if (m.manifest && m.chillers) { alert("This is an equipment catalog. Import it in the Brand tab."); return; }
              if (m.format !== "chillerdesign-project" && !m.plant && !m.meta) { alert("This file is not a ChillerDesign project."); return; }
              load(m);
            } catch { alert("Could not read this file as JSON."); }
          }} /></label>
          <span className="seg small">
            <button className={u.system === "SI" ? "on" : ""} onClick={() => update("project.units.system", "SI")}>SI</button>
            <button className={u.system === "IP" ? "on" : ""} onClick={() => update("project.units.system", "IP")}>IP</button>
          </span>
          <span className="seg small">
            <button className={u.capacity === "TR" ? "on" : ""} onClick={() => update("project.units.capacity", "TR")}>TR</button>
            <button className={u.capacity === "kW" ? "on" : ""} onClick={() => update("project.units.capacity", "kW")}>kW</button>
          </span>
          <span className="seg small">
            <button className={!expert ? "on" : ""} onClick={() => setExpert(false)}>Quick</button>
            <button className={expert ? "on" : ""} onClick={() => setExpert(true)}>Expert</button>
          </span>
          <button className="small icon" onClick={() => setDark(!dark)} aria-label="Toggle dark mode">{dark ? "☀" : "☾"}</button>
        </div>
      </header>

      <div className="kpis">
        <div className="kpi"><span>Design load</span><V k="loads.peak_kw" /></div>
        <div className="kpi"><span>Chillers</span><b>{d.chillers.n_duty}{d.chillers.n_total > d.chillers.n_duty ? " + 1" : ""} × </b><V k="chillers.selection" /></div>
        <div className="kpi"><span>Plant efficiency</span><V k="energy.plant_kw_per_tr" /></div>
        <div className="kpi"><span>Annual energy</span><V k="energy.annual_kwh" /></div>
        <div className="kpi"><span>BOQ total</span><b className={busy ? "muted" : ""}>{money(d.boq.total, d.boq.currency)}</b></div>
        <div className="kpi"><span>Lifecycle cost</span><V k="lcc.total" /></div>
        <div className="kpi live"><span>{busy ? "Recalculating…" : "Live"}</span>
          <span className="muted small">{state.recomputed.length ? `${state.recomputed.length} nodes · ${Math.round(ms)} ms` : `${mode} engine`}</span></div>
      </div>
      {error && <div className="note error">{error}</div>}

      <main className={`main ${["sim", "notes", "drawings", "controls", "revisions"].includes(tab) ? "wide-panel" : ""}`}>
        <section className="panel">
          <nav className="tabs" role="tablist">
            {TABS.map(([id, label]) => (
              <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? "on" : ""} onClick={() => setTab(id)}>
                {label}{LATER[id] && <span className="soon">{LATER[id]}</span>}
              </button>
            ))}
          </nav>
          <div className="tab-body">
            {tab === "brand" && <BrandTab />}
            {tab === "project" && <ProjectTab />}
            {tab === "loads" && <LoadsTab />}
            {tab === "plant" && <PlantTab />}
            {tab === "calcs" && <CalcsTab />}
            {tab === "boq" && <BoqTab />}
            {tab === "sim" && <SimTab />}
            {tab === "controls" && <ControlsTab />}
            {tab === "notes" && <NotesTab />}
            {tab === "drawings" && <DrawingsTab />}
            {tab === "revisions" && <RevisionsTab />}
            {LATER[tab] && (
              <div className="card"><h3>{TABS.find((t) => t[0] === tab)?.[1]}</h3>
                <p>This tab arrives in {LATER[tab]}: 2D drawings and the 3D plant-room layout will use the same equipment IDs and
                connections as the schematic, simulation and BOQ, so nothing will be typed in twice.</p></div>
            )}
          </div>
        </section>
        <section className="stage">
          <Schematic />
          <Warnings />
        </section>
      </main>
      <Explain />
    </div>
  );
}
