"""Quasi-steady plant operating point: the core shared by design-point, annual and reference runs.

For one time step it takes the building load, the weather and the controls, and returns every
equipment operating point with the energy balance closed:

  * staging: chillers on = smallest count whose available capacity x stage-up PLR covers the load
    (dynamic mode adds the delays and minimum run/off times)
  * each running chiller carries an equal share; delivered = min(load, available); unmet = rest
  * water-cooled: chiller power and condenser duty are solved together with the cooling tower:
        tower leaving water -> chiller condenser inlet -> compressor power -> condenser duty -> tower
    (fixed-point iteration, converged to 0.005 K). Tower fans modulate to hold the CW setpoint;
    CW never goes below the chillers' minimum entering temperature (a tower bypass holds it).
  * air-cooled: condenser air enters at the outdoor dry-bulb (+ CFD recirculation rise when a valid
    CFD result is imported); condenser fans are added only if the chiller's power curve excludes them.
  * absorption: generator heat input is reported separately (thermal), solution pump as electricity.
  * whole-plant electricity = chillers + CHW pumps + CW pumps + tower/condenser fans + auxiliaries,
    each load counted once (see `power_includes` of the chiller data).
"""
from __future__ import annotations

import math

from .. import library
from .equipment import chiller_point, tower_point


def cfd_result_current(model: dict, data: dict) -> bool:
    """A stored CFD result applies only while it matches the case built from the current design."""
    from .cfd import case

    res = (model["simulation"].get("cfd") or {}).get("result") or {}
    return bool(res.get("valid")) and res.get("case_id") == case(model, data).get("case_id")


def context(model: dict, data: dict) -> dict:
    """Constants for repeated operating-point solves (built once per run)."""
    plant = model["plant"]
    ctl = model["controls"]
    sim = model["simulation"]
    ch = data["chillers"]
    item = ch.get("model") or {}
    lib = library.generic()
    loc = model["project"]["location"]
    tw = data.get("tower") or {}
    pumps = data["pumps"]["list"]
    f = data["fluids"]
    water = plant["cooling"] == "water"
    approach_d = plant["cws_c"] - loc["design_wb_c"]
    if approach_d <= 0.5:
        approach_d = lib["tower"]["min_approach_k"]
    tower_design = None
    if water and tw:
        tower_design = {"q_rej_kw_each": tw["q_rej_kw_each"], "approach_k": approach_d,
                        "fan_kw_each": tw["fan_kw_each"], "approach_exponent": lib["tower"]["approach_exponent"],
                        "fan_speed_exponent": lib["tower"]["fan_speed_exponent"]}
    chw_pumps = [p for p in pumps if p["role"] != "condenser"]
    cw_pumps = [p for p in pumps if p["role"] == "condenser"]
    cfd = sim.get("cfd") or {}
    rise = 0.0
    res = cfd.get("result") or {}
    if res.get("valid") and cfd_result_current(model, data):
        rise = float(res.get("inlet_temp_rise_k") or 0.0)
    includes = item.get("power_includes", ["compressor"])
    return {
        "model": model, "data": data, "plant": plant, "ctl": ctl, "item": item, "water": water,
        "n_total": ch["n_total"], "n_duty": ch["n_duty"], "cap_each": ch.get("capacity_each_kw", 0.0),
        "chws_sp": float(ctl.get("chws_setpoint_c") or plant["chws_c"]),
        "cws_sp": float(ctl.get("cws_setpoint_c") or plant["cws_c"]),
        "min_ecwt": float(ctl.get("min_ecwt_c") or item.get("min_ecwt_c", 15.5)),
        "chw_rho": f["chw"]["density"], "chw_cp": f["chw"]["cp"], "cw_rho": f["cw"]["density"], "cw_cp": f["cw"]["cp"],
        "chw_each_m3s": data["flows"]["chw_each"], "cw_each_m3s": data["flows"]["cw_each"],
        "dt_design": plant["chwr_c"] - plant["chws_c"],
        "min_flow_frac": float(item.get("min_evap_flow_pct", 40)) / 100,
        "tower": tower_design, "cells": tw.get("cells", 0),
        "chw_pumps": chw_pumps, "cw_pumps": cw_pumps,
        "topology": plant["topology"],
        "heat_recovery": float(plant.get("heat_recovery_fraction") or 0.0) if plant.get("heat_recovery") else 0.0,
        "includes": includes,
        "cond_fan_kw_per_kw": 0.0 if (water or "condenser_fans" in includes) else
        lib["air_cooled"]["condenser_fan_kw_per_kw_rejected"],
        "aux_kw": float(sim.get("auxiliaries_kw") or 0.0),
        "aux_override": sim.get("auxiliary_override_kw"),
        "recirc_rise_k": rise,
        "peak_kw": data["loads"]["peak_kw"],
        "pump_curve": None,  # set by callers that pre-compute the network pump curve
        "dp_ratio": 0.4,  # DP setpoint / pump design head for the analytical VS pump curve
    }


