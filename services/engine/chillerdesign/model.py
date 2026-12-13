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
                    {"name": "Peak", "rate": 0.16, "share_of_cooling": 0.7},
                    {"name": "Off-peak", "rate": 0.11, "share_of_cooling": 0.3},
                ],
                "demand_charge_per_kw_month": 6.0,
                "placeholder": True,
            },
            "economics": {"years": 20, "discount_rate": 0.08, "maintenance_pct_capex": 0.02},
        },
        "brands": {"equipment": "generic", "bms": "generic_bacnet",
                   "overrides": {"chillers": None, "pumps": None, "towers": None}},
        "loads": {"mode": "quick", "building_type": "office", "area_m2": 20000.0, "w_per_m2": None,
                  "peak_kw": None, "diversity": 1.0, "hourly_kw": None, "eflh": None},
        "plant": {
            "cooling": "water",  # water | air
            "compressor": "centrifugal",  # centrifugal | screw
            "topology": "variable_primary",  # variable_primary | primary_secondary
            "arrangement": "parallel",  # parallel (series later)
            "n_duty": 3,
            "redundancy": "N+1",  # N | N+1
            "sizing_margin": 0.10,
            "chws_c": 6.7, "chwr_c": 12.2,
            "cws_c": 32.0, "cwr_c": 37.0,
            "fluid": "water", "glycol_fraction": 0.0,
            "thermal_storage": False, "heat_recovery": False,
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
        "layout": {"positions": {}},
    }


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
    if p["cooling"] == "air" and p["compressor"] == "centrifugal":
        errs.append("plant.compressor: the generic library has no air-cooled centrifugal chillers; choose screw")
    return errs
