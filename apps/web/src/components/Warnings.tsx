import { useApp } from "../store";

export function Warnings() {
  const { state, explain } = useApp();
  if (!state) return null;
  const ws = state.results.warnings;
  if (!ws.length) return <div className="warnings ok">No design warnings.</div>;
  const order = { error: 0, warning: 1, info: 2 } as const;
  return (
    <div className="warnings">
      {[...ws].sort((a, b) => order[a.severity] - order[b.severity]).map((w, i) => (
        <div key={i} className={`warn-item ${w.severity}`}>
          <span className="sev">{w.severity === "error" ? "Error" : w.severity === "warning" ? "Warning" : "Note"}</span>
          <span>{w.message}{w.fix && <span className="fix"> Fix: {w.fix}</span>}</span>
          {state.results.traces[w.target + ".size"] && (
            <button className="link" onClick={() => explain(w.target + ".size")}>Explain</button>
          )}
        </div>
      ))}
    </div>
  );
}
