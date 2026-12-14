"""Weather: EPW (EnergyPlus) import and a synthetic design-based year.

EPW columns (0-based): 6 dry bulb degC, 7 dew point degC, 8 RH %, 9 station pressure Pa.
"""
from __future__ import annotations

import math

from . import psychro


def parse_epw(text: str) -> dict:
    lines = text.splitlines()
    head = lines[0].split(",") if lines else []
    rows = [l.split(",") for l in lines[8:] if l.strip()]
    if len(rows) < 8760:
        raise ValueError(f"EPW file has {len(rows)} data rows; 8,760 are needed")
    db, wb = [], []
    for r in rows[:8760]:
        t = float(r[6])
        td = float(r[7])
        p = float(r[9]) if float(r[9]) > 50_000 else psychro.P_STD
        w = psychro.w_from_pw(psychro.p_ws(td), p)
        db.append(t)
        wb.append(round(psychro.wet_bulb(t, w, p), 2))
    city = head[1] if len(head) > 1 else "EPW"
    country = head[3] if len(head) > 3 else ""
    return {"source": f"EPW: {city} {country}".strip(), "dry_bulb_c": db, "wet_bulb_c": wb,
            "synthetic": False}


def synthetic_year(design_db: float, design_wb: float, annual_range_k: float = 6.0, daily_range_k: float = 9.0) -> dict:
    """A smooth synthetic year that reaches the design conditions on the peak day.

    For concept studies only; replace with an EPW file for design work.
    Peak in late April (hot season in Southeast Asia), daily maximum at 15:00.
    """
    db, wb = [], []
    peak_day = 115
    w_design = psychro.w_from_wb(design_db, design_wb)
    for h in range(8760):
        day, hour = divmod(h, 24)
        season = math.cos(2 * math.pi * (day - peak_day) / 365.0)
        tmax = design_db - annual_range_k * (1 - season) / 2
        diurnal = math.cos(2 * math.pi * (hour - 15) / 24.0)
        t = tmax - daily_range_k * (1 - diurnal) / 2
        # moisture roughly constant through the day, lower in the cooler season
        w = w_design * (0.85 + 0.15 * (1 + season) / 2)
        w = min(w, psychro.w_sat(t) * 0.98)
        db.append(round(t, 2))
        wb.append(round(psychro.wet_bulb(t, w), 2))
    return {"source": f"Synthetic year from design {design_db} degC DB / {design_wb} degC WB (concept only)",
            "dry_bulb_c": db, "wet_bulb_c": wb, "synthetic": True}


def constant(db: float, wb: float, hours: int = 8760) -> dict:
    return {"source": f"Constant {db} degC DB / {wb} degC WB", "dry_bulb_c": [db] * hours,
            "wet_bulb_c": [wb] * hours, "synthetic": True}
