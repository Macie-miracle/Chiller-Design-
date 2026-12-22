"""Calculation notes: one printable document generated from the live model and the saved runs.

Every number is shown with its formula, its inputs (value, unit, source) and its reference, so an
engineer can reproduce it by hand. Output is HTML (print to PDF from the browser) or the same HTML
wrapped so Microsoft Word opens it as a document (.doc).
"""
from __future__ import annotations

import datetime as _dt
import html

from . import __version__
from .sim import MODEL_VERSION
from .sim.runs import model_hash

NODE_TITLES = [
    ("loads", "Design cooling load"), ("fluids", "Fluid properties"), ("chillers", "Chiller selection"),
    ("flows", "Design flows"), ("pipes", "Pipe sizing"), ("hydraulics", "Pump head (index circuits)"),
    ("pumps", "Pump selection"), ("tower", "Heat rejection"), ("aux", "Expansion, air separation, water treatment"),
    ("energy", "Annual energy and cost"), ("lcc", "Lifecycle cost"),
]

CSS = """
body{font-family:Segoe UI,Arial,sans-serif;font-size:10.5pt;color:#111;margin:24px;max-width:1000px}
h1{font-size:18pt;margin:0 0 4px}h2{font-size:13pt;border-bottom:1.5px solid #333;padding-bottom:2px;margin-top:22px}
h3{font-size:11pt;margin:14px 0 4px}table{border-collapse:collapse;width:100%;margin:6px 0 10px}
th,td{border:1px solid #bbb;padding:3px 6px;text-align:left;vertical-align:top}th{background:#eee}
td.n{text-align:right;font-variant-numeric:tabular-nums}.f{font-family:Consolas,monospace;font-size:9.5pt}
.muted{color:#555}.warn{color:#8a4b00}.ok{color:#11632b}.bad{color:#a01010}.box{border:1px solid #ccc;padding:6px 10px;margin:8px 0;background:#fafafa}
@media print{body{margin:0}h2{page-break-after:avoid}table{page-break-inside:auto}}
"""


def e(x) -> str:
    return html.escape("" if x is None else str(x))


def num(v, d=2) -> str:
    if isinstance(v, (int, float)):
        if isinstance(v, bool):
            return str(v)
        if abs(v) >= 1000:
            return f"{v:,.0f}"
        return f"{v:,.{d}f}"
    return e(v)


def table(head: list[str], rows: list[list], num_cols: set[int] | None = None) -> str:
    num_cols = num_cols or set()
    out = ["<table><tr>" + "".join(f"<th>{e(h)}</th>" for h in head) + "</tr>"]
    for r in rows:
        out.append("<tr>" + "".join(f"<td class='n'>{num(c)}</td>" if i in num_cols else f"<td>{e(c) if not str(c).startswith('<') else c}</td>"
                                    for i, c in enumerate(r)) + "</tr>")
    out.append("</table>")
    return "".join(out)


def _input_row(k, v) -> list:
    """One input as [name, value, unit, source]; inputs are {value, unit, description} dicts or tuples."""
    if isinstance(v, dict):
        return [k, v.get("value"), v.get("unit", ""), v.get("source") or v.get("description", "")]
    if isinstance(v, (list, tuple)):
        return [k, v[0], v[1] if len(v) > 1 else "", v[2] if len(v) > 2 else ""]
    return [k, v, "", ""]


def _trace_block(t: dict) -> str:
    rows = [_input_row(k, v) for k, v in (t.get("inputs") or {}).items()]
    flag = " <span class='warn'>[GENERIC_SAMPLE data]</span>" if t.get("sample_data") else ""
    s = [f"<h3>{e(t['label'])}{flag}</h3>",
         f"<div class='f'>{e(t.get('formula'))}</div>"]
    if rows:
        s.append(table(["Input", "Value", "Unit", "Source / note"], rows, {1}))
    s.append(f"<div><b>Result: {num(t['value'], 3)} {e(t.get('unit'))}</b> <span class='muted'>Reference: "
             f"{e(t.get('reference'))}</span></div>")
    if t.get("notes"):
        s.append(f"<div class='muted'>{e(t['notes'])}</div>")
    return "".join(s)


