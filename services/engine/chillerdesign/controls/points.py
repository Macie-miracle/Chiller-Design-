"""BACnet points list, alarms and controller sizing, generated from the field-device list.

Every point comes from a device signal in ``instruments.build`` (the same tags as the control schematic), plus
the plant controller's own software points (setpoints, calculated values, requests). Hardwired points are
counted against controller I/O; points read from chiller controllers and drives over BACnet are integration
points and need no I/O.

Naming: ``<group>.<tag>.<point>`` with spaces removed, e.g. ``CH-1.CH-1-CTL.CHWLeavingTemperature``; the short
description is kept separately.
"""
from __future__ import annotations

import math

OBJ = {"AI": "analog-input", "AO": "analog-output", "BI": "binary-input", "BO": "binary-output",
       "AV": "analog-value", "BV": "binary-value", "MV": "multi-state-value"}

# Generic controller family (GENERIC_SAMPLE): one plant controller with on-board I/O plus expansion modules.
# Universal inputs (UI) take AI or BI. Replace with the selected BMS brand's product data.
CONTROLLER = {"name": "Plant controller (BACnet/IP, B-BC)", "UI": 16, "AO": 8, "BO": 8, "max_modules": 16,
              "max_integration_objects": 1000, "source": "GENERIC_SAMPLE"}
MODULE = {"name": "I/O expansion module", "UI": 16, "AO": 8, "BO": 8, "source": "GENERIC_SAMPLE"}
SPARE = 0.20  # spare I/O capacity on top of the points list (design practice)

_TREND = {"AI": "15 min + COV", "AO": "15 min + COV", "AV": "15 min", "BI": "COV", "BO": "COV", "BV": "COV", "MV": "COV"}


def _key(s: str) -> str:
    return "".join(w[:1].upper() + w[1:] for w in s.replace("/", " ").replace("-", " ").split())


def software_points(plant: dict, ctl: dict, n_total: int) -> list[dict]:
    """Points the plant controller holds itself (no field device)."""
    water = plant["cooling"] == "water"
    ps = plant["topology"] == "primary_secondary"
    sp = [("Plant enable", "BV", "", "Operator / schedule plant enable"),
          ("Plant mode", "MV", "", "Off / Normal / Failure / Manual"),
          ("CHWS setpoint (active)", "AV", "degC", "Result of the CHW supply temperature reset"),
          ("Plant reset requests", "AV", "", "Trim-and-respond requests from the AHUs"),
          ("Chiller stage", "AV", "", "Number of chillers commanded on"),
          ("Lead chiller", "MV", "", "Lead/lag order by run hours"),
          ("Plant load", "AV", "kW", "Calculated from FT-101, TT-101, TT-102"),
          ("Plant power", "AV", "kW", "Sum of chillers, pumps and fans"),
          ("Plant efficiency", "AV", "kW/TR", "Plant power / plant load"),
          ("CHW delta-T", "AV", "K", "TT-102 - TT-101")]
    if plant["topology"] != "constant_primary":
        sp.append(("DP setpoint (active)", "AV", "kPa", "Result of the plant reset"))
    if ps:
        sp.append(("Decoupler flow direction", "BV", "", "Deficit flow (return mixing into supply)"))
    if water:
        sp += [("CWS setpoint (active)", "AV", "degC", "Tower leaving-water setpoint"),
               ("Tower cells enabled", "AV", "", "Cells in service")]
    return [{"group": "Plant", "tag": "BMS-1", "name": n, "type": t, "units": u, "desc": d, "network": False,
             "software": True} for n, t, u, d in sp]


