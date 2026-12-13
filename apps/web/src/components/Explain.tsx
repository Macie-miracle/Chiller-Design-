import { useApp } from "../store";
import { convert, fmt, prettyUnit } from "../units";

export function Explain() {
  const { state, explaining, explain, prefs } = useApp();
  if (!explaining || !state) return null;
  const t = state.results.traces[explaining];
  if (!t) return null;
  const main = typeof t.value === "number" ? convert(t.value, t.unit, prefs) : null;
  return (
    <aside className="explain" role="dialog" aria-label="How this number was calculated">
      <header>
        <div>
          <div className="muted small">Explain this number</div>
          <h3>{t.label}</h3>
        </div>
        <button className="icon" onClick={() => explain(null)} aria-label="Close">✕</button>
      </header>
      <div className="explain-value">
        {main ? <>{fmt(main.value)} <span className="unit">{main.unit}</span></> : String(t.value)}
        {main && main.unit !== prettyUnit(t.unit) && t.unit && (
          <span className="muted small"> ({fmt(t.value)} {prettyUnit(t.unit)})</span>
        )}
      </div>
      {t.sample_data && <div className="note warn">Uses GENERIC_SAMPLE data: illustrative, not a manufacturer's product.</div>}
      <h4>Formula</h4>
      <pre className="formula">{t.formula}</pre>
      <h4>Inputs</h4>
      <table className="grid">
        <tbody>
          {Object.entries(t.inputs).map(([sym, i]) => (
            <tr key={sym}>
              <td className="mono">{sym}</td>
              <td className="num">{typeof i.value === "number" ? fmt(i.value) : String(i.value)}</td>
              <td>{prettyUnit(i.unit)}</td>
              <td className="muted">{i.description}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <h4>Reference</h4>
      <p>{t.reference}</p>
      {t.notes && <p className="muted">{t.notes}</p>}
      <p className="muted small mono">{t.key}</p>
    </aside>
  );
}