def build(model: dict, result: dict, runs: dict | None = None, verification: dict | None = None) -> str:
    runs = runs or {}
    d = result["data"]
    traces = result["traces"]
    meta = model["meta"]
    loc = model["project"]["location"]
    p = model["plant"]
    now = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    h = [f"<h1>Calculation notes: {e(meta['name'])}</h1>",
         f"<div class='muted'>Client: {e(meta.get('client'))} · Engineer: {e(meta.get('engineer'))} · Generated {now} · "
         f"ChillerDesign {__version__}, simulation model {MODEL_VERSION} · inputs hash {model_hash(model)}</div>",
         "<div class='box'>Values marked GENERIC_SAMPLE come from illustrative generic data, not from a manufacturer. "
         "Replace them with certified manufacturer data before construction. Unit rates marked PLACEHOLDER are not "
         "market prices.</div>"]
    # 1 basis
    h.append("<h2>1. Basis of design</h2>")
    h.append(table(["Item", "Value"], [
        ["Location", f"{loc['city']}, {loc['country']}"],
        ["Design outdoor", f"{loc['design_db_c']} degC DB / {loc['design_wb_c']} degC WB"],
        ["Chilled water", f"{p['chws_c']} / {p['chwr_c']} degC, fluid {p['fluid']}"
         + (f" ({p['glycol_fraction']*100:.0f} % glycol)" if p.get("glycol_fraction") else "")],
        ["Heat rejection", "water-cooled, cooling towers, CW " + f"{p['cws_c']} / {p['cwr_c']} degC"
         if p["cooling"] == "water" else "air-cooled condensers"],
        ["Chiller type", f"{p.get('chiller_type', 'vapor_compression').replace('_', ' ')}"
         + (f", {p['absorption']['effect']} effect" if p.get("chiller_type") == "absorption" else f", {p['compressor']}")],
        ["Pumping", p["topology"].replace("_", " ")],
        ["Chillers", f"{p['n_duty']} duty, redundancy {p['redundancy']}, sizing margin {p['sizing_margin']*100:.0f} %"],
        ["Codes and standards", ", ".join(model["project"].get("codes", []))],
        ["Units", "SI: kW, degC, K, m, Pa, m3/s (L/s shown); 1 TR = 3.5169 kW"],
    ]))
    # 2 calculations by node
    h.append("<h2>2. Design calculations</h2>")
    used = set()
    for node, title in NODE_TITLES:
        ts = [t for k, t in traces.items() if k.startswith(node + ".")]
        if node == "pipes":
            ts = ts[:6]
        if not ts:
            continue
        h.append(f"<h3 style='font-size:12pt'>2.{len(used)+1} {e(title)}</h3>")
        if node == "pipes":
            h.append("<div class='muted'>First six pipes shown in full; the complete schedule follows in section 3.</div>")
        used.add(node)
        for t in ts:
            h.append(_trace_block(t))
    # 3 schedules
    h.append("<h2>3. Equipment and pipe schedules</h2>")
    ch = d["chillers"]
    item = ch.get("model") or {}
    h.append(table(["Tag", "Model", "Capacity kW", "Input kW at design", "Heat rejection kW", "Power curve includes", "Source"],
                   [[f"CH-1..{ch['n_total']}", item.get("model_id"), ch.get("capacity_each_kw"), ch.get("input_kw_each"),
                     ch.get("q_rej_kw_each"), ", ".join(item.get("power_includes", [])), item.get("source")]], {2, 3, 4}))
    h.append(table(["Pump", "Role", "Flow L/s", "Head m", "Shaft kW", "Motor kW", "Standby"],
                   [[x["tag"], x["role"], x["flow_m3s"] * 1000, x["head_m"], x["shaft_kw"], x["motor_kw"],
                     "yes" if x["standby"] else ""] for x in d["pumps"]["list"]], {2, 3, 4, 5}))
    tp = {x["id"]: x for x in d["topology"]["pipes"]}
    h.append(table(["Pipe", "Service", "From", "To", "Flow L/s", "Length m", "DN", "Velocity m/s", "dp/L Pa/m", "dp total kPa"],
                   [[k, tp[k]["service"], tp[k]["from"], tp[k]["to"], tp[k]["flow_m3s"] * 1000, tp[k]["length_m"], v["dn"],
                     v["velocity"], v["dpdl"], v["dp_total"] / 1000] for k, v in d["pipes"].items()],
                   {4, 5, 6, 7, 8, 9}))
    # 3b controls summary (Phase 5)
    c = d.get("controls")
    if c:
        sm, sz = c["summary"], c["controllers"]
        h.append("<h3 style='font-size:12pt'>Controls</h3>")
        h.append(table(["Item", "Value"], [
            ["Points", f"{sm['total']} ({sm['hardwired_total']} hardwired: AI {sm['hardwired']['AI']}, AO {sm['hardwired']['AO']}, "
                       f"BI {sm['hardwired']['BI']}, BO {sm['hardwired']['BO']}; {sm['integration']} over BACnet; "
                       f"{sm['software']} software)"],
            ["Controllers", f"{sz['controllers']} plant controller(s) + {sz['modules']} I/O module(s); {sz['basis']}"],
            ["Sequences", ", ".join(x["title"] for x in c["sequences"])],
            ["Alarms", f"{len(c['alarms'])} (see the controls document)"],
        ]))
    # 4 simulation runs
    h.append("<h2>4. Simulation runs</h2>")
    if not runs:
        h.append("<p class='muted'>No simulation has been run in this session. Run the modes in the Simulation tab, "
                 "then export again.</p>")
    for mode, rec in runs.items():
        h.append(_run_section(mode, rec))
    # 5 verification
    if verification:
        h.append("<h2>5. Verification</h2>")
        h.append(_verification(verification))
    # 6 warnings
    h.append("<h2>6. Warnings and limitations</h2>")
    ws = result.get("warnings") or []
    if ws:
        h.append("<ul>" + "".join(f"<li>{e(w['message'])} <span class='muted'>{e(w.get('fix'))}</span></li>" for w in ws)
                 + "</ul>")
    h.append("<ul><li>Concept and design-development tool; final selections need manufacturer data and a "
             "detailed design check.</li><li>Fitting counts per branch and equipment pressure drops are "
             "GENERIC_SAMPLE assumptions until the pipes are routed in a detailed layout.</li></ul>")
    return f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{e(meta['name'])} calculation notes</title>" \
           f"<style>{CSS}</style></head><body>{''.join(h)}</body></html>"


