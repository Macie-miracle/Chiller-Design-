import { useEffect, useMemo, useRef, useState } from "react";
import { NumField, Section, Select, TextField } from "../components/Fields";
import { engine } from "../engine/client";
import { sessionId, useApp } from "../store";

function saveBlob(data: BlobPart, name: string, type: string) {
  const url = URL.createObjectURL(new Blob([data], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

function b64bytes(b64: string): Uint8Array<ArrayBuffer> {
  const bin = atob(b64);
  const out = new Uint8Array(new ArrayBuffer(bin.length));
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

type Sheet = { code: string; number: string; title: string; size: string };

/** Drawings generated from the live model: preview, title block settings, PDF / DXF / SVG / IFC export. */
export function DrawingsTab() {
  const { state } = useApp();
  const [index, setIndex] = useState<{ sheets: Sheet[]; room: any; layers: { name: string; desc: string }[] } | null>(null);
  const [code, setCode] = useState("M-001");
  const [preview, setPreview] = useState<{ svg: string; scale: string; size: string; number: string; notes: string[] } | null>(null);
  const [zoom, setZoom] = useState(1);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const req = useRef(0);
  const name = (state?.model.meta.name || "project").replace(/[^\w.-]+/g, "_");

  // regenerate whenever the design or the drawing settings change
  useEffect(() => {
    if (!state) return;
    const id = ++req.current;
    const t = window.setTimeout(async () => {
      try {
        const idx = await engine.drawingsIndex(sessionId.current);
        if (id !== req.current) return;
        setIndex(idx);
        const c = idx.sheets.some((s: Sheet) => s.code === code) ? code : idx.sheets[0]?.code;
        if (c !== code) setCode(c);
        const p = await engine.drawingSvg(sessionId.current, c);
        if (id === req.current) { setPreview(p); setErr(""); }
      } catch (e) { setErr(String((e as Error).message)); }
    }, 250);
    return () => window.clearTimeout(t);
  }, [state, code]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = async (label: string, fn: () => Promise<void>) => {
    setBusy(label);
    try { await fn(); setErr(""); } catch (e) { setErr(String((e as Error).message)); } finally { setBusy(""); }
  };
  const src = useMemo(() => (preview ? URL.createObjectURL(new Blob([preview.svg], { type: "image/svg+xml" })) : ""), [preview]);
  useEffect(() => () => { if (src) URL.revokeObjectURL(src); }, [src]);
  if (!state) return null;
  const sheet = index?.sheets.find((s) => s.code === code);

  return (
    <>
      <Section title="Drawings" aside={
        <span className="inline-fields">
          <button className="primary" disabled={!!busy} onClick={() => run("pdf", async () =>
            saveBlob(b64bytes(await engine.drawingsPdf(sessionId.current)), `${name} drawings.pdf`, "application/pdf"))}>
            {busy === "pdf" ? "Preparing…" : "PDF set (all sheets)"}</button>
        </span>}>
        <p className="muted small">Every sheet is generated from the same model as the calculations and the BOQ: change the design and the
          drawings follow. Tags, pipe sizes and equipment data match the schedules, the points list and the quantities.</p>
        <div className="sheet-list" role="tablist">
          {index?.sheets.map((s) => (
            <button key={s.code} role="tab" aria-selected={s.code === code} className={s.code === code ? "on" : ""}
              onClick={() => setCode(s.code)}><b>{s.number}</b><span>{s.title}</span></button>
          ))}
        </div>
        <div className="inline-fields">
          <button className="small" disabled={!!busy || !preview} onClick={() => run("pdf1", async () =>
            saveBlob(b64bytes(await engine.drawingsPdf(sessionId.current, [code])), `${preview!.number}.pdf`, "application/pdf"))}>PDF (this sheet)</button>
          <button className="small" disabled={!!busy} onClick={() => run("dxf", async () =>
            saveBlob(await engine.drawingDxf(sessionId.current, code), `${preview?.number || code}.dxf`, "application/dxf"))}>DXF (this sheet)</button>
          <button className="small" disabled={!!busy} onClick={() => run("zip", async () =>
            saveBlob(b64bytes(await engine.drawingsDxfZip(sessionId.current)), `${name} DXF.zip`, "application/zip"))}>DXF (all, zip)</button>
          <button className="small" disabled={!preview} onClick={() => saveBlob(preview!.svg, `${preview!.number}.svg`, "image/svg+xml")}>SVG</button>
          <button className="small" disabled={!!busy} onClick={() => run("ifc", async () =>
            saveBlob(await engine.modelIfc(sessionId.current), `${name}.ifc`, "application/x-step"))}>{busy === "ifc" ? "Preparing…" : "IFC model (3D)"}</button>
          {busy && <span className="muted small">Generating {busy.toUpperCase()}…</span>}
        </div>
        {err && <p className="note error">{err}</p>}
      </Section>

      {preview && (
        <section className="card drawing-card">
          <div className="card-head">
            <h3>{preview.number} · {sheet?.title}</h3>
            <span className="inline-fields small">
              <span className="muted">Scale {preview.scale} on {preview.size}</span>
              <span className="seg small">
                <button className={zoom === 1 ? "on" : ""} onClick={() => setZoom(1)}>Fit</button>
                <button className={zoom === 2 ? "on" : ""} onClick={() => setZoom(2)}>200 %</button>
                <button className={zoom === 4 ? "on" : ""} onClick={() => setZoom(4)}>400 %</button>
              </span>
            </span>
          </div>
          <div className="drawing-view">
            <img src={src} alt={`${preview.number} ${sheet?.title ?? ""}`} style={{ width: `${zoom * 100}%` }} />
          </div>
          {preview.notes?.some((n) => n.startsWith("Smallest lettering")) && (
            <p className="note warn">{preview.notes.find((n) => n.startsWith("Smallest lettering"))}</p>
          )}
        </section>
      )}

      <Section title="Title block and sheets">
        <Select path="drawings.sheet_size" label="Sheet size (ISO 216, landscape)" options={[["A0", "A0"], ["A1", "A1"], ["A2", "A2"], ["A3", "A3"], ["A4", "A4"]]} />
        <TextField path="drawings.company" label="Company" />
        <TextField path="drawings.project_number" label="Project number" />
        <TextField path="drawings.prefix" label="Drawing number prefix" />
        <TextField path="drawings.drawn_by" label="Drawn by" />
        <TextField path="drawings.checked_by" label="Checked by" />
        <TextField path="drawings.approved_by" label="Approved by" />
        <TextField path="drawings.status" label="Status" />
        <NumField path="drawings.floor_height_m" label="Floor-to-floor height (riser)" unit="m" min={2.5} />
        <p className="muted small">The revision table prints the revisions saved in the BOQ tab. Layers follow an ISO 13567-style standard:</p>
        <ul className="layer-list small">{index?.layers.map((l) => <li key={l.name}><span className="mono">{l.name}</span> {l.desc}</li>)}</ul>
      </Section>
      {index?.room && (
        <p className="muted small">Plant room (indicative): {index.room.w.toFixed(1)} × {index.room.d.toFixed(1)} m, clear height {index.room.h.toFixed(1)} m.
          Pump, tank, panel and tower footprints are GENERIC_SAMPLE estimates; chiller sizes come from the selected catalogue item.</p>
      )}
    </>
  );
}
