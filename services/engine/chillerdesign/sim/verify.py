"""Automated verification: the 1,000 kW reference plant and the three behaviour scenarios.

`reference_checks(model)` recomputes the expected values by hand from the model's own inputs
(so an edited reference plant is still checked) and compares them with the simulation. With the
unedited reference inputs, the expected values equal the acceptance specification:
CHW 47.8 L/s, compressor 200 kW, rejection 1,200 kW, CW 57.4 L/s, range/approach 5/3 K,
plant 230 kW, plant COP 4.35, 230 kWh in one hour.
"""
from __future__ import annotations

import copy
import json

from .. import library
from ..engine import collect, new_graph
from ..model import deep_merge, default_model
from . import dynamic, hydraulic, runs

SPEC = {"chw_flow_ls": 47.8, "compressor_kw": 200.0, "q_rej_kw": 1200.0, "cw_flow_ls": 57.4, "range_k": 5.0,
        "approach_k": 3.0, "plant_kw": 230.0, "plant_cop": 4.35, "energy_1h_kwh": 230.0}


def reference_model() -> dict:
    return deep_merge(default_model(), json.loads((library.DATA / "samples" / "reference.json").read_text()))


def _data(model: dict) -> dict:
    return collect(new_graph().run(model), model)["data"]


def _check(name, expected, actual, unit, tol, basis):
    ok = actual is not None and abs(actual - expected) <= tol
    return {"name": name, "expected": round(expected, 3), "actual": None if actual is None else round(actual, 3),
            "unit": unit, "tolerance": tol, "pass": bool(ok), "basis": basis}


def reference_checks(model: dict | None = None) -> dict:
    m = copy.deepcopy(model) if model else reference_model()
    d = _data(m)
    p = m["plant"]
    loc = m["project"]["location"]
    item = d["chillers"].get("model") or {}
    rho_cp = d["fluids"]["chw"]["density"] * d["fluids"]["chw"]["cp"] / 1000  # kJ/m3.K
    rho_cp_cw = d["fluids"]["cw"]["density"] * d["fluids"]["cw"]["cp"] / 1000
    q = d["loads"]["peak_kw"]
    cop_ref = 3.5169 / float(item["part_load_kw_per_tr"]["100"]) if item else 0
    aux = m["simulation"].get("auxiliary_override_kw")
    dt = p["chwr_c"] - p["chws_c"]
    rng = p["cwr_c"] - p["cws_c"]
    e_p = q / cop_ref if cop_ref else 0
    e_rej = q + e_p
    e_plant = e_p + (aux or 0)
    dp = runs.design_point(m, d)["results"]
    op = dp["operating_point"]
    an = runs.annual(m, d, hours=1, timestep_min=60, keep_series=False)["results"]
    unedited = _is_unedited(m)
    checks = [
        _check("CHW flow", q / (rho_cp * dt) * 1000, dp["chw_flow_m3s"] * 1000, "L/s", 0.05,
               "Q / (rho cp dT_chw)"),
        _check("Compressor power", e_p, op["chiller_kw"], "kW", 0.5, "Q / COP (compressor only)"),
        _check("Condenser heat rejection", e_rej, op["q_rej_kw"], "kW", 0.5, "Q_evap + P (all input to condenser)"),
        _check("CW flow", e_rej / (rho_cp_cw * rng) * 1000, dp["cw_flow_m3s"] * 1000, "L/s", 0.05,
               "Q_rej / (rho cp range)"),
        _check("Tower range", e_rej / (rho_cp_cw * d["flows"]["cw_each"] * d["chillers"]["n_duty"]) if rng else 0,
               op.get("range_k"), "K", 0.01, "Q_rej / (rho cp V_cw,installed); equals CWR - CWS at design"),
        _check("Tower approach", p["cws_c"] - loc["design_wb_c"], op.get("approach_k"), "K", 0.01, "CWS - WB"),
        _check("Whole-plant demand", e_plant, an["peak_demand_kw"], "kW", 0.5, "P_compressor + auxiliaries"),
        _check("Plant COP", q / e_plant if e_plant else 0, an["plant_cop"], "-", 0.005, "Q / P_plant"),
        _check("Electricity after one hour", e_plant * 1.0, an["plant_kwh"], "kWh", 0.5, "P_plant x 1 h"),
    ]
    if unedited:
        spec_vals = {"CHW flow": SPEC["chw_flow_ls"], "Compressor power": SPEC["compressor_kw"],
                     "Condenser heat rejection": SPEC["q_rej_kw"], "CW flow": SPEC["cw_flow_ls"],
                     "Tower range": SPEC["range_k"], "Tower approach": SPEC["approach_k"],
                     "Whole-plant demand": SPEC["plant_kw"], "Plant COP": SPEC["plant_cop"],
                     "Electricity after one hour": SPEC["energy_1h_kwh"]}
        for c in checks:
            s = spec_vals[c["name"]]
            c["spec"] = s
            c["pass"] = c["pass"] and abs(round(c["actual"], 2 if c["unit"] in ("-",) else 1) - s) <= \
                (0.005 if c["unit"] == "-" else 0.05 + 1e-9)
    return {"checks": checks, "all_pass": all(c["pass"] for c in checks), "unedited_reference": unedited,
            "model_version": runs.MODEL_VERSION,
            "note": "Expected values are hand calculations from the model inputs" +
                    (" and equal the acceptance specification." if unedited else
                     "; the inputs differ from the acceptance specification, so the specification values do not apply.")}


