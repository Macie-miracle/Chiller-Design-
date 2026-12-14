import { useState } from "react";
import { NumField, Section, Segmented, Select } from "../components/Fields";
import { V } from "../components/Value";
import { useApp } from "../store";
import { fmt } from "../units";

/** Parse a CSV/TSV of hourly loads: either one kW column or "hour,kW". Accepts kW or TR via header. */
export function parseHourly(text: string): { kw: number[]; note: string } {
  const lines = text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  const head = lines[0].toLowerCase();
  const isTR = /\btr\b|ton/.test(head);
  const values: number[] = [];
  for (const l of lines) {
    const cells = l.split(/[,;\t]/).map((c) => c.trim());
    const n = Number(cells[cells.length - 1]);
    if (isFinite(n) && cells[cells.length - 1] !== "") values.push(isTR ? n * 3.516852842 : n);
  }
  return { kw: values, note: `${values.length} hourly values read${isTR ? " (converted from TR)" : ""}` };
}

export function LoadsTab() {
  const { state, info, update } = useApp();
  const [note, setNote] = useState("");
  if (!state || !info) return null;
  const l = state.model.loads;
  const types = Object.entries(info.building_types).map(([k, v]: [string, any]) => [k, v.label] as [string, string]);
  const bt = info.building_types[l.building_type];
  const hourly: number[] | null = l.hourly_kw;
  return (
    <>
      <Section title="Design load" aside={<V k="loads.peak_kw" />}>
        <Segmented path="loads.mode" label="Method" options={[["quick", "Quick estimate"], ["peak", "Peak from HAP/TRACE"], ["hourly", "Hourly profile"]]} />
        <Select path="loads.building_type" label="Building type" options={types} />
        {l.mode === "quick" && (
          <>
            <NumField path="loads.area_m2" label="Conditioned area" unit="m2" min={1} />
            <NumField path="loads.w_per_m2" label={`Load density (default ${bt?.w_per_m2} W/m²)`} unit="W/m2"
              hint="Leave empty to use the building-type default. Rule-of-thumb for concept only." />
          </>
        )}
        {l.mode === "peak" && (
          <>
            <NumField path="loads.peak_kw" label="Peak cooling load" unit="kW" min={1} />
          </>
        )}
        {l.mode === "hourly" && (
          <>
            <p className="small">Import a CSV or Excel-exported CSV with 8,760 rows: one load column, or hour and load.
              A header containing "TR" converts from tons. HAP and TRACE hourly exports can be saved to CSV this way.</p>
            <input type="file" accept=".csv,.txt,.tsv" onChange={async (e) => {
              const f = e.target.files?.[0];
              if (!f) return;
              const r = parseHourly(await f.text());
              setNote(r.note + (r.kw.length !== 8760 ? " — expected 8,760" : ""));
              if (r.kw.length) update("loads.hourly_kw", r.kw);
            }} />
            {note && <p className="note">{note}</p>}
            {hourly && <Sparkline values={hourly} />}
          </>
        )}
        <NumField path="loads.diversity" label="Diversity factor" unit="-" min={0.3} max={1.2} />
      </Section>
      <AhuList />
      <Section title="Results">
        <ul className="kv">
          <li><V k="loads.peak_kw" label /></li>
          <li><V k="loads.peak_tr" label /></li>
        </ul>
      </Section>
    </>
  );
}

function Sparkline({ values }: { values: number[] }) {
  const w = 520, h = 90;
  const step = Math.max(1, Math.floor(values.length / w));
  const pts: number[] = [];
  for (let i = 0; i < values.length; i += step) pts.push(Math.max(...values.slice(i, i + step)));
  const max = Math.max(...pts) || 1;
  const d = pts.map((v, i) => `${i === 0 ? "M" : "L"}${(i / (pts.length - 1)) * w},${h - (v / max) * (h - 6)}`).join("");
  return (
    <figure className="spark">
      <svg viewBox={`0 0 ${w} ${h}`} width="100%" height={h} role="img" aria-label="Hourly load profile">
        <path d={d} fill="none" stroke="var(--accent)" strokeWidth="1" />
      </svg>
      <figcaption className="muted small">Hourly load, peak {fmt(Math.max(...values), 0)} kW, Jan to Dec</figcaption>
    </figure>
  );
}

