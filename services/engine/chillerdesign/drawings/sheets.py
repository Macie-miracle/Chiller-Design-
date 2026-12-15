"""Sheet builders: every sheet is generated from the live model and the engine results.

Sheets (numbers are prefixed with the project drawing prefix when one is set):

- M-001 Chilled and condenser water flow schematic (not to scale)
- M-101 Plant room layout, plan (to a standard scale chosen to fit the sheet)
- M-201 Riser diagram (not to scale)
- M-301 Control schematic with field devices (not to scale)
- M-401 Equipment schedules

Tags, pipe IDs and DN sizes are those of the topology, pipe sizing, pump selection and BOQ, so the drawings,
calculations and quantities always agree.
"""
from __future__ import annotations

import datetime as _dt

from ..units import KW_PER_TR
from . import plantroom, symbols as sym
from .canvas import SERVICE_LAYER, SHEETS, Sheet

SHEET_DEFS = [
    ("M-001", "Chilled and condenser water flow schematic"),
    ("M-101", "Plant room layout - plan"),
    ("M-201", "Chilled and condenser water riser diagram"),
    ("M-301", "Control schematic"),
    ("M-401", "Equipment schedules"),
]
STD_SCALES = [10, 20, 25, 50, 75, 100, 125, 150, 200, 250, 500]
TB_W, TB_H, REV_ROW = 180.0, 64.0, 5.0
MIN_TEXT_MM = 1.8  # ISO 3098 smallest recommended lettering on prints
WARN_TEXT_MM = 1.4  # below this the sheet notes recommend a larger sheet


# ------------------------------------------------------------------------------------------------
# Frame: border, title block, revision table
# ------------------------------------------------------------------------------------------------
def settings(model: dict) -> dict:
    d = dict(model.get("drawings") or {})
    d.setdefault("sheet_size", "A1")
    return d


def sheet_number(model: dict, code: str) -> str:
    pre = (settings(model).get("prefix") or "").strip()
    return f"{pre}-{code}" if pre else code


def frame(sh: Sheet, model: dict, info: dict, revisions: list[dict], idx: int, total: int) -> dict:
    """Draw border, revision table and title block. Returns the content and notes areas (x, y, w, h)."""
    W, H = sh.w, sh.h
    ml, mo = 20.0, 10.0
    sh.rect(5, 5, W - 10, H - 10, "G-ANNO-BORD", lw=0.25)
    sh.rect(ml, mo, W - ml - mo, H - 2 * mo, "G-ANNO-BORD")
    st = settings(model)
    meta = model["meta"]
    x0 = W - mo - TB_W
    y0 = mo
    L = "G-ANNO-TTLB"
    sh.rect(x0, y0, TB_W, TB_H, L)
    # rows of the title block (from the top): company | project | drawing title | status | grid | number
    company = st.get("company") or "Company name"
    sh.text(x0 + 4, y0 + 58.5, company, 4.0, L, bold=True)
    sh.text(x0 + TB_W - 4, y0 + 58.5, st.get("project_number") or "", 3.0, L, "end")
    sh.line(x0, y0 + 54, x0 + TB_W, y0 + 54, L)
    sh.text(x0 + 4, y0 + 50.3, "PROJECT", 1.8, L)
    sh.text(x0 + 4, y0 + 45.2, meta.get("name") or "Project", 3.2, L, bold=True)
    client = meta.get("client") or ""
    if client:
        sh.text(x0 + TB_W - 4, y0 + 45.2, f"Client: {client}", 2.4, L, "end")
    sh.line(x0, y0 + 42, x0 + TB_W, y0 + 42, L)
    sh.text(x0 + 4, y0 + 38.3, "DRAWING TITLE", 1.8, L)
    sh.text(x0 + 4, y0 + 33.0, sh.title, 3.2, L, bold=True)
    sh.line(x0, y0 + 30, x0 + TB_W, y0 + 30, L)
    status = st.get("status") or "PRELIMINARY - NOT FOR CONSTRUCTION"
    sh.text(x0 + 4, y0 + 25.4, status, 2.4, L, bold=True)
    sh.text(x0 + TB_W - 4, y0 + 25.4, f"ChillerDesign {info['version']}", 1.8, L, "end")
    if info["sample"]:
        sh.text(x0 + 4, y0 + 20.4, "Contains GENERIC_SAMPLE equipment data: not a manufacturer's product.", 1.8, L)
    sh.line(x0, y0 + 17, x0 + TB_W, y0 + 17, L)
    cells = [(0, 36, "DRAWN", st.get("drawn_by") or "-"), (36, 36, "CHECKED", st.get("checked_by") or "-"),
             (72, 36, "APPROVED", st.get("approved_by") or "-"), (108, 36, "SCALE", f"{sh.scale} @ {sh.size}"),
             (144, 36, "DATE", info["date"])]
    for cx, cw, label, value in cells:
        sh.line(x0 + cx, y0 + 9, x0 + cx, y0 + 17, L)
        sh.text(x0 + cx + 2, y0 + 14.2, label, 1.8, L)
        sh.text(x0 + cx + 2, y0 + 10.4, value, 2.2, L)
    sh.line(x0, y0 + 9, x0 + TB_W, y0 + 9, L)
    sh.text(x0 + 2, y0 + 5.6, "DRAWING NO.", 1.8, L)
    sh.text(x0 + 26, y0 + 2.6, sh.number, 4.0, L, bold=True)
    sh.line(x0 + 108, y0, x0 + 108, y0 + 9, L)
    sh.text(x0 + 110, y0 + 5.6, "REV", 1.8, L)
    sh.text(x0 + 110, y0 + 1.8, info["rev"], 3.0, L, bold=True)
    sh.line(x0 + 128, y0, x0 + 128, y0 + 9, L)
    sh.text(x0 + 130, y0 + 5.6, "SHEET", 1.8, L)
    sh.text(x0 + 130, y0 + 1.8, f"{idx} of {total}", 2.6, L)

    # revision table above the title block (latest at the top), from the project's saved revisions
    rows = list(revisions)[-5:]
    rh = REV_ROW * (len(rows) + 1)
    ry = y0 + TB_H
    sh.rect(x0, ry, TB_W, rh, L)
    cols = [(0, 14, "REV"), (14, 24, "DATE"), (38, 112, "DESCRIPTION"), (150, 30, "BOQ TOTAL")]
    top = ry + rh
    sh.line(x0, top - REV_ROW, x0 + TB_W, top - REV_ROW, L)
    for cx, cw, label in cols:
        if cx:
            sh.line(x0 + cx, ry, x0 + cx, top, L)
        sh.text(x0 + cx + 1.5, top - REV_ROW + 1.6, label, 1.8, L, bold=True)
    for k, r in enumerate(reversed(rows)):
        yy = top - REV_ROW * (k + 2) + 1.6
        sh.line(x0, top - REV_ROW * (k + 2), x0 + TB_W, top - REV_ROW * (k + 2), L)
        sh.text(x0 + 1.5, yy, r.get("label", ""), 2.0, L)
        sh.text(x0 + 15.5, yy, (r.get("at") or "")[:10], 2.0, L)
        sh.text(x0 + 39.5, yy, (r.get("description") or "")[:70], 2.0, L)
        tot = r.get("boq_total")
        sh.text(x0 + TB_W - 1.5, yy, f"{tot:,.0f}" if isinstance(tot, (int, float)) else "", 2.0, L, "end")
    tb_top = ry + rh
    content = (ml + 4, tb_top + 6, W - ml - mo - 8, H - mo - tb_top - 10)
    notes = (ml + 4, mo + 4, x0 - ml - 10, tb_top + 2 - mo - 4)
    return {"content": content, "notes": notes}


