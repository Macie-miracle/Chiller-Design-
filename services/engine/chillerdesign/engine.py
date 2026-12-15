"""Wires every calculation into the dependency graph.

Node outputs are dicts: {"data": ..., "traces": [Trace], "warnings": [Warning_]}.
"data" is what downstream nodes and the UI consume; the hash used for early
cut-off is taken over "data" only.
"""
from __future__ import annotations

import math

from . import fluids, library
from .boq import build as build_boq
from .calcs import auxiliary, chillers, hydraulics, loads, pumps, topology, tower
from .graph import Graph, Node
from .model import validate
from .trace import Trace, Warning_
from .units import KW_PER_TR


def _out(data, traces=(), warnings=()):
    return {"data": data, "traces": list(traces), "warnings": list(warnings)}


def n_fluids(m, up):
    p = m["plant"]
    chw = fluids.properties(fluids.mean_temp(p["chws_c"], p["chwr_c"]), p["fluid"], float(p["glycol_fraction"] or 0))
    cw = fluids.properties(fluids.mean_temp(p["cws_c"], p["cwr_c"]), "water_fixed" if p["fluid"] == "water_fixed" else "water")
    tr = [Trace("fluids.chw", "Chilled-water fluid properties", round(chw.density, 2), "kg/m3",
                "rho, mu, cp at mean loop temperature",
                {"T_mean": (fluids.mean_temp(p["chws_c"], p["chwr_c"]), "degC", "(CHWS + CHWR) / 2"),
                 "mu": (chw.viscosity, "Pa.s", "dynamic viscosity"), "cp": (round(chw.cp, 1), "J/kg.K", "specific heat")},
                chw.source)]
    return _out({"chw": chw.__dict__, "cw": cw.__dict__}, tr)


def n_loads(m, up):
    peak, eflh, t1, t2 = loads.design_load(m["loads"])
    t3 = Trace("loads.peak_tr", "Design cooling load", round(peak / KW_PER_TR, 1), "TR", "TR = kW / 3.5169",
               {"Q": (round(peak, 1), "kW", "design load")}, "1 TR = 12,000 Btu/h")
    return _out({"peak_kw": peak, "peak_tr": peak / KW_PER_TR, "eflh": eflh}, [t1, t3, t2])


def n_chillers(m, up):
    brand = (m["brands"].get("overrides") or {}).get("chillers") or m["brands"]["equipment"]
    _, info, traces, warns = chillers.select(up["loads"]["data"]["peak_kw"], m["plant"], brand,
                                             float(m["project"]["location"]["design_db_c"]))
    return _out(info, traces, warns)


def n_flows(m, up):
    p = m["plant"]
    ch = up["chillers"]["data"]
    f = up["fluids"]["data"]
    cap = ch.get("capacity_each_kw", 0)
    dt = p["chwr_c"] - p["chws_c"]
    q_chw = cap * 1000 / (f["chw"]["density"] * f["chw"]["cp"] * dt)
    traces = [Trace("flows.chw_each_ls", "CHW flow per chiller", round(q_chw * 1000, 2), "L/s",
                    "Q = P / (rho cp dT)",
                    {"P": (round(cap, 1), "kW", "chiller capacity"), "rho": (round(f["chw"]["density"], 1), "kg/m3", ""),
                     "cp": (round(f["chw"]["cp"], 1), "J/kg.K", ""), "dT": (round(dt, 2), "K", "CHWR - CHWS")},
                    "Energy balance")]
    warns = []
    if dt < 5.0:
        warns.append(Warning_("LOW_DT", "warning", "plant.chwr_c",
                              f"Design CHW delta-T is {dt:.1f} K. Low delta-T raises flow, pipe sizes and pump energy.",
                              "Design for 5.5 to 7 K with coils selected for the same delta-T."))
    q_cw = 0.0
    if p["cooling"] == "water":
        rej = ch.get("q_rej_kw_each") or cap + ch.get("input_kw_each", 0)
        q_cw = rej * 1000 / (f["cw"]["density"] * f["cw"]["cp"] * (p["cwr_c"] - p["cws_c"]))
        traces.append(Trace("flows.cw_each_ls", "CW flow per chiller", round(q_cw * 1000, 2), "L/s",
                            "Q = Q_cond / (rho cp range),  Q_cond = Q_evap + P_input (+ Q_gen for absorption)",
                            {"Q_cond": (round(rej, 1), "kW", "condenser heat rejection at design"),
                             "rho": (round(f["cw"]["density"], 1), "kg/m3", ""), "cp": (round(f["cw"]["cp"], 1), "J/kg.K", ""),
                             "range": (round(p["cwr_c"] - p["cws_c"], 2), "K", "")}, "Energy balance"))
    return _out({"chw_each": q_chw, "cw_each": q_cw, "dt": dt}, traces, warns)


