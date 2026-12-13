"""JSON facade over the engine. Used by the FastAPI server and the in-browser (Pyodide) demo."""
from __future__ import annotations

import base64
import json
import uuid

from . import __version__, library
from .model import BUILDING_TYPES, default_model, deep_merge
from .options import generate
from .session import Session

SESSIONS: dict[str, Session] = {}
SAMPLES = ["office", "hospital", "data_center"]


def _jsonable(x):
    return json.loads(json.dumps(x, default=lambda o: o.__dict__ if hasattr(o, "__dict__") else str(o)))


def info() -> dict:
    return {"version": __version__, "brands": library.brand_list(), "building_types": BUILDING_TYPES,
            "library_manifest": library.generic()["manifest"], "rates": library.rates(), "samples": SAMPLES}


def sample(name: str) -> dict:
    if name not in SAMPLES:
        raise KeyError(name)
    return deep_merge(default_model(), json.loads((library.DATA / "samples" / f"{name}.json").read_text()))


def open_project(model: dict | None = None, sid: str | None = None) -> dict:
    sid = sid or uuid.uuid4().hex[:12]
    SESSIONS[sid] = Session(model)
    st = SESSIONS[sid].state()
    st["session"] = sid
    return _jsonable(st)


def patch(sid: str, patches: list[dict], note: str = "") -> dict:
    st = SESSIONS[sid].apply(patches, note=note)
    st["session"] = sid
    return _jsonable(st)


def options(sid: str) -> list[dict]:
    return _jsonable(generate(SESSIONS[sid].model))


def save_revision(sid: str, label: str, description: str = "") -> dict:
    return _jsonable(SESSIONS[sid].save_revision(label, description))


def compare(sid: str, a: str, b: str | None = None) -> dict:
    return _jsonable(SESSIONS[sid].compare(a, b))


def boq_xlsx_b64(sid: str) -> str:
    from .export_xlsx import boq_workbook  # openpyxl is loaded only when exporting

    s = SESSIONS[sid]
    return base64.b64encode(boq_workbook(s.result["data"]["boq"], s.model["meta"]["name"])).decode()


def import_library(pkg: dict) -> dict:
    return library.import_package(pkg)


def add_brand(name: str) -> dict:
    return library.add_custom_brand(name)


def compare_brands(sid: str) -> list[dict]:
    """Evaluate the current design once per equipment brand that has data loaded."""
    import copy

    from .engine import collect, new_graph

    base = SESSIONS[sid].model
    rows = []
    for b in library.brand_list()["equipment"]:
        row = {"brand": b["id"], "name": b["name"], "data_loaded": b["data_loaded"]}
        if b["data_loaded"]:
            m = copy.deepcopy(base)
            m["brands"]["equipment"] = b["id"]
            m["brands"]["overrides"]["chillers"] = None
            d = collect(new_graph().run(m), m)["data"]
            ch = d["chillers"]
            if ch.get("model") and ch["brand_used"] == b["id"]:
                dim = ch["model"]["dimensions_m"]
                row.update({"chiller": ch["model"]["model_id"], "capex": d["boq"]["total"],
                            "plant_kw_per_tr": d["energy"]["plant_kw_per_tr"], "iplv": ch["iplv"],
                            "lcc": d["lcc"]["lcc"], "footprint_m2": dim["L"] * dim["W"] * ch["n_total"],
                            "sample_data": ch["model"]["source"] == "GENERIC_SAMPLE"})
            else:
                row["data_loaded"] = False
                row["note"] = (f"No {base['plant']['cooling']}-cooled {base['plant']['compressor']} chillers "
                               "in this brand's loaded catalog.")
        rows.append(row)
    return _jsonable(rows)
