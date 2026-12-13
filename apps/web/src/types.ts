export type Trace = {
  key: string; label: string; value: any; unit: string; formula: string; reference: string; notes: string;
  sample_data: boolean; inputs: Record<string, { value: any; unit: string; description: string }>;
};
export type Warn = { code: string; severity: "info" | "warning" | "error"; target: string; message: string; fix: string };
export type Results = { data: Record<string, any>; traces: Record<string, Trace>; warnings: Warn[] };
export type LogEntry = {
  at: string; note: string; changes: { path: string; old: any; new: any }[];
  boq_total_before: number; boq_total_after: number; recomputed: string[];
};
export type State = {
  session: string; model: any; results: Results; changed: string[]; recomputed: string[]; log: LogEntry[];
  revisions: { label: string; at: string; description: string; boq_total: number }[];
};
export type Option = {
  name: string; plant: any; chiller: string; capex: number; plant_kw_per_tr: number; annual_kwh: number;
  annual_cost: number; lcc: number; footprint_m2: number; iplv: number; warnings: number; rank: Record<string, number>;
};
export type BrandRow = {
  brand: string; name: string; data_loaded: boolean; chiller?: string; capex?: number; plant_kw_per_tr?: number;
  iplv?: number; lcc?: number; footprint_m2?: number; sample_data?: boolean; note?: string;
};
