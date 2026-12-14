"""Fluid properties.

Uses CoolProp when it is installed (water and ethylene/propylene glycol
mixtures). When CoolProp is unavailable (for example in the in-browser demo)
water properties fall back to published correlations, and glycol is refused.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

_CP = None
HAVE_COOLPROP = False


def coolprop():
    """Return the CoolProp module if available (checked again until found; the browser loads it late)."""
    global _CP, HAVE_COOLPROP
    if _CP is None:
        try:  # pragma: no cover - availability depends on the runtime
            import CoolProp.CoolProp as cp_mod

            _CP = cp_mod
            HAVE_COOLPROP = True
        except Exception:  # pragma: no cover
            return None
    return _CP


coolprop()

SYSTEM_PRESSURE_PA = 300_000.0  # nominal static pressure for property lookups

GLYCOLS = {"water": None, "water_fixed": None, "ethylene_glycol": "MEG", "propylene_glycol": "MPG"}
FIXED_WATER = {"density": 1000.0, "cp": 4180.0}  # reference-test water (rho 1,000 kg/m3, cp 4.18 kJ/kg.K)


@dataclass
class FluidProps:
    density: float  # kg/m3
    viscosity: float  # Pa.s (dynamic)
    cp: float  # J/kg.K
    source: str


def _water_correlations(t_c: float) -> FluidProps:
    """Liquid water at 0..100 degC.

    density: Kell (1975), J. Chem. Eng. Data 20(1), eq. for 0-150 degC at 1 atm.
    viscosity: Vogel equation, A=2.414e-5 Pa.s, B=247.8 K, C=140 K.
    cp: 4th-order polynomial fit to IAPWS-95 at 1 atm (kJ/kg.K); within 0.1 % for 0-50 degC,
    the chilled and condenser water range (tests check this against CoolProp).
    """
    t = t_c
    rho = (
        999.83952
        + 16.945176 * t
        - 7.9870401e-3 * t**2
        - 46.170461e-6 * t**3
        + 105.56302e-9 * t**4
        - 280.54253e-12 * t**5
    ) / (1 + 16.879850e-3 * t)
    tk = t + 273.15
    mu = 2.414e-5 * 10 ** (247.8 / (tk - 140.0))
    cp = (
        4.2174
        - 3.720283e-3 * t
        + 1.412855e-4 * t**2
        - 2.654387e-6 * t**3
        + 2.093236e-8 * t**4
    ) * 1000.0
    return FluidProps(rho, mu, cp, "Correlations: Kell (1975) density, Vogel viscosity, IAPWS-fit cp")


def properties(t_c: float, fluid: str = "water", concentration: float = 0.0) -> FluidProps:
    """Return properties at temperature ``t_c`` (degC).

    ``concentration`` is the glycol mass fraction (0..0.6).
    """
    if fluid not in GLYCOLS:
        raise ValueError(f"Unknown fluid '{fluid}'")
    if fluid == "water_fixed":
        mu = _water_correlations(t_c).viscosity
        return FluidProps(FIXED_WATER["density"], mu, FIXED_WATER["cp"],
                          "Fixed-property water: rho 1,000 kg/m3, cp 4.18 kJ/kg.K (viscosity from Vogel)")
    if fluid != "water" and concentration > 0:
        if coolprop() is None:
            raise RuntimeError("Glycol mixtures need CoolProp, which is still loading or not available")
        name = f"INCOMP::{GLYCOLS[fluid]}[{concentration:.3f}]"
        tk = t_c + 273.15
        p = SYSTEM_PRESSURE_PA
        return FluidProps(
            _CP.PropsSI("D", "T", tk, "P", p, name),
            _CP.PropsSI("V", "T", tk, "P", p, name),
            _CP.PropsSI("C", "T", tk, "P", p, name),
            f"CoolProp {name}",
        )
    if coolprop() is not None:
        tk = t_c + 273.15
        p = SYSTEM_PRESSURE_PA
        return FluidProps(
            _CP.PropsSI("D", "T", tk, "P", p, "Water"),
            _CP.PropsSI("V", "T", tk, "P", p, "Water"),
            _CP.PropsSI("C", "T", tk, "P", p, "Water"),
            "CoolProp Water (IAPWS-95)",
        )
    return _water_correlations(t_c)


def mean_temp(a: float, b: float) -> float:
    return (a + b) / 2.0


def latent_heat_evaporation(t_c: float) -> float:
    """Latent heat of vaporisation of water, J/kg (Watson-type fit, 0-100 degC).

    h_fg ~ 2,501 kJ/kg at 0 degC falling about 2.37 kJ/kg per K.
    """
    if coolprop() is not None:
        tk = t_c + 273.15
        return _CP.PropsSI("H", "T", tk, "Q", 1, "Water") - _CP.PropsSI("H", "T", tk, "Q", 0, "Water")
    return (2501.0 - 2.361 * t_c) * 1000.0


def nan_guard(x: float) -> float:
    return 0.0 if (x is None or math.isnan(x)) else x
