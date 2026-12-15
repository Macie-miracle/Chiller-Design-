"""Schematic symbols (ISO 14617 / ASHRAE-style simplified), drawn in local units on a Sheet."""
from __future__ import annotations

import math

from .canvas import Sheet

S = 2.6  # half-length of a valve body


def _bowtie(sh: Sheet, x, y, vertical, layer, fill_right=False):
    s, w = S, S * 0.62
    if vertical:  # flow along y
        a = [(x - w, y - s), (x + w, y - s), (x, y)]
        b = [(x - w, y + s), (x + w, y + s), (x, y)]
    else:
        a = [(x - s, y - w), (x - s, y + w), (x, y)]
        b = [(x + s, y - w), (x + s, y + w), (x, y)]
    sh.poly(a, layer, True, fill="#ffffff")
    sh.poly(b, layer, True, fill=True if fill_right else "#ffffff")


def butterfly(sh: Sheet, x, y, vertical=True, layer="M-VALV"):
    _bowtie(sh, x, y, vertical, layer)
    if vertical:
        sh.line(x, y, x + S * 1.2, y, layer)
        sh.line(x + S * 1.2, y - 0.9, x + S * 1.2, y + 0.9, layer)
    else:
        sh.line(x, y, x, y + S * 1.2, layer)
        sh.line(x - 0.9, y + S * 1.2, x + 0.9, y + S * 1.2, layer)


def check(sh: Sheet, x, y, vertical=True, layer="M-VALV"):
    _bowtie(sh, x, y, vertical, layer, fill_right=True)


def strainer(sh: Sheet, x, y, vertical=True, layer="M-VALV"):
    if vertical:
        sh.line(x, y + 2.0, x + 2.6, y - 1.2, layer)
        sh.rect(x + 2.0, y - 2.4, 1.6, 1.4, layer, fill="#ffffff")
    else:
        sh.line(x - 2.0, y, x + 1.2, y - 2.6, layer)
        sh.rect(x + 0.8, y - 3.6, 1.6, 1.4, layer, fill="#ffffff")
    sh.circle(x, y, 0.6, layer, fill=True)


def control_valve(sh: Sheet, x, y, vertical=True, layer="M-VALV", three_way=False, motorised=False):
    _bowtie(sh, x, y, vertical, layer)
    if three_way:
        w = S * 0.62
        if vertical:
            sh.poly([(x, y), (x + S, y - w), (x + S, y + w)], layer, True, fill="#ffffff")
        else:
            sh.poly([(x, y), (x - w, y - S), (x + w, y - S)], layer, True, fill="#ffffff")
    # stem and actuator on the side away from the third port
    if vertical:
        sh.line(x, y, x - 4.0, y, layer)
        if motorised:
            sh.rect(x - 6.6, y - 1.3, 2.6, 2.6, layer, fill="#ffffff")
            sh.text(x - 5.3, y, "M", 1.4, "M-ANNO-TEXT", "middle", "middle")
        else:
            sh.arc(x - 4.0, y, 1.8, 90, 270, layer)
            sh.line(x - 4.0, y - 1.8, x - 4.0, y + 1.8, layer)
    else:
        sh.line(x, y, x, y + 4.0, layer)
        if motorised:
            sh.rect(x - 1.3, y + 4.0, 2.6, 2.6, layer, fill="#ffffff")
            sh.text(x, y + 5.3, "M", 1.4, "M-ANNO-TEXT", "middle", "middle")
        else:
            sh.arc(x, y + 4.0, 1.8, 0, 180, layer)
            sh.line(x - 1.8, y + 4.0, x + 1.8, y + 4.0, layer)


def pump(sh: Sheet, x, y, r=5.0, direction=90, layer="M-EQPM"):
    """Centrifugal pump: circle with a triangle pointing in the flow direction (degrees)."""
    sh.circle(x, y, r, layer, fill="#ffffff")
    a = math.radians(direction)
    tip = (x + r * 0.75 * math.cos(a), y + r * 0.75 * math.sin(a))
    b1 = (x + r * 0.6 * math.cos(a + 2.4), y + r * 0.6 * math.sin(a + 2.4))
    b2 = (x + r * 0.6 * math.cos(a - 2.4), y + r * 0.6 * math.sin(a - 2.4))
    sh.poly([tip, b1, b2], layer, True)


def tee(sh: Sheet, x, y, layer):
    sh.circle(x, y, 0.75, layer, fill=True)


def flow_arrow(sh: Sheet, x, y, ang, layer):
    sh.arrow(x, y, ang, 2.4, layer)


def bubble(sh: Sheet, x, y, kind: str, number: str, layer="M-INST", r=3.6):
    """Instrument bubble (ISA 5.1 style): function letters over loop number."""
    sh.circle(x, y, r, layer, fill="#ffffff")
    sh.line(x - r, y, x + r, y, layer)
    sh.text(x, y + 0.6, kind, 1.5 if len(kind) < 3 else 1.2, layer, "middle", "base", bold=True)
    sh.text(x, y - 0.6, number, 1.4, layer, "middle", "top")


def coil(sh: Sheet, x, y, w, h, layer="M-EQPM"):
    sh.rect(x - w / 2, y - h / 2, w, h, layer, fill="#ffffff")
    n = 6
    pts = []
    for i in range(n + 1):
        px = x - w / 2 + 2 + (w - 4) * i / n
        py = y + (h / 2 - 3) * (1 if i % 2 else -1)
        pts.append((px, py))
    sh.poly(pts, layer)