def _notes_block(sh: Sheet, area, lines: list[str], legend: list[tuple[str, str]] | None = None, title="NOTES"):
    """Notes and line legend in the strip left of the title block, scaled to fit."""
    tmp = Sheet("tmp", "tmp")
    y = 0.0
    if legend:
        tmp.text(0, y, "LEGEND", 2.6, "G-ANNO-TEXT", bold=True)
        y -= 5
        for i, (layer, label) in enumerate(legend):
            col = i % 2
            yy = y - (i // 2) * 4.6
            xx = col * 70
            if layer.startswith("sym:"):
                kind = layer[4:]
                cx = xx + 7
                if kind == "butterfly":
                    sym.butterfly(tmp, cx, yy + 0.8, vertical=False)
                elif kind == "check":
                    sym.check(tmp, cx, yy + 0.8, vertical=False)
                elif kind == "strainer":
                    sym.strainer(tmp, cx, yy + 2.2, vertical=False)
                elif kind == "cv":
                    sym.control_valve(tmp, cx, yy + 0.2, vertical=False)
                elif kind == "mv":
                    sym.control_valve(tmp, cx, yy + 0.2, vertical=False, motorised=True)
                elif kind == "pump":
                    sym.pump(tmp, cx, yy + 0.8, 2.2, 0)
                elif kind == "bubble":
                    sym.bubble(tmp, cx, yy + 0.8, "TT", "101", r=2.2)
                elif kind == "tee":
                    tmp.line(xx, yy + 0.8, xx + 14, yy + 0.8, "M-PIPE-CHWS")
                    tmp.line(cx, yy + 0.8, cx, yy + 3.2, "M-PIPE-CHWS")
                    sym.tee(tmp, cx, yy + 0.8, "M-PIPE-CHWS")
            else:
                tmp.line(xx, yy + 0.8, xx + 14, yy + 0.8, layer)
            tmp.text(xx + 17, yy, label, 2.2, "G-ANNO-TEXT")
        y -= ((len(legend) + 1) // 2) * 4.6 + 3
    tmp.text(0, y, title, 2.6, "G-ANNO-TEXT", bold=True)
    y -= 4.8
    for i, ln in enumerate(lines, start=1):
        for j, part in enumerate(_wrap(ln, 120)):
            tmp.text(0 if j == 0 else 5, y, (f"{i}. " if j == 0 else "") + part, 2.2, "G-ANNO-TEXT")
            y -= 3.8
    x, yy, w, h = area
    if w > 20 and h > 10:
        sh.place(tmp, x, yy, w, h, max_scale=1.0, align="topleft")


def _wrap(s: str, n: int) -> list[str]:
    words, out, cur = s.split(), [], ""
    for wd in words:
        if len(cur) + len(wd) + 1 > n and cur:
            out.append(cur)
            cur = wd
        else:
            cur = (cur + " " + wd).strip()
    if cur:
        out.append(cur)
    return out or [""]


# ------------------------------------------------------------------------------------------------
# Flow schematic (shared by the control schematic)
# ------------------------------------------------------------------------------------------------
def _dn(data, pid):
    p = data["pipes"].get(pid)
    return f"DN{p['dn']}" if p else ""


def _vlabel(sh, x, y, s, h=2.0, side=-1):
    sh.text(x + side * 1.3, y, s, h, "M-ANNO-TEXT", "middle", "base" if side < 0 else "top", rot=90)


def schematic(model: dict, data: dict, controls: bool = False) -> tuple[Sheet, dict]:
    """Draw the flow schematic in local units (about 1 mm at A1). Returns the drawing and anchor points."""
    sh = Sheet("tmp", "tmp")
    plant = model["plant"]
    topo = data["topology"]
    comps = {c["id"]: c for c in topo["components"]}
    ch = data["chillers"]
    n, nd = int(ch["n_total"]), int(ch["n_duty"])
    water = plant["cooling"] == "water"
    ps = plant["topology"] == "primary_secondary"
    cp = plant["topology"] == "constant_primary"
    absorption = plant.get("chiller_type") == "absorption"
    pumps = {p["tag"]: p for p in data["pumps"]["list"]}
    cm = ch.get("model") or {}
    A: dict = {}
    CS = 66.0
    X = [40 + i * CS for i in range(n)]
    Y_RET, Y_PUMP, Y_PD, Y_SUP = 40.0, 70.0, 100.0, 128.0
    Y_CH0, Y_CH1 = 150.0, 200.0
    Y_CWP, Y_CWS, Y_CWR = 224.0, 250.0, 275.0
    Y_CT0, Y_CT1, Y_CTD, Y_CTC = 310.0, 345.0, 365.0, 295.0
    CHWS, CHWR, CWS, CWR, BYP = "M-PIPE-CHWS", "M-PIPE-CHWR", "M-PIPE-CWS", "M-PIPE-CWR", "M-PIPE-BYPS"
    x_left, x_right = X[0] - 24, X[-1] + 24

    def pump_label(x, y, tag, dn=""):
        p = pumps.get(tag)
        if not p:
            return
        sh.text(x + 6.5, y + 1.0, tag, 2.4, "M-ANNO-TEXT", bold=True)
        sh.text(x + 6.5, y - 2.4, f"{p['flow_m3s'] * 1000:.1f} L/s @ {p['head_m']:.1f} m", 1.9, "M-ANNO-TEXT")
        vs = "VSD" if p["role"] in ("primary_variable", "secondary_variable") else "CS"
        sh.text(x + 6.5, y - 5.2, f"{p['motor_kw']:g} kW {vs}{' (standby)' if p.get('standby') else ''}", 1.9, "M-ANNO-TEXT")
        if dn:
            sh.text(x + 6.5, y - 8.0, f"suction {dn}", 1.9, "M-ANNO-TEXT")

    # ---- chillers ----
    for i, x in enumerate(X, start=1):
        stby = i > nd
        lay = "M-EQPM-STBY" if stby else "M-EQPM"
        sh.rect(x - 22, Y_CH0, 44, Y_CH1 - Y_CH0, lay, fill="#ffffff")
        mid = (Y_CH0 + Y_CH1) / 2
        sh.line(x - 22, mid, x + 22, mid, lay)
        if water or absorption:
            sh.text(x - 20.5, Y_CH1 - 3.6, "COND" if not absorption else "COND/ABS", 1.6, "M-ANNO-TEXT")
        else:
            for fx in (x - 11, x, x + 11):
                sh.circle(fx, Y_CH1 + 3.2, 3.0, lay)
            sh.text(x - 20.5, Y_CH1 - 3.6, "AIR-COOLED COND", 1.6, "M-ANNO-TEXT")
        sh.text(x - 20.5, Y_CH0 + 1.6, "EVAP", 1.6, "M-ANNO-TEXT")
        sh.text(x, mid + 5.0, f"CH-{i}", 3.2, "M-ANNO-TEXT", "middle", bold=True)
        cap = ch.get("capacity_each_kw", 0)
        sh.text(x, mid - 5.0, f"{cap:,.0f} kW ({cap / KW_PER_TR:,.0f} TR)", 2.0, "M-ANNO-TEXT", "middle")
        sh.text(x, mid - 8.6, (cm.get("model_id", "") + (" STANDBY" if stby else ""))[:26], 1.7, "M-ANNO-TEXT", "middle")
        A[f"CH-{i}"] = (x, mid)

    # ---- CHW side ----
    if not ps:
        sh.line(x_left, Y_RET, x_right, Y_RET, CHWR, lw=0.9)
        sh.line(x_left, Y_PD, x_right, Y_PD, CHWR, lw=0.9)
        sh.line(x_left, Y_SUP, x_right, Y_SUP, CHWS, lw=0.9)
        sh.text(x_left, Y_RET + 1.2, f"HDR-PS {_dn(data, 'P-HDR-PS')}", 1.9, "M-ANNO-TEXT")
        sh.text(x_left, Y_PD + 1.2, f"HDR-PD {_dn(data, 'P-HDR-PD')}", 1.9, "M-ANNO-TEXT")
        sh.text(x_left, Y_SUP + 1.2, f"HDR-CHWS {_dn(data, 'P-HDR-CHWS')}", 1.9, "M-ANNO-TEXT")
        for i, x in enumerate(X, start=1):
            px = x - 13
            tag = f"CHWP-{i}"
            # suction
            sh.line(px, Y_RET, px, Y_PUMP - 5, CHWR)
            sym.tee(sh, px, Y_RET, CHWR)
            sym.butterfly(sh, px, Y_RET + 8)
            sym.strainer(sh, px, Y_RET + 16)
            sym.pump(sh, px, Y_PUMP, 5.0, 90, "M-EQPM-STBY" if i > nd else "M-EQPM")
            pump_label(px, Y_PUMP, tag, _dn(data, f"P-CHWP{i}-S"))
            sh.line(px, Y_PUMP + 5, px, Y_PD, CHWR)
            sym.check(sh, px, Y_PUMP + 12)
            sym.butterfly(sh, px, Y_PUMP + 21)
            sym.tee(sh, px, Y_PD, CHWR)
            A[f"CHWP-{i}"] = (px, Y_PUMP)
            # evaporator in (from PD header) and out (to supply header)
            ex_in, ex_out = x - 13, x + 13
            sh.line(ex_in, Y_PD, ex_in, Y_CH0, CHWR)
            sym.control_valve(sh, ex_in, Y_CH0 - 9, motorised=True) if controls else sym.butterfly(sh, ex_in, Y_CH0 - 9)
            _vlabel(sh, ex_in, Y_PD + 12, _dn(data, f"P-CH{i}-EI"))
            sh.line(ex_out, Y_CH0, ex_out, Y_SUP, CHWS)
            sym.butterfly(sh, ex_out, Y_CH0 - 9)
            sym.tee(sh, ex_out, Y_SUP, CHWS)
            _vlabel(sh, ex_out, Y_SUP + 5.5, _dn(data, f"P-CH{i}-EO"), side=1)
            A[f"P-CH{i}-EI"] = (ex_in, Y_CH0 - 16)
            A[f"P-CH{i}-EO"] = (ex_out, Y_CH0 - 16)
        for hx in (x_left + 30, x_right - 6):
            sym.flow_arrow(sh, hx, Y_SUP, 0, CHWS)
            sym.flow_arrow(sh, hx - 24, Y_RET, 180, CHWR)
        A["HDR-CHWS"] = (X[0], Y_SUP)
        A["HDR-PS"] = (X[0], Y_RET)
        A["HDR-PD"] = (X[0], Y_PD)
        sup_from_y, ret_to_y = Y_SUP, Y_RET
        x_bnd = x_right + 34
        if "BYP" in comps:
            bx = x_right + 14
            sh.line(x_right, Y_SUP, bx, Y_SUP, CHWS, lw=0.9)
            sh.line(bx, Y_SUP, bx, Y_RET, BYP)
            sym.tee(sh, bx, Y_SUP, CHWS)
            sym.tee(sh, bx, Y_RET, CHWR)
            sym.control_valve(sh, bx, (Y_SUP + Y_RET) / 2)
            sh.text(bx + 3.5, (Y_SUP + Y_RET) / 2 + 5, "CV-BYP", 2.2, "M-ANNO-TEXT", bold=True)
            sh.text(bx + 3.5, (Y_SUP + Y_RET) / 2 + 2, f"Kv {data['aux']['bypass_valve']['kv']:.0f}", 1.9, "M-ANNO-TEXT")
            sh.text(bx + 3.5, (Y_SUP + Y_RET) / 2 - 1, _dn(data, "P-BYP-1"), 1.9, "M-ANNO-TEXT")
            sym.butterfly(sh, bx, Y_SUP - 10)
            sym.butterfly(sh, bx, Y_RET + 10)
            A["BYP"] = A["CV-BYP"] = (bx, (Y_SUP + Y_RET) / 2)
            sh.line(x_right, Y_RET, bx, Y_RET, CHWR, lw=0.9)
            x_out = bx
        else:
            x_out = x_right
        bld_sup_y = Y_SUP
    else:
        # primary-secondary
        sh.line(x_left, Y_RET, x_right + 14, Y_RET, CHWR, lw=0.9)
        sh.line(x_left, Y_SUP, x_right + 14, Y_SUP, CHWS, lw=0.9)
        sh.text(x_left, Y_RET + 1.2, f"HDR-PR {_dn(data, 'P-HDR-PR')}", 1.9, "M-ANNO-TEXT")
        sh.text(x_left, Y_SUP + 1.2, f"HDR-PSUP {_dn(data, 'P-HDR-PSUP')}", 1.9, "M-ANNO-TEXT")
        for i, x in enumerate(X, start=1):
            px = x - 13
            sh.line(px, Y_RET, px, Y_PUMP - 5, CHWR)
            sym.tee(sh, px, Y_RET, CHWR)
            sym.butterfly(sh, px, Y_RET + 8)
            sym.strainer(sh, px, Y_RET + 16)
            sym.pump(sh, px, Y_PUMP, 5.0, 90, "M-EQPM-STBY" if i > nd else "M-EQPM")
            pump_label(px, Y_PUMP, f"PCHWP-{i}", _dn(data, f"P-PCHWP{i}-S"))
            A[f"PCHWP-{i}"] = (px, Y_PUMP)
            sh.line(px, Y_PUMP + 5, px, Y_CH0, CHWR)
            sym.check(sh, px, Y_PUMP + 12)
            sym.butterfly(sh, px, Y_PUMP + 21)
            _vlabel(sh, px, Y_PUMP + 40, _dn(data, f"P-CH{i}-EI"))
            ex_out = x + 13
            sh.line(ex_out, Y_CH0, ex_out, Y_SUP, CHWS)
            sym.butterfly(sh, ex_out, Y_CH0 - 9)
            sym.tee(sh, ex_out, Y_SUP, CHWS)
            _vlabel(sh, ex_out, Y_SUP + 5.5, _dn(data, f"P-CH{i}-EO"), side=1)
            A[f"P-CH{i}-EI"] = (px, Y_CH0 - 16)
            A[f"P-CH{i}-EO"] = (ex_out, Y_CH0 - 16)
        dx = x_right + 14
        sh.line(dx, Y_SUP, dx, Y_RET, BYP)
        sym.tee(sh, dx, Y_SUP, CHWS)
        sym.tee(sh, dx, Y_RET, CHWR)
        sh.text(dx + 2.5, (Y_SUP + Y_RET) / 2, f"DECOUPLER {_dn(data, 'P-DEC')}", 2.0, "M-ANNO-TEXT", rot=90)
        A["P-DEC"] = (dx, (Y_SUP + Y_RET) / 2 - 10)
        A["HDR-PSUP"] = (X[0], Y_SUP)
        A["HDR-PR"] = (X[0], Y_RET)
        # secondary pumps above the primary supply header
        Y_SP, Y_SD = 160.0, 186.0
        sx0 = dx + 22
        sxs = [sx0 + j * 26 for j in range(n)]
        sh.line(dx, Y_SUP, sxs[-1] + 8, Y_SUP, CHWS, lw=0.9)
        sh.line(sxs[0] - 8, Y_SD, sxs[-1] + 26, Y_SD, CHWS, lw=0.9)
        sh.text(sxs[0] - 8, Y_SD + 1.2, f"HDR-SD {_dn(data, 'P-HDR-SD')}", 1.9, "M-ANNO-TEXT")
        for j, sx in enumerate(sxs, start=1):
            sh.line(sx, Y_SUP, sx, Y_SP - 5, CHWS)
            sym.tee(sh, sx, Y_SUP, CHWS)
            sym.butterfly(sh, sx, Y_SUP + 7)
            sym.strainer(sh, sx, Y_SUP + 14 - 2)
            sym.pump(sh, sx, Y_SP, 5.0, 90, "M-EQPM-STBY" if j > nd else "M-EQPM")
            A[f"SCHWP-{j}"] = (sx, Y_SP)
            sh.line(sx, Y_SP + 5, sx, Y_SD, CHWS)
            sym.check(sh, sx, Y_SP + 10.5)
            sym.butterfly(sh, sx, Y_SP + 18)
            sym.tee(sh, sx, Y_SD, CHWS)
            sh.text(sx, Y_SP - 8.5, f"SCHWP-{j}", 2.0, "M-ANNO-TEXT", "middle", bold=True)
            p = pumps.get(f"SCHWP-{j}")
            if p:
                sh.text(sx, Y_SP - 11.4, f"{p['flow_m3s'] * 1000:.0f} L/s {p['head_m']:.0f} m", 1.6, "M-ANNO-TEXT", "middle")
                sh.text(sx, Y_SP - 13.8, f"{p['motor_kw']:g} kW VSD", 1.6, "M-ANNO-TEXT", "middle")
        A["HDR-SD"] = (sxs[0] + 10, Y_SD)
        sup_from_y, ret_to_y = Y_SD, Y_RET
        x_out = sxs[-1] + 26
        sh.line(dx, Y_RET, x_out, Y_RET, CHWR, lw=0.9)
        bld_sup_y = Y_SD
        x_bnd = x_out + 10

    # ---- building (AHU coil branches) ----
    ahus = [c for c in topo["components"] if c["type"] == "ahu"]
    xb0 = x_bnd + 22
    AX = [xb0 + k * 52 for k in range(len(ahus))]
    ys, yr = bld_sup_y, Y_RET
    sh.line(x_out, ys, AX[-1], ys, CHWS, lw=0.9)
    sh.line(x_out, yr, AX[-1] + 12, yr, CHWR, lw=0.9)
    # boundary
    sh.line(x_bnd, 20, x_bnd, ys + 60, "A-GRID")
    sh.text(x_bnd - 2, ys + 56, "PLANT ROOM", 2.2, "M-ANNO-TEXT", "end", bold=True)
    sh.text(x_bnd + 2, ys + 56, "BUILDING", 2.2, "M-ANNO-TEXT", bold=True)
    sh.text((x_out + AX[0]) / 2, ys + 1.5, f"CHWS main {_dn(data, 'P-CHWS-MAIN')}", 2.0, "M-ANNO-TEXT", "middle")
    sh.text((x_out + AX[0]) / 2, yr + 1.5, f"CHWR main {_dn(data, 'P-CHWR-MAIN')}", 2.0, "M-ANNO-TEXT", "middle")
    sym.flow_arrow(sh, x_bnd + 10, ys, 0, CHWS)
    sym.flow_arrow(sh, x_bnd + 6, yr, 180, CHWR)
    A["P-CHWS-MAIN"] = (x_bnd + 14, ys)
    A["P-CHWR-MAIN"] = (x_bnd + 14, yr)
    yc = (ys + yr) / 2 + 4
    for k, (a, ax) in enumerate(zip(ahus, AX), start=1):
        sx, rx = ax - 7, ax + 7
        aid = a["id"]
        if k > 1:
            sh.text((AX[k - 2] + ax) / 2, ys + 1.5, _dn(data, f"P-CHWS-S{k}"), 1.9, "M-ANNO-TEXT", "middle")
            sh.text((AX[k - 2] + ax) / 2 + 7, yr + 1.5, _dn(data, f"P-CHWR-R{k}"), 1.9, "M-ANNO-TEXT", "middle")
        sh.line(sx, ys, sx, yc + 11, CHWS)
        sym.tee(sh, sx, ys, CHWS)
        sym.butterfly(sh, sx, ys - 8)
        sym.strainer(sh, sx, ys - 16)
        sym.coil(sh, ax, yc, 26, 22)
        sh.text(ax, yc + 13.5, aid, 2.4, "M-ANNO-TEXT", "middle", bold=True)
        sh.text(ax, yc - 14.5, f"{a['share'] * data['loads']['peak_kw']:,.0f} kW", 1.9, "M-ANNO-TEXT", "middle")
        sh.line(rx, yc - 11, rx, yr, CHWR)
        sym.tee(sh, rx, yr, CHWR)
        vy = yr + 14
        three = a.get("valve") == "3way"
        sym.control_valve(sh, rx, vy, three_way=three)
        sh.text(rx + 2.5, vy - 6.5, a.get("valve_tag", ""), 1.8, "M-ANNO-TEXT")
        sym.butterfly(sh, rx, yr + 6)
        _vlabel(sh, sx, yc + 18, _dn(data, f"P-{aid.replace('-', '')}-S"))
        if three:
            by = yc + 16
            sh.poly([(sx, by), (rx + 6, by), (rx + 6, vy), (rx + 2.6, vy)], BYP)
            sym.tee(sh, sx, by, CHWS)
        A[aid] = (ax, yc)
        A[aid + ":dp"] = (ax + 13, yc + 6)
        A[a.get("valve_tag", "")] = (rx, vy)
    A["J-last"] = (AX[-1], yc)

    # ---- condenser side ----
    if water:
        cl = 6.0
        sh.line(cl, Y_CWS, x_right, Y_CWS, CWS, lw=0.9)
        sh.line(cl + 10, Y_CWR, x_right, Y_CWR, CWR, lw=0.9)
        sh.text(x_right, Y_CWS + 1.2, f"HDR-CWS {_dn(data, 'P-HDR-CWS')}", 1.9, "M-ANNO-TEXT", "end")
        sh.text(x_right, Y_CWR + 1.2, f"HDR-CWR {_dn(data, 'P-HDR-CWR')}", 1.9, "M-ANNO-TEXT", "end")
        A["HDR-CWS"] = (x_right - 40, Y_CWS)
        A["HDR-CWR"] = (x_right - 40, Y_CWR)
        tw = data["tower"]
        for i, x in enumerate(X, start=1):
            cx_in, cx_out = x - 13, x + 13
            sh.line(cx_in, Y_CWS, cx_in, Y_CWP + 5, CWS)
            sym.tee(sh, cx_in, Y_CWS, CWS)
            sym.strainer(sh, cx_in, Y_CWS - 8)
            sym.pump(sh, cx_in, Y_CWP, 5.0, 270, "M-EQPM-STBY" if i > nd else "M-EQPM")
            p = pumps.get(f"CWP-{i}")
            if p:
                sh.text(cx_in - 6.5, Y_CWP + 1.0, f"CWP-{i}", 2.4, "M-ANNO-TEXT", "end", bold=True)
                sh.text(cx_in - 6.5, Y_CWP - 2.4, f"{p['flow_m3s'] * 1000:.1f} L/s @ {p['head_m']:.1f} m", 1.9, "M-ANNO-TEXT", "end")
                sh.text(cx_in - 6.5, Y_CWP - 5.2, f"{p['motor_kw']:g} kW CS", 1.9, "M-ANNO-TEXT", "end")
            A[f"CWP-{i}"] = (cx_in, Y_CWP)
            sh.line(cx_in, Y_CWP - 5, cx_in, Y_CH1, CWS)
            sym.check(sh, cx_in, Y_CWP - 10)
            if controls:
                sym.control_valve(sh, cx_in, Y_CH1 + 6, motorised=True)
            else:
                sym.butterfly(sh, cx_in, Y_CH1 + 6)
            sh.line(cx_out, Y_CH1, cx_out, Y_CWR, CWR)
            sym.butterfly(sh, cx_out, Y_CH1 + 8)
            sym.tee(sh, cx_out, Y_CWR, CWR)
            _vlabel(sh, cx_out, Y_CH1 + 20, _dn(data, f"P-CH{i}-CO"), side=1)
            A[f"P-CH{i}-CI"] = (cx_in, Y_CH1 + 2)
            A[f"P-CH{i}-CO"] = (cx_out, Y_CH1 + 15)
        # towers
        for i, x in enumerate(X, start=1):
            stby = i > tw["duty_cells"]
            lay = "M-EQPM-STBY" if stby else "M-EQPM"
            sh.poly([(x - 18, Y_CT0), (x + 18, Y_CT0), (x + 14, Y_CT1), (x - 14, Y_CT1)], lay, True, fill="#ffffff")
            sh.circle(x, Y_CT1 + 3, 3.0, lay)
            sh.line(x - 9, Y_CT1 + 3, x + 9, Y_CT1 + 3, lay)
            sh.text(x, (Y_CT0 + Y_CT1) / 2 + 2, f"CT-{i}", 2.8, "M-ANNO-TEXT", "middle", bold=True)
            sh.text(x, (Y_CT0 + Y_CT1) / 2 - 2.5, f"{tw['q_rej_kw_each']:,.0f} kW", 1.9, "M-ANNO-TEXT", "middle")
            sh.text(x, (Y_CT0 + Y_CT1) / 2 - 5.5, f"R {tw['range_k']:.1f} K / A {tw['approach_k']:.1f} K", 1.7, "M-ANNO-TEXT", "middle")
            sh.line(x + 8, Y_CTD, x + 8, Y_CT1 - 4, CWR)
            sym.tee(sh, x + 8, Y_CTD, CWR)
            if controls:
                sym.control_valve(sh, x + 8, Y_CTD - 6, motorised=True)
            else:
                sym.butterfly(sh, x + 8, Y_CTD - 6)
            sh.line(x - 8, Y_CT0, x - 8, Y_CTC, CWS)
            sym.butterfly(sh, x - 8, Y_CT0 - 7)
            sym.tee(sh, x - 8, Y_CTC, CWS)
            A[f"CT-{i}"] = (x, (Y_CT0 + Y_CT1) / 2)
            A[f"P-CT{i}-I"] = (x + 8, Y_CTD - 6)
        A["CT"] = (X[0], (Y_CT0 + Y_CT1) / 2)
        sh.poly([(cl + 10, Y_CWR), (cl + 10, Y_CTD), (X[-1] + 8, Y_CTD)], CWR, lw=0.9)
        sh.poly([(X[-1] - 8, Y_CTC), (cl, Y_CTC), (cl, Y_CWS)], CWS, lw=0.9)
        sh.text(cl + 13.2, Y_CTD - 26, f"CWR main {_dn(data, 'P-CWR-MAIN')}", 2.0, "M-ANNO-TEXT", rot=90)
        sh.text(cl - 1.3, Y_CWS + 6, f"CWS main {_dn(data, 'P-CWS-MAIN')}", 2.0, "M-ANNO-TEXT", rot=90)
        A["CT-MU"] = (cl + 22, Y_CTC)
        if controls:  # tower bypass: CWR main to CWS main, holds the minimum condenser water temperature
            by = Y_CTC - 12
            sh.line(cl, by, cl + 10, by, BYP)
            sym.tee(sh, cl, by, CWS)
            sym.tee(sh, cl + 10, by, CWR)
            sym.control_valve(sh, cl + 5, by, vertical=False)
            A["CV-TBYP"] = (cl + 5, by)
        sym.flow_arrow(sh, X[-1] - 20, Y_CTD, 0, CWR)
        sym.flow_arrow(sh, cl, Y_CWS + 16, 270, CWS)
        sh.text(X[0] - 4, Y_CTD + 6, "COOLING TOWERS (ROOF)", 2.4, "M-ANNO-TEXT", bold=True)

    sh.text(x_left, (Y_CH1 + 16) if not water else Y_CTD + 16, "CHILLED WATER PLANT", 3.0, "M-ANNO-TEXT", bold=True)
    return sh, A


def _schematic_notes(model, data) -> list[str]:
    p = model["plant"]
    topo = {"variable_primary": "Variable primary flow with minimum-flow bypass",
            "constant_primary": "Constant primary flow with three-way coil valves",
            "primary_secondary": "Primary-secondary (decoupled) with variable-speed secondary pumps"}[p["topology"]]
    lines = [f"{topo}. {p['cooling'].capitalize()}-cooled {('absorption' if p.get('chiller_type') == 'absorption' else p['compressor'])} "
             f"chillers, {data['chillers']['n_duty']} duty + {data['chillers']['n_total'] - data['chillers']['n_duty']} standby.",
             f"Design temperatures: CHWS {p['chws_c']:g} / CHWR {p['chwr_c']:g} degC"
             + (f"; CWS {p['cws_c']:g} / CWR {p['cwr_c']:g} degC." if p['cooling'] == 'water' else "."),
             "Pipe sizes (DN) from the Darcy-Weisbach / Colebrook sizing in the Calculations tab; material "
             f"{model['piping']['material'].replace('_', ' ')}.",
             "Diagrammatic only: not to scale. Pipe IDs, tags and sizes match the calculations and the BOQ.",
             "Fittings and valves shown per branch as counted in the BOQ."]
    if p.get("thermal_storage"):
        lines.append("Thermal storage is part of the design but is not drawn on this schematic version.")
    if p.get("heat_recovery"):
        lines.append("Condenser heat recovery is part of the design but is not drawn on this schematic version.")
    if (data["chillers"].get("model") or {}).get("source") == "GENERIC_SAMPLE":
        lines.append("Equipment data: GENERIC_SAMPLE (illustrative, not a manufacturer's product).")
    return lines


def _legend(model, controls=False):
    lg = [("M-PIPE-CHWS", "Chilled-water supply"), ("M-PIPE-CHWR", "Chilled-water return")]
    if model["plant"]["cooling"] == "water":
        lg += [("M-PIPE-CWS", "Condenser-water supply"), ("M-PIPE-CWR", "Condenser-water return")]
    lg += [("M-PIPE-BYPS", "Bypass / decoupler"), ("sym:pump", "Pump"), ("sym:butterfly", "Isolation valve"),
           ("sym:check", "Check valve"), ("sym:strainer", "Strainer"), ("sym:cv", "Control valve"),
           ("sym:tee", "Connection (tee)"), ("M-EQPM-STBY", "Standby equipment")]
    if controls:
        lg += [("sym:mv", "Motorised isolation valve"), ("sym:bubble", "Instrument (tag)"),
               ("M-CTRL-SGNL", "Control network / signal")]
    return lg


# ------------------------------------------------------------------------------------------------
# Control schematic overlay
# ------------------------------------------------------------------------------------------------
def control_overlay(sh: Sheet, A: dict, devices: list[dict], model: dict):
    """Instrument bubbles at their anchors plus the plant controller and its network."""
    placed: dict[str, int] = {}
    bx0, by0, bx1, by1 = sh.bounds()
    ctl_x, ctl_y = bx0, by0 - 34
    sh.rect(ctl_x, ctl_y, 70, 16, "M-INST", fill="#ffffff")
    sh.text(ctl_x + 35, ctl_y + 9.5, "PLANT CONTROLLER (BMS-1)", 2.4, "M-ANNO-TEXT", "middle", bold=True)
    sh.text(ctl_x + 35, ctl_y + 4.5, f"BACnet/IP - {model['brands'].get('bms', 'generic_bacnet').replace('_', ' ')}",
            1.9, "M-ANNO-TEXT", "middle")
    bus_y = ctl_y + 8
    sh.line(ctl_x + 70, bus_y, bx1, bus_y, "M-CTRL-SGNL")
    sh.text(bx1, bus_y + 1.2, "BACnet MS/TP / IP trunk to chiller controllers and drives", 1.9, "M-ANNO-TEXT", "end")
    oa = (bx1 - 30, by1 - 14)
    for d in devices:
        kind, tag, at = d["kind"], d["tag"], d["at"]
        if kind in ("CV", "MV"):  # valves are drawn as symbols on the schematic: add the tag where it is missing
            if tag in A and tag != "CV-TBYP":
                continue  # already labelled by the schematic (CV-BYP, CV-AHU-n)
            if tag == "CV-TBYP" and tag in A:
                x, y = A[tag]
                sh.text(x - 8, y + 1.0, "CV-TBYP", 1.7, "M-INST", "end")
                sh.text(x - 8, y - 2.0, "tower bypass", 1.6, "M-INST", "end")
                continue
            if at in A:
                x, y = A[at] if not at.startswith("P-CT") else A[at]
                sh.text(x - 8.5, y - 0.8, tag, 1.6, "M-INST", "end")
            continue
        if kind == "CH":
            if at in A:
                x, y = A[at]
                sh.line(x + 22, y, x + 26, y, "M-CTRL-SGNL")
                sh.line(x + 26, y, x + 26, bus_y, "M-CTRL-SGNL")
                sh.text(x + 27, y - 3, "BACnet", 1.6, "M-INST")
            continue
        if kind in ("VFD", "MS"):
            if at == "CT":
                grp = d["group"]
                if grp in A:
                    x, y = A[grp]
                    sh.rect(x + 7, y + 11, 8, 4.4, "M-INST", fill="#ffffff")
                    sh.text(x + 11, y + 13.2, "VSD", 1.6, "M-INST", "middle", "middle", bold=True)
                continue
            if at not in A:
                continue
            x, y = A[at]
            vx, vy = (x - 13, y + 10) if at.startswith("CWP") else (x - 13, y - 10)
            sh.rect(vx - 4, vy - 2.2, 8, 4.4, "M-INST", fill="#ffffff")
            sh.text(vx, vy, "VSD" if kind == "VFD" else "MS", 1.6, "M-INST", "middle", "middle", bold=True)
            sh.line(vx + 4, vy, x - 3.5 if vy > y else x - 3.5, y + (3.5 if vy > y else -3.5), "M-CTRL-SGNL")
            continue
        # bubbles
        if at == "OA":
            anchor = oa
            oa = (oa[0] + 10, oa[1])
            x, y = anchor
            sym.bubble(sh, x, y, kind, tag.split("-")[-1])
            continue
        if at == "CT":
            anchor = A.get(d["group"]) if d["group"] in A else A.get("CT-MU")
            if anchor and d["group"] in A:  # vibration switch at its own cell
                x, y = anchor
                sym.bubble(sh, x - 11, y + 13, kind, tag.split("-")[-1])
                continue
        else:
            anchor = A.get(at + ":dp") if kind == "DPT" else A.get(at)
        if not anchor:
            continue
        k = placed.get(at, 0)
        placed[at] = k + 1
        x, y = anchor
        side = -1 if at.startswith("P-CH") and at.endswith("-CO") else 1
        bx_, by_ = x + side * (9 + 8 * k), y + 8
        sh.line(x, y, bx_ - side * 2.6, by_ - 2.6, "M-INST")
        sym.bubble(sh, bx_, by_, kind, tag.split("-")[-1])


# ------------------------------------------------------------------------------------------------
# Plant room plan
# ------------------------------------------------------------------------------------------------
def plan(model: dict, data: dict, area_w: float, area_h: float, force_scale: int | None = None) -> tuple[Sheet, int]:
    lay = plantroom.layout(model, data)
    room = lay["room"]
    # choose the largest standard scale that fits (metres -> mm on paper: 1000 / scale)
    margin = 30.0
    scale = STD_SCALES[-1]
    for s in STD_SCALES:
        k = 1000.0 / s
        if room["w"] * k + 2 * margin <= area_w and room["d"] * k + 2 * margin <= area_h:
            scale = s
            break
    if force_scale:
        scale = force_scale
    k = 1000.0 / scale
    sh = Sheet("tmp", "tmp")
    with sh.view(k, 0, 0, 1.0):
        wt = plantroom.WALL_M
        sh.rect(-wt, -wt, room["w"] + 2 * wt, room["d"] + 2 * wt, "A-WALL")
        sh.rect(0, 0, room["w"], room["d"], "A-WALL")
        for c in lay["clearances"]:
            sh.rect(c["x"], c["y"], c["L"], c["W"], "M-EQPM-CLRN")
            sh.line(c["x"], c["y"], c["x"] + c["L"], c["y"] + c["W"], "M-EQPM-CLRN")
            sh.text(c["x"] + c["L"] / 2, c["y"] + c["W"] / 2, c["label"].upper(), 1.8, "M-ANNO-TEXT", "middle",
                    "middle", rot=90 if c["W"] > c["L"] else 0)
        for hd in lay["headers"]:
            sh.line(hd["x0"], hd["y"], hd["x1"], hd["y"], "M-PIPE-CHWS" if hd["id"] == "chw" else "M-PIPE-CWS", lw=0.7)
            sh.text(hd["x1"] + 0.15, hd["y"], hd["label"], 1.8, "M-ANNO-TEXT", "start", "middle")
        for it in lay["items"]:
            L = "M-EQPM-STBY" if it.get("standby") else "M-EQPM"
            if it["kind"] in ("tank", "separator"):
                r = it["L"] / 2
                sh.circle(it["x"] + r, it["y"] + r, r, L)
                sh.text(it["x"] + r, it["y"] - 0.15, it["tag"], 1.8, "M-ANNO-TEXT", "middle", "top", bold=True)
                continue
            sh.rect(it["x"], it["y"], it["L"], it["W"], L, fill="#ffffff")
            cx, cy = it["x"] + it["L"] / 2, it["y"] + it["W"] / 2
            if it["kind"] == "chiller":
                sh.text(cx, cy + 0.25, it["tag"], 3.0, "M-ANNO-TEXT", "middle", "middle", bold=True)
                sh.text(cx, cy - 0.35, f"{it['L']:.1f} x {it['W']:.1f} m", 1.8, "M-ANNO-TEXT", "middle", "middle")
                if it.get("weight_kg"):
                    sh.text(cx, cy - 0.75, f"{it['weight_kg']:,} kg op.", 1.6, "M-ANNO-TEXT", "middle", "middle")
            elif it["kind"] == "pump":
                sh.circle(cx, it["y"] + it["W"] * 0.75, min(it["L"], it["W"]) * 0.3, L)
                sh.text(cx, it["y"] - 0.25, it["tag"], 1.8, "M-ANNO-TEXT", "middle", "top", rot=0)
            else:
                sh.text(cx, cy, it["tag"], 1.8, "M-ANNO-TEXT", "middle", "middle", bold=True,
                        rot=90 if it["W"] > it["L"] * 1.5 else 0)
        # aisle
        ay = lay["aisle_y"]
        sh.text(room["w"] / 2, ay + lay["aisle_m"] / 2, f"ACCESS AISLE {lay['aisle_m']} m", 2.0, "M-ANNO-TEXT",
                "middle", "middle")
        # dimensions
        sh.dim_h(0, room["w"], room["d"] + wt, 1.0, f"{room['w'] * 1000:,.0f}", h=2.2)
        sh.dim_v(0, room["d"], -wt, -1.0, f"{room['d'] * 1000:,.0f}", h=2.2)
        chs = [i for i in lay["items"] if i["kind"] == "chiller"]
        if len(chs) > 1:
            sh.dim_h(chs[0]["x"], chs[1]["x"], chs[0]["y"] - 0.2, -0.5, f"{(chs[1]['x'] - chs[0]['x']) * 1000:,.0f}", h=1.8)
        sh.text(0, -1.6, f"PLANT ROOM {room['w']:.1f} x {room['d']:.1f} m, clear height {room['h']:.1f} m "
                f"({room['w'] * room['d']:.0f} m2)" + (" - outdoor chiller yard" if lay["outdoor"] else ""),
                2.6, "M-ANNO-TEXT", bold=True)
    return sh, scale


# ------------------------------------------------------------------------------------------------
# Riser
# ------------------------------------------------------------------------------------------------
def riser(model: dict, data: dict) -> Sheet:
    sh = Sheet("tmp", "tmp")
    lv = plantroom.levels(model, data)
    water = model["plant"]["cooling"] == "water"
    LH = 34.0  # paper height per level (diagram)
    nlev = lv["n_levels"]
    fh = lv["floor_height_m"]
    x_s, x_r = 104.0, 118.0
    cells = int(data["tower"].get("cells", 0)) if water else 0
    xw1 = max(300.0, 272 + cells * 24 + 10)
    top_y = (nlev + 1) * LH
    for L in range(0, nlev + 2):
        y = L * LH
        sh.line(0, y, xw1, y, "A-GRID")
        name = "PLANT ROOM" if L == 0 else ("ROOF" if L == nlev + 1 else f"LEVEL {L}")
        sh.text(0, y + 1.5, name, 2.6, "M-ANNO-TEXT", bold=True)
        sh.text(0, y - 3.6, f"+{L * fh:.2f} m", 2.0, "M-ANNO-TEXT")
    sh.rect(44, 4, 48, 20, "M-EQPM", fill="#ffffff")
    sh.text(68, 15, "CHILLER PLANT", 2.4, "M-ANNO-TEXT", "middle", bold=True)
    ch = data["chillers"]
    sh.text(68, 10, f"{ch['n_duty']} + {ch['n_total'] - ch['n_duty']} x {ch.get('capacity_each_kw', 0):,.0f} kW",
            2.0, "M-ANNO-TEXT", "middle")
    ahus = [a["id"] for a in data["topology"]["components"] if a["type"] == "ahu"]
    lv_of = {x["ahu"]: x["level"] for x in lv["ahus"]}
    max_lv = max(lv_of.values()) if lv_of else 1
    y_top = max_lv * LH + 15
    sh.line(92, 18, x_s, 18, "M-PIPE-CHWS")
    sh.line(x_s, 18, x_s, y_top, "M-PIPE-CHWS", lw=0.8)
    sh.line(92, 10, x_r, 10, "M-PIPE-CHWR")
    sh.line(x_r, 10, x_r, y_top - 6, "M-PIPE-CHWR", lw=0.8)
    sh.text(x_s - 1.4, 22, f"CHWS {_dn(data, 'P-CHWS-MAIN')}", 2.0, "M-ANNO-TEXT", "start", "base", rot=90)
    sh.text(x_r + 3.4, 22, f"CHWR {_dn(data, 'P-CHWR-MAIN')}", 2.0, "M-ANNO-TEXT", "start", "base", rot=90)
    count_at: dict[int, int] = {}
    for k, aid in enumerate(ahus, start=1):
        L = lv_of.get(aid, 1)
        j = count_at.get(L, 0)
        count_at[L] = j + 1
        y = L * LH + 10
        ax = 150 + j * 50
        sh.line(x_s, y + 5, ax - 9, y + 5, "M-PIPE-CHWS")
        sh.line(x_r, y - 1, ax + 9, y - 1, "M-PIPE-CHWR")
        sym.tee(sh, x_s, y + 5, "M-PIPE-CHWS")
        sym.tee(sh, x_r, y - 1, "M-PIPE-CHWR")
        sh.line(ax - 9, y + 5, ax - 9, y + 3, "M-PIPE-CHWS")
        sh.line(ax + 9, y - 1, ax + 9, y + 1, "M-PIPE-CHWR")
        sym.coil(sh, ax, y + 2, 22, 10)
        sh.text(ax, y + 9, aid, 2.2, "M-ANNO-TEXT", "middle", bold=True)
        sh.text(ax, y - 6, f"branch {_dn(data, 'P-' + aid.replace('-', '') + '-S')}", 1.8, "M-ANNO-TEXT", "middle")
        if k > 1:
            sh.text(x_s - 1.4, y - 14, _dn(data, f"P-CHWS-S{k}"), 1.8, "M-ANNO-TEXT", "start", "base", rot=90)
    if water:
        ry = (nlev + 1) * LH
        xc0, xc1 = 240.0, 252.0
        tw = data["tower"]
        cells = int(tw["cells"])
        txs = [272 + i * 24 for i in range(cells)]
        sh.line(92, 20, xc0, 20, "M-PIPE-CWR")
        sh.line(xc0, 20, xc0, ry + 26, "M-PIPE-CWR", lw=0.8)
        sh.line(xc0, ry + 26, txs[-1] + 4, ry + 26, "M-PIPE-CWR", lw=0.8)
        sh.line(92, 6, xc1, 6, "M-PIPE-CWS")
        sh.line(xc1, 6, xc1, ry + 2, "M-PIPE-CWS", lw=0.8)
        sh.line(xc1, ry + 2, txs[-1] - 4, ry + 2, "M-PIPE-CWS", lw=0.8)
        sh.text(xc0 - 1.4, 30, f"CWR {_dn(data, 'P-CWR-MAIN')}", 2.0, "M-ANNO-TEXT", "start", "base", rot=90)
        sh.text(xc1 + 3.4, 30, f"CWS {_dn(data, 'P-CWS-MAIN')}", 2.0, "M-ANNO-TEXT", "start", "base", rot=90)
        for i, tx in enumerate(txs, start=1):
            lay = "M-EQPM-STBY" if i > tw["duty_cells"] else "M-EQPM"
            sh.poly([(tx - 9, ry + 5), (tx + 9, ry + 5), (tx + 7, ry + 20), (tx - 7, ry + 20)], lay, True, fill="#ffffff")
            sh.text(tx, ry + 11, f"CT-{i}", 2.0, "M-ANNO-TEXT", "middle", bold=True)
            sh.line(tx + 4, ry + 26, tx + 4, ry + 20, "M-PIPE-CWR")
            sh.line(tx - 4, ry + 2, tx - 4, ry + 5, "M-PIPE-CWS")
            sym.tee(sh, tx + 4, ry + 26, "M-PIPE-CWR")
            sym.tee(sh, tx - 4, ry + 2, "M-PIPE-CWS")
        sh.text(txs[0] - 9, ry + 30, "COOLING TOWERS ON ROOF", 2.2, "M-ANNO-TEXT", bold=True)
    sh.text(0, top_y + 40, "RISER DIAGRAM", 3.0, "M-ANNO-TEXT", bold=True)
    return sh


# ------------------------------------------------------------------------------------------------
# Schedules
# ------------------------------------------------------------------------------------------------
def table(sh: Sheet, x: float, y: float, title: str, head: list[str], widths: list[float], rows: list[list],
          h: float = 2.2) -> float:
    """Draw a table with its top-left at (x, y). Returns the y of its bottom edge."""
    rh = h * 2.4
    tw = sum(widths)
    sh.text(x, y + 2, title, 3.0, "M-ANNO-TEXT", bold=True)
    yy = y
    sh.rect(x, yy - rh, tw, rh, "M-ANNO-TABL", fill="#eeeeee")
    cx = x
    for w, t in zip(widths, head):
        sh.text(cx + 1.2, yy - rh + (rh - h) / 2, t, h * 0.9, "M-ANNO-TABL", bold=True)
        cx += w
    yy -= rh
    for r in rows:
        sh.line(x, yy - rh, x + tw, yy - rh, "M-ANNO-TABL")
        cx = x
        for w, v in zip(widths, r):
            s = v if isinstance(v, str) else (f"{v:,.1f}" if isinstance(v, float) else str(v))
            right = isinstance(v, (int, float)) and not isinstance(v, bool)
            sh.text(cx + (w - 1.2 if right else 1.2), yy - rh + (rh - h) / 2, s, h, "M-ANNO-TABL",
                    "end" if right else "start")
            cx += w
        yy -= rh
    cx = x
    for w in widths:
        sh.line(cx, y, cx, yy, "M-ANNO-TABL")
        cx += w
    sh.line(cx, y, cx, yy, "M-ANNO-TABL")
    sh.line(x, y, x + tw, y, "M-ANNO-TABL")
    sh.line(x, yy, x + tw, yy, "M-ANNO-TABL")
    return yy


def schedules(model: dict, data: dict) -> Sheet:
    sh = Sheet("tmp", "tmp")
    ch = data["chillers"]
    m = ch.get("model") or {}
    p = model["plant"]
    fl = data["flows"]
    dim = m.get("dimensions_m") or {}
    el = m.get("electrical") or {}
    rows = []
    for i in range(1, int(ch["n_total"]) + 1):
        cap = ch.get("capacity_each_kw", 0)
        rows.append([f"CH-{i}", "Standby" if i > ch["n_duty"] else "Duty", m.get("model_id", "-"), f"{cap:,.0f}",
                     f"{cap / KW_PER_TR:,.0f}", f"{p['chws_c']:g}/{p['chwr_c']:g}", round(fl["chw_each"] * 1000, 1),
                     m.get("evap_dp_kpa", "-"),
                     f"{p['cws_c']:g}/{p['cwr_c']:g}" if p["cooling"] == "water" else "air",
                     round(fl["cw_each"] * 1000, 1) if p["cooling"] == "water" else "-",
                     f"{ch.get('input_kw_each', 0):,.0f}", f"{ch.get('iplv', 0):.3f}",
                     f"{dim.get('L', '-')} x {dim.get('W', '-')} x {dim.get('H', '-')}",
                     f"{m['operating_weight_kg']:,}" if m.get("operating_weight_kg") else "-", f"{el.get('voltage', '-')}V/{el.get('phase', '-')}ph/{el.get('hz', '-')}Hz",
                     m.get("source", "-")])
    y = table(sh, 0, 0, "CHILLER SCHEDULE", ["Tag", "Duty", "Model", "kW", "TR", "CHW in/out C", "CHW L/s", "Evap kPa",
                                               "CW C", "CW L/s", "Input kW", "IPLV kW/TR", "L x W x H m", "Op. kg",
                                               "Supply", "Data source"],
              [14, 16, 32, 14, 12, 22, 16, 16, 16, 14, 16, 20, 26, 14, 26, 32], rows)
    prow = []
    for pp in data["pumps"]["list"]:
        vs = "Variable (VSD)" if pp["role"] in ("primary_variable", "secondary_variable") else "Constant"
        prow.append([pp["tag"], pp["role"].replace("_", " "), "Standby" if pp.get("standby") else "Duty",
                     round(pp["flow_m3s"] * 1000, 1), round(pp["head_m"], 1), round(pp["shaft_kw"], 1),
                     f"{pp['motor_kw']:g}", round(pp["elec_kw"], 1), vs])
    y = table(sh, 0, y - 14, "PUMP SCHEDULE", ["Tag", "Service", "Duty", "Flow L/s", "Head m", "Shaft kW", "Motor kW",
                                               "Input kW", "Speed control"],
              [18, 34, 16, 18, 16, 18, 18, 18, 30], prow)
    if p["cooling"] == "water":
        tw = data["tower"]
        trow = [[f"CT-{i}", "Standby" if i > tw["duty_cells"] else "Duty", round(tw["q_rej_kw_each"], 0),
                 round(tw["flow_m3s_each"] * 1000, 1), f"{p['cwr_c']:g}/{p['cws_c']:g}", round(tw["range_k"], 1),
                 round(tw["approach_k"], 1), model["project"]["location"]["design_wb_c"], round(tw["fan_kw_each"], 1)]
                for i in range(1, int(tw["cells"]) + 1)]
        y = table(sh, 0, y - 14, "COOLING TOWER SCHEDULE", ["Tag", "Duty", "Rejection kW", "Flow L/s", "In/out C",
                                                            "Range K", "Approach K", "Design WB C", "Fan kW"],
                  [16, 16, 24, 18, 18, 16, 18, 20, 16], trow)
    aux = data["aux"]
    vrow = [["CV-BYP" if "BYP" in [c["id"] for c in data["topology"]["components"]] else "-", "Minimum-flow bypass",
             _dn(data, "P-BYP-1") or "-", round(aux["bypass_valve"]["kv"], 1), round(aux["bypass_valve"]["cv"], 1)]]
    for c in data["topology"]["components"]:
        if c["type"] == "ahu":
            vrow.append([c.get("valve_tag", ""), f"{c['id']} coil ({'3-way' if c.get('valve') == '3way' else '2-way'})",
                         _dn(data, f"P-{c['id'].replace('-', '')}-S"), "-", "-"])
    y = table(sh, 0, y - 14, "CONTROL VALVE SCHEDULE", ["Tag", "Duty", "Size", "Kvs", "Cv"], [22, 50, 16, 16, 16], vrow)
    et = aux["expansion_tank"]
    arow = [["ET-1", "Diaphragm expansion tank", f"{et['volume_l']:.0f} L", f"pre-charge {et['p1_kpa_abs'] - 101.3:.0f} kPa(g)"],
            ["AS-1", "Air and dirt separator", f"DN{aux['air_separator_dn']}", "on CHW return main"]]
    if p["cooling"] == "water" and aux.get("makeup"):
        arow.append(["WT-1", "Condenser water treatment", f"make-up {aux['makeup']['makeup_m3h']:.1f} m3/h",
                     f"blowdown {aux['makeup']['blowdown_m3h']:.2f} m3/h"])
    y = table(sh, 0, y - 14, "ANCILLARY SCHEDULE", ["Tag", "Item", "Size", "Notes"], [16, 50, 34, 60], arow)
    # pipe summary by DN and service
    from collections import defaultdict
    agg = defaultdict(float)
    for pp in data["topology"]["pipes"]:
        r = data["pipes"].get(pp["id"])
        if r:
            agg[(pp["loop"], r["dn"])] += pp["length_m"]
    prow2 = [[loop.upper(), f"DN{dn}", round(L, 1)] for (loop, dn), L in sorted(agg.items())]
    y = table(sh, 0, y - 14, "PIPE LENGTH SUMMARY (FROM TOPOLOGY, EXCLUDING WASTE)", ["Loop", "Size", "Length m"],
              [16, 18, 22], prow2)
    return sh


# ------------------------------------------------------------------------------------------------
# Assemble
# ------------------------------------------------------------------------------------------------
def build_all(model: dict, data: dict, revisions: list[dict] | None = None, version: str = "",
              only: list[str] | None = None, devices: list[dict] | None = None) -> list[Sheet]:
    from ..controls import instruments as ins

    st = settings(model)
    size = st.get("sheet_size") or "A1"
    if size not in SHEETS:
        size = "A1"
    revisions = revisions or []
    rev = revisions[-1]["label"] if revisions else "-"
    sample = (data["chillers"].get("model") or {}).get("source") == "GENERIC_SAMPLE"
    info = {"date": _dt.date.today().isoformat(), "rev": rev, "sample": sample, "version": version}
    if devices is None:
        devices = ins.build(model["plant"], data["topology"], data["chillers"]["n_duty"], data["chillers"]["n_total"])
    enabled = st.get("sheets") or [c for c, _ in SHEET_DEFS]
    defs = [(c, t) for c, t in SHEET_DEFS if c in enabled and (only is None or c in only or sheet_number(model, c) in only)]
    total = len([c for c, _ in SHEET_DEFS if c in enabled])
    out = []
    for code, title in defs:
        idx = [c for c, _ in SHEET_DEFS if c in enabled].index(code) + 1
        sh = Sheet(sheet_number(model, code), title, size)
        if code == "M-101":
            # scale is known only after the content area is known: frame first with a placeholder
            probe = Sheet("p", "p", size)
            areas = frame(probe, model, info, revisions, idx, total)
            cw, chh = areas["content"][2], areas["content"][3]
            content, scale = plan(model, data, cw, chh)
            # the plan must print at exactly 1:scale: step to the next standard scale until labels fit too
            while True:
                bx0, by0, bx1, by1 = content.bounds()
                if (bx1 - bx0 <= cw and by1 - by0 <= chh) or scale >= STD_SCALES[-1]:
                    break
                scale = next(x for x in STD_SCALES if x > scale)
                content, scale = plan(model, data, cw, chh, force_scale=scale)
            sh.scale = f"1:{scale}"
            areas = frame(sh, model, info, revisions, idx, total)
            sh.place(content, *areas["content"], max_scale=1.0)
            lay = plantroom.layout(model, data)
            key = [f"{it['tag']}: {it['label']}" for it in lay["items"] if it["kind"] not in ("chiller", "pump")]
            _notes_block(sh, areas["notes"], lay["notes"] + ["Equipment key - " + "; ".join(key) + "."] + [
                "Dimensions in millimetres. Print at 100 % on the sheet size shown for the stated scale.",
                "Cooling towers are on the roof (see riser diagram)." if model["plant"]["cooling"] == "water" else
                "Air-cooled chillers: allow the manufacturer's airflow clearances around the chiller yard."])
        else:
            sh.scale = "-" if code == "M-401" else "NTS"
            areas = frame(sh, model, info, revisions, idx, total)
            if code == "M-001":
                content, _ = schematic(model, data)
                notes, legend = _schematic_notes(model, data), _legend(model)
            elif code == "M-301":
                content, A = schematic(model, data, controls=True)
                control_overlay(content, A, devices, model)
                notes = ["Field devices are tagged as in the points list; the plant controller and network are shown "
                         "diagrammatically.", "Chiller controllers connect over BACnet (gateway where needed); pumps and "
                         "tower fans on VSD report speed, status, fault and power.",
                         f"{len(devices)} devices; see the Controls tab for the points list, sequences and controller "
                         "sizing.", "Not to scale."]
                legend = _legend(model, controls=True)
            elif code == "M-201":
                content = riser(model, data)
                lv = plantroom.levels(model, data)
                notes = [f"Levels at {lv['floor_height_m']:g} m spacing over the {lv['static_height_m']:g} m static height; "
                         "AHUs are spread over the levels with the index AHU at the top unless a level is entered "
                         "for the AHU.", "Riser sizes are the main segment sizes from the pipe sizing.", "Not to scale."]
                legend = _legend(model)[:4]
            else:
                content = schedules(model, data)
                notes = ["Schedules are generated from the calculations; edit the design, not this sheet.",
                         "Data source column shows GENERIC_SAMPLE until real catalogue or AHRI data is imported."]
                legend = None
            n0 = len(sh.entities)
            sh.place(content, *areas["content"], max_scale=1.6)
            small = min((e["h"] for e in sh.entities[n0:] if e["t"] == "text"), default=3)
            if small < WARN_TEXT_MM:
                notes = notes + [f"Smallest lettering on this sheet is {small:.1f} mm: print on a larger sheet for "
                                 "readability (A1 or A0 recommended)."]
            _notes_block(sh, areas["notes"], notes, legend)
            sh.notes = notes
        out.append(sh)
    return out


def index(model: dict, data: dict) -> list[dict]:
    st = settings(model)
    enabled = st.get("sheets") or [c for c, _ in SHEET_DEFS]
    return [{"code": c, "number": sheet_number(model, c), "title": t, "size": st.get("sheet_size") or "A1"}
            for c, t in SHEET_DEFS if c in enabled]
