"""Hydraulic-network simulation mode: flows, pressure drops, pump operating points, deficient branches."""
from __future__ import annotations

import math

from .. import library
from ..units import G
from .network import Network, build_chw, build_cw, design_dp, pump_points


def ahu_ids(data: dict) -> list[str]:
    return [c["id"] for c in data["topology"]["components"] if c["type"] == "ahu"]


def required_flows(data: dict, load_frac: dict | float = 1.0) -> dict:
    tp = {p["id"]: p for p in data["topology"]["pipes"]}
    out = {}
    for aid in ahu_ids(data):
        f = load_frac.get(aid, 1.0) if isinstance(load_frac, dict) else load_frac
        out[aid] = tp[f"P-{aid.replace('-', '')}-S"]["flow_m3s"] * f
    return out


def dp_setpoint(model: dict, data: dict) -> float:
    """DP across the last (index) AHU: controls.dp_setpoint_kpa, or coil + valve + branch pipes at design."""
    sp = model["controls"].get("dp_setpoint_kpa")
    if sp:
        return float(sp) * 1000
    dpd = design_dp(model)
    last = ahu_ids(data)[-1].replace("-", "")
    pipes = data["pipes"]
    return dpd["coil"] + dpd["valve"] + pipes[f"P-{last}-S"]["dp_total"] + pipes[f"P-{last}-R"]["dp_total"]


def _solve_speed(model, data, state, target_pa, last_k, p0=None):
    """Variable-speed pumps: bisection on speed so the index-AHU DP equals the setpoint."""
    ctl = model["controls"]
    lo, hi = float(ctl.get("pump_min_speed", 0.3)), 1.0

    def run(s):
        st = dict(state, speed=s)
        net = build_chw(model, data, st)
        res = net.solve(p0)
        dp = res["pressures"][f"J-S{last_k}"] - res["pressures"][f"J-R{last_k}"]
        return net, res, dp

    net, res, dp = run(hi)
    if dp <= target_pa:
        return net, res, hi, dp, dp < target_pa * 0.98
    net_l, res_l, dp_l = run(lo)
    if dp_l >= target_pa:
        return net_l, res_l, lo, dp_l, False
    for _ in range(30):
        mid = 0.5 * (lo + hi)
        net, res, dp = run(mid)
        if abs(dp - target_pa) < 50:
            break
        if dp > target_pa:
            hi = mid
        else:
            lo = mid
    return net, res, mid, dp, False


def solve_chw(model: dict, data: dict, *, valves: dict | None = None, load_frac: dict | float | None = None,
              pumps_on: dict | None = None, chillers_on: dict | None = None, speed: float | None = None,
              bypass: float = 0.0) -> dict:
    """Solve the CHW network.

    valves: fixed AHU valve positions (0..1). With load_frac instead, each two-way valve modulates to
    deliver its AHU's required flow (outer loop on valve position), as the coil control would.
    speed: fixed pump speed; None = variable-speed pumps hold the DP setpoint (constant-primary pumps
    and primary pumps of primary-secondary plants always run at full speed).
    """
    plant = model["plant"]
    ids = ahu_ids(data)
    last_k = len(ids)
    pos = {a: 1.0 for a in ids}
    if valves:
        pos.update(valves)
    state = {"valves": pos, "pumps_on": pumps_on, "chillers_on": chillers_on, "bypass": bypass}
    vs = plant["topology"] != "constant_primary"
    target = dp_setpoint(model, data)
    req = required_flows(data, load_frac if load_frac is not None else 1.0)
    req_d = required_flows(data, 1.0)
    lnr = math.log(50.0)
    p0 = None
    deficient_speed = False
    for outer in range(12 if load_frac is not None else 1):
        if speed is not None or not vs:
            net = build_chw(model, data, dict(state, speed=speed or 1.0))
            res = net.solve(p0)
            s = speed or 1.0
            dp = res["pressures"].get(f"J-S{last_k}", 0) - res["pressures"].get(f"J-R{last_k}", 0)
        else:
            net, res, s, dp, deficient_speed = _solve_speed(model, data, state, target, last_k, p0)
        p0 = res["pressures"]
        if load_frac is None:
            break
        change = 0.0
        for a in ids:
            if valves and a in valves:
                continue
            q = res["flows"][f"B-{a}"]
            want = req[a]
            h = pos[a]
            if want <= 1e-9:
                new = 0.0
            elif plant["topology"] == "constant_primary":
                new = min(max(want / req_d[a], 0.0), 1.0)  # linear three-way valve: coil share = demand
            elif q <= 1e-9:
                new = min(h + 0.2, 1.0)
            else:
                new = h + math.log(want / q) / lnr if model["controls"].get("valve_characteristic") != "linear" \
                    else h * want / q
                new = min(max(new, 0.02), 1.0)
            change = max(change, abs(new - h))
            pos[a] = new
        state["valves"] = pos
        if change < 0.003:
            break
    dps = net.element_dps(res["flows"])
    lib = library.generic()["pump"]
    pps = pump_points(net, res["flows"], lib["efficiency"], lib["motor_efficiency"])
    coils = []
    for k, a in enumerate(ids, start=1):
        q = res["flows"][f"B-{a}"]
        avail = res["pressures"].get(f"J-S{k}", 0) - res["pressures"].get(f"J-R{k}", 0)
        closed = bool(valves and a in valves and valves[a] <= 1e-4)
        coils.append({"id": a, "flow_m3s": q, "required_m3s": req[a], "valve_position": pos[a], "closed": closed,
                      "available_dp_pa": avail, "coil_dp_pa": dps.get(f"{a}.coil", 0),
                      "valve_dp_pa": dps.get(f"CV-{a}", 0),
                      "ratio": q / req[a] if req[a] > 1e-9 else None,
                      "insufficient": not closed and req[a] > 1e-9 and q < 0.95 * req[a]})
    # most demanding circuit: lowest available DP relative to what the branch needs at design flow
    need = {}
    dpd = design_dp(model)
    for c in coils:
        key = c["id"].replace("-", "")
        need[c["id"]] = dpd["coil"] + dpd["valve"] + data["pipes"][f"P-{key}-S"]["dp_total"] + \
            data["pipes"][f"P-{key}-R"]["dp_total"]
    open_coils = [c for c in coils if not c["closed"]] or coils
    worst = min(open_coils, key=lambda c: c["available_dp_pa"] / need[c["id"]]) if coils else None
    branches = []
    for b in net.branches:
        q = res["flows"][b.id]
        branches.append({"id": b.id, "tag": b.tag, "from": b.frm, "to": b.to, "flow_m3s": q, "enabled": b.enabled,
                         "elements": [{"id": e.id, "kind": e.kind, "dp_pa": dps.get(e.id, 0.0),
                                       "position": e.position if e.kind == "valve" else None} for e in b.elements]})
    junctions = {k: v for k, v in res["balance"].items() if k.startswith(("J-", "HDR-"))}
    warns = []
    if not res["converged"]:
        warns.append(f"CHW network did not converge (largest imbalance {res['max_imbalance_m3s']*1000:.4f} L/s)")
    if deficient_speed:
        warns.append("pumps at 100 % speed cannot hold the DP setpoint")
    for c in coils:
        if c["insufficient"]:
            warns.append(f"{c['id']}: flow {c['flow_m3s']*1000:.2f} L/s below required {c['required_m3s']*1000:.2f} L/s")
    dec = res["flows"].get("B-DEC")
    return {"network": "chw", "converged": res["converged"], "iterations": res["iterations"],
            "max_imbalance_m3s": res["max_imbalance_m3s"], "pressures_pa": res["pressures"], "branches": branches,
            "element_dp_pa": dps, "pumps": pps, "pump_speed": s, "dp_index_pa": dp, "dp_setpoint_pa": target,
            "coils": coils, "most_demanding": worst["id"] if worst else None, "junction_balance_m3s": junctions,
            "decoupler_flow_m3s": dec, "decoupler_direction": None if dec is None else (
                "supply to return (surplus primary flow)" if dec > 1e-6 else
                "return to supply (deficit: secondary return mixes into supply)" if dec < -1e-6 else "no flow"),
            "warnings": warns, "flows": res["flows"]}


