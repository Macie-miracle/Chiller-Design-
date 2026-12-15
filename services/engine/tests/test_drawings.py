"""Phase 4: drawings (SVG, PDF, DXF, IFC) generated from the live model."""
import base64
import io
import re
import xml.etree.ElementTree as ET
import zipfile

import pytest

from chillerdesign import api
from chillerdesign.drawings import ifc, pdf, plantroom, sheets
from chillerdesign.drawings.canvas import SHEETS
from chillerdesign.drawings.dxf import sheet_dxf
from chillerdesign.drawings.svg import sheet_svg
from chillerdesign.session import Session

VARIANTS = {
    "variable_primary": [],
    "primary_secondary": [{"path": "plant.topology", "value": "primary_secondary"}],
    "constant_primary": [{"path": "plant.topology", "value": "constant_primary"}],
    "air_cooled": [{"path": "plant.cooling", "value": "air"}, {"path": "plant.compressor", "value": "screw"}],
    "absorption": [{"path": "plant.chiller_type", "value": "absorption"}],
}


def _session(name):
    s = Session()
    if VARIANTS[name]:
        s.apply(VARIANTS[name])
    return s


def _texts(sh):
    return [e["s"] for e in sh.entities if e["t"] == "text"]


@pytest.mark.parametrize("name", list(VARIANTS))
def test_all_sheets_build_for_every_plant_type(name):
    s = _session(name)
    d = s.result["data"]
    out = sheets.build_all(s.model, d, [], "test", devices=d["instruments"]["devices"])
    assert [x.number for x in out] == ["M-001", "M-101", "M-201", "M-301", "M-401"]
    for sh in out:
        ET.fromstring(sheet_svg(sh))  # well-formed SVG
        x0, y0, x1, y1 = sh.bounds()
        assert x0 >= 0 and y0 >= 0 and x1 <= sh.w + 0.01 and y1 <= sh.h + 0.01, f"{sh.number} spills off the sheet"


def test_schematic_tags_and_sizes_match_the_calculations():
    s = Session()
    d = s.result["data"]
    sh = sheets.build_all(s.model, d, [], only=["M-001"])[0]
    txt = " ".join(_texts(sh))
    for p in d["pumps"]["list"]:
        assert p["tag"] in txt
    for i in range(1, d["chillers"]["n_total"] + 1):
        assert f"CH-{i}" in txt
    sized = {f"DN{v['dn']}" for v in d["pipes"].values()}
    shown = set(re.findall(r"DN\d+", txt))
    assert shown and shown <= sized  # every size on the drawing comes from the pipe sizing
    assert f"DN{d['pipes']['P-CHWS-MAIN']['dn']}" in txt


def test_schedules_rows_come_from_the_selection():
    s = Session()
    d = s.result["data"]
    sh = sheets.build_all(s.model, d, [], only=["M-401"])[0]
    txt = _texts(sh)
    assert sum(1 for t in txt if re.fullmatch(r"CH-\d", t)) == d["chillers"]["n_total"]
    assert d["chillers"]["model"]["model_id"] in txt
    for p in d["pumps"]["list"]:
        assert p["tag"] in txt


def test_plant_room_plan_is_to_a_standard_scale_with_catalogue_sizes():
    s = Session()
    d = s.result["data"]
    sh = sheets.build_all(s.model, d, [], only=["M-101"])[0]
    m = re.fullmatch(r"1:(\d+)", sh.scale)
    assert m and int(m.group(1)) in sheets.STD_SCALES
    lay = plantroom.layout(s.model, d)
    dim = d["chillers"]["model"]["dimensions_m"]
    ch = [i for i in lay["items"] if i["kind"] == "chiller"]
    assert len(ch) == d["chillers"]["n_total"]
    assert {(c["W"], c["L"]) for c in ch} == {(dim["L"], dim["W"])}
    # no overlaps between equipment footprints
    items = lay["items"]
    for a in range(len(items)):
        for b in range(a + 1, len(items)):
            A, B = items[a], items[b]
            overlap = (A["x"] < B["x"] + B["L"] and B["x"] < A["x"] + A["L"] and
                       A["y"] < B["y"] + B["W"] and B["y"] < A["y"] + A["W"])
            assert not overlap, (A["tag"], B["tag"])
    # the room dimension text matches the layout at the stated scale
    assert f"{lay['room']['w'] * 1000:,.0f}" in _texts(sh)


@pytest.mark.parametrize("size", list(SHEETS))
def test_sheet_sizes_and_numbering(size):
    s = Session()
    s.apply([{"path": "drawings.sheet_size", "value": size}, {"path": "drawings.prefix", "value": "PRJ01"}])
    out = sheets.build_all(s.model, s.result["data"], [])
    assert all(x.size == size and x.number.startswith("PRJ01-M-") for x in out)
    for x in out:
        bx = x.bounds()
        assert bx[2] <= SHEETS[size][0] + 0.01 and bx[3] <= SHEETS[size][1] + 0.01


