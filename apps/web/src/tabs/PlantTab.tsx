import { useState } from "react";
import { engine } from "../engine/client";
import { NumField, Section, Segmented, Select } from "../components/Fields";
import { V } from "../components/Value";
import { useApp } from "../store";
import { fmt, money } from "../units";
import type { Option } from "../types";

export function PlantTab() {
  const { state, expert, updateMany } = useApp();
  const [opts, setOpts] = useState<Option[] | null>(null);
  const [busy, setBusy] = useState(false);
  if (!state) return null;
  const p = state.model.plant;
  const cur = state.model.project.currency;
  const gen = async () => { setBusy(true); setOpts(await engine.options(state.session)); setBusy(false); };
  const apply = (o: Option) => updateMany(Object.entries(o.plant).map(([k, v]) => ({ path: `plant.${k}`, value: v })), `Applied option: ${o.name}`);
  return (
    <>
      <Section title="Configuration">
        <Segmented path="plant.chiller_type" label="Chiller type" options={[["vapor_compression", "Vapour compression"], ["absorption", "Absorption"]]} />
        {p.chiller_type === "absorption" ? (
          <>
            <Segmented path="plant.absorption.effect" label="Absorption" options={[["single", "Single effect"], ["double", "Double effect"]]} />
            <Select path="plant.absorption.heat_source" label="Heat source" options={[["hot_water", "Hot water"], ["steam", "Steam"], ["direct_fired", "Direct fired"]]} />
          </>
        ) : (
          <>
            <Segmented path="plant.cooling" label="Heat rejection" options={[["water", "Water-cooled"], ["air", "Air-cooled"]]} />
            <Segmented path="plant.compressor" label="Compressor" options={[["centrifugal", "Centrifugal"], ["screw", "Screw"]]} />
          </>
        )}
        <Select path="plant.topology" label="Pumping" options={[["variable_primary", "Variable primary"], ["primary_secondary", "Primary-secondary"],
          ["constant_primary", "Constant primary (3-way valves)"]]} />
        <Select path="plant.arrangement" label="Chiller arrangement" options={[["parallel", "Parallel"]]}
          hint="Series chillers are modelled in a later phase." />
        <NumField path="plant.n_duty" label="Duty chillers" unit="" min={1} max={8} step={1} digits={0} />
        <Segmented path="plant.redundancy" label="Redundancy" options={[["N", "N"], ["N+1", "N+1"]]} />
        <NumField path="plant.sizing_margin" label="Sizing margin" unit="%" scale={100} min={0} max={0.5} digits={0} />
      </Section>
      <Section title="Temperatures">
        <NumField path="plant.chws_c" label="CHW supply" unit="degC" />
        <NumField path="plant.chwr_c" label="CHW return" unit="degC" />
        {p.cooling === "water" && <>
          <NumField path="plant.cws_c" label="Condenser water supply" unit="degC" />
          <NumField path="plant.cwr_c" label="Condenser water return" unit="degC" />
        </>}
        <Select path="plant.fluid" label="Fluid" options={[["water", "Water"], ["water_fixed", "Water, fixed ρ 1000 / cp 4.18 (reference)"], ["ethylene_glycol", "Ethylene glycol"], ["propylene_glycol", "Propylene glycol"]]}
          hint="Glycol needs CoolProp (server mode). The browser demo supports water only." />
        {!p.fluid.startsWith("water") && <NumField path="plant.glycol_fraction" label="Glycol mass fraction" unit="%" scale={100} />}
      </Section>
      <Section title="Storage and heat recovery">
        <NumField path="plant.storage_volume_m3" label="Chilled-water storage volume" unit="m3"
          hint="Adds thermal inertia in the dynamic simulation (well-mixed tank)." />
        <Segmented path="plant.thermal_storage" label="Storage tank" options={[[false, "None"], [true, "Installed"]]} />
        {p.cooling === "water" && <>
          <Segmented path="plant.heat_recovery" label="Condenser heat recovery" options={[[false, "Off"], [true, "On"]]} />
          {p.heat_recovery && <NumField path="plant.heat_recovery_fraction" label="Recovered share of condenser heat" unit="%" scale={100} min={0} max={1} />}
        </>}
      </Section>
      {expert && (
        <Section title="Piping and hydronics (expert)">
          <NumField path="piping.index_run_m" label="Index run, one way (plant to farthest coil)" unit="m" />
          {p.cooling === "water" && <NumField path="piping.tower_run_m" label="Run to cooling towers, one way" unit="m" />}
          <NumField path="piping.static_height_m" label="Static height above expansion tank" unit="m" />
          <NumField path="piping.max_friction_pa_m" label="Max friction rate" unit="Pa/m" />
          <NumField path="piping.velocity_factor" label="Velocity limit factor" unit="×" />
          <NumField path="hydronics.pump_margin" label="Pump head margin" unit="%" scale={100} />
          <NumField path="hydronics.coil_dp_kpa" label="Coil pressure drop (blank = sample)" unit="kPa" />
          <NumField path="hydronics.control_valve_dp_kpa" label="Control valve pressure drop" unit="kPa" />
          <NumField path="hydronics.cycles_of_concentration" label="Cycles of concentration" unit="-" />
        </Section>
      )}
      <Section title="Plant options" aside={<button onClick={gen} disabled={busy}>{busy ? "Generating…" : "Generate 3–5 options"}</button>}>
        {opts ? (
          <div className="scroll-x">
            <table className="grid">
              <thead><tr><th>Option</th><th>Chiller</th><th className="num">Capex</th><th className="num">Plant kW/TR</th>
                <th className="num">Annual kWh</th><th className="num">Lifecycle cost</th><th /></tr></thead>
              <tbody>
                {opts.map((o, i) => (
                  <tr key={o.name} className={i === 0 ? "best" : ""}>
                    <td>{o.name}{i === 0 && <span className="badge">lowest LCC</span>}</td>
                    <td className="small">{o.chiller}</td>
                    <td className="num">{money(o.capex, cur)} <sup>#{o.rank.capex}</sup></td>
                    <td className="num">{fmt(o.plant_kw_per_tr, 3)} <sup>#{o.rank.plant_kw_per_tr}</sup></td>
                    <td className="num">{fmt(o.annual_kwh, 0)} <sup>#{o.rank.annual_kwh}</sup></td>
                    <td className="num">{money(o.lcc, cur)} <sup>#{o.rank.lcc}</sup></td>
                    <td><button className="small" onClick={() => apply(o)}>Apply</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="muted small">Ranked by lifecycle cost. Annual energy from the plant simulation (representative days); run the full year in the Simulation tab.</p>
          </div>
        ) : <p className="muted small">Builds alternatives (chiller count, compressor, pumping, air vs water) from this project and ranks them.</p>}
      </Section>
      <Section title="Selection">
        <ul className="kv">
          <li><V k="chillers.selection" label /></li>
          <li><V k="chillers.required_each_kw" label /></li>
          <li><V k="chillers.iplv" label /></li>
          <li><V k="energy.plant_kw_per_tr" label /></li>
        </ul>
      </Section>
    </>
  );
}
