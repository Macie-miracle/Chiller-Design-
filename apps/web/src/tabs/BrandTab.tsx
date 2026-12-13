import { useState } from "react";
import { engine } from "../engine/client";
import { NumField, Section, Select } from "../components/Fields";
import { useApp } from "../store";
import { fmt, money } from "../units";
import type { BrandRow } from "../types";

export function BrandTab() {
  const { state, info, refreshInfo, update } = useApp();
  const [rows, setRows] = useState<BrandRow[] | null>(null);
  const [msg, setMsg] = useState("");
  const [newBrand, setNewBrand] = useState("");
  if (!state || !info) return null;
  const eq: any[] = info.brands.equipment;
  const bms: any[] = info.brands.bms;
  const opt = (list: any[]) => list.map((b) => [b.id, `${b.name}${b.data_loaded ? "" : " (no data loaded)"}`] as [string, string]);
  const cur = eq.find((b) => b.id === state.model.brands.equipment);

  const importFile = async (f: File) => {
    try {
      const pkg = JSON.parse(await f.text());
      const r = await engine.importLibrary(pkg);
      if (r.errors.length) setMsg("Import refused: " + r.errors.slice(0, 6).join("; "));
      else {
        setMsg(`Loaded ${r.loaded} chiller models for brand '${pkg.manifest.brand}'.`);
        await refreshInfo();
        update("brands.equipment", pkg.manifest.brand);
      }
    } catch (e) {
      setMsg("Could not read the file: " + (e as Error).message);
    }
  };

  return (
    <>
      <Section title="Equipment and controls brands">
        <Select path="brands.equipment" label="Equipment brand" options={opt(eq)} />
        <Select path="brands.overrides.chillers" label="Chillers (override)" options={[["", "Same as equipment brand"], ...opt(eq)]} />
        <Select path="brands.overrides.pumps" label="Pumps (override)" options={[["", "Same as equipment brand"], ...opt(eq)]}
          hint="Pump selection uses generic efficiency until a pump catalog import is added." />
        <Select path="brands.bms" label="Controls / BMS brand" options={opt(bms)} />
        {cur && !cur.data_loaded && (
          <p className="note warn">No catalog data is loaded for {cur.name}. The design uses clearly labelled generic sample
            data until you import the manufacturer's catalog or AHRI certified data below.</p>
        )}
        <p className="note">Brand-neutral (generic) data is illustrative sample data, not any manufacturer's product.
          The app never invents manufacturer performance data.</p>
      </Section>

      <Section title="Load manufacturer data">
        <p className="small">Import a catalog package (JSON) in the documented format: a manifest with brand, source type,
          source reference and issue date, and one row per chiller with AHRI part-load points. See
          <a href="https://github.com/Macie-miracle/chiller-design-/blob/main/libraries/schema/README.md" target="_blank" rel="noreferrer"> the import format</a>
          {" "}and the <a href="./examples/example-catalog.json" download>example file</a>.</p>
        <input type="file" accept=".json,application/json" onChange={(e) => e.target.files?.[0] && importFile(e.target.files[0])} />
        <div className="row-inline">
          <input type="text" placeholder="Custom brand name" value={newBrand} onChange={(e) => setNewBrand(e.target.value)} />
          <button onClick={async () => { if (!newBrand.trim()) return; await engine.addBrand(newBrand.trim()); setNewBrand(""); await refreshInfo(); }}>
            Add custom brand</button>
        </div>
        {msg && <p className="note">{msg}</p>}
      </Section>

      <Section title="Brand comparison" aside={<button onClick={async () => setRows(await engine.compareBrands(state.session))}>Compare brands</button>}>
        {rows ? (
          <table className="grid">
            <thead><tr><th>Brand</th><th>Chiller</th><th className="num">Capex</th><th className="num">Plant kW/TR</th>
              <th className="num">IPLV</th><th className="num">Lifecycle cost</th><th className="num">Footprint m²</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.brand}>
                  <td>{r.name}{r.sample_data && <span className="badge sample">sample</span>}</td>
                  {r.data_loaded ? (
                    <>
                      <td>{r.chiller}</td><td className="num">{money(r.capex!)}</td><td className="num">{fmt(r.plant_kw_per_tr!, 3)}</td>
                      <td className="num">{fmt(r.iplv!, 3)}</td><td className="num">{money(r.lcc!)}</td><td className="num">{fmt(r.footprint_m2!, 0)}</td>
                    </>
                  ) : <td colSpan={6} className="muted">{r.note ?? "No data loaded. Import a catalog to compare."}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        ) : <p className="muted small">Evaluates the current design once per brand that has data loaded.</p>}
      </Section>
    </>
  );
}

