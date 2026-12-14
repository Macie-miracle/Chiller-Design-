"""Moist-air psychrometrics (SI), ASHRAE Handbook - Fundamentals 2021, Ch. 1.

Pure Python so it runs in the browser engine. Pressures in Pa, temperatures in degC,
humidity ratio W in kg water / kg dry air, enthalpy in kJ/kg dry air.
"""
from __future__ import annotations

import math

P_STD = 101_325.0


def p_ws(t: float) -> float:
    """Saturation pressure over water/ice, Pa (Hyland-Wexler, ASHRAE Fundamentals Ch.1 Eq. 5-6)."""
    tk = t + 273.15
    if t >= 0:
        c8, c9, c10, c11, c12, c13 = -5.8002206e3, 1.3914993, -4.8640239e-2, 4.1764768e-5, -1.4452093e-8, 6.5459673
        return math.exp(c8 / tk + c9 + c10 * tk + c11 * tk**2 + c12 * tk**3 + c13 * math.log(tk))
    c1, c2, c3, c4, c5, c6, c7 = (-5.6745359e3, 6.3925247, -9.6778430e-3, 6.2215701e-7, 2.0747825e-9,
                                  -9.4840240e-13, 4.1635019)
    return math.exp(c1 / tk + c2 + c3 * tk + c4 * tk**2 + c5 * tk**3 + c6 * tk**4 + c7 * math.log(tk))


def w_from_pw(pw: float, p: float = P_STD) -> float:
    return 0.621945 * pw / (p - pw)


def w_sat(t: float, p: float = P_STD) -> float:
    return w_from_pw(p_ws(t), p)


def enthalpy(t: float, w: float) -> float:
    """h = 1.006 t + W (2501 + 1.86 t), kJ/kg dry air (Eq. 32)."""
    return 1.006 * t + w * (2501.0 + 1.86 * t)


def w_from_wb(tdb: float, twb: float, p: float = P_STD) -> float:
    """Humidity ratio from dry and wet bulb (Eq. 33)."""
    ws = w_sat(twb, p)
    return ((2501.0 - 2.326 * twb) * ws - 1.006 * (tdb - twb)) / (2501.0 + 1.86 * tdb - 4.186 * twb)


def wet_bulb(tdb: float, w: float, p: float = P_STD) -> float:
    """Thermodynamic wet bulb by bisection on Eq. 33."""
    lo, hi = -40.0, tdb
    for _ in range(60):
        mid = (lo + hi) / 2
        if w_from_wb(tdb, mid, p) > w:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def dew_point(w: float, p: float = P_STD) -> float:
    pw = w * p / (0.621945 + w)
    lo, hi = -60.0, 60.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if p_ws(mid) > pw:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def w_from_rh(tdb: float, rh: float, p: float = P_STD) -> float:
    return w_from_pw(rh * p_ws(tdb), p)


def rh(tdb: float, w: float, p: float = P_STD) -> float:
    pw = w * p / (0.621945 + w)
    return pw / p_ws(tdb)


def dry_air_density(tdb: float, w: float, p: float = P_STD) -> float:
    """Moist air density per kg dry air basis: rho = p / (287.042 (T)(1 + 1.607858 W)) (Eq. 28)."""
    v = 0.287042 * (tdb + 273.15) * (1 + 1.607858 * w) / (p / 1000)
    return 1.0 / v
