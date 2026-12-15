"""The project model: one JSON document per project revision.

Only inputs live here. Everything else is derived by the engine.
All values SI: kW, degC, K, m, Pa, m3/s.
"""
from __future__ import annotations

import copy
from typing import Any

BUILDING_TYPES = {
    # Rule-of-thumb concept defaults (editable). W/m2 of conditioned floor area
    # and equivalent full-load hours for a hot-humid climate. Labelled as
    # assumptions in every trace that uses them.
    "office": {"w_per_m2": 110.0, "eflh": 2800, "label": "Office"},
    "hospital": {"w_per_m2": 140.0, "eflh": 5500, "label": "Hospital"},
    "data_center": {"w_per_m2": 1000.0, "eflh": 8000, "label": "Data centre (W/m2 of white space)"},
    "retail": {"w_per_m2": 150.0, "eflh": 3600, "label": "Retail / mall"},
    "hotel": {"w_per_m2": 100.0, "eflh": 4500, "label": "Hotel"},
}


def default_model() -> dict:
    return {
        "schema_version": 1,
        "meta": {"name": "New project", "client": "", "engineer": "", "notes": ""},
        "project": {
            "location": {"city": "Phnom Penh", "country": "Cambodia", "design_db_c": 35.0, "design_wb_c": 28.0,
                          "weather_file": None},
            "units": {"system": "SI", "capacity": "TR"},
            "currency": "USD",
            "codes": ["ASHRAE 90.1-2022", "AHRI 550/590", "ASHRAE Guideline 36"],
            "tariff": {
                "kind": "tou_demand",
                "periods": [
                    {"name": "Peak", "rate": 0.16, "share_of_cooling": 0.7, "hours": [8, 22]},
                    {"name": "Off-peak", "rate": 0.11, "share_of_cooling": 0.3, "hours": [22, 8]},
                ],
                "demand_charge_per_kw_month": 6.0,
                "placeholder": True,
            },
            "economics": {"years": 20, "discount_rate": 0.08, "maintenance_pct_capex": 0.02},
        },
        "brands": {"equipment": "generic", "bms": "generic_bacnet",
                   "overrides": {"chillers": None, "pumps": None, "towers": None}},
        "loads": {"mode": "quick", "building_type": "office", "area_m2": 20000.0, "w_per_m2": None,
                  "peak_kw": None, "diversity": 1.0, "hourly_kw": None, "eflh": None,
                  # Air-handling units served by the plant. Shares split the design load; an AHU may carry its
                  # own hourly profile (kW) for coincident-peak analysis.
                  "ahus": default_ahus(4)},
        "plant": {
            "chiller_type": "vapor_compression",  # vapor_compression | absorption
            "absorption": {"effect": "single", "heat_source": "hot_water", "source_temp_c": 95.0},
            "cooling": "water",  # water | air
            "compressor": "centrifugal",  # centrifugal | screw
            "topology": "variable_primary",  # constant_primary | variable_primary | primary_secondary
            "arrangement": "parallel",  # parallel (series later)
            "n_duty": 3,
            "redundancy": "N+1",  # N | N+1
            "sizing_margin": 0.10,
            "chws_c": 6.7, "chwr_c": 12.2,
            "cws_c": 32.0, "cwr_c": 37.0,
            "fluid": "water", "glycol_fraction": 0.0,
            "thermal_storage": False, "storage_volume_m3": 0.0,
            "heat_recovery": False, "heat_recovery_fraction": 0.0,
        },
        "piping": {
            "material": "steel_sch40", "max_friction_pa_m": 400.0, "velocity_factor": 1.0,
            "index_run_m": 150.0,  # one-way length plant -> most remote coil
            "tower_run_m": 40.0,  # one-way plant -> cooling tower
            "header_spacing_m": 3.0, "branch_m": 8.0,
            "static_height_m": 40.0,
            "length_overrides": {}, "dn_overrides": {},
        },
        "hydronics": {"pump_margin": 0.10, "coil_dp_kpa": None, "control_valve_dp_kpa": None,
                      "fill_temp_c": 25.0, "max_temp_c": 40.0, "relief_margin_kpa": 100.0,
                      "cycles_of_concentration": 4.0, "volume_allowance": 1.25},
        "costs": {"pipe_waste_pct": 5.0, "contingency_pct": 10.0, "rate_overrides": {}},
        "controls": {
            "chws_setpoint_c": None,  # None = design CHW supply
            "cws_setpoint_c": None,  # tower leaving water; None = design condenser supply
            "min_ecwt_c": 15.5,  # lowest condenser water the chillers accept
            "dp_setpoint_kpa": None,  # None = index coil + valve design drop
            "pump_min_speed": 0.3,
            "tower_fan_min_speed": 0.2,
            "stage_up_plr": 0.90, "stage_down_plr": 0.40,
            "stage_up_delay_s": 600, "stage_down_delay_s": 900,
            "chiller_start_delay_s": 180, "min_run_s": 900, "min_off_s": 600,
            "chiller_ramp_pct_per_min": 10.0,
            "sensor_tau_s": 30.0, "valve_stroke_s": 60.0, "valve_characteristic": "equal_percentage",
            "supply_air_c": 13.0, "use_standby": False,
            # Phase 5: plant reset (trim and respond). Used by the sequences of operation.
            "chws_reset_k": 2.0,  # CHW supply setpoint may rise this much above the setpoint at low demand
            "dp_reset_min_frac": 0.5,  # lowest loop DP setpoint as a fraction of the full-demand value
        },
        "simulation": {
            "weather": {"kind": "synthetic", "data": None, "constant_db_c": None, "constant_wb_c": None},
            "timestep_min": 60,
            "load_profile": "generic",  # generic (occupancy x weather) | constant (design load every hour)
            "load_scale": 1.0,
            "auxiliaries_kw": 0.0,  # other plant auxiliaries (controls, ventilation) always on
            "auxiliary_override_kw": None,  # replaces calculated pump + fan power when set (reference tests)
            "grid_kgco2_per_kwh": 0.6, "grid_factor_placeholder": True,
            "thermal_rate_per_kwh": 0.05,  # absorption heat input cost, placeholder
            "scenarios": [],
            "dynamic": {"duration_min": 90, "step_s": 10, "initial_load_frac": 0.5, "events": [
                {"t_min": 5, "kind": "load", "value": 1.0}]},
            "refrigerant": {"fluid": "R134a", "evap_approach_k": 1.5, "cond_approach_k": 1.5,
                            "superheat_k": 5.0, "subcool_k": 3.0, "eta_isentropic": 0.75},
            "cfd": {"case": None, "result": None},
        },
        "layout": {"positions": {}},
        # Phase 4: drawing settings (title block, sheet size, numbering). Read by the drawings only.
        "drawings": {"sheet_size": "A1", "company": "", "project_number": "", "drawn_by": "", "checked_by": "",
                     "approved_by": "", "prefix": "", "status": "PRELIMINARY - NOT FOR CONSTRUCTION",
                     "floor_height_m": 4.0, "sheets": None},
    }


