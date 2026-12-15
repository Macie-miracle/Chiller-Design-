"""Indicative plant-room arrangement and building levels, shared by the 2D plan, the riser and the IFC model.

Equipment sizes come from the selected catalogue data where the catalogue has them (chiller L x W x H, operating
weight). Pumps, tanks, panels and tower cells have no catalogue dimensions in the generic library, so their
footprints are GENERIC_SAMPLE estimates and are labelled as such. The arrangement is a concept layout for space
planning, to be checked against the selected manufacturers' dimension drawings.
"""
from __future__ import annotations

import math

from .. import library

AISLE_M = 1.5  # main access aisle between the chiller row and the pump row (assumption)
PUMP_GAP_M = 0.9  # clear gap between pumps (assumption)
WALL_M = 0.2  # wall thickness drawn on the plan


def pump_footprint(motor_kw: float) -> tuple[float, float, float]:
    """End-suction pump and motor on a base frame (GENERIC_SAMPLE estimate): L, W, H in m."""
    k = max(motor_kw, 0.5) ** 0.4
    return round(0.9 + 0.35 * k, 2), round(0.5 + 0.1 * k, 2), round(0.6 + 0.08 * k, 2)


def tank_diameter(volume_l: float) -> tuple[float, float]:
    """Vertical diaphragm tank with height = 2 x diameter: (D, H) in m."""
    v = max(volume_l, 50) / 1000.0
    d = (2 * v / math.pi) ** (1 / 3)
    return round(d, 2), round(2 * d + 0.2, 2)


def tower_footprint(q_rej_kw: float) -> tuple[float, float, float]:
    """Induced-draft cell plan size from heat rejection (about 90 kW per m2 of plan, GENERIC_SAMPLE estimate)."""
    side = math.sqrt(max(q_rej_kw, 50) / 90.0)
    return round(side, 2), round(side, 2), round(3.0 + 0.4 * side, 2)


def _item(tag, kind, label, x, y, L, W, H, z=0.0, sample=True, **kw):
    return {"tag": tag, "kind": kind, "label": label, "x": round(x, 3), "y": round(y, 3), "L": L, "W": W, "H": H,
            "z": z, "sample": sample, **kw}