def n_topology(m, up):
    ch = up["chillers"]["data"]
    fl = up["flows"]["data"]
    min_frac = (ch.get("model") or {}).get("min_evap_flow_pct", 40) / 100
    topo = topology.build(m["plant"], m["piping"], fl["chw_each"], fl["cw_each"], ch["n_duty"], ch["n_total"], min_frac,
                          m["loads"].get("ahus"))
    return _out(topo)


_PIPE_CACHE: dict = {}


def n_pipes(m, up):
    f = up["fluids"]["data"]
    props = {"chw": fluids.FluidProps(**f["chw"]), "cw": fluids.FluidProps(**f["cw"])}
    if len(_PIPE_CACHE) > 5000:
        _PIPE_CACHE.clear()
    sized, traces, warns = hydraulics.size_all(up["topology"]["data"], props, m["piping"], _PIPE_CACHE)
    return _out(sized, traces, warns)


def n_hydraulics(m, up):
    lib = library.generic()
    h = m["hydronics"]
    plant = m["plant"]
    ch = up["chillers"]["data"]
    model = ch.get("model") or {}
    sized = up["pipes"]["data"]
    f = up["fluids"]["data"]
    margin = float(h["pump_margin"])
    coil = float(h["coil_dp_kpa"] or lib["coil_dp_kpa"]) * 1000
    cv = float(h["control_valve_dp_kpa"] or lib["control_valve_dp_kpa"]) * 1000
    evap = float(model.get("evap_dp_kpa") or 50) * 1000
    cond = float(model.get("cond_dp_kpa") or 0) * 1000
    tl = lib["tower"]
    circ = hydraulics.circuits(up["topology"]["data"])
    heads, traces = {}, []
    rho_chw, rho_cw = f["chw"]["density"], f["cw"]["density"]
    if plant["topology"] == "primary_secondary":
        heads["chw_primary"], t = hydraulics.circuit_head("chw_primary", circ["chw_primary"], sized,
                                                          [("dp_evap", evap, "chiller evaporator (GENERIC_SAMPLE)")], rho_chw, margin)
        traces.append(t)
        heads["chw_secondary"], t = hydraulics.circuit_head("chw_secondary", circ["chw_secondary"], sized,
                                                            [("dp_coil", coil, "most remote coil (GENERIC_SAMPLE)"),
                                                             ("dp_cv", cv, "coil control valve at design")], rho_chw, margin)
        traces.append(t)
    else:
        heads["chw"], t = hydraulics.circuit_head("chw", circ["chw"], sized,
                                                  [("dp_evap", evap, "chiller evaporator (GENERIC_SAMPLE)"),
                                                   ("dp_coil", coil, "most remote coil (GENERIC_SAMPLE)"),
                                                   ("dp_cv", cv, "coil control valve at design")], rho_chw, margin)
        traces.append(t)
    if plant["cooling"] == "water":
        static = (tl["static_lift_m"] + tl["nozzle_head_m"]) * rho_cw * 9.80665
        heads["cw"], t = hydraulics.circuit_head("cw", circ["cw"], sized,
                                                 [("dp_cond", cond, "chiller condenser (GENERIC_SAMPLE)"),
                                                  ("dp_tower", static, "tower static lift + nozzle (GENERIC_SAMPLE)")],
                                                 rho_cw, margin)
        traces.append(t)
    return _out({"heads_pa": heads, "circuits": circ}, traces)


