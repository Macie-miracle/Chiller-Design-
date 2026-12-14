"""Weather and load profiles for the annual and design-point simulations.

Load profiles, in order of preference:
  1. an AHU's own imported profile (loads.ahus[k].hourly_kw, 8,760 values)
  2. the project's imported hourly load (loads.hourly_kw) split by AHU share
  3. a generic profile (GENERIC assumption, labelled): Q = Q_peak x [f_int x occ(h) + f_env x env(DB)]
     env = clamp((DB - T_bal) / (DB_design - T_bal), 0, 1), T_bal = 18 degC, f_int 0.55, f_env 0.45
     so the generic profile reaches exactly Q_peak at the design dry-bulb during occupied hours.
"""
from __future__ import annotations

from functools import lru_cache

from .. import weather as W
from ..model import BUILDING_TYPES

MONTH_DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
T_BAL = 18.0
F_INT, F_ENV = 0.55, 0.45

OCCUPANCY = {
    # (weekday occupied hours start, end, unoccupied fraction, weekend fraction of weekday)
    "office": (7, 19, 0.10, 0.15),
    "retail": (9, 22, 0.10, 1.0),
    "hotel": (0, 24, 0.60, 1.0),
    "hospital": (0, 24, 0.80, 1.0),
    "data_center": (0, 24, 0.95, 1.0),
}


@lru_cache(maxsize=8)
def _synthetic(db: float, wb: float) -> tuple:
    y = W.synthetic_year(db, wb)
    return tuple(y["dry_bulb_c"]), tuple(y["wet_bulb_c"]), y["source"]


def weather_year(model: dict) -> dict:
    """8,760 hourly DB/WB values for the configured weather source."""
    loc = model["project"]["location"]
    sw = model["simulation"]["weather"]
    kind = sw.get("kind", "synthetic")
    if kind == "epw" and sw.get("data"):
        d = sw["data"]
        return {"dry_bulb_c": list(d["dry_bulb_c"]), "wet_bulb_c": list(d["wet_bulb_c"]),
                "source": d.get("source", "EPW"), "synthetic": False}
    if kind == "constant":
        db = float(sw.get("constant_db_c") if sw.get("constant_db_c") is not None else loc["design_db_c"])
        wb = float(sw.get("constant_wb_c") if sw.get("constant_wb_c") is not None else loc["design_wb_c"])
        return W.constant(db, wb)
    db, wb, src = _synthetic(float(loc["design_db_c"]), float(loc["design_wb_c"]))
    return {"dry_bulb_c": list(db), "wet_bulb_c": list(wb), "source": src, "synthetic": True}


def occupancy(building: str, hour_of_year: int) -> float:
    start, end, unocc, weekend = OCCUPANCY.get(building, OCCUPANCY["office"])
    day, h = divmod(hour_of_year, 24)
    occ = 1.0 if start <= h < end else unocc
    if day % 7 in (5, 6):  # Saturday, Sunday (year starts on a Monday)
        occ *= weekend if start <= h < end else 1.0
    return occ


def generic_load(peak_kw: float, building: str, db: float, design_db: float, hour_of_year: int) -> float:
    env = min(max((db - T_BAL) / max(design_db - T_BAL, 1.0), 0.0), 1.0)
    return peak_kw * (F_INT * occupancy(building, hour_of_year) + F_ENV * env)


def ahu_loads(model: dict, peak_kw: float, wx: dict) -> tuple[dict, str]:
    """Hourly load per AHU (kW), 8,760 values each, and a description of the source."""
    loads = model["loads"]
    ahus = loads["ahus"]
    scale = float(model["simulation"].get("load_scale") or 1.0)
    div = float(loads.get("diversity") or 1.0)
    shares = [float(a.get("share") or 0) for a in ahus]
    tot = sum(shares) or 1.0
    out = {}
    src = []
    design_db = float(model["project"]["location"]["design_db_c"])
    total = None
    if loads.get("mode") == "hourly" and loads.get("hourly_kw"):
        total = [float(x) * div for x in loads["hourly_kw"]][:8760]
        src.append("imported hourly building load split by AHU share")
    constant = model["simulation"].get("load_profile") == "constant"
    for a, sh in zip(ahus, shares):
        if constant:
            out[a["id"]] = [peak_kw * sh / tot * scale] * 8760
            if not src:
                src.append("constant design load every hour")
        elif a.get("hourly_kw"):
            out[a["id"]] = [float(x) * scale for x in a["hourly_kw"]][:8760]
            src.append(f"{a['id']}: imported AHU profile")
        elif total:
            out[a["id"]] = [x * sh / tot * scale for x in total]
        else:
            bt = loads.get("building_type") or "office"
            pk = peak_kw * sh / tot
            out[a["id"]] = [generic_load(pk, bt, wx["dry_bulb_c"][h], design_db, h) * scale for h in range(8760)]
    if not total and not constant and len(src) < len(ahus):
        src.append(f"generic {BUILDING_TYPES.get(loads.get('building_type') or 'office', {}).get('label', '')} "
                   "profile (occupancy x weather; GENERIC assumption)")
    return out, "; ".join(src)


def coincident_peak(per_ahu: dict) -> dict:
    ids = list(per_ahu)
    n = len(per_ahu[ids[0]]) if ids else 0
    tot = [sum(per_ahu[a][h] for a in ids) for h in range(n)]
    hmax = max(range(n), key=lambda h: tot[h]) if n else 0
    non_coinc = sum(max(per_ahu[a]) for a in ids)
    return {"coincident_kw": tot[hmax] if n else 0.0, "hour": hmax, "sum_of_peaks_kw": non_coinc,
            "diversity": tot[hmax] / non_coinc if non_coinc else 1.0,
            "per_ahu_at_peak_kw": {a: per_ahu[a][hmax] for a in ids},
            "per_ahu_peak_kw": {a: max(per_ahu[a]) for a in ids}}


def steps(series: list[float], timestep_min: int) -> list[float]:
    """Linear interpolation of an hourly series to the simulation time step."""
    k = max(1, 60 // int(timestep_min))
    if k == 1:
        return list(series)
    out = []
    n = len(series)
    for h in range(n):
        a, b = series[h], series[(h + 1) % n]
        for j in range(k):
            out.append(a + (b - a) * j / k)
    return out


def typical_days(series_by_key: dict, hours: list[int] | None = None) -> tuple[dict, list[float]]:
    """Month x hour-of-day averages, separately for weekdays and weekends: 576 representative steps.

    Returns (averaged series per key, weight in days for each step) so annual totals are sum(x * weight).
    """
    keys = list(series_by_key)
    acc = {k: [[0.0] * 24 for _ in range(24)] for k in keys}  # [month*2 + weekend][hour]
    cnt = [[0] * 24 for _ in range(24)]
    h0 = 0
    for mi, nd in enumerate(MONTH_DAYS):
        for d in range(nd):
            day = h0 // 24 + d
            we = 1 if day % 7 in (5, 6) else 0
            for hr in range(24):
                h = (h0 // 24 + d) * 24 + hr
                for k in keys:
                    acc[k][mi * 2 + we][hr] += series_by_key[k][h]
                cnt[mi * 2 + we][hr] += 1
        h0 += nd * 24
    out = {k: [] for k in keys}
    weights = []
    for g in range(24):
        for hr in range(24):
            c = cnt[g][hr] or 1
            for k in keys:
                out[k].append(acc[k][g][hr] / c)
            weights.append(cnt[g][hr])  # number of real hours this step represents
    return out, weights
