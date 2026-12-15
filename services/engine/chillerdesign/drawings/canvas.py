"""Drawing objects shared by every output format.

A :class:`Sheet` holds entities in **paper millimetres** with the origin at the bottom-left corner of the
sheet (CAD and PDF convention). Builders may draw in their own units inside a :meth:`Sheet.view`, which
scales and offsets coordinates onto the paper; text heights are paper millimetres unless the view says
otherwise. The SVG, PDF and DXF writers all read the same entity list, so the three outputs match.

Text height ``h`` is the cap height (as in CAD). The font size used by SVG and PDF is ``h / CAP``.
"""
from __future__ import annotations

import math
from contextlib import contextmanager
from dataclasses import dataclass, field

from .metrics import text_width

CAP = 0.718  # Helvetica cap height / em

# ISO 216 sheet sizes, landscape (width, height) in mm
SHEETS = {"A0": (1189, 841), "A1": (841, 594), "A2": (594, 420), "A3": (420, 297), "A4": (297, 210)}

# Layer standard: ISO 13567-style names (agent - element - presentation). Colour is the AutoCAD Colour Index used
# in DXF; rgb is used in SVG/PDF; lw is the pen width in mm; dash is a pattern in mm (None = continuous).
LAYERS = {
    "G-ANNO-BORD": {"aci": 7, "rgb": (0, 0, 0), "lw": 0.5, "dash": None, "desc": "Sheet border"},
    "G-ANNO-TTLB": {"aci": 7, "rgb": (0, 0, 0), "lw": 0.25, "dash": None, "desc": "Title block and revision table"},
    "G-ANNO-TEXT": {"aci": 7, "rgb": (20, 20, 20), "lw": 0.18, "dash": None, "desc": "General notes and legends"},
    "M-ANNO-TEXT": {"aci": 7, "rgb": (20, 20, 20), "lw": 0.18, "dash": None, "desc": "Mechanical labels and tags"},
    "M-ANNO-DIMS": {"aci": 8, "rgb": (90, 90, 90), "lw": 0.18, "dash": None, "desc": "Dimensions"},
    "M-ANNO-TABL": {"aci": 7, "rgb": (60, 60, 60), "lw": 0.18, "dash": None, "desc": "Schedules and tables"},
    "M-EQPM": {"aci": 7, "rgb": (0, 0, 0), "lw": 0.35, "dash": None, "desc": "Equipment"},
    "M-EQPM-STBY": {"aci": 8, "rgb": (80, 80, 80), "lw": 0.35, "dash": (3.0, 1.5), "desc": "Standby equipment"},
    "M-EQPM-CLRN": {"aci": 9, "rgb": (150, 150, 150), "lw": 0.18, "dash": (2.0, 1.5), "desc": "Service clearances"},
    "M-PIPE-CHWS": {"aci": 5, "rgb": (31, 95, 200), "lw": 0.5, "dash": None, "desc": "Chilled-water supply"},
    "M-PIPE-CHWR": {"aci": 4, "rgb": (0, 150, 190), "lw": 0.5, "dash": (6.0, 2.0), "desc": "Chilled-water return"},
    "M-PIPE-CWS": {"aci": 3, "rgb": (0, 140, 70), "lw": 0.5, "dash": None, "desc": "Condenser-water supply"},
    "M-PIPE-CWR": {"aci": 30, "rgb": (225, 110, 20), "lw": 0.5, "dash": (6.0, 2.0), "desc": "Condenser-water return"},
    "M-PIPE-BYPS": {"aci": 6, "rgb": (150, 60, 170), "lw": 0.35, "dash": None, "desc": "Bypass and decoupler"},
    "M-VALV": {"aci": 7, "rgb": (0, 0, 0), "lw": 0.25, "dash": None, "desc": "Valves and strainers"},
    "M-INST": {"aci": 6, "rgb": (170, 30, 120), "lw": 0.25, "dash": None, "desc": "Instruments"},
    "M-CTRL-SGNL": {"aci": 6, "rgb": (170, 30, 120), "lw": 0.18, "dash": (2.0, 1.0), "desc": "Control signals and network"},
    "A-WALL": {"aci": 8, "rgb": (60, 60, 60), "lw": 0.7, "dash": None, "desc": "Plant room walls"},
    "A-GRID": {"aci": 9, "rgb": (170, 170, 170), "lw": 0.18, "dash": (8.0, 2.0, 1.0, 2.0), "desc": "Levels and grids"},
}

