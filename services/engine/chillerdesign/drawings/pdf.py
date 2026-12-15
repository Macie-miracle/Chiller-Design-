"""Minimal vector PDF writer (PDF 1.4, standard Helvetica fonts, no dependencies).

Each sheet becomes one page at true paper size, so printing at 100 % gives the stated drawing scale.
"""
from __future__ import annotations

import math
import zlib

from .canvas import CAP, LAYERS, Sheet
from .metrics import text_width

MM = 72.0 / 25.4  # points per millimetre
K = 0.5522847498  # Bezier circle constant


def _n(v: float) -> str:
    return f"{v:.3f}".rstrip("0").rstrip(".") or "0"


def _esc(s: str) -> bytes:
    b = s.encode("latin-1", "replace")
    return b.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _rgb(layer: str) -> tuple[float, float, float]:
    r, g, b = LAYERS.get(layer, LAYERS["M-ANNO-TEXT"])["rgb"]
    return r / 255, g / 255, b / 255


def _circle_path(cx, cy, r) -> str:
    k = r * K
    return (f"{_n(cx + r)} {_n(cy)} m "
            f"{_n(cx + r)} {_n(cy + k)} {_n(cx + k)} {_n(cy + r)} {_n(cx)} {_n(cy + r)} c "
            f"{_n(cx - k)} {_n(cy + r)} {_n(cx - r)} {_n(cy + k)} {_n(cx - r)} {_n(cy)} c "
            f"{_n(cx - r)} {_n(cy - k)} {_n(cx - k)} {_n(cy - r)} {_n(cx)} {_n(cy - r)} c "
            f"{_n(cx + k)} {_n(cy - r)} {_n(cx + r)} {_n(cy - k)} {_n(cx + r)} {_n(cy)} c")


def _arc_path(cx, cy, r, a0, a1) -> str:
    """Arc as Bezier segments of at most 90 degrees (counter-clockwise)."""
    sweep = (a1 - a0) % 360 or 360
    n = max(1, math.ceil(sweep / 90))
    step = math.radians(sweep / n)
    a = math.radians(a0)
    parts = [f"{_n(cx + r * math.cos(a))} {_n(cy + r * math.sin(a))} m"]
    for _ in range(n):
        b = a + step
        t = 4 / 3 * math.tan(step / 4)
        p1 = (cx + r * (math.cos(a) - t * math.sin(a)), cy + r * (math.sin(a) + t * math.cos(a)))
        p2 = (cx + r * (math.cos(b) + t * math.sin(b)), cy + r * (math.sin(b) - t * math.cos(b)))
        p3 = (cx + r * math.cos(b), cy + r * math.sin(b))
        parts.append(" ".join(_n(v) for v in (*p1, *p2, *p3)) + " c")
        a = b
    return " ".join(parts)


def _page_stream(sh: Sheet) -> bytes:
    ops: list[str] = [f"{_n(MM)} 0 0 {_n(MM)} 0 0 cm", "1 J 1 j"]  # draw in millimetres
    for e in sh.entities:
        L = LAYERS.get(e["layer"], LAYERS["M-ANNO-TEXT"])
        r, g, b = _rgb(e["layer"])
        lw = e.get("lw") or L["lw"]
        col = f"{_n(r)} {_n(g)} {_n(b)}"
        dash = f"[{' '.join(_n(d) for d in L['dash'])}] 0 d" if L["dash"] else "[] 0 d"
        t = e["t"]
        if t == "text":
            size = e["h"] / CAP
            font = "/F2" if e.get("bold") else "/F1"
            w = text_width(e["s"], size, e.get("bold", False))
            dx = {"start": 0, "middle": -w / 2, "end": -w}[e["anchor"]]
            dy = {"base": 0, "middle": -e["h"] / 2, "top": -e["h"]}[e["valign"]]
            a = math.radians(e.get("rot") or 0)
            ca, sa = math.cos(a), math.sin(a)
            x = e["p"][0] + dx * ca - dy * sa
            y = e["p"][1] + dx * sa + dy * ca
            ops.append(f"BT {col} rg {font} {_n(size)} Tf {_n(ca)} {_n(sa)} {_n(-sa)} {_n(ca)} {_n(x)} {_n(y)} Tm ("
                       + _esc(e["s"]).decode("latin-1") + ") Tj ET")
            continue
        ops.append(f"q {col} RG {col} rg {_n(lw)} w {dash}")
        if t == "line":
            (x1, y1), (x2, y2) = e["p"]
            ops.append(f"{_n(x1)} {_n(y1)} m {_n(x2)} {_n(y2)} l S")
        elif t == "poly":
            pts = e["p"]
            path = f"{_n(pts[0][0])} {_n(pts[0][1])} m " + " ".join(f"{_n(x)} {_n(y)} l" for x, y in pts[1:])
            if e.get("closed"):
                path += " h"
            fill = e.get("fill")
            if isinstance(fill, str):  # explicit light fill colour "#rrggbb", outline in layer colour
                fr, fg, fb = (int(fill[i:i + 2], 16) / 255 for i in (1, 3, 5))
                ops.append(f"{_n(fr)} {_n(fg)} {_n(fb)} rg {path} B")
            else:
                ops.append(path + (" B" if fill else " S"))
        elif t == "circle":
            fill = e.get("fill")
            if isinstance(fill, str):
                fr, fg, fb = (int(fill[i:i + 2], 16) / 255 for i in (1, 3, 5))
                ops.append(f"{_n(fr)} {_n(fg)} {_n(fb)} rg")
            ops.append(_circle_path(e["c"][0], e["c"][1], e["r"]) + (" B" if fill else " S"))
        elif t == "arc":
            ops.append(_arc_path(e["c"][0], e["c"][1], e["r"], e["a0"], e["a1"]) + " S")
        ops.append("Q")
    return "\n".join(ops).encode("latin-1", "replace")


def document(sheets: list[Sheet], title: str = "Drawings", author: str = "") -> bytes:
    objs: list[bytes] = []

    def add(body: bytes) -> int:
        objs.append(body)
        return len(objs)

    catalog = add(b"")  # filled later
    pages = add(b"")
    f1 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    f2 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    kids = []
    for sh in sheets:
        raw = _page_stream(sh)
        data = zlib.compress(raw)
        cs = add(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(data) + data + b"\nendstream")
        w, h = sh.w * MM, sh.h * MM
        kids.append(add((f"<< /Type /Page /Parent {pages} 0 R /MediaBox [0 0 {_n(w)} {_n(h)}] "
                         f"/Resources << /Font << /F1 {f1} 0 R /F2 {f2} 0 R >> >> /Contents {cs} 0 R >>").encode()))
    info = add(b"<< /Title (" + _esc(title) + b") /Author (" + _esc(author) + b") /Creator (ChillerDesign) /Producer (ChillerDesign) >>")
    objs[catalog - 1] = f"<< /Type /Catalog /Pages {pages} 0 R >>".encode()
    objs[pages - 1] = (f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>").encode()
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root {catalog} 0 R /Info {info} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)
