"""Sequences of operation, generated for this plant from its configuration, devices and Controls-tab values.

The structure follows the chilled-water plant sequences of ASHRAE Guideline 36-2021 (plant enable, staging with
efficiency and failure conditions, start/stop order, trim-and-respond plant reset of DP then CHW supply
temperature, minimum-flow bypass, condenser water and tower control, alarms). Text is written for this project and
paraphrased, not copied from the Guideline; every number is a project value with the model path it comes from, so
editing a value in the Controls tab rewrites the sequence. Check the final sequences against the published
Guideline and the equipment manufacturers' requirements.
"""
from __future__ import annotations


def _p(name, value, unit, path, note=""):
    return {"name": name, "value": value, "unit": unit, "path": path, "note": note}


def build(model: dict, data: dict, devices: list[dict]) -> list[dict]:
    from ..sim.hydraulic import dp_setpoint

    plant, ctl = model["plant"], model["controls"]
    tags = {d["tag"] for d in devices}
    ch = data["chillers"]
    nd, nt = int(ch["n_duty"]), int(ch["n_total"])
    water = plant["cooling"] == "water"
    topo = plant["topology"]
    ps, vp, cp = topo == "primary_secondary", topo == "variable_primary", topo == "constant_primary"
    chws = ctl.get("chws_setpoint_c") if ctl.get("chws_setpoint_c") is not None else plant["chws_c"]
    reset_k = float(ctl.get("chws_reset_k") or 0.0)
    min_flow_pct = (ch.get("model") or {}).get("min_evap_flow_pct", 40)
    q_each = data["flows"]["chw_each"] * 1000
    out: list[dict] = []

    def sec(sid, title, steps, params=()):
        out.append({"id": sid, "title": title, "steps": steps, "params": list(params)})

    # 1 General
    sec("general", "General", [
        f"The plant has {nd} duty and {nt - nd} standby {'water' if water else 'air'}-cooled chillers "
        f"({ch.get('capacity_each_kw', 0):,.0f} kW each), {topo.replace('_', ' ')} pumping"
        + (" and one cooling tower cell per chiller." if water else "."),
        "All setpoints, delays and limits below are adjustable from the plant controller (BMS-1) graphics.",
        "Chillers run their own safeties and capacity control; the plant controller enables them, sets the "
        "leaving-water setpoint and demand limit over BACnet, and stages them.",
        "Lead/lag order rotates weekly by run hours; a chiller in alarm or out of service is skipped. Standby "
        + ("chillers may share normal duty." if ctl.get("use_standby") else "chillers run only when a duty chiller fails."),
    ])

    # 2 Plant enable
    sec("enable", "Plant enable and disable", [
        "Enable the plant when the operator enable (Plant enable) is on and the AHUs send at least 1 chilled-water "
        "request for 10 min, or by time schedule.",
        "Disable the plant when there are no requests for 15 min. The last chiller runs its minimum run time before it stops.",
        "On enable, start the lead chiller group in the start-up order below.",
    ])

    # 3 Start/stop of a chiller group
    steps = []
    if water:
        steps += [f"Open the chiller's condenser isolation valve (MV-n02) and the matching tower cell inlet valve (MV-n03).",
                  "Start the lead condenser water pump (CWP) and prove flow on the condenser flow switch (FS-n02) within 60 s."]
    if not ps:
        steps.append("Open the chiller's chilled-water isolation valve (MV-n01) and prove it open by its end switch.")
    if vp:
        steps.append("Start a chilled-water pump (pumps are headered: the number of pumps running follows the number of "
                     "chillers) and prove flow on the evaporator flow switch (FS-n01).")
    elif ps:
        steps.append("Start the chiller's primary pump (PCHWP-n) and prove flow on the evaporator flow switch (FS-n01). "
                     "Secondary pumps run whenever the plant is enabled.")
    else:
        steps.append("Start a constant-speed chilled-water pump and prove flow on the evaporator flow switch (FS-n01).")
    steps += [f"After the start delay, enable the chiller with the active CHW supply setpoint; it loads at no more than "
              f"{ctl.get('chiller_ramp_pct_per_min', 10):g} % per minute (demand limit ramp).",
              "Stop in reverse order: disable the chiller, keep its pumps and valves open for 3 min (pump-down), then "
              "stop the pumps and close the valves."]
    sec("startstop", "Starting and stopping a chiller", steps, [
        _p("Chiller start delay", ctl.get("chiller_start_delay_s"), "s", "controls.chiller_start_delay_s"),
        _p("Capacity ramp limit", ctl.get("chiller_ramp_pct_per_min"), "%/min", "controls.chiller_ramp_pct_per_min"),
        _p("Minimum run time", ctl.get("min_run_s"), "s", "controls.min_run_s"),
        _p("Minimum off time", ctl.get("min_off_s"), "s", "controls.min_off_s"),
    ])

    # 4 Staging
    up, dn = float(ctl["stage_up_plr"]), float(ctl["stage_down_plr"])
    sec("staging", "Chiller staging", [
        f"Stage up (start the next chiller) when the running chillers' average load exceeds {up * 100:.0f} % for "
        f"{ctl['stage_up_delay_s']:g} s, or the CHW supply temperature (TT-101) stays 1 K above the active setpoint for "
        f"{ctl['stage_up_delay_s']:g} s" + (", or the decoupler shows deficit flow (FT-102 / TT-104) for 10 min." if ps else "."),
        f"Stage down when the average load would stay below {dn * 100:.0f} % with one chiller fewer for "
        f"{ctl['stage_down_delay_s']:g} s.",
        "Average load is the plant load (FT-101 with TT-101 and TT-102) divided by the capacity of the running chillers, "
        "confirmed by the chillers' own percent-load values over BACnet.",
        "Failure staging: a chiller that alarms or fails to prove running is locked out and the next available chiller "
        "starts at once, without the staging delay.",
        "Respect each chiller's minimum run and off times before stopping or restarting it.",
    ], [
        _p("Stage up above", round(up * 100, 1), "% load", "controls.stage_up_plr"),
        _p("Stage down below", round(dn * 100, 1), "% load", "controls.stage_down_plr"),
        _p("Stage-up delay", ctl["stage_up_delay_s"], "s", "controls.stage_up_delay_s"),
        _p("Stage-down delay", ctl["stage_down_delay_s"], "s", "controls.stage_down_delay_s"),
    ])

    # 5 Plant reset (trim and respond)
    dp_kpa = dp_setpoint(model, data) / 1000 if not cp else None
    dp_min = (dp_kpa or 0) * float(ctl.get("dp_reset_min_frac") or 0.5)
    steps = ["Each AHU sends chilled-water reset requests from its coil valve position (CV-AHU-n feedback): 1 request "
             "above 95 % open for 2 min, cleared below 85 % open.",
             "Trim and respond every 5 min: with fewer than 2 requests the plant reset variable trims down 2 %; each "
             "request above 2 responds up by 3 % (maximum 7 % per step).",
             ]
    params = [_p("CHWS setpoint at full demand", chws, "degC", "controls.chws_setpoint_c", "blank uses design CHWS")]
    if not cp:
        steps.append(f"The plant reset variable first raises the loop DP setpoint from {dp_min:.0f} to {dp_kpa:.0f} kPa "
                     f"(0 to 50 %), then lowers the CHW supply setpoint from {chws + reset_k:.1f} to {chws:.1f} degC "
                     f"(50 to 100 %). At low demand both sit at their energy-saving ends.")
        params += [_p("Loop DP setpoint at full demand", round(dp_kpa, 1), "kPa", "controls.dp_setpoint_kpa",
                      "blank uses index coil + valve + branch drop"),
                   _p("Minimum DP setpoint", round(dp_min, 1), "kPa", "controls.dp_reset_min_frac",
                      "fraction of the full-demand DP"),
                   _p("CHWS reset range", reset_k, "K", "controls.chws_reset_k")]
    else:
        steps.append(f"The reset variable lowers the CHW supply setpoint from {chws + reset_k:.1f} to {chws:.1f} degC.")
        params.append(_p("CHWS reset range", reset_k, "K", "controls.chws_reset_k"))
    steps.append("On loss of the AHU requests (network failure) the setpoints go to their full-demand values.")
    sec("reset", "Plant reset: loop DP and CHW supply temperature", steps, params)

    # 6 Pumps
    if vp:
        sec("pumps", "Chilled-water pumps (variable primary)", [
            "Pump speed modulates together (all running pumps at the same speed) to hold the active DP setpoint at DPT-101 "
            "across the index AHU.",
            f"Pumps run between {ctl['pump_min_speed'] * 100:.0f} % and 100 % speed. On a pump fault (VFD fault or "
            "status mismatch) the standby pump starts.",
        ], [_p("Pump minimum speed", round(ctl["pump_min_speed"] * 100, 1), "%", "controls.pump_min_speed")])
        if "CV-BYP" in tags:
            mf = min_flow_pct / 100 * q_each
            sec("bypass", "Minimum-flow bypass (CV-BYP)", [
                f"The bypass valve modulates to keep the flow through each running chiller (FT-102) at or above "
                f"{mf:.1f} L/s ({min_flow_pct:g} % of its design flow of {q_each:.1f} L/s), multiplied by the number of "
                "running chillers.",
                "The valve is closed whenever chiller flow is above the minimum plus 10 %, and fully open when the plant is "
                "off and the pumps are running for maintenance.",
            ], [_p("Chiller minimum flow", round(mf, 1), "L/s per chiller", "catalogue min_evap_flow_pct",
                   "from the selected chiller data")])
    elif ps:
        sec("pumps", "Primary and secondary pumps", [
            "Each primary pump runs with its chiller at constant speed.",
            "Secondary pumps modulate together to hold the active DP setpoint at DPT-101; stage a second pump on when "
            "speed exceeds 90 % for 5 min and off when the remaining pumps could run below 60 %.",
            f"Minimum speed {ctl['pump_min_speed'] * 100:.0f} %. On a pump fault the standby pump starts.",
            "The decoupler (FT-102, TT-104) should carry a small supply surplus; persistent return-to-supply flow "
            "(deficit) stages up a chiller.",
        ], [_p("Pump minimum speed", round(ctl["pump_min_speed"] * 100, 1), "%", "controls.pump_min_speed")])
    else:
        sec("pumps", "Chilled-water pumps (constant primary)", [
            "Pumps run at constant speed with their chillers; AHU coils have three-way valves, so the plant flow stays "
            "constant and the CHW return temperature (TT-102) indicates the load.",
            "On a pump fault the standby pump starts.",
        ])

    # 7 Condenser water and towers
    if water:
        cws = ctl.get("cws_setpoint_c") if ctl.get("cws_setpoint_c") is not None else plant["cws_c"]
        sec("cw", "Condenser water and cooling towers", [
            "Condenser pumps run at constant speed, one per running chiller; the matching tower cell is enabled with "
            "its inlet valve open.",
            f"Tower fans of the enabled cells modulate together (CT-n-VFD) to hold the condenser water supply (TT-201) "
            f"at {cws:.1f} degC, between {ctl['tower_fan_min_speed'] * 100:.0f} % and 100 % speed; below minimum "
            "speed the fans cycle off.",
            f"The tower bypass valve (CV-TBYP) opens to keep the water entering the chillers at or above "
            f"{float(ctl['min_ecwt_c']):.1f} degC, and is closed otherwise.",
            "Blowdown opens on high conductivity (AT-201); make-up is metered (FQ-201).",
            "A fan vibration trip (VS-n) stops that fan; the cell continues on natural draft.",
        ], [_p("Condenser water setpoint", cws, "degC", "controls.cws_setpoint_c", "blank uses design CWS"),
            _p("Minimum condenser water to chillers", ctl["min_ecwt_c"], "degC", "controls.min_ecwt_c"),
            _p("Tower fan minimum speed", round(ctl["tower_fan_min_speed"] * 100, 1), "%", "controls.tower_fan_min_speed")])
    else:
        sec("cw", "Heat rejection", ["Air-cooled chillers control their condenser fans on board (head pressure "
                                     "control); the plant controller only monitors them over BACnet."])

    # 8 Alarms and failures
    sec("alarms", "Alarms and sensor failure", [
        "See the alarm list for each condition, priority, delay and response.",
        "On a failed temperature, flow or DP sensor the controller uses a default value (design setpoint or last good "
        "value), raises an alarm and continues; the plant never stops on a sensor fault alone.",
        "On loss of communication with a chiller, keep it running at its last setpoint if it is running, and stage up "
        "the next chiller if the load requires it.",
    ])
    return out