def staged_count(ctx: dict, load_kw: float, cap_each: float) -> int:
    n_max = ctx["n_total"] if ctx["ctl"].get("use_standby") else ctx["n_duty"]
    if load_kw <= 0:
        return 0
    up = float(ctx["ctl"].get("stage_up_plr", 0.9))
    for n in range(1, n_max + 1):
        if load_kw <= n * cap_each * up:
            return n
    return n_max


def _vs_pump_kw(design_kw: float, ff: float, dp_ratio: float, min_speed: float) -> float:
    """Variable-speed pump with a DP setpoint: H/H_d = r + (1 - r) ff^2, P/P_d = ff x H/H_d (eta constant)."""
    if ff <= 0:
        return 0.0
    h = dp_ratio + (1 - dp_ratio) * ff**2
    return design_kw * max(ff * h, min_speed**3)


def operate(ctx: dict, load_kw: float, db: float, wb: float, n_on: int | None = None,
            chws_sp: float | None = None, cws_sp: float | None = None) -> dict:
    item = ctx["item"]
    t_chws = chws_sp if chws_sp is not None else ctx["chws_sp"]
    cws_target = max(cws_sp if cws_sp is not None else ctx["cws_sp"], ctx["min_ecwt"])
    if n_on is None:
        n_on = staged_count(ctx, load_kw, ctx["cap_each"])
    res = {"load_kw": load_kw, "db_c": db, "wb_c": wb, "n_on": n_on, "chws_c": t_chws, "limits": [],
           "converged": True, "iterations": 0}
    if n_on <= 0 or load_kw <= 0:
        res.update({"delivered_kw": 0.0, "unmet_kw": max(load_kw, 0.0), "chiller_kw": 0.0, "chw_pump_kw": 0.0,
                    "cw_pump_kw": 0.0, "fan_kw": 0.0, "aux_kw": ctx["aux_kw"], "plant_kw": ctx["aux_kw"],
                    "q_rej_kw": 0.0, "q_gen_kw": 0.0, "plr": 0.0, "cop_chiller": 0.0, "chw_flow_m3s": 0.0,
                    "cw_flow_m3s": 0.0, "t_cw_in_c": None, "t_cw_out_c": None, "fan_speed": 0.0,
                    "chwr_c": t_chws, "cap_avail_kw": 0.0})
        return res
    q_each = load_kw / n_on
    if ctx["water"]:
        wb = wb + ctx["recirc_rise_k"]  # imported CFD recirculation raises the tower entering wet-bulb
        cw_flow_each = ctx["cw_each_m3s"] * ctx["cw_rho"]  # kg/s per chiller (constant-speed CW pump)
        t_in = cws_target
        pt = tp = None
        for it in range(1, 41):
            pt = chiller_point(item, q_each, t_chws, t_cw_in=t_in, cw_flow_kg_s=cw_flow_each,
                               cp_cw=ctx["cw_cp"], heat_recovery_frac=ctx["heat_recovery"])
            tp = tower_point(pt.q_cond_kw * n_on, cw_flow_each * n_on, ctx["cw_cp"], wb, n_on, ctx["tower"],
                             cws_target, float(ctx["ctl"].get("tower_fan_min_speed", 0.2)))
            t_new = max(tp.t_out_c, ctx["min_ecwt"])
            res["iterations"] = it
            if abs(t_new - t_in) < 0.005:
                t_in = t_new
                break
            t_in = 0.5 * (t_in + t_new) if it > 10 else t_new
        else:
            res["converged"] = False
            res["limits"].append("chiller / tower coupling did not converge in 40 iterations")
        res.update({"t_cw_in_c": t_in, "t_cw_out_c": pt.t_cond_lvg_c, "fan_speed": tp.fan_speed,
                    "fan_kw": tp.fan_kw, "approach_k": tp.approach_k, "range_k": tp.range_k,
                    "cw_flow_m3s": ctx["cw_each_m3s"] * n_on})
        res["limits"] += tp.limits
        if tp.t_out_c < ctx["min_ecwt"] - 0.01:
            res["limits"].append(f"tower bypass active: CW held at minimum {ctx['min_ecwt']:.1f} degC")
        cw_pump = sum(p["elec_kw"] for p in ctx["cw_pumps"][:n_on])
    else:
        t_air = db + ctx["recirc_rise_k"]
        pt = chiller_point(item, q_each, t_chws, t_air=t_air)
        fan = pt.q_cond_kw * n_on * ctx["cond_fan_kw_per_kw"]
        res.update({"t_cw_in_c": None, "t_cw_out_c": None, "fan_speed": 1.0 if fan else 0.0, "fan_kw": fan,
                    "condenser_air_in_c": t_air, "condenser_air_out_c": pt.t_cond_lvg_c, "cw_flow_m3s": 0.0})
        cw_pump = 0.0
    res["limits"] += pt.limits
    delivered = pt.q_evap_kw * n_on
    # CHW flow and pumps
    chw_cp_rho = ctx["chw_rho"] * ctx["chw_cp"]
    q_design_tot = ctx["chw_each_m3s"] * ctx["n_duty"]
    topo = ctx["topology"]
    flow_load = delivered * 1000 / (chw_cp_rho * ctx["dt_design"])
    min_flow = ctx["chw_each_m3s"] * ctx["min_flow_frac"] * n_on
    pumps = ctx["chw_pumps"]
    if topo == "constant_primary":
        flow = ctx["chw_each_m3s"] * n_on
        chw_pump = sum(p["elec_kw"] for p in pumps[:n_on])
    elif topo == "primary_secondary":
        flow = flow_load
        prim = [p for p in pumps if p["role"] == "primary_constant"]
        sec = [p for p in pumps if p["role"] == "secondary_variable" and not p["standby"]]
        chw_pump = sum(p["elec_kw"] for p in prim[:n_on]) + _sec_kw(ctx, sec, flow / q_design_tot)
    else:
        flow = max(flow_load, min_flow)
        duty = [p for p in pumps if not p["standby"]]
        chw_pump = _sec_kw(ctx, duty, flow / q_design_tot)
    chwr = t_chws + delivered * 1000 / (chw_cp_rho * flow) if flow > 0 else t_chws
    aux = ctx["aux_kw"]
    other = chw_pump + cw_pump + res["fan_kw"]
    if ctx["aux_override"] is not None:
        other = float(ctx["aux_override"])
        chw_pump = cw_pump = 0.0
        res["fan_kw"] = 0.0
    chiller_kw = pt.power_kw * n_on
    res.update({
        "delivered_kw": delivered, "unmet_kw": max(load_kw - delivered, 0.0), "chiller_kw": chiller_kw,
        "chw_pump_kw": chw_pump, "cw_pump_kw": cw_pump, "aux_kw": aux,
        "auxiliaries_total_kw": other + aux,
        "plant_kw": chiller_kw + other + aux,
        "q_rej_kw": pt.q_cond_kw * n_on, "q_gen_kw": pt.q_gen_kw * n_on, "q_recovered_kw":
            (pt.q_evap_kw + pt.power_kw) * ctx["heat_recovery"] * n_on,
        "plr": pt.plr, "cop_chiller": pt.cop, "cap_avail_kw": pt.cap_avail_kw * n_on,
        "chw_flow_m3s": flow, "chwr_c": chwr, "cycling": pt.cycling,
        "chiller_iterations": pt.iterations, "chiller_converged": pt.converged,
    })
    if not pt.converged:
        res["converged"] = False
    return res


def _sec_kw(ctx: dict, pumps: list[dict], ff: float) -> float:
    if not pumps:
        return 0.0
    design = sum(p["elec_kw"] for p in pumps)
    pc = ctx.get("pump_curve")
    if pc:
        from .hydraulic import interp
        return interp(pc["flow_frac"], pc["kw"], ff)
    return _vs_pump_kw(design, ff, ctx["dp_ratio"], float(ctx["ctl"].get("pump_min_speed", 0.3)))


def plant_cop(res: dict) -> float:
    return res["delivered_kw"] / res["plant_kw"] if res.get("plant_kw") else 0.0