def n_pumps(m, up):
    lib = library.generic()["pump"]
    topo = up["topology"]["data"]
    fl = up["flows"]["data"]
    heads = up["hydraulics"]["data"]["heads_pa"]
    f = up["fluids"]["data"]
    lst, traces = [], []
    done = {}
    for c in topo["components"]:
        if c["type"] != "pump":
            continue
        role = c["role"]
        if role == "condenser":
            q, dp, rho = fl["cw_each"], heads["cw"], f["cw"]["density"]
        elif role == "primary_constant" and "chw_primary" in heads:
            q, dp, rho = fl["chw_each"], heads["chw_primary"], f["chw"]["density"]
        elif role == "secondary_variable":
            q, dp, rho = fl["chw_each"], heads["chw_secondary"], f["chw"]["density"]
        else:
            q, dp, rho = fl["chw_each"], heads["chw"], f["chw"]["density"]
        sel, t = pumps.select(c["tag"], q, dp, rho, lib["efficiency"], lib["motor_efficiency"])
        sel.update({"role": role, "standby": c.get("standby", False)})
        lst.append(sel)
        if role not in done:  # one set of traces per pump group
            traces += t
            done[role] = True
    return _out({"list": lst}, traces)


def n_tower(m, up):
    p = m["plant"]
    if p["cooling"] != "water":
        return _out({})
    ch = up["chillers"]["data"]
    f = up["fluids"]["data"]["cw"]
    wb = m["project"]["location"]["design_wb_c"]
    cap = ch.get("capacity_each_kw", 0)
    data, traces, warns = tower.size(cap, (ch.get("q_rej_kw_each") or cap) - cap, ch["n_total"],
                                     ch["n_duty"], p["cws_c"], p["cwr_c"], wb, f["density"], f["cp"],
                                     library.generic()["tower"])
    return _out(data, traces, warns)


def n_aux(m, up):
    h = m["hydronics"]
    p = m["plant"]
    topo = up["topology"]["data"]
    sized = up["pipes"]["data"]
    f = up["fluids"]["data"]
    vol_chw = sum(sized[x["id"]]["volume_m3"] for x in topo["pipes"] if x["loop"] == "chw")
    vs = vol_chw * float(h["volume_allowance"])
    tank, t1 = auxiliary.expansion_tank(vs, float(h["fill_temp_c"]), float(h["max_temp_c"]),
                                        float(m["piping"]["static_height_m"]), f["chw"]["density"],
                                        float(h["relief_margin_kpa"]) * 1000)
    traces = [Trace("aux.system_volume_m3", "CHW system water volume", round(vs, 2), "m3",
                    "Vs = sum(pipe volume) x allowance",
                    {"V_pipes": (round(vol_chw, 2), "m3", "from sized pipes"),
                     "allowance": (h["volume_allowance"], "-", "coils, chillers and terminal piping (assumption)")},
                    "Concept assumption"), t1]
    sep_dn = sized["P-CHWR-MAIN"]["dn"]
    data = {"expansion_tank": tank, "air_separator_dn": sep_dn, "system_volume_m3": vs}
    ch = up["chillers"]["data"]
    byp_q = up["flows"]["data"]["chw_each"] * (ch.get("model") or {}).get("min_evap_flow_pct", 40) / 100
    sg = f["chw"]["density"] / 999.0
    dp_byp = up["hydraulics"]["data"]["heads_pa"].get("chw", 0) * 0.3 or 50_000
    valve, t = auxiliary.valve_kvs("CV-BYP", byp_q, dp_byp, sg)
    data["bypass_valve"] = valve
    traces.append(t)
    if p["cooling"] == "water":
        tw = up["tower"]["data"]
        mk, ts = auxiliary.makeup_water(tw["q_rej_kw_each"] * tw["duty_cells"], tw["flow_m3s_each"] * tw["duty_cells"],
                                        float(h["cycles_of_concentration"]),
                                        library.generic()["tower"]["drift_pct_of_flow"])
        data["makeup"] = mk
        traces += ts
    return _out(data, traces)


