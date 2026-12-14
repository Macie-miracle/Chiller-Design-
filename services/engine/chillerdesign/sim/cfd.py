"""CFD specialist study: rooftop heat-rejection recirculation.

ChillerDesign does not solve CFD itself. It writes a case definition (geometry, mesh guidance, boundary
conditions) from the live model for an external solver (for example OpenFOAM buoyantSimpleFoam), and
imports the solver's result. A result is shown and used by the plant simulation only after it passes
validation: it must reference the current case (same case id), report convergence, and give an
inlet-temperature rise for every heat-rejection unit in the case.
"""
from __future__ import annotations

import hashlib
import json

from .. import library

SCHEMA = {
    "required": ["case_id", "solver", "solver_version", "mesh_cells", "converged", "final_residual", "units"],
    "units_item": ["id", "inlet_temp_rise_k"],
    "residual_limit": 1e-3,
}


def case(model: dict, data: dict) -> dict:
    plant = model["plant"]
    loc = model["project"]["location"]
    ch = data["chillers"]
    item = ch.get("model") or {}
    cfg = (model["simulation"].get("cfd") or {}).get("settings") or {}
    wind = float(cfg.get("wind_speed_m_s", 3.0))
    wind_dir = float(cfg.get("wind_direction_deg", 180.0))
    n = ch["n_total"]
    units = []
    if plant["cooling"] == "air":
        dims = item.get("dimensions_m") or {"L": 10, "W": 2.3, "H": 2.5}
        q_rej = data["chillers"].get("q_rej_kw_each") or ch.get("capacity_each_kw", 0) * 1.3
        dt_air = 10.0  # condenser air temperature rise (GENERIC assumption)
        flow = q_rej / (1.2 * 1.006 * dt_air)
        for i in range(n):
            units.append({"id": f"CH-{i+1}", "kind": "air_cooled_chiller", "x_m": i * (dims["W"] + 2.5), "y_m": 0.0,
                          "L_m": dims["L"], "W_m": dims["W"], "H_m": dims["H"],
                          "exhaust": {"flow_m3_s": flow, "temp_c": float(loc["design_db_c"]) + dt_air, "direction": "up"},
                          "intake": "sides", "q_rej_kw": q_rej})
    else:
        tw = data.get("tower") or {}
        cell = {"L": 4.0, "W": 4.0, "H": 4.5}  # generic cell envelope (assumption)
        for i in range(tw.get("cells", n)):
            q = tw.get("q_rej_kw_each", 0)
            flow = q / (1.2 * 15.0)  # ~15 kJ/kg enthalpy rise through the tower (assumption)
            units.append({"id": f"CT-{i+1}", "kind": "cooling_tower_cell", "x_m": i * (cell["W"] + 0.5), "y_m": 0.0,
                          "L_m": cell["L"], "W_m": cell["W"], "H_m": cell["H"],
                          "exhaust": {"flow_m3_s": flow, "temp_c": float(plant["cwr_c"]) - 1.0, "saturated": True,
                                      "direction": "up"},
                          "intake": "louvres on two sides", "q_rej_kw": q})
    if not units:
        return {"valid": False, "reason": "no heat-rejection units in the design"}
    h = max(u["H_m"] for u in units)
    span = max(u["x_m"] + u["W_m"] for u in units)
    geometry = {"units": units, "roof_level_m": float(model["piping"].get("static_height_m") or 0),
                "domain": {"upwind_m": 5 * h + span, "downwind_m": 15 * h + span, "lateral_m": 5 * h + span,
                           "height_m": 6 * h}}
    mesh = {"base_cell_m": round(max(h / 4, 0.5), 2), "refinement_near_units_m": round(max(h / 16, 0.1), 3),
            "prism_layers_ground": 5, "target_cells": 3_000_000,
            "notes": "Refine around fan discharges and intakes; check result change < 5 % between two meshes."}
    bcs = {
        "inlet": {"type": "atmospheric boundary layer", "u_ref_m_s": wind, "z_ref_m": 10.0, "roughness_m": 0.3,
                  "direction_deg": wind_dir, "temperature_c": float(loc["design_db_c"]),
                  "wet_bulb_c": float(loc["design_wb_c"])},
        "outlet": {"type": "pressure outlet", "p_gauge_pa": 0},
        "ground_and_roof": {"type": "no-slip wall, adiabatic"},
        "top_and_sides": {"type": "symmetry / slip"},
        "fan_discharges": "velocity inlet with the exhaust flow and temperature of each unit",
        "unit_intakes": "outflow boundary with the same volume flow as the discharge",
    }
    physics = {"solver_hint": "OpenFOAM buoyantSimpleFoam (steady RANS, k-omega SST, Boussinesq or ideal gas)",
               "outputs_required": "mean intake temperature rise above ambient for every unit (K)"}
    body = {"geometry": geometry, "mesh": mesh, "boundary_conditions": bcs, "physics": physics}
    cid = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:12]
    return {"valid": True, "case_id": cid, "study": "rooftop heat-rejection recirculation", **body,
            "result_schema": SCHEMA,
            "result_example": {"case_id": cid, "solver": "OpenFOAM", "solver_version": "11", "mesh_cells": 3100000,
                               "converged": True, "final_residual": 2e-4,
                               "units": [{"id": u["id"], "inlet_temp_rise_k": 0.0} for u in units]}}


def validate_result(model: dict, data: dict, result: dict) -> dict:
    """Check an imported solver result against the current case; return the stored result record."""
    errs = []
    cs = case(model, data)
    for k in SCHEMA["required"]:
        if k not in result:
            errs.append(f"missing field '{k}'")
    if not errs:
        if result["case_id"] != cs.get("case_id"):
            errs.append("result belongs to a different case (the design changed since the case was exported); "
                        "export the case again and re-run the solver")
        if not result.get("converged"):
            errs.append("solver reports the run did not converge")
        try:
            if float(result["final_residual"]) > SCHEMA["residual_limit"]:
                errs.append(f"final residual {result['final_residual']} above {SCHEMA['residual_limit']}")
        except (TypeError, ValueError):
            errs.append("final_residual is not a number")
        if not isinstance(result.get("mesh_cells"), (int, float)) or result["mesh_cells"] <= 0:
            errs.append("mesh_cells must be a positive number")
        ids = {u["id"] for u in cs.get("geometry", {}).get("units", [])}
        got = {}
        for u in result.get("units") or []:
            try:
                got[u["id"]] = float(u["inlet_temp_rise_k"])
            except (KeyError, TypeError, ValueError):
                errs.append(f"unit entry {u} needs id and numeric inlet_temp_rise_k")
        missing = ids - set(got)
        if missing:
            errs.append(f"no result for units: {', '.join(sorted(missing))}")
        if any(v < 0 or v > 20 for v in got.values()):
            errs.append("inlet temperature rise outside 0-20 K")
    if errs:
        return {"valid": False, "errors": errs}
    rises = [float(u["inlet_temp_rise_k"]) for u in result["units"]]
    return {"valid": True, "case_id": result["case_id"], "solver": result["solver"],
            "solver_version": result["solver_version"], "mesh_cells": result["mesh_cells"],
            "final_residual": result["final_residual"], "units": result["units"],
            "inlet_temp_rise_k": sum(rises) / len(rises), "max_rise_k": max(rises),
            "applies_to": "air-cooled condenser entering air" if model["plant"]["cooling"] == "air"
            else "cooling-tower entering wet-bulb"}


def generic_tower_note() -> str:
    return library.generic()["tower"]["source"]
