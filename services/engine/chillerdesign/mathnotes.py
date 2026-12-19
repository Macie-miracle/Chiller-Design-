"""Calculation notes as a Mathcad worksheet and as a MATLAB script.

One list of calculation steps is built from the live model and the engine results, then written three ways:

* ``matlab(...)``: a commented MATLAB / Octave script. Units are constants (``kW = 1e3`` and so on), so every
  line reads like the hand calculation, and the script checks each result against the engine value.
* ``mathcad_text(...)``: the same worksheet as plain lines in Mathcad typing order (``name := value unit``),
  for pasting next to an existing sheet.
* ``xmcd(...)``: a Mathcad worksheet file (XMCD, the XML format of Mathcad 14/15; Mathcad Prime converts it to
  .mcdx when opened). Each step is a live math region with real Mathcad units.

Equipment IDs, values and formulas are the ones in the HTML calculation notes. Inputs that come from generic
sample equipment data say so in their source note.
"""
from __future__ import annotations

import math
from xml.sax.saxutils import escape

# ---------------------------------------------------------------- expressions

UNITS = {  # SI value of each unit name used (Mathcad has all of these built in, except TR which the sheet defines)
    "W": 1.0, "kW": 1e3, "J": 1.0, "kJ": 1e3, "kg": 1.0, "m": 1.0, "mm": 1e-3, "s": 1.0, "hr": 3600.0,
    "K": 1.0, "L": 1e-3, "Pa": 1.0, "kPa": 1e3,
}
from .units import KW_PER_TR as TR_KW  # noqa: E402
GREEK = {"rho": "ρ", "eta": "η", "mu": "μ", "eps": "ε", "pi": "π", "dT": "ΔT", "dp": "Δp", "alpha": "α"}
PREC = {"+": 1, "-": 1, "*": 2, "/": 2, "neg": 3, "^": 4}


class E:
    """Small expression tree: numbers, variables, units, + - * / ^, and a few functions."""

    def __init__(self, kind, *args):
        self.kind, self.args = kind, args

    def _w(self, o):
        return o if isinstance(o, E) else N(o)

    def __add__(self, o): return E("+", self, self._w(o))
    def __radd__(self, o): return E("+", self._w(o), self)
    def __sub__(self, o): return E("-", self, self._w(o))
    def __rsub__(self, o): return E("-", self._w(o), self)
    def __mul__(self, o): return E("*", self, self._w(o))
    def __rmul__(self, o): return E("*", self._w(o), self)
    def __truediv__(self, o): return E("/", self, self._w(o))
    def __rtruediv__(self, o): return E("/", self._w(o), self)
    def __pow__(self, o): return E("^", self, self._w(o))
    def __neg__(self): return E("neg", self)


def N(x) -> E: return E("num", float(x))
def V(name: str) -> E: return E("var", name)
def U(name: str) -> E: return E("unit", name)
def sqrt(x) -> E: return E("sqrt", x)
def log10(x) -> E: return E("log10", x)
def root(f: E, var: str, a: float, b: float) -> E: return E("root", f, var, a, b)


PI = E("pi")


def evaluate(e: E, env: dict) -> float:
    k, a = e.kind, e.args
    if k == "num":
        return a[0]
    if k == "var":
        return env[a[0]]
    if k == "unit":
        return env.get(a[0], UNITS.get(a[0]))
    if k == "pi":
        return math.pi
    if k == "neg":
        return -evaluate(a[0], env)
    if k == "sqrt":
        return math.sqrt(evaluate(a[0], env))
    if k == "log10":
        return math.log10(evaluate(a[0], env))
    if k == "root":
        f, var, lo, hi = a
        g = lambda x: evaluate(f, {**env, var: x})  # noqa: E731
        flo = g(lo)
        for _ in range(200):  # bisection, as Mathcad root(f, x, a, b) and MATLAB fzero bracket the root
            mid = 0.5 * (lo + hi)
            fm = g(mid)
            if (fm < 0) == (flo < 0):
                lo, flo = mid, fm
            else:
                hi = mid
        return 0.5 * (lo + hi)
    x, y = evaluate(a[0], env), evaluate(a[1], env)
    if k == "+":
        return x + y
    if k == "-":
        return x - y
    if k == "*":
        return x * y
    if k == "/":
        return x / y
    return x ** y


def _fmt_num(x: float) -> str:
    if x == int(x) and abs(x) < 1e15:
        return str(int(x))
    return repr(round(x, 12))


def _prec(e: E) -> int:
    return PREC.get(e.kind, 9)


def to_matlab(e: E) -> str:
    k, a = e.kind, e.args
    if k == "num":
        return _fmt_num(a[0])
    if k in ("var", "unit"):
        return a[0]
    if k == "pi":
        return "pi"
    if k == "neg":
        return "-" + _wrap(a[0], 3, to_matlab)
    if k == "sqrt":
        return f"sqrt({to_matlab(a[0])})"
    if k == "log10":
        return f"log10({to_matlab(a[0])})"
    if k == "root":
        f, var, lo, hi = a
        return f"fzero(@({var}) {to_matlab(f)}, [{_fmt_num(lo)} {_fmt_num(hi)}])"
    p = PREC[k]
    left = _wrap(a[0], p, to_matlab)
    right = _wrap(a[1], p + (0 if k in "+*" else 1), to_matlab)
    op = {"+": " + ", "-": " - ", "*": "*", "/": "/", "^": "^"}[k]
    return f"{left}{op}{right}"