def n_energy(m, up):
    """Annual energy from the plant simulation on 576 representative hours (month x weekday/weekend x hour).

    Same equipment, tower and pump models as the full 8,760-h run in the Simulation tab, so the live KPI
    and the detailed run agree to within the averaging of the representative days.
    """
    from .sim import runs

    data = {k: up[k]["data"] for k in ("chillers", "loads", "pumps", "tower", "fluids", "flows", "topology")}
    ty = runs.typical_year(m, data)
    ch = up["chillers"]["data"]
    pl = up["pumps"]["data"]["list"]
    tw = up["tower"]["data"]
    tariff = m["project"]["tariff"]
    econ = m["project"]["economics"]
    peak_kw_load = up["loads"]["data"]["peak_kw"]
    pk = ty["peak_op"]
    design_kw = pk["plant_kw"]
    peak_tr = pk["delivered_kw"] / KW_PER_TR
    plant_kw_tr = design_kw / peak_tr if peak_tr else 0
    annual = ty["plant_kwh"]
    demand_cost = design_kw * float(tariff["demand_charge_per_kw_month"]) * 12
    thermal = ty["heat_input_kwh"] * float(m["simulation"].get("thermal_rate_per_kwh") or 0)
    cost = ty["energy_cost"] + demand_cost + thermal
    blended = ty["energy_cost"] / annual if annual else 0
    connected = (ch.get("input_kw_each", 0) * ch["n_total"] + sum(p["motor_kw"] for p in pl)
                 + tw.get("fan_kw_each", 0) * tw.get("cells", 0))
    sample = (ch.get("model") or {}).get("source") == "GENERIC_SAMPLE"
    traces = [
        Trace("energy.plant_kw_per_tr", "Plant efficiency at design", round(plant_kw_tr, 3), "kW/TR",
              "(P_chillers + P_pumps + P_fans + P_aux) / Q_peak",
              {"P_chillers": (round(pk["chiller_kw"], 1), "kW",
                              f"{pk['n_on']} chillers at {pk['plr']*100:.0f} % load, design weather"),
               "P_pumps": (round(pk["chw_pump_kw"] + pk["cw_pump_kw"], 1), "kW", "CHW + CW pumps, electrical"),
               "P_fans": (round(pk["fan_kw"], 1), "kW", "tower / condenser fans"),
               "P_aux": (round(pk["plant_kw"] - pk["chiller_kw"] - pk["chw_pump_kw"] - pk["cw_pump_kw"] - pk["fan_kw"], 1),
                         "kW", "other auxiliaries"),
               "Q_peak": (round(peak_tr, 1), "TR", "design load delivered")},
              "Plant operating-point model (docs/simulation.md)", sample_data=sample),
        Trace("energy.annual_kwh", "Annual plant energy", round(annual), "kWh/yr",
              "E = sum over representative hours (P_plant x hours represented)",
              {"steps": (ty["steps"], "-", "month x weekday/weekend x hour-of-day averages of the 8,760-h year"),
               "Q_cooling": (round(ty["cooling_kwh"]), "kWh", "cooling delivered"),
               "E_chillers": (round(ty["chiller_kwh"]), "kWh", ""), "E_pumps": (round(ty["pump_kwh"]), "kWh", ""),
               "E_fans": (round(ty["fan_kwh"]), "kWh", ""), "E_aux": (round(ty["aux_kwh"]), "kWh", "")},
              f"Plant simulation; weather: {ty['weather_source']}; load: {ty['load_source']}", sample_data=sample,
              notes="Run the full 8,760-h or sub-hourly simulation in the Simulation tab for hourly detail."),
        Trace("energy.annual_cost", "Annual energy cost", round(cost), m["project"]["currency"],
              "C = sum(E_h x TOU rate_h) + design kW x demand charge x 12 (+ heat input x thermal rate)",
              {"E": (round(annual), "kWh", ""), "rate": (round(blended, 4), "USD/kWh", "average of the time-of-use rates"),
               "demand": (tariff["demand_charge_per_kw_month"], "USD/kW-month", "demand charge"),
               "kW": (round(design_kw, 1), "kW", "plant design demand")},
              "Project tariff" + (" (PLACEHOLDER values: enter your utility tariff)" if tariff.get("placeholder") else "")),
    ]
    return _out({"design_kw": design_kw, "plant_kw_per_tr": plant_kw_tr, "annual_kwh": annual, "annual_cost": cost,
                 "cooling_kwh": ty["cooling_kwh"], "unmet_kwh": ty["unmet_kwh"], "heat_input_kwh": ty["heat_input_kwh"],
                 "blended_rate": blended, "demand_cost": demand_cost, "connected_kw": connected,
                 "years": econ["years"], "discount_rate": econ["discount_rate"],
                 "maintenance_pct": econ["maintenance_pct_capex"], "design_load_kw": peak_kw_load}, traces)


