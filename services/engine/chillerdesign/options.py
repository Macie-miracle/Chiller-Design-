"""Plant option generator: builds 3-5 alternative configurations and ranks them."""
from __future__ import annotations

import copy
import math

from .engine import collect, new_graph
from .model import validate
from .units import KW_PER_TR


def _n_for(peak_tr: float, margin: float, max_tr: float, start: int) -> int:
    return max(start, math.ceil(peak_tr * (1 + margin) / max_tr))


def candidates(model: dict, peak_tr: float) -> list[tuple[str, dict]]:
    m = model["plant"]
    margin = float(m.get("sizing_margin", 0.1))
    opts = [("As designed", {})]
    for n in (2, 3):
        opts.append((f"Water-cooled centrifugal, variable primary, {n}+1",
                     {"cooling": "water", "compressor": "centrifugal", "topology": "variable_primary",
                      "n_duty": _n_for(peak_tr, margin, 1500, n), "redundancy": "N+1"}))
    opts.append(("Water-cooled screw, primary-secondary, N+1",
                 {"cooling": "water", "compressor": "screw", "topology": "primary_secondary",
                  "n_duty": _n_for(peak_tr, margin, 400, 2), "redundancy": "N+1"}))
    opts.append(("Air-cooled screw, variable primary, N+1",
                 {"cooling": "air", "compressor": "screw", "topology": "variable_primary",
                  "n_duty": _n_for(peak_tr, margin, 500, 2), "redundancy": "N+1"}))
    return opts


def generate(model: dict, max_options: int = 5) -> list[dict]:
    base = new_graph()
    bout = collect(base.run(model), model)
    peak_tr = bout["data"]["loads"]["peak_kw"] / KW_PER_TR
    seen, results = set(), []
    for name, change in candidates(model, peak_tr):
        m = copy.deepcopy(model)
        m["plant"].update(change)
        sig = tuple(m["plant"][k] for k in ("cooling", "compressor", "topology", "n_duty", "redundancy"))
        if sig in seen or validate(m) or m["plant"]["n_duty"] > 8:
            continue
        seen.add(sig)
        r = collect(new_graph().run(m), m)
        d = r["data"]
        if not d["chillers"].get("model"):
            continue
        results.append({
            "name": name, "plant": {k: m["plant"][k] for k in ("cooling", "compressor", "topology", "n_duty", "redundancy")},
            "chiller": d["chillers"]["model"]["model_id"], "capex": d["boq"]["total"],
            "plant_kw_per_tr": d["energy"]["plant_kw_per_tr"], "annual_kwh": d["energy"]["annual_kwh"],
            "annual_cost": d["energy"]["annual_cost"], "lcc": d["lcc"]["lcc"],
            "footprint_m2": sum(c["dimensions_m"]["L"] * c["dimensions_m"]["W"] for c in [d["chillers"]["model"]])
            * d["chillers"]["n_total"],
            "iplv": d["chillers"]["iplv"],
            "warnings": len([w for w in r["warnings"] if w["severity"] != "info"]),
        })
        if len(results) >= max_options:
            break
    for key in ("capex", "plant_kw_per_tr", "annual_kwh", "lcc"):
        for rank, opt in enumerate(sorted(results, key=lambda o: o[key]), start=1):
            opt.setdefault("rank", {})[key] = rank
    results.sort(key=lambda o: o["lcc"])
    return results