def _run_section(mode: str, rec: dict) -> str:
    r = rec["results"]
    h = [f"<h3 style='font-size:12pt'>{e(mode.replace('_', ' ').title())}</h3>",
         f"<div class='muted'>Model {e(rec.get('model_version'))} · inputs hash {e(rec.get('engine_inputs_hash'))} · "
         f"converged: {'yes' if rec.get('converged') else 'NO'}</div>"]
    if rec.get("assumptions"):
        h.append("<b>Assumptions</b><ul>" + "".join(f"<li>{e(a)}</li>" for a in rec["assumptions"]) + "</ul>")
    if rec.get("curve_sources"):
        h.append(table(["Equipment", "Curve", "Source", "Power includes"],
                       [[c["equipment"], c["curve"], c["source"], ", ".join(c.get("power_includes", []))]
                        for c in rec["curve_sources"]]))
    if mode == "design_point":
        op = r["operating_point"]
        h.append(table(["Quantity", "Value", "Unit", "How"], [
            ["Coincident peak load", r["coincident_peak_kw"], "kW", r["load_basis"]],
            ["Sum of individual AHU peaks", r["sum_of_peaks_kw"], "kW", "diversity " + f"{r['diversity']:.3f}"],
            ["Required capacity", r["required_capacity_kw"], "kW", f"peak x (1 + {r['sizing_margin']})"],
            ["Required capacity", r["required_capacity_tr"], "TR", "kW / 3.5169"],
            ["Selected capacity", r["selected_capacity_kw"], "kW", f"{r['n_duty']} x {r['selected_model']}"],
            ["Selected capacity", r["selected_capacity_tr"], "TR", ""],
            ["Capacity margin", r["capacity_margin_pct"], "%", "selected / peak - 1"],
            ["CHW flow", r["chw_flow_m3s"] * 1000, "L/s", "Q / (rho cp dT)"],
            ["CW flow", r["cw_flow_m3s"] * 1000, "L/s", "Q_rej / (rho cp range)"],
            ["Chiller power at design", op["chiller_kw"], "kW", "equipment model at design weather"],
            ["Heat rejection", op["q_rej_kw"], "kW", "Q + P (+ Q_gen)"],
            ["Plant power", r["plant_kw"], "kW", "chillers + pumps + fans + auxiliaries"],
            ["Plant COP", r["plant_cop"], "-", "Q / P_plant"],
        ], {1}))
        h.append(table(["AHU", "Load kW", "Mixed air degC", "Mixed W kg/kg", "Supply degC", "Air kg/s", "Sensible kW",
                        "Latent kW", "Water removed kg/h", "CHW L/s", "Coil"],
                       [[a["id"], a["q_kw"], a["mixed"]["db_c"], f"{a['mixed']['w']:.5f}", a["supply"]["db_c"],
                         a["air_mass_kg_s"], a["q_sensible_kw"], a["q_latent_kw"], a["moisture_removed_kg_h"],
                         a["chw_flow_m3s"] * 1000, "wet" if a["wet_coil"] else "dry"] for a in r["air_side"]],
                       {1, 2, 4, 5, 6, 7, 8, 9}))
    elif mode == "hydraulic":
        c = r["chw"]
        h.append(f"<div>Newton-Raphson solve: {c['iterations']} iterations, largest junction imbalance "
                 f"{c['max_imbalance_m3s']*1000:.2e} L/s; pump speed {c['pump_speed']*100:.0f} %; index DP "
                 f"{c['dp_index_pa']/1000:.1f} kPa (setpoint {c['dp_setpoint_pa']/1000:.1f} kPa); most demanding "
                 f"circuit {e(c['most_demanding'])}.</div>")
        h.append(table(["Coil", "Flow L/s", "Required L/s", "Valve %", "Available DP kPa", "Coil dp kPa", "Valve dp kPa", "OK"],
                       [[x["id"], x["flow_m3s"] * 1000, x["required_m3s"] * 1000, x["valve_position"] * 100,
                         x["available_dp_pa"] / 1000, x["coil_dp_pa"] / 1000, x["valve_dp_pa"] / 1000,
                         "insufficient" if x["insufficient"] else "ok"] for x in c["coils"]], {1, 2, 3, 4, 5, 6}))
        rows = []
        for net in ("chw", "cw"):
            for pp in (r.get(net) or {}).get("pumps", []):
                rows.append([pp["tag"], pp["flow_m3s"] * 1000, pp["head_m"], pp["speed"] * 100, pp["elec_kw"]])
        h.append(table(["Pump", "Flow L/s", "Head m", "Speed %", "Electrical kW"], rows, {1, 2, 3, 4}))
        h.append(table(["Branch", "Flow L/s", "Element pressure drops (kPa)"],
                       [[b["id"], b["flow_m3s"] * 1000, "; ".join(f"{x['id']} {x['dp_pa']/1000:.2f}" for x in b["elements"])]
                        for b in c["branches"]], {1}))
    elif mode == "annual":
        h.append(table(["Quantity", "Value", "Unit"], [
            ["Time steps", r["steps"], f"x {r['timestep_min']} min"], ["Cooling delivered", r["cooling_kwh"], "kWh"],
            ["Unmet cooling", r["unmet_kwh"], "kWh"], ["Unmet hours", r["unmet_hours"], "h"],
            ["Chillers", r["chiller_kwh"], "kWh"], ["CHW pumps", r["chw_pump_kwh"], "kWh"],
            ["CW pumps", r["cw_pump_kwh"], "kWh"], ["Tower / condenser fans", r["fan_kwh"], "kWh"],
            ["Auxiliaries", r["aux_kwh"], "kWh"], ["Plant electricity", r["plant_kwh"], "kWh"],
            ["Absorption heat input", r["heat_input_kwh"], "kWh (thermal)"],
            ["Peak demand", r["peak_demand_kw"], "kW"], ["Plant COP (annual)", r["plant_cop"], "-"],
            ["Plant operating hours", r["plant_operating_hours"], "h"],
            ["Energy cost (time of use)", r["energy_cost"], "USD"], ["Demand cost", r["demand_cost"], "USD"],
            ["CO2", r["co2_t"], "t"],
        ], {1}))
        h.append(f"<div class='muted'>Weather: {e(r['weather_source'])}. Load: {e(r['load_source'])}. "
                 f"Chiller operating hours: {', '.join(f'{x:.0f}' for x in r['chiller_hours'])}.</div>")
        h.append(table(["Month", "Cooling kWh", "Plant kWh", "Peak kW", "Unmet kWh"],
                       [[m["month"], m["cooling_kwh"], m["plant_kwh"], m["peak_kw"], m["unmet_kwh"]] for m in r["monthly"]],
                       {1, 2, 3, 4}))
        h.append(table(["Electrical load", "What it includes", "Counted in"],
                       [[x["load"], ", ".join(x["includes"]), x["counted_in"]] for x in r["power_counted"]]))
    elif mode == "dynamic":
        h.append(f"<div>Step {r['step_s']} s, duration {r['duration_min']} min, system volume "
                 f"{r['system_volume_m3']:.1f} m3 (+ storage {r['storage_volume_m3']:.1f} m3). Water-side energy balance "
                 f"residual {r['energy_balance_residual_pct']:.2e} %.</div>")
        h.append(table(["Time min", "Event"], [[x["t_min"], x["text"]] for x in r["events"]], {0}))
        h.append(table(["Disturbance at min", "Recovery time min", "Max deviation K"],
                       [[x["t_min"], x["recovery_min"] if x["recovery_min"] is not None else "not recovered",
                         x["max_deviation_k"]] for x in r["recovery"]], {0, 1, 2}))
    elif mode == "refrigerant":
        if r.get("valid"):
            h.append(f"<div>{e(r['fluid'])}, property model {e(r['property_model'])}: T_evap {r['t_evap_c']:.2f} degC, "
                     f"T_cond {r['t_cond_c']:.2f} degC, mass flow {r['mass_flow_kg_s']:.3f} kg/s, compressor "
                     f"{r['compressor_kw']:.1f} kW, COP {r['cop']:.2f}.</div>")
            h.append(table(["State", "Name", "p kPa", "T degC", "h kJ/kg", "s kJ/kg.K"],
                           [[s["n"], s["name"], s["p_kpa"], s["t_c"], s["h_kj_kg"], s["s_kj_kgk"]] for s in r["states"]],
                           {2, 3, 4, 5}))
        else:
            h.append(f"<p class='muted'>Not available: {e(r.get('reason'))}</p>")
    elif mode == "cfd":
        c = r.get("case") or {}
        res = r.get("result") or {}
        if not c.get("valid"):
            h.append(f"<p class='muted'>No CFD case: {e(c.get('reason'))}</p>")
        else:
            bc = c["boundary_conditions"]["inlet"]
            h.append(f"<div>{e(c['study'])}, case id {e(c['case_id'])}. Wind {bc['u_ref_m_s']} m/s at {bc['z_ref_m']} m "
                     f"from {bc['direction_deg']} deg, ambient {bc['temperature_c']} degC DB / {bc['wet_bulb_c']} degC WB. "
                     f"Mesh: base cell {c['mesh']['base_cell_m']} m, refinement {c['mesh']['refinement_near_units_m']} m, "
                     f"target {c['mesh']['target_cells']:,} cells. Solver: {e(c['physics']['solver_hint'])}.</div>")
            h.append(table(["Unit", "Kind", "x m", "L x W x H m", "Exhaust m3/s", "Exhaust degC", "Heat rejected kW"],
                           [[u["id"], u["kind"].replace("_", " "), u["x_m"], f"{u['L_m']} x {u['W_m']} x {u['H_m']}",
                             u["exhaust"]["flow_m3_s"], u["exhaust"]["temp_c"], u["q_rej_kw"]]
                            for u in c["geometry"]["units"]], {2, 4, 5, 6}))
        if res.get("valid") and res.get("case_id") == c.get("case_id"):
            h.append(f"<div>Imported result (validated): {e(res['solver'])} {e(res['solver_version'])}, "
                     f"{num(res['mesh_cells'])} cells, final residual {res['final_residual']}. Mean inlet temperature rise "
                     f"{res['inlet_temp_rise_k']:.2f} K (max {res['max_rise_k']:.2f} K), applied to the "
                     f"{e(res['applies_to'])}.</div>")
            h.append(table(["Unit", "Inlet temperature rise K"],
                           [[u["id"], float(u["inlet_temp_rise_k"])] for u in res["units"]], {1}))
        elif res.get("valid"):
            h.append("<p class='warn'>An imported CFD result exists for an earlier version of the design (different case id). "
                     "It is not shown or used. Export the case again and re-run the solver.</p>")
        else:
            h.append("<p class='muted'>No CFD result imported, so no CFD values are used.</p>")
    if rec.get("warnings"):
        h.append("<b>Run warnings</b><ul>" + "".join(f"<li class='warn'>{e(w)}</li>" for w in rec["warnings"]) + "</ul>")
    return "".join(h)


