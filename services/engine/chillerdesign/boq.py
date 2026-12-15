"""Bill of Quantities generated from the model.

Quantities come from the topology and the sized pipes; unit rates come from
the editable rate database (placeholder rates until the user loads their own).
"""
from __future__ import annotations

import math
from collections import defaultdict

from . import library

SECTIONS = [
    ("chillers", "1. Chillers"),
    ("pumps", "2. Pumps"),
    ("towers", "3. Cooling towers"),
    ("pipes", "4. Pipes"),
    ("fittings", "5. Fittings"),
    ("valves", "6. Valves and strainers"),
    ("insulation", "7. Insulation"),
    ("supports", "8. Pipe supports"),
    ("ancillaries", "9. Expansion, air separation and water treatment"),
    ("controls", "10. Controls / BMS"),
    ("electrical", "11. Electrical"),
    ("tc", "12. Testing and commissioning"),
]


def support_spacing_m(dn: int) -> float:
    """Typical maximum hanger spacing for steel water pipe (ASME B31.9 Table 921.2.2(a) practice)."""
    table = [(25, 2.1), (40, 2.7), (50, 3.0), (80, 3.7), (100, 4.3), (150, 5.2), (200, 5.8), (300, 7.0), (10_000, 7.6)]
    for lim, s in table:
        if dn <= lim:
            return s
    return 7.6


class RateBook:
    def __init__(self, overrides: dict | None = None):
        self.db = library.rates()
        self.over = overrides or {}

    def get(self, key: str, dn: int | None = None) -> tuple[float, float, str]:
        ok = f"{key}:{dn}" if dn else key
        if ok in self.over:
            o = self.over[ok]
            return float(o.get("supply", 0)), float(o.get("install", 0)), "USER"
        item = self.db["items"][key]
        if dn is not None and "by_dn" in item:
            r = item["by_dn"].get(str(dn)) or list(item["by_dn"].values())[-1]
            return float(r["supply"]), float(r["install"]), self.db["source"]
        return float(item.get("supply", 0)), float(item.get("install", 0)), self.db["source"]

    def unit(self, key: str) -> str:
        return self.db["items"][key]["unit"]


def _line(section, key, desc, unit, qty, supply, install, source, basis):
    return {"section": section, "key": key, "description": desc, "unit": unit, "qty": round(qty, 2),
            "supply_rate": round(supply, 2), "install_rate": round(install, 2),
            "rate": round(supply + install, 2), "amount": round(qty * (supply + install), 2),
            "rate_source": source, "basis": basis}


