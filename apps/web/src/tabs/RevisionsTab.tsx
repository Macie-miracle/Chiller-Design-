import { useEffect, useState } from "react";
import { Section } from "../components/Fields";
import { engine } from "../engine/client";
import { sessionId, useApp } from "../store";
import { fmt, money } from "../units";

const CURRENT = "__current__";

function val(v: any, unit: string, cur: string) {
  if (v == null) return "-";
  if (typeof v !== "number") return String(v);
  if (unit === "" && Math.abs(v) >= 1000) return money(v, cur);
  return fmt(v, Math.abs(v) < 10 ? 3 : Math.abs(v) < 100 ? 1 : 0);
}

function csvEscape(v: any) {
  const s = v == null ? "" : String(v);
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

/** Saved revisions and a side-by-side comparison of any two (or a revision and the current design). */
export function RevisionsTab() {
  const { state, acceptState } = useApp();
  const [label, setLabel] = useState("");
  const [desc, setDesc] = useState("");
  const [a, setA] = useState("");
  const [b, setB] = useState(CURRENT);
  const [cmp, setCmp] = useState<any>(null);
  const [err, setErr] = useState("");
  const revs = state?.revisions || [];
  useEffect(() => { if (!a && revs.length) setA(revs[0].label); }, [revs.length]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!a) { setCmp(null); return; }
    let live = true;
    engine.compare(sessionId.current, a, b === CURRENT ? undefined : b)
      .then((r) => { if (live) { setCmp(r); setErr(""); } })
      .catch((e) => live && setErr(String(e.message)));
    return () => { live = false; };
  }, [a, b, state]);
  if (!state) return null;
  const cur = state.results.data.boq.currency;
  const nextLabel = `Rev ${String.fromCharCode(65 + revs.length)}`;

  const saveRev = async () => {
    const l = (label || nextLabel).trim();
    try {
      await engine.saveRevision(state.session, l, desc);
      setLabel(""); setDesc(""); setErr("");
      acceptState(await engine.patch(state.session, []));  // refresh the revision list; the design is unchanged
    } catch (e) { setErr(String((e as Error).message)); }
  };

  const downloadCsv = () => {
    if (!cmp) return;
    const rows = [["Section", "Item", cmp.a, cmp.b, "Difference"]];
    cmp.outputs.forEach((o: any) => rows.push(["Outputs", `${o.label} ${o.unit}`, o.a, o.b, o.diff ?? ""]));
    cmp.inputs.forEach((c: any) => rows.push(["Inputs", c.path, JSON.stringify(c.old), JSON.stringify(c.new), ""]));
    cmp.boq_sections.forEach((s: any) => rows.push(["BOQ section", s.label, s.a, s.b, s.diff]));
    cmp.boq.rows.forEach((r: any) => rows.push(["BOQ line", r.description, r.amount_a, r.amount_b, r.amount_diff]));
    const text = rows.map((r) => r.map(csvEscape).join(",")).join("\n");
    const url = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
    const el = document.createElement("a");
    el.href = url; el.download = `${cmp.a} vs ${cmp.b}.csv`.replace(/[^\w. -]+/g, "_"); el.click();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  };

  return (
    <>
      <Section title="Save a revision">
        <div className="row-inline">
          <input type="text" placeholder={nextLabel} value={label} onChange={(e) => setLabel(e.target.value)} aria-label="Revision label" style={{ width: 90 }} />
          <input type="text" placeholder="Description, e.g. Issued for tender" value={desc} onChange={(e) => setDesc(e.target.value)} aria-label="Revision description" style={{ flex: 1 }} />
          <button className="primary" onClick={saveRev}>Save revision</button>
        </div>
        <p className="muted small">A revision freezes the inputs, the BOQ and the key results. Revisions print in the drawings' revision table and are
          kept in the project file (Save file). Every edit between revisions is in the change log (BOQ tab).</p>
        {err && <p className="note error">{err}</p>}
        {revs.length > 0 && (
          <table className="grid small">
            <thead><tr><th>Revision</th><th>Date</th><th>Description</th><th className="num">BOQ total</th></tr></thead>
            <tbody>{[...revs].reverse().map((r) => (
              <tr key={r.label}><td><b>{r.label}</b></td><td>{new Date(r.at).toLocaleDateString()}</td><td>{r.description}</td>
                <td className="num">{money(r.boq_total, cur)}</td></tr>
            ))}</tbody>
          </table>
        )}
      </Section>

      {revs.length > 0 ? (
        <Section title="Compare" aside={cmp && <button className="small" onClick={downloadCsv}>Download CSV</button>}>
          <div className="row-inline">
            <label className="small">From <select value={a} onChange={(e) => setA(e.target.value)}>
              {revs.map((r) => <option key={r.label} value={r.label}>{r.label}</option>)}</select></label>
            <label className="small">to <select value={b} onChange={(e) => setB(e.target.value)}>
              <option value={CURRENT}>Current design</option>
              {revs.map((r) => <option key={r.label} value={r.label}>{r.label}</option>)}</select></label>
          </div>
          {cmp && (
            <>
              <div className={`cmp-total ${cmp.boq.total_diff > 0 ? "up" : cmp.boq.total_diff < 0 ? "down" : ""}`}>
                BOQ {cmp.boq.total_diff >= 0 ? "+" : ""}{money(cmp.boq.total_diff, cur)}
                <span className="muted small"> {money(cmp.boq.total_a, cur)} → {money(cmp.boq.total_b, cur)}</span>
              </div>

              <h4>What changed</h4>
              {cmp.input_groups.length === 0 && <p className="muted small">No input changes.</p>}
              {cmp.input_groups.map((g: any) => (
                <div key={g.tab} className="small">
                  <b>{g.tab}</b>
                  <ul className="mono">{g.changes.slice(0, 30).map((c: any) => (
                    <li key={c.path}>{c.path}: {short(c.old)} → {short(c.new)}</li>))}</ul>
                </div>
              ))}

              <h4>Key results</h4>
              <table className="grid small">
                <thead><tr><th>Result</th><th className="num">{cmp.a}</th><th className="num">{cmp.b}</th><th className="num">Change</th></tr></thead>
                <tbody>{cmp.outputs.map((o: any) => {
                  const changed = o.diff ? Math.abs(o.diff) > 1e-9 : o.a !== o.b;
                  return (
                    <tr key={o.key} className={changed ? "chg" : ""}>
                      <td>{o.label}{o.unit && o.unit !== "DN" ? <span className="muted"> {o.unit}</span> : ""}</td>
                      <td className="num">{o.unit === "DN" ? `DN${o.a}` : val(o.a, o.unit, cur)}</td>
                      <td className="num">{o.unit === "DN" ? `DN${o.b}` : val(o.b, o.unit, cur)}</td>
                      <td className="num">{o.diff == null ? (changed ? "changed" : "") : !changed ? "" :
                        `${o.diff > 0 ? "+" : ""}${val(o.diff, o.unit, cur)}${o.pct != null ? ` (${o.pct > 0 ? "+" : ""}${o.pct.toFixed(1)} %)` : ""}`}</td>
                    </tr>);
                })}</tbody>
              </table>

              {(cmp.equipment.added.length + cmp.equipment.removed.length + cmp.equipment.changed.length) > 0 && (
                <>
                  <h4>Equipment</h4>
                  <ul className="small">
                    {cmp.equipment.added.map((e: any) => <li key={"a" + e.tag}><span className="badge">added</span> {e.tag}: {e.desc}</li>)}
                    {cmp.equipment.removed.map((e: any) => <li key={"r" + e.tag}><span className="badge sample">removed</span> {e.tag}: {e.desc}</li>)}
                    {cmp.equipment.changed.map((e: any) => <li key={"c" + e.tag}><b>{e.tag}</b>: {e.a} → {e.b}</li>)}
                  </ul>
                </>
              )}

              <h4>BOQ by section</h4>
              <table className="grid small">
                <thead><tr><th>Section</th><th className="num">{cmp.a}</th><th className="num">{cmp.b}</th><th className="num">Change</th></tr></thead>
                <tbody>{cmp.boq_sections.map((s: any) => (
                  <tr key={s.id} className={Math.abs(s.diff) > 0.005 ? "chg" : ""}><td>{s.label}</td><td className="num">{money(s.a, cur)}</td>
                    <td className="num">{money(s.b, cur)}</td><td className="num">{Math.abs(s.diff) > 0.005 ? money(s.diff, cur) : ""}</td></tr>
                ))}</tbody>
              </table>
              {cmp.boq.rows.length > 0 && (
                <details className="small">
                  <summary>{cmp.boq.rows.length} BOQ lines changed</summary>
                  <table className="grid small">
                    <thead><tr><th>Item</th><th className="num">Qty change</th><th className="num">Cost change</th></tr></thead>
                    <tbody>{cmp.boq.rows.map((r: any, i: number) => (
                      <tr key={i}><td>{r.description}</td><td className="num">{fmt(r.qty_diff, 1)}</td><td className="num">{money(r.amount_diff, cur)}</td></tr>
                    ))}</tbody>
                  </table>
                </details>
              )}
            </>
          )}
        </Section>
      ) : (
        <p className="muted small">Save a revision to compare later designs against it. The sample projects open with a revision history.</p>
      )}
    </>
  );
}

const short = (v: any) => {
  const s = JSON.stringify(v);
  return s && s.length > 40 ? s.slice(0, 37) + "…" : s;
};
