"""Simulation runs: design-point sizing, annual (hourly / sub-hourly) energy, and the run record.

Every run returns a record with the inputs it used, the assumptions, units, curve sources and the model
version, so a result can be reproduced (and is reproduced by the calc notes).
"""
from __future__ import annotations

import hashlib
import json
import math

from . import MODEL_VERSION
from . import airside, profiles
from .plant import context, operate
from ..units import KW_PER_TR

UNITS = {"power": "kW", "energy": "kWh", "temperature": "degC", "flow": "m3/s (shown as L/s)", "pressure": "Pa",
         "capacity": "kW and TR (1 TR = 3.5169 kW)"}


def model_hash(model: dict) -> str:
    m = {k: v for k, v in model.items() if k != "layout"}
    return hashlib.sha256(json.dumps(m, sort_keys=True, default=str).encode()).hexdigest()[:16]


def curve_sources(model: dict, data: dict) -> list[dict]:
    ch = data["chillers"].get("model") or {}
    out = [{"equipment": f"Chillers {ch.get('model_id', '')}", "curve": "capacity, full and part-load power",
            "source": ch.get("source", ""), "power_includes": ch.get("power_includes", ["compressor"]),
            "rating": (ch.get("rating") or {}).get("basis", "")},
           {"equipment": "Pumps", "curve": "quadratic H-Q through the design point, shut-off 1.25 x design head",
            "source": "GENERIC_SAMPLE"},
           {"equipment": "Fluid properties", "curve": data["fluids"]["chw"].get("source", ""),
            "source": "fixed rho 1000 / cp 4180 (reference)" if model["plant"]["fluid"] == "water_fixed" else
            data["fluids"]["chw"].get("source", "")}]
    if model["plant"]["cooling"] == "water":
        out.append({"equipment": "Cooling towers", "curve": "approach vs load^0.75, fan-speed effect s^-0.5, fan power s^3",
                    "source": "GENERIC_SAMPLE"})
    else:
        out.append({"equipment": "Air-cooled condensers", "curve": "condensing temperature = air + 15 K x PLR",
                    "source": "GENERIC_SAMPLE"})
    return out


def assumptions(model: dict, data: dict) -> list[str]:
    p = model["plant"]
    c = model["controls"]
    s = model["simulation"]
    a = [
        "Quasi-steady operating point each time step (dynamic effects only in the dynamic mode).",
        f"CHW supply setpoint {c.get('chws_setpoint_c') or p['chws_c']} degC; chillers share load equally.",
        f"Staging: next chiller when load exceeds {c.get('stage_up_plr', 0.9)*100:.0f} % of running capacity; "
        f"standby chillers {'may' if c.get('use_standby') else 'do not'} run.",
        "All compressor input reaches the condenser (Q_cond = Q_evap + P); heat recovery "
        + (f"recovers {float(p.get('heat_recovery_fraction') or 0)*100:.0f} % of condenser heat." if p.get("heat_recovery")
           else "disabled."),
    ]
    if p["cooling"] == "water":
        a.append(f"Tower fans modulate to hold condenser water at {c.get('cws_setpoint_c') or p['cws_c']} degC "
                 f"(minimum {c.get('min_ecwt_c', 15.5)} degC). Constant-speed CW pump per running chiller.")
    else:
        a.append("Air-cooled condensers take outdoor dry-bulb air"
                 + (" plus the imported CFD recirculation rise." if (s.get("cfd") or {}).get("result", {}) and
                    (s["cfd"]["result"] or {}).get("valid") else "."))
    if s.get("auxiliary_override_kw") is not None:
        a.append(f"Pumps, fans and other auxiliaries replaced by a fixed {s['auxiliary_override_kw']} kW (reference test).")
    elif s.get("auxiliaries_kw"):
        a.append(f"Other plant auxiliaries {s['auxiliaries_kw']} kW whenever the plant runs.")
    a.append("Generic equipment curves are GENERIC_SAMPLE data, not manufacturer data.")
    return a


def record(model: dict, data: dict, mode: str, results: dict, warnings: list[str], extra: dict | None = None) -> dict:
    conv = results.get("converged", True)
    return {"mode": mode, "model_version": MODEL_VERSION, "engine_inputs_hash": model_hash(model),
            "units": UNITS, "assumptions": assumptions(model, data), "curve_sources": curve_sources(model, data),
            "inputs": {"plant": model["plant"], "controls": model["controls"],
                       "simulation": {k: v for k, v in model["simulation"].items() if k not in ("scenarios",)},
                       "location": model["project"]["location"]},
            "converged": conv, "warnings": warnings, "results": results, **(extra or {})}


