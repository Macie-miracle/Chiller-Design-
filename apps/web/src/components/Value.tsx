import { useApp } from "../store";
import { convert, fmt } from "../units";

/** A calculated value. Click it to see how it was calculated. */
export function V({ k, digits, label }: { k: string; digits?: number; label?: boolean }) {
  const { state, prefs, explain, flash } = useApp();
  const t = state?.results.traces[k];
  if (!t) return <span className="muted">–</span>;
  let text: string;
  let unit = "";
  if (typeof t.value === "number") {
    const c = convert(t.value, t.unit, prefs);
    text = fmt(c.value, digits);
    unit = c.unit;
  } else {
    text = String(t.value);
  }
  return (
    <button className={`val ${flash.has(k) ? "flash" : ""}`} onClick={() => explain(k)} title="Explain this number">
      {label && <span className="val-label">{t.label}: </span>}
      <b>{text}</b> {unit && <span className="unit">{unit}</span>}
      {t.sample_data && <span className="badge sample" title="Uses generic sample data">S</span>}
    </button>
  );
}

/** A plain SI number converted for display (for values that have no trace of their own). */
export function Num({ v, unit, digits }: { v: number; unit: string; digits?: number }) {
  const { prefs } = useApp();
  const c = convert(v, unit, prefs);
  return <span>{fmt(c.value, digits)} <span className="unit">{c.unit}</span></span>;
}
