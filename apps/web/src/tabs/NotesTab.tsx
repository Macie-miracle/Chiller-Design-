import { useState } from "react";
import { Section } from "../components/Fields";
import { engine } from "../engine/client";
import { sessionId, useApp } from "../store";

type Style = "report" | "mathcad" | "matlab";
const STYLES: [Style, string][] = [["report", "Report"], ["mathcad", "Mathcad"], ["matlab", "MATLAB"]];

/** Calculation notes generated from the live model: report (HTML / Word / PDF), Mathcad worksheet or MATLAB script. */
export function NotesTab() {
  const { state, runs } = useApp();
  const [style, setStyle] = useState<Style>("report");
  const [doc, setDoc] = useState("");
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState("");
  const name = (state?.model.meta.name || "project").replace(/[^\w.-]+/g, "_");
  const save = (text: string, file: string, type: string) => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type }));
    a.download = file;
    a.click();
  };
  const fmtOf = (s: Style) => (s === "report" ? "html" : `${s}_html`);
  const build = async (s: Style = style) => {
    setBusy(true);
    try { setDoc(await engine.calcNotes(sessionId.current, fmtOf(s))); } finally { setBusy(false); }
  };
  const pick = (s: Style) => { setStyle(s); setCopied(""); if (doc) build(s); };
  const copy = async () => {
    const text = await engine.calcNotes(sessionId.current, style === "matlab" ? "m" : "mathcad_text");
    try { await navigator.clipboard.writeText(text); setCopied("Copied"); } catch { setCopied("Copy blocked by the browser; use Export"); }
  };
  // MATLAB runs a script by its file name, so that name must be a valid identifier (letter first, <= 63 chars).
  const mName = `calc_${name.replace(/[^A-Za-z0-9]+/g, "_")}`.replace(/_+$/, "").slice(0, 60);
  const mathFile = style === "matlab" ? `${mName}.m` : `${name}-calc.xmcd`;
  return (
    <>
      <Section title="Calculation notes" aside={<button className="primary" onClick={() => build()} disabled={busy}>{busy ? "Building…" : doc ? "Refresh" : "Build notes"}</button>}>
        <div className="seg" role="tablist" aria-label="Notes style">
          {STYLES.map(([k, l]) => <button key={k} className={style === k ? "on" : ""} aria-pressed={style === k} onClick={() => pick(k)}>{l}</button>)}
        </div>
        {style === "report" && (
          <p className="muted small">Every number with its formula, inputs, sources and reference; equipment and pipe schedules; and the record of each
            simulation run in this session (assumptions, units, curve sources, model version). Runs included: {Object.keys(runs).join(", ") || "none yet"}.
            Run the verification in the Simulation tab to add it.</p>
        )}
        {style === "mathcad" && (
          <p className="muted small">Worksheet layout: inputs defined with units, then the equations, then the results with the engine value beside
            each. Export writes a Mathcad worksheet (.xmcd, the Mathcad 14/15 format; Mathcad Prime opens it through its XMCD converter and saves it
            as .mcdx). Copy gives the same lines as text in Mathcad typing order (":" for :=, "." for a subscript).</p>
        )}
        {style === "matlab" && (
          <p className="muted small">A commented script for MATLAB or GNU Octave. Units are constants (kW = 1e3 and so on) so each line reads like the
            hand calculation; at the end the script checks every result against the ChillerDesign engine and stops with an error if one differs.
            Copy and paste it into the MATLAB editor, or export the .m file.</p>
        )}
        {doc && (
          <div className="inline-fields">
            {style === "report" ? (
              <>
                <button className="small" onClick={() => save(doc, `${name}-calc-notes.html`, "text/html")}>Download HTML</button>
                <button className="small" onClick={async () => save(await engine.calcNotes(sessionId.current, "doc"), `${name}-calc-notes.doc`, "application/msword")}>Download for Word (.doc)</button>
                <button className="small" onClick={() => {
                  const w = window.open("", "_blank");
                  if (w) { w.document.write(doc); w.document.close(); w.focus(); w.print(); }
                }}>Print / save as PDF</button>
              </>
            ) : (
              <>
                <button className="small" onClick={copy}>Copy for {style === "matlab" ? "MATLAB" : "Mathcad"}</button>
                <button className="small" onClick={async () => save(await engine.calcNotes(sessionId.current, style === "matlab" ? "m" : "xmcd"), mathFile,
                  style === "matlab" ? "text/x-matlab" : "application/xml")}>Export {style === "matlab" ? "MATLAB (.m)" : "Mathcad (.xmcd)"}</button>
                {copied && <span className="small muted" role="status">{copied}</span>}
              </>
            )}
          </div>
        )}
      </Section>
      {doc && <iframe className="notes-frame" title="Calculation notes preview" srcDoc={doc} sandbox="allow-same-origin allow-modals" />}
    </>
  );
}
