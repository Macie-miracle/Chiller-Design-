"""Dynamic operation and controls (reduced-order time-step model).

State: well-mixed supply and return water volumes (system volume + thermal storage), the CHW supply
temperature sensor (first-order lag), AHU valve positions (rate limited by the actuator stroke time),
pump speed (first-order loop response), tower basin temperature (first-order), and each chiller's
state machine: off -> starting (start delay) -> running (capacity ramp) -> off, with minimum run and
minimum off times and the staging delays from the Controls inputs.

  supply volume:  rho V_s cp dT_s/dt = m cp (T_chiller,lvg - T_s)
  return volume:  rho V_r cp dT_r/dt = m cp (T_coils,mixed - T_r)
  sensor:         dT_sens/dt = (T_s - T_sens) / tau_sensor
  coil capacity:  Q_cap = Q_design x (m/m_d)^0.5 x (T_air,in - T_s) / (T_air,in - T_s,design)
  valve flow:     m/m_d = 1 / sqrt(a / f(h)^2 + (1 - a)),  authority a = 0.5 (assumption)
Explicit Euler integration at the configured step (default 10 s); the step is reduced automatically if
it is too large for the smallest time constant.
"""
from __future__ import annotations

import math

from .equipment import chiller_point, tower_point
from .plant import _vs_pump_kw, context, staged_count

AUTHORITY = 0.5
TOWER_TAU_S = 120.0
PUMP_TAU_S = 10.0
RECOVERY_BAND_K = 0.3


def _inherent(h: float, char: str) -> float:
    h = min(max(h, 0.0), 1.0)
    if h <= 1e-4:
        return 0.0
    return h if char == "linear" else 50.0 ** (h - 1.0)


def valve_flow_frac(h: float, char: str) -> float:
    f = _inherent(h, char)
    if f <= 0:
        return 0.0
    return 1.0 / math.sqrt(AUTHORITY / f**2 + (1 - AUTHORITY))


def _coil_cap(q_d: float, flow_frac: float, t_air: float, t_s: float, t_s_d: float) -> float:
    if flow_frac <= 0 or t_air <= t_s:
        return 0.0
    return q_d * math.sqrt(flow_frac) * (t_air - t_s) / max(t_air - t_s_d, 0.5)


def _target_position(q_dem: float, q_d: float, t_air: float, t_s: float, t_s_d: float, char: str) -> float:
    if q_dem <= 0:
        return 0.0
    if _coil_cap(q_d, 1.0, t_air, t_s, t_s_d) <= q_dem:
        return 1.0
    lo, hi = 0.0, 1.0
    for _ in range(30):
        mid = 0.5 * (lo + hi)
        if _coil_cap(q_d, valve_flow_frac(mid, char), t_air, t_s, t_s_d) < q_dem:
            lo = mid
        else:
            hi = mid
    return hi


