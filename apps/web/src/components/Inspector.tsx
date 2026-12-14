import type { ReactNode } from "react";
import { useApp } from "../store";
import { convert, fmt } from "../units";

function Q({ label, v, unit, d }: { label: string; v: any; unit?: string; d?: number }) {
  const { prefs } = useApp();
  if (v == null || v === "") return null;
  if (typeof v !== "number") return <tr><th>{label}</th><td>{String(v)}</td></tr>;
  const c = unit ? convert(v, unit, prefs) : { value: v, unit: "" };
  return <tr><th>{label}</th><td>{fmt(c.value, d)} {c.unit}</td></tr>;
}

function Block({ title, children }: { title: string; children: ReactNode }) {
  return <><h4>{title}</h4><table className="kv"><tbody>{children}</tbody></table></>;
}

/** Click a pipe or a component on the schematic: operating point, inputs, limits and source data. */
export function Inspector() {
  const { state, selected, select, runs, explain } = useApp();
  if (!selected || !state) return null;
  const d = state.results.data;
  const m = state.model;
  const p = m.plant;
  const hyd = runs.hydraulic?.results;
  const dpr = runs.design_point?.results;
  const op = dpr?.operating_point;
  const id = selected.id;
  let body: ReactNode = null;
  let title = id;
  let traceKey: string | null = null;

  const elDp = (eid: string) => hyd?.chw?.element_dp_pa?.[eid] ?? hyd?.cw?.element_dp_pa?.[eid];
  if (selected.kind === "pipe") {
    const tp = d.topology.pipes.find((x: any) => x.id === id);
    const r = d.pipes[id];
    if (tp && r) {
      title = tp.label || id;
      traceKey = `${id}.size`;
      let simQ: number | undefined;
      for (const net of [hyd?.chw, hyd?.cw]) for (const b of net?.branches || []) for (const e of b.elements) if (e.id === id) simQ = b.flow_m3s;
      const temp: Record<string, number | undefined> = {
        chws: op?.chws_c ?? p.chws_c, chwr: op?.chwr_c ?? p.chwr_c, cws: op?.t_cw_in_c ?? p.cws_c, cwr: op?.t_cw_out_c ?? p.cwr_c,
      };
      body = (
        <>
          <Block title="Design">
            <Q label="Service" v={tp.service} /><Q label="From → to" v={`${tp.from} → ${tp.to}`} />
            <Q label="Size" v={`DN${r.dn} (${r.nps})`} /><Q label="Length" v={tp.length_m} unit="m" d={1} />
            <Q label="Design flow" v={tp.flow_m3s * 1000} unit="L/s" /><Q label="Velocity" v={r.velocity} unit="m/s" />
            <Q label="Friction" v={r.dpdl} unit="Pa/m" /><Q label="Pressure drop" v={r.dp_total / 1000} unit="kPa" />
            <Q label="Fluid temperature" v={temp[tp.service]} unit="degC" d={1} />
          </Block>
          {simQ != null && (
            <Block title="Hydraulic run">
              <Q label="Flow" v={Math.abs(simQ) * 1000} unit="L/s" />
              <Q label="Direction" v={simQ < -1e-7 ? `reversed (${tp.to} → ${tp.from})` : Math.abs(simQ) < 1e-7 ? "no flow" : "as drawn"} />
              <Q label="Pressure drop" v={(elDp(id) ?? 0) / 1000} unit="kPa" />
            </Block>
          )}
        </>
      );
    }
  } else {
    const c = d.topology.components.find((x: any) => x.id === id);
    title = c?.label || id;
    if (c?.type === "chiller") {
      const it = d.chillers.model || {};
      traceKey = "chillers.selection";
      const on = op && Number(id.split("-")[1]) <= op.n_on;
      body = (
        <>
          <Block title="Selection and source data">
            <Q label="Model" v={it.model_id} /><Q label="Source" v={it.source} />
            <Q label="Rating basis" v={it.rating?.basis} />
            <Q label="Capacity" v={d.chillers.capacity_each_kw} unit="kW" />
            <Q label="Input at design" v={d.chillers.input_kw_each} unit="kWe" d={1} />
            <Q label="Power curve includes" v={(it.power_includes || []).join(", ")} />
            <Q label="Min / max condenser water" v={it.min_ecwt_c != null ? `${it.min_ecwt_c} / ${it.max_ecwt_c} °C` : undefined} />
            <Q label="Max ambient" v={it.max_ambient_c} unit="degC" />
            <Q label="Min turndown" v={it.min_turndown_pct != null ? `${it.min_turndown_pct} %` : undefined} />
          </Block>
          {op && (
            <Block title="Operating point (design-point run)">
              <Q label="Status" v={on ? "running" : c.standby ? "standby" : "off"} />
              {on && <>
                <Q label="Cooling" v={op.delivered_kw / op.n_on} unit="kW" /><Q label="Part load" v={`${fmt(op.plr * 100, 0)} %`} />
                <Q label="Electrical input" v={op.chiller_kw / op.n_on} unit="kWe" d={1} />
                <Q label="Heat rejected" v={op.q_rej_kw / op.n_on} unit="kW" />
                {op.q_gen_kw > 0 && <Q label="Generator heat input" v={op.q_gen_kw / op.n_on} unit="kW" />}
                <Q label="COP" v={op.cop_chiller} d={2} />
                <Q label="CHW supply / return" v={`${fmt(op.chws_c, 1)} / ${fmt(op.chwr_c, 1)} °C`} />
                {op.t_cw_in_c != null && <Q label="CW in / out" v={`${fmt(op.t_cw_in_c, 1)} / ${fmt(op.t_cw_out_c, 1)} °C`} />}
                {op.condenser_air_in_c != null && <Q label="Condenser air in" v={op.condenser_air_in_c} unit="degC" d={1} />}
              </>}
              <Q label="Limits" v={(op.limits || []).join("; ") || "none reached"} />
            </Block>
          )}
        </>
      );
    } else if (c?.type === "pump") {
      const ds = d.pumps.list.find((x: any) => x.tag === id);
      const pp = [...(hyd?.chw?.pumps || []), ...(hyd?.cw?.pumps || [])].find((x: any) => x.tag === id);
      traceKey = `pumps.${id}.shaft_kw`;
      body = (
        <>
          <Block title="Selection (design)">
            <Q label="Role" v={ds?.role?.replace(/_/g, " ")} /><Q label="Flow" v={ds?.flow_m3s * 1000} unit="L/s" />
            <Q label="Head" v={ds?.head_m} unit="m" d={1} /><Q label="Motor" v={ds?.motor_kw} unit="kWe" />
            <Q label="Curve" v="quadratic through design point, shut-off 1.25 × head (GENERIC_SAMPLE)" />
          </Block>
          {pp && (
            <Block title="Operating point (hydraulic run)">
              <Q label="Running" v={pp.running ? "yes" : "no (standby)"} />
              <Q label="Flow" v={pp.flow_m3s * 1000} unit="L/s" /><Q label="Head" v={pp.head_m} unit="m" d={1} />
              <Q label="Speed" v={`${fmt(pp.speed * 100, 0)} %`} /><Q label="Efficiency" v={`${fmt(pp.efficiency * 100, 0)} %`} />
              <Q label="Electrical" v={pp.elec_kw} unit="kWe" d={1} />
            </Block>
          )}
        </>
      );
    } else if (c?.type === "ahu") {
      const air = dpr?.air_side?.find((x: any) => x.id === id);
      const coil = hyd?.chw?.coils?.find((x: any) => x.id === id);
      const a = m.loads.ahus.find((x: any) => x.id === id);
      body = (
        <>
          <Block title="Inputs">
            <Q label="Share of load" v={`${fmt((a?.share ?? 0) * 100, 1)} %`} /><Q label="Outdoor air" v={`${fmt((a?.oa_fraction ?? 0) * 100, 0)} %`} />
            <Q label="Room" v={`${a?.room_c} °C, ${fmt((a?.room_rh ?? 0) * 100, 0)} % RH`} />
            <Q label="Supply air setpoint" v={m.controls.supply_air_c} unit="degC" d={1} />
            <Q label="Control valve" v={c.valve === "3way" ? "three-way" : "two-way"} />
            <Q label="Profile" v={a?.hourly_kw ? `${a.hourly_kw.length} hourly values imported` : "shared building profile"} />
          </Block>
          {air && (
            <Block title="Air side at design">
              <Q label="Coil load" v={air.q_kw} unit="kW" />
              <Q label="Mixed air" v={`${fmt(air.mixed.db_c, 1)} °C, W ${fmt(air.mixed.w * 1000, 2)} g/kg`} />
              <Q label="Supply air" v={`${fmt(air.supply.db_c, 1)} °C, W ${fmt(air.supply.w * 1000, 2)} g/kg`} />
              <Q label="Sensible / latent" v={`${fmt(air.q_sensible_kw, 0)} / ${fmt(air.q_latent_kw, 0)} kW`} />
              <Q label="Water removed" v={`${fmt(air.moisture_removed_kg_h, 1)} kg/h`} />
              <Q label="Air flow" v={`${fmt(air.air_volume_m3_s, 2)} m³/s`} />
              <Q label="Coil" v={air.note} />
            </Block>
          )}
          {coil && (
            <Block title="Hydraulic run">
              <Q label="Flow / required" v={`${fmt(coil.flow_m3s * 1000, 2)} / ${fmt(coil.required_m3s * 1000, 2)} L/s`} />
              <Q label="Valve position" v={`${fmt(coil.valve_position * 100, 0)} %`} />
              <Q label="Available DP" v={coil.available_dp_pa / 1000} unit="kPa" />
              <Q label="Coil / valve dp" v={`${fmt(coil.coil_dp_pa / 1000, 1)} / ${fmt(coil.valve_dp_pa / 1000, 1)} kPa`} />
              <Q label="Status" v={coil.closed ? "valve closed" : coil.insufficient ? "INSUFFICIENT FLOW" : "ok"} />
            </Block>
          )}
        </>
      );
    } else if (c?.type === "tower_bank") {
      traceKey = "tower.heat_rejection_kw";
      body = (
        <>
          <Block title="Design">
            <Q label="Cells" v={d.tower.cells} /><Q label="Rejection per cell" v={d.tower.q_rej_kw_each} unit="kW" />
            <Q label="Range / approach" v={`${fmt(d.tower.range_k, 1)} / ${fmt(d.tower.approach_k, 1)} K`} />
            <Q label="Fan per cell" v={d.tower.fan_kw_each} unit="kWe" d={1} /><Q label="Source" v="GENERIC_SAMPLE" />
          </Block>
          {op?.fan_speed != null && (
            <Block title="Operating point (design-point run)">
              <Q label="Water in / out" v={`${fmt(op.t_cw_out_c, 2)} / ${fmt(op.t_cw_in_c, 2)} °C`} />
              <Q label="Range / approach to WB" v={`${fmt(op.range_k, 2)} / ${fmt(op.approach_k, 2)} K`} />
              <Q label="Fan speed" v={`${fmt(op.fan_speed * 100, 0)} %`} /><Q label="Fan power" v={op.fan_kw} unit="kWe" d={1} />
            </Block>
          )}
        </>
      );
    } else if (c) {
      const bal = hyd?.chw?.junction_balance_m3s?.[id];
      body = (
        <Block title={c.type === "junction" ? "Junction" : "Component"}>
          <Q label="Type" v={c.type} />
          {bal != null && <Q label="Mass balance (in − out)" v={`${bal.toExponential(1)} m³/s`} />}
          {id === "DEC" && hyd?.chw?.decoupler_flow_m3s != null && <>
            <Q label="Decoupler flow" v={Math.abs(hyd.chw.decoupler_flow_m3s) * 1000} unit="L/s" />
            <Q label="Direction" v={hyd.chw.decoupler_direction} /></>}
          {id === "BYP" && <Q label="Bypass Kv" v={d.aux.bypass_valve?.kv} d={1} />}
        </Block>
      );
      if (id === "BYP") traceKey = "valves.CV-BYP.kv";
    }
  }
  return (
    <aside className="inspector card" aria-label="Inspector">
      <div className="card-head"><h3>{title}</h3><button className="small icon" onClick={() => select(null)} aria-label="Close">×</button></div>
      {body}
      {!hyd && !dpr && <p className="muted small">Run the design-point and hydraulic modes in the Simulation tab to see operating points here.</p>}
      {traceKey && state.results.traces[traceKey] && <button className="small" onClick={() => explain(traceKey)}>Explain the calculation</button>}
    </aside>
  );
}
