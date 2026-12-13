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
            <NumField path="loads.eflh" label={`Equivalent full-load hours (default ${bt?.eflh})`} unit="h/yr" />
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
      <Section title="Results">
        <ul className="kv">
          <li><V k="loads.peak_kw" label /></li>
          <li><V k="loads.peak_tr" label /></li>
          <li><V k="loads.eflh" label /></li>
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
