// Display-only unit conversion. The engine always works in SI; inputs are converted back.
export type UnitPrefs = { system: "SI" | "IP"; capacity: "TR" | "kW" };

const KW_PER_TR = 3.516852842;

type Conv = { unit: string; f: (x: number) => number; g: (y: number) => number };

const IP: Record<string, Conv> = {
  "L/s": { unit: "gpm", f: (x) => x * 15.850323, g: (y) => y / 15.850323 },
  "m3/h": { unit: "gpm", f: (x) => x * 4.402868, g: (y) => y / 4.402868 },
  m: { unit: "ft", f: (x) => x / 0.3048, g: (y) => y * 0.3048 },
  mm: { unit: "in", f: (x) => x / 25.4, g: (y) => y * 25.4 },
  kPa: { unit: "ft wc", f: (x) => (x * 1000) / 2989.067, g: (y) => (y * 2989.067) / 1000 },
  "Pa/m": { unit: "ft/100 ft", f: (x) => (x / 9806.65) * 100, g: (y) => (y * 9806.65) / 100 },
  "m/s": { unit: "fps", f: (x) => x / 0.3048, g: (y) => y * 0.3048 },
  degC: { unit: "°F", f: (x) => (x * 9) / 5 + 32, g: (y) => ((y - 32) * 5) / 9 },
  K: { unit: "°F", f: (x) => (x * 9) / 5, g: (y) => (y * 5) / 9 },
  m3: { unit: "gal", f: (x) => x * 264.172, g: (y) => y / 264.172 },
  L: { unit: "gal", f: (x) => x * 0.264172, g: (y) => y / 0.264172 },
  m2: { unit: "ft²", f: (x) => x * 10.7639, g: (y) => y / 10.7639 },
  "W/m2": { unit: "Btu/h·ft²", f: (x) => x * 0.316998, g: (y) => y / 0.316998 },
};

function conv(unit: string, p: UnitPrefs): Conv | null {
  if (unit === "kW" && p.capacity === "TR") return { unit: "TR", f: (x) => x / KW_PER_TR, g: (y) => y * KW_PER_TR };
  if (p.system === "IP" && IP[unit]) return IP[unit];
  return null;
}

export function convert(value: number, unit: string, p: UnitPrefs): { value: number; unit: string } {
  const c = conv(unit, p);
  return c ? { value: c.f(value), unit: c.unit } : { value, unit: prettyUnit(unit) };
}

export function unconvert(value: number, unit: string, p: UnitPrefs): number {
  const c = conv(unit, p);
  return c ? c.g(value) : value;
}

export function fmt(x: number, digits?: number): string {
  if (typeof x !== "number" || !isFinite(x)) return String(x ?? "–");
  const a = Math.abs(x);
  const d = digits ?? (a >= 1000 ? 0 : a >= 10 ? 1 : a >= 1 ? 2 : 3);
  return x.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
}

export function money(x: number, cur = "USD"): string {
  return x.toLocaleString("en-US", { style: "currency", currency: cur, maximumFractionDigits: 0 });
}

export const prettyUnit = (u: string) =>
  u.replace(/^kWe$/, "kW").replace("kg/m3", "kg/m³").replace("m3/h", "m³/h").replace(/\bm3\b/, "m³").replace("degC", "°C")
    .replace("W/m2", "W/m²").replace(/\bm2\b/, "m²").replace("m/s2", "m/s²");