def test_title_block_carries_settings_and_revisions():
    s = Session()
    s.apply([{"path": "drawings.company", "value": "ACME Engineering"}, {"path": "drawings.drawn_by", "value": "SD"}])
    s.save_revision("Rev A", "Concept issue")
    sid = "tb-test"
    api.SESSIONS[sid] = s
    sh = api._sheets(sid, ["M-001"])[0]
    txt = _texts(sh)
    assert "ACME Engineering" in txt and "SD" in txt and "Rev A" in txt and "Concept issue" in txt


def test_drawing_settings_do_not_touch_calculations_or_the_change_log():
    s = Session()
    n = len(s.log)
    s.apply([{"path": "drawings.company", "value": "X"}])
    assert s.graph.stats["recomputed"] == []
    assert len(s.log) == n


def test_pdf_has_one_page_per_sheet_at_true_size():
    s = Session()
    out = sheets.build_all(s.model, s.result["data"], [])
    doc = pdf.document(out, "t")
    assert doc.startswith(b"%PDF-1.4") and doc.rstrip().endswith(b"%%EOF")
    assert len(re.findall(rb"/Type /Page ", doc)) == len(out)
    w = 841 * 72 / 25.4
    assert f"/MediaBox [0 0 {w:.3f}".rstrip("0").encode() in doc


def test_dxf_is_readable_by_cad():
    ezdxf = pytest.importorskip("ezdxf")
    from ezdxf import recover

    s = _session("primary_secondary")
    for sh in sheets.build_all(s.model, s.result["data"], []):
        doc, auditor = recover.read(io.BytesIO(sheet_dxf(sh).encode("latin-1")))
        assert doc.dxfversion == "AC1009"
        assert not auditor.has_errors
        layers = {l.dxf.name for l in doc.layers}
        assert "G-ANNO-TTLB" in layers
        if sh.number == "M-001":
            assert {"M-PIPE-CHWS", "M-PIPE-CHWR", "M-PIPE-CWS", "M-PIPE-CWR"} <= layers
        assert len(doc.modelspace()) > 50
    del ezdxf


@pytest.mark.parametrize("name", ["variable_primary", "primary_secondary", "air_cooled"])
def test_ifc_is_schema_valid_and_matches_the_design(name):
    ifcopenshell = pytest.importorskip("ifcopenshell")
    import ifcopenshell.validate

    s = _session(name)
    d = s.result["data"]
    text = ifc.model_ifc(s.model, d, "test")
    f = ifcopenshell.file.from_string(text)
    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f, log)
    assert log.statements == []
    assert len(f.by_type("IfcChiller")) == d["chillers"]["n_total"]
    assert len(f.by_type("IfcPump")) == len(d["pumps"]["list"])
    assert len(f.by_type("IfcCoolingTower")) == (d["tower"]["cells"] if s.model["plant"]["cooling"] == "water" else 0)
    guids = [e.GlobalId for e in f.by_type("IfcRoot")]
    assert len(guids) == len(set(guids))
    # stable ids: same project exports the same GlobalIds
    f2 = ifcopenshell.file.from_string(ifc.model_ifc(s.model, d, "test"))
    assert {e.GlobalId for e in f2.by_type("IfcChiller")} == {e.GlobalId for e in f.by_type("IfcChiller")}


def test_instruments_reference_real_topology_items():
    for name in VARIANTS:
        s = _session(name)
        d = s.result["data"]
        devs = d["instruments"]["devices"]
        ids = {c["id"] for c in d["topology"]["components"]} | {p["id"] for p in d["topology"]["pipes"]} | {"OA", "CT"}
        tags = [x["tag"] for x in devs]
        assert len(tags) == len(set(tags)), name
        assert all(x["at"] in ids for x in devs), [x for x in devs if x["at"] not in ids]


def test_api_drawing_calls():
    st = api.open_project(api.sample("office"))
    sid = st["session"]
    idx = api.drawings_index(sid)
    assert [x["code"] for x in idx["sheets"]] == ["M-001", "M-101", "M-201", "M-301", "M-401"]
    one = api.drawing_svg(sid, "M-301")
    assert one["svg"].startswith("<svg") and one["scale"] == "NTS"
    assert base64.b64decode(api.drawings_pdf_b64(sid)).startswith(b"%PDF")
    z = zipfile.ZipFile(io.BytesIO(base64.b64decode(api.drawings_dxf_zip_b64(sid))))
    assert sorted(z.namelist()) == [f"{c}.dxf" for c in ("M-001", "M-101", "M-201", "M-301", "M-401")]
    assert api.model_ifc(sid).startswith("ISO-10303-21;")