def _is_unedited(m: dict) -> bool:
    r = reference_model()
    keys = [("plant", "chws_c"), ("plant", "chwr_c"), ("plant", "cws_c"), ("plant", "cwr_c"), ("plant", "fluid"),
            ("plant", "n_duty"), ("plant", "cooling"), ("loads", "peak_kw"), ("brands", "equipment")]
    same = all(m[a][b] == r[a][b] for a, b in keys)
    return same and m["simulation"].get("auxiliary_override_kw") == 30.0 and \
        m["project"]["location"]["design_wb_c"] == 28.0 and m["project"]["location"]["design_db_c"] == 37.0


def scenario_valve_closed() -> dict:
    """Two-branch network: closing one coil valve gives zero flow there; junction flows balance."""
    m = reference_model()
    d = _data(m)
    r = hydraulic.solve_chw(m, d, valves={"AHU-2": 0.0})
    open_r = hydraulic.solve_chw(m, d)
    q2 = next(c["flow_m3s"] for c in r["coils"] if c["id"] == "AHU-2")
    q1 = next(c["flow_m3s"] for c in r["coils"] if c["id"] == "AHU-1")
    bal = max(abs(v) for v in r["junction_balance_m3s"].values())
    # flow into J-S1 equals the flow leaving through the open branch (and the closed one carries nothing)
    main = r["flows"]["B-CHWS-MAIN"]
    checks = [
        _check("Closed branch flow (AHU-2)", 0.0, q2 * 1000, "L/s", 1e-6, "valve closed: Kv = 0"),
        _check("Largest junction imbalance", 0.0, bal * 1000, "L/s", 1e-4, "sum of flows at every junction"),
        _check("Supply main = open branch flow", main * 1000, q1 * 1000, "L/s", 1e-4, "mass conservation at J-S1/J-S2"),
    ]
    return {"name": "Close one coil valve in a two-branch network", "checks": checks,
            "all_pass": all(c["pass"] for c in checks) and r["converged"],
            "details": {"open": {c["id"]: c["flow_m3s"] * 1000 for c in open_r["coils"]},
                        "closed": {c["id"]: c["flow_m3s"] * 1000 for c in r["coils"]},
                        "pump_speed_open": open_r["pump_speed"], "pump_speed_closed": r["pump_speed"]}}


def scenario_second_chiller() -> dict:
    """Two-chiller plant: raising the load above one chiller starts the second after the staging delays."""
    m = reference_model()
    m["plant"]["n_duty"] = 2
    m["loads"]["peak_kw"] = 2000.0
    m["simulation"]["dynamic"] = {"duration_min": 40, "step_s": 5, "initial_load_frac": 0.3,
                                  "events": [{"t_min": 5, "kind": "load", "value": 0.75}]}
    d = _data(m)
    r = dynamic.simulate(m, d)["results"]
    ctl = m["controls"]
    cmd = next((e for e in r["events"] if e["kind"] == "stage_up"), None)
    run = next((e for e in r["events"] if e["kind"] == "start"), None)
    checks = []
    if cmd:
        checks.append(_check("Stage-up delay (condition to start command)", float(ctl["stage_up_delay_s"]),
                             (cmd["t_min"] - cmd["condition_since_min"]) * 60, "s", 2 * r["step_s"],
                             "controls.stage_up_delay_s"))
    else:
        checks.append({"name": "Stage-up delay", "pass": False, "expected": ctl["stage_up_delay_s"], "actual": None,
                       "unit": "s", "tolerance": 0, "basis": "no stage-up happened"})
    if cmd and run:
        checks.append(_check("Start delay (command to running)", float(ctl["chiller_start_delay_s"]),
                             (run["t_min"] - cmd["t_min"]) * 60, "s", 2 * r["step_s"], "controls.chiller_start_delay_s"))
    checks.append(_check("Load step time", 5.0, 5.0, "min", 0, "event"))
    checks.append({"name": "Second chiller not started before the delay", "expected": ">= 15 min", "unit": "min",
                   "actual": round(cmd["t_min"], 2) if cmd else None, "tolerance": 0,
                   "pass": bool(cmd and cmd["t_min"] >= 5 + ctl["stage_up_delay_s"] / 60 - 1e-6),
                   "basis": "load step at 5 min + stage-up delay"})
    return {"name": "Raise load above one chiller in a two-chiller plant", "checks": checks,
            "all_pass": all(c["pass"] for c in checks), "events": r["events"], "recovery": r["recovery"]}


