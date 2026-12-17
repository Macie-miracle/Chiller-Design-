import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { NumField, Section, Select } from "../components/Fields";
import { LineChart, SERIES } from "../components/LineChart";
import { ProcessView } from "../components/ProcessView";
import { engine } from "../engine/client";
import { sessionId, useApp } from "../store";
import { convert, fmt, money } from "../units";

const MODES: [string, string][] = [
  ["design_point", "Design point"], ["hydraulic", "Hydraulic network"], ["annual", "Annual energy"],
  ["dynamic", "Dynamic & controls"], ["refrigerant", "Refrigerant cycle"], ["cfd", "CFD"], ["compare", "Compare"],
  ["verify", "Verification"],
];

function download(name: string, text: string, type = "text/plain") {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type }));
  a.download = name;
  a.click();
}

function KV({ rows }: { rows: [string, ReactNode][] }) {
  return <table className="kv wide"><tbody>{rows.map(([k, v]) => <tr key={k}><th>{k}</th><td>{v}</td></tr>)}</tbody></table>;
}

function useU() {
  const { prefs } = useApp();
  return (v: number | null | undefined, unit: string, d?: number) => {
    if (v == null || !isFinite(v)) return "–";
    const c = convert(v, unit, prefs);
    return `${fmt(c.value, d)} ${c.unit}`;
  };
}

function RunBar({ mode, opts, label = "Run", note }: { mode: string; opts?: object; label?: string; note?: string }) {
  const { runSim, simBusy, runs } = useApp();
  const r = runs[mode];
  return (
    <div className="runbar">
      <button className="primary" disabled={!!simBusy} onClick={() => runSim(mode, opts)}>
        {simBusy === mode ? "Running…" : label}</button>
      {r && <span className={`small ${r.converged ? "ok" : "bad"}`}>{r.converged ? "✓ converged" : "✗ not converged"}</span>}
      {r && <span className="muted small">model {r.model_version} · inputs {r.engine_inputs_hash}</span>}
      {note && <span className="muted small">{note}</span>}
    </div>
  );
}

function RunWarnings({ mode }: { mode: string }) {
  const { runs } = useApp();
  const w: string[] = runs[mode]?.warnings || [];
  if (!w.length) return null;
  return <ul className="sim-warn">{w.map((x, i) => <li key={i}>⚠ {x}</li>)}</ul>;
}

function RunRecord({ mode }: { mode: string }) {
  const { runs } = useApp();
  const r = runs[mode];
  if (!r) return null;
  return (
    <details className="record">
      <summary className="small">Run record: assumptions, units and curve sources (saved with this run)</summary>
      <ul className="small">{r.assumptions.map((a: string) => <li key={a}>{a}</li>)}</ul>
      <table className="grid small"><thead><tr><th>Equipment</th><th>Curve</th><th>Source</th><th>Power includes</th></tr></thead>
        <tbody>{r.curve_sources.map((c: any) => <tr key={c.equipment}><td>{c.equipment}</td><td>{c.curve}</td><td>{c.source}</td>
          <td>{(c.power_includes || []).join(", ")}</td></tr>)}</tbody></table>
      <p className="muted small">Units: {Object.entries(r.units).map(([k, v]) => `${k} ${v}`).join("; ")}</p>
    </details>
  );
}

// ------------------------------------------------------------------------------------------------

function DesignPoint() {
  const { runs, prefs } = useApp();
  const u = useU();
  const r = runs.design_point?.results;
  return (
    <>
      <Section title="Design-point sizing">
        <p className="muted small">Coincident peak from imported zone/AHU profiles (Loads tab), otherwise the design load split by
          AHU share. The plant is then solved at the design weather with the same equipment models used everywhere else.</p>
        <RunBar mode="design_point" />
        <RunWarnings mode="design_point" />
        {r && (
          <div className="two-col">
            <KV rows={[
              ["Load basis", <span className="small">{r.load_basis}</span>],
              ["Coincident peak", u(r.coincident_peak_kw, "kW")],
              ["Sum of AHU peaks / diversity", `${u(r.sum_of_peaks_kw, "kW")} · ${fmt(r.diversity, 3)}`],
              ["Required capacity", `${fmt(r.required_capacity_kw, 0)} kW · ${fmt(r.required_capacity_tr, 1)} TR`],
              ["Selected capacity", `${fmt(r.selected_capacity_kw, 0)} kW · ${fmt(r.selected_capacity_tr, 1)} TR (${r.n_duty} × ${r.selected_model})`],
              ["Capacity margin", `${fmt(r.capacity_margin_pct, 1)} %`],
            ]} />
            <KV rows={[
              ["CHW flow (design)", u(r.chw_flow_m3s * 1000, "L/s")],
              ["CW flow (design)", r.cw_flow_m3s ? u(r.cw_flow_m3s * 1000, "L/s") : "air-cooled"],
              ["Chiller power at design", u(r.operating_point.chiller_kw, "kWe")],
              ["Heat rejected", u(r.operating_point.q_rej_kw, "kW")],
              ["Plant power", u(r.plant_kw, "kWe")],
              ["Plant COP", fmt(r.plant_cop, 2)],
            ]} />
          </div>
        )}
      </Section>
      {r && (
        <Section title="Process paths">
          <ProcessView />
        </Section>
      )}
      {r && (
        <Section title="Air side of each AHU coil">
          <table className="grid small"><thead><tr><th>AHU</th><th>Load</th><th>Mixed air</th><th>Supply air</th><th>Air flow</th>
            <th>Sensible</th><th>Latent</th><th>Water removed</th><th>CHW flow</th><th>Coil</th></tr></thead>
            <tbody>{r.air_side.map((a: any) => (
              <tr key={a.id}><td>{a.id}</td><td>{u(a.q_kw, "kW")}</td><td>{u(a.mixed.db_c, "degC")} · {fmt(a.mixed.w * 1000, 2)} g/kg</td>
                <td>{u(a.supply.db_c, "degC")} · {fmt(a.supply.w * 1000, 2)} g/kg</td><td>{fmt(a.air_volume_m3_s, 2)} m³/s</td>
                <td>{fmt(a.q_sensible_kw, 0)} kW</td><td>{fmt(a.q_latent_kw, 0)} kW</td><td>{fmt(a.moisture_removed_kg_h, 1)} kg/h</td>
                <td>{u(a.chw_flow_m3s * 1000, "L/s")}</td><td>{a.wet_coil ? "wet" : "dry"}</td></tr>))}</tbody></table>
          <p className="muted small">Units follow the {prefs.system} setting. Coil leaving air at 95 % RH (assumption).</p>
        </Section>
      )}
      <RunRecord mode="design_point" />
    </>
  );
}

