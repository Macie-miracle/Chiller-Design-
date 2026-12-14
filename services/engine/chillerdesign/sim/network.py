"""Hydraulic network solver (chilled-water and condenser-water loops).

The network is built from the same topology IDs the schematic, the BOQ and the calc notes use:
every pipe (P-...), pump (CHWP-i, PCHWP-i, SCHWP-i, CWP-i), chiller (CH-i), AHU coil and its control
valve (AHU-k / CV-AHU-k), junction (J-Sk, J-Rk) and header appears with its own ID.

Method (documented in docs/simulation.md):
  * Each branch is a series of elements between two nodes. Element pressure losses:
      pipe / coil / evaporator / condenser:  dp = R Q|Q|,  R = dp_design / Q_design^2
      control valve:                          dp = 1e5 SG (3600 Q / Kv)^2,  Kv = Kvs f(h)
                                              f(h) = R_v^(h-1) equal-percentage (R_v = 50) or h linear
      static lift (open tower):               dp = rho g h_static (flow independent)
      pump:                                   H(Q, s) = s^2 H0 - a Q|Q|,  H0 = 1.25 H_design,
                                              a = (H0 - H_design) / Q_design^2  (GENERIC_SAMPLE quadratic curve)
  * Branch flow from the node pressure difference: E = p_from - p_to + s^2 H0 rho g - dp_static,
      Q = sign(E) sqrt(|E| / R_total); a check valve (pump branches) blocks reverse flow.
  * Node pressures are solved by Newton-Raphson on mass conservation at every node (sum of flows = 0)
    with one reference node (expansion-tank connection). Converged when the largest imbalance is
    below 1e-7 m3/s. Pure Python Gaussian elimination, so it also runs in the browser.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..units import G

RANGEABILITY = 50.0
Q_EPS = 1e-6  # m3/s: linearisation band around zero flow


@dataclass
class Element:
    id: str
    kind: str  # pipe | coil | evaporator | condenser | valve | static | pump | resistance
    r: float = 0.0  # Pa/(m3/s)^2 for quadratic elements
    kvs: float = 0.0  # valve
    position: float = 1.0  # valve opening 0..1
    characteristic: str = "equal_percentage"
    dp_static: float = 0.0  # Pa
    h0_pa: float = 0.0  # pump shut-off pressure at full speed
    a: float = 0.0  # pump curve coefficient Pa/(m3/s)^2
    speed: float = 1.0
    design: dict = field(default_factory=dict)

    def resistance(self, sg: float) -> float:
        if self.kind == "valve":
            kv = self.kv()
            if kv <= 0:
                return math.inf
            return 1e5 * sg * 3600.0**2 / kv**2
        if self.kind == "pump":
            return self.a
        return self.r

    def kv(self) -> float:
        h = min(max(self.position, 0.0), 1.0)
        if h <= 1e-4:
            return 0.0
        f = h if self.characteristic == "linear" else RANGEABILITY ** (h - 1.0)
        return self.kvs * f


@dataclass
class Branch:
    id: str
    frm: str
    to: str
    elements: list[Element]
    check: bool = False  # check valve: no reverse flow
    enabled: bool = True
    tag: str = ""  # component the branch represents (AHU-1, CH-2, CHWP-1 ...)


class Network:
    def __init__(self, name: str, rho: float, ref: str):
        self.name = name
        self.rho = rho
        self.sg = rho / 999.0
        self.ref = ref
        self.branches: list[Branch] = []

    def add(self, b: Branch) -> Branch:
        self.branches.append(b)
        return b

    def branch(self, bid: str) -> Branch:
        return next(b for b in self.branches if b.id == bid)

    # --- branch characteristic -------------------------------------------------------------
    def _drive(self, b: Branch) -> tuple[float, float]:
        """(pump pressure s^2 H0 minus static lift, total quadratic resistance)."""
        drive = 0.0
        r = 0.0
        for e in b.elements:
            if e.kind == "pump":
                drive += e.speed**2 * e.h0_pa
            drive -= e.dp_static
            r += e.resistance(self.sg)
        return drive, r

    def _flow(self, b: Branch, dp_nodes: float) -> tuple[float, float]:
        """Branch flow and d(flow)/d(dp_nodes)."""
        if not b.enabled:
            return 0.0, 0.0
        drive, r = self._drive(b)
        if not math.isfinite(r):
            return 0.0, 0.0
        r = max(r, 1.0)
        e = dp_nodes + drive
        e0 = r * Q_EPS**2  # below this the branch is linearised (laminar-like band, keeps Newton smooth)
        if b.check and e <= 0:
            return 0.0, 1e-12
        if abs(e) < e0:
            g = Q_EPS / e0
            return e * g, g
        q = math.copysign(math.sqrt(abs(e) / r), e)
        return q, 1.0 / (2.0 * math.sqrt(r * abs(e)))

    # --- solve ---------------------------------------------------------------------------------
    def solve(self, p0: dict | None = None, tol: float = 1e-7, max_iter: int = 80) -> dict:
        nodes = sorted({b.frm for b in self.branches} | {b.to for b in self.branches})
        # nodes reachable from the reference through open branches
        adj: dict[str, set] = {n: set() for n in nodes}
        for b in self.branches:
            if b.enabled and math.isfinite(self._drive(b)[1]):
                adj[b.frm].add(b.to)
                adj[b.to].add(b.frm)
        seen, stack = {self.ref}, [self.ref]
        while stack:
            for nb in adj.get(stack.pop(), ()):
                if nb not in seen:
                    seen.add(nb)
                    stack.append(nb)
        unknown = [n for n in nodes if n in seen and n != self.ref]
        idx = {n: i for i, n in enumerate(unknown)}
        p = {n: 0.0 for n in nodes}
        if p0:
            p.update({k: v for k, v in p0.items() if k in p})
        p[self.ref] = 0.0
        active = [b for b in self.branches if b.frm in seen and b.to in seen]
        n = len(unknown)

        def residual(pp, want_jac):
            f = [0.0] * n
            jac = [[0.0] * n for _ in range(n)] if want_jac else None
            for b in active:
                q, g = self._flow(b, pp[b.frm] - pp[b.to])
                i, j = idx.get(b.frm), idx.get(b.to)
                if i is not None:
                    f[i] -= q
                if j is not None:
                    f[j] += q
                if want_jac:
                    if i is not None:
                        jac[i][i] -= g
                        if j is not None:
                            jac[i][j] += g
                    if j is not None:
                        jac[j][j] -= g
                        if i is not None:
                            jac[j][i] += g
            return f, jac

        it, converged = 0, False
        f, jac = residual(p, True)
        err = max((abs(x) for x in f), default=0.0)
        for it in range(1, max_iter + 1):
            if err < tol:
                converged = True
                break
            dx = _gauss(jac, [-x for x in f])
            if dx is None:
                break
            # backtracking line search on the largest nodal imbalance (sqrt branch laws overshoot otherwise)
            step = 1.0
            for _ in range(30):
                trial = dict(p)
                for k, node in enumerate(unknown):
                    trial[node] += dx[k] * step
                ft, _ = residual(trial, False)
                et = max((abs(x) for x in ft), default=0.0)
                if et < err or step < 1e-6:
                    break
                step *= 0.5
            p = trial
            f, jac = residual(p, True)
            err = max((abs(x) for x in f), default=0.0)
        else:
            converged = err < tol
        flows = {}
        for b in self.branches:
            q, _ = self._flow(b, p[b.frm] - p[b.to]) if (b.frm in seen and b.to in seen) else (0.0, 0.0)
            flows[b.id] = q
        # mass balance at every node
        bal = {nd: 0.0 for nd in nodes}
        for b in self.branches:
            bal[b.frm] -= flows[b.id]
            bal[b.to] += flows[b.id]
        return {"pressures": p, "flows": flows, "balance": bal, "iterations": it, "converged": converged,
                "max_imbalance_m3s": max((abs(v) for k, v in bal.items() if k != self.ref), default=0.0),
                "isolated_nodes": [nd for nd in nodes if nd not in seen]}

    def element_dps(self, flows: dict) -> dict:
        """Pressure change across every element (Pa; positive = loss, negative = pump gain)."""
        out = {}
        for b in self.branches:
            q = flows[b.id]
            for e in b.elements:
                if e.kind == "pump":
                    dp = -(e.speed**2 * e.h0_pa - e.a * q * abs(q)) if q > 0 or not b.check else 0.0
                elif e.kind == "static":
                    dp = e.dp_static if abs(q) > 1e-9 else 0.0
                else:
                    r = e.resistance(self.sg)
                    dp = r * q * abs(q) if math.isfinite(r) else 0.0
                out.setdefault(e.id, 0.0)
                out[e.id] += dp
        return out


def _gauss(a: list[list[float]], b: list[float]) -> list[float] | None:
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(m[r][c]))
        if abs(m[piv][c]) < 1e-30:
            return None
        m[c], m[piv] = m[piv], m[c]
        pv = m[c][c]
        for r in range(c + 1, n):
            fct = m[r][c] / pv
            if fct:
                row_r, row_c = m[r], m[c]
                for k in range(c, n + 1):
                    row_r[k] -= fct * row_c[k]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        s = m[r][n] - sum(m[r][k] * x[k] for k in range(r + 1, n))
        x[r] = s / m[r][r]
    return x


# ---------------------------------------------------------------------------------------------
# Builders from the project model + design results
# ---------------------------------------------------------------------------------------------

def _r(dp_pa: float, q: float) -> float:
    return dp_pa / max(q, 1e-6) ** 2


def _pipe_el(pid: str, data: dict, topo_pipes: dict) -> Element | None:
    s = data["pipes"].get(pid)
    tp = topo_pipes.get(pid)
    if not s or not tp:
        return None
    return Element(pid, "pipe", r=_r(s["dp_total"], tp["flow_m3s"]),
                   design={"q": tp["flow_m3s"], "dp": s["dp_total"], "dn": s["dn"]})


def _pump_el(pump: dict, rho: float, shutoff_ratio: float, speed: float) -> Element:
    hd = pump["head_m"] * rho * G
    h0 = shutoff_ratio * hd
    return Element(pump["tag"], "pump", h0_pa=h0, a=(h0 - hd) / max(pump["flow_m3s"], 1e-6) ** 2, speed=speed,
                   design={"q": pump["flow_m3s"], "head_m": pump["head_m"]})


def design_dp(model: dict) -> dict:
    from .. import library

    lib = library.generic()
    h = model["hydronics"]
    return {"coil": float(h["coil_dp_kpa"] or lib["coil_dp_kpa"]) * 1000,
            "valve": float(h["control_valve_dp_kpa"] or lib["control_valve_dp_kpa"]) * 1000}


def build_chw(model: dict, data: dict, state: dict | None = None) -> Network:
    """Chilled-water network for the current design. ``state`` sets pumps/chillers on, speeds, valve positions."""
    from .. import library

    state = state or {}
    plant = model["plant"]
    topo = data["topology"]
    tp = {p["id"]: p for p in topo["pipes"]}
    ch = data["chillers"]
    model_item = ch.get("model") or {}
    rho = data["fluids"]["chw"]["density"]
    shut = library.generic()["pump"]["curve"]["shutoff_ratio"]
    q_each = data["flows"]["chw_each"]
    n_total, n_duty = ch["n_total"], ch["n_duty"]
    dpd = design_dp(model)
    valves = state.get("valves", {})
    char = model["controls"].get("valve_characteristic", "equal_percentage")
    pumps = {p["tag"]: p for p in data["pumps"]["list"]}
    speed = state.get("speed", 1.0)
    on_pumps = state.get("pumps_on") or {t: not p["standby"] for t, p in pumps.items()}
    on_ch = state.get("chillers_on") or {f"CH-{i}": i <= n_duty for i in range(1, n_total + 1)}
    ps = plant["topology"] == "primary_secondary"
    cpr = plant["topology"] == "constant_primary"
    net = Network("chw", rho, "HDR-PR" if ps else "HDR-PS")
    evap_r = _r(float(model_item.get("evap_dp_kpa") or 50) * 1000, q_each)

    def pipes(*ids):
        return [e for e in (_pipe_el(i, data, tp) for i in ids) if e]

    def iso(tag, open_):
        # chiller isolation valve (two-position), keeps the branch closed when the chiller is off
        return Element(f"IV-{tag}", "valve", kvs=3600 * q_each / math.sqrt(5_000 / 1e5), position=1.0 if open_ else 0.0,
                       characteristic="linear")

    for i in range(1, n_total + 1):
        chi = f"CH-{i}"
        ev = Element(f"{chi}.evap", "evaporator", r=evap_r, design={"q": q_each, "dp": evap_r * q_each**2})
        if ps:
            pt = f"PCHWP-{i}"
            net.add(Branch(f"B-{chi}", "HDR-PR", "HDR-PSUP",
                           pipes(f"P-PCHWP{i}-S") + [_pump_el(pumps[pt], rho, shut, 1.0)] + pipes(f"P-CH{i}-EI")
                           + [ev] + pipes(f"P-CH{i}-EO"), check=True, enabled=bool(on_pumps.get(pt)), tag=chi))
        else:
            pt = f"CHWP-{i}"
            net.add(Branch(f"B-{pt}", "HDR-PS", "HDR-PD",
                           pipes(f"P-CHWP{i}-S") + [_pump_el(pumps[pt], rho, shut, 1.0 if cpr else speed)]
                           + pipes(f"P-CHWP{i}-D"), check=True, enabled=bool(on_pumps.get(pt)), tag=pt))
            net.add(Branch(f"B-{chi}", "HDR-PD", "HDR-CHWS", pipes(f"P-CH{i}-EI") + [ev, iso(chi, on_ch.get(chi))]
                           + pipes(f"P-CH{i}-EO"), tag=chi))
    if ps:
        net.add(Branch("B-DEC", "HDR-PSUP", "HDR-PR", pipes("P-DEC"), tag="DEC"))
        for i in range(1, n_total + 1):
            pt = f"SCHWP-{i}"
            net.add(Branch(f"B-{pt}", "HDR-PSUP", "HDR-SD", pipes(f"P-SCHWP{i}-S") + [_pump_el(pumps[pt], rho, shut, speed)]
                           + pipes(f"P-SCHWP{i}-D"), check=True, enabled=bool(on_pumps.get(pt)), tag=pt))
        sup_from, ret_to, hdrs_s, hdrs_r = "HDR-SD", "HDR-PR", ["P-HDR-SD", "P-HDR-PSUP"], ["P-HDR-PR"]
    else:
        q_byp = tp["P-BYP-1"]["flow_m3s"] if "P-BYP-1" in tp else 0
        if "P-BYP-1" in tp:
            kvs = 3600 * q_byp / math.sqrt(max(data["hydraulics"]["heads_pa"].get("chw", 1e5) * 0.3, 1e4) / 1e5)
            net.add(Branch("B-BYP", "HDR-CHWS", "HDR-PS", pipes("P-BYP-1") + [
                Element("CV-BYP", "valve", kvs=kvs, position=state.get("bypass", 0.0), characteristic="linear")]
                + pipes("P-BYP-2"), tag="BYP"))
        sup_from, ret_to, hdrs_s, hdrs_r = "HDR-CHWS", "HDR-PS", ["P-HDR-CHWS", "P-HDR-PD"], ["P-HDR-PS"]
    net.add(Branch("B-CHWS-MAIN", sup_from, "J-S1", pipes(*hdrs_s, "P-CHWS-MAIN"), tag="P-CHWS-MAIN"))
    net.add(Branch("B-CHWR-MAIN", "J-R1", ret_to, pipes("P-CHWR-MAIN", *hdrs_r), tag="P-CHWR-MAIN"))
    ahus = [c for c in topo["components"] if c["type"] == "ahu"]
    for k, a in enumerate(ahus, start=1):
        aid = a["id"]
        key = aid.replace("-", "")
        q_k = tp[f"P-{key}-S"]["flow_m3s"]
        if k > 1:
            net.add(Branch(f"B-CHWS-S{k}", f"J-S{k-1}", f"J-S{k}", pipes(f"P-CHWS-S{k}"), tag=f"P-CHWS-S{k}"))
            net.add(Branch(f"B-CHWR-R{k}", f"J-R{k}", f"J-R{k-1}", pipes(f"P-CHWR-R{k}"), tag=f"P-CHWR-R{k}"))
        h = float(valves.get(aid, 1.0))
        kvs = 3600 * q_k / math.sqrt(dpd["valve"] / 1e5 / (rho / 999.0))
        coil = Element(f"{aid}.coil", "coil", r=_r(dpd["coil"], q_k), design={"q": q_k, "dp": dpd["coil"]})
        if a.get("valve") == "3way":
            net.add(Branch(f"B-{aid}", f"J-S{k}", f"J-R{k}", pipes(f"P-{key}-S") + [
                coil, Element(f"CV-{aid}", "valve", kvs=kvs, position=h, characteristic="linear")] + pipes(f"P-{key}-R"),
                tag=aid))
            net.add(Branch(f"B-{aid}-BYP", f"J-S{k}", f"J-R{k}", pipes(f"P-{key}-B") + [
                Element(f"{aid}.balancing", "resistance", r=_r(dpd["coil"], q_k)),
                Element(f"CV-{aid}.bypass", "valve", kvs=kvs, position=1.0 - h, characteristic="linear")],
                tag=f"{aid}-BYP"))
        else:
            net.add(Branch(f"B-{aid}", f"J-S{k}", f"J-R{k}", pipes(f"P-{key}-S") + [
                coil, Element(f"CV-{aid}", "valve", kvs=kvs, position=h, characteristic=char)] + pipes(f"P-{key}-R"),
                tag=aid))
    return net


def build_cw(model: dict, data: dict, state: dict | None = None) -> Network | None:
    from .. import library

    if model["plant"]["cooling"] != "water":
        return None
    state = state or {}
    topo = data["topology"]
    tp = {p["id"]: p for p in topo["pipes"]}
    ch = data["chillers"]
    item = ch.get("model") or {}
    rho = data["fluids"]["cw"]["density"]
    lib = library.generic()
    shut = lib["pump"]["curve"]["shutoff_ratio"]
    q_each = data["flows"]["cw_each"]
    pumps = {p["tag"]: p for p in data["pumps"]["list"]}
    on_pumps = state.get("pumps_on") or {t: not p["standby"] for t, p in pumps.items() if p["role"] == "condenser"}
    n_total = ch["n_total"]
    cells_on = state.get("cells_on", ch["n_duty"])
    net = Network("cw", rho, "HDR-CWS")

    def pipes(*ids):
        return [e for e in (_pipe_el(i, data, tp) for i in ids) if e]

    cond_r = _r(float(item.get("cond_dp_kpa") or 60) * 1000, q_each)
    for i in range(1, n_total + 1):
        pt = f"CWP-{i}"
        net.add(Branch(f"B-{pt}", "HDR-CWS", "HDR-CWR", pipes(f"P-CWP{i}-S") + [_pump_el(pumps[pt], rho, shut, 1.0)]
                       + pipes(f"P-CH{i}-CI") + [Element(f"CH-{i}.cond", "condenser", r=cond_r,
                                                         design={"q": q_each, "dp": cond_r * q_each**2})]
                       + pipes(f"P-CH{i}-CO"), check=True, enabled=bool(on_pumps.get(pt)), tag=pt))
    tw = lib["tower"]
    net.add(Branch("B-CWR-MAIN", "HDR-CWR", "CT-IN", pipes("P-HDR-CWR", "P-CWR-MAIN") + [
        Element("CT.static_lift", "static", dp_static=tw["static_lift_m"] * rho * G)], tag="P-CWR-MAIN"))
    noz_r = _r(tw["nozzle_head_m"] * rho * G, q_each)
    for i in range(1, n_total + 1):
        net.add(Branch(f"B-CT{i}", "CT-IN", "CT-BASIN", pipes(f"P-CT{i}-I") + [
            Element(f"CT-{i}.nozzles", "resistance", r=noz_r, design={"q": q_each, "dp": noz_r * q_each**2})]
            + pipes(f"P-CT{i}-O"), enabled=i <= cells_on, tag=f"CT-{i}"))
    net.add(Branch("B-CWS-MAIN", "CT-BASIN", "HDR-CWS", pipes("P-CWS-MAIN", "P-HDR-CWS"), tag="P-CWS-MAIN"))
    return net


def pump_points(net: Network, flows: dict, eff: float, motor_eff: float) -> list[dict]:
    out = []
    for b in net.branches:
        for e in b.elements:
            if e.kind != "pump":
                continue
            q = flows[b.id] if b.enabled else 0.0
            head_pa = e.speed**2 * e.h0_pa - e.a * q * abs(q) if q > 0 else 0.0
            hyd = q * head_pa / 1000.0
            # efficiency held at the design value near the best-efficiency point (GENERIC_SAMPLE);
            # scaled down away from it so throttled/runout pumps are not flattered
            qd = e.design["q"] * max(e.speed, 1e-3)
            ratio = q / qd if qd > 0 else 0
            eta = eff * max(0.3, 1 - 0.6 * (ratio - 1) ** 2) if q > 0 else eff
            out.append({"tag": e.id, "branch": b.id, "running": b.enabled, "speed": e.speed, "flow_m3s": q,
                        "head_m": head_pa / (net.rho * G), "hydraulic_kw": hyd, "efficiency": eta,
                        "elec_kw": hyd / (eta * motor_eff) if hyd > 0 else 0.0,
                        "design_flow_m3s": e.design["q"], "design_head_m": e.design["head_m"]})
    return out
