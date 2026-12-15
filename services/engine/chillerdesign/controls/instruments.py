"""Field devices and equipment control interfaces, generated from the plant topology.

One list feeds the control schematic (Phase 4 drawings), the BACnet points list, the controller sizing and the
controls BOQ (Phase 5), so a tag on the drawing is the same tag in the points list and the BOQ.

Each device: ``{"tag", "kind", "service", "at", "desc", "group", "signals": [...]}`` where ``at`` is the topology
component or pipe the device is mounted on and each signal is ``{"name", "type", "units", "desc", "network"}``.
``type`` is the BACnet-style I/O class: AI, AO, BI, BO (hardwired) or AV/BV/MV values read over the network when
``network`` is true (e.g. a chiller's own controller exposed through a BACnet gateway).
"""
from __future__ import annotations

KIND_LABELS = {
    "TT": "Temperature transmitter (immersion, 10k NTC or 4-20 mA)",
    "MT": "Humidity transmitter",
    "FT": "Flow meter (electromagnetic, 4-20 mA)",
    "DPT": "Differential pressure transmitter (wet/wet)",
    "PT": "Pressure transmitter",
    "FS": "Flow switch (paddle or thermal dispersion)",
    "CV": "Modulating control valve with actuator",
    "MV": "Two-position motorised isolation valve with end switch",
    "VFD": "Variable-frequency drive",
    "MS": "Motor starter / contactor with status",
    "CH": "Chiller controller (BACnet interface)",
    "FQ": "Water meter with pulse output",
    "AT": "Conductivity analyser (water treatment)",
    "VS": "Vibration switch",
}


def _sig(name, typ, units="", desc="", network=False):
    return {"name": name, "type": typ, "units": units, "desc": desc, "network": network}


def _dev(tag, kind, service, at, desc, group, signals):
    return {"tag": tag, "kind": kind, "service": service, "at": at, "desc": desc, "group": group, "signals": signals}


