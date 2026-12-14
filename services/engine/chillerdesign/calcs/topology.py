"""Generate the plant topology (components and pipes) from the plant configuration.

The schematic, the hydraulic calculation, the fitting counts and the BOQ all
read this one topology, so nothing is entered twice.

Fitting counts per branch are GENERIC_SAMPLE assumptions (editable later per
pipe in the drawings phase, where they will come from the routed layout).
"""
from __future__ import annotations

import math


def _pipe(pid, service, loop, frm, to, flow, length, fittings, index=False, insulated=None, label=""):
    return {
        "id": pid, "service": service, "loop": loop, "from": frm, "to": to,
        "flow_m3s": flow, "length_m": length, "fittings": fittings,
        "on_index": index, "insulated": loop == "chw" if insulated is None else insulated,
        "label": label or pid,
    }


def _mains_elbows(length: float) -> int:
    return max(2, math.ceil(length / 15.0))  # one elbow per 15 m of run (assumption)


def build(plant: dict, piping: dict, q_chw_each: float, q_cw_each: float, n_duty: int, n_total: int,
          min_flow_frac: float, ahus: list[dict] | None = None) -> dict:
    """Return {"components": [...], "pipes": [...], "index": {...}} with flows in m3/s.

    The building side is a set of AHU coil branches on segmented supply/return mains
    (J-Sk / J-Rk junctions), so the hydraulic network solver and the schematic use the same IDs.
    """
    ahus = ahus or [{"id": "AHU-1", "share": 1.0, "branch_m": 15.0}]
    comps: list[dict] = []
    pipes: list[dict] = []
    br = float(piping["branch_m"])
    sp = float(piping["header_spacing_m"])
    run = float(piping["index_run_m"])
    trun = float(piping["tower_run_m"])
    q_chw_tot = q_chw_each * n_duty
    q_cw_tot = q_cw_each * n_duty
    hdr_len = sp * max(n_total, 1)
    water = plant["cooling"] == "water"
    ps = plant["topology"] == "primary_secondary"
    cp_topo = plant["topology"] == "constant_primary"
    absorption = plant.get("chiller_type") == "absorption"

    for i in range(1, n_total + 1):
        standby = i > n_duty
        comps.append({"id": f"CH-{i}", "type": "chiller", "tag": f"CH-{i}", "loop": "chw",
                      "label": f"{'Absorption chiller' if absorption else 'Chiller'} {i}{' (standby)' if standby else ''}",
                      "standby": standby, "cooling": plant["cooling"]})

    # Headers
    def header(hid, label, loop, flow, tees):
        comps.append({"id": hid, "type": "header", "tag": hid, "label": label, "loop": loop})
        pipes.append(_pipe(f"P-{hid}", "header", loop, hid, hid, flow, hdr_len,
                           {"tee_branch": tees}, index=True, label=f"{label} header"))

    if not ps:
        header("HDR-PS", "CHW pump suction", "chw", q_chw_tot, n_total + 1)
        header("HDR-PD", "CHW pump discharge", "chw", q_chw_tot, n_total)
        header("HDR-CHWS", "CHW supply", "chw", q_chw_tot, n_total + 1)
        for i in range(1, n_total + 1):
            comps.append({"id": f"CHWP-{i}", "type": "pump", "tag": f"CHWP-{i}", "loop": "chw",
                          "label": f"CHW pump {i}", "standby": i > n_duty,
                          "role": "primary_constant" if cp_topo else "primary_variable"})
            idx = i == 1
            pipes += [
                _pipe(f"P-CHWP{i}-S", "chwr", "chw", "HDR-PS", f"CHWP-{i}", q_chw_each, br / 2,
                      {"elbow_90": 2, "butterfly_valve": 1, "strainer": 1}, idx),
                _pipe(f"P-CHWP{i}-D", "chwr", "chw", f"CHWP-{i}", "HDR-PD", q_chw_each, br / 2,
                      {"elbow_90": 2, "check_valve": 1, "butterfly_valve": 1}, idx),
                _pipe(f"P-CH{i}-EI", "chwr", "chw", "HDR-PD", f"CH-{i}", q_chw_each, br / 2,
                      {"elbow_90": 2, "butterfly_valve": 1}, idx),
                _pipe(f"P-CH{i}-EO", "chws", "chw", f"CH-{i}", "HDR-CHWS", q_chw_each, br / 2,
                      {"elbow_90": 2, "butterfly_valve": 1}, idx),
            ]
        if not cp_topo:
            comps.append({"id": "BYP", "type": "valve", "tag": "CV-BYP", "label": "Minimum-flow bypass valve", "loop": "chw"})
            q_byp = q_chw_each * min_flow_frac
            pipes += [
                _pipe("P-BYP-1", "bypass", "chw", "HDR-CHWS", "BYP", q_byp, 3, {"elbow_90": 1, "butterfly_valve": 1}),
                _pipe("P-BYP-2", "bypass", "chw", "BYP", "HDR-PS", q_byp, 3, {"elbow_90": 1, "butterfly_valve": 1}),
            ]
        _building(comps, pipes, ahus, q_chw_tot, run, "HDR-CHWS", "HDR-PS", "3way" if cp_topo else "2way")
    else:
        header("HDR-PR", "Primary return", "chw", q_chw_tot, n_total + 1)
        header("HDR-PSUP", "Primary supply", "chw", q_chw_tot, n_total + 1)
        header("HDR-SD", "Secondary discharge", "chw", q_chw_tot, n_total)
        for i in range(1, n_total + 1):
            comps.append({"id": f"PCHWP-{i}", "type": "pump", "tag": f"PCHWP-{i}", "loop": "chw",
                          "label": f"Primary pump {i}", "standby": i > n_duty, "role": "primary_constant"})
            idx = i == 1
            pipes += [
                _pipe(f"P-PCHWP{i}-S", "chwr", "chw", "HDR-PR", f"PCHWP-{i}", q_chw_each, br / 2,
                      {"elbow_90": 2, "butterfly_valve": 1, "strainer": 1}, idx),
                _pipe(f"P-CH{i}-EI", "chwr", "chw", f"PCHWP-{i}", f"CH-{i}", q_chw_each, br / 2,
                      {"elbow_90": 2, "check_valve": 1, "butterfly_valve": 1}, idx),
                _pipe(f"P-CH{i}-EO", "chws", "chw", f"CH-{i}", "HDR-PSUP", q_chw_each, br / 2,
                      {"elbow_90": 2, "butterfly_valve": 1}, idx),
            ]
        for i in range(1, n_total + 1):
            comps.append({"id": f"SCHWP-{i}", "type": "pump", "tag": f"SCHWP-{i}", "loop": "chw",
                          "label": f"Secondary pump {i}", "standby": i > n_duty, "role": "secondary_variable"})
            idx = i == 1
            pipes += [
                _pipe(f"P-SCHWP{i}-S", "chws", "chw", "HDR-PSUP", f"SCHWP-{i}", q_chw_each, br / 2,
                      {"elbow_90": 2, "butterfly_valve": 1, "strainer": 1}, idx),
                _pipe(f"P-SCHWP{i}-D", "chws", "chw", f"SCHWP-{i}", "HDR-SD", q_chw_each, br / 2,
                      {"elbow_90": 2, "check_valve": 1, "butterfly_valve": 1}, idx),
            ]
        comps.append({"id": "DEC", "type": "decoupler", "tag": "DEC", "label": "Decoupler (common pipe)", "loop": "chw"})
        pipes += [
            _pipe("P-DEC", "bypass", "chw", "HDR-PSUP", "HDR-PR", q_chw_each, 4, {"elbow_90": 2}),
        ]
        _building(comps, pipes, ahus, q_chw_tot, run, "HDR-SD", "HDR-PR", "2way")

    if water:
        header("HDR-CWS", "CW supply (to chillers)", "cw", q_cw_tot, n_total + 1)
        header("HDR-CWR", "CW return (to towers)", "cw", q_cw_tot, n_total + 1)
        comps.append({"id": "CT", "type": "tower_bank", "tag": "CT", "label": f"Cooling towers ({n_total} cells)", "loop": "cw",
                      "cells": n_total})
        for i in range(1, n_total + 1):
            comps.append({"id": f"CWP-{i}", "type": "pump", "tag": f"CWP-{i}", "loop": "cw",
                          "label": f"CW pump {i}", "standby": i > n_duty, "role": "condenser"})
            idx = i == 1
            pipes += [
                _pipe(f"P-CWP{i}-S", "cws", "cw", "HDR-CWS", f"CWP-{i}", q_cw_each, br / 2,
                      {"elbow_90": 2, "butterfly_valve": 1, "strainer": 1}, idx),
                _pipe(f"P-CH{i}-CI", "cws", "cw", f"CWP-{i}", f"CH-{i}", q_cw_each, br / 2,
                      {"elbow_90": 2, "check_valve": 1, "butterfly_valve": 1}, idx),
                _pipe(f"P-CH{i}-CO", "cwr", "cw", f"CH-{i}", "HDR-CWR", q_cw_each, br / 2,
                      {"elbow_90": 2, "butterfly_valve": 1}, idx),
                _pipe(f"P-CT{i}-I", "cwr", "cw", "CT", "CT", q_cw_each, 4, {"elbow_90": 2, "butterfly_valve": 1}, idx,
                      label=f"Tower cell {i} inlet"),
                _pipe(f"P-CT{i}-O", "cws", "cw", "CT", "CT", q_cw_each, 4, {"elbow_90": 2, "butterfly_valve": 1}, idx,
                      label=f"Tower cell {i} outlet"),
            ]
        pipes += [
            _pipe("P-CWR-MAIN", "cwr", "cw", "HDR-CWR", "CT", q_cw_tot, trun,
                  {"elbow_90": _mains_elbows(trun), "butterfly_valve": 1}, True, label="CW return main (to towers)"),
            _pipe("P-CWS-MAIN", "cws", "cw", "CT", "HDR-CWS", q_cw_tot, trun,
                  {"elbow_90": _mains_elbows(trun), "butterfly_valve": 1}, True, label="CW supply main (from towers)"),
        ]

    # Apply per-pipe length overrides from the model
    for p in pipes:
        ov = piping.get("length_overrides", {}).get(p["id"])
        if ov:
            p["length_m"] = float(ov)
    return {"components": comps, "pipes": pipes, "index": index_circuits(plant, ahus)}