SERVICE_LAYER = {"chws": "M-PIPE-CHWS", "chwr": "M-PIPE-CHWR", "cws": "M-PIPE-CWS", "cwr": "M-PIPE-CWR",
                 "bypass": "M-PIPE-BYPS", "header": "M-PIPE-CHWS"}


@dataclass
class Sheet:
    number: str
    title: str
    size: str = "A1"
    scale: str = "NTS"
    entities: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    _tf: tuple = (1.0, 0.0, 0.0, 1.0)  # scale, dx, dy, text scale

    @property
    def w(self) -> float:
        return SHEETS[self.size][0]

    @property
    def h(self) -> float:
        return SHEETS[self.size][1]

    # ---- transforms -------------------------------------------------------------------------
    @contextmanager
    def view(self, scale: float, dx: float, dy: float, text_scale: float | None = None):
        """Draw in local units: paper = local x scale + (dx, dy). Text heights x ``text_scale`` (default 1)."""
        old = self._tf
        s0, x0, y0, t0 = old
        ts = 1.0 if text_scale is None else text_scale
        self._tf = (s0 * scale, x0 + dx * s0, y0 + dy * s0, t0 * ts)
        try:
            yield self
        finally:
            self._tf = old

    def P(self, x: float, y: float) -> tuple[float, float]:
        s, dx, dy, _ = self._tf
        return (round(dx + x * s, 3), round(dy + y * s, 3))

    def L(self, v: float) -> float:
        return v * self._tf[0]

    # ---- primitives -------------------------------------------------------------------------
    def _add(self, e: dict) -> dict:
        self.entities.append(e)
        return e

    def line(self, x1, y1, x2, y2, layer="M-ANNO-TEXT", lw=None):
        return self._add({"t": "line", "layer": layer, "p": [self.P(x1, y1), self.P(x2, y2)], "lw": lw})

    def poly(self, pts, layer="M-ANNO-TEXT", closed=False, fill=None, lw=None):
        return self._add({"t": "poly", "layer": layer, "p": [self.P(x, y) for x, y in pts], "closed": closed,
                          "fill": fill, "lw": lw})

    def rect(self, x, y, w, h, layer="M-ANNO-TEXT", fill=None, lw=None):
        return self.poly([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], layer, True, fill, lw)

    def circle(self, cx, cy, r, layer="M-ANNO-TEXT", fill=None, lw=None):
        return self._add({"t": "circle", "layer": layer, "c": self.P(cx, cy), "r": round(self.L(r), 3),
                          "fill": fill, "lw": lw})

    def arc(self, cx, cy, r, a0, a1, layer="M-ANNO-TEXT"):
        """Counter-clockwise arc from a0 to a1 degrees."""
        return self._add({"t": "arc", "layer": layer, "c": self.P(cx, cy), "r": round(self.L(r), 3), "a0": a0, "a1": a1})

    def text(self, x, y, s, h=2.5, layer="M-ANNO-TEXT", anchor="start", valign="base", bold=False, rot=0.0,
             paper_h=False):
        """``anchor``: start|middle|end; ``valign``: base|middle|top. ``h`` is cap height (paper mm after the view's
        text scale unless ``paper_h``)."""
        hh = h if paper_h else h * self._tf[3]
        return self._add({"t": "text", "layer": layer, "p": self.P(x, y), "s": clean(str(s)), "h": round(hh, 3),
                          "anchor": anchor, "valign": valign, "bold": bold, "rot": rot})

    # ---- helpers ----------------------------------------------------------------------------
    def text_w(self, s: str, h: float, bold: bool = False) -> float:
        """Width of text of cap height ``h`` in local units (inverse of the view scale)."""
        paper = text_width(clean(s), h * self._tf[3] / CAP, bold)
        return paper / self._tf[0]

    def arrow(self, x, y, ang_deg, size=2.5, layer="M-ANNO-TEXT"):
        a = math.radians(ang_deg)
        bx, by = x - size * math.cos(a), y - size * math.sin(a)
        nx, ny = -math.sin(a) * size * 0.35, math.cos(a) * size * 0.35
        return self.poly([(x, y), (bx + nx, by + ny), (bx - nx, by - ny)], layer, True, fill=True)

    def dim_h(self, x1, x2, y, off, label, layer="M-ANNO-DIMS", h=2.5):
        """Horizontal dimension between x1 and x2 at height y, drawn ``off`` away (local units)."""
        yd = y + off
        self.line(x1, y, x1, yd, layer)
        self.line(x2, y, x2, yd, layer)
        self.line(x1, yd, x2, yd, layer)
        t = 1.6 / self._tf[0]
        for xx in (x1, x2):
            self.line(xx - t, yd - t, xx + t, yd + t, layer)
        self.text((x1 + x2) / 2, yd + 1.0 / self._tf[0], label, h, layer, "middle")

    def dim_v(self, y1, y2, x, off, label, layer="M-ANNO-DIMS", h=2.5):
        xd = x + off
        self.line(x, y1, xd, y1, layer)
        self.line(x, y2, xd, y2, layer)
        self.line(xd, y1, xd, y2, layer)
        t = 1.6 / self._tf[0]
        for yy in (y1, y2):
            self.line(xd - t, yy - t, xd + t, yy + t, layer)
        self.text(xd - 1.0 / self._tf[0], (y1 + y2) / 2, label, h, layer, "middle", rot=90)

    def bounds(self) -> tuple[float, float, float, float]:
        xs, ys = [], []
        for e in self.entities:
            if e["t"] in ("line", "poly"):
                for x, y in e["p"]:
                    xs.append(x)
                    ys.append(y)
            elif e["t"] in ("circle", "arc"):
                xs += [e["c"][0] - e["r"], e["c"][0] + e["r"]]
                ys += [e["c"][1] - e["r"], e["c"][1] + e["r"]]
            elif e["t"] == "text":
                xs.append(e["p"][0])
                ys.append(e["p"][1])
        return (min(xs), min(ys), max(xs), max(ys)) if xs else (0, 0, 0, 0)

    def place(self, src: "Sheet", x: float, y: float, w: float, h: float, max_scale: float = 1.0,
              align: str = "center") -> float:
        """Copy ``src`` (drawn at scale 1 in its own units) into the area (x, y, w, h) of this sheet, scaled
        uniformly to fit (never above ``max_scale``). Text heights and pen widths scale with it. Returns the scale."""
        bx0, by0, bx1, by1 = src.bounds()
        bw, bh = max(bx1 - bx0, 1e-6), max(by1 - by0, 1e-6)
        s = min(w / bw, h / bh, max_scale)
        ox = x + (w - bw * s) / 2 - bx0 * s if align == "center" else x - bx0 * s
        oy = y + (h - bh * s) / 2 - by0 * s if align == "center" else y + h - bh * s - by0 * s

        def tp(p):
            return (round(ox + p[0] * s, 3), round(oy + p[1] * s, 3))

        for e in src.entities:
            n = dict(e)
            if e["t"] in ("line", "poly"):
                n["p"] = [tp(p) for p in e["p"]]
            elif e["t"] in ("circle", "arc"):
                n["c"] = tp(e["c"])
                n["r"] = round(e["r"] * s, 3)
            elif e["t"] == "text":
                n["p"] = tp(e["p"])
                n["h"] = round(e["h"] * s, 3)
            self.entities.append(n)
        return s

    def to_dict(self) -> dict:
        return {"number": self.number, "title": self.title, "size": self.size, "scale": self.scale,
                "width_mm": self.w, "height_mm": self.h, "notes": self.notes, "entities": self.entities}


_REPL = {"Δ": "d", "η": "eta", "→": "->", "–": "-", "—": "-", "≤": "<=", "≥": ">=",
         "³": "3", "₂": "2", "’": "'", "‘": "'", "“": '"', "”": '"', "…": "...",
         "×": "x"}


def clean(s: str) -> str:
    """Keep text inside Latin-1 so the PDF core fonts and DXF R12 can show it."""
    out = []
    for ch in s:
        if ch in _REPL:
            out.append(_REPL[ch])
        elif ord(ch) < 256:
            out.append(ch)
        else:
            out.append("?")
    return "".join(out)


class Extents:
    """Tracks the extents of content drawn in local units, for fit-to-area layouts."""

    def __init__(self):
        self.x0 = self.y0 = math.inf
        self.x1 = self.y1 = -math.inf

    def add(self, x, y):
        self.x0, self.y0 = min(self.x0, x), min(self.y0, y)
        self.x1, self.y1 = max(self.x1, x), max(self.y1, y)