def _wrap(e: E, p: int, fn) -> str:
    s = fn(e)
    return f"({s})" if _prec(e) < p else s


def mc_name(name: str) -> tuple[str, str]:
    """MATLAB-style name -> (Mathcad base name, literal subscript)."""
    base, _, sub = name.partition("_")
    return GREEK.get(base, base), sub.replace("_", ",")


def to_text(e: E, html: bool = False) -> str:
    """Mathcad-style text: · for multiply, √, π, names with dot subscripts as typed in Mathcad (Q.peak).
    With html=True the subscripts are drawn as <sub> and the text is escaped."""
    k, a = e.kind, e.args
    rec = (lambda x: to_text(x, html))  # noqa: E731
    if k == "num":
        return _fmt_num(a[0])
    if k == "var":
        b, sub = mc_name(a[0])
        if html:
            return f"{escape(b)}<sub>{escape(sub)}</sub>" if sub else escape(b)
        return f"{b}.{sub}" if sub else b
    if k == "unit":
        return a[0]
    if k == "pi":
        return "π"
    if k == "neg":
        return "-" + _wrap(a[0], 3, rec)
    if k == "sqrt":
        return f"√({rec(a[0])})"
    if k == "log10":
        return f"log({rec(a[0])})"
    if k == "root":
        f, var, lo, hi = a
        return f"root({rec(f)}, {var}, {_fmt_num(lo)}, {_fmt_num(hi)})"
    p = PREC[k]
    left = _wrap(a[0], p, rec)
    right = _wrap(a[1], p + (0 if k in "+*" else 1), rec)
    op = {"+": " + ", "-": " - ", "*": "·", "/": "/", "^": "^"}[k]
    if html and k == "^":
        return f"{left}<sup>{right}</sup>"
    return f"{left}{op}{right}"


def _ml_id(name: str) -> str:
    b, s = mc_name(name)
    sub = f' subscript="{escape(s)}"' if s else ""
    return f'<ml:id xml:space="preserve"{sub}>{escape(b)}</ml:id>'


def to_ml(e: E, parent: int = 0, right: bool = False) -> str:
    """Mathcad XML (math30 namespace). Parentheses are written where precedence needs them."""
    k, a = e.kind, e.args
    if k == "num":
        x = a[0]
        if x < 0:
            return f"<ml:apply><ml:neg/><ml:real>{_fmt_num(-x)}</ml:real></ml:apply>"
        return f"<ml:real>{_fmt_num(x)}</ml:real>"
    if k == "var":
        return _ml_id(a[0])
    if k == "unit":
        return f'<ml:id xml:space="preserve">{escape(a[0])}</ml:id>'
    if k == "pi":
        return '<ml:id xml:space="preserve">π</ml:id>'
    if k == "sqrt":
        return f"<ml:apply><ml:sqrt/>{to_ml(a[0])}</ml:apply>"
    if k == "log10":
        return f'<ml:apply><ml:id xml:space="preserve">log</ml:id>{to_ml(a[0])}</ml:apply>'
    if k == "root":
        f, var, lo, hi = a
        return (f'<ml:apply><ml:id xml:space="preserve">root</ml:id><ml:sequence>{to_ml(f)}'
                f'<ml:id xml:space="preserve">{escape(var)}</ml:id>{to_ml(N(lo))}{to_ml(N(hi))}</ml:sequence></ml:apply>')
    if k == "neg":
        inner = f"<ml:apply><ml:neg/>{to_ml(a[0], 3)}</ml:apply>"
    else:
        p = PREC[k]
        op = {"+": "plus", "-": "minus", "*": "mult", "/": "div", "^": "pow"}[k]
        # a division is drawn as a fraction bar in Mathcad, so its operands never need brackets
        lp = 0 if k == "/" else p
        rp = 0 if k == "/" else p + (0 if k in "+*" else 1)
        if k == "^":
            rp = 0
        inner = f"<ml:apply><ml:{op}/>{to_ml(a[0], lp)}{to_ml(a[1], rp)}</ml:apply>"
    if _prec(e) < parent:
        return f"<ml:parens>{inner}</ml:parens>"
    return inner


# ---------------------------------------------------------------- steps

class Sheet:
    def __init__(self, title: str):
        self.title = title
        self.items: list[dict] = []
        self.env: dict = dict(UNITS)
        self.env["TR"] = TR_KW * 1e3

    def heading(self, text: str, note: str = ""):
        self.items.append({"t": "heading", "text": text, "note": note})

    def inp(self, name: str, value: float, unit: str = "", source: str = "", unit_expr: E | None = None):
        ue = unit_expr if unit_expr is not None else (U(unit) if unit else None)
        expr = N(value) * ue if ue is not None else N(value)
        self.env[name] = evaluate(expr, self.env)
        self.items.append({"t": "input", "name": name, "expr": expr, "value": value, "unit": unit, "source": source})

    def eq(self, name: str, expr: E, unit: str = "", unit_expr: E | None = None, expected: float | None = None,
           tol: float = 0.002, note: str = "", show: bool = True):
        si = evaluate(expr, self.env)
        self.env[name] = si
        ue = unit_expr if unit_expr is not None else (U(unit) if unit else None)
        scale = evaluate(ue, self.env) if ue is not None else 1.0
        self.items.append({"t": "eq", "name": name, "expr": expr, "unit": unit, "unit_expr": ue,
                           "value": si / scale, "expected": expected, "tol": tol, "note": note, "show": show})
        return si / scale

    def checks(self) -> list[dict]:
        out = []
        for it in self.items:
            if it["t"] == "eq" and it["expected"] is not None:
                exp = it["expected"]
                ok = abs(it["value"] - exp) <= it["tol"] * max(abs(exp), 1e-9)
                out.append({"name": it["name"], "value": it["value"], "expected": exp, "unit": it["unit"], "pass": ok})
        return out


