"""Phase 5: points list, alarms, controller sizing, sequences, controls BOQ and revision comparison."""
import csv
import io
import math
import re

import pytest

from chillerdesign import api
from chillerdesign.controls import points as P
from chillerdesign.session import Session

VARIANTS = {
    "variable_primary": [],
    "primary_secondary": [{"path": "plant.topology", "value": "primary_secondary"}],
    "constant_primary": [{"path": "plant.topology", "value": "constant_primary"}],
    "air_cooled": [{"path": "plant.cooling", "value": "air"}, {"path": "plant.compressor", "value": "screw"}],
}


def _session(name):
    s = Session()
    if VARIANTS[name]:
        s.apply(VARIANTS[name])
    return s


@pytest.mark.parametrize("name", list(VARIANTS))
def test_points_come_from_the_devices(name):
    s = _session(name)
    d = s.result["data"]
    c, devs = d["controls"], d["instruments"]["devices"]
    field = [p for p in c["points"] if not p["software"]]
    assert len(field) == sum(len(x["signals"]) for x in devs)
    assert {p["tag"] for p in field} == {x["tag"] for x in devs}
    # BACnet object instances are unique per object type, and point names are unique
    objs = [p["object"] for p in c["points"]]
    assert len(objs) == len(set(objs))
    assert len({p["point"] for p in c["points"]}) == len(c["points"])
    sm = c["summary"]
    assert sm["total"] == len(c["points"]) == sm["hardwired_total"] + sm["integration"] + sm["software"]
    assert d["controls"]["summary"]["total"] == s.result["traces"]["controls.points"]["value"]


def test_every_chiller_pump_and_tower_is_controlled():
    s = Session()
    d = s.result["data"]
    tags = {x["tag"] for x in d["instruments"]["devices"]}
    for i in range(1, d["chillers"]["n_total"] + 1):
        assert f"CH-{i}-CTL" in tags and f"FS-{i}01" in tags and f"CT-{i}-VFD" in tags
    for p in d["pumps"]["list"]:
        assert f"{p['tag']}-VFD" in tags or f"{p['tag']}-MS" in tags
    variable = {p["tag"] for p in d["pumps"]["list"] if p["role"] == "primary_variable"}
    assert all(f"{t}-VFD" in tags for t in variable)


@pytest.mark.parametrize("io", [{"AI": 0, "AO": 0, "BI": 0, "BO": 0}, {"AI": 10, "AO": 3, "BI": 5, "BO": 4},
                                {"AI": 40, "AO": 30, "BI": 90, "BO": 60}, {"AI": 300, "AO": 120, "BI": 400, "BO": 200}])
def test_controller_sizing_covers_io_plus_spare(io):
    sz = P.size_controllers(io, 50)
    need = {"UI": math.ceil((io["AI"] + io["BI"]) * 1.2), "AO": math.ceil(io["AO"] * 1.2), "BO": math.ceil(io["BO"] * 1.2)}
    assert sz["required"] == need
    for k in need:
        assert sz["capacity"][k] >= need[k]
    assert sz["controllers"] >= 1
    assert sz["modules"] <= sz["controllers"] * P.CONTROLLER["max_modules"]
    # minimal: one module fewer would not be enough
    if sz["modules"]:
        short = {k: P.CONTROLLER[k] * sz["controllers"] + P.MODULE[k] * (sz["modules"] - 1) for k in need}
        assert any(short[k] < need[k] for k in need)


