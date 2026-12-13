"""Pump duty and motor selection."""
from __future__ import annotations

from ..trace import Trace
from ..units import G

IEC_MOTOR_KW = [0.37, 0.55, 0.75, 1.1, 1.5, 2.2, 3, 4, 5.5, 7.5, 11, 15, 18.5, 22, 30, 37, 45, 55, 75, 90,
                110, 132, 160, 200, 250, 315, 355, 400]


def motor_size(shaft_kw: float, service_factor: float = 1.15) -> float:
    need = shaft_kw * service_factor
    for m in IEC_MOTOR_KW:
        if m >= need:
            return m
    return IEC_MOTOR_KW[-1]


def select(tag: str, q: float, dp: float, rho: float, eff: float, motor_eff: float) -> tuple[dict, list[Trace]]:
    head_m = dp / (rho * G)
    hyd_kw = rho * G * q * head_m / 1000.0
    shaft = hyd_kw / eff
    motor = motor_size(shaft)
    elec = shaft / motor_eff
    t1 = Trace(f"pumps.{tag}.shaft_kw", f"{tag} shaft power", round(shaft, 2), "kW",
               "P_shaft = rho g Q H / eta_pump",
               {"rho": (round(rho, 1), "kg/m3", "fluid density"), "g": (G, "m/s2", "gravity"),
                "Q": (round(q * 1000, 2), "L/s", "design flow per pump"), "H": (round(head_m, 2), "m", "pump head"),
                "eta_pump": (eff, "-", "pump efficiency, GENERIC_SAMPLE")},
               "Pump affinity / hydraulic power definition; ASHRAE HVAC Systems and Equipment Ch. 44",
               sample_data=True)
    t2 = Trace(f"pumps.{tag}.motor_kw", f"{tag} motor", motor, "kW",
               "Next IEC 60072 standard size >= 1.15 x P_shaft",
               {"P_shaft": (round(shaft, 2), "kW", "shaft power"), "SF": (1.15, "-", "service factor")},
               "IEC 60072-1 frame/output series")
    return {"tag": tag, "flow_m3s": q, "head_m": head_m, "shaft_kw": shaft, "motor_kw": motor,
            "elec_kw": elec}, [t1, t2]