function Hydraulic() {
  const { runs, state } = useApp();
  const u = useU();
  const [lf, setLf] = useState(100);
  const [open, setOpen] = useState(false);
  const [closed, setClosed] = useState<Record<string, boolean>>({});
  const r = runs.hydraulic?.results;
  const ahus: any[] = state?.model.loads.ahus || [];
  const valves = Object.fromEntries(Object.entries(closed).filter(([, v]) => v).map(([k]) => [k, 0]));
  return (
    <>
      <Section title="Hydraulic network">
        <p className="muted small">Solves flow and pressure through every pipe, fitting, valve, coil, evaporator and pump of the
          design (Newton-Raphson on node pressures; mass is conserved at every junction). Variable-speed pumps hold the DP setpoint
          at the index AHU; coil valves modulate to deliver each AHU's flow.</p>
        <div className="inline-fields">
          <label>Load <input type="number" value={lf} min={5} max={120} onChange={(e) => setLf(Number(e.target.value))} /> % of design</label>
          <label><input type="checkbox" checked={open} onChange={(e) => setOpen(e.target.checked)} /> All valves fully open (balancing check)</label>
          {ahus.map((a) => (
            <label key={a.id}><input type="checkbox" checked={!!closed[a.id]} onChange={(e) => setClosed({ ...closed, [a.id]: e.target.checked })} /> close {a.id}</label>
          ))}
        </div>
        <RunBar mode="hydraulic" opts={{ load_frac: lf / 100, valves_open: open, valves }} />
        <RunWarnings mode="hydraulic" />
        {r && (
          <>
            <KV rows={[
              ["Solver", `${r.chw.iterations} Newton iterations · largest junction imbalance ${(r.chw.max_imbalance_m3s * 1000).toExponential(1)} L/s`],
              ["Pump speed / index DP", `${fmt(r.chw.pump_speed * 100, 0)} % · ${u(r.chw.dp_index_pa / 1000, "kPa")} (setpoint ${u(r.chw.dp_setpoint_pa / 1000, "kPa")})`],
              ["Most demanding circuit", r.chw.most_demanding],
              ["Branches with insufficient flow", r.chw.coils.filter((c: any) => c.insufficient).map((c: any) => c.id).join(", ") || "none"],
              ...(r.chw.decoupler_flow_m3s != null ? [["Decoupler", `${u(Math.abs(r.chw.decoupler_flow_m3s) * 1000, "L/s")} ${r.chw.decoupler_direction}`] as [string, string]] : []),
            ]} />
            <table className="grid small"><thead><tr><th>Coil</th><th>Flow</th><th>Required</th><th>Valve</th><th>Available DP</th><th>Coil dp</th><th>Valve dp</th><th></th></tr></thead>
              <tbody>{r.chw.coils.map((c: any) => (
                <tr key={c.id} className={c.insufficient ? "bad" : ""}><td>{c.id}{c.id === r.chw.most_demanding ? " (index)" : ""}</td>
                  <td>{u(c.flow_m3s * 1000, "L/s")}</td><td>{u(c.required_m3s * 1000, "L/s")}</td><td>{fmt(c.valve_position * 100, 0)} %</td>
                  <td>{u(c.available_dp_pa / 1000, "kPa")}</td><td>{u(c.coil_dp_pa / 1000, "kPa")}</td><td>{u(c.valve_dp_pa / 1000, "kPa")}</td>
                  <td>{c.closed ? "valve closed" : c.insufficient ? "insufficient" : "ok"}</td></tr>))}</tbody></table>
            <table className="grid small"><thead><tr><th>Pump</th><th>Running</th><th>Flow</th><th>Head</th><th>Speed</th><th>Efficiency</th><th>Electrical</th></tr></thead>
              <tbody>{[...r.chw.pumps, ...(r.cw?.pumps || [])].map((p: any) => (
                <tr key={p.tag}><td>{p.tag}</td><td>{p.running ? "yes" : "standby"}</td><td>{u(p.flow_m3s * 1000, "L/s")}</td>
                  <td>{u(p.head_m, "m")}</td><td>{fmt(p.speed * 100, 0)} %</td><td>{fmt(p.efficiency * 100, 0)} %</td><td>{fmt(p.elec_kw, 1)} kW</td></tr>))}</tbody></table>
            <details><summary className="small">Pressure drop by component, every branch</summary>
              <table className="grid small"><thead><tr><th>Branch</th><th>From → to</th><th>Flow</th><th>Elements (kPa; negative = pump gain)</th></tr></thead>
                <tbody>{[...r.chw.branches, ...(r.cw?.branches || [])].map((b: any) => (
                  <tr key={b.id}><td>{b.id}</td><td>{b.from} → {b.to}</td><td>{u(b.flow_m3s * 1000, "L/s")}</td>
                    <td>{b.elements.map((e: any) => `${e.id} ${fmt(e.dp_pa / 1000, 2)}`).join(" · ")}</td></tr>))}</tbody></table>
            </details>
            <p className="muted small">Flow arrows on the schematic now follow these results; click a pipe or component to inspect it.</p>
          </>
        )}
      </Section>
      <RunRecord mode="hydraulic" />
    </>
  );
}

