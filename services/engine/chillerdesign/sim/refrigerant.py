"""Refrigerant-cycle specialist study (single-stage vapour compression).

Thermodynamic properties come from CoolProp (Bell et al., Ind. Eng. Chem. Res. 2014; Helmholtz-energy
equations of state, REFPROP-compatible). No result is shown unless CoolProp is available and the cycle
solves with physically valid states; otherwise the study reports why it is not available.

State points:
  1 compressor suction:  P_evap, T = T_sat,evap + superheat
  2 compressor discharge: P_cond, h2 = h1 + (h2s - h1) / eta_isentropic   (s2s = s1)
  3 condenser outlet:    P_cond, T = T_sat,cond - subcooling
  4 evaporator inlet:    P_evap, h4 = h3 (isenthalpic expansion)
  T_sat,evap = CHW supply - evaporator approach;  T_sat,cond = condenser leaving - condenser approach
  m_ref = Q_evap / (h1 - h4);  P_comp = m_ref (h2 - h1);  Q_cond = m_ref (h2 - h3);  COP = Q_evap / P_comp
"""
from __future__ import annotations

from .. import fluids

T0 = 273.15
SUPPORTED = ["R134a", "R1234ze(E)", "R513A", "R410A", "R32", "R717", "R744", "R1233zd(E)", "R514A"]


def property_library():
    """CoolProp for Python, or the browser's CoolProp WebAssembly build exposed by the Pyodide worker.

    The browser build is used only by this study, so loop fluid properties stay the same for a session.
    """
    cp = fluids.coolprop()
    if cp is not None:
        return cp
    try:  # pragma: no cover - only inside the browser worker
        import chillerdesign_coolprop_js as js  # type: ignore

        return js
    except Exception:  # noqa: BLE001
        return None


