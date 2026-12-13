"""Design cooling load: quick estimate, typed peak or imported hourly profile."""
from __future__ import annotations

from ..model import BUILDING_TYPES
from ..trace import Trace
from ..units import KW_PER_TR


def design_load(loads: dict) -> tuple[float, float, Trace, Trace]:
    """Return (peak_kw, eflh, peak trace, annual trace)."""
    bt = BUILDING_TYPES.get(loads.get("building_type") or "office", BUILDING_TYPES["office"])
    div = float(loads.get("diversity") or 1.0)
    mode = loads.get("mode", "quick")
    if mode == "hourly" and loads.get("hourly_kw"):
        series = [float(x) for x in loads["hourly_kw"]]
        peak = max(series) * div
        annual_kwh = sum(series) * div
        eflh = annual_kwh / peak if peak > 0 else 0
        t = Trace("loads.peak_kw", "Design cooling load", round(peak, 1), "kW",
                  "Q_peak = max(Q_h) x diversity", {
                      "max(Q_h)": (round(max(series), 1), "kW", f"maximum of {len(series)} imported hourly values"),
                      "diversity": (div, "-", "diversity factor")},
                  "Imported load profile")
    elif mode == "peak":
        peak = float(loads["peak_kw"]) * div
        eflh = float(loads.get("eflh") or bt["eflh"])
        t = Trace("loads.peak_kw", "Design cooling load", round(peak, 1), "kW",
                  "Q_peak = Q_entered x diversity", {
                      "Q_entered": (loads["peak_kw"], "kW", "peak load from HAP/TRACE or by hand"),
                      "diversity": (div, "-", "diversity factor")}, "User input")
    else:
        wpm2 = float(loads.get("w_per_m2") or bt["w_per_m2"])
        area = float(loads["area_m2"])
        peak = wpm2 * area / 1000.0 * div
        eflh = float(loads.get("eflh") or bt["eflh"])
        t = Trace("loads.peak_kw", "Design cooling load (quick estimate)", round(peak, 1), "kW",
                  "Q_peak = q'' x A / 1000 x diversity", {
                      "q''": (wpm2, "W/m2", f"load density, {bt['label']} rule-of-thumb default"),
                      "A": (area, "m2", "conditioned floor area"),
                      "diversity": (div, "-", "diversity factor")},
                  "Concept rule of thumb; replace with a HAP/TRACE load calculation for design",
                  notes="Quick-estimate densities are editable assumptions, not a load calculation.")
    ta = Trace("loads.eflh", "Equivalent full-load hours", round(eflh), "h/yr",
               "EFLH = annual cooling energy / peak load",
               {"EFLH": (round(eflh), "h", "from imported profile" if mode == "hourly" else f"{bt['label']} default assumption")},
               "Screening assumption until the Phase 3 hourly simulation")
    return peak, eflh, t, ta


def peak_tr(peak_kw: float) -> float:
    return peak_kw / KW_PER_TR