def build(devices: list[dict], plant: dict, ctl: dict, n_total: int, bms: str = "generic_bacnet") -> dict:
    pts = []
    for d in devices:
        for s in d["signals"]:
            pts.append({"group": d["group"], "tag": d["tag"], "kind": d["kind"], "name": s["name"], "type": s["type"],
                        "units": s["units"], "desc": s["desc"] or d["desc"], "network": s["network"], "software": False,
                        "device": d["desc"]})
    pts += software_points(plant, ctl, n_total)
    inst = {t: 0 for t in OBJ}
    for p in pts:
        inst[p["type"]] += 1
        p["object"] = f"{OBJ[p['type']]},{inst[p['type']]}"
        p["object_type"] = OBJ[p["type"]]
        p["instance"] = inst[p["type"]]
        p["point"] = f"{p['group']}.{p['tag']}.{_key(p['name'])}"
        p["io"] = "integration" if p["network"] else ("software" if p["software"] else "hardwired")
        p["trend"] = _TREND[p["type"]]
    alarms = build_alarms(devices, plant, ctl)
    by = {"AI": 0, "AO": 0, "BI": 0, "BO": 0}
    for p in pts:
        if p["io"] == "hardwired":
            by[p["type"]] += 1
    integ = sum(1 for p in pts if p["io"] == "integration")
    soft = sum(1 for p in pts if p["io"] == "software")
    sizing = size_controllers(by, integ)
    return {"points": pts, "alarms": alarms, "summary": {"hardwired": by, "hardwired_total": sum(by.values()),
                                                           "integration": integ, "software": soft, "total": len(pts),
                                                           "devices": len(devices), "bms": bms},
            "controllers": sizing}


def size_controllers(io: dict, integration: int) -> dict:
    """Controllers and expansion modules for the hardwired I/O plus SPARE, never below one controller."""
    need = {"UI": math.ceil((io["AI"] + io["BI"]) * (1 + SPARE)), "AO": math.ceil(io["AO"] * (1 + SPARE)),
            "BO": math.ceil(io["BO"] * (1 + SPARE))}
    ctrls = 1
    while True:
        mods = max(math.ceil(max(need[k] - CONTROLLER[k] * ctrls, 0) / MODULE[k]) for k in need)
        if mods <= ctrls * CONTROLLER["max_modules"] and integration <= ctrls * CONTROLLER["max_integration_objects"]:
            break
        ctrls += 1
    mods_total = mods
    cap = {k: CONTROLLER[k] * ctrls + MODULE[k] * mods_total for k in need}
    return {"controller": CONTROLLER, "module": MODULE, "spare_pct": SPARE * 100, "required": need,
            "controllers": ctrls, "modules": mods_total, "capacity": cap,
            "spare_after": {k: cap[k] - (need[k] / (1 + SPARE)) for k in need},
            "basis": f"Hardwired I/O + {SPARE * 100:.0f} % spare; universal inputs take AI and BI; "
                     f"controller {CONTROLLER['UI']} UI / {CONTROLLER['AO']} AO / {CONTROLLER['BO']} BO, module "
                     f"{MODULE['UI']} UI / {MODULE['AO']} AO / {MODULE['BO']} BO (GENERIC_SAMPLE)."}