def test_controls_boq_quantities_match_points_and_devices():
    s = Session()
    d = s.result["data"]
    sec = next(x for x in d["boq"]["sections"] if x["id"] == "controls")
    by = {l["key"]: l for l in sec["lines"]}
    c, devs = d["controls"], d["instruments"]["devices"]
    assert by["bms_controller_each"]["qty"] == c["controllers"]["controllers"]
    assert by["bms_io_module_each"]["qty"] == c["controllers"]["modules"]
    assert by["control_wiring_per_point"]["qty"] == c["summary"]["hardwired_total"]
    assert by["controls_engineering_per_point"]["qty"] == c["summary"]["total"]
    assert by["sensor_temperature_each"]["qty"] == sum(1 for x in devs if x["kind"] == "TT")
    assert by["flow_switch_each"]["qty"] == sum(1 for x in devs if x["kind"] == "FS")
    assert by["valve_actuator_each"]["qty"] == sum(1 for x in devs if x["kind"] == "MV")
    assert by["bacnet_interface_each"]["qty"] == d["chillers"]["n_total"]
    assert "bms_point" not in by  # the concept estimate is gone
    valves = next(x for x in d["boq"]["sections"] if x["id"] == "valves")
    assert any("CV-TBYP" in l["description"] for l in valves["lines"])


def test_adding_a_chiller_adds_its_points_and_cost():
    s = Session()
    before = s.result["data"]["controls"]["summary"]
    sec0 = next(x for x in s.result["data"]["boq"]["sections"] if x["id"] == "controls")["subtotal"]
    s.apply([{"path": "plant.n_duty", "value": 4}])
    after = s.result["data"]["controls"]["summary"]
    sec1 = next(x for x in s.result["data"]["boq"]["sections"] if x["id"] == "controls")["subtotal"]
    assert after["total"] > before["total"] and after["hardwired_total"] > before["hardwired_total"]
    assert sec1 > sec0


def test_sequences_use_project_values_and_existing_tags():
    s = Session()
    s.apply([{"path": "controls.stage_up_plr", "value": 0.85}, {"path": "controls.stage_up_delay_s", "value": 420},
             {"path": "controls.chws_reset_k", "value": 3.0}])
    d = s.result["data"]
    seq = {x["id"]: x for x in d["controls"]["sequences"]}
    text = " ".join(" ".join(x["steps"]) for x in seq.values())
    assert "85 %" in text and "420 s" in text
    assert "9.7 to 6.7 degC" in text  # design CHWS 6.7 + 3 K reset
    tags = {x["tag"] for x in d["instruments"]["devices"]}
    named = set(re.findall(r"\b(?:TT|FT|DPT|PT|AT|FQ|CV)-[A-Z0-9]+(?:-[A-Za-z0-9]+)?\b", text))
    assert named <= tags | {"CV-AHU-n"}, named - tags
    params = [p for x in seq.values() for p in x["params"]]
    assert any(p["path"] == "controls.stage_up_plr" and p["value"] == 85.0 for p in params)


@pytest.mark.parametrize("name", list(VARIANTS))
def test_sequences_match_the_plant_type(name):
    s = _session(name)
    seq = {x["id"]: x for x in s.result["data"]["controls"]["sequences"]}
    text = " ".join(" ".join(x["steps"]) for x in seq.values())
    if name == "variable_primary":
        assert "bypass" in seq and "DPT-101" in text
    if name == "primary_secondary":
        assert "decoupler" in text.lower() and "bypass" not in seq
    if name == "constant_primary":
        assert "three-way" in text and "DPT-101" not in text
    if name == "air_cooled":
        assert "CV-TBYP" not in text and "on board" in text


def test_controls_change_does_not_touch_the_hydraulics():
    s = Session()
    s.apply([{"path": "controls.stage_up_plr", "value": 0.8}])
    rec = s.graph.stats["recomputed"]
    assert "pipes" not in rec and "pumps" not in rec and "controls" in rec


def test_alarms_cover_equipment_failures():
    s = Session()
    d = s.result["data"]
    al = d["controls"]["alarms"]
    tags = {a["tag"] for a in al}
    for i in range(1, d["chillers"]["n_total"] + 1):
        assert f"CH-{i}-CTL" in tags
    assert all(a["priority"] in (1, 2, 3) for a in al)