def _short(text: str, n: int) -> str:
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + " ..."


def _q(x) -> float:
    return float(x or 0.0)


def build(model: dict, result: dict, op: dict | None = None) -> Sheet:
    """The calculation chain of the design, with every input taken from the model or the engine results."""
    d = result["data"]
    t = result["traces"]
    p = model["plant"]
    loc = model["project"]["location"]
    meta = model["meta"]
    sh = Sheet(f"{meta['name']}: design calculations")

    sh.heading("Units and constants", f"SI units; 1 TR = {TR_KW} kW. Temperatures are entered in degC as plain numbers, "
                                      "differences carry the unit K.")
    sh.inp("TR", TR_KW, "kW", "ton of refrigeration")
    sh.inp("g_n", 9.80665, unit_expr=U("m") / U("s") ** 2, source="standard gravity")

    # 1 loads
    pk = t.get("loads.peak_kw", {}).get("inputs", {})
    sh.heading("1. Cooling load", "Loads tab")
    sh.inp("Q_entered", _q(pk.get("Q_entered", {}).get("value", d["loads"]["peak_kw"])), "kW", "design cooling load entered")
    sh.inp("f_div", _q(pk.get("diversity", {}).get("value", 1.0)), "", "diversity factor")
    sh.eq("Q_peak", V("Q_entered") * V("f_div"), "kW", expected=d["loads"]["peak_kw"])
    sh.eq("Q_peak_TR", V("Q_peak"), "TR", expected=d["loads"]["peak_tr"])

    # 2 chillers
    ch = d["chillers"]
    item = ch.get("model") or {}
    tags = f"CH-1..CH-{ch['n_total']}" if ch["n_total"] > 1 else "CH-1"
    sh.heading(f"2. Chiller sizing ({tags})", f"Selected model {item.get('model_id')}. Source: {_short(item.get('source', ''), 110)}")
    sh.inp("m_size", _q(p.get("sizing_margin")), "", "sizing margin")
    sh.inp("N_duty", ch["n_duty"], "", "duty chillers")
    sh.eq("Q_req", V("Q_peak") * (1 + V("m_size")) / V("N_duty"), "kW", expected=ch["required_each_kw"])
    sh.inp("Q_ch", _q(ch.get("capacity_each_kw")), "kW", f"capacity of {item.get('model_id')} (GENERIC_SAMPLE unless imported)")
    sh.eq("margin_ch", V("Q_ch") / V("Q_req") - 1, "", note="capacity margin of the selection (must be >= 0)")

    # 3 chiller power
    kwtr = _q((item.get("part_load_kw_per_tr") or {}).get(100) or (item.get("part_load_kw_per_tr") or {}).get("100"))
    absorption = p.get("chiller_type") == "absorption"
    sh.heading("3. Chiller input power at design", "Rated efficiency from the equipment data; the design-condition "
               "factor comes from the engine's equipment model at the design condenser temperatures.")
    q_ev = _q(ch.get("q_rej_kw_each")) - _q(ch.get("input_kw_each")) - _q(ch.get("q_gen_kw_each"))
    sh.inp("Q_ev", round(q_ev, 9), "kW", "cooling capacity at the design condenser condition (equipment model)")
    if kwtr and not absorption:
        sh.inp("eff_rated", kwtr, unit_expr=U("kW") / V("TR"), source="rated kW/TR at 100 % load (equipment data)")
        sh.eq("P_rated", V("Q_ev") * V("eff_rated"), "kW")
        k_op = _q(ch.get("input_kw_each")) * 1e3 / sh.env["P_rated"] if sh.env["P_rated"] else 1.0
        sh.inp("k_design", round(k_op, 9), "", "design-condition factor from the equipment model (1 = rating point)")
        sh.eq("P_ch", V("P_rated") * V("k_design"), "kW", expected=ch.get("input_kw_each"))
    else:
        sh.inp("P_ch", _q(ch.get("input_kw_each")), "kW",
               "solution pump power per chiller (equipment model)" if absorption else "electrical input per chiller")
    sh.eq("COP_ch", V("Q_ev") / V("P_ch"), "", note="chiller COP at design (electrical)")

    # 4 flows
    fl = d["flows"]
    fc, fw = d["fluids"]["chw"], d["fluids"]["cw"]
    sh.heading("4. Water flows (per chiller)", "Q = P / (rho cp dT)")
    sh.inp("T_chws", p["chws_c"], "", "CHW supply, degC")
    sh.inp("T_chwr", p["chwr_c"], "", "CHW return, degC")
    sh.eq("dT_chw", (V("T_chwr") - V("T_chws")) * U("K"), "K")
    sh.inp("rho_chw", fc["density"], unit_expr=U("kg") / U("m") ** 3, source=fc.get("source", ""))
    sh.inp("cp_chw", fc["cp"], unit_expr=U("J") / (U("kg") * U("K")), source="specific heat")
    sh.eq("V_chw", V("Q_ch") / (V("rho_chw") * V("cp_chw") * V("dT_chw")), "L/s", unit_expr=U("L") / U("s"),
          expected=fl["chw_each"] * 1e3)
    sh.inp("Q_gen", _q(ch.get("q_gen_kw_each")), "kW", "generator heat input (absorption only)")
    sh.eq("Q_cond", V("Q_ev") + V("P_ch") + V("Q_gen"), "kW", expected=ch.get("q_rej_kw_each"),
          note="condenser heat rejection per chiller")
    water = p["cooling"] == "water"
    if water:
        sh.inp("T_cws", p["cws_c"], "", "CW supply (tower leaving), degC")
        sh.inp("T_cwr", p["cwr_c"], "", "CW return (tower entering), degC")
        sh.eq("dT_cw", (V("T_cwr") - V("T_cws")) * U("K"), "K", note="range")
        sh.inp("rho_cw", fw["density"], unit_expr=U("kg") / U("m") ** 3, source=fw.get("source", ""))
        sh.inp("cp_cw", fw["cp"], unit_expr=U("J") / (U("kg") * U("K")), source="specific heat")
        sh.eq("V_cw", V("Q_cond") / (V("rho_cw") * V("cp_cw") * V("dT_cw")), "L/s", unit_expr=U("L") / U("s"),
              expected=fl["cw_each"] * 1e3)

    # 5 tower
    tw = d.get("tower") or {}
    if water and tw:
        sh.heading("5. Cooling tower (CT)", "")
        sh.inp("T_wb", loc["design_wb_c"], "", "design wet-bulb, degC")
        sh.eq("dT_app", (V("T_cws") - V("T_wb")) * U("K"), "K", expected=tw.get("approach_k"), note="approach")
        sh.inp("N_ch", ch["n_duty"], "", "chillers rejecting heat at design")
        sh.eq("Q_rej", V("N_ch") * V("Q_cond"), "kW", note="total heat rejection")
        sfp = t.get("tower.fan_kw", {}).get("inputs", {}).get("SFP", {}).get("value")
        if sfp is not None:
            sh.inp("SFP", sfp, "", "fan kW per kW rejected (GENERIC_SAMPLE)")
            sh.eq("P_fan", V("Q_cond") * V("SFP"), "kW", expected=tw.get("fan_kw_each"), note="per cell")

    # 6 pipes
    pipes = d.get("pipes") or {}
    topo = {x["id"]: x for x in d["topology"]["pipes"]}
    groups: dict = {}
    for pid, pv in pipes.items():
        tr = (t.get(f"{pid}.size") or {}).get("inputs") or {}
        if not tr:
            continue
        key = (round(topo[pid]["flow_m3s"], 9), round(pv["id_m"], 6), round(tr["mu"]["value"], 12))
        groups.setdefault(key, []).append(pid)
    if groups:
        sh.heading("6. Pipe sizing (Darcy-Weisbach, Colebrook)",
                   "Pipes with the same flow, diameter and fluid share one calculation; their IDs are listed.")
    if groups:
        sh.inp("x", 0.02, "", "start value for the friction-factor root (Mathcad root needs x defined)")
    for gi, ((q, dia, mu), ids) in enumerate(groups.items(), 1):
        pv, tr = pipes[ids[0]], t[f"{ids[0]}.size"]["inputs"]
        loop = topo[ids[0]].get("loop", "chw")
        rho = (fw if loop == "cw" else fc)["density"]
        g = f"p{gi}"
        sh.heading(f"6.{gi} DN{pv.get('dn')}: {', '.join(ids)}", "")
        sh.inp(f"V_{g}", q * 1e3, unit_expr=U("L") / U("s"), source="design flow")
        sh.inp(f"D_{g}", dia * 1e3, "mm", tr["D"].get("description", "inner diameter"))
        sh.inp(f"e_{g}", tr["e"]["value"], "mm", "absolute roughness")
        sh.inp(f"mu_{g}", mu, unit_expr=U("Pa") * U("s"), source="dynamic viscosity")
        sh.inp(f"rho_{g}", rho, unit_expr=U("kg") / U("m") ** 3, source="density")
        sh.eq(f"v_{g}", V(f"V_{g}") / (PI * V(f"D_{g}") ** 2 / 4), "m/s", unit_expr=U("m") / U("s"),
              expected=pv["velocity"])
        sh.eq(f"Re_{g}", V(f"rho_{g}") * V(f"v_{g}") * V(f"D_{g}") / V(f"mu_{g}"), "", expected=pv["re"])
        colebrook = 1 / sqrt(V("x")) + 2 * log10(V(f"e_{g}") / (3.7 * V(f"D_{g}")) + 2.51 / (V(f"Re_{g}") * sqrt(V("x"))))
        sh.eq(f"f_{g}", root(colebrook, "x", 0.005, 0.1), "", expected=pv["f"], note="Colebrook friction factor")
        sh.eq(f"dpL_{g}", V(f"f_{g}") / V(f"D_{g}") * V(f"rho_{g}") * V(f"v_{g}") ** 2 / 2, "Pa/m",
              unit_expr=U("Pa") / U("m"), expected=pv["dpdl"])

    # 7 pumps
    plist = d["pumps"]["list"]
    if plist:
        sh.heading("7. Pump head and power", "H = (sum dp) x (1 + margin) / (rho g);  P_shaft = rho g Q H / eta")
    for loop in ("chw", "cw"):
        hi = (t.get(f"hydraulics.{loop}.head") or {}).get("inputs") or {}
        if not hi:
            continue
        parts = [k for k in hi if k.startswith("dp_")]
        for k in parts:
            sh.inp(f"{k}_{loop}", hi[k]["value"], "kPa", hi[k].get("description", ""))
        sh.inp(f"m_H_{loop}", hi["margin"]["value"], "", "pump head margin")
        total = V(f"{parts[0]}_{loop}")
        for k in parts[1:]:
            total = total + V(f"{k}_{loop}")
        rho = (fw if loop == "cw" else fc)["density"]
        sh.inp(f"rho_H_{loop}", rho, unit_expr=U("kg") / U("m") ** 3, source="density")
        sh.eq(f"H_{loop}", total * (1 + V(f"m_H_{loop}")) / (V(f"rho_H_{loop}") * V("g_n")), "m",
              expected=d["hydraulics"]["heads_pa"].get(loop, 0) / (rho * 9.80665), tol=0.003,
              note="inputs rounded to 0.01 kPa as in the calculation notes")
    for pp in plist:
        tr = (t.get(f"pumps.{pp['tag']}.shaft_kw") or {}).get("inputs") or {}
        if not tr:
            continue
        tag = pp["tag"].replace("-", "")
        sh.heading(f"Pump {pp['tag']} ({pp['role'].replace('_', ' ')})", "")
        rho = (fw if pp["role"] == "condenser" else fc)["density"]
        sh.inp(f"V_{tag}", pp["flow_m3s"] * 1e3, unit_expr=U("L") / U("s"), source="pump flow")
        sh.inp(f"H_{tag}", pp["head_m"], "m", "pump head")
        sh.inp(f"eta_{tag}", tr["eta_pump"]["value"], "", "pump efficiency (GENERIC_SAMPLE)")
        sh.inp(f"rho_{tag}", rho, unit_expr=U("kg") / U("m") ** 3, source="density")
        sh.eq(f"P_{tag}", V(f"rho_{tag}") * V("g_n") * V(f"V_{tag}") * V(f"H_{tag}") / V(f"eta_{tag}"), "kW",
              expected=pp["shaft_kw"], note=f"shaft power; motor {pp['motor_kw']} kW (next IEC 60072 size >= 1.15 x shaft)")

    # 8 design point
    if op:
        n_on = max(int(op.get("n_on") or 1), 1)
        other = _q(op.get("auxiliaries_total_kw")) - _q(op.get("chw_pump_kw")) - _q(op.get("cw_pump_kw")) - _q(op.get("fan_kw"))
        sh.heading("8. Plant power, COP and energy at the design point",
                   f"Design-point simulation at {op.get('db_c')} degC DB / {op.get('wb_c')} degC WB; electricity counted once.")
        sh.inp("Q_load", _q(op.get("delivered_kw")), "kW", "cooling delivered at design")
        sh.inp("P_chillers", _q(op.get("chiller_kw")), "kW", f"{n_on} chiller(s) running, equipment model")
        sh.inp("P_chwp", _q(op.get("chw_pump_kw")), "kW", "CHW pumps, electrical")
        sh.inp("P_cwp", _q(op.get("cw_pump_kw")), "kW", "CW pumps, electrical")
        sh.inp("P_fans", _q(op.get("fan_kw")), "kW", "tower or condenser fans")
        sh.inp("P_aux", round(max(other, 0.0) + _q(op.get("aux_kw")), 9), "kW",
               "other auxiliaries" + (" (fixed reference allowance replacing pumps and fans)"
                                      if model["simulation"].get("auxiliary_override_kw") is not None else ""))
        sh.eq("P_plant", V("P_chillers") + V("P_chwp") + V("P_cwp") + V("P_fans") + V("P_aux"), "kW",
              expected=op.get("plant_kw"))
        sh.eq("COP_plant", V("Q_load") / V("P_plant"), "", expected=(op["delivered_kw"] / op["plant_kw"]) if op.get("plant_kw") else None)
        sh.eq("kWTR_plant", V("P_plant") / V("Q_load") * V("TR") / U("kW"), "", note="plant kW/TR")
        sh.inp("t_run", 1, "hr", "operating time at design")
        sh.eq("E_run", V("P_plant") * V("t_run"), "kWh", unit_expr=U("kW") * U("hr"),
              expected=_q(op.get("plant_kw")) * 1.0)

    # 9 annual cost and life-cycle cost
    en = d.get("energy") or {}
    lcc = d.get("lcc") or {}
    if en.get("annual_kwh") and lcc:
        sh.heading("9. Annual energy cost and life-cycle cost (USD)",
                   "Annual energy from the plant simulation (representative days); TOU tariff plus demand charge.")
        sh.inp("E_year", en["annual_kwh"], unit_expr=U("kW") * U("hr"), source="annual plant electricity (simulation)")
        sh.inp("r_blend", en["blended_rate"], unit_expr=1 / (U("kW") * U("hr")),
               source="blended TOU energy rate, USD/kWh (PLACEHOLDER tariff)")
        sh.inp("C_demand", en["demand_cost"], "", "design kW x demand charge x 12, USD")
        cost = V("E_year") * V("r_blend") + V("C_demand")
        if en.get("heat_input_kwh"):
            sh.inp("E_heat", en["heat_input_kwh"], unit_expr=U("kW") * U("hr"), source="absorption heat input (simulation)")
            sh.inp("r_heat", float(model["simulation"].get("thermal_rate_per_kwh") or 0), unit_expr=1 / (U("kW") * U("hr")),
                   source="thermal energy rate, USD/kWh")
            cost = cost + V("E_heat") * V("r_heat")
        sh.eq("C_energy", cost, "", expected=en["annual_cost"], note="USD/yr")
        sh.inp("C_capex", lcc["capex"], "", "capital cost from the BOQ, USD (PLACEHOLDER rates)")
        sh.inp("f_maint", en["maintenance_pct"], "", "maintenance, fraction of capex per year")
        sh.inp("r_disc", en["discount_rate"], "", "discount rate")
        sh.inp("n_years", en["years"], "", "study period, years")
        sh.eq("PVF", (1 - (1 + V("r_disc")) ** (-V("n_years"))) / V("r_disc"), "", expected=lcc["pv_factor"])
        sh.eq("LCC", V("C_capex") + (V("C_energy") + V("f_maint") * V("C_capex")) * V("PVF"), "",
              expected=lcc["lcc"], note="USD")
    return sh


