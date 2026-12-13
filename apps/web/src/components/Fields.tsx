import { useEffect, useState, type ReactNode } from "react";
import { get, useApp } from "../store";
import { convert, fmt, unconvert } from "../units";

export function Row({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="row">
      <span className="row-label">{label}{hint && <span className="hint" title={hint}>?</span>}</span>
      <span className="row-input">{children}</span>
    </label>
  );
}

/** Numeric input bound to a model path. ``unit`` is the SI unit stored in the model. */
export function NumField({ path, label, unit = "", min, max, step, hint, scale = 1, digits }: {
  path: string; label: string; unit?: string; min?: number; max?: number; step?: number; hint?: string;
  scale?: number; digits?: number;
}) {
  const { state, update, prefs } = useApp();
  const raw = get(state?.model, path);
  const shown = raw == null ? null : convert(Number(raw) * scale, unit, prefs);
  const [text, setText] = useState("");
  useEffect(() => { setText(shown == null ? "" : fmt(shown.value, digits ?? 2).replace(/,/g, "")); },
    [raw, prefs.system, prefs.capacity]); // eslint-disable-line react-hooks/exhaustive-deps
  const commit = (s: string) => {
    if (s.trim() === "") return;
    const n = Number(s);
    if (!isFinite(n)) return;
    let si = unconvert(n, unit, prefs) / scale;
    if (min != null) si = Math.max(min, si);
    if (max != null) si = Math.min(max, si);
    if (si !== raw) update(path, si);
  };
  return (
    <Row label={label} hint={hint}>
      <input type="number" value={text} step={step ?? "any"} onChange={(e) => setText(e.target.value)}
        onBlur={(e) => commit(e.target.value)} onKeyDown={(e) => e.key === "Enter" && commit((e.target as HTMLInputElement).value)} />
      <span className="unit">{shown?.unit ?? unit}</span>
    </Row>
  );
}

export function TextField({ path, label }: { path: string; label: string }) {
  const { state, update } = useApp();
  const raw = get(state?.model, path) ?? "";
  const [text, setText] = useState(raw);
  useEffect(() => setText(raw), [raw]);
  return (
    <Row label={label}>
      <input type="text" value={text} onChange={(e) => setText(e.target.value)} onBlur={() => text !== raw && update(path, text)} />
    </Row>
  );
}

export function Select({ path, label, options, hint }: {
  path: string; label: string; options: [string, string][]; hint?: string;
}) {
  const { state, update } = useApp();
  const raw = get(state?.model, path);
  return (
    <Row label={label} hint={hint}>
      <select value={raw ?? ""} onChange={(e) => update(path, e.target.value === "" ? null : e.target.value)}>
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </Row>
  );
}

export function Segmented({ path, options, label }: { path: string; options: [any, string][]; label?: string }) {
  const { state, update } = useApp();
  const raw = get(state?.model, path);
  const el = (
    <span className="seg" role="radiogroup">
      {options.map(([v, l]) => (
        <button key={String(v)} role="radio" aria-checked={raw === v} className={raw === v ? "on" : ""}
          onClick={(e) => { e.preventDefault(); update(path, v); }}>{l}</button>
      ))}
    </span>
  );
  return label ? <Row label={label}>{el}</Row> : el;
}

export function Check({ path, label }: { path: string; label: string }) {
  const { state, update } = useApp();
  const raw = !!get(state?.model, path);
  return (
    <Row label={label}>
      <input type="checkbox" checked={raw} onChange={(e) => update(path, e.target.checked)} />
    </Row>
  );
}

export function Section({ title, children, aside }: { title: string; children: ReactNode; aside?: ReactNode }) {
  return (
    <section className="card">
      <div className="card-head"><h3>{title}</h3>{aside}</div>
      {children}
    </section>
  );
}