function AhuList() {
  const { state, update } = useApp();
  const [msg, setMsg] = useState("");
  if (!state) return null;
  const ahus: any[] = state.model.loads.ahus;
  const set = (i: number, k: string, v: unknown) => update("loads.ahus", ahus.map((a, j) => (j === i ? { ...a, [k]: v } : a)));
  const total = ahus.reduce((s, a) => s + Number(a.share || 0), 0);
  const even = (list: any[]) => list.map((a) => ({ ...a, share: Math.round((1 / list.length) * 1e6) / 1e6 }));
  return (
    <Section title="Air-handling units (coil branches)" aside={<span className={Math.abs(total - 1) > 0.02 ? "bad small" : "muted small"}>shares {fmt(total * 100, 1)} %</span>}>
      <p className="muted small">Each AHU is a coil branch on the chilled-water mains: the schematic, hydraulic network, simulation and BOQ
        (one control valve each) use these IDs. An AHU can carry its own 8,760-h profile for coincident-peak analysis.</p>
      <table className="grid small">
        <thead><tr><th>ID</th><th>Share %</th><th>Outdoor air %</th><th>Room °C</th><th>Room RH %</th><th>Branch m</th><th>Profile</th><th /></tr></thead>
        <tbody>{ahus.map((a, i) => (
          <tr key={i}>
            <td><input type="text" value={a.id} style={{ width: 70 }} onChange={(e) => set(i, "id", e.target.value.replace(/[^A-Za-z0-9-]/g, ""))} /></td>
            <td><input type="number" value={fmt(a.share * 100, 1).replace(/,/g, "")} style={{ width: 60 }} onChange={(e) => set(i, "share", Number(e.target.value) / 100)} /></td>
            <td><input type="number" value={Math.round(a.oa_fraction * 100)} style={{ width: 55 }} onChange={(e) => set(i, "oa_fraction", Number(e.target.value) / 100)} /></td>
            <td><input type="number" value={a.room_c} style={{ width: 55 }} onChange={(e) => set(i, "room_c", Number(e.target.value))} /></td>
            <td><input type="number" value={Math.round(a.room_rh * 100)} style={{ width: 55 }} onChange={(e) => set(i, "room_rh", Number(e.target.value) / 100)} /></td>
            <td><input type="number" value={a.branch_m} style={{ width: 55 }} onChange={(e) => set(i, "branch_m", Number(e.target.value))} /></td>
            <td>{a.hourly_kw ? <>{a.hourly_kw.length} h <button className="small icon" aria-label="Remove profile" onClick={() => set(i, "hourly_kw", null)}>×</button></> :
              <input type="file" accept=".csv,.txt,.tsv" aria-label={`Profile for ${a.id}`} onChange={async (e) => {
                const f = e.target.files?.[0]; if (!f) return; e.target.value = "";
                const r = parseHourly(await f.text());
                setMsg(`${a.id}: ${r.note}`);
                if (r.kw.length >= 8760) set(i, "hourly_kw", r.kw.slice(0, 8760));
              }} />}</td>
            <td><button className="small icon" aria-label={`Remove ${a.id}`} disabled={ahus.length < 2}
              onClick={() => update("loads.ahus", even(ahus.filter((_, j) => j !== i)))}>×</button></td>
          </tr>))}</tbody>
      </table>
      <button className="small" onClick={() => update("loads.ahus", even([...ahus, { ...ahus[ahus.length - 1], id: `AHU-${ahus.length + 1}`, hourly_kw: null }]))}>+ Add AHU</button>
      <button className="small" onClick={() => update("loads.ahus", even(ahus))}>Split load evenly</button>
      {msg && <p className="note">{msg}</p>}
    </Section>
  );
}