def _building(comps, pipes, ahus, q_tot, run, supply_from, return_to, valve):
    """AHU coil branches on segmented mains: main to the first take-off, then one segment per AHU."""
    n = len(ahus)
    main_len = run * (0.6 if n > 1 else 1.0)
    seg_len = run * 0.4 / (n - 1) if n > 1 else 0.0
    shares = [float(a.get("share") or 0) for a in ahus]
    tot_share = sum(shares) or 1.0
    shares = [x / tot_share for x in shares]
    pipes += [
        _pipe("P-CHWS-MAIN", "chws", "chw", supply_from, "J-S1", q_tot, main_len,
              {"elbow_90": _mains_elbows(main_len), "butterfly_valve": 1}, True, label="CHW supply main"),
        _pipe("P-CHWR-MAIN", "chwr", "chw", "J-R1", return_to, q_tot, main_len,
              {"elbow_90": _mains_elbows(main_len), "butterfly_valve": 1}, True, label="CHW return main"),
    ]
    for k, a in enumerate(ahus, start=1):
        aid = a["id"]
        q_k = q_tot * shares[k - 1]
        q_down = q_tot * sum(shares[k - 1:])
        comps.append({"id": f"J-S{k}", "type": "junction", "tag": f"J-S{k}", "label": f"Supply take-off {k}", "loop": "chw"})
        comps.append({"id": f"J-R{k}", "type": "junction", "tag": f"J-R{k}", "label": f"Return junction {k}", "loop": "chw"})
        comps.append({"id": aid, "type": "ahu", "tag": aid, "label": f"{aid} cooling coil", "loop": "chw",
                      "share": shares[k - 1], "valve": valve, "valve_tag": f"CV-{aid}"})
        last = k == n
        if k > 1:
            pipes += [
                _pipe(f"P-CHWS-S{k}", "chws", "chw", f"J-S{k-1}", f"J-S{k}", q_down, seg_len,
                      {"elbow_90": 1, "tee_branch": 1}, True, label=f"CHW supply main, segment {k}"),
                _pipe(f"P-CHWR-R{k}", "chwr", "chw", f"J-R{k}", f"J-R{k-1}", q_down, seg_len,
                      {"elbow_90": 1, "tee_branch": 1}, True, label=f"CHW return main, segment {k}"),
            ]
        bl = float(a.get("branch_m") or 15.0)
        pipes += [
            _pipe(f"P-{aid.replace('-', '')}-S", "chws", "chw", f"J-S{k}", aid, q_k, bl / 2,
                  {"elbow_90": 3, "butterfly_valve": 1, "strainer": 1}, last, label=f"{aid} coil supply"),
            _pipe(f"P-{aid.replace('-', '')}-R", "chwr", "chw", aid, f"J-R{k}", q_k, bl / 2,
                  {"elbow_90": 3, "butterfly_valve": 1}, last, label=f"{aid} coil return"),
        ]
        if valve == "3way":
            pipes.append(_pipe(f"P-{aid.replace('-', '')}-B", "bypass", "chw", f"J-S{k}", f"J-R{k}", q_k, 2.0,
                               {"elbow_90": 2}, False, label=f"{aid} three-way valve bypass leg"))


