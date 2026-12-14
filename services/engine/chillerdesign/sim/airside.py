"""Building air path through each AHU cooling coil (psychrometrics, ASHRAE Fundamentals 2021 Ch. 1).

Return air (room state) and outdoor air (weather) mix by outdoor-air fraction; the mixed air crosses
the chilled-water coil and leaves at the supply-air setpoint. Moisture is removed only when the coil
leaving dew point is below the mixed-air dew point (wet coil). Supply air then absorbs the room
sensible and latent load and returns at the room state.

  h = 1.006 t + W (2501 + 1.86 t)            kJ/kg dry air
  m_a = Q_coil / (h_mixed - h_supply)        kg/s dry air
  Q_sensible = m_a cp_moist (t_mixed - t_supply),  cp_moist = 1.006 + 1.86 W
  moisture removed = m_a (W_mixed - W_supply)
  CHW coil flow = Q_coil / (rho cp dT_chw)
Leaving coil air is taken at 95 % RH (typical for a deep wet coil, assumption) unless the mixed air is
drier, in which case the coil is dry and W stays constant.
"""
from __future__ import annotations

from .. import psychro as PS

LEAVING_RH = 0.95


def coil(q_kw: float, oa_frac: float, room_c: float, room_rh: float, out_db: float, out_wb: float,
         supply_c: float) -> dict:
    w_room = PS.w_from_rh(room_c, room_rh)
    w_out = PS.w_from_wb(out_db, out_wb)
    t_mix = oa_frac * out_db + (1 - oa_frac) * room_c  # mass-weighted (equal density assumption)
    w_mix = oa_frac * w_out + (1 - oa_frac) * w_room
    h_mix = PS.enthalpy(t_mix, w_mix)
    w_sa = min(PS.w_from_rh(supply_c, LEAVING_RH), w_mix)
    h_sa = PS.enthalpy(supply_c, w_sa)
    dh = max(h_mix - h_sa, 1e-6)
    m_a = q_kw / dh if q_kw > 0 else 0.0
    cpm = 1.006 + 1.86 * w_mix
    q_sens = m_a * cpm * (t_mix - supply_c)
    q_lat = q_kw - q_sens
    td_mix = PS.dew_point(w_mix)
    wet = w_sa < w_mix - 1e-7
    rho = PS.dry_air_density(supply_c, w_sa)
    return {
        "q_kw": q_kw, "oa_fraction": oa_frac,
        "outdoor": {"db_c": out_db, "wb_c": out_wb, "w": w_out, "h": PS.enthalpy(out_db, w_out)},
        "return": {"db_c": room_c, "rh": room_rh, "w": w_room, "h": PS.enthalpy(room_c, w_room)},
        "mixed": {"db_c": t_mix, "w": w_mix, "h": h_mix, "dew_point_c": td_mix, "rh": PS.rh(t_mix, w_mix)},
        "supply": {"db_c": supply_c, "w": w_sa, "h": h_sa, "dew_point_c": PS.dew_point(w_sa), "rh": PS.rh(supply_c, w_sa)},
        "air_mass_kg_s": m_a, "air_volume_m3_s": m_a * (1 + w_sa) / rho if m_a else 0.0,
        "q_sensible_kw": q_sens, "q_latent_kw": q_lat, "shr": q_sens / q_kw if q_kw > 0 else 1.0,
        "moisture_removed_kg_h": m_a * (w_mix - w_sa) * 3600, "wet_coil": wet,
        "note": "wet coil: leaving dew point below mixed-air dew point, moisture condenses" if wet else
                "dry coil: leaving air above mixed-air dew point, sensible cooling only",
    }


def all_ahus(model: dict, per_ahu_kw: dict, out_db: float, out_wb: float, chw_dt: float, rho_cp: float) -> list[dict]:
    sa = float(model["controls"].get("supply_air_c") or 13.0)
    out = []
    for a in model["loads"]["ahus"]:
        q = per_ahu_kw.get(a["id"], 0.0)
        c = coil(q, float(a.get("oa_fraction") or 0), float(a.get("room_c") or 24), float(a.get("room_rh") or 0.55),
                 out_db, out_wb, sa)
        c["id"] = a["id"]
        c["chw_flow_m3s"] = q * 1000 / (rho_cp * chw_dt) if chw_dt > 0 else 0.0
        out.append(c)
    return out