def test_controls_document_and_csv():
    st = api.open_project(None)
    sid = st["session"]
    doc = api.controls_doc(sid)
    assert "<h2>1. Sequences of operation</h2>" in doc and "Controller sizing" in doc
    rows = list(csv.reader(io.StringIO(api.points_csv(sid))))
    assert rows[0][0] == "point" and len(rows) - 1 == api.SESSIONS[sid].result["data"]["controls"]["summary"]["total"]
    assert "<h3 style='font-size:12pt'>Controls</h3>" in api.calc_notes(sid)


# ---- revisions ------------------------------------------------------------------------------------

def test_revision_compare_groups_inputs_and_reports_results():
    s = Session()
    s.save_revision("Rev A", "concept")
    s.apply([{"path": "plant.chwr_c", "value": 13.7}, {"path": "costs.contingency_pct", "value": 5}])
    s.save_revision("Rev B", "higher delta-T")
    c = s.compare("Rev A", "Rev B")
    tabs = {g["tab"]: [x["path"] for x in g["changes"]] for g in c["input_groups"]}
    assert tabs == {"Plant": ["plant.chwr_c"], "BOQ": ["costs.contingency_pct"]}
    outs = {o["key"]: o for o in c["outputs"]}
    assert outs["max_pump_head_m"]["diff"] < 0  # higher delta-T: less flow, less head
    assert outs["capex"]["diff"] == pytest.approx(c["boq"]["total_diff"], abs=0.01)
    assert sum(x["diff"] for x in c["boq_sections"]) == pytest.approx(
        c["boq"]["total_b"] / (1 + 0.05) - c["boq"]["total_a"] / (1 + 0.10), abs=0.1)
    assert {e["tag"] for e in c["equipment"]["changed"]} >= {"CHWP-1"}
    # comparing with the current design
    s.apply([{"path": "plant.n_duty", "value": 4}])
    c2 = s.compare("Rev B")
    assert c2["b"] == "Current design"
    assert {e["tag"] for e in c2["equipment"]["added"]} >= {"CH-5", "CHWP-5"}


def test_revision_labels_are_unique_and_required():
    s = Session()
    s.save_revision("Rev A")
    with pytest.raises(ValueError):
        s.save_revision("Rev A")
    with pytest.raises(ValueError):
        s.save_revision("  ")


def test_project_file_keeps_revisions_and_log():
    st = api.open_sample("office")
    sid = st["session"]
    assert [r["label"] for r in st["revisions"]] == ["Rev A", "Rev B"]
    bundle = api.export_project(sid)
    assert bundle["format"] == "chillerdesign-project"
    st2 = api.open_project(bundle)
    s2 = api.SESSIONS[st2["session"]]
    assert [r["label"] for r in s2.revisions] == ["Rev A", "Rev B"]
    assert len(s2.log) == len(api.SESSIONS[sid].log) >= 1
    assert s2.compare("Rev A", "Rev B")["boq"]["total_diff"] == api.SESSIONS[sid].compare("Rev A", "Rev B")["boq"]["total_diff"]
    # older files (bare model) still open
    st3 = api.open_project(bundle["model"])
    assert api.SESSIONS[st3["session"]].revisions == []


def test_revision_from_an_older_file_is_recomputed():
    s = Session()
    s.save_revision("Rev A")
    for k in ("kpis", "equipment"):
        del s.revisions[0][k]
    c = s.compare("Rev A")
    assert c["outputs"] and all(o.get("diff", 0) == 0 or o["diff"] is None for o in c["outputs"] if "diff" in o)


@pytest.mark.parametrize("name", ["office", "hospital", "data_center"])
def test_samples_open_with_history(name):
    st = api.open_sample(name)
    s = api.SESSIONS[st["session"]]
    assert len(s.revisions) == 2
    c = s.compare("Rev A", "Rev B")
    assert c["inputs"] and c["boq"]["total_diff"] != 0
    sheet_text = " ".join(e["s"] for e in api._sheets(st["session"], ["M-001"])[0].entities if e["t"] == "text")
    assert "Rev B" in sheet_text  # the drawings' revision table and title block show the history