def ahu_pipe(aid: str, leg: str) -> str:
    return f"P-{aid.replace('-', '')}-{leg}"


def index_circuits(plant: dict, ahus: list[dict]) -> dict[str, list[str]]:
    """Pipes on each pump's index path: through chiller/pump no. 1, the full mains and the last AHU."""
    n = len(ahus)
    last = ahus[-1]["id"]
    bldg = (["P-CHWS-MAIN"] + [f"P-CHWS-S{k}" for k in range(2, n + 1)] + [ahu_pipe(last, "S"), ahu_pipe(last, "R")]
            + [f"P-CHWR-R{k}" for k in range(2, n + 1)] + ["P-CHWR-MAIN"])
    if plant["topology"] == "primary_secondary":
        c = {"chw_primary": ["P-HDR-PR", "P-PCHWP1-S", "P-CH1-EI", "P-CH1-EO", "P-HDR-PSUP"],
             "chw_secondary": ["P-HDR-PSUP", "P-SCHWP1-S", "P-SCHWP1-D", "P-HDR-SD"] + bldg}
    else:
        c = {"chw": ["P-HDR-PS", "P-CHWP1-S", "P-CHWP1-D", "P-HDR-PD", "P-CH1-EI", "P-CH1-EO", "P-HDR-CHWS"] + bldg}
    if plant["cooling"] == "water":
        c["cw"] = ["P-HDR-CWS", "P-CWP1-S", "P-CH1-CI", "P-CH1-CO", "P-HDR-CWR", "P-CWR-MAIN", "P-CT1-I",
                   "P-CT1-O", "P-CWS-MAIN"]
    return c
