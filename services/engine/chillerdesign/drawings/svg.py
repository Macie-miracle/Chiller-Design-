"""SVG writer: one sheet per SVG document, in millimetres (prints at true size)."""
from __future__ import annotations

import html
import math

from .canvas import CAP, LAYERS, Sheet


def _rgb(layer: str) -> str:
    r, g, b = LAYERS.get(layer, LAYERS["M-ANNO-TEXT"])["rgb"]
    return f"#{r:02x}{g:02x}{b:02x}"


def _f(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def sheet_svg(sh: Sheet, background: str = "#ffffff") -> str:
    W, H = sh.w, sh.h
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}mm" height="{H}mm" viewBox="0 0 {W} {H}" '
           f'font-family="Helvetica, Arial, sans-serif">',
           f"<title>{html.escape(sh.number + ' ' + sh.title)}</title>",
           f'<rect x="0" y="0" width="{W}" height="{H}" fill="{background}"/>']
    by_layer: dict[str, list[str]] = {}
    for e in sh.entities:
        L = LAYERS.get(e["layer"], LAYERS["M-ANNO-TEXT"])
        col = _rgb(e["layer"])
        lw = e.get("lw") or L["lw"]
        dash = f' stroke-dasharray="{" ".join(_f(d) for d in L["dash"])}"' if L["dash"] else ""
        t = e["t"]
        if t == "line":
            (x1, y1), (x2, y2) = e["p"]
            s = (f'<line x1="{_f(x1)}" y1="{_f(H - y1)}" x2="{_f(x2)}" y2="{_f(H - y2)}" stroke="{col}" '
                 f'stroke-width="{_f(lw)}"{dash} stroke-linecap="round"/>')
        elif t == "poly":
            pts = " ".join(f"{_f(x)},{_f(H - y)}" for x, y in e["p"])
            tag = "polygon" if e.get("closed") else "polyline"
            fill = col if e.get("fill") is True else (e["fill"] if isinstance(e.get("fill"), str) else "none")
            s = (f'<{tag} points="{pts}" fill="{fill}" stroke="{col}" stroke-width="{_f(lw)}"{dash} '
                 f'stroke-linejoin="round"/>')
        elif t == "circle":
            fill = col if e.get("fill") is True else (e["fill"] if isinstance(e.get("fill"), str) else "none")
            s = (f'<circle cx="{_f(e["c"][0])}" cy="{_f(H - e["c"][1])}" r="{_f(e["r"])}" fill="{fill}" '
                 f'stroke="{col}" stroke-width="{_f(lw)}"{dash}/>')
        elif t == "arc":
            cx, cy = e["c"]
            r = e["r"]
            a0, a1 = math.radians(e["a0"]), math.radians(e["a1"])
            x0, y0 = cx + r * math.cos(a0), cy + r * math.sin(a0)
            x1, y1 = cx + r * math.cos(a1), cy + r * math.sin(a1)
            large = 1 if ((e["a1"] - e["a0"]) % 360) > 180 else 0
            s = (f'<path d="M{_f(x0)},{_f(H - y0)} A{_f(r)},{_f(r)} 0 {large} 0 {_f(x1)},{_f(H - y1)}" fill="none" '
                 f'stroke="{col}" stroke-width="{_f(lw)}"/>')
        elif t == "text":
            x, y = e["p"]
            fs = e["h"] / CAP
            anchor = {"start": "start", "middle": "middle", "end": "end"}[e["anchor"]]
            base = {"base": "alphabetic", "middle": "central", "top": "hanging"}[e["valign"]]
            dy = ""
            if e["valign"] == "middle":  # 'central' varies by renderer; shift by half the cap height instead
                base, dy = "alphabetic", f' dy="{_f(e["h"] / 2)}"'
            elif e["valign"] == "top":
                base, dy = "alphabetic", f' dy="{_f(e["h"])}"'
            rot = f' transform="rotate({_f(-e["rot"])} {_f(x)} {_f(H - y)})"' if e.get("rot") else ""
            weight = ' font-weight="bold"' if e.get("bold") else ""
            s = (f'<text x="{_f(x)}" y="{_f(H - y)}" font-size="{_f(fs)}" fill="{col}" text-anchor="{anchor}" '
                 f'dominant-baseline="{base}"{dy}{weight}{rot} xml:space="preserve">{html.escape(e["s"])}</text>')
        else:
            continue
        by_layer.setdefault(e["layer"], []).append(s)
    for layer, items in by_layer.items():
        out.append(f'<g id="{layer}">')
        out += items
        out.append("</g>")
    out.append("</svg>")
    return "\n".join(out)