def simulate(model: dict, data: dict) -> dict:
    from .runs import record

    ctx = context(model, data)
    ctl = model["controls"]
    dyn = model["simulation"]["dynamic"]
    plant = model["plant"]
    loc = model["project"]["location"]
    item = ctx["item"]
    dur = float(dyn.get("duration_min", 90)) * 60
    dt = float(dyn.get("step_s", 10))
    tau_s = float(ctl.get("sensor_tau_s", 30))
    stroke = max(float(ctl.get("valve_stroke_s", 60)), 1.0)
    char = ctl.get("valve_characteristic", "equal_percentage")
    sp = ctx["chws_sp"]
    t_s_d = plant["chws_c"]
    cp, rho = ctx["chw_cp"], ctx["chw_rho"]
    vol = float(data.get("aux", {}).get("system_volume_m3") or 10.0)
    storage = float(plant.get("storage_volume_m3") or 0) if plant.get("thermal_storage") else 0.0
    v_s, v_r = vol / 2 + storage, vol / 2
    m_design_tot = ctx["chw_each_m3s"] * ctx["n_duty"] * rho  # kg/s
    tau_min = min(rho * v_s / max(m_design_tot, 1e-6), rho * v_r / max(m_design_tot, 1e-6), tau_s, PUMP_TAU_S)
    warns: list[str] = []
    if dt > tau_min / 2:
        dt = max(1.0, round(tau_min / 2, 1))
        warns.append(f"time step reduced to {dt} s for stability (smallest time constant {tau_min:.1f} s)")
    ahus = model["loads"]["ahus"]
    shares = [float(a.get("share") or 0) for a in ahus]
    tot_sh = sum(shares) or 1
    peak = data["loads"]["peak_kw"] * float(model["simulation"].get("load_scale") or 1.0)
    q_d = {a["id"]: peak * s / tot_sh for a, s in zip(ahus, shares)}
    m_d = {k: v * 1000 / (cp * (plant["chwr_c"] - plant["chws_c"])) for k, v in q_d.items()}  # kg/s
    sa_sp = float(ctl.get("supply_air_c") or 13)
    t_air_in = {}
    for a in ahus:
        oa = float(a.get("oa_fraction") or 0)
        t_air_in[a["id"]] = oa * float(loc["design_db_c"]) + (1 - oa) * float(a.get("room_c") or 24)
    m_air = {k: q_d[k] / (1.006 * max(t_air_in[k] - sa_sp, 1) + 1e-9) * 0.62 for k in q_d}  # sensible ~62 %
    # --- initial state -------------------------------------------------------------------------
    frac = {a["id"]: float(dyn.get("initial_load_frac", 0.5)) for a in ahus}
    valve_override: dict[str, float] = {}
    db = float(model["simulation"]["weather"].get("constant_db_c") or loc["design_db_c"])
    wb = float(model["simulation"]["weather"].get("constant_wb_c") or loc["design_wb_c"])
    load0 = sum(q_d[k] * frac[k] for k in q_d)
    cap = ctx["cap_each"]
    n0 = max(staged_count(ctx, load0, cap), 1)
    n_max = ctx["n_total"] if ctl.get("use_standby") else ctx["n_duty"]
    chillers = [{"id": f"CH-{i+1}", "state": "running" if i < n0 else "off", "timer": 1e9, "q": 0.0,
                 "tripped": False} for i in range(ctx["n_total"])]
    t_s = t_sens = sp
    pos = {k: _target_position(q_d[k] * frac[k], q_d[k], t_air_in[k], sp, t_s_d, char) for k in q_d}
    m0 = {k: m_d[k] * valve_flow_frac(pos[k], char) for k in q_d}
    m0_tot = sum(m0.values())
    m_init = max(m0_tot, ctx["chw_each_m3s"] * ctx["min_flow_frac"] * rho * n0)
    t_r = (sum(m0[k] * (sp + q_d[k] * frac[k] * 1000 / (m0[k] * cp)) for k in q_d if m0[k] > 0)
           + (m_init - m0_tot) * sp) / m_init if m_init > 0 else sp
    for c in chillers[:n0]:
        c["q"] = load0 / n0
    t_basin = ctx["cws_sp"]
    speed = 0.5
    events_in = sorted(dyn.get("events") or [], key=lambda e: float(e.get("t_min", 0)))
    ev_i = 0
    log: list[dict] = [{"t_min": 0.0, "kind": "info", "text": f"start: {n0} chiller(s) running, load {load0:.0f} kW"}]
    down_timer = 0.0
    up_since = None
    stored0 = rho * cp * (v_s * t_s + v_r * t_r) / 1000  # kJ
    e_coil = e_ch = 0.0
    trend = {k: [] for k in ("t_min", "load_kw", "delivered_kw", "unmet_kw", "t_supply_c", "t_sensor_c", "t_return_c",
                             "setpoint_c", "chillers_running", "chiller_kw", "plant_kw", "pump_speed", "chw_flow_ls",
                             "t_cw_in_c", "cooling_kw")}
    for a in ahus:
        trend[f"valve_{a['id']}"] = []
        trend[f"sat_{a['id']}"] = []
    sample_every = max(1, int(round(30 / dt)))
    disturbances: list[float] = []
    unmet_periods: list[dict] = []
    in_unmet = None
    energy = {"cooling_kwh": 0.0, "plant_kwh": 0.0, "unmet_kwh": 0.0}
    peak_plant = 0.0
    steps = int(dur / dt)
    for step in range(steps + 1):
        t = step * dt
        # --- events ---------------------------------------------------------------------------
        while ev_i < len(events_in) and float(events_in[ev_i].get("t_min", 0)) * 60 <= t + 1e-9:
            ev = events_in[ev_i]
            ev_i += 1
            kind, val = ev.get("kind"), ev.get("value")
            target = ev.get("target")
            if kind == "load":
                for k in frac:
                    if not target or target == k:
                        frac[k] = float(val)
                text = f"load{' on ' + target if target else ''} set to {float(val)*100:.0f} % of design"
            elif kind == "setpoint":
                sp = float(val)
                text = f"CHW supply setpoint changed to {sp:.1f} degC"
            elif kind == "valve":
                valve_override[target] = float(val)
                text = f"{target} valve forced to {float(val)*100:.0f} %"
            elif kind == "wetbulb":
                wb = float(val)
                text = f"outdoor wet-bulb {wb:.1f} degC"
            elif kind == "drybulb":
                db = float(val)
                text = f"outdoor dry-bulb {db:.1f} degC"
            elif kind == "chiller_trip":
                c = next((c for c in chillers if c["id"] == target), None)
                if c:
                    c.update(state="off", timer=0.0, q=0.0, tripped=True)
                text = f"{target} tripped"
            else:
                text = f"unknown event {kind}"
            log.append({"t_min": t / 60, "kind": "event", "text": text})
            disturbances.append(t)
        # --- coils and valves -----------------------------------------------------------------
        m_coils = 0.0
        q_del_tot = q_dem_tot = 0.0
        t_mix_num = 0.0
        sats = {}
        for k in q_d:
            q_dem = q_d[k] * frac[k]
            if k in valve_override:
                target_h = valve_override[k]
            else:
                target_h = _target_position(q_dem, q_d[k], t_air_in[k], t_sens, t_s_d, char)
            rate = dt / stroke
            pos[k] += max(-rate, min(rate, target_h - pos[k]))
            ff = valve_flow_frac(pos[k], char)
            m_k = m_d[k] * ff
            q_cap = _coil_cap(q_d[k], ff, t_air_in[k], t_s, t_s_d)
            q_del = min(q_dem, q_cap)
            m_coils += m_k
            q_del_tot += q_del
            q_dem_tot += q_dem
            t_out = t_s + q_del / (m_k * cp / 1000) if m_k > 1e-9 else t_s
            t_mix_num += m_k * t_out
            sats[k] = sa_sp + (q_dem - q_del) / (1.006 * max(m_air[k], 1e-6))
        running = [c for c in chillers if c["state"] == "running"]
        n_run = len(running)
        min_m = ctx["chw_each_m3s"] * ctx["min_flow_frac"] * rho * max(n_run, 1)
        m_tot = max(m_coils, min_m)  # bypass valve keeps chiller minimum flow
        t_mix = (t_mix_num + (m_tot - m_coils) * t_s) / m_tot if m_tot > 0 else t_r
        # --- chillers ---------------------------------------------------------------------------
        q_need = m_tot * cp / 1000 * (t_r - sp) + m_tot * cp / 1000 * (t_sens - sp) * 0.5
        q_need = max(q_need, 0.0)
        avail_each = cap
        ramp = float(ctl.get("chiller_ramp_pct_per_min", 10)) / 100 * cap / 60 * dt
        share = q_need / n_run if n_run else 0.0
        ch_kw = 0.0
        q_ch = 0.0
        t_in_cw = t_basin
        q_rej = 0.0
        for c in running:
            target_q = min(share, avail_each)
            c["q"] += max(-ramp * 5, min(ramp, target_q - c["q"]))
            c["q"] = max(c["q"], 0.0)
            if ctx["water"]:
                pt = chiller_point(item, c["q"], sp, t_cw_in=t_in_cw, cw_flow_kg_s=ctx["cw_each_m3s"] * ctx["cw_rho"],
                                   cp_cw=ctx["cw_cp"])
            else:
                pt = chiller_point(item, c["q"], sp, t_air=db + ctx["recirc_rise_k"])
            c["q"] = pt.q_evap_kw
            q_ch += pt.q_evap_kw
            ch_kw += pt.power_kw
            q_rej += pt.q_cond_kw
        t_lvg = t_r - q_ch / (m_tot * cp / 1000) if m_tot > 0 else t_r
        # --- tower -------------------------------------------------------------------------------
        fan_kw = 0.0
        cw_kw = 0.0
        if ctx["water"]:
            n_cells = max(n_run, 1)
            tp = tower_point(q_rej, ctx["cw_each_m3s"] * ctx["cw_rho"] * n_cells, ctx["cw_cp"], wb, n_cells,
                             ctx["tower"], max(ctx["cws_sp"], ctx["min_ecwt"]), float(ctl.get("tower_fan_min_speed", 0.2)))
            t_target = max(tp.t_out_c, ctx["min_ecwt"]) if q_rej > 0 else t_basin
            t_basin += (t_target - t_basin) * dt / TOWER_TAU_S
            fan_kw = tp.fan_kw
            cw_kw = sum(p["elec_kw"] for p in ctx["cw_pumps"][:n_run])
        else:
            fan_kw = q_rej * ctx["cond_fan_kw_per_kw"]
        # --- pump speed ---------------------------------------------------------------------------
        ff = m_tot / m_design_tot if m_design_tot else 0
        target_speed = max(math.sqrt(ctx["dp_ratio"] + (1 - ctx["dp_ratio"]) * ff**2),
                           float(ctl.get("pump_min_speed", 0.3)))
        speed += (target_speed - speed) * dt / PUMP_TAU_S
        duty = [p for p in ctx["chw_pumps"] if not p["standby"]]
        pump_kw = _vs_pump_kw(sum(p["elec_kw"] for p in duty), ff, ctx["dp_ratio"], float(ctl.get("pump_min_speed", 0.3)))
        other = pump_kw + cw_kw + fan_kw
        if ctx["aux_override"] is not None:
            other = float(ctx["aux_override"])
        plant_kw = ch_kw + other + ctx["aux_kw"]
        peak_plant = max(peak_plant, plant_kw)
        # --- integrate volumes and sensor --------------------------------------------------------------
        t_s += m_tot * (t_lvg - t_s) / (rho * v_s) * dt
        t_r += m_tot * (t_mix - t_r) / (rho * v_r) * dt
        t_sens += (t_s - t_sens) * dt / max(tau_s, 1e-6)
        e_coil += q_del_tot * dt / 3600
        e_ch += q_ch * dt / 3600
        energy["cooling_kwh"] += q_del_tot * dt / 3600
        energy["plant_kwh"] += plant_kw * dt / 3600
        unmet = max(q_dem_tot - q_del_tot, 0.0)
        energy["unmet_kwh"] += unmet * dt / 3600
        if unmet > 0.01 * max(q_dem_tot, 1):
            if in_unmet is None:
                in_unmet = {"start_min": t / 60, "unmet_kwh": 0.0, "max_kw": 0.0}
            in_unmet["unmet_kwh"] += unmet * dt / 3600
            in_unmet["max_kw"] = max(in_unmet["max_kw"], unmet)
        elif in_unmet is not None:
            in_unmet["end_min"] = t / 60
            unmet_periods.append(in_unmet)
            in_unmet = None
        # --- staging -------------------------------------------------------------------------------
        for c in chillers:
            c["timer"] += dt
            if c["state"] == "starting" and c["timer"] >= float(ctl.get("chiller_start_delay_s", 180)):
                c.update(state="running", timer=0.0, q=0.0)
                log.append({"t_min": t / 60, "kind": "start", "target": c["id"],
                            "text": f"{c['id']} running (after {ctl.get('chiller_start_delay_s', 180)} s start delay)"})
        plr = q_ch / (n_run * cap) if n_run and cap else 1.0
        starting = any(c["state"] == "starting" for c in chillers)
        if (plr > float(ctl.get("stage_up_plr", 0.9)) or t_sens > sp + 1.0) and not starting:
            if up_since is None:
                up_since = t
        else:
            up_since = None
        if up_since is not None and t - up_since >= float(ctl.get("stage_up_delay_s", 600)) - 1e-9:
            cand = next((c for c in chillers[:n_max] if c["state"] == "off" and not c["tripped"]
                         and c["timer"] >= float(ctl.get("min_off_s", 600))), None)
            if cand:
                cand.update(state="starting", timer=0.0)
                log.append({"t_min": t / 60, "kind": "stage_up", "target": cand["id"], "condition_since_min": up_since / 60,
                            "text": f"stage up: {cand['id']} start command (stage-up condition true since "
                                    f"{up_since/60:.2f} min, delay {ctl.get('stage_up_delay_s', 600)} s)"})
            elif n_run + (1 if starting else 0) >= n_max:
                if not any(e.get("kind") == "no_standby" for e in log[-3:]):
                    log.append({"t_min": t / 60, "kind": "no_standby", "text": "stage up needed but no chiller available"})
            up_since = None
        if n_run > 1 and plr < float(ctl.get("stage_down_plr", 0.4)):
            down_timer += dt
        else:
            down_timer = 0.0
        if down_timer >= float(ctl.get("stage_down_delay_s", 900)):
            last = [c for c in running if c["timer"] >= float(ctl.get("min_run_s", 900))]
            if last:
                c = last[-1]
                c.update(state="off", timer=0.0, q=0.0)
                log.append({"t_min": t / 60, "kind": "stage_down", "text": f"stage down: {c['id']} stopped"})
            down_timer = 0.0
        # --- trends -------------------------------------------------------------------------------
        if step % sample_every == 0:
            trend["t_min"].append(round(t / 60, 3))
            trend["load_kw"].append(round(q_dem_tot, 1))
            trend["delivered_kw"].append(round(q_del_tot, 1))
            trend["cooling_kw"].append(round(q_ch, 1))
            trend["unmet_kw"].append(round(unmet, 1))
            trend["t_supply_c"].append(round(t_s, 3))
            trend["t_sensor_c"].append(round(t_sens, 3))
            trend["t_return_c"].append(round(t_r, 3))
            trend["setpoint_c"].append(sp)
            trend["chillers_running"].append(n_run)
            trend["chiller_kw"].append(round(ch_kw, 1))
            trend["plant_kw"].append(round(plant_kw, 1))
            trend["pump_speed"].append(round(speed, 3))
            trend["chw_flow_ls"].append(round(m_tot / rho * 1000, 2))
            trend["t_cw_in_c"].append(round(t_basin, 2) if ctx["water"] else None)
            for k in q_d:
                trend[f"valve_{k}"].append(round(pos[k], 3))
                trend[f"sat_{k}"].append(round(sats[k], 2))
    if in_unmet is not None:
        in_unmet["end_min"] = dur / 60
        unmet_periods.append(in_unmet)
    # setpoint recovery after each disturbance
    recov = []
    ts = trend["t_min"]
    for d in disturbances:
        dmin = d / 60
        idx = [i for i, x in enumerate(ts) if x >= dmin]
        dev = [abs(trend["t_supply_c"][i] - trend["setpoint_c"][i]) for i in idx]
        if not dev or max(dev) < RECOVERY_BAND_K:
            recov.append({"t_min": dmin, "recovery_min": 0.0, "max_deviation_k": max(dev) if dev else 0.0})
            continue
        j_out = next(k for k, v in enumerate(dev) if v >= RECOVERY_BAND_K)
        rec = None
        for k in range(j_out, len(dev)):
            if all(v < RECOVERY_BAND_K for v in dev[k:k + 3]) and len(dev[k:k + 3]) == 3:
                rec = ts[idx[k]] - dmin
                break
        recov.append({"t_min": dmin, "recovery_min": rec, "max_deviation_k": max(dev)})
    stored1 = rho * cp * (v_s * t_s + v_r * t_r) / 1000
    # energy balance on the water: chillers remove heat, coils add heat, storage change closes it
    resid = (e_coil - e_ch) * 3600 - (stored1 - stored0)
    scale = max(e_coil * 3600, 1.0)
    res = {
        "converged": abs(resid) / scale < 0.02,
        "energy_balance_residual_kj": resid, "energy_balance_residual_pct": resid / scale * 100,
        "step_s": dt, "duration_min": dur / 60, "trend": trend, "events": log, "recovery": recov,
        "unmet_periods": unmet_periods, **energy, "peak_plant_kw": peak_plant,
        "system_volume_m3": vol, "storage_volume_m3": storage,
        "chillers": [{"id": c["id"], "state": c["state"]} for c in chillers],
        "notes": "Reduced-order dynamic model; time constants from system volume, sensor, actuator and loop "
                 "response inputs. Use for control-sequence checks, not for detailed transient design.",
    }
    if not res["converged"]:
        warns.append(f"water-side energy balance residual {res['energy_balance_residual_pct']:.1f} % (check time step)")
    for p in unmet_periods:
        warns.append(f"unmet cooling from {p['start_min']:.1f} to {p.get('end_min', dur/60):.1f} min "
                     f"({p['unmet_kwh']:.1f} kWh, max {p['max_kw']:.0f} kW)")
    return record(model, data, "dynamic", res, warns)