# ---------------------------------------------------------------------------------------------
# Design point
# ---------------------------------------------------------------------------------------------

def design_point(model: dict, data: dict) -> dict:
    loc = model["project"]["location"]
    db, wb = float(loc["design_db_c"]), float(loc["design_wb_c"])
    plant = model["plant"]
    ch = data["chillers"]
    peak_design = data["loads"]["peak_kw"]
    wx = profiles.weather_year(model)
    has_profiles = any(a.get("hourly_kw") for a in model["loads"]["ahus"]) or (
        model["loads"].get("mode") == "hourly" and model["loads"].get("hourly_kw"))
    warns = []
    if has_profiles:
        per, src = profiles.ahu_loads(model, peak_design, wx)
        cp = profiles.coincident_peak(per)
        peak = cp["coincident_kw"]
        basis = f"coincident peak of the imported zone/AHU profiles (hour {cp['hour']}); {src}"
        per_ahu = cp["per_ahu_at_peak_kw"]
    else:
        shares = {a["id"]: float(a.get("share") or 0) for a in model["loads"]["ahus"]}
        tot = sum(shares.values()) or 1
        peak = peak_design * float(model["simulation"].get("load_scale") or 1.0)
        per_ahu = {k: peak * v / tot for k, v in shares.items()}
        cp = {"coincident_kw": peak, "sum_of_peaks_kw": peak, "diversity": 1.0, "per_ahu_peak_kw": per_ahu}
        basis = "project design load split by AHU share (no profiles imported, so peaks are coincident)"
    margin = float(plant.get("sizing_margin", 0.1))
    required = peak * (1 + margin)
    item = ch.get("model") or {}
    sel_each = ch.get("capacity_each_kw", 0.0)
    selected = sel_each * ch["n_duty"]
    rho_cp = data["fluids"]["chw"]["density"] * data["fluids"]["chw"]["cp"]
    dt = plant["chwr_c"] - plant["chws_c"]
    chw_flow = peak * 1000 / (rho_cp * dt)
    ctx = context(model, data)
    op = operate(ctx, peak, db, wb, n_on=min(max(ctx["n_duty"], 1), ctx["n_duty"]) if peak > 0 else 0)
    cw_flow = 0.0
    if plant["cooling"] == "water":
        rng = plant["cwr_c"] - plant["cws_c"]
        cw_flow = op["q_rej_kw"] * 1000 / (data["fluids"]["cw"]["density"] * data["fluids"]["cw"]["cp"] * rng)
    air = airside.all_ahus(model, per_ahu, db, wb, dt, rho_cp)
    margin_pct = (selected / peak - 1) * 100 if peak else 0
    if selected < peak:
        warns.append(f"Selected duty capacity {selected:.0f} kW is below the coincident peak {peak:.0f} kW.")
    if op["unmet_kw"] > 1e-6:
        warns.append(f"At the design condition the chillers deliver {op['delivered_kw']:.0f} kW; "
                     f"{op['unmet_kw']:.0f} kW unmet.")
    warns += op["limits"]
    for a in air:
        if not a["wet_coil"] and a["q_kw"] > 0:
            warns.append(f"{a['id']}: dry coil at design, no dehumidification (check supply-air setpoint).")
    res = {
        "converged": op["converged"],
        "load_basis": basis,
        "coincident_peak_kw": peak, "sum_of_peaks_kw": cp["sum_of_peaks_kw"], "diversity": cp["diversity"],
        "per_ahu_kw": per_ahu,
        "required_capacity_kw": required, "required_capacity_tr": required / KW_PER_TR, "sizing_margin": margin,
        "selected_model": item.get("model_id"), "selected_each_kw": sel_each, "n_duty": ch["n_duty"],
        "n_total": ch["n_total"], "selected_capacity_kw": selected, "selected_capacity_tr": selected / KW_PER_TR,
        "capacity_margin_pct": margin_pct,
        "available_at_design_kw": op.get("cap_avail_kw", 0.0),
        "chw_flow_m3s": chw_flow, "cw_flow_m3s": cw_flow,
        "operating_point": op, "air_side": air,
        "plant_kw": op["plant_kw"], "plant_cop": op["delivered_kw"] / op["plant_kw"] if op["plant_kw"] else 0,
        "design_db_c": db, "design_wb_c": wb,
    }
    return record(model, data, "design_point", res, warns)


# ---------------------------------------------------------------------------------------------
# Annual / period simulation
# ---------------------------------------------------------------------------------------------