def build(ctx: dict, costs: dict, brands: dict) -> dict:
    rb = RateBook(costs.get("rate_overrides"))
    waste = float(costs.get("pipe_waste_pct", 5)) / 100
    lines: list[dict] = []
    plant = ctx["plant"]
    ch = ctx["chillers"]
    model = ch.get("model")

    # 1 Chillers
    if model:
        key = f"chiller_{plant['cooling']}_{model['compressor']}_per_tr"
        s, i, src = rb.get(key)
        tr = model["nominal_tr"]
        lines.append(_line("chillers", key, f"Chiller {model['model_id']}, {tr} TR "
                           f"({'GENERIC_SAMPLE' if model['source'] == 'GENERIC_SAMPLE' else model['brand']})",
                           "no", ch["n_total"], s * tr, i * tr, src,
                           f"{ch['n_duty']} duty + {ch['n_total'] - ch['n_duty']} standby; rate per TR x {tr} TR"))

    # 2 Pumps (grouped by role and motor size)
    groups = defaultdict(int)
    for p in ctx["pumps"]["list"]:
        groups[(p["role"], p["motor_kw"], round(p["flow_m3s"] * 1000, 1), round(p["head_m"], 1))] += 1
    sb, ib, srcb = rb.get("pump_base_each")
    sk, ik, srck = rb.get("pump_per_motor_kw")
    for (role, mkw, q, h), n in sorted(groups.items()):
        lines.append(_line("pumps", "pump", f"Pump, {role.replace('_', ' ')}, {q} L/s at {h} m, {mkw} kW motor",
                           "no", n, sb + sk * mkw, ib + ik * mkw, srcb, "count from topology; motor from pump selection"))

    # 3 Towers
    if plant["cooling"] == "water":
        t = ctx["tower"]
        s, i, src = rb.get("tower_per_kw_rejected")
        q = t["q_rej_kw_each"]
        lines.append(_line("towers", "tower_cell", f"Cooling tower cell, {q:.0f} kW rejection, "
                           f"range {t['range_k']:.1f} K, approach {t['approach_k']:.1f} K",
                           "no", t["cells"], s * q, i * q, src, "one cell per chiller"))

    # 4-8 Piping by DN
    by_dn_len = defaultdict(float)
    ins_len = defaultdict(float)
    fit = defaultdict(lambda: defaultdict(int))
    supports = 0
    for pipe in ctx["topology"]["pipes"]:
        r = ctx["pipes"][pipe["id"]]
        dn = r["dn"]
        by_dn_len[dn] += pipe["length_m"]
        if pipe["insulated"]:
            ins_len[dn] += pipe["length_m"]
        for k, n in pipe["fittings"].items():
            fit[k][dn] += n
        supports += math.ceil(pipe["length_m"] / support_spacing_m(dn))
    mat = ctx["piping"]["material"]
    for dn in sorted(by_dn_len):
        s, i, src = rb.get("pipe_steel_sch40_per_m", dn)
        L = by_dn_len[dn] * (1 + waste)
        lines.append(_line("pipes", f"pipe_steel_sch40_per_m:{dn}", f"Pipe {mat.replace('_', ' ')}, DN{dn}", "m", L, s, i, src,
                           f"{by_dn_len[dn]:.1f} m from topology + {waste*100:.0f} % waste"))
    fit_map = {"elbow_90": ("fittings", "elbow_90_each", "90 degree elbow"),
               "tee_branch": ("fittings", "tee_each", "Tee"),
               "butterfly_valve": ("valves", "butterfly_valve_each", "Butterfly isolation valve"),
               "check_valve": ("valves", "check_valve_each", "Check valve"),
               "strainer": ("valves", "strainer_each", "Y-strainer")}
    for k, (sec, rk, label) in fit_map.items():
        for dn in sorted(fit[k]):
            s, i, src = rb.get(rk, dn)
            lines.append(_line(sec, f"{rk}:{dn}", f"{label}, DN{dn}", "no", fit[k][dn], s, i, src,
                               "count from topology (fittings per branch: GENERIC_SAMPLE assumption)"))
    if "BYP" in [c["id"] for c in ctx["topology"]["components"]]:
        dn = ctx["pipes"]["P-BYP-1"]["dn"]
        s, i, src = rb.get("control_valve_each", dn)
        lines.append(_line("valves", f"control_valve_each:{dn}", f"Bypass control valve CV-BYP, DN{dn}, "
                           f"Kv {ctx['aux']['bypass_valve']['kv']:.0f}", "no", 1, s, i, src, "minimum-flow bypass"))
    if plant["cooling"] == "water" and any(d["tag"] == "CV-TBYP" for d in ctx["instruments"]["devices"]):
        dn = ctx["pipes"]["P-CWS-MAIN"]["dn"]
        s, i, src = rb.get("control_valve_each", dn)
        lines.append(_line("valves", f"control_valve_each:{dn}", f"Tower bypass control valve CV-TBYP, DN{dn}", "no", 1,
                           s, i, src, "holds the minimum condenser water temperature (Controls tab)"))
    ahu_valves = defaultdict(int)
    for c in ctx["topology"]["components"]:
        if c["type"] == "ahu":
            dn = ctx["pipes"][f"P-{c['id'].replace('-', '')}-S"]["dn"]
            ahu_valves[(c.get("valve", "2way"), dn)] += 1
    for (kind, dn), n in sorted(ahu_valves.items()):
        rk = "three_way_valve_each" if kind == "3way" else "control_valve_each"
        s, i, src = rb.get(rk, dn)
        lines.append(_line("valves", f"{rk}:{dn}", f"AHU coil {'three-way' if kind == '3way' else 'two-way'} control "
                           f"valve, DN{dn}", "no", n, s, i, src, "one per AHU coil from the AHU list"))
    for dn in sorted(ins_len):
        s, i, src = rb.get("insulation_per_m", dn)
        lines.append(_line("insulation", f"insulation_per_m:{dn}", f"CHW pipe insulation with vapour barrier, DN{dn}",
                           "m", ins_len[dn] * (1 + waste), s, i, src, "chilled-water pipes only"))
    s, i, src = rb.get("pipe_support_each")
    lines.append(_line("supports", "pipe_support_each", "Pipe support / hanger", "no", supports, s, i, src,
                       "length / max spacing per size (ASME B31.9 practice)"))

    # 9 Ancillaries
    aux = ctx["aux"]
    s, i, src = rb.get("expansion_tank_per_litre")
    vol = max(math.ceil(aux["expansion_tank"]["volume_l"] / 50) * 50, 50)
    lines.append(_line("ancillaries", "expansion_tank_per_litre", f"Diaphragm expansion tank, {vol} L", "L", vol, s, i, src,
                       "rounded up to 50 L"))
    dn = aux["air_separator_dn"]
    s, i, src = rb.get("air_separator_each", dn)
    lines.append(_line("ancillaries", f"air_separator_each:{dn}", f"Air/dirt separator, DN{dn}", "no", 1, s, i, src,
                       "sized to the CHW return main"))
    if plant["cooling"] == "water":
        s, i, src = rb.get("water_treatment_lot")
        lines.append(_line("ancillaries", "water_treatment_lot", "Condenser water treatment and blowdown control", "lot",
                           1, s, i, src, ""))

    # 10 Controls: from the points list and field devices (Controls tab)
    from .controls.points import boq_items

    for key, desc, unit, qty, basis in boq_items(ctx["controls"], ctx["instruments"]["devices"], ch["n_total"]):
        if qty <= 0:
            continue
        s, i, src = rb.get(key)
        if key == "bms_controller_each":
            desc += f" ({brands.get('bms', 'generic_bacnet').replace('_', ' ')})"
        lines.append(_line("controls", key, desc, unit, qty, s, i, src, basis))

    # 11 Electrical
    s, i, src = rb.get("electrical_per_kw_connected")
    kw = ctx["energy"]["connected_kw"]
    lines.append(_line("electrical", "electrical_per_kw_connected", "Power supply, starters/VFDs and cabling (connected load)", "kW",
                       kw, s, i, src, "chillers + pump motors + tower fans"))

    subtotal = sum(l["amount"] for l in lines)
    tc_pct = rb.db["items"]["testing_commissioning_pct"]["value"]
    lines.append({"section": "tc", "key": "tc", "description": "Testing, adjusting, balancing and commissioning",
                  "unit": "%", "qty": tc_pct, "supply_rate": 0, "install_rate": round(subtotal / 100, 2),
                  "rate": round(subtotal / 100, 2), "amount": round(subtotal * tc_pct / 100, 2),
                  "rate_source": rb.db["source"], "basis": f"{tc_pct} % of sections 1-11"})
    total_before = sum(l["amount"] for l in lines)
    cont = float(costs.get("contingency_pct", 10))
    sections = []
    for sid, label in SECTIONS:
        sl = [l for l in lines if l["section"] == sid]
        if sl:
            sections.append({"id": sid, "label": label, "lines": sl, "subtotal": round(sum(l["amount"] for l in sl), 2)})
    return {"currency": rb.db["currency"], "sections": sections, "subtotal": round(total_before, 2),
            "contingency_pct": cont, "contingency": round(total_before * cont / 100, 2),
            "total": round(total_before * (1 + cont / 100), 2),
            "placeholder_rates": any(l["rate_source"] == "PLACEHOLDER" for l in lines),
            "rate_note": rb.db["note"]}


def diff(a: dict, b: dict) -> dict:
    """Line-by-line difference between two BOQs (b - a)."""
    def index(boq):
        return {(l["section"], l["key"], l["description"]): l for s in boq["sections"] for l in s["lines"]}
    ia, ib = index(a), index(b)
    keys = sorted(set(ia) | set(ib), key=lambda k: (k[0], k[1]))
    rows = []
    for k in keys:
        la, lb = ia.get(k), ib.get(k)
        qa = la["qty"] if la else 0
        qb = lb["qty"] if lb else 0
        aa = la["amount"] if la else 0
        ab = lb["amount"] if lb else 0
        if abs(ab - aa) > 0.005 or abs(qb - qa) > 0.005:
            rows.append({"section": k[0], "description": k[2], "qty_a": qa, "qty_b": qb, "qty_diff": round(qb - qa, 2),
                         "amount_a": aa, "amount_b": ab, "amount_diff": round(ab - aa, 2)})
    return {"rows": rows, "total_a": a["total"], "total_b": b["total"], "total_diff": round(b["total"] - a["total"], 2)}