function Annual() {
  const { runs, state, acceptState, update } = useApp();
  const u = useU();
  const r = runs.annual?.results;
  const sim = state?.model.simulation;
  const [msg, setMsg] = useState("");
  const daily = r?.series?.daily;
  const week = r?.series?.week;
  const dayX = useMemo(() => (daily ? daily.plant_kwh.map((_: any, i: number) => i + 1) : []), [daily]);
  const weekX = useMemo(() => (week ? week.load_kw.map((_: any, i: number) => (i * r.timestep_min) / 60) : []), [week, r]);
  return (
    <>
      <Section title="Part-load and annual energy">
        <div className="two-col">
          <div>
            <Select path="simulation.weather.kind" label="Weather" options={[["synthetic", "Synthetic year from design conditions"],
              ["constant", "Constant (design or entered values)"], ["epw", "EPW weather file (imported)"]]} />
            {sim?.weather.kind === "constant" && <>
              <NumField path="simulation.weather.constant_db_c" label="Dry-bulb" unit="degC" />
              <NumField path="simulation.weather.constant_wb_c" label="Wet-bulb" unit="degC" /></>}
            <label className="row"><span className="row-label">Import EPW</span><span className="row-input">
              <input type="file" accept=".epw" onChange={async (e) => {
                const f = e.target.files?.[0]; if (!f) return; e.target.value = "";
                try { acceptState(await engine.weatherImport(sessionId.current, await f.text())); setMsg(`Weather loaded: ${f.name}`); }
                catch (err) { setMsg(`Could not read the EPW file: ${(err as Error).message}`); }
              }} /></span></label>
            {sim?.weather.data?.source && <p className="small muted">{sim.weather.data.source}</p>}
            {msg && <p className="small">{msg}</p>}
          </div>
          <div>
            <Select path="simulation.timestep_min" label="Time step" options={[["60", "1 hour"], ["30", "30 min"], ["15", "15 min"], ["10", "10 min"], ["5", "5 min"]]} />
            <Select path="simulation.load_profile" label="Load profile" options={[["generic", "Occupancy × weather (or imported)"], ["constant", "Constant design load"]]} />
            <NumField path="simulation.load_scale" label="Load scale" unit="" step={0.05} />
            <NumField path="simulation.auxiliaries_kw" label="Other auxiliaries" unit="kW" hint="Controls, plant-room ventilation: added whenever the plant runs" />
          </div>
        </div>
        <RunBar mode="annual" opts={{ timestep_min: Number(sim?.timestep_min) || 60 }}
          note="CHW pump power comes from network solves at 7 load points; 8,760 h takes a few seconds in the browser." />
        <RunWarnings mode="annual" />
        {r && (
          <>
            <div className="kpi-row">
              <div><span>Cooling delivered</span><b>{fmt(r.cooling_kwh / 1000, 0)} MWh</b></div>
              <div><span>Plant electricity</span><b>{fmt(r.plant_kwh / 1000, 0)} MWh</b></div>
              <div><span>Peak demand</span><b>{u(r.peak_demand_kw, "kWe")}</b></div>
              <div><span>Plant COP</span><b>{fmt(r.plant_cop, 2)}</b></div>
              <div><span>Operating hours</span><b>{fmt(r.plant_operating_hours, 0)} h</b></div>
              <div><span>Unmet cooling</span><b className={r.unmet_kwh > 0 ? "bad" : ""}>{fmt(r.unmet_kwh, 0)} kWh / {fmt(r.unmet_hours, 0)} h</b></div>
              <div><span>Energy + demand cost</span><b>{money(r.total_cost)}</b></div>
            </div>
            <div className="two-col">
              <KV rows={[["Chillers", `${fmt(r.chiller_kwh, 0)} kWh`], ["CHW pumps", `${fmt(r.chw_pump_kwh, 0)} kWh`],
                ["CW pumps", `${fmt(r.cw_pump_kwh, 0)} kWh`], ["Tower / condenser fans", `${fmt(r.fan_kwh, 0)} kWh`],
                ["Auxiliaries", `${fmt(r.aux_kwh, 0)} kWh`],
                ...(r.heat_input_kwh ? [["Absorption heat input", `${fmt(r.heat_input_kwh, 0)} kWh thermal`] as [string, string]] : [])]} />
              <KV rows={[["Chiller operating hours", r.chiller_hours.map((h: number, i: number) => `CH-${i + 1} ${fmt(h, 0)} h`).join(" · ")],
                ["Steps", `${r.steps} × ${r.timestep_min} min`], ["Weather", <span className="small">{r.weather_source}</span>],
                ["Load", <span className="small">{r.load_source}</span>], ["CO₂", `${fmt(r.co2_t, 0)} t (placeholder grid factor)`]]} />
            </div>
            <h4>Electrical loads counted once</h4>
            <table className="grid small"><thead><tr><th>Load</th><th>Includes</th><th>Counted in</th></tr></thead>
              <tbody>{r.power_counted.map((x: any) => <tr key={x.load}><td>{x.load}</td><td>{x.includes.join(", ")}</td><td>{x.counted_in}</td></tr>)}</tbody></table>
            {daily && <LineChart title="Daily energy" x={dayX} unit="kWh/day" xUnit="" series={[
              { name: "Cooling delivered", values: daily.cooling_kwh }, { name: "Plant electricity", values: daily.plant_kwh }]} />}
            {week && <LineChart title={`Peak week (from step ${r.series.week_start_step}), hour of week`} x={weekX} unit="kW" xUnit=" h" series={[
              { name: "Load", values: week.load_kw }, { name: "Plant power", values: week.plant_kw }, { name: "Chiller power", values: week.chiller_kw }]} />}
            {week && week.t_cw_in_c.some((v: any) => v != null) && <LineChart title="Peak week: condenser water and weather" x={weekX} unit="°C" xUnit=" h" series={[
              { name: "CW to chillers", values: week.t_cw_in_c }, { name: "Dry-bulb", values: week.db_c }, { name: "Wet-bulb", values: week.wb_c }]} />}
            <table className="grid small"><thead><tr><th>Month</th><th>Cooling kWh</th><th>Plant kWh</th><th>Peak kW</th><th>Unmet kWh</th></tr></thead>
              <tbody>{r.monthly.map((m: any) => <tr key={m.month}><td>{m.month}</td><td>{fmt(m.cooling_kwh, 0)}</td><td>{fmt(m.plant_kwh, 0)}</td>
                <td>{fmt(m.peak_kw, 1)}</td><td>{fmt(m.unmet_kwh, 0)}</td></tr>)}</tbody></table>
            <button className="small" onClick={async () => download("annual-results.csv", await engine.annualCsv(sessionId.current), "text/csv")}>
              Download every time step (CSV)</button>
            <button className="small" onClick={() => update("simulation.timestep_min", 15)}>Use 15-minute steps</button>
          </>
        )}
      </Section>
      <RunRecord mode="annual" />
    </>
  );
}