def tou_rate(tariff: dict, hour_of_day: float) -> tuple[float, str]:
    periods = tariff.get("periods") or []
    for i, p in enumerate(periods):
        hrs = p.get("hours")
        if hrs is None:
            hrs = [8, 22] if i == 0 and len(periods) > 1 else None
        if hrs is None:
            continue
        a, b = hrs
        inside = a <= hour_of_day < b if a < b else (hour_of_day >= a or hour_of_day < b)
        if inside:
            return float(p["rate"]), p["name"]
    other = [p for i, p in enumerate(periods) if (p.get("hours") is None and not (i == 0 and len(periods) > 1))]
    p = other[0] if other else periods[-1]
    return float(p["rate"]), p["name"]


def annual(model: dict, data: dict, *, hours: int | None = None, timestep_min: int | None = None,
           pump_curve: dict | None = None, keep_series: bool = True) -> dict:
    """Run the plant over the weather year (or the first ``hours``) at the configured time step."""
    sim = model["simulation"]
    ts = int(timestep_min or sim.get("timestep_min") or 60)
    if ts not in (5, 10, 15, 20, 30, 60):
        ts = 60
    wx = profiles.weather_year(model)
    per, load_src = profiles.ahu_loads(model, data["loads"]["peak_kw"], wx)
    ids = list(per)
    total_h = [sum(per[a][h] for a in ids) for h in range(8760)]
    n_h = min(int(hours or 8760), 8760)
    load = profiles.steps(total_h[:n_h] + [total_h[n_h % 8760]], ts)[: n_h * (60 // ts)]
    dbs = profiles.steps(wx["dry_bulb_c"][:n_h] + [wx["dry_bulb_c"][n_h % 8760]], ts)[: len(load)]
    wbs = profiles.steps(wx["wet_bulb_c"][:n_h] + [wx["wet_bulb_c"][n_h % 8760]], ts)[: len(load)]
    if n_h < 8760 and ts == 60:
        load, dbs, wbs = total_h[:n_h], wx["dry_bulb_c"][:n_h], wx["wet_bulb_c"][:n_h]
    ctx = context(model, data)
    ctx["pump_curve"] = pump_curve
    dt_h = ts / 60.0
    tariff = model["project"]["tariff"]
    cache: dict = {}
    agg = {"cooling_kwh": 0.0, "load_kwh": 0.0, "unmet_kwh": 0.0, "chiller_kwh": 0.0, "chw_pump_kwh": 0.0,
           "cw_pump_kwh": 0.0, "fan_kwh": 0.0, "aux_kwh": 0.0, "plant_kwh": 0.0, "heat_input_kwh": 0.0,
           "heat_rejected_kwh": 0.0, "energy_cost": 0.0}
    monthly = [{"month": i + 1, "cooling_kwh": 0.0, "plant_kwh": 0.0, "peak_kw": 0.0, "unmet_kwh": 0.0}
               for i in range(12)]
    hours_on = [0.0] * ctx["n_total"]
    plant_hours = unmet_hours = 0.0
    peak_kw = 0.0
    peak_step = 0
    nonconv = 0
    limit_counts: dict[str, int] = {}
    series = {"load_kw": [], "delivered_kw": [], "plant_kw": [], "chiller_kw": [], "n_on": [], "t_cw_in_c": [],
              "cop_plant": [], "db_c": [], "wb_c": []} if keep_series else None
    month_edges = []
    acc = 0
    for nd in profiles.MONTH_DAYS:
        acc += nd * 24
        month_edges.append(acc)
    for i, q in enumerate(load):
        hour = i * dt_h
        mi = next(k for k, e in enumerate(month_edges) if hour < e)
        db, wb = dbs[i], wbs[i]
        n_on = None
        key = (round(q, 1), round(db, 1), round(wb, 2))
        r = cache.get(key)
        if r is None:
            r = operate(ctx, q, db, wb, n_on)
            if len(cache) < 50_000:
                cache[key] = r
        e = r["plant_kw"] * dt_h if q > 0 else 0.0
        rate, _ = tou_rate(tariff, hour % 24)
        agg["cooling_kwh"] += r["delivered_kw"] * dt_h
        agg["load_kwh"] += q * dt_h
        agg["unmet_kwh"] += r["unmet_kw"] * dt_h
        agg["chiller_kwh"] += r["chiller_kw"] * dt_h
        agg["chw_pump_kwh"] += r["chw_pump_kw"] * dt_h
        agg["cw_pump_kwh"] += r["cw_pump_kw"] * dt_h
        agg["fan_kwh"] += r["fan_kw"] * dt_h
        agg["aux_kwh"] += (r["plant_kw"] - r["chiller_kw"] - r["chw_pump_kw"] - r["cw_pump_kw"] - r["fan_kw"]) * dt_h \
            if q > 0 else 0.0
        agg["plant_kwh"] += e
        agg["heat_input_kwh"] += r["q_gen_kw"] * dt_h
        agg["heat_rejected_kwh"] += r["q_rej_kw"] * dt_h
        agg["energy_cost"] += e * rate
        mo = monthly[mi]
        mo["cooling_kwh"] += r["delivered_kw"] * dt_h
        mo["plant_kwh"] += e
        mo["unmet_kwh"] += r["unmet_kw"] * dt_h
        pk = r["plant_kw"] if q > 0 else 0.0
        mo["peak_kw"] = max(mo["peak_kw"], pk)
        if pk > peak_kw:
            peak_kw, peak_step = pk, i
        for c in range(r["n_on"]):
            hours_on[c] += dt_h
        if r["n_on"] > 0:
            plant_hours += dt_h
        if r["unmet_kw"] > 0.01 * max(q, 1):
            unmet_hours += dt_h
        if not r["converged"]:
            nonconv += 1
        for lim in r["limits"]:
            k = lim.split(" (")[0][:80]
            limit_counts[k] = limit_counts.get(k, 0) + 1
        if keep_series:
            series["load_kw"].append(round(q, 2))
            series["delivered_kw"].append(round(r["delivered_kw"], 2))
            series["plant_kw"].append(round(pk, 2))
            series["chiller_kw"].append(round(r["chiller_kw"], 2))
            series["n_on"].append(r["n_on"])
            series["t_cw_in_c"].append(round(r["t_cw_in_c"], 2) if r["t_cw_in_c"] is not None else None)
            series["cop_plant"].append(round(r["delivered_kw"] / pk, 3) if pk > 0 else None)
            series["db_c"].append(round(db, 2))
            series["wb_c"].append(round(wb, 2))
    demand = float(tariff.get("demand_charge_per_kw_month") or 0)
    months_run = max(1, sum(1 for mo in monthly if mo["plant_kwh"] > 0))
    demand_cost = sum(mo["peak_kw"] for mo in monthly) * demand
    thermal_cost = agg["heat_input_kwh"] * float(model["simulation"].get("thermal_rate_per_kwh") or 0)
    co2 = agg["plant_kwh"] * float(model["simulation"].get("grid_kgco2_per_kwh") or 0) / 1000
    res = {
        "converged": nonconv == 0, "nonconverged_steps": nonconv,
        "steps": len(load), "timestep_min": ts, "hours": len(load) * dt_h,
        **{k: v for k, v in agg.items()},
        "peak_demand_kw": peak_kw, "peak_step": peak_step,
        "plant_cop": agg["cooling_kwh"] / agg["plant_kwh"] if agg["plant_kwh"] else 0.0,
        "plant_kw_per_tr": (agg["plant_kwh"] / (agg["cooling_kwh"] / KW_PER_TR)) if agg["cooling_kwh"] else 0.0,
        "chiller_hours": hours_on, "plant_operating_hours": plant_hours, "unmet_hours": unmet_hours,
        "demand_cost": demand_cost, "thermal_cost": thermal_cost, "total_cost": agg["energy_cost"] + demand_cost + thermal_cost,
        "co2_t": co2, "monthly": monthly, "months_with_operation": months_run,
        "limit_counts": limit_counts, "weather_source": wx["source"], "load_source": load_src,
        "auxiliaries_kw": ctx["aux_kw"], "auxiliary_override_kw": ctx["aux_override"],
        "power_counted": power_bookkeeping(ctx),
    }
    warns = []
    if agg["unmet_kwh"] > 0.001 * max(agg["load_kwh"], 1):
        warns.append(f"Unmet cooling {agg['unmet_kwh']:.0f} kWh over {unmet_hours:.0f} h.")
    if nonconv:
        warns.append(f"{nonconv} time steps did not converge.")
    for k, n in sorted(limit_counts.items(), key=lambda kv: -kv[1])[:6]:
        warns.append(f"Limit reached in {n} steps: {k}")
    if keep_series:
        res["series"] = _compact(series, ts)
    return record(model, data, "annual", res, warns)


def power_bookkeeping(ctx: dict) -> list[dict]:
    inc = ctx["includes"]
    rows = [{"load": "Chiller (manufacturer power curve)", "includes": inc, "counted_in": "chiller_kwh"}]
    if ctx["aux_override"] is not None:
        rows.append({"load": "Pumps, fans and auxiliaries", "includes": ["fixed reference allowance"],
                     "counted_in": "aux_kwh"})
        return rows
    rows.append({"load": "CHW pumps", "includes": ["pump motors"], "counted_in": "chw_pump_kwh"})
    if ctx["water"]:
        rows += [{"load": "CW pumps", "includes": ["pump motors"], "counted_in": "cw_pump_kwh"},
                 {"load": "Cooling-tower fans", "includes": ["fan motors"], "counted_in": "fan_kwh"}]
    elif "condenser_fans" in inc:
        rows.append({"load": "Condenser fans", "includes": ["inside the chiller curve: not added again"],
                     "counted_in": "chiller_kwh"})
    else:
        rows.append({"load": "Condenser fans", "includes": ["added separately (curve excludes them)"],
                     "counted_in": "fan_kwh"})
    rows.append({"load": "Other auxiliaries", "includes": ["controls, ventilation (user input)"], "counted_in": "aux_kwh"})
    return rows


def _compact(series: dict, ts: int) -> dict:
    """Daily aggregates for the whole run plus the full-resolution peak week (keeps the payload small)."""
    n = len(series["load_kw"])
    per_day = 24 * 60 // ts
    days = math.ceil(n / per_day)
    daily = {"cooling_kwh": [], "plant_kwh": [], "peak_kw": [], "max_db_c": []}
    dt_h = ts / 60
    for d in range(days):
        sl = slice(d * per_day, min((d + 1) * per_day, n))
        daily["cooling_kwh"].append(round(sum(series["delivered_kw"][sl]) * dt_h, 1))
        daily["plant_kwh"].append(round(sum(series["plant_kw"][sl]) * dt_h, 1))
        daily["peak_kw"].append(round(max(series["plant_kw"][sl] or [0]), 1))
        daily["max_db_c"].append(round(max(series["db_c"][sl] or [0]), 1))
    if n <= 7 * per_day:
        week = series
        start = 0
    else:
        pk = max(range(n), key=lambda i: series["plant_kw"][i])
        start = max(0, min(pk - 3 * per_day, n - 7 * per_day))
        start -= start % per_day
        week = {k: v[start:start + 7 * per_day] for k, v in series.items()}
    return {"daily": daily, "week": week, "week_start_step": start, "timestep_min": ts}


def typical_year(model: dict, data: dict) -> dict:
    """Fast annual estimate for the live model: 576 representative steps (month x weekday/weekend x hour)."""
    wx = profiles.weather_year(model)
    per, src = profiles.ahu_loads(model, data["loads"]["peak_kw"], wx)
    ids = list(per)
    tot = [sum(per[a][h] for a in ids) for h in range(8760)]
    avg, w = profiles.typical_days({"load": tot, "db": wx["dry_bulb_c"], "wb": wx["wet_bulb_c"]})
    ctx = context(model, data)
    tariff = model["project"]["tariff"]
    agg = {"cooling_kwh": 0.0, "plant_kwh": 0.0, "chiller_kwh": 0.0, "pump_kwh": 0.0, "fan_kwh": 0.0,
           "aux_kwh": 0.0, "unmet_kwh": 0.0, "heat_input_kwh": 0.0, "energy_cost": 0.0}
    peak = 0.0
    for i, q in enumerate(avg["load"]):
        r = operate(ctx, q, avg["db"][i], avg["wb"][i])
        hrs = w[i]
        e = r["plant_kw"] * hrs if q > 0 else 0.0
        agg["cooling_kwh"] += r["delivered_kw"] * hrs
        agg["plant_kwh"] += e
        agg["chiller_kwh"] += r["chiller_kw"] * hrs
        agg["pump_kwh"] += (r["chw_pump_kw"] + r["cw_pump_kw"]) * hrs
        agg["fan_kwh"] += r["fan_kw"] * hrs
        agg["unmet_kwh"] += r["unmet_kw"] * hrs
        agg["heat_input_kwh"] += r["q_gen_kw"] * hrs
        agg["aux_kwh"] += (r["plant_kw"] - r["chiller_kw"] - r["chw_pump_kw"] - r["cw_pump_kw"] - r["fan_kw"]) * hrs \
            if q > 0 else 0.0
        agg["energy_cost"] += e * tou_rate(tariff, i % 24)[0]
    # design-hour demand from the true peak hour (averaging smooths peaks away)
    loc = model["project"]["location"]
    peak_op = operate(ctx, max(tot), float(loc["design_db_c"]), float(loc["design_wb_c"]))
    peak = peak_op["plant_kw"]
    return {**agg, "peak_kw": peak, "peak_op": peak_op, "load_source": src, "weather_source": wx["source"],
            "steps": len(avg["load"])}