# ---------------------------------------------------------------- writers

def _unit_str(it) -> str:
    return it.get("unit") or ""


def matlab(sh: Sheet, header: dict) -> str:
    L = [f"%% {sh.title}",
         f"% Generated by ChillerDesign {header.get('version', '')} on {header.get('date', '')}; inputs hash {header.get('hash', '')}.",
         "% Runs in MATLAB or GNU Octave. Each result is checked against the ChillerDesign engine value at the end.",
         "% Values marked GENERIC_SAMPLE come from illustrative generic data, not from a manufacturer.",
         "clear; clc;", "",
         "%% Units (SI base = 1)",
         "W = 1; kW = 1e3; J = 1; kJ = 1e3; kg = 1; m = 1; mm = 1e-3; s = 1; hr = 3600; K = 1; L = 1e-3; Pa = 1; kPa = 1e3;",
         "chk_name = {}; chk_val = []; chk_ref = []; chk_tol = []; chk_unit = {};", ""]
    for it in sh.items:
        if it["t"] == "heading":
            L.append("")
            L.append(f"%% {it['text']}")
            if it["note"]:
                L.append(f"% {it['note']}")
        elif it["t"] == "input":
            src = f"  % {it['source']}" if it["source"] else ""
            L.append(f"{it['name']} = {to_matlab(it['expr'])};{src}")
        else:
            note = f"  % {it['note']}" if it.get("note") else ""
            L.append(f"{it['name']} = {to_matlab(it['expr'])};{note}")
            scale = f"/({to_matlab(it['unit_expr'])})" if it["unit_expr"] is not None else ""
            unit = _unit_str(it)
            if it["show"]:
                L.append(f"fprintf('%-12s = %14.6g {unit}\\n', '{it['name']}', {it['name']}{scale});")
            if it["expected"] is not None:
                L.append(f"chk_name{{end+1}} = '{it['name']}'; chk_val(end+1) = {it['name']}{scale}; "
                         f"chk_ref(end+1) = {it['expected']!r}; chk_tol(end+1) = {it['tol']!r}; chk_unit{{end+1}} = '{unit}';")
    L += ["", "%% Check against the ChillerDesign engine",
          "fprintf('\\n%-12s %14s %14s %8s\\n', 'Result', 'This script', 'Engine', 'Check');",
          "nfail = 0;",
          "for i = 1:numel(chk_val)",
          "  ok = abs(chk_val(i) - chk_ref(i)) <= chk_tol(i) * max(abs(chk_ref(i)), 1e-9);",
          "  if ok, tag = 'PASS'; else, tag = 'FAIL'; nfail = nfail + 1; end",
          "  fprintf('%-12s %14.6g %14.6g %8s  %s\\n', chk_name{i}, chk_val(i), chk_ref(i), tag, chk_unit{i});",
          "end",
          "if nfail > 0, error('%d result(s) differ from the engine', nfail); end",
          "fprintf('All %d results match the engine.\\n', numel(chk_val));", ""]
    return "\n".join(L)