def n_instruments(m, up):
    """Field devices and equipment control interfaces (control schematic, points list, controls BOQ)."""
    from .controls import instruments

    ch = up["chillers"]["data"]
    dev = instruments.build(m["plant"], up["topology"]["data"], ch["n_duty"], ch["n_total"])
    return _out({"devices": dev, "summary": instruments.summary(dev)})


def n_controls(m, up):
    """BACnet points list, alarms, controller sizing and sequences of operation (Phase 5)."""
    from .controls import points, sequences

    dev = up["instruments"]["data"]["devices"]
    ch = up["chillers"]["data"]
    res = points.build(dev, m["plant"], m["controls"], ch["n_total"], m["brands"].get("bms", "generic_bacnet"))
    data = {"chillers": ch, "flows": up["flows"]["data"], "pipes": up["pipes"]["data"], "topology": up["topology"]["data"]}
    res["sequences"] = sequences.build(m, data, dev)
    sm = res["summary"]
    c = res["controllers"]
    t = Trace("controls.points", "BMS points", sm["total"], "points",
              "points = hardwired (AI + AO + BI + BO) + BACnet integration + software",
              {"AI": (sm["hardwired"]["AI"], "-", "analog inputs"), "AO": (sm["hardwired"]["AO"], "-", "analog outputs"),
               "BI": (sm["hardwired"]["BI"], "-", "binary inputs"), "BO": (sm["hardwired"]["BO"], "-", "binary outputs"),
               "integration": (sm["integration"], "-", "read from chiller controllers and drives over BACnet"),
               "software": (sm["software"], "-", "plant controller setpoints and calculated values")},
              "Points list from the field-device list (Controls tab)")
    t2 = Trace("controls.controllers", "Plant controllers and I/O modules", c["controllers"] + c["modules"], "no",
               "smallest controller + module count with installed I/O >= hardwired I/O x (1 + spare)",
               {"UI": (c["required"]["UI"], "-", "universal inputs needed incl. spare"),
                "AO": (c["required"]["AO"], "-", "analog outputs needed incl. spare"),
                "BO": (c["required"]["BO"], "-", "binary outputs needed incl. spare"),
                "spare": (c["spare_pct"], "%", "spare capacity")},
               "GENERIC_SAMPLE controller I/O; replace with the BMS brand's product data", sample_data=True,
               notes=f"{c['controllers']} controller(s) + {c['modules']} module(s)")
    return _out(res, [t, t2])


