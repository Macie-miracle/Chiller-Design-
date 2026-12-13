"""Chiller selection at full and part load.

Part-load efficiency is rated per AHRI 550/590 (I-P) / 551/591 (SI):
IPLV = 1 / (0.01/A + 0.42/B + 0.45/C + 0.12/D) for kW/TR values at 100/75/50/25 % load.
"""
from __future__ import annotations

from ..trace import Trace, Warning_
from ..units import KW_PER_TR
from .. import library

AHRI_WEIGHTS = {"100": 0.01, "75": 0.42, "50": 0.45, "25": 0.12}


def iplv_kw_per_tr(plv: dict) -> float:
    """AHRI 550/590 IPLV for efficiency expressed as kW/TR (lower is better)."""
    return 1.0 / sum(w / plv[k] for k, w in AHRI_WEIGHTS.items())


def kw_per_tr_at(plv: dict, load_frac: float) -> float:
    """Linear interpolation of the rated part-load curve (clamped to 25..100 %)."""
    pts = sorted((int(k) / 100.0, v) for k, v in plv.items())
    x = min(max(load_frac, pts[0][0]), pts[-1][0])
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return pts[-1][1]


def select(peak_kw: float, plant: dict, brand: str) -> tuple[dict | None, dict, list[Trace], list[Warning_]]:
    """Pick the smallest catalogue model with capacity >= required per-chiller capacity."""
    warnings: list[Warning_] = []
    traces: list[Trace] = []
    n = int(plant["n_duty"])
    margin = float(plant.get("sizing_margin", 0.1))
    n_total = n + (1 if plant.get("redundancy") == "N+1" else 0)
    req_each = peak_kw * (1 + margin) / n
    models = library.chillers(plant["cooling"], plant["compressor"], brand)
    used_brand = brand
    if not models:
        warnings.append(Warning_("BRAND_NO_DATA", "warning", "brands.equipment",
                                 f"No chiller data is loaded for brand '{brand}'. Using generic sample data.",
                                 "Import the manufacturer's catalog in the Brand tab."))
        models = library.chillers(plant["cooling"], plant["compressor"], "generic")
        used_brand = "generic"
    chosen = next((m for m in models if m["nominal_kw"] >= req_each), None)
    if chosen is None:
        warnings.append(Warning_("CHILLER_TOO_SMALL", "error", "plant.n_duty",
                                 f"No catalogue chiller reaches {req_each:.0f} kW each.",
                                 "Increase the number of duty chillers."))
        chosen = models[-1] if models else None
    info = {"n_duty": n, "n_total": n_total, "required_each_kw": req_each, "brand_used": used_brand}
    traces.append(Trace("chillers.required_each_kw", "Required capacity per chiller", round(req_each, 1), "kW",
                        "Q_each = Q_peak x (1 + margin) / N_duty",
                        {"Q_peak": (round(peak_kw, 1), "kW", "design load"),
                         "margin": (margin, "-", "sizing margin"),
                         "N_duty": (n, "-", "duty chillers")},
                        "Design practice; ASHRAE 90.1 Sec. 6.5.4 limits oversizing without staging"))
    if chosen:
        cap = chosen["nominal_kw"]
        installed = cap * n
        over = installed / peak_kw - 1 if peak_kw else 0
        info.update({"model": chosen, "capacity_each_kw": cap, "installed_duty_kw": installed,
                     "oversize": over, "iplv": iplv_kw_per_tr(chosen["part_load_kw_per_tr"])})
        traces.append(Trace("chillers.selection", "Selected chiller", chosen["model_id"], "",
                            "Smallest model with Q_model >= Q_each",
                            {"Q_model": (cap, "kW", f"{chosen['nominal_tr']} TR nominal"),
                             "Q_each": (round(req_each, 1), "kW", "required per chiller")},
                            chosen["source"], sample_data=chosen["source"] == "GENERIC_SAMPLE",
                            notes="GENERIC_SAMPLE: illustrative data, not a manufacturer's product."
                            if chosen["source"] == "GENERIC_SAMPLE" else "Imported catalog data."))
        plv = chosen["part_load_kw_per_tr"]
        traces.append(Trace("chillers.full_load_kw_per_tr", "Full-load efficiency", plv["100"], "kW/TR",
                            "Rated at 100 % load, AHRI standard conditions",
                            {"kW/TR@100%": (plv["100"], "kW/TR", "catalogue value")},
                            "AHRI 550/590", sample_data=chosen["source"] == "GENERIC_SAMPLE"))
        traces.append(Trace("chillers.iplv", "IPLV", round(info["iplv"], 3), "kW/TR",
                            "IPLV = 1 / (0.01/A + 0.42/B + 0.45/C + 0.12/D)",
                            {"A": (plv["100"], "kW/TR", "100 % load"), "B": (plv["75"], "kW/TR", "75 % load"),
                             "C": (plv["50"], "kW/TR", "50 % load"), "D": (plv["25"], "kW/TR", "25 % load")},
                            "AHRI 550/590 (2023) Sec. 5.4", sample_data=chosen["source"] == "GENERIC_SAMPLE"))
        p_in = cap / KW_PER_TR * plv["100"]
        info["input_kw_each"] = p_in
        traces.append(Trace("chillers.input_kw_each", "Chiller input power at full load", round(p_in, 1), "kW",
                            "P = Q / 3.517 x kW/TR",
                            {"Q": (cap, "kW", "chiller capacity"), "kW/TR": (plv["100"], "kW/TR", "full load")},
                            "Definition", sample_data=True))
        if over > 0.30:
            warnings.append(Warning_("OVERSIZED", "warning", "chillers.selection",
                                     f"Installed duty capacity is {over*100:.0f} % above the design load.",
                                     "Reduce the margin, change the chiller count or use a smaller model."))
        lift_k = (plant["cwr_c"] if plant["cooling"] == "water" else 35.0) - plant["chws_c"]
        info["lift_k"] = lift_k
    return chosen, info, traces, warnings
