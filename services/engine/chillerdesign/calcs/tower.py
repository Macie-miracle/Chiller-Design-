"""Cooling tower sizing (heat rejection, flow, approach and range)."""
from __future__ import annotations

from ..trace import Trace, Warning_


def size(evap_kw_each: float, input_kw_each: float, n_total: int, n_duty: int, cws: float, cwr: float,
         wb: float, rho: float, cp: float, lib: dict) -> tuple[dict, list[Trace], list[Warning_]]:
    warns: list[Warning_] = []
    q_rej = evap_kw_each + input_kw_each  # condenser heat = evaporator + compressor input
    rng = cwr - cws
    approach = cws - wb
    flow = q_rej * 1000 / (rho * cp * rng)
    fan_kw = q_rej * lib["fan_kw_per_kw_rejected"]
    if approach < lib["min_approach_k"]:
        warns.append(Warning_("LOW_APPROACH", "warning", "plant.cws_c",
                              f"Tower approach {approach:.1f} K is below {lib['min_approach_k']} K; towers get very large.",
                              f"Raise condenser supply to at least {wb + lib['min_approach_k']:.1f} degC."))
    traces = [
        Trace("tower.heat_rejection_kw", "Heat rejection per cell", round(q_rej, 1), "kW",
              "Q_rej = Q_evap + P_input",
              {"Q_evap": (round(evap_kw_each, 1), "kW", "chiller capacity"),
               "P_input": (round(input_kw_each, 1), "kW", "chiller input reaching the condenser at design "
                           "(compressor power; generator heat + solution pump for absorption)")},
              "Energy balance; ASHRAE HVAC Systems and Equipment 2020, Ch. 40", sample_data=True),
        Trace("tower.flow_ls", "Condenser water flow per cell", round(flow * 1000, 2), "L/s",
              "Q_cw = Q_rej / (rho cp range)",
              {"Q_rej": (round(q_rej, 1), "kW", "heat rejection"), "rho": (round(rho, 1), "kg/m3", "density"),
               "cp": (round(cp, 1), "J/kg.K", "specific heat"), "range": (round(rng, 2), "K", "CWR - CWS")},
              "Energy balance"),
        Trace("tower.approach_k", "Tower approach", round(approach, 2), "K", "approach = CWS - WB",
              {"CWS": (cws, "degC", "condenser water supply"), "WB": (wb, "degC", "design wet-bulb")},
              "ASHRAE HVAC Systems and Equipment 2020, Ch. 40; design WB from project location"),
        Trace("tower.fan_kw", "Tower fan power per cell", round(fan_kw, 2), "kW",
              "P_fan = Q_rej x specific fan power",
              {"Q_rej": (round(q_rej, 1), "kW", "heat rejection"),
               "SFP": (lib["fan_kw_per_kw_rejected"], "kW/kW", "GENERIC_SAMPLE specific fan power")},
              "GENERIC_SAMPLE assumption", sample_data=True),
    ]
    return {"cells": n_total, "duty_cells": n_duty, "q_rej_kw_each": q_rej, "flow_m3s_each": flow,
            "range_k": rng, "approach_k": approach, "fan_kw_each": fan_kw}, traces, warns