def default_ahus(n: int, branch_m: float = 15.0) -> list[dict]:
    return [{"id": f"AHU-{i}", "share": round(1.0 / n, 6), "oa_fraction": 0.15, "room_c": 24.0, "room_rh": 0.55,
             "branch_m": branch_m, "hourly_kw": None} for i in range(1, n + 1)]


def deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def normalise(model: dict) -> dict:
    """Fill missing fields from defaults so old files stay loadable."""
    return deep_merge(default_model(), model)


def _step(cur: Any, part: str) -> Any:
    if isinstance(cur, list):
        idx = int(part)
        return cur[idx] if -len(cur) <= idx < len(cur) else None
    if isinstance(cur, dict):
        return cur.get(part)
    return None


def get_path(model: dict, path: str) -> Any:
    cur: Any = model
    for part in path.split("."):
        cur = _step(cur, part)
        if cur is None:
            return None
    return cur


def set_path(model: dict, path: str, value: Any) -> Any:
    """Set ``path`` (dot separated; integers index lists) and return the previous value."""
    parts = path.split(".")
    cur: Any = model
    for part in parts[:-1]:
        if isinstance(cur, list):
            cur = cur[int(part)]
            continue
        if not isinstance(cur.get(part), (dict, list)):
            cur[part] = {}
        cur = cur[part]
    last = parts[-1]
    if isinstance(cur, list):
        old = cur[int(last)]
        cur[int(last)] = copy.deepcopy(value)
        return old
    old = cur.get(last)
    cur[last] = copy.deepcopy(value)
    return old


def validate(model: dict) -> list[str]:
    """Return a list of input errors (empty when the model is usable)."""
    errs = []
    p = model["plant"]
    if p["chwr_c"] <= p["chws_c"]:
        errs.append("plant.chwr_c: return temperature must be above supply temperature")
    if p["cooling"] == "water" and p["cwr_c"] <= p["cws_c"]:
        errs.append("plant.cwr_c: condenser return must be above condenser supply")
    if int(p["n_duty"]) < 1:
        errs.append("plant.n_duty: at least one duty chiller is needed")
    if int(p["n_duty"]) > 8:
        errs.append("plant.n_duty: at most 8 duty chillers are supported")
    l = model["loads"]
    if l["mode"] == "quick" and (l.get("area_m2") or 0) <= 0:
        errs.append("loads.area_m2: enter a floor area")
    if l["mode"] == "peak" and (l.get("peak_kw") or 0) <= 0:
        errs.append("loads.peak_kw: enter a peak load")
    if l["mode"] == "hourly" and not l.get("hourly_kw"):
        errs.append("loads.hourly_kw: import an hourly load profile")
    if p["cooling"] == "air" and p["compressor"] == "centrifugal" and p.get("chiller_type") != "absorption":
        errs.append("plant.compressor: the generic library has no air-cooled centrifugal chillers; choose screw")
    if p.get("chiller_type") == "absorption" and p["cooling"] == "air":
        errs.append("plant.cooling: absorption chillers need water-cooled heat rejection")
    ahus = l.get("ahus") or []
    if not ahus:
        errs.append("loads.ahus: at least one air-handling unit is needed")
    elif abs(sum(float(a.get("share") or 0) for a in ahus) - 1.0) > 0.02:
        errs.append("loads.ahus: AHU load shares must add up to 100 %")
    return errs