def mathcad_text(sh: Sheet) -> str:
    """Worksheet as plain lines: name := value unit, then equations, then results (= value unit)."""
    L = [f"{sh.title}", "Mathcad worksheet layout. In Mathcad type ':' for ':=' and '.' for a literal subscript.", ""]
    for it in sh.items:
        if it["t"] == "heading":
            L += ["", it["text"]] + ([f"  {it['note']}"] if it["note"] else [])
        elif it["t"] == "input":
            src = f"      {it['source']}" if it["source"] else ""
            L.append(f"{to_text(V(it['name']))} := {to_text(it['expr'])}{src}")
        else:
            L.append(f"{to_text(V(it['name']))} := {to_text(it['expr'])}")
            if it["show"]:
                eng = f"      engine: {_g(it['expected'])} {_unit_str(it)}" if it["expected"] is not None else ""
                L.append(f"{to_text(V(it['name']))} = {_g(it['value'])} {_unit_str(it)}{eng}".rstrip())
    return "\n".join(L) + "\n"


def _g(x) -> str:
    if x is None:
        return ""
    return f"{x:,.6g}" if abs(x) < 1e6 else f"{x:,.0f}"


# Settings as written by Mathcad 14.1 when it saves an XMCD file (language set to English).
_SETTINGS = """<settings><presentation><textRendering><textStyles>
<textStyle name="Normal"><blockAttr margin-left="0" margin-right="0" text-indent="inherit" text-align="left" list-style-type="inherit" tabs="inherit"/><inlineAttr font-family="Arial" font-charset="0" font-size="10" font-weight="normal" font-style="normal" underline="inherit" line-through="inherit" vertical-align="inherit"/></textStyle>
<textStyle name="Heading 1"><blockAttr margin-left="0" margin-right="0" text-indent="inherit" text-align="left" list-style-type="inherit" tabs="inherit"/><inlineAttr font-family="Arial" font-charset="0" font-size="14" font-weight="bold" font-style="normal" underline="inherit" line-through="inherit" vertical-align="inherit"/></textStyle>
<textStyle name="Heading 2"><blockAttr margin-left="0" margin-right="0" text-indent="inherit" text-align="left" list-style-type="inherit" tabs="inherit"/><inlineAttr font-family="Arial" font-charset="0" font-size="12" font-weight="bold" font-style="normal" underline="inherit" line-through="inherit" vertical-align="inherit"/></textStyle>
</textStyles></textRendering>
<mathRendering equation-color="#000"><operators multiplication="narrow-dot" derivative="derivative" literal-subscript="large" definition="colon-equal" global-definition="triple-equal" local-definition="left-arrow" equality="bold-equal" symbolic-evaluation="right-arrow"/>
<mathStyles>""" + "".join(
    f'<mathStyle name="{n}" font-family="Times New Roman" font-charset="0" font-size="10" font-weight="normal" font-style="normal" underline="false"/>'
    for n in ["Variables", "Constants", "User 1", "User 2", "User 3", "User 4", "User 5", "User 6", "User 7", "Math Text Font"]
) + """</mathStyles>
<dimensionNames mass="mass" length="length" time="time" current="current" thermodynamic-temperature="temperature" luminous-intensity="luminosity" amount-of-substance="substance" display="false"/>
<symbolics derivation-steps-style="vertical-insert" show-comments="false" evaluate-in-place="false"/>
<results numeric-only="true"><general precision="4" show-trailing-zeros="false" radix="dec" complex-threshold="10" zero-threshold="15" imaginary-value="i" exponential-threshold="6"/><matrix display-style="auto" expand-nested-arrays="false"/><unit format-units="true" simplify-units="true" fractional-unit-exponent="false"/></results>
</mathRendering>
<pageModel show-page-frame="false" show-header-frame="false" show-footer-frame="false" header-footer-start-page="1" paper-code="9" orientation="portrait" print-single-page-width="false" page-width="595.5" page-height="842.25"><margins left="54" right="54" top="54" bottom="54"/><header use-full-page-width="false"/><footer use-full-page-width="false"/></pageModel>
<colorModel background-color="#fff" default-highlight-color="#ffff80"/>
<language math="en" UI="en"/>
</presentation>
<calculation><builtInVariables array-origin="0" convergence-tolerance="0.001" constraint-tolerance="0.001" random-seed="1" prn-precision="4" prn-col-width="8"/>
<calculationBehavior automatic-recalculation="true" matrix-strict-singularity-check="false" optimize-expressions="false" exact-boolean="true" strings-use-origin="false" zero-over-zero="error"><compatibility multiple-assignment="MC12" local-assignment="MC11"/></calculationBehavior>
<units><currentUnitSystem name="si" customized="false"/></units></calculation>
<editor view-annotations="false" view-regions="false"><ruler is-visible="false" ruler-unit="cm"/><grid granularity-x="6" granularity-y="6"/></editor>
<fileFormat image-type="none" image-quality="75" save-numeric-results="true" exclude-large-results="false" save-text-images="false" screen-dpi="96"/>
<miscellaneous><handbook handbook-region-tag-ub="1" can-delete-original-handbook-regions="true" can-delete-user-regions="true" can-print="true" can-copy="true" can-save="true" file-permission-mask="4294967295"/></miscellaneous>
</settings>"""


