import { Section } from "../components/Fields";
import { Num, V } from "../components/Value";
import { useApp } from "../store";
import { fmt } from "../units";

const GROUPS: [string, string][] = [
  ["loads.", "Loads"], ["fluids.", "Fluid properties"], ["chillers.", "Chiller selection"], ["flows.", "Design flows"],
  ["hydraulics.", "Index circuits and pump head"], ["pumps.", "Pumps"], ["tower.", "Cooling towers"],
  ["aux.", "Expansion tank, system volume and make-up water"], ["valves.", "Valves"], ["energy.", "Annual energy (plant simulation)"],
  ["lcc.", "Lifecycle cost"],
];

export function CalcsTab() {
  const { state, explain, flash } = useApp();
  if (!state) return null;
  const tr = state.results.traces;
  const d = state.results.data;
  return (
    <>
      <p className="muted small">Every value is traceable: click it for the formula, inputs and reference. Values marked
        <span className="badge sample">S</span> use generic sample data.</p>
      {GROUPS.map(([prefix, title]) => {
        const keys = Object.keys(tr).filter((k) => k.startsWith(prefix));
        if (!keys.length) return null;
        return (
          <Section key={prefix} title={title}>
            <ul className="kv">{keys.map((k) => <li key={k}><V k={k} label /></li>)}</ul>
          </Section>
        );
      })}
      <Section title={`Pipe sizing (${d.topology.pipes.length} pipes, Darcy-Weisbach)`}>
        <div className="scroll-x">
          <table className="grid small">
            <thead><tr><th>Pipe</th><th>Service</th><th className="num">Flow</th><th>Size</th><th className="num">Velocity</th>
              <th className="num">Friction</th><th className="num">Length</th><th className="num">Δp total</th><th>Index</th></tr></thead>
            <tbody>
              {d.topology.pipes.map((p: any) => {
                const r = d.pipes[p.id];
                const onIdx = Object.values(d.hydraulics.circuits as Record<string, string[]>).some((c) => c.includes(p.id));
                return (
                  <tr key={p.id} className={flash.has(`${p.id}.size`) ? "flash" : ""}>
                    <td><button className="link" onClick={() => explain(`${p.id}.size`)}>{p.label}</button></td>
                    <td>{p.service.toUpperCase()}</td>
                    <td className="num"><Num v={p.flow_m3s * 1000} unit="L/s" /></td>
                    <td>DN{r.dn}</td>
                    <td className="num"><Num v={r.velocity} unit="m/s" digits={2} /></td>
                    <td className="num"><Num v={r.dpdl} unit="Pa/m" digits={0} /></td>
                    <td className="num"><Num v={p.length_m} unit="m" digits={1} /></td>
                    <td className="num"><Num v={r.dp_total / 1000} unit="kPa" digits={1} /></td>
                    <td>{onIdx ? "●" : ""}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Section>
      <Section title="Pump schedule">
        <table className="grid small">
          <thead><tr><th>Tag</th><th>Duty</th><th className="num">Flow</th><th className="num">Head</th><th className="num">Shaft kW</th><th className="num">Motor kW</th></tr></thead>
          <tbody>
            {d.pumps.list.map((p: any) => (
              <tr key={p.tag}><td>{p.tag}</td><td>{p.standby ? "Standby" : "Duty"}</td>
                <td className="num"><Num v={p.flow_m3s * 1000} unit="L/s" /></td><td className="num"><Num v={p.head_m} unit="m" digits={1} /></td>
                <td className="num">{fmt(p.shaft_kw, 1)}</td><td className="num">{p.motor_kw}</td></tr>
            ))}
          </tbody>
        </table>
      </Section>
    </>
  );
}