def _verification(v: dict) -> str:
    h = []
    ref = v.get("reference")
    if ref:
        h.append("<h3>Reference plant acceptance</h3>")
        h.append(table(["Check", "Expected (hand calc)", "Specification", "Simulated", "Unit", "Basis", "Result"],
                       [[c["name"], c["expected"], c.get("spec", ""), c["actual"], c["unit"], c["basis"],
                         "<span class='ok'>PASS</span>" if c["pass"] else "<span class='bad'>FAIL</span>"]
                        for c in ref["checks"]], {1, 2, 3}))
        h.append(f"<div class='muted'>{e(ref['note'])}</div>")
    for s in v.get("scenarios", []):
        h.append(f"<h3>{e(s['name'])}</h3>")
        h.append(table(["Check", "Expected", "Actual", "Unit", "Result"],
                       [[c["name"], c["expected"], c["actual"], c["unit"],
                         "<span class='ok'>PASS</span>" if c["pass"] else "<span class='bad'>FAIL</span>"]
                        for c in s["checks"]]))
    return "".join(h)


def word(html_doc: str) -> str:
    """Wrap the HTML so Microsoft Word opens it as a document."""
    return html_doc.replace("<html>", "<html xmlns:o='urn:schemas-microsoft-com:office:office' "
                                      "xmlns:w='urn:schemas-microsoft-com:office:word'>", 1)