def _depth(e: E) -> int:
    """Number of stacked fraction bars, for the region height."""
    if not isinstance(e, E):
        return 0
    sub = max((_depth(a) for a in e.args if isinstance(a, E)), default=0)
    return sub + (1 if e.kind == "/" else 0)


def _width(e: E) -> float:
    return max(30.0, len(to_text(e)) * 6.0)


def xmcd(sh: Sheet, header: dict) -> str:
    regions: list[str] = []
    rid = [0]
    y = [12.0]

    def region(left: float, top: float, width: float, height: float, body: str, tag: str = "") -> None:
        rid[0] += 1
        regions.append(
            f'<region region-id="{rid[0]}" left="{left:.2f}" top="{top:.2f}" width="{width:.2f}" height="{height:.2f}" '
            f'align-x="{left:.2f}" align-y="{top + height * 0.7:.2f}" show-border="false" show-highlight="false" '
            f'is-protected="false" z-order="0" background-color="inherit" tag="{escape(tag)}">{body}</region>')

    def text(left: float, top: float, width: float, s: str, style: str = "Normal") -> float:
        lines = max(1, math.ceil(len(s) * 5.5 / width))
        h = (16.0 if style != "Normal" else 12.0) * lines
        region(left, top, width, h,
               '<text use-page-width="false" push-down="false" lock-width="true">'
               f'<p style="{style}" margin-left="inherit" margin-right="inherit" text-indent="inherit" text-align="inherit" '
               f'list-style-type="inherit" tabs="inherit">{escape(s)}</p></text>')
        return h

    def math_region(left: float, top: float, inner: str, e: E, tag: str = "") -> float:
        h = 15.0 + 13.0 * _depth(e)
        region(left, top, _width(e) + 40, h, f'<math optimize="false" disable-calc="false">{inner}</math>', tag)
        return h

    ns = 'xmlns:ml="http://schemas.mathsoft.com/math30"'
    y[0] += text(0, y[0], 480, sh.title, "Heading 1") + 6
    y[0] += text(0, y[0], 480, f"Generated by ChillerDesign {header.get('version', '')} on {header.get('date', '')}, "
                               f"inputs hash {header.get('hash', '')}. Values marked GENERIC_SAMPLE come from illustrative "
                               "generic data, not from a manufacturer.") + 12
    for it in sh.items:
        if it["t"] == "heading":
            y[0] += 8
            y[0] += text(0, y[0], 480, it["text"], "Heading 2") + 4
            if it["note"]:
                y[0] += text(0, y[0], 480, it["note"]) + 6
        elif it["t"] == "input":
            body = f"<ml:define {ns}>{_ml_id(it['name'])}{to_ml(it['expr'])}</ml:define>"
            h = math_region(0, y[0], body, it["expr"], it["name"])
            if it["source"]:
                text(250, y[0] + 2, 230, it["source"])
            y[0] += max(h, 14) + 8
        else:
            body = f"<ml:define {ns}>{_ml_id(it['name'])}{to_ml(it['expr'])}</ml:define>"
            h = math_region(0, y[0], body, it["expr"], it["name"])
            y[0] += h + 6
            if it["show"]:
                uo = f"<ml:unitOverride>{to_ml(it['unit_expr'])}</ml:unitOverride>" if it["unit_expr"] is not None else ""
                ev = f'<ml:eval placeholderMultiplicationStyle="default" {ns}>{_ml_id(it["name"])}{uo}</ml:eval>'
                h2 = math_region(30, y[0], ev, it["unit_expr"] or N(0), it["name"] + "-result")
                note = []
                if it["expected"] is not None:
                    note.append(f"engine: {_g(it['expected'])} {_unit_str(it)}".strip())
                if it.get("note"):
                    note.append(it["note"])
                if note:
                    text(250, y[0] + 2, 230, "; ".join(note))
                y[0] += max(h2, 14) + 10
    return ('<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n'
            '<worksheet version="3.0.3" xmlns="http://schemas.mathsoft.com/worksheet30" '
            'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:ws="http://schemas.mathsoft.com/worksheet30" '
            'xmlns:ml="http://schemas.mathsoft.com/math30" xmlns:u="http://schemas.mathsoft.com/units10" '
            'xmlns:p="http://schemas.mathsoft.com/provenance10">\n'
            '<pointReleaseData/>\n'
            f'<metadata><generator>ChillerDesign {escape(str(header.get("version", "")))}</generator><userData>'
            f'<title>{escape(sh.title)}</title><description/><author/><company/><keywords/><revisedBy/></userData></metadata>\n'
            + _SETTINGS + "\n<regions>\n" + "\n".join(regions) + "\n</regions>\n</worksheet>\n")


