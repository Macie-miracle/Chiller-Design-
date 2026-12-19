"""Mathcad- and MATLAB-style calculation notes: same values as the engine, valid worksheet XML."""
import shutil
import subprocess
import xml.etree.ElementTree as ET

import pytest

from chillerdesign import api, mathnotes
from chillerdesign.sim import runs as R

ML = "{http://schemas.mathsoft.com/math30}"
WS = "{http://schemas.mathsoft.com/worksheet30}"


def _sheet(sample, patches=None):
    sid = api.open_sample(sample)["session"]
    if patches:
        api.patch(sid, patches)
    s = api.SESSIONS[sid]
    op = R.design_point(s.model, s.result["data"])["results"]["operating_point"]
    return sid, mathnotes.build(s.model, s.result, op)


@pytest.mark.parametrize("sample", sorted(api.SAMPLES))
def test_every_result_matches_engine(sample):
    _, sh = _sheet(sample)
    checks = sh.checks()
    assert len(checks) >= 30
    assert [c for c in checks if not c["pass"]] == []


@pytest.mark.parametrize("patches", [
    [{"path": "plant.chiller_type", "value": "absorption"}],
    [{"path": "plant.cooling", "value": "air"}, {"path": "plant.compressor", "value": "screw"}],
    [{"path": "plant.topology", "value": "primary_secondary"}],
    [{"path": "plant.n_duty", "value": 2}],
])
def test_plant_variants_match_engine(patches):
    _, sh = _sheet("office", patches)
    assert [c for c in sh.checks() if not c["pass"]] == []


def test_reference_plant_acceptance_values():
    _, sh = _sheet("reference")
    v = {it["name"]: it["value"] for it in sh.items if it["t"] == "eq"}
    assert round(v["V_chw"], 1) == 47.8 and round(v["P_ch"]) == 200 and round(v["Q_cond"]) == 1200
    assert round(v["V_cw"], 1) == 57.4 and v["dT_cw"] == 5 and v["dT_app"] == 3
    assert round(v["P_plant"]) == 230 and round(v["COP_plant"], 2) == 4.35 and round(v["E_run"]) == 230


def test_equipment_ids_kept():
    sid, _ = _sheet("office")
    m = api.calc_notes(sid, "m")
    for tag in ("CH-1", "CHWP-1", "P-HDR-CHWS"):
        assert tag in m


def test_xmcd_is_wellformed_mathcad_worksheet():
    sid, sh = _sheet("reference")
    root = ET.fromstring(api.calc_notes(sid, "xmcd"))
    assert root.tag == WS + "worksheet" and root.get("version") == "3.0.3"
    regions = root.find(WS + "regions")
    ids, defined, last_bottom = set(), set(mathnotes.UNITS) | {"π", "log", "root", "x"}, -1.0
    for r in regions:
        rid = r.get("region-id")
        assert rid not in ids
        ids.add(rid)
        top, h = float(r.get("top")), float(r.get("height"))
        math = r.find(WS + "math")
        if math is None:
            continue
        assert top >= last_bottom - 0.01  # math regions do not overlap and run top to bottom
        last_bottom = top + h
        node = math[0]
        name_el = node[0]
        name = name_el.text + ("." + name_el.get("subscript") if name_el.get("subscript") else "")
        used = {(e.text + ("." + e.get("subscript") if e.get("subscript") else ""))
                for e in node.iter(ML + "id")} - {name}
        if node.tag == ML + "define":
            assert used <= defined, f"{name} uses {used - defined} before definition"
            defined.add(name)
        else:
            assert node.tag == ML + "eval" and name in defined
    assert len(ids) > 60


def test_mathcad_text_and_previews():
    sid, _ = _sheet("reference")
    t = api.calc_notes(sid, "mathcad_text")
    assert "V.chw := Q.ch/(ρ.chw·cp.chw·ΔT.chw)" in t and "P.plant = 230 kW" in t
    for fmt in ("mathcad_html", "matlab_html"):
        h = api.calc_notes(sid, fmt)
        assert h.startswith("<!DOCTYPE html>") and "DIFFERS" not in h


@pytest.mark.skipif(shutil.which("octave-cli") is None, reason="GNU Octave not installed")
def test_m_script_runs_in_octave(tmp_path):
    sid, _ = _sheet("reference")
    f = tmp_path / "reference_calc.m"
    f.write_text(api.calc_notes(sid, "m"))
    out = subprocess.run(["octave-cli", "--quiet", "--eval", f"run('{f}')"], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert "All 35 results match the engine." in out.stdout