def build_alarms(devices: list[dict], plant: dict, ctl: dict) -> list[dict]:
    """Alarm list: what is monitored, the condition, its priority (1 = critical) and the response."""
    al = []

    def add(tag, cond, pri, delay_s, action):
        al.append({"tag": tag, "condition": cond, "priority": pri, "delay_s": delay_s, "action": action})

    chws = ctl.get("chws_setpoint_c") or plant["chws_c"]
    for d in devices:
        k, t = d["kind"], d["tag"]
        if k == "CH":
            ch = d["at"]
            add(t, f"{ch} common alarm (BI) or fault code", 1, 0, f"Lock out {ch}; start the next available chiller")
            add(t, f"{ch} commanded on but not running", 2, 300, f"Lock out {ch}; start the next available chiller")
        elif k == "FS":
            add(t, f"No flow proven with {d['at'].split('-')[1].replace('CH', 'CH-')} enabled", 1, 30,
                "Stop the chiller (it also trips on its own safety)")
        elif k in ("VFD", "MS"):
            add(t, f"{d['group']} fault or status/command mismatch", 2, 30, "Start the standby unit; lock out the failed one")
        elif k == "MV":
            add(t, f"{t} end switch does not match the command", 3, 120, "Alarm only; staging continues")
        elif k == "VS":
            add(t, "Fan vibration trip", 2, 0, "Stop the fan; tower cell continues on natural draft")
    add("TT-101", f"CHW supply above {chws + 1.5:.1f} degC (setpoint + 1.5 K)", 2, 900, "Stage up if not at maximum")
    add("TT-101/TT-102", "CHW delta-T below 60 % of design for 30 min at > 50 % load", 3, 1800,
        "Report low delta-T (check coil valves and bypass)")
    if any(d["tag"] == "CV-BYP" for d in devices):
        add("FT-102", "Chiller flow below minimum with the bypass fully open", 1, 60, "Stop chillers in sequence")
    if any(d["tag"] == "FT-102" and d["at"] == "P-DEC" for d in devices):
        add("FT-102", "Decoupler deficit flow for 10 min", 2, 600, "Stage up a chiller and primary pump")
    if plant["cooling"] == "water":
        add("TT-201", f"Condenser water to chillers below {float(ctl.get('min_ecwt_c') or 15.5):.1f} degC", 2, 300,
            "Tower bypass to 100 %, fans off")
        add("AT-201", "Conductivity above the blowdown setpoint for 60 min", 3, 3600, "Check blowdown valve and treatment")
    add("PT-101", "System fill pressure below 80 % of the static fill pressure", 2, 60, "Check make-up and leaks")
    for t in ("TT-001", "MT-001", "TT-101", "TT-102", "FT-101"):
        add(t, "Sensor out of range (open or short circuit)", 2, 60, "Use the default value in the sequence; alarm")
    return al


def boq_items(result: dict, devices: list[dict], n_total: int) -> list[tuple[str, str, str, float, str]]:
    """Controls BOQ lines: (rate key, description, unit, quantity, basis)."""
    from collections import Counter

    c = Counter(d["kind"] for d in devices)
    sz = result["controllers"]
    s = result["summary"]
    hw = s["hardwired_total"]
    lines = [
        ("bms_controller_each", f"{CONTROLLER['name']} with {CONTROLLER['UI']} UI / {CONTROLLER['AO']} AO / "
         f"{CONTROLLER['BO']} BO", "no", sz["controllers"], sz["basis"]),
        ("bms_io_module_each", f"{MODULE['name']} ({MODULE['UI']} UI / {MODULE['AO']} AO / {MODULE['BO']} BO)", "no",
         sz["modules"], f"from {hw} hardwired points + {sz['spare_pct']:.0f} % spare"),
        ("control_panel_lot", "Plant control panel with power supply, terminals and network switch", "no",
         sz["controllers"], "one per plant controller"),
    ]
    sensors = [("TT", "sensor_temperature_each", "Immersion temperature sensor with well"),
               ("MT", "sensor_humidity_each", "Outdoor humidity sensor with shield"),
               ("FT", "flow_meter_each", "Electromagnetic flow meter"),
               ("DPT", "dp_transmitter_each", "Differential pressure transmitter, wet/wet, with valve manifold"),
               ("PT", "pressure_transmitter_each", "Pressure transmitter"),
               ("FS", "flow_switch_each", "Flow switch"),
               ("MV", "valve_actuator_each", "Two-position valve actuator with end switch (on the isolation valve)"),
               ("FQ", "water_meter_each", "Make-up water meter with pulse output"),
               ("AT", "conductivity_controller_each", "Conductivity controller with probe and blowdown valve"),
               ("VS", "vibration_switch_each", "Fan vibration switch")]
    for kind, key, desc in sensors:
        if c.get(kind):
            lines.append((key, desc, "no", c[kind], f"{kind} devices on the control schematic"))
    lines.append(("bacnet_interface_each", "Chiller BACnet interface (MS/TP or IP card / gateway)", "no", n_total,
                  "one per chiller"))
    lines.append(("control_wiring_per_point", "Control wiring and containment", "point", hw, "per hardwired point"))
    lines.append(("controls_engineering_per_point", "Engineering, graphics, programming and commissioning", "point",
                  s["total"], "per point incl. integration and software points"))
    return lines
