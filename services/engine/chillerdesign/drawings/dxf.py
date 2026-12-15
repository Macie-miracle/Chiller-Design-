"""DXF writer (AutoCAD R12 / AC1009 ASCII), the most widely readable DXF version.

Coordinates are sheet millimetres (1 drawing unit = 1 mm on paper): the sheet, border and title block sit at
the origin exactly as printed. For to-scale sheets the scale is in the title block; multiply by the scale
factor for real-world dimensions. Layers follow the ISO 13567-style standard in ``canvas.LAYERS``.
"""
from __future__ import annotations

from .canvas import LAYERS, Sheet

_LTYPES = {
    "CONTINUOUS": ("Solid line", []),
    "DASHED": ("Dashed __ __ __", [6.0, -2.0]),
    "HIDDEN": ("Hidden _ _ _", [3.0, -1.5]),
    "CENTER": ("Center ____ _ ____", [8.0, -2.0, 1.0, -2.0]),
}


def _ltype(layer: str) -> str:
    d = LAYERS[layer]["dash"]
    if not d:
        return "CONTINUOUS"
    if len(d) == 4:
        return "CENTER"
    return "DASHED" if d[0] >= 5 else "HIDDEN"


def _text(s: str) -> str:
    return s.replace("°", "%%d").replace("±", "%%p").replace("ø", "%%c").replace("\n", " ")


class _W:
    def __init__(self):
        self.parts: list[str] = []

    def __call__(self, code: int, value) -> None:
        if isinstance(value, float):
            value = f"{value:.4f}".rstrip("0").rstrip(".") if value != 0 else "0.0"
        self.parts.append(f"{code:>3}\n{value}")

    def text(self) -> str:
        return "\n".join(self.parts) + "\n"


def sheet_dxf(sh: Sheet) -> str:
    w = _W()
    used = sorted({e["layer"] for e in sh.entities} | {"0"})
    # HEADER
    w(0, "SECTION"); w(2, "HEADER")
    w(9, "$ACADVER"); w(1, "AC1009")
    w(9, "$INSBASE"); w(10, 0.0); w(20, 0.0); w(30, 0.0)
    w(9, "$EXTMIN"); w(10, 0.0); w(20, 0.0); w(30, 0.0)
    w(9, "$EXTMAX"); w(10, float(sh.w)); w(20, float(sh.h)); w(30, 0.0)
    w(9, "$LIMMIN"); w(10, 0.0); w(20, 0.0)
    w(9, "$LIMMAX"); w(10, float(sh.w)); w(20, float(sh.h))
    w(9, "$LTSCALE"); w(40, 1.0)
    w(9, "$MEASUREMENT"); w(70, 1)
    w(0, "ENDSEC")
    # TABLES
    w(0, "SECTION"); w(2, "TABLES")
    w(0, "TABLE"); w(2, "LTYPE"); w(70, len(_LTYPES))
    for name, (desc, pat) in _LTYPES.items():
        w(0, "LTYPE"); w(2, name); w(70, 0); w(3, desc); w(72, 65); w(73, len(pat))
        w(40, float(sum(abs(p) for p in pat)))
        for p in pat:
            w(49, float(p))
    w(0, "ENDTAB")
    w(0, "TABLE"); w(2, "LAYER"); w(70, len(used))
    for name in used:
        L = LAYERS.get(name)
        w(0, "LAYER"); w(2, name); w(70, 0); w(62, L["aci"] if L else 7); w(6, _ltype(name) if L else "CONTINUOUS")
    w(0, "ENDTAB")
    w(0, "TABLE"); w(2, "STYLE"); w(70, 1)
    w(0, "STYLE"); w(2, "STANDARD"); w(70, 0); w(40, 0.0); w(41, 1.0); w(50, 0.0); w(71, 0); w(42, 2.5)
    w(3, "txt"); w(4, "")
    w(0, "ENDTAB")
    w(0, "ENDSEC")
    # BLOCKS (empty, required by some readers)
    w(0, "SECTION"); w(2, "BLOCKS"); w(0, "ENDSEC")
    # ENTITIES
    w(0, "SECTION"); w(2, "ENTITIES")
    for e in sh.entities:
        lay = e["layer"]
        t = e["t"]
        if t == "line":
            (x1, y1), (x2, y2) = e["p"]
            w(0, "LINE"); w(8, lay); w(10, float(x1)); w(20, float(y1)); w(30, 0.0)
            w(11, float(x2)); w(21, float(y2)); w(31, 0.0)
        elif t == "poly":
            pts = e["p"]
            if e.get("fill") is True and len(pts) in (3, 4):
                # filled triangle/quad: SOLID (vertex order 1-2-4-3)
                p = pts + [pts[-1]] if len(pts) == 3 else [pts[0], pts[1], pts[3], pts[2]]
                w(0, "SOLID"); w(8, lay)
                for i, (x, y) in enumerate(p):
                    w(10 + i, float(x)); w(20 + i, float(y)); w(30 + i, 0.0)
                continue
            w(0, "POLYLINE"); w(8, lay); w(66, 1); w(10, 0.0); w(20, 0.0); w(30, 0.0)
            w(70, 1 if e.get("closed") else 0)
            for x, y in pts:
                w(0, "VERTEX"); w(8, lay); w(10, float(x)); w(20, float(y)); w(30, 0.0)
            w(0, "SEQEND"); w(8, lay)
        elif t == "circle":
            w(0, "CIRCLE"); w(8, lay); w(10, float(e["c"][0])); w(20, float(e["c"][1])); w(30, 0.0); w(40, float(e["r"]))
        elif t == "arc":
            w(0, "ARC"); w(8, lay); w(10, float(e["c"][0])); w(20, float(e["c"][1])); w(30, 0.0); w(40, float(e["r"]))
            w(50, float(e["a0"])); w(51, float(e["a1"]))
        elif t == "text":
            x, y = e["p"]
            h = float(e["h"])
            ha = {"start": 0, "middle": 1, "end": 2}[e["anchor"]]
            va = {"base": 0, "middle": 2, "top": 3}[e["valign"]]
            w(0, "TEXT"); w(8, lay); w(10, float(x)); w(20, float(y)); w(30, 0.0); w(40, h); w(1, _text(e["s"]))
            if e.get("rot"):
                w(50, float(e["rot"]))
            if ha or va:
                w(72, ha); w(11, float(x)); w(21, float(y)); w(31, 0.0); w(73, va)
    w(0, "ENDSEC")
    w(0, "EOF")
    return w.text()