def solve_cw(model: dict, data: dict, cells_on: int | None = None, pumps_on: dict | None = None) -> dict | None:
    net = build_cw(model, data, {"cells_on": cells_on if cells_on is not None else data["chillers"]["n_duty"],
                                  "pumps_on": pumps_on})
    if net is None:
        return None
    res = net.solve()
    dps = net.element_dps(res["flows"])
    lib = library.generic()["pump"]
    pps = pump_points(net, res["flows"], lib["efficiency"], lib["motor_efficiency"])
    branches = [{"id": b.id, "tag": b.tag, "from": b.frm, "to": b.to, "flow_m3s": res["flows"][b.id], "enabled": b.enabled,
                 "elements": [{"id": e.id, "kind": e.kind, "dp_pa": dps.get(e.id, 0.0)} for e in b.elements]}
                for b in net.branches]
    return {"network": "cw", "converged": res["converged"], "iterations": res["iterations"],
            "max_imbalance_m3s": res["max_imbalance_m3s"], "pressures_pa": res["pressures"], "branches": branches,
            "element_dp_pa": dps, "pumps": pps, "flows": res["flows"],
            "warnings": [] if res["converged"] else ["CW network did not converge"]}


def pump_power_curve(model: dict, data: dict, points: int = 8) -> dict:
    """CHW pump electrical power vs plant flow fraction, from network solves with valves controlling.

    Used by the annual simulation so each hour does not need a full network solve.
    """
    fr, kw, spd = [], [], []
    for i in range(points + 1):
        f = 0.15 + 0.85 * i / points
        r = solve_chw(model, data, load_frac=f)
        fr.append(f)
        kw.append(sum(p["elec_kw"] for p in r["pumps"]))
        spd.append(r["pump_speed"])
    return {"flow_frac": fr, "kw": kw, "speed": spd}


def interp(xs: list[float], ys: list[float], x: float) -> float:
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    for (x0, y0), (x1, y1) in zip(zip(xs, ys), zip(xs[1:], ys[1:])):
        if x0 <= x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return ys[-1]


def summary(model: dict, data: dict, valves: dict | None = None, load_frac: float | None = None) -> dict:
    chw = solve_chw(model, data, valves=valves, load_frac=load_frac)
    cw = solve_cw(model, data)
    rho = data["fluids"]["chw"]["density"]
    return {"chw": chw, "cw": cw, "units": {"flow": "m3/s", "pressure": "Pa", "head": "m"},
            "method": "Newton-Raphson nodal solver; quadratic element losses from the sized design; "
                      "GENERIC_SAMPLE pump curves (shut-off = 1.25 x design head)",
            "rho_chw": rho, "g": G}
