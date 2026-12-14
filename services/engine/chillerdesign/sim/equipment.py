"""Equipment performance models shared by design sizing and every simulation mode.

Vapour-compression chillers (generic model, documented in every result):
  * Rated part-load points (AHRI 550/590) are first normalised to the full-load lift, removing the
    condenser relief built into the AHRI part-load conditions.
  * Lift effect: power scales with the inverse of a Carnot COP built from water/air temperatures,
        COP_c = T_e / (T_c - T_e),  T_e = T_chws - 2 K,  T_c = T_cond,lvg + 2 K (water) or T_air + ITD (air)
    so  P = Q x EIR_rated x f_PLR x COP_c,rated / COP_c,actual.
  * Condenser coupling: Q_cond = Q_evap + P (all input reaches the condenser), and the condenser leaving
    temperature depends on Q_cond, so P and Q_cond are solved together by fixed-point iteration.
At the rating condition the model returns exactly the rated COP (verified by tests).

Absorption chillers use a dedicated model: Q_gen = Q_evap / COP_th(PLR), Q_rej = Q_evap + Q_gen,
electrical input = solution pump (+ controls).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..units import KW_PER_TR

T0 = 273.15
DT_EVAP = 2.0  # refrigerant-to-water approach used inside the Carnot proxy (K)
DT_COND = 2.0


def _interp(points: dict, x: float) -> float:
    pts = sorted((int(k) / 100.0, float(v)) for k, v in points.items())
    x = min(max(x, pts[0][0]), pts[-1][0])
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0) if x1 > x0 else y0
    return pts[-1][1]


def _cop_carnot(t_chws: float, t_cond: float) -> float:
    te = t_chws - DT_EVAP + T0
    tc = t_cond + DT_COND + T0
    return te / max(tc - te, 1.0)


def rated_cond_temp(item: dict, plr_key: str | None = None) -> float:
    """Condenser-side proxy temperature at the rating point (leaving water, or ambient + ITD for air)."""
    r = item.get("rating", {})
    if item["cooling"] == "air":
        amb = r.get("part_load_ambient_c", {}).get(plr_key, r.get("ambient_c", 35.0)) if plr_key else r.get("ambient_c", 35.0)
        frac = int(plr_key) / 100 if plr_key else 1.0
        return amb + 15.0 * frac
    ent_full = r.get("cond_entering_c", 29.4)
    lvg_full = r.get("cond_leaving_c", 35.0)
    if not plr_key:
        return lvg_full
    ent = r.get("part_load_cond_entering_c", {}).get(plr_key, ent_full)
    return ent + (lvg_full - ent_full) * int(plr_key) / 100  # constant condenser flow: range scales with load


def plr_factor(item: dict, plr: float) -> float:
    """Part-load EIR ratio at constant (full-load) lift: f_PLR = EIR(PLR) / EIR(100 %)."""
    plv = item["part_load_kw_per_tr"]
    r = item.get("rating", {})
    t_chws = r.get("chws_c", 6.7)
    full = float(plv["100"])
    pts = {}
    for k, v in plv.items():
        # remove AHRI condenser relief: scale the rated point back to the full-load lift
        relief = _cop_carnot(t_chws, rated_cond_temp(item, k)) / _cop_carnot(t_chws, rated_cond_temp(item))
        pts[k] = float(v) * relief / full
    return _interp(pts, plr)


@dataclass
class ChillerPoint:
    q_evap_kw: float
    power_kw: float  # electrical input counted by the chiller's own curve
    q_cond_kw: float
    q_gen_kw: float = 0.0  # absorption heat input
    cap_avail_kw: float = 0.0
    plr: float = 0.0
    cop: float = 0.0
    t_cond_lvg_c: float | None = None
    iterations: int = 0
    converged: bool = True
    cycling: bool = False
    limits: list[str] = field(default_factory=list)
    notes: str = ""


def available_capacity(item: dict, t_cond: float) -> float:
    coeff = float(item.get("cap_temp_coeff_per_k", -0.01))
    frac = 1.0 + coeff * (t_cond - rated_cond_temp(item))
    return float(item["nominal_kw"]) * min(max(frac, 0.6), 1.15)


def chiller_point(item: dict, q_load_kw: float, t_chws: float, *, t_cw_in: float | None = None,
                  cw_flow_kg_s: float | None = None, cp_cw: float = 4180.0, t_air: float | None = None,
                  heat_recovery_frac: float = 0.0) -> ChillerPoint:
    """Operating point of one chiller delivering ``q_load_kw`` (capped at its available capacity)."""
    if item.get("chiller_type") == "absorption":
        return _absorption_point(item, q_load_kw, t_chws, t_cw_in, cw_flow_kg_s, cp_cw)
    r = item.get("rating", {})
    eir_rated = float(item["part_load_kw_per_tr"]["100"]) / KW_PER_TR  # kW input per kW cooling at rating
    copc_rated = _cop_carnot(r.get("chws_c", 6.7), rated_cond_temp(item))
    limits: list[str] = []
    min_plr = float(item.get("min_turndown_pct", 15)) / 100
    if item["cooling"] == "air":
        t_air = 35.0 if t_air is None else t_air
        if t_air > float(item.get("max_ambient_c", 48)):
            limits.append(f"ambient {t_air:.1f} degC above maximum {item.get('max_ambient_c')} degC")
        cap = available_capacity(item, t_air + 15.0)
        q = min(q_load_kw, cap)
        plr = q / cap if cap else 0
        t_cond = t_air + 15.0 * max(plr, 0.2)
        f = plr_factor(item, max(plr, min_plr))
        p = q * eir_rated * f * copc_rated / _cop_carnot(t_chws, t_cond)
        cyc = 0 < plr < min_plr
        if cyc:
            p = cap * min_plr * eir_rated * f * copc_rated / _cop_carnot(t_chws, t_cond) * (plr / min_plr)
        return ChillerPoint(q, p, q + p, 0.0, cap, plr, q / p if p else 0, t_cond, 1, True, cyc, limits,
                            "air-cooled: condenser fans included in chiller power" if "condenser_fans" in item.get(
                                "power_includes", []) else "")
    # water-cooled: couple compressor power and condenser leaving temperature
    t_cw_in = r.get("cond_entering_c", 29.4) if t_cw_in is None else t_cw_in
    if t_cw_in < float(item.get("min_ecwt_c", 15.5)) - 1e-6:
        limits.append(f"condenser water {t_cw_in:.1f} degC below minimum {item.get('min_ecwt_c')} degC")
    if t_cw_in > float(item.get("max_ecwt_c", 35)) + 1e-6:
        limits.append(f"condenser water {t_cw_in:.1f} degC above maximum {item.get('max_ecwt_c')} degC")
    if cw_flow_kg_s is None:
        rng = r.get("cond_leaving_c", 35.0) - r.get("cond_entering_c", 29.4)
        cw_flow_kg_s = float(item["nominal_kw"]) * (1 + eir_rated) * 1000 / (cp_cw * rng)
    p = q_load_kw * eir_rated
    t_cond = t_cw_in
    converged = False
    it = 0
    cap = float(item["nominal_kw"])
    q = q_load_kw
    plr = 0.0
    for it in range(1, 51):
        q_rej = (q + p) * (1 - heat_recovery_frac)
        t_cond = t_cw_in + q_rej * 1000 / (cw_flow_kg_s * cp_cw) if cw_flow_kg_s > 0 else t_cw_in
        cap = available_capacity(item, t_cond)
        q = min(q_load_kw, cap)
        plr = q / cap if cap else 0
        f = plr_factor(item, max(plr, min_plr))
        p_new = q * eir_rated * f * copc_rated / _cop_carnot(t_chws, t_cond)
        if 0 < plr < min_plr:
            p_new = cap * min_plr * eir_rated * f * copc_rated / _cop_carnot(t_chws, t_cond) * (plr / min_plr)
        if abs(p_new - p) < 1e-6 * max(p_new, 1):
            p = p_new
            converged = True
            break
        p = p_new
    q_rej = (q + p) * (1 - heat_recovery_frac)
    t_cond = t_cw_in + q_rej * 1000 / (cw_flow_kg_s * cp_cw) if cw_flow_kg_s > 0 else t_cw_in
    return ChillerPoint(q, p, q_rej, 0.0, cap, plr, q / p if p else 0, t_cond, it, converged,
                        0 < plr < min_plr, limits)


def _absorption_point(item, q_load_kw, t_chws, t_cw_in, cw_flow_kg_s, cp_cw):
    r = item.get("rating", {})
    t_cw_in = r.get("cond_entering_c", 29.4) if t_cw_in is None else t_cw_in
    limits = []
    if t_cw_in < float(item.get("min_ecwt_c", 20)):
        limits.append(f"condenser water {t_cw_in:.1f} degC below absorption minimum {item.get('min_ecwt_c')} degC "
                      "(crystallisation risk)")
    cap = available_capacity(item, t_cw_in + 6.0)
    q = min(q_load_kw, cap)
    plr = q / cap if cap else 0
    cop_th = _interp(item["cop_thermal"], max(plr, 0.25)) * (1 + 0.015 * (r.get("cond_entering_c", 29.4) - t_cw_in))
    q_gen = q / cop_th if cop_th else 0
    p = float(item["nominal_kw"]) * float(item.get("solution_pump_kw_per_kw", 0.004)) if q > 0 else 0.0
    q_rej = q + q_gen + p
    t_cond = t_cw_in + q_rej * 1000 / (cw_flow_kg_s * cp_cw) if cw_flow_kg_s else None
    return ChillerPoint(q, p, q_rej, q_gen, cap, plr, cop_th, t_cond, 1, True, False, limits,
                        "absorption: COP is thermal (cooling / heat input)")


@dataclass
class TowerPoint:
    t_out_c: float
    t_in_c: float
    approach_k: float
    range_k: float
    fan_speed: float
    fan_kw: float
    limits: list[str] = field(default_factory=list)


def tower_point(q_rej_kw: float, flow_kg_s: float, cp: float, wb: float, cells_on: int, design: dict,
                setpoint_c: float, min_speed: float = 0.2) -> TowerPoint:
    """Generic cooling-tower model with fan-speed control on leaving-water temperature.

    approach_full = approach_d x (Q_cell / Q_cell,d)^n          (n = 0.75, GENERIC_SAMPLE)
    approach(s)   = approach_full x s^-0.5                       (fan speed s, 0.2..1)
    P_fan         = P_fan,d x s^3 per running cell
    """
    if q_rej_kw <= 0 or cells_on <= 0 or flow_kg_s <= 0:
        return TowerPoint(wb, wb, 0.0, 0.0, 0.0, 0.0)
    q_cell = q_rej_kw / cells_on
    ratio = q_cell / max(design["q_rej_kw_each"], 1e-9)
    a_full = design["approach_k"] * ratio ** design.get("approach_exponent", 0.75)
    need = setpoint_c - wb
    if need <= 0:
        s, approach = 1.0, a_full
    elif a_full >= need:
        s, approach = 1.0, a_full
    else:
        s = max((a_full / need) ** 2, min_speed)
        approach = a_full * s ** -design.get("fan_speed_exponent", 0.5)
    t_out = wb + approach
    rng = q_rej_kw * 1000 / (flow_kg_s * cp)
    fan = design["fan_kw_each"] * s**3 * cells_on
    lim = []
    if t_out > setpoint_c + 0.5:
        lim.append(f"tower cannot reach {setpoint_c:.1f} degC at WB {wb:.1f} degC (leaving {t_out:.1f} degC)")
    return TowerPoint(t_out, t_out + rng, approach, rng, s, fan, lim)