def build(plant: dict, topology: dict, n_duty: int, n_total: int) -> list[dict]:
    comps = {c["id"]: c for c in topology["components"]}
    pipes = {p["id"]: p for p in topology["pipes"]}
    water = plant["cooling"] == "water"
    ps = plant["topology"] == "primary_secondary"
    absorption = plant.get("chiller_type") == "absorption"
    out: list[dict] = []

    # ---- Chillers -------------------------------------------------------------------------------
    for i in range(1, n_total + 1):
        cid = f"CH-{i}"
        sigs = [
            _sig("Enable", "BO", "", "Run enable from the plant controller"),
            _sig("Status", "BI", "", "Running status (hardwired)"),
            _sig("Alarm", "BI", "", "Common alarm (hardwired)"),
            _sig("CHWS setpoint", "AV", "degC", "Leaving chilled-water setpoint", True),
            _sig("CHW leaving temperature", "AV", "degC", "", True),
            _sig("CHW entering temperature", "AV", "degC", "", True),
            _sig("Percent load", "AV", "%", "Capacity or current limit feedback", True),
            _sig("Demand limit", "AV", "%", "Demand limit command", True),
            _sig("Input power", "AV", "kW", "", True),
            _sig("Run hours", "AV", "h", "", True),
            _sig("Alarm code", "MV", "", "Active fault code", True),
        ]
        if water:
            sigs.insert(6, _sig("CW leaving temperature", "AV", "degC", "", True))
        if absorption:
            sigs.append(_sig("Heat source valve", "AV", "%", "Generator heat input valve position", True))
        out.append(_dev(f"{cid}-CTL", "CH", "chw", cid, f"{cid} controller, BACnet MS/TP or IP gateway", cid, sigs))
        out.append(_dev(f"FS-{i}01", "FS", "chw", f"P-CH{i}-EO", f"{cid} evaporator flow proof", cid,
                        [_sig("Evaporator flow", "BI")]))
        if water:
            out.append(_dev(f"FS-{i}02", "FS", "cw", f"P-CH{i}-CO", f"{cid} condenser flow proof", cid,
                            [_sig("Condenser flow", "BI")]))
        if not ps:  # headered CHW pumps: each chiller needs its own isolation valve to stage
            out.append(_dev(f"MV-{i}01", "MV", "chw", f"P-CH{i}-EI", f"{cid} CHW isolation valve", cid,
                            [_sig("Open command", "BO"), _sig("Open end switch", "BI")]))
        if water:
            out.append(_dev(f"MV-{i}02", "MV", "cw", f"P-CH{i}-CI", f"{cid} CW isolation valve", cid,
                            [_sig("Open command", "BO"), _sig("Open end switch", "BI")]))

    # ---- Pumps ----------------------------------------------------------------------------------
    for c in topology["components"]:
        if c["type"] != "pump":
            continue
        variable = c["role"] in ("primary_variable", "secondary_variable")
        tag = c["tag"]
        service = "cw" if c["role"] == "condenser" else "chw"
        if variable:
            out.append(_dev(f"{tag}-VFD", "VFD", service, tag, f"{tag} variable-frequency drive", tag, [
                _sig("Start/stop", "BO"), _sig("Status", "BI", "", "VFD run feedback"),
                _sig("Fault", "BI"), _sig("Speed command", "AO", "%"), _sig("Speed feedback", "AI", "%"),
                _sig("Power", "AV", "kW", "From the drive over BACnet", True),
                _sig("Energy", "AV", "kWh", "", True),
            ]))
        else:
            out.append(_dev(f"{tag}-MS", "MS", service, tag, f"{tag} starter (constant speed)", tag, [
                _sig("Start/stop", "BO"), _sig("Status", "BI", "", "Current switch"), _sig("Fault", "BI", "", "Overload trip"),
            ]))

    # ---- Cooling towers -------------------------------------------------------------------------
    if water:
        for i in range(1, n_total + 1):
            out.append(_dev(f"CT-{i}-VFD", "VFD", "cw", "CT", f"Tower cell {i} fan drive", f"CT-{i}", [
                _sig("Start/stop", "BO"), _sig("Status", "BI"), _sig("Fault", "BI"),
                _sig("Speed command", "AO", "%"), _sig("Speed feedback", "AI", "%"),
                _sig("Power", "AV", "kW", "", True)]))
            out.append(_dev(f"VS-{i}", "VS", "cw", "CT", f"Tower cell {i} fan vibration switch", f"CT-{i}",
                            [_sig("Vibration trip", "BI")]))
            out.append(_dev(f"MV-{i}03", "MV", "cw", f"P-CT{i}-I", f"Tower cell {i} inlet isolation valve", f"CT-{i}",
                            [_sig("Open command", "BO"), _sig("Open end switch", "BI")]))
        out += [
            _dev("TT-201", "TT", "cws", "HDR-CWS", "Condenser water supply temperature (to chillers)", "CW",
                 [_sig("Temperature", "AI", "degC")]),
            _dev("TT-202", "TT", "cwr", "HDR-CWR", "Condenser water return temperature (to towers)", "CW",
                 [_sig("Temperature", "AI", "degC")]),
            _dev("CV-TBYP", "CV", "cws", "P-CWS-MAIN", "Tower bypass valve (minimum condenser water temperature)", "CW",
                 [_sig("Position command", "AO", "%"), _sig("Position feedback", "AI", "%")]),
            _dev("FQ-201", "FQ", "cws", "CT", "Tower make-up water meter", "CW", [_sig("Make-up volume", "AI", "m3", "Pulse count")]),
            _dev("AT-201", "AT", "cws", "CT", "Condenser water conductivity (blowdown control)", "CW",
                 [_sig("Conductivity", "AI", "uS/cm"), _sig("Blowdown valve", "BO")]),
        ]

    # ---- Chilled-water plant and distribution --------------------------------------------------
    sup_hdr = "HDR-SD" if ps else "HDR-CHWS"
    out += [
        _dev("TT-101", "TT", "chws", sup_hdr, "Chilled-water supply temperature (plant leaving)", "CHW",
             [_sig("Temperature", "AI", "degC")]),
        _dev("TT-102", "TT", "chwr", "P-CHWR-MAIN", "Chilled-water return temperature (plant entering)", "CHW",
             [_sig("Temperature", "AI", "degC")]),
        _dev("FT-101", "FT", "chws", "P-CHWS-MAIN", "Chilled-water flow (load flow, for plant tons and delta-T)", "CHW",
             [_sig("Flow", "AI", "L/s")]),
    ]
    if ps:
        out += [
            _dev("TT-103", "TT", "chws", "HDR-PSUP", "Primary supply temperature", "CHW", [_sig("Temperature", "AI", "degC")]),
            _dev("TT-104", "TT", "bypass", "P-DEC", "Decoupler temperature (flow direction)", "CHW",
                 [_sig("Temperature", "AI", "degC")]),
            _dev("FT-102", "FT", "bypass", "P-DEC", "Decoupler flow (bidirectional)", "CHW", [_sig("Flow", "AI", "L/s")]),
        ]
    elif "BYP" in comps:
        out += [
            _dev("FT-102", "FT", "chwr", "P-CH1-EI" if "P-CH1-EI" in pipes else "HDR-PD",
                 "Primary (chiller) flow for minimum-flow bypass control", "CHW", [_sig("Flow", "AI", "L/s")]),
            _dev("CV-BYP", "CV", "bypass", "BYP", "Minimum-flow bypass valve", "CHW",
                 [_sig("Position command", "AO", "%"), _sig("Position feedback", "AI", "%")]),
        ]
    ahus = [c for c in topology["components"] if c["type"] == "ahu"]
    if ahus and plant["topology"] != "constant_primary":
        last = ahus[-1]
        out.append(_dev("DPT-101", "DPT", "chws", last["id"], f"Loop differential pressure across {last['id']} (index)",
                        "CHW", [_sig("Differential pressure", "AI", "kPa")]))
    for a in ahus:
        out.append(_dev(a["valve_tag"], "CV", "chwr", a["id"], f"{a['id']} coil {'three' if a.get('valve') == '3way' else 'two'}-way valve",
                        a["id"], [_sig("Position command", "AO", "%", "From the AHU controller (status mapped to the plant)"),
                                  _sig("Position feedback", "AI", "%", "Used for CHW supply temperature reset requests")]))
    out += [
        _dev("PT-101", "PT", "chwr", "HDR-PS" if not ps else "HDR-PR", "System fill pressure (expansion tank)", "CHW",
             [_sig("Pressure", "AI", "kPa")]),
        _dev("TT-001", "TT", "", "OA", "Outdoor air temperature", "Plant", [_sig("Temperature", "AI", "degC")]),
        _dev("MT-001", "MT", "", "OA", "Outdoor air humidity (wet-bulb for tower reset)", "Plant", [_sig("Humidity", "AI", "%RH")]),
    ]
    return out


def summary(devices: list[dict]) -> dict:
    hw = {"AI": 0, "AO": 0, "BI": 0, "BO": 0}
    net = 0
    for d in devices:
        for s in d["signals"]:
            if s["network"]:
                net += 1
            else:
                hw[s["type"]] += 1
    return {"hardwired": hw, "network": net, "devices": len(devices), "total": sum(hw.values()) + net}