const EVENT_KINDS: [string, string][] = [["load", "Load (fraction of design)"], ["setpoint", "CHW setpoint (°C)"],
  ["valve", "Force AHU valve (0-1)"], ["wetbulb", "Outdoor wet-bulb (°C)"], ["drybulb", "Outdoor dry-bulb (°C)"], ["chiller_trip", "Chiller trip"]];

function Dynamic() {
  const { runs, state, update, simT, setSimT } = useApp();
  const r = runs.dynamic?.results;
  const dyn = state?.model.simulation.dynamic;
  const events: any[] = dyn?.events || [];
  const [playing, setPlaying] = useState(false);
  const timer = useRef<number | undefined>(undefined);
  const n = r?.trend.t_min.length || 0;
  useEffect(() => {
    if (!playing || !n) return;
    timer.current = window.setInterval(() => setSimT(Math.min(simT + 1, n - 1)), 120);
    if (simT >= n - 1) setPlaying(false);
    return () => window.clearInterval(timer.current);
  }, [playing, simT, n, setSimT]);
  const setEv = (i: number, k: string, v: any) => update("simulation.dynamic.events", events.map((e, j) => (j === i ? { ...e, [k]: v } : e)));
  const tr = r?.trend;
  const ahuIds: string[] = (state?.model.loads.ahus || []).map((a: any) => a.id);
  const markers = (r?.events || []).filter((e: any) => e.kind !== "info").map((e: any) => ({ x: e.t_min, label: `${fmt(e.t_min, 1)} min: ${e.text}` }));
  return (
    <>
      <Section title="Dynamic operation and controls">
        <p className="muted small">Water volume (system + storage), sensor lag, valve travel, pump speed response, chiller start delay,
          capacity ramp and minimum run/off times act together. Setpoints, staging thresholds and delays are in the Controls tab.</p>
        <div className="two-col">
          <div>
            <NumField path="simulation.dynamic.duration_min" label="Duration" unit="min" />
            <NumField path="simulation.dynamic.step_s" label="Time step" unit="s" />
            <NumField path="simulation.dynamic.initial_load_frac" label="Initial load" unit="" step={0.05} hint="Fraction of design load at t = 0" />
          </div>
          <div>
            <h4>Events</h4>
            <table className="grid small"><thead><tr><th>t (min)</th><th>Event</th><th>Target</th><th>Value</th><th /></tr></thead>
              <tbody>{events.map((e, i) => (
                <tr key={i}>
                  <td><input type="number" value={e.t_min} onChange={(x) => setEv(i, "t_min", Number(x.target.value))} style={{ width: 60 }} /></td>
                  <td><select value={e.kind} onChange={(x) => setEv(i, "kind", x.target.value)}>{EVENT_KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></td>
                  <td>{["valve", "load", "chiller_trip"].includes(e.kind) ? (
                    <select value={e.target || ""} onChange={(x) => setEv(i, "target", x.target.value || null)}>
                      {e.kind === "load" && <option value="">all AHUs</option>}
                      {(e.kind === "chiller_trip" ? Array.from({ length: state?.results.data.chillers.n_total || 0 }, (_, k) => `CH-${k + 1}`) : ahuIds)
                        .map((id) => <option key={id} value={id}>{id}</option>)}
                    </select>) : "–"}</td>
                  <td>{e.kind !== "chiller_trip" && <input type="number" step="any" value={e.value ?? ""} onChange={(x) => setEv(i, "value", Number(x.target.value))} style={{ width: 70 }} />}</td>
                  <td><button className="small icon" aria-label="Remove event" onClick={() => update("simulation.dynamic.events", events.filter((_, j) => j !== i))}>×</button></td>
                </tr>))}</tbody></table>
            <button className="small" onClick={() => update("simulation.dynamic.events", [...events, { t_min: (events.at(-1)?.t_min ?? 0) + 10, kind: "load", value: 0.8 }])}>+ Add event</button>
          </div>
        </div>
        <RunBar mode="dynamic" />
        <RunWarnings mode="dynamic" />
        {r && tr && (
          <>
            <div className="player">
              <button className="small" onClick={() => setPlaying(!playing)}>{playing ? "⏸ Pause" : "▶ Play"}</button>
              <button className="small" onClick={() => setSimT(Math.max(simT - 1, 0))}>◀ Step</button>
              <button className="small" onClick={() => setSimT(Math.min(simT + 1, n - 1))}>Step ▶</button>
              <input type="range" min={0} max={n - 1} value={simT} onChange={(e) => setSimT(Number(e.target.value))} aria-label="Time" />
              <span className="small"><b>t = {fmt(tr.t_min[simT], 1)} min</b> · CHWS {fmt(tr.t_supply_c[simT], 2)} °C · {tr.chillers_running[simT]} chiller(s) ·
                load {fmt(tr.load_kw[simT], 0)} kW · delivered {fmt(tr.delivered_kw[simT], 0)} kW · plant {fmt(tr.plant_kw[simT], 0)} kW</span>
            </div>
            <p className="muted small">The schematic shows chiller status, valve positions and supply-air temperatures at the selected time.</p>
            <LineChart title="Chilled-water temperatures" x={tr.t_min} xUnit=" min" unit="°C" cursor={simT} onPick={setSimT} markers={markers} series={[
              { name: "Supply", values: tr.t_supply_c }, { name: "Sensor", values: tr.t_sensor_c, dashed: true },
              { name: "Return", values: tr.t_return_c }, { name: "Setpoint", values: tr.setpoint_c, step: true, color: "var(--muted)" }]} />
            <LineChart title="Cooling" x={tr.t_min} xUnit=" min" unit="kW" cursor={simT} onPick={setSimT} markers={markers} yMin={0} series={[
              { name: "Demand", values: tr.load_kw }, { name: "Delivered by coils", values: tr.delivered_kw }, { name: "Chillers", values: tr.cooling_kw },
              { name: "Plant power", values: tr.plant_kw }]} />
            <LineChart title="Chillers running" x={tr.t_min} xUnit=" min" unit="chillers" cursor={simT} onPick={setSimT} height={110} yMin={0}
              series={[{ name: "Running", values: tr.chillers_running, step: true }]} />
            <LineChart title="Valve positions and pump speed" x={tr.t_min} xUnit=" min" unit="%" cursor={simT} onPick={setSimT} yMin={0}
              series={[...ahuIds.slice(0, 6).map((id, k) => ({ name: `${id} valve`, values: tr[`valve_${id}`].map((v: number) => v * 100), color: SERIES[k] })),
                { name: "Pump speed", values: tr.pump_speed.map((v: number) => v * 100), color: SERIES[7], dashed: true }]} />
            <div className="two-col">
              <div>
                <h4>Start / stop events</h4>
                <table className="grid small"><tbody>{r.events.map((e: any, i: number) => (
                  <tr key={i} className={e.kind} onClick={() => setSimT(tr.t_min.findIndex((t: number) => t >= e.t_min))}>
                    <td>{fmt(e.t_min, 2)} min</td><td>{e.text}</td></tr>))}</tbody></table>
              </div>
              <div>
                <h4>Setpoint recovery</h4>
                <table className="grid small"><thead><tr><th>Disturbance</th><th>Max deviation</th><th>Recovery</th></tr></thead>
                  <tbody>{r.recovery.map((x: any, i: number) => (
                    <tr key={i}><td>{fmt(x.t_min, 1)} min</td><td>{fmt(x.max_deviation_k, 2)} K</td>
                      <td>{x.recovery_min == null ? "not recovered" : `${fmt(x.recovery_min, 1)} min`}</td></tr>))}</tbody></table>
                <h4>Unmet periods</h4>
                {r.unmet_periods.length ? <table className="grid small"><tbody>{r.unmet_periods.map((p: any, i: number) => (
                  <tr key={i}><td>{fmt(p.start_min, 1)}–{fmt(p.end_min, 1)} min</td><td>{fmt(p.unmet_kwh, 1)} kWh</td><td>max {fmt(p.max_kw, 0)} kW</td></tr>))}</tbody></table>
                  : <p className="small">None.</p>}
                <p className="small muted">Water-side energy balance residual {Number(r.energy_balance_residual_pct).toExponential(1)} %.</p>
              </div>
            </div>
          </>
        )}
      </Section>
      <RunRecord mode="dynamic" />
    </>
  );
}

function PhDiagram({ r }: { r: any }) {
  const W = 560, H = 300, L = 56, B = 30, T = 10, R = 10;
  const pts = [...r.dome.liquid, ...r.dome.vapour, ...r.states.map((s: any) => [s.h_kj_kg, s.p_kpa])];
  const hs = pts.map((p: number[]) => p[0]), ps = pts.map((p: number[]) => p[1]);
  const h0 = Math.min(...hs) - 10, h1 = Math.max(...hs) + 10;
  const p0 = Math.log10(Math.min(...ps) * 0.8), p1 = Math.log10(Math.max(...ps) * 1.2);
  const sx = (h: number) => L + ((h - h0) / (h1 - h0)) * (W - L - R);
  const sy = (p: number) => T + (1 - (Math.log10(p) - p0) / (p1 - p0)) * (H - T - B);
  const line = (a: number[][]) => a.map((p, i) => `${i ? "L" : "M"}${sx(p[0])},${sy(p[1])}`).join("");
  const st = r.states;
  const cyc = [st[0], st[1], st[2], st[3], st[0]].map((s: any) => [s.h_kj_kg, s.p_kpa]);
  return (
    <figure className="chart">
      <figcaption>p-h diagram, {r.fluid} (log pressure)</figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Pressure-enthalpy diagram">
        {[0, 0.25, 0.5, 0.75, 1].map((f) => { const p = 10 ** (p0 + (p1 - p0) * f); return (
          <g key={f}><line x1={L} x2={W - R} y1={sy(p)} y2={sy(p)} className="grid" /><text x={L - 4} y={sy(p) + 3} textAnchor="end" className="tick">{fmt(p, 0)}</text></g>); })}
        {[0, 0.25, 0.5, 0.75, 1].map((f) => { const h = h0 + (h1 - h0) * f; return <text key={f} x={sx(h)} y={H - 10} textAnchor="middle" className="tick">{fmt(h, 0)}</text>; })}
        <text x={4} y={T + 2} className="tick" dominantBaseline="hanging">kPa</text>
        <text x={W - R} y={H - 22} textAnchor="end" className="tick">h, kJ/kg</text>
        <path d={line(r.dome.liquid)} stroke="var(--muted)" fill="none" strokeWidth={1.5} />
        <path d={line(r.dome.vapour)} stroke="var(--muted)" fill="none" strokeWidth={1.5} />
        <path d={line(cyc)} stroke={SERIES[1]} fill="none" strokeWidth={2} />
        {st.map((s: any) => <g key={s.n}><circle cx={sx(s.h_kj_kg)} cy={sy(s.p_kpa)} r={5} fill={SERIES[1]} stroke="var(--panel)" strokeWidth={2} />
          <text x={sx(s.h_kj_kg) + 7} y={sy(s.p_kpa) - 6} className="tick">{s.n}</text><title>{`${s.n} ${s.name}: ${fmt(s.p_kpa, 0)} kPa, ${fmt(s.t_c, 1)} °C, h ${fmt(s.h_kj_kg, 1)}`}</title></g>)}
      </svg>
    </figure>
  );
}

function Refrigerant() {
  const { runs, state } = useApp();
  const r = runs.refrigerant?.results;
  return (
    <>
      <Section title="Refrigerant-cycle study">
        <p className="muted small">Single-stage vapour-compression cycle from CoolProp property data. Results appear only when the
          property model is loaded and the cycle solves with valid states. The plant simulation keeps using the chiller performance data.</p>
        <div className="two-col">
          <div>
            <Select path="simulation.refrigerant.fluid" label="Refrigerant" options={[["R134a", "R-134a"], ["R1234ze(E)", "R-1234ze(E)"],
              ["R1233zd(E)", "R-1233zd(E)"], ["R513A", "R-513A"], ["R410A", "R-410A"], ["R32", "R-32"], ["R717", "R-717 (ammonia)"]]} />
            <NumField path="simulation.refrigerant.eta_isentropic" label="Isentropic efficiency" unit="" step={0.01} />
          </div>
          <div>
            <NumField path="simulation.refrigerant.evap_approach_k" label="Evaporator approach" unit="K" />
            <NumField path="simulation.refrigerant.cond_approach_k" label="Condenser approach" unit="K" />
            <NumField path="simulation.refrigerant.superheat_k" label="Superheat" unit="K" />
            <NumField path="simulation.refrigerant.subcool_k" label="Subcooling" unit="K" />
          </div>
        </div>
        <RunBar mode="refrigerant" note={state?.model.plant.chiller_type === "absorption" ? "Absorption plants use the LiBr model instead." : "Uses the design-point condenser temperature when that run exists."} />
        {r && !r.valid && <p className="note">Not available: {r.reason}</p>}
        {r?.valid && (
          <>
            <KV rows={[["Property model", r.property_model], ["Saturation", `evaporating ${fmt(r.t_evap_c, 2)} °C / ${fmt(r.p_evap_kpa, 0)} kPa · condensing ${fmt(r.t_cond_c, 2)} °C / ${fmt(r.p_cond_kpa, 0)} kPa`],
              ["Refrigerant flow", `${fmt(r.mass_flow_kg_s, 3)} kg/s per chiller`], ["Compressor power", `${fmt(r.compressor_kw, 1)} kW`],
              ["Condenser duty", `${fmt(r.q_cond_kw, 1)} kW (balance error ${Number(r.energy_balance_kw).toExponential(1)} kW)`],
              ["Cycle COP", `${fmt(r.cop, 2)} (plant model ${r.comparison.plant_model_cop ? fmt(r.comparison.plant_model_cop, 2) : "–"})`]]} />
            <table className="grid small"><thead><tr><th>State</th><th>Name</th><th>p kPa</th><th>T °C</th><th>h kJ/kg</th><th>s kJ/kg·K</th></tr></thead>
              <tbody>{r.states.map((s: any) => <tr key={s.n}><td>{s.n}</td><td>{s.name}</td><td>{fmt(s.p_kpa, 1)}</td><td>{fmt(s.t_c, 2)}</td>
                <td>{fmt(s.h_kj_kg, 2)}</td><td>{fmt(s.s_kj_kgk, 4)}</td></tr>)}</tbody></table>
            <PhDiagram r={r} />
            <p className="muted small">{r.comparison.note}</p>
          </>
        )}
      </Section>
      <RunRecord mode="refrigerant" />
    </>
  );
}

function Cfd() {
  const { runs, state, runSim, acceptState } = useApp();
  const c = runs.cfd?.results?.case;
  const stored = state?.model.simulation.cfd?.result;
  const [errs, setErrs] = useState<string[]>([]);
  return (
    <Section title="CFD: rooftop heat-rejection recirculation">
      <p className="muted small">ChillerDesign writes the case (geometry, mesh guidance, boundary conditions) for an external CFD solver
        and imports its result. A result is shown and applied to the plant simulation only after validation: same case id, converged,
        residual below 1e-3, and an intake temperature rise for every unit.</p>
      <RunBar mode="cfd" label="Build case from the current design" />
      {c && c.valid && (
        <>
          <KV rows={[["Case id", c.case_id], ["Units", c.geometry.units.map((u: any) => u.id).join(", ")],
            ["Domain", `${fmt(c.geometry.domain.upwind_m, 0)} m upwind, ${fmt(c.geometry.domain.downwind_m, 0)} m downwind, ${fmt(c.geometry.domain.height_m, 0)} m high`],
            ["Mesh", `base ${c.mesh.base_cell_m} m, near units ${c.mesh.refinement_near_units_m} m, target ${fmt(c.mesh.target_cells, 0)} cells`],
            ["Wind", `${c.boundary_conditions.inlet.u_ref_m_s} m/s at 10 m from ${c.boundary_conditions.inlet.direction_deg}°`],
            ["Solver", c.physics.solver_hint]]} />
          <button className="small" onClick={() => download(`cfd-case-${c.case_id}.json`, JSON.stringify(c, null, 1), "application/json")}>Download case (JSON)</button>
        </>
      )}
      <label className="row"><span className="row-label">Import solver result</span><span className="row-input">
        <input type="file" accept=".json" onChange={async (e) => {
          const f = e.target.files?.[0]; if (!f) return; e.target.value = "";
          try {
            const out = await engine.cfdImport(sessionId.current, JSON.parse(await f.text()));
            if (out.state) { acceptState(out.state); setErrs([]); runSim("cfd"); } else setErrs(out.validation.errors);
          } catch (err) { setErrs([`Could not read the file: ${(err as Error).message}`]); }
        }} /></span></label>
      {errs.length > 0 && <div className="note error">Result rejected:<ul>{errs.map((x) => <li key={x}>{x}</li>)}</ul></div>}
      {stored?.valid && !c && <p className="small muted">A validated CFD result is stored. Build the case to check that it still
        matches the current design before it is shown.</p>}
      {stored?.valid && c && c.case_id !== stored.case_id && (
        <div className="note warn">The stored CFD result was solved for an earlier version of the design (case {stored.case_id},
          current case {c.case_id ?? "none"}). It is not shown or used. Export the case again and re-run the solver.
          <div><button className="small" onClick={async () => acceptState(await engine.cfdClear(sessionId.current))}>Remove result</button></div>
        </div>
      )}
      {stored?.valid && c?.case_id === stored.case_id ? (
        <>
          <h4>Imported result (validated)</h4>
          <KV rows={[["Solver", `${stored.solver} ${stored.solver_version}, ${fmt(stored.mesh_cells, 0)} cells, residual ${stored.final_residual}`],
            ["Mean / max intake temperature rise", `${fmt(stored.inlet_temp_rise_k, 2)} / ${fmt(stored.max_rise_k, 2)} K`],
            ["Applied to", stored.applies_to]]} />
          <table className="grid small"><tbody>{stored.units.map((u: any) => <tr key={u.id}><td>{u.id}</td><td>+{fmt(u.inlet_temp_rise_k, 2)} K</td></tr>)}</tbody></table>
          <button className="small" onClick={async () => acceptState(await engine.cfdClear(sessionId.current))}>Remove result</button>
        </>
      ) : !stored?.valid && <p className="small muted">No CFD result imported, so no CFD values are shown or used.</p>}
    </Section>
  );
}

function Compare() {
  const { state, updateMany } = useApp();
  const u = useU();
  const [presets, setPresets] = useState<any[]>([]);
  const [pick, setPick] = useState("one_vs_two");
  const [res, setRes] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { engine.simPresets().then(setPresets); }, []);
  const preset = presets.find((p) => p.id === pick);
  return (
    <Section title="Compare alternatives">
      <p className="muted small">Each alternative runs the same weather and load through the annual simulation. Operating scenarios keep the
        installed design; design alternatives change equipment. "Adopt" applies a design alternative to the project, which updates the
        equipment schedule, schematic and BOQ together.</p>
      <div className="inline-fields">
        <select value={pick} onChange={(e) => { setPick(e.target.value); setRes(null); }}>
          {presets.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
        <button className="primary" disabled={busy || !preset} onClick={async () => {
          setBusy(true);
          try { setRes(await engine.simCompare(sessionId.current, preset.alternatives)); } finally { setBusy(false); }
        }}>{busy ? "Running…" : "Run comparison"}</button>
      </div>
      {res && (
        <table className="grid small compare">
          <thead><tr><th /> {res.rows.map((r: any) => <th key={r.name}>{r.name}<div className="muted">{r.kind}</div></th>)}</tr></thead>
          <tbody>
            {([
              ["Chillers", (r: any) => r.chillers], ["Heat rejection", (r: any) => r.heat_rejection],
              ["Delivered cooling", (r: any) => `${fmt(r.delivered_cooling_kwh / 1000, 0)} MWh`],
              ["Unmet cooling", (r: any) => `${fmt(r.unmet_kwh, 0)} kWh`],
              ["Peak power", (r: any) => u(r.peak_power_kw, "kWe")],
              ["Annual energy", (r: any) => `${fmt(r.annual_energy_kwh / 1000, 0)} MWh`],
              ["Plant COP", (r: any) => fmt(r.plant_cop, 2)],
              ["Operating hours", (r: any) => `plant ${fmt(r.plant_operating_hours, 0)} h · ${r.chiller_hours.map((h: number) => fmt(h, 0)).join(" / ")} h`],
              ["Annual cost", (r: any) => money(r.annual_cost)], ["Capex (BOQ)", (r: any) => money(r.capex)], ["Lifecycle cost", (r: any) => money(r.lcc)],
            ] as [string, (r: any) => ReactNode][]).map(([label, f]) => (
              <tr key={label}><th>{label}</th>{res.rows.map((r: any) => <td key={r.name}>{r.error ? (label === "Chillers" ? r.error : "") : f(r)}</td>)}</tr>))}
            <tr><th /> {res.rows.map((r: any) => <td key={r.name}>{r.kind === "design" && !r.error && r.patches.length > 0 &&
              <button className="small" onClick={() => updateMany(r.patches, `Adopted alternative: ${r.name}`)}>Adopt</button>}</td>)}</tr>
          </tbody>
        </table>
      )}
      {res && <p className="muted small">{res.note} Generic sample equipment data where marked in the BOQ. Current design: {state?.model.plant.n_duty} duty chillers, {state?.model.plant.cooling}-cooled.</p>}
    </Section>
  );
}

function Verify() {
  const { loadSample } = useApp();
  const [v, setV] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const Table = ({ checks }: { checks: any[] }) => (
    <table className="grid small"><thead><tr><th>Check</th><th>Expected</th><th>Spec</th><th>Simulated</th><th>Unit</th><th>Basis</th><th>Result</th></tr></thead>
      <tbody>{checks.map((c) => (
        <tr key={c.name}><td>{c.name}</td><td>{String(c.expected)}</td><td>{c.spec ?? ""}</td><td>{String(c.actual)}</td><td>{c.unit}</td>
          <td>{c.basis}</td><td className={c.pass ? "ok" : "bad"}>{c.pass ? "✓ pass" : "✗ fail"}</td></tr>))}</tbody></table>
  );
  return (
    <Section title="Automated verification">
      <p className="muted small">Reference plant: 1,000 kW, COP 5.0 compressor-only, CHW 7/12 °C, CW 31/36 °C, 37 °C DB / 28 °C WB, water cp 4.18 kJ/kg·K,
        ρ 1,000 kg/m³, 30 kW auxiliaries. Expected values are hand calculations; the same checks run in the automated test suite.
        Open the reference plant to edit it: the hand calculations follow your edits.</p>
      <div className="inline-fields">
        <button className="primary" disabled={busy} onClick={async () => { setBusy(true); try { setV(await engine.verify(sessionId.current)); } finally { setBusy(false); } }}>
          {busy ? "Running…" : "Run verification"}</button>
        <button className="small" onClick={() => loadSample("reference")}>Open the reference plant (editable)</button>
      </div>
      {v && (
        <>
          <h4 className={v.all_pass ? "ok" : "bad"}>{v.all_pass ? "✓ All checks pass" : "✗ Some checks fail"} <span className="muted small">model {v.model_version}</span></h4>
          <h4>Reference plant acceptance</h4>
          <Table checks={v.reference.checks} />
          {v.current_model && <><h4>Your current (edited) reference plant</h4><Table checks={v.current_model.checks} />
            <p className="muted small">{v.current_model.note}</p></>}
          {v.scenarios.map((s: any) => <div key={s.name}><h4>{s.name} {s.all_pass ? "✓" : "✗"}</h4><Table checks={s.checks} /></div>)}
        </>
      )}
    </Section>
  );
}

export function SimTab() {
  const [mode, setMode] = useState("design_point");
  return (
    <div className="sim">
      <nav className="seg wrap" aria-label="Simulation mode">
        {MODES.map(([k, l]) => <button key={k} className={mode === k ? "on" : ""} onClick={() => setMode(k)}>{l}</button>)}
      </nav>
      {mode === "design_point" && <DesignPoint />}
      {mode === "hydraulic" && <Hydraulic />}
      {mode === "annual" && <Annual />}
      {mode === "dynamic" && <Dynamic />}
      {mode === "refrigerant" && <Refrigerant />}
      {mode === "cfd" && <Cfd />}
      {mode === "compare" && <Compare />}
      {mode === "verify" && <Verify />}
    </div>
  );
}