def layout(model: dict, data: dict) -> dict:
    """Return the plant room (x along the room, y across) with equipment rectangles in metres."""
    plant = model["plant"]
    lib = library.generic()
    clr = float(lib["plant_room"]["chiller_service_clearance_m"])
    ch = data["chillers"]
    cm = ch.get("model") or {}
    dim = cm.get("dimensions_m") or {"L": 3.5, "W": 1.5, "H": 2.0}
    chL, chW, chH = float(dim["L"]), float(dim["W"]), float(dim["H"])
    n = int(ch["n_total"])
    water = plant["cooling"] == "water"
    items: list[dict] = []
    clearances: list[dict] = []

    # Pump row (bottom of the plan), grouped by role
    pumps = sorted(data["pumps"]["list"], key=lambda p: ({"primary_variable": 0, "primary_constant": 0,
                                                          "secondary_variable": 1, "condenser": 2}.get(p["role"], 3),
                                                         p["tag"]))
    header_band = 0.9
    y_pump = clr + header_band
    x = clr
    pump_L_max = 0.0
    for p in pumps:
        L, W, H = pump_footprint(p["motor_kw"])
        pump_L_max = max(pump_L_max, L)
        items.append(_item(p["tag"], "pump", p["tag"], x, y_pump, W, L, H, standby=p.get("standby", False),
                           motor_kw=p["motor_kw"]))
        x += W + PUMP_GAP_M
    pump_row_w = x - PUMP_GAP_M

    # Ancillaries to the right of the pumps
    aux = data["aux"]
    tD, tH = tank_diameter(aux["expansion_tank"]["volume_l"])
    sep_D = max(0.35, aux["air_separator_dn"] / 1000 * 2.5)
    anc = [("ET-1", "tank", f"Expansion tank {aux['expansion_tank']['volume_l']:.0f} L", tD, tD, tH),
           ("AS-1", "separator", f"Air/dirt separator DN{aux['air_separator_dn']}", round(sep_D, 2), round(sep_D, 2),
            round(sep_D * 3, 2))]
    if water:
        anc.append(("WT-1", "skid", "Water treatment skid", 1.2, 0.8, 1.6))
    anc += [("MCC-1", "panel", "MCC / VFD panels (allowance)", max(2.4, 0.6 * n + 0.6), 0.6, 2.2),
            ("BMS-1", "panel", "Plant controller panel", 0.8, 0.4, 2.0)]
    ax = pump_row_w + 2 * clr
    ay = clr
    col_w = 0.0
    for tag, kind, label, L, W, H in anc:
        if ay + W > y_pump + max(pump_L_max, 2.0) + 0.5 and ay > clr:  # wrap to a new column
            ax += col_w + clr
            ay = clr
            col_w = 0.0
        items.append(_item(tag, kind, label, ax, ay, L, W, H))
        ay += W + 0.8
        col_w = max(col_w, L)
    anc_right = ax + col_w

    # Chiller row above the aisle; each chiller with its tube-pull zone behind it
    y_ch = y_pump + max(pump_L_max, 1.0) + AISLE_M
    x = clr
    for i in range(1, n + 1):
        items.append(_item(f"CH-{i}", "chiller", f"CH-{i}", x, y_ch, chW, chL, chH, sample=cm.get("source") == "GENERIC_SAMPLE",
                           standby=i > ch["n_duty"], model_id=cm.get("model_id", ""),
                           weight_kg=cm.get("operating_weight_kg")))
        clearances.append({"label": "tube pull" if water else "service / airflow", "x": x, "y": y_ch + chL, "L": chW,
                           "W": chL if water else clr})
        x += chW + clr
    ch_row_w = x - clr
    tube = chL if water else clr
    room_w = max(ch_row_w, anc_right) + clr
    room_d = y_ch + chL + tube + 0.3
    room_h = round(max(4.5, chH + 2.2), 1)

    headers = []
    hy = clr + header_band / 2
    for sid, label in (("chw", "CHW headers"), ("cw", "CW headers")):
        if sid == "cw" and not water:
            continue
        headers.append({"id": sid, "label": label, "y": round(hy, 3), "x0": clr * 0.5, "x1": round(pump_row_w + clr * 0.5, 3)})
        hy -= 0.35

    # Roof: cooling tower cells
    roof = []
    if water:
        tw = data["tower"]
        tL, tW, tH = tower_footprint(tw["q_rej_kw_each"])
        x = 2.0
        for i in range(1, int(tw["cells"]) + 1):
            roof.append(_item(f"CT-{i}", "tower", f"CT-{i}", x, 2.0, tL, tW, tH, standby=i > tw["duty_cells"]))
            x += tL + 1.0

    return {"room": {"w": round(room_w, 2), "d": round(room_d, 2), "h": room_h}, "items": items,
            "clearances": clearances, "headers": headers, "roof": roof, "aisle_y": round(y_pump + max(pump_L_max, 1.0), 3),
            "aisle_m": AISLE_M, "service_clearance_m": clr, "outdoor": not water,
            "notes": ["Indicative arrangement for space planning. Chiller sizes from the selected catalogue item; pump, tank, "
                      "panel and tower sizes are GENERIC_SAMPLE estimates. Check against the manufacturers' drawings.",
                      f"Service clearance {clr} m around chillers; tube-pull space equal to the chiller length at one end "
                      "(water-cooled). Main aisle " + f"{AISLE_M} m."]}


def levels(model: dict, data: dict) -> dict:
    """Building levels for the riser: plant level, AHU levels spread over the static height, roof."""
    st = float(model["piping"]["static_height_m"])
    fh = float((model.get("drawings") or {}).get("floor_height_m") or 4.0)
    n_lv = max(1, math.ceil(st / fh))
    ahus = [c for c in data["topology"]["components"] if c["type"] == "ahu"]
    lv = []
    for k, a in enumerate(ahus):
        given = (model["loads"]["ahus"][k].get("level") if k < len(model["loads"]["ahus"]) else None)
        if given is not None:
            lev = int(given)
        else:  # spread evenly, the last (index) AHU on the top level
            lev = 1 + round(k * (n_lv - 1) / max(len(ahus) - 1, 1)) if len(ahus) > 1 else n_lv
        lv.append({"ahu": a["id"], "level": min(max(lev, 0), n_lv)})
    return {"floor_height_m": fh, "n_levels": n_lv, "roof_level": n_lv + 1, "ahus": lv, "static_height_m": st}
