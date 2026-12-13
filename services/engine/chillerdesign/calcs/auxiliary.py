"""Expansion tank, air separator, make-up water and valve sizing."""
from __future__ import annotations

import math

from ..trace import Trace
from ..units import G
from .. import fluids

ALPHA_STEEL = 11.7e-6  # linear expansion coefficient of steel, 1/K
P_ATM = 101_325.0


def expansion_tank(system_volume_m3: float, t_fill: float, t_max: float, static_m: float, rho: float,
                   relief_margin_pa: float) -> tuple[dict, Trace]:
    """Diaphragm tank: Vt = Vs [ (v2/v1 - 1) - 3 alpha dt ] / (1 - P1/P2), pressures absolute."""
    v1 = 1.0 / fluids.properties(t_fill).density
    v2 = 1.0 / fluids.properties(t_max).density
    dt = t_max - t_fill
    p1 = P_ATM + rho * G * static_m + 30_000.0  # fill pressure at tank: static + 30 kPa at the top
    p2 = p1 + relief_margin_pa
    vt = system_volume_m3 * ((v2 / v1 - 1) - 3 * ALPHA_STEEL * dt) / (1 - p1 / p2)
    vt = max(vt, 0.0)
    t = Trace("aux.expansion_tank_l", "Expansion tank volume (diaphragm)", round(vt * 1000), "L",
              "Vt = Vs [(v2/v1 - 1) - 3 alpha dt] / (1 - P1/P2)",
              {"Vs": (round(system_volume_m3, 2), "m3", "system water volume"),
               "v1": (round(v1, 7), "m3/kg", f"specific volume at fill {t_fill} degC"),
               "v2": (round(v2, 7), "m3/kg", f"specific volume at max {t_max} degC"),
               "alpha": (ALPHA_STEEL, "1/K", "steel linear expansion"),
               "dt": (dt, "K", "temperature rise"),
               "P1": (round(p1 / 1000, 1), "kPa abs", "fill pressure: static head + 30 kPa"),
               "P2": (round(p2 / 1000, 1), "kPa abs", "maximum operating pressure")},
              "ASHRAE Handbook - HVAC Systems and Equipment 2020, Ch. 13, Eq. (5)")
    return {"volume_l": vt * 1000, "p1_kpa_abs": p1 / 1000, "p2_kpa_abs": p2 / 1000}, t


def makeup_water(q_rej_kw_total: float, cw_flow_m3s_total: float, coc: float, drift_pct: float,
                 t_c: float = 30.0) -> tuple[dict, list[Trace]]:
    hfg = fluids.latent_heat_evaporation(t_c)
    evap_kg_s = q_rej_kw_total * 1000 / hfg
    rho = fluids.properties(t_c).density
    evap = evap_kg_s / rho
    drift = cw_flow_m3s_total * drift_pct / 100.0
    blow = max(evap / (coc - 1) - drift, 0.0)
    total = evap + drift + blow
    ts = [
        Trace("aux.evaporation_m3h", "Tower evaporation", round(evap * 3600, 2), "m3/h", "E = Q_rej / h_fg / rho",
              {"Q_rej": (round(q_rej_kw_total, 1), "kW", "total heat rejection at design"),
               "h_fg": (round(hfg / 1000, 1), "kJ/kg", f"latent heat at {t_c} degC")},
              "ASHRAE HVAC Systems and Equipment 2020, Ch. 40 (cooling tower water balance)"),
        Trace("aux.makeup_m3h", "Make-up water at design", round(total * 3600, 2), "m3/h",
              "M = E + D + B, with B = E/(CoC - 1) - D",
              {"E": (round(evap * 3600, 2), "m3/h", "evaporation"),
               "D": (round(drift * 3600, 3), "m3/h", f"drift, {drift_pct} % of circulation (GENERIC_SAMPLE)"),
               "CoC": (coc, "-", "cycles of concentration")},
              "ASHRAE HVAC Systems and Equipment 2020, Ch. 40"),
    ]
    return {"evap_m3h": evap * 3600, "drift_m3h": drift * 3600, "blowdown_m3h": blow * 3600,
            "makeup_m3h": total * 3600}, ts


def valve_kvs(tag: str, q_m3s: float, dp_pa: float, sg: float) -> tuple[dict, Trace]:
    """Kv = Q / sqrt(dp / SG), Q in m3/h, dp in bar. Cv = 1.156 Kv."""
    q_m3h = q_m3s * 3600
    dp_bar = dp_pa / 1e5
    kv = q_m3h / math.sqrt(dp_bar / sg) if dp_bar > 0 else 0.0
    t = Trace(f"valves.{tag}.kv", f"{tag} required Kv", round(kv, 1), "m3/h",
              "Kv = Q / sqrt(dp / SG);  Cv = 1.156 Kv",
              {"Q": (round(q_m3h, 2), "m3/h", "design flow"), "dp": (round(dp_bar, 3), "bar", "design pressure drop"),
               "SG": (round(sg, 4), "-", "specific gravity"), "Cv": (round(kv * 1.156, 1), "US gpm/psi^0.5", "equivalent")},
              "IEC 60534-2-1 (liquid, non-choked flow)")
    return {"tag": tag, "kv": kv, "cv": kv * 1.156}, t