def cycle(model: dict, data: dict, q_evap_kw: float | None = None, t_cond_lvg_c: float | None = None) -> dict:
    cp = property_library()
    cfg = model["simulation"]["refrigerant"]
    fluid = cfg.get("fluid", "R134a")
    plant = model["plant"]
    out = {"study": "refrigerant_cycle", "fluid": fluid, "valid": False,
           "property_model": "CoolProp (Helmholtz-energy equations of state)"}
    if cp is None:
        out["reason"] = ("CoolProp property library is not loaded. In the browser it loads in the background; "
                         "run again in a few seconds, or use the server engine.")
        return out
    if plant.get("chiller_type") == "absorption":
        out["reason"] = "absorption chillers use the lithium-bromide cycle model, not a vapour-compression cycle"
        return out
    ch = data["chillers"]
    q = float(q_evap_kw if q_evap_kw is not None else ch.get("capacity_each_kw", 0))
    if plant["cooling"] == "water":
        t_cond_sink = t_cond_lvg_c if t_cond_lvg_c is not None else plant["cwr_c"]
        sink = "condenser water leaving"
    else:
        t_cond_sink = (t_cond_lvg_c if t_cond_lvg_c is not None
                       else float(model["project"]["location"]["design_db_c"]) + 15.0)
        sink = "condenser air + ITD"
    te = plant["chws_c"] - float(cfg.get("evap_approach_k", 1.5))
    tc = t_cond_sink + float(cfg.get("cond_approach_k", 1.5))
    sh = float(cfg.get("superheat_k", 5))
    sc = float(cfg.get("subcool_k", 3))
    eta = float(cfg.get("eta_isentropic", 0.75))
    P = cp.PropsSI
    try:
        pe = P("P", "T", te + T0, "Q", 1, fluid)
        pc = P("P", "T", tc + T0, "Q", 0, fluid)
        t1 = te + sh + T0
        h1 = P("H", "T", t1, "P", pe, fluid)
        s1 = P("S", "T", t1, "P", pe, fluid)
        h2s = P("H", "P", pc, "S", s1, fluid)
        h2 = h1 + (h2s - h1) / eta
        t2 = P("T", "P", pc, "H", h2, fluid)
        s2 = P("S", "P", pc, "H", h2, fluid)
        t3 = tc - sc + T0
        h3 = P("H", "T", t3, "P", pc, fluid)
        s3 = P("S", "T", t3, "P", pc, fluid)
        h4 = h3
        t4 = P("T", "P", pe, "H", h4, fluid)
        s4 = P("S", "P", pe, "H", h4, fluid)
        x4 = P("Q", "P", pe, "H", h4, fluid)
        tcrit = P("Tcrit", fluid)
        pcrit = P("pcrit", fluid)
    except Exception as e:  # noqa: BLE001 - CoolProp raises ValueError with its own message
        out["reason"] = f"property evaluation failed for {fluid}: {e}"
        return out
    vals = [pe, pc, h1, h2, h3, t2, s1, s2]
    if any(v != v or abs(v) == float("inf") for v in vals):
        out["reason"] = f"{fluid}: properties not available for these conditions (mixture or out of range)"
        return out
    if tc + T0 >= tcrit:
        out["reason"] = f"condensing temperature {tc:.1f} degC is above the critical point of {fluid}"
        return out
    if h1 - h4 <= 0 or h2 <= h1:
        out["reason"] = "cycle is not physical for these inputs"
        return out
    m = q * 1000 / (h1 - h4)
    w = m * (h2 - h1) / 1000
    qc = m * (h2 - h3) / 1000
    states = [
        {"n": 1, "name": "Compressor suction", "p_kpa": pe / 1000, "t_c": t1 - T0, "h_kj_kg": h1 / 1000, "s_kj_kgk": s1 / 1000},
        {"n": 2, "name": "Compressor discharge", "p_kpa": pc / 1000, "t_c": t2 - T0, "h_kj_kg": h2 / 1000, "s_kj_kgk": s2 / 1000},
        {"n": 3, "name": "Condenser outlet", "p_kpa": pc / 1000, "t_c": t3 - T0, "h_kj_kg": h3 / 1000, "s_kj_kgk": s3 / 1000},
        {"n": 4, "name": "Evaporator inlet", "p_kpa": pe / 1000, "t_c": t4 - T0, "h_kj_kg": h4 / 1000, "s_kj_kgk": s4 / 1000,
         "quality": x4},
    ]
    # saturation dome for the p-h diagram
    dome = {"liquid": [], "vapour": []}
    tmin = min(te - 15, -20) + T0
    tmax = min(tcrit - 0.5, tc + 25 + T0)
    for i in range(31):
        tt = tmin + (tmax - tmin) * i / 30
        try:
            pp = P("P", "T", tt, "Q", 0, fluid)
            dome["liquid"].append([P("H", "T", tt, "Q", 0, fluid) / 1000, pp / 1000])
            dome["vapour"].append([P("H", "T", tt, "Q", 1, fluid) / 1000, P("P", "T", tt, "Q", 1, fluid) / 1000])
        except Exception:  # noqa: BLE001
            continue
    model_cop = ch.get("capacity_each_kw", 0) / ch.get("input_kw_each", 1) if ch.get("input_kw_each") else None
    out.update({
        "valid": True, "q_evap_kw": q, "t_evap_c": te, "t_cond_c": tc, "p_evap_kpa": pe / 1000, "p_cond_kpa": pc / 1000,
        "pressure_ratio": pc / pe, "superheat_k": sh, "subcool_k": sc, "eta_isentropic": eta,
        "mass_flow_kg_s": m, "compressor_kw": w, "q_cond_kw": qc, "cop": q / w, "states": states, "dome": dome,
        "t_crit_c": tcrit - T0, "p_crit_kpa": pcrit / 1000, "condensing_sink": sink,
        "energy_balance_kw": q + w - qc,
        "comparison": {"plant_model_cop": model_cop,
                       "note": "The cycle COP is an idealised single-stage estimate; the plant simulation uses the "
                               "chiller performance data (catalogue or GENERIC_SAMPLE), which governs the results."},
    })
    return out