export function ProjectTab() {
  const { state, update, expert } = useApp();
  if (!state) return null;
  const p = state.model.project;
  const codes: string[] = p.codes;
  const all = ["ASHRAE 90.1-2022", "AHRI 550/590", "ASHRAE Guideline 36"];
  const local = codes.filter((c) => !all.includes(c)).join(", ");
  return (
    <>
      <Section title="Project">
        <TextRow path="meta.name" label="Project name" />
        <TextRow path="meta.client" label="Client" />
        <TextRow path="meta.engineer" label="Engineer" />
      </Section>
      <Section title="Location and design conditions">
        <TextRow path="project.location.city" label="City" />
        <TextRow path="project.location.country" label="Country" />
        <NumField path="project.location.design_db_c" label="Design dry-bulb" unit="degC" />
        <NumField path="project.location.design_wb_c" label="Design wet-bulb" unit="degC"
          hint="Use the ASHRAE climatic design conditions for the site (0.4 % evaporation WB is common for towers)." />
        <p className="muted small">8,760-hour EPW weather files arrive with the Phase 3 simulation.</p>
      </Section>
      <Section title="Codes">
        {all.map((c) => (
          <label key={c} className="row"><span className="row-label">{c}</span>
            <input type="checkbox" checked={codes.includes(c)}
              onChange={(e) => update("project.codes", e.target.checked ? [...codes, c] : codes.filter((x) => x !== c))} /></label>
        ))}
        <label className="row"><span className="row-label">Local code</span>
          <input type="text" defaultValue={local} placeholder="e.g. Cambodian building regulations"
            onBlur={(e) => update("project.codes", [...codes.filter((c) => all.includes(c)), ...e.target.value.split(",").map((s) => s.trim()).filter(Boolean)])} /></label>
      </Section>
      <Section title="Currency and electricity tariff">
        <TextRow path="project.currency" label="Currency" />
        {p.tariff.periods.map((per: any, i: number) => (
          <div key={i} className="row-inline">
            <span className="row-label">{per.name}</span>
            <NumField path={`project.tariff.periods.${i}.rate`} label="Rate" unit={`${p.currency}/kWh`} />
            <NumField path={`project.tariff.periods.${i}.share_of_cooling`} label="Share of cooling" unit="%" scale={100} digits={0} />
          </div>
        ))}
        <NumField path="project.tariff.demand_charge_per_kw_month" label="Demand charge" unit={`${p.currency}/kW·month`} />
        {p.tariff.placeholder && (
          <p className="note warn">Tariff values are placeholders. Enter your utility's time-of-use rates and demand charge.
            <button className="link" onClick={() => update("project.tariff.placeholder", false)}>These are my real rates</button></p>
        )}
        {expert && (
          <>
            <NumField path="project.economics.years" label="Study period" unit="years" />
            <NumField path="project.economics.discount_rate" label="Discount rate" unit="%" scale={100} />
            <NumField path="project.economics.maintenance_pct_capex" label="Maintenance per year" unit="% of capex" scale={100} />
          </>
        )}
      </Section>
    </>
  );
}

function TextRow({ path, label }: { path: string; label: string }) {
  const { state, update } = useApp();
  const v = path.split(".").reduce((o: any, k) => o?.[k], state?.model) ?? "";
  return (
    <label className="row"><span className="row-label">{label}</span>
      <input type="text" defaultValue={v} key={v} onBlur={(e) => e.target.value !== v && update(path, e.target.value)} /></label>
  );
}
