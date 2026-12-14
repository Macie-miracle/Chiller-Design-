"""Scenarios and alternative comparison.

Two kinds:
  * operating scenario: changes how the installed plant runs (controls, weather, load scale, setpoints).
    It never changes equipment, so it is compared against the same installed design.
  * design alternative: changes the physical plant (chiller count, heat-rejection type, pumping...).
    "Adopt" applies its patches to the project, which updates the equipment schedule, the schematic and
    the BOQ together because they all read the same model.
"""
from __future__ import annotations

import copy

from ..engine import collect, new_graph
from ..model import set_path, validate
from . import runs

OPERATING_PREFIXES = ("controls.", "simulation.", "loads.load_scale", "project.location.design_")

PRESETS = [
    {"id": "one_vs_two", "name": "1 large chiller vs 2 staged chillers",
     "alternatives": [
         {"name": "1 large chiller", "kind": "design", "patches": [
             {"path": "plant.n_duty", "value": 1}, {"path": "plant.redundancy", "value": "N"}]},
         {"name": "2 staged chillers", "kind": "design", "patches": [
             {"path": "plant.n_duty", "value": 2}, {"path": "plant.redundancy", "value": "N"}]}]},
    {"id": "air_vs_water", "name": "Air-cooled vs water-cooled",
     "alternatives": [
         {"name": "Water-cooled (towers)", "kind": "design", "patches": [{"path": "plant.cooling", "value": "water"}]},
         {"name": "Air-cooled (dry)", "kind": "design", "patches": [
             {"path": "plant.cooling", "value": "air"}, {"path": "plant.compressor", "value": "screw"}]}]},
    {"id": "chws_reset", "name": "CHW supply 6.7 vs 8 degC (operating)",
     "alternatives": [
         {"name": "Design setpoint", "kind": "operating", "patches": []},
         {"name": "CHW reset to 8 degC", "kind": "operating", "patches": [{"path": "controls.chws_setpoint_c", "value": 8.0}]}]},
]


def is_operating(patches: list[dict]) -> bool:
    return all(p["path"].startswith(OPERATING_PREFIXES) for p in patches)


def apply(model: dict, patches: list[dict]) -> dict:
    m = copy.deepcopy(model)
    for p in patches:
        set_path(m, p["path"], p["value"])
    if m["plant"]["cooling"] == "air" and m["plant"]["compressor"] == "centrifugal":
        m["plant"]["compressor"] = "screw"
    return m


def evaluate(model: dict, alt: dict, timestep_min: int = 60) -> dict:
    kind = alt.get("kind") or ("operating" if is_operating(alt.get("patches", [])) else "design")
    if kind == "operating" and not is_operating(alt.get("patches", [])):
        return {"name": alt["name"], "error": "operating scenarios may only change controls, simulation, weather or load"}
    m = apply(model, alt.get("patches", []))
    errs = validate(m)
    if errs:
        return {"name": alt["name"], "kind": kind, "error": "; ".join(errs)}
    data = collect(new_graph().run(m), m)["data"]
    an = runs.annual(m, data, timestep_min=timestep_min, keep_series=False)["results"]
    ch = data["chillers"]
    item = ch.get("model") or {}
    return {
        "name": alt["name"], "kind": kind, "patches": alt.get("patches", []),
        "chillers": f"{ch['n_duty']}{' + 1' if ch['n_total'] > ch['n_duty'] else ''} x {item.get('model_id', '-')}",
        "cooling": m["plant"]["cooling"],
        "delivered_cooling_kwh": an["cooling_kwh"], "unmet_kwh": an["unmet_kwh"], "unmet_hours": an["unmet_hours"],
        "peak_power_kw": an["peak_demand_kw"], "annual_energy_kwh": an["plant_kwh"], "plant_cop": an["plant_cop"],
        "plant_operating_hours": an["plant_operating_hours"], "chiller_hours": an["chiller_hours"],
        "annual_cost": an["total_cost"], "capex": data["boq"]["total"], "lcc": data["lcc"]["lcc"],
        "heat_rejection": "cooling towers" if m["plant"]["cooling"] == "water" else "air-cooled condensers",
        "sample_data": item.get("source") == "GENERIC_SAMPLE",
    }


def compare(model: dict, alternatives: list[dict], timestep_min: int = 60) -> dict:
    rows = [evaluate(model, a, timestep_min) for a in alternatives]
    return {"rows": rows, "model_version": runs.MODEL_VERSION, "timestep_min": timestep_min,
            "note": "Each alternative runs the same weather and load profile through the annual simulation."}
