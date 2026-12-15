import { useMemo, useState } from "react";
import { NumField, Section, Segmented, Select } from "../components/Fields";
import { engine } from "../engine/client";
import { sessionId, useApp } from "../store";

function save(text: string, name: string, type: string) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

/** Setpoints and staging (used by the simulations), then the generated sequences, points list, alarms and controllers. */
export function ControlsTab() {
  const { state } = useApp();
  const [filter, setFilter] = useState("");
  const [io, setIo] = useState("all");
  const [open, setOpen] = useState<string | null>("staging");
  const c = state?.results.data.controls;
  const pts = useMemo(() => (c?.points || []).filter((p: any) =>
    (io === "all" || p.io === io) &&
    (!filter || `${p.point} ${p.desc} ${p.type}`.toLowerCase().includes(filter.toLowerCase()))), [c, filter, io]);
  if (!state || !c) return null;
  const name = (state.model.meta.name || "project").replace(/[^\w.-]+/g, "_");
  const sm = c.summary;
  const sz = c.controllers;

  return (
    <>
      <Section title="Controls" aside={
        <span className="inline-fields">
          <button className="small" onClick={async () => save(await engine.controlsDoc(sessionId.current), `${name}-controls.html`, "text/html")}>Controls document (HTML)</button>
          <button className="small" onClick={async () => save(await engine.controlsDoc(sessionId.current, "doc"), `${name}-controls.doc`, "application/msword")}>Word (.doc)</button>
          <button className="small" onClick={async () => save(await engine.pointsCsv(sessionId.current), `${name}-points.csv`, "text/csv")}>Points list (CSV)</button>
        </span>}>
        <p className="muted small">Sequences of operation, BACnet points list, alarms and controller sizing are generated from the plant
          configuration and the field devices on the control schematic (Drawings, M-301). Edit a setpoint or delay below and the
          sequences, the points list and the controls BOQ follow. The structure follows the chilled-water plant sequences of
          ASHRAE Guideline 36-2021, written for this project; check against the published Guideline and the manufacturers' requirements.</p>
        <div className="stat-row">
          <div><b>{sm.total}</b><span>points</span></div>
          <div><b>{sm.hardwired_total}</b><span>hardwired (AI {sm.hardwired.AI} · AO {sm.hardwired.AO} · BI {sm.hardwired.BI} · BO {sm.hardwired.BO})</span></div>
          <div><b>{sm.integration}</b><span>over BACnet</span></div>
          <div><b>{sm.software}</b><span>software</span></div>
          <div><b>{sz.controllers} + {sz.modules}</b><span>controller + I/O modules</span></div>
          <div><b>{c.alarms.length}</b><span>alarms</span></div>
        </div>
      </Section>

      <Section title="Sequences of operation">
        {c.sequences.map((s: any, i: number) => (
          <div key={s.id} className="seq">
            <button className="seq-head" aria-expanded={open === s.id} onClick={() => setOpen(open === s.id ? null : s.id)}>
              <span>{i + 1}. {s.title}</span><span className="muted">{open === s.id ? "−" : "+"}</span>
            </button>
            {open === s.id && (
              <div className="seq-body">
                <ol className="small">{s.steps.map((t: string, k: number) => <li key={k}>{t}</li>)}</ol>
                {s.params.length > 0 && (
                  <table className="grid small">
                    <thead><tr><th>Parameter</th><th className="num">Value</th><th>Unit</th><th>Set in</th></tr></thead>
                    <tbody>{s.params.map((p: any) => (
                      <tr key={p.name}><td>{p.name}{p.note && <span className="muted"> ({p.note})</span>}</td>
                        <td className="num">{p.value ?? "-"}</td><td>{p.unit}</td><td className="mono">{p.path}</td></tr>
                    ))}</tbody>
                  </table>
                )}
              </div>
            )}
          </div>
        ))}
      </Section>

      <Section title="Setpoints">
        <NumField path="controls.chws_setpoint_c" label="CHW supply setpoint (blank = design)" unit="degC" hint="Chillers control their leaving water to this value." />
        <NumField path="controls.cws_setpoint_c" label="Condenser water setpoint (blank = design)" unit="degC" hint="Tower fans modulate to hold it." />
        <NumField path="controls.min_ecwt_c" label="Minimum condenser water to chillers" unit="degC" hint="The tower bypass (CV-TBYP) holds this when the tower would overcool." />
        <NumField path="controls.dp_setpoint_kpa" label="Index DP setpoint (blank = coil + valve + branch)" unit="kPa" hint="Variable-speed CHW pumps hold this across the last AHU." />
        <NumField path="controls.supply_air_c" label="AHU supply-air setpoint" unit="degC" hint="Coil valves modulate on supply-air temperature." />
      </Section>
      <Section title="Plant reset (trim and respond)">
        <NumField path="controls.chws_reset_k" label="CHW supply reset range" unit="K" min={0} hint="At low demand the CHW supply setpoint rises by up to this much." />
        <NumField path="controls.dp_reset_min_frac" label="Minimum DP setpoint" unit="%" scale={100} min={0.1} max={1} hint="Lowest loop DP setpoint as a share of the full-demand value." />
        <p className="muted small">The annual and dynamic simulations use the fixed setpoints above; the reset is written into the sequences.</p>
      </Section>
      <Section title="Staging">
        <NumField path="controls.stage_up_plr" label="Stage up above" unit="%" scale={100} hint="Running chillers' part-load ratio (or supply 1 K above setpoint)" />
        <NumField path="controls.stage_down_plr" label="Stage down below" unit="%" scale={100} />
        <NumField path="controls.stage_up_delay_s" label="Stage-up delay" unit="s" />
        <NumField path="controls.stage_down_delay_s" label="Stage-down delay" unit="s" />
        <NumField path="controls.chiller_start_delay_s" label="Chiller start delay" unit="s" hint="Start command to compressor running (valves, pumps, pre-lube)." />
        <NumField path="controls.min_run_s" label="Minimum run time" unit="s" />
        <NumField path="controls.min_off_s" label="Minimum off time" unit="s" />
        <NumField path="controls.chiller_ramp_pct_per_min" label="Capacity ramp limit" unit="%/min" />
        <Segmented path="controls.use_standby" label="Standby chillers may run" options={[[false, "No"], [true, "Yes"]]} />
      </Section>
      <Section title="Loops and actuators">
        <NumField path="controls.pump_min_speed" label="Pump minimum speed" unit="%" scale={100} />
        <NumField path="controls.tower_fan_min_speed" label="Tower fan minimum speed" unit="%" scale={100} />
        <NumField path="controls.sensor_tau_s" label="Temperature sensor time constant" unit="s" />
        <NumField path="controls.valve_stroke_s" label="Valve stroke time" unit="s" />
        <Select path="controls.valve_characteristic" label="Coil valve characteristic" options={[["equal_percentage", "Equal percentage"], ["linear", "Linear"]]} />
      </Section>

      <Section title={`Points list (${pts.length} of ${sm.total})`}>
        <div className="row-inline">
          <input type="text" placeholder="Filter points, e.g. CH-1 or temperature" value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Filter points" />
          <span className="seg small">
            {[["all", "All"], ["hardwired", "Hardwired"], ["integration", "BACnet"], ["software", "Software"]].map(([v, l]) => (
              <button key={v} className={io === v ? "on" : ""} onClick={() => setIo(v)}>{l}</button>))}
          </span>
        </div>
        <div className="scroll-x points-wrap">
          <table className="grid small">
            <thead><tr><th>Point</th><th>Description</th><th>Type</th><th>BACnet object</th><th>Units</th><th>I/O</th></tr></thead>
            <tbody>{pts.slice(0, 400).map((p: any) => (
              <tr key={p.point + p.object}><td className="mono">{p.point}</td><td>{p.desc || p.name}</td><td>{p.type}</td>
                <td className="mono">{p.object}</td><td>{p.units}</td><td>{p.io}</td></tr>
            ))}</tbody>
          </table>
        </div>
      </Section>

      <Section title="Alarms">
        <div className="scroll-x">
          <table className="grid small">
            <thead><tr><th>Device</th><th>Condition</th><th className="num">Priority</th><th className="num">Delay s</th><th>Response</th></tr></thead>
            <tbody>{c.alarms.map((a: any, i: number) => (
              <tr key={i}><td className="mono">{a.tag}</td><td>{a.condition}</td><td className="num">{a.priority}</td>
                <td className="num">{a.delay_s}</td><td>{a.action}</td></tr>
            ))}</tbody>
          </table>
        </div>
      </Section>

      <Section title="Controller sizing">
        <table className="grid small">
          <thead><tr><th>I/O</th><th className="num">Needed incl. {sz.spare_pct} % spare</th><th className="num">Installed</th><th className="num">Spare after points</th></tr></thead>
          <tbody>{["UI", "AO", "BO"].map((k) => (
            <tr key={k}><td>{k === "UI" ? "Universal inputs (AI + BI)" : k === "AO" ? "Analog outputs" : "Binary outputs"}</td>
              <td className="num">{sz.required[k]}</td><td className="num">{sz.capacity[k]}</td><td className="num">{Math.round(sz.spare_after[k])}</td></tr>
          ))}</tbody>
        </table>
        <p className="muted small">{sz.controllers} × {sz.controller.name} and {sz.modules} × {sz.module.name}. {sz.basis} Quantities,
          field devices, wiring and engineering are priced in BOQ section 10.</p>
      </Section>
    </>
  );
}