def html_preview(sh: Sheet, style: str) -> str:
    """Read-only preview for the Calc Notes tab: 'mathcad' (worksheet look) or 'matlab' (script)."""
    css = ("body{font-family:Segoe UI,Arial,sans-serif;font-size:13px;color:#222;margin:20px;max-width:980px}"
           "h1{font-size:18px}h2{font-size:14px;margin:18px 0 4px;border-bottom:1px solid #ccc}"
           ".n{color:#666;font-size:12px;margin:2px 0 6px}.row{display:grid;grid-template-columns:minmax(280px,1fr) 1fr;gap:12px;"
           "padding:2px 0}.m{font-family:'Cambria Math','Times New Roman',serif;font-size:15px}.r{font-weight:bold;padding-left:24px}"
           ".s{color:#666;font-size:12px}.ok{color:#08711a}.bad{color:#b00020}"
           "pre{font-family:Consolas,Menlo,monospace;font-size:12.5px;background:#fafafa;border:1px solid #ddd;padding:12px;"
           "white-space:pre-wrap}.c{color:#2e7d32}")
    if style == "matlab":
        src = matlab(sh, {})
        body = "".join(
            f"<span class='c'>{escape(line)}</span>\n" if line.lstrip().startswith("%") else
            (escape(line.split("  % ", 1)[0]) + (f"<span class='c'>  % {escape(line.split('  % ', 1)[1])}</span>" if "  % " in line else "") + "\n")
            for line in src.splitlines())
        return f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>{css}</style></head><body><pre>{body}</pre></body></html>"
    h = [f"<h1>{escape(sh.title)}</h1>"]
    for it in sh.items:
        if it["t"] == "heading":
            h.append(f"<h2>{escape(it['text'])}</h2>")
            if it["note"]:
                h.append(f"<div class='n'>{escape(it['note'])}</div>")
        elif it["t"] == "input":
            h.append(f"<div class='row'><span class='m'>{to_text(V(it['name']), True)} := {to_text(it['expr'], True)}</span>"
                     f"<span class='s'>{escape(it['source'])}</span></div>")
        else:
            h.append(f"<div class='row'><span class='m'>{to_text(V(it['name']), True)} := {to_text(it['expr'], True)}</span>"
                     f"<span class='s'>{escape(it.get('note') or '')}</span></div>")
            if it["show"]:
                ok = ""
                if it["expected"] is not None:
                    good = abs(it["value"] - it["expected"]) <= it["tol"] * max(abs(it["expected"]), 1e-9)
                    ok = (f"engine {escape(_g(it['expected']))} {escape(_unit_str(it))} "
                          f"<span class='{'ok' if good else 'bad'}'>{'match' if good else 'DIFFERS'}</span>")
                h.append(f"<div class='row'><span class='m r'>{to_text(V(it['name']), True)} = {escape(_g(it['value']))} "
                         f"{escape(_unit_str(it))}</span><span class='s'>{ok}</span></div>")
    return f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>{css}</style></head><body>{''.join(h)}</body></html>"