def as_html(model: dict, sequences: list[dict], points: dict) -> str:
    """Controls document: sequences, points list, alarms and controller sizing (print to PDF or open in Word)."""
    from ..calcnotes import CSS, e, table

    name = model["meta"]["name"]
    h = [f"<h1>{e(name)}: controls</h1>",
         "<div class='muted'>Sequences of operation, BACnet points list, alarms and controller sizing generated by "
         "ChillerDesign from the project model. Structure follows the chilled-water plant sequences of ASHRAE "
         "Guideline 36-2021, paraphrased for this project; check against the published Guideline and the equipment "
         "manufacturers' requirements. Controller and module I/O are GENERIC_SAMPLE values.</div>",
         "<h2>1. Sequences of operation</h2>"]
    for i, s in enumerate(sequences, start=1):
        h.append(f"<h3>1.{i} {e(s['title'])}</h3><ol>" + "".join(f"<li>{e(x)}</li>" for x in s["steps"]) + "</ol>")
        if s["params"]:
            h.append(table(["Parameter", "Value", "Unit", "Model path", "Note"],
                           [[p["name"], p["value"], p["unit"], p["path"], p["note"]] for p in s["params"]], {1}))
    sm = points["summary"]
    h.append("<h2>2. Points list</h2>")
    h.append(f"<p>{sm['total']} points: {sm['hardwired_total']} hardwired (AI {sm['hardwired']['AI']}, AO "
             f"{sm['hardwired']['AO']}, BI {sm['hardwired']['BI']}, BO {sm['hardwired']['BO']}), {sm['integration']} "
             f"integrated over BACnet, {sm['software']} software points.</p>")
    h.append(table(["Point", "Description", "Type", "BACnet object", "Units", "I/O", "Trend"],
                   [[p["point"], p["desc"] or p["name"], p["type"], p["object"], p["units"], p["io"], p["trend"]]
                    for p in points["points"]]))
    h.append("<h2>3. Alarms</h2>")
    h.append(table(["Device", "Condition", "Priority", "Delay s", "Response"],
                   [[a["tag"], a["condition"], a["priority"], a["delay_s"], a["action"]] for a in points["alarms"]], {2, 3}))
    c = points["controllers"]
    h.append("<h2>4. Controller sizing</h2>")
    h.append(table(["I/O", "Required incl. spare", "Installed capacity", "Spare after points"],
                   [[k, c["required"][k], c["capacity"][k], round(c["spare_after"][k])] for k in ("UI", "AO", "BO")],
                   {1, 2, 3}))
    h.append(f"<p>{c['controllers']} plant controller(s) and {c['modules']} I/O expansion module(s). {e(c['basis'])}</p>")
    return f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{e(name)} controls</title><style>{CSS}</style>" \
           f"</head><body>{''.join(h)}</body></html>"
