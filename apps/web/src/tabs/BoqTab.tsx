import { useState } from "react";
import { engine } from "../engine/client";
import { NumField, Section } from "../components/Fields";
import { useApp } from "../store";
import { fmt, money } from "../units";

function download(b64: string, name: string) {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  const url = URL.createObjectURL(new Blob([bytes], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export function BoqTab() {
  const { state, update, flash } = useApp();
  const [exporting, setExporting] = useState(false);
  const [cmp, setCmp] = useState<any>(null);
  const [label, setLabel] = useState("");
  if (!state) return null;
  const b = state.results.data.boq;
  const cur = b.currency;
  const overrides = state.model.costs.rate_overrides || {};
  const rateKey = (l: any) => String(l.key);
  const setRate = (l: any, v: number) => {
    const key = rateKey(l);
    const ratio = l.rate ? v / l.rate : 1;
    update(`costs.rate_overrides.${key}`, { supply: l.supply_rate * ratio || v, install: l.install_rate * ratio });
  };
  const editable = (l: any) => !["chillers", "pumps", "towers", "tc"].includes(l.section) && l.key !== "pump" && l.key !== "tower_cell";
  const revs = state.revisions;
  return (
    <>
      <Section title="Bill of Quantities" aside={
        <button disabled={exporting} onClick={async () => {
          setExporting(true);
          try { download(await engine.boqXlsx(state.session), `${state.model.meta.name || "project"} BOQ.xlsx`); } finally { setExporting(false); }
        }}>{exporting ? "Preparing…" : "Export Excel (with formulas)"}</button>}>
        {b.placeholder_rates && <p className="note warn">{b.rate_note}</p>}
        <div className="row-inline">
          <NumField path="costs.pipe_waste_pct" label="Pipe waste" unit="%" />
          <NumField path="costs.contingency_pct" label="Contingency" unit="%" />
        </div>
        <div className="scroll-x">
          <table className="grid small boq">
            <thead><tr><th>Description</th><th>Unit</th><th className="num">Qty</th><th className="num">Unit rate</th><th className="num">Amount</th></tr></thead>
            <tbody>
              {b.sections.map((s: any) => [
                <tr key={s.id} className="sec"><td colSpan={4}>{s.label}</td><td className="num">{money(s.subtotal, cur)}</td></tr>,
                ...s.lines.map((l: any, i: number) => (
                  <tr key={s.id + i} className={flash.has("boq") ? "flash" : ""} title={l.basis}>
                    <td>{l.description}{l.rate_source === "USER" && <span className="badge">your rate</span>}</td>
                    <td>{l.unit}</td>
                    <td className="num">{fmt(l.qty, l.unit === "no" ? 0 : 1)}</td>
                    <td className="num">{editable(l) ? (
                      <input className="rate" type="number" defaultValue={l.rate} key={l.rate}
                        onBlur={(e) => Number(e.target.value) !== l.rate && setRate(l, Number(e.target.value))} />
                    ) : fmt(l.rate, 0)}</td>
                    <td className="num">{money(l.amount, cur)}</td>
                  </tr>
                )),
              ])}
              <tr className="sec"><td colSpan={4}>Total before contingency</td><td className="num">{money(b.subtotal, cur)}</td></tr>
              <tr><td colSpan={4}>Contingency {b.contingency_pct} %</td><td className="num">{money(b.contingency, cur)}</td></tr>
              <tr className="total"><td colSpan={4}>Grand total</td><td className="num">{money(b.total, cur)}</td></tr>
            </tbody>
          </table>
        </div>
        {Object.keys(overrides).length > 0 && <button className="link" onClick={() => update("costs.rate_overrides", {})}>Reset my rates</button>}
      </Section>

      <Section title="Revisions and change log">
        <div className="row-inline">
          <input type="text" placeholder="Revision label, e.g. Rev A" value={label} onChange={(e) => setLabel(e.target.value)} />
          <button onClick={async () => { if (!label) return; await engine.saveRevision(state.session, label); setLabel(""); update("meta.notes", state.model.meta.notes || ""); }}>Save revision</button>
        </div>
        {revs.length > 0 && (
          <div className="row-inline">
            <span className="small">Compare</span>
            {revs.map((r) => <button key={r.label} className="small" onClick={async () => setCmp({ label: r.label, ...(await engine.compare(state.session, r.label)) })}>{r.label} → now</button>)}
          </div>
        )}
        {cmp && (
          <div className="card inner">
            <h4>{cmp.label} → current: {cmp.boq.total_diff >= 0 ? "+" : ""}{money(cmp.boq.total_diff, cur)}</h4>
            <ul className="small">{cmp.inputs.map((c: any) => <li key={c.path} className="mono">{c.path}: {JSON.stringify(c.old)} → {JSON.stringify(c.new)}</li>)}</ul>
            <table className="grid small">
              <thead><tr><th>Item</th><th className="num">Qty change</th><th className="num">Cost change</th></tr></thead>
              <tbody>{cmp.boq.rows.slice(0, 40).map((r: any, i: number) => (
                <tr key={i}><td>{r.description}</td><td className="num">{fmt(r.qty_diff, 1)}</td><td className="num">{money(r.amount_diff, cur)}</td></tr>
              ))}</tbody>
            </table>
          </div>
        )}
        <table className="grid small">
          <thead><tr><th>Time</th><th>Change</th><th className="num">BOQ change</th></tr></thead>
          <tbody>
            {[...state.log].reverse().slice(0, 15).map((e, i) => (
              <tr key={i}>
                <td className="muted">{new Date(e.at).toLocaleTimeString()}</td>
                <td>{e.note && <b>{e.note}. </b>}{e.changes.map((c) => `${c.path}: ${short(c.old)} → ${short(c.new)}`).join("; ")}</td>
                <td className="num">{money(e.boq_total_after - e.boq_total_before, cur)}</td>
              </tr>
            ))}
            {!state.log.length && <tr><td colSpan={3} className="muted">No changes yet. Every edit is logged with its BOQ cost difference.</td></tr>}
          </tbody>
        </table>
      </Section>
    </>
  );
}

const short = (v: any) => {
  const s = JSON.stringify(v);
  return s && s.length > 30 ? s.slice(0, 27) + "…" : s;
};