def n_boq(m, up):
    ctx = {"plant": m["plant"], "piping": m["piping"], "chillers": up["chillers"]["data"],
           "pumps": up["pumps"]["data"], "tower": up["tower"]["data"], "topology": up["topology"]["data"],
           "pipes": up["pipes"]["data"], "aux": up["aux"]["data"], "energy": up["energy"]["data"],
           "controls": up["controls"]["data"], "instruments": up["instruments"]["data"]}
    b = build_boq(ctx, m["costs"], m["brands"])
    warns = []
    if b["placeholder_rates"]:
        warns.append(Warning_("PLACEHOLDER_RATES", "info", "boq", "BOQ uses placeholder unit rates.",
                              "Enter your own rates in the BOQ tab rate editor."))
    return _out(b, [], warns)


def n_lcc(m, up):
    e = up["energy"]["data"]
    capex = up["boq"]["data"]["total"]
    r, n = float(e["discount_rate"]), int(e["years"])
    pv = (1 - (1 + r) ** -n) / r if r > 0 else n
    annual = e["annual_cost"] + capex * float(e["maintenance_pct"])
    lcc = capex + annual * pv
    t = Trace("lcc.total", "Lifecycle cost (present value)", round(lcc), m["project"]["currency"],
              "LCC = Capex + (C_energy + C_maint) x [1 - (1 + r)^-n] / r",
              {"Capex": (round(capex), "USD", "BOQ total"), "C_energy": (round(e["annual_cost"]), "USD/yr", ""),
               "C_maint": (round(capex * float(e["maintenance_pct"])), "USD/yr", "% of capex (assumption)"),
               "r": (r, "-", "discount rate"), "n": (n, "yr", "study period")},
              "Uniform present-worth factor (NIST Handbook 135 method)")
    return _out({"capex": capex, "lcc": lcc, "pv_factor": pv}, [t])


NODES = [
    Node("fluids", n_fluids, ["plant.chws_c", "plant.chwr_c", "plant.cws_c", "plant.cwr_c", "plant.fluid",
                              "plant.glycol_fraction"]),
    Node("loads", n_loads, ["loads"]),
    Node("chillers", n_chillers, ["plant", "brands"], ["loads"]),
    Node("flows", n_flows, ["plant"], ["fluids", "chillers"]),
    Node("topology", n_topology, ["plant", "piping", "loads.ahus"], ["chillers", "flows"]),
    Node("pipes", n_pipes, ["piping"], ["topology", "fluids"]),
    Node("hydraulics", n_hydraulics, ["hydronics", "plant"], ["pipes", "chillers", "fluids", "topology"]),
    Node("pumps", n_pumps, [], ["hydraulics", "flows", "topology", "fluids"]),
    Node("tower", n_tower, ["plant", "project.location"], ["chillers", "fluids"]),
    Node("aux", n_aux, ["hydronics", "piping", "plant"], ["pipes", "topology", "fluids", "tower", "flows",
                                                          "hydraulics", "chillers"]),
    Node("energy", n_energy, ["project.tariff", "project.economics", "project.currency", "project.location",
                              "controls", "simulation", "loads", "plant"],
         ["chillers", "loads", "pumps", "tower", "fluids", "flows", "topology"]),
    Node("instruments", n_instruments, ["brands.bms"], ["topology", "chillers"]),
    Node("controls", n_controls, ["controls", "hydronics", "brands.bms", "plant"],
         ["instruments", "chillers", "flows", "pipes", "topology"]),
    Node("boq", n_boq, ["costs", "brands", "piping.material"],
         ["chillers", "pumps", "tower", "topology", "pipes", "aux", "energy", "controls", "instruments"]),
    Node("lcc", n_lcc, ["project.economics", "project.currency"], ["boq", "energy"]),
]


def new_graph() -> Graph:
    return Graph(NODES)


def collect(outputs: dict, model: dict) -> dict:
    traces, warns = {}, []
    for name, out in outputs.items():
        for t in out["traces"]:
            traces[t.key] = t.to_dict()
        warns += [w.to_dict() for w in out["warnings"]]
    for e in validate(model):
        path, msg = e.split(": ", 1)
        warns.append({"code": "INPUT", "severity": "error", "target": path, "message": msg, "fix": ""})
    data = {k: v["data"] for k, v in outputs.items()}
    return {"data": data, "traces": traces, "warnings": warns}
