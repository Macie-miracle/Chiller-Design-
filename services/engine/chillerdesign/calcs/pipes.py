"""Pipe sizing and friction loss (Darcy-Weisbach with Colebrook-White).

Reference: ASHRAE Handbook - Fundamentals (2021), Chapter 22 "Pipe Sizing".
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from ..trace import Trace, Warning_

# Carbon steel ASME B36.10M Schedule 40: nominal size (DN) -> (NPS label, OD mm, wall mm)
STEEL_SCH40 = [
    (25, '1"', 33.40, 3.38),
    (32, '1-1/4"', 42.16, 3.56),
    (40, '1-1/2"', 48.26, 3.68),
    (50, '2"', 60.33, 3.91),
    (65, '2-1/2"', 73.03, 5.16),
    (80, '3"', 88.90, 5.49),
    (100, '4"', 114.30, 6.02),
    (125, '5"', 141.30, 6.55),
    (150, '6"', 168.28, 7.11),
    (200, '8"', 219.08, 8.18),
    (250, '10"', 273.05, 9.27),
    (300, '12"', 323.85, 10.31),
    (350, '14"', 355.60, 11.13),
    (400, '16"', 406.40, 12.70),
    (450, '18"', 457.20, 14.27),
    (500, '20"', 508.00, 15.09),
    (600, '24"', 609.60, 17.48),
]

ROUGHNESS_M = {"steel_sch40": 0.045e-3}  # commercial steel, ASHRAE Fundamentals Ch. 22 / Moody


@dataclass
class PipeSize:
    dn: int
    nps: str
    od_m: float
    id_m: float
    material: str = "steel_sch40"

    @property
    def area(self) -> float:
        return math.pi * self.id_m**2 / 4.0


def catalogue(material: str = "steel_sch40") -> list[PipeSize]:
    if material != "steel_sch40":
        raise ValueError(f"Pipe material '{material}' is not in the MVP catalogue yet")
    return [PipeSize(dn, nps, od / 1000, (od - 2 * w) / 1000, material) for dn, nps, od, w in STEEL_SCH40]


def by_dn(dn: int, material: str = "steel_sch40") -> PipeSize:
    for p in catalogue(material):
        if p.dn == dn:
            return p
    raise KeyError(dn)


def reynolds(v: float, d: float, rho: float, mu: float) -> float:
    return rho * v * d / mu


def colebrook(re: float, rel_rough: float) -> float:
    """Darcy friction factor from Colebrook-White, solved by fixed-point iteration.

    1/sqrt(f) = -2 log10( (e/D)/3.7 + 2.51/(Re sqrt(f)) )
    Laminar flow (Re < 2300) uses f = 64/Re.
    """
    if re <= 0:
        return 0.0
    if re < 2300:
        return 64.0 / re
    # Swamee-Jain starting value
    f = 0.25 / math.log10(rel_rough / 3.7 + 5.74 / re**0.9) ** 2
    for _ in range(50):
        new = (-2.0 * math.log10(rel_rough / 3.7 + 2.51 / (re * math.sqrt(f)))) ** -2
        if abs(new - f) < 1e-12:
            return new
        f = new
    return f


def friction_gradient(q: float, pipe: PipeSize, rho: float, mu: float) -> tuple[float, float, float, float]:
    """Return (velocity m/s, Reynolds, Darcy f, pressure gradient Pa/m)."""
    v = q / pipe.area
    re = reynolds(v, pipe.id_m, rho, mu)
    f = colebrook(re, ROUGHNESS_M[pipe.material] / pipe.id_m)
    dpdl = f / pipe.id_m * rho * v**2 / 2.0
    return v, re, f, dpdl


def velocity_limit(dn: int) -> float:
    """Default maximum velocity (m/s) by size. Typical design practice, editable per project.

    Small pipes are limited for noise/erosion, large mains allow more.
    """
    if dn <= 50:
        return 1.2
    if dn <= 150:
        return 2.0
    if dn <= 300:
        return 2.7
    return 3.0


@dataclass
class SizingLimits:
    max_friction_pa_m: float = 400.0  # ASHRAE Fundamentals Ch.22 suggests 100-400 Pa/m upper range
    velocity_factor: float = 1.0  # multiplies velocity_limit()


def size_pipe(key: str, q: float, rho: float, mu: float, limits: SizingLimits, material: str = "steel_sch40",
              fixed_dn: int | None = None) -> tuple[PipeSize, Trace, list[Warning_]]:
    """Select the smallest pipe that meets both velocity and friction limits."""
    warnings: list[Warning_] = []
    chosen = None
    cat = catalogue(material)
    if fixed_dn:
        chosen = by_dn(fixed_dn, material)
    else:
        for p in cat:
            v, _, _, dpdl = friction_gradient(q, p, rho, mu)
            if v <= velocity_limit(p.dn) * limits.velocity_factor and dpdl <= limits.max_friction_pa_m:
                chosen = p
                break
        if chosen is None:
            chosen = cat[-1]
            warnings.append(Warning_("PIPE_TOO_LARGE", "error", key,
                                     f"Flow {q*1000:.0f} L/s exceeds the largest catalogue pipe within limits.",
                                     "Split the flow into parallel headers or raise the friction limit."))
    v, re, f, dpdl = friction_gradient(q, chosen, rho, mu)
    vmax = velocity_limit(chosen.dn) * limits.velocity_factor
    if v > vmax:
        warnings.append(Warning_("HIGH_VELOCITY", "warning", key,
                                 f"Velocity {v:.2f} m/s is above the {vmax:.1f} m/s limit for DN{chosen.dn}.",
                                 "Increase the pipe size by one step."))
    if dpdl > limits.max_friction_pa_m:
        warnings.append(Warning_("HIGH_FRICTION", "warning", key,
                                 f"Friction {dpdl:.0f} Pa/m is above the {limits.max_friction_pa_m:.0f} Pa/m limit.",
                                 "Increase the pipe size by one step."))
    t = Trace(
        key=f"{key}.size", label=f"Pipe size {key}", value=f"DN{chosen.dn} ({chosen.nps})", unit="",
        formula="Smallest size with v = Q/A <= v_max and dp/L = f/D * rho v^2/2 <= limit; "
                "f from Colebrook: 1/sqrt(f) = -2 log10(e/(3.7D) + 2.51/(Re sqrt(f)))",
        inputs={
            "Q": (round(q * 1000, 3), "L/s", "design flow"),
            "D": (round(chosen.id_m * 1000, 2), "mm", f"inner diameter, {material} DN{chosen.dn}"),
            "e": (ROUGHNESS_M[material] * 1000, "mm", "absolute roughness"),
            "rho": (round(rho, 2), "kg/m3", "fluid density"),
            "mu": (mu, "Pa.s", "dynamic viscosity"),
            "v": (round(v, 3), "m/s", "velocity"),
            "v_max": (vmax, "m/s", "velocity limit for this size"),
            "Re": (round(re), "-", "Reynolds number"),
            "f": (round(f, 5), "-", "Darcy friction factor"),
            "dp/L": (round(dpdl, 1), "Pa/m", "friction gradient"),
            "limit": (limits.max_friction_pa_m, "Pa/m", "friction limit"),
        },
        reference="ASHRAE Handbook - Fundamentals 2021, Ch. 22; pipe IDs ASME B36.10M",
    )
    return chosen, t, warnings