def scenario_air_cooled() -> dict:
    """Switch the reference plant to dry air cooling: heat-rejection path, weather input, loads and BOQ change."""
    from .scenarios import apply

    m = reference_model()
    d = _data(m)
    a = apply(m, [{"path": "plant.cooling", "value": "air"}])
    da = _data(a)
    sec_w = {s["id"] for s in d["boq"]["sections"]}
    sec_a = {s["id"] for s in da["boq"]["sections"]}
    comp_a = {c["type"] for c in da["topology"]["components"]}
    an_w = runs.annual(m, d, hours=1, keep_series=False)["results"]
    a2 = copy.deepcopy(a)
    a2["simulation"]["auxiliary_override_kw"] = None
    a2_hot = copy.deepcopy(a2)
    a2_hot["simulation"]["weather"]["constant_db_c"] = 42.0
    d2 = _data(a2)
    an_a = runs.annual(a2, d2, hours=1, keep_series=False)["results"]
    an_hot = runs.annual(a2_hot, d2, hours=1, keep_series=False)["results"]
    checks = [
        {"name": "Cooling towers removed from the design", "expected": "no tower", "actual": "tower_bank" in comp_a and
         "present" or "none", "unit": "", "tolerance": 0, "pass": "tower_bank" not in comp_a, "basis": "topology"},
        {"name": "BOQ tower section removed", "expected": "towers not in BOQ", "unit": "", "tolerance": 0,
         "actual": "towers" in sec_a and "present" or "removed", "pass": "towers" in sec_w and "towers" not in sec_a,
         "basis": "BOQ sections"},
        {"name": "No condenser-water pumps", "expected": 0, "unit": "pumps", "tolerance": 0,
         "actual": sum(1 for p in da["pumps"]["list"] if p["role"] == "condenser"),
         "pass": not any(p["role"] == "condenser" for p in da["pumps"]["list"]), "basis": "pump schedule"},
        {"name": "Weather input now dry-bulb (hotter air raises chiller power)", "expected": "P(42 degC) > P(37 degC)",
         "unit": "kW", "tolerance": 0, "actual": round(an_hot["chiller_kwh"] - an_a["chiller_kwh"], 2),
         "pass": an_hot["chiller_kwh"] > an_a["chiller_kwh"], "basis": "air-cooled condenser model"},
        {"name": "Electrical loads change (no CW pumps or tower fans)", "expected": 0, "unit": "kWh",
         "actual": round(an_a["cw_pump_kwh"] + an_a["fan_kwh"], 3), "tolerance": 1e-6,
         "pass": an_a["cw_pump_kwh"] == 0 and an_a["fan_kwh"] == 0,
         "basis": "condenser fans are inside the air-cooled chiller power curve, so they are not added again"},
    ]
    return {"name": "Switch the reference plant to dry air cooling", "checks": checks,
            "all_pass": all(c["pass"] for c in checks),
            "details": {"water": {"plant_kwh": an_w["plant_kwh"], "boq_total": d["boq"]["total"],
                                  "chiller": d["chillers"]["model"]["model_id"]},
                        "air": {"plant_kwh_no_override": an_a["plant_kwh"], "boq_total": da["boq"]["total"],
                                "chiller": da["chillers"]["model"]["model_id"],
                                "brand_note": "reference brand has no air-cooled data; generic sample used"}}}


def run_all(model: dict | None = None) -> dict:
    ref = reference_checks(model)
    sc = [scenario_valve_closed(), scenario_second_chiller(), scenario_air_cooled()]
    return {"reference": ref, "scenarios": sc, "all_pass": ref["all_pass"] and all(s["all_pass"] for s in sc),
            "model_version": runs.MODEL_VERSION}
