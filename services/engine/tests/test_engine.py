"""Dependency graph, BOQ, revisions, options and sample projects."""
import io

import pytest
from openpyxl import load_workbook

from chillerdesign import api
from chillerdesign.engine import collect, new_graph
from chillerdesign.graph import Graph, Node
from chillerdesign.model import default_model
from chillerdesign.session import Session


def test_graph_recomputes_only_downstream_of_cost_change():
    s = Session()
    s.apply([{"path": "costs.contingency_pct", "value": 5}])
    assert s.graph.stats["recomputed"] == ["boq", "lcc"]


def test_graph_early_cutoff():
    """Changing CHW delta-T recomputes the chiller node, but the selection does not change."""
    s = Session()
    s.apply([{"path": "plant.chwr_c", "value": 13.2}])
    assert "chillers" in s.graph.stats["recomputed"]
    assert "chillers" not in s.graph.stats["changed"]
    assert "pipes" in s.graph.stats["changed"]


def test_graph_detects_cycles():
    with pytest.raises(ValueError):
        Graph([Node("a", lambda m, u: 1, deps=["b"]), Node("b", lambda m, u: 1, deps=["a"])])


def test_incremental_equals_full_recompute():
    s = Session()
    s.apply([{"path": "plant.n_duty", "value": 4}, {"path": "piping.index_run_m", "value": 250}])
    full = collect(new_graph().run(s.model), s.model)
    assert full["data"]["boq"] == s.result["data"]["boq"]


def test_boq_quantities_come_from_topology():
    s = Session()
    d = s.result["data"]
    waste = s.model["costs"]["pipe_waste_pct"] / 100
    topo_len = sum(p["length_m"] for p in d["topology"]["pipes"])
    pipe_sec = next(x for x in d["boq"]["sections"] if x["id"] == "pipes")
    assert sum(l["qty"] for l in pipe_sec["lines"]) == pytest.approx(topo_len * (1 + waste), abs=0.1)
    ch = next(x for x in d["boq"]["sections"] if x["id"] == "chillers")["lines"][0]
    assert ch["qty"] == d["chillers"]["n_total"]
    b = d["boq"]
    assert b["total"] == pytest.approx(b["subtotal"] * (1 + b["contingency_pct"] / 100), abs=0.05)


def test_adding_a_chiller_updates_boq_and_log():
    s = Session()
    before = s.result["data"]["boq"]["total"]
    st = s.apply([{"path": "plant.n_duty", "value": 4}], note="add chiller")
    assert st["results"]["data"]["chillers"]["n_total"] == 5
    assert s.log[-1]["boq_total_before"] == before
    assert s.log[-1]["boq_total_after"] != before
    assert "chillers.required_each_kw" in st["changed"]


def test_revision_compare():
    s = Session()
    s.save_revision("A")
    s.apply([{"path": "plant.n_duty", "value": 2}])
    s.save_revision("B")
    c = s.compare("A", "B")
    assert c["inputs"] == [{"path": "plant.n_duty", "old": 3, "new": 2}]
    assert c["boq"]["total_diff"] == pytest.approx(c["boq"]["total_b"] - c["boq"]["total_a"], abs=0.01)
    assert c["boq"]["rows"]


def test_options_are_ranked():
    opts = api.options(api.open_project(default_model())["session"])
    assert 3 <= len(opts) <= 5
    assert [o["lcc"] for o in opts] == sorted(o["lcc"] for o in opts)
    assert all(set(o["rank"]) == {"capex", "plant_kw_per_tr", "annual_kwh", "lcc"} for o in opts)


@pytest.mark.parametrize("name", api.SAMPLES)
def test_samples_evaluate_without_errors(name):
    st = api.open_project(api.sample(name))
    assert not [w for w in st["results"]["warnings"] if w["severity"] == "error"]
    assert st["results"]["data"]["boq"]["total"] > 0


def test_excel_export_has_formulas():
    sid = api.open_project()["session"]
    import base64
    wb = load_workbook(io.BytesIO(base64.b64decode(api.boq_xlsx_b64(sid))))
    ws = wb["BOQ"]
    formulas = [c.value for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=")]
    assert any(f.startswith("=SUM(") for f in formulas)
    assert any("*" in f for f in formulas)


def test_every_trace_has_formula_and_reference():
    s = Session()
    for k, t in s.result["traces"].items():
        assert t["formula"], k
        assert t["reference"], k


def test_invalid_input_reported():
    m = default_model()
    m["plant"]["chwr_c"] = 6.0  # below supply 6.7
    from chillerdesign.model import validate
    assert any(e.startswith("plant.chwr_c") for e in validate(m))


def test_import_package_validates_and_loads():
    from chillerdesign import library
    bad = api.import_library({"manifest": {"brand": "acme"}, "chillers": [{"model_id": "X"}]})
    assert bad["loaded"] == 0 and bad["errors"]
    good_row = {"model_id": "ACME-1", "cooling": "water", "compressor": "centrifugal", "nominal_kw": 1400,
                "part_load_kw_per_tr": {"100": 0.6, "75": 0.5, "50": 0.45, "25": 0.5}, "evap_dp_kpa": 50,
                "cond_dp_kpa": 50, "dimensions_m": {"L": 4, "W": 2, "H": 2}, "operating_weight_kg": 7000}
    res = api.import_library({"manifest": {"brand": "acme_test", "source_type": "TEST", "source_reference": "unit test",
                                           "issue_date": "2026-12-13"}, "chillers": [good_row]})
    assert res == {"loaded": 1, "errors": []}
    m = default_model()
    m["brands"]["equipment"] = "acme_test"
    m["loads"]["area_m2"] = 30000
    d = collect(new_graph().run(m), m)["data"]
    assert d["chillers"]["model"]["model_id"] == "ACME-1"
    sid = api.open_project(m)["session"]
    rows = api.compare_brands(sid)
    assert any(r["brand"] == "acme_test" and r["data_loaded"] for r in rows)
    assert any(r["brand"] == "trane" and not r["data_loaded"] for r in rows)
    library.IMPORTED.clear()
    library.CUSTOM_BRANDS.clear()


def test_patch_list_path_and_layout_not_logged():
    s = Session()
    s.apply([{"path": "project.tariff.periods.0.rate", "value": 0.2}])
    assert s.model["project"]["tariff"]["periods"][0]["rate"] == 0.2
    assert "energy" in s.graph.stats["changed"]
    n = len(s.log)
    s.apply([{"path": "layout.positions.CH-1", "value": {"x": 1, "y": 2}}])
    assert len(s.log) == n and s.graph.stats["recomputed"] == []


def test_rate_override_applies_to_line():
    s = Session()
    line = next(l for sec in s.result["data"]["boq"]["sections"] if sec["id"] == "pipes" for l in sec["lines"])
    s.apply([{"path": f"costs.rate_overrides.{line['key']}", "value": {"supply": 1, "install": 1}}])
    new = next(l for sec in s.result["data"]["boq"]["sections"] for l in sec["lines"] if l["key"] == line["key"])
    assert new["rate"] == 2 and new["rate_source"] == "USER"
    assert s.graph.stats["recomputed"] == ["boq", "lcc"]
