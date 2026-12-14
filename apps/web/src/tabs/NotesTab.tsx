import { useState } from "react";
import { Section } from "../components/Fields";
import { engine } from "../engine/client";
import { sessionId, useApp } from "../store";

/** Calculation notes generated from the live model and the runs done in this session. */
export function NotesTab() {
  const { state, runs } = useApp();
  const [doc, setDoc] = useState("");
  const [busy, setBusy] = useState(false);
  const name = (state?.model.meta.name || "project").replace(/[^\w.-]+/g, "_");
  const save = (text: string, ext: string, type: string) => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type }));
    a.download = `${name}-calc-notes.${ext}`;
    a.click();
  };
  const build = async () => { setBusy(true); try { setDoc(await engine.calcNotes(sessionId.current)); } finally { setBusy(false); } };
  return (
    <>
      <Section title="Calculation notes" aside={<button className="primary" onClick={build} disabled={busy}>{busy ? "Building…" : doc ? "Refresh" : "Build notes"}</button>}>
        <p className="muted small">Every number with its formula, inputs, sources and reference; equipment and pipe schedules; and the record of each
          simulation run in this session (assumptions, units, curve sources, model version). Runs included: {Object.keys(runs).join(", ") || "none yet"}.
          Run the verification in the Simulation tab to add it.</p>
        {doc && (
          <div className="inline-fields">
            <button className="small" onClick={() => save(doc, "html", "text/html")}>Download HTML</button>
            <button className="small" onClick={async () => save(await engine.calcNotes(sessionId.current, "doc"), "doc", "application/msword")}>Download for Word (.doc)</button>
            <button className="small" onClick={() => {
              const w = window.open("", "_blank");
              if (w) { w.document.write(doc); w.document.close(); w.focus(); w.print(); }
            }}>Print / save as PDF</button>
          </div>
        )}
      </Section>
      {doc && <iframe className="notes-frame" title="Calculation notes preview" srcDoc={doc} sandbox="allow-same-origin allow-modals" />}
    </>
  );
}
