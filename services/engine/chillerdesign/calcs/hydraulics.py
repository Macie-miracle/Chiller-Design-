"""Pipe sizing for every pipe in the topology and index-circuit pump head."""
from __future__ import annotations

from ..trace import Trace, Warning_
from ..units import G
from . import pipes as P
from .fittings import GENERIC_K, SOURCE as K_SOURCE, minor_loss


def size_all(topo: dict, props: dict, piping: dict, cache: dict | None = None) -> tuple[dict, list[Trace], list[Warning_]]:
    """Size every pipe. ``props`` maps loop -> FluidProps. Returns per-pipe results.

    ``cache`` (optional) memoises results by the pipe's inputs so unchanged
    pipes are not recomputed when the model changes elsewhere.
    """
    limits = P.SizingLimits(float(piping["max_friction_pa_m"]), float(piping["velocity_factor"]))
    out: dict = {}
    traces: list[Trace] = []
    warns: list[Warning_] = []
    for pipe in topo["pipes"]:
        fp = props[pipe["loop"]]
        fixed = piping.get("dn_overrides", {}).get(pipe["id"])
        ck = (pipe["id"], round(pipe["flow_m3s"], 9), pipe["length_m"], tuple(sorted(pipe["fittings"].items())),
              round(fp.density, 6), round(fp.viscosity, 12), limits.max_friction_pa_m, limits.velocity_factor,
              piping["material"], fixed)
        if cache is not None and ck in cache:
            res, t, w = cache[ck]
        else:
            size, t, w = P.size_pipe(pipe["id"], pipe["flow_m3s"], fp.density, fp.viscosity, limits,
                                     piping["material"], fixed)
            v, re, f, dpdl = P.friction_gradient(pipe["flow_m3s"], size, fp.density, fp.viscosity)
            k_tot = sum(GENERIC_K.get(k, 0.0) * n for k, n in pipe["fittings"].items())
            dp_fit = minor_loss(k_tot, fp.density, v)
            res = {"dn": size.dn, "nps": size.nps, "id_m": size.id_m, "od_m": size.od_m, "velocity": v,
                   "re": re, "f": f, "dpdl": dpdl, "dp_friction": dpdl * pipe["length_m"],
                   "k_total": k_tot, "dp_fittings": dp_fit, "dp_total": dpdl * pipe["length_m"] + dp_fit,
                   "volume_m3": size.area * pipe["length_m"]}
            if cache is not None:
                cache[ck] = (res, t, w)
        out[pipe["id"]] = res
        traces.append(t)
        warns.extend(w)
    return out, traces, warns


def circuits(plant: dict, n_total: int) -> dict[str, list[str]]:
    """Pipes on each pump's index path (through chiller/pump no. 1 and the full mains)."""
    if plant["topology"] == "primary_secondary":
        c = {
            "chw_primary": ["P-HDR-PR", "P-PCHWP1-S", "P-CH1-EI", "P-CH1-EO", "P-HDR-PSUP"],
            "chw_secondary": ["P-HDR-PSUP", "P-SCHWP1-S", "P-SCHWP1-D", "P-HDR-SD", "P-CHWS-MAIN", "P-CHWR-MAIN"],
        }
    else:
        c = {"chw": ["P-HDR-PS", "P-CHWP1-S", "P-CHWP1-D", "P-HDR-PD", "P-CH1-EI", "P-CH1-EO", "P-HDR-CHWS",
                     "P-CHWS-MAIN", "P-CHWR-MAIN"]}
    if plant["cooling"] == "water":
        c["cw"] = ["P-HDR-CWS", "P-CWP1-S", "P-CH1-CI", "P-CH1-CO", "P-HDR-CWR", "P-CWR-MAIN", "P-CT1-I",
                   "P-CT1-O", "P-CWS-MAIN"]
    return c


def circuit_head(name: str, pipe_ids: list[str], sized: dict, extras: list[tuple[str, float, str]], rho: float,
                 margin: float) -> tuple[float, Trace]:
    """Pump head (Pa) = sum(pipe friction + fittings) + equipment drops, times (1 + margin)."""
    dp_pipes = sum(sized[p]["dp_friction"] for p in pipe_ids if p in sized)
    dp_fit = sum(sized[p]["dp_fittings"] for p in pipe_ids if p in sized)
    dp_eq = sum(x[1] for x in extras)
    total = (dp_pipes + dp_fit + dp_eq) * (1 + margin)
    inputs = {
        "dp_pipe": (round(dp_pipes / 1000, 2), "kPa", f"Darcy-Weisbach friction, {len(pipe_ids)} pipes on the index path"),
        "dp_fit": (round(dp_fit / 1000, 2), "kPa", f"fittings and valves, K values {K_SOURCE}"),
    }
    for label, dp, desc in extras:
        inputs[label] = (round(dp / 1000, 2), "kPa", desc)
    inputs["margin"] = (margin, "-", "pump head safety margin")
    t = Trace(f"hydraulics.{name}.head", f"Pump head, {name.replace('_', ' ')} circuit",
              round(total / (rho * G), 2), "m",
              "H = (sum dp_pipe + sum dp_fit + sum dp_equipment) x (1 + margin) / (rho g)",
              inputs, "ASHRAE Handbook - Fundamentals 2021, Ch. 22; HVAC Systems and Equipment, Ch. 44",
              sample_data=True,
              notes="Equipment pressure drops are GENERIC_SAMPLE until manufacturer data is loaded.")
    return total, t
