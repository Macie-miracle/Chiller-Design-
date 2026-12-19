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
SAMPLES = ["office", "hospital", "data_center", "reference"]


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
    """Open a model, or a saved project file (model + revisions + change log)."""
    sid = sid or uuid.uuid4().hex[:12]
    SESSIONS[sid] = Session.from_file(model) if model else Session(None)
    st = SESSIONS[sid].state()
    st["session"] = sid
    return _jsonable(st)


def patch(sid: str, patches: list[dict], note: str = "") -> dict:
    st = SESSIONS[sid].apply(patches, note=note)
    st["session"] = sid
    return _jsonable(st)


# Revision history replayed when a sample opens, so the Revisions tab has something to compare.
SAMPLE_HISTORY = {
    "office": [("Rev A", "Concept design", []),
               ("Rev B", "CHW delta-T raised from 5.5 to 7 K (CHWR 13.7 degC)", [{"path": "plant.chwr_c", "value": 13.7}])],
    "hospital": [("Rev A", "Concept: primary-secondary pumping", []),
                 ("Rev B", "Variable primary pumping instead of primary-secondary",
                  [{"path": "plant.topology", "value": "variable_primary"}])],
    "data_center": [("Rev A", "Concept: 2 + 1 chillers", []),
                    ("Rev B", "Third duty chiller (3 + 1) for concurrent maintainability",
                     [{"path": "plant.n_duty", "value": 3}])],
}


def open_sample(name: str) -> dict:
    """Open a sample project with its revision history (each revision saved after its changes)."""
    st = open_project(sample(name))
    s = SESSIONS[st["session"]]
    for label, desc, patches in SAMPLE_HISTORY.get(name, []):
        if patches:
            s.apply(patches, note=desc)
        s.save_revision(label, desc)
    out = s.state()
    out["session"] = st["session"]
    return _jsonable(out)


def export_project(sid: str) -> dict:
    """Project file: model, saved revisions (with their BOQs) and the change log."""
    return _jsonable(SESSIONS[sid].export())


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


# ---------------------------------------------------------------------------------------------
# Phase 3: simulation
# ---------------------------------------------------------------------------------------------

SIM_MODES = ["design_point", "hydraulic", "annual", "dynamic", "refrigerant", "cfd"]


def simulate(sid: str, mode: str, opts: dict | None = None) -> dict:
    """Run one simulation mode on the session's current model and keep the record for the calc notes."""
    from .sim import cfd, dynamic, hydraulic, refrigerant, runs

    opts = opts or {}
    s = SESSIONS[sid]
    m, d = s.model, s.result["data"]
    if mode == "design_point":
        rec = runs.design_point(m, d)
    elif mode == "hydraulic":
        lf = opts.get("load_frac", 1.0)
        valves = opts.get("valves") or None
        res = hydraulic.summary(m, d, valves=valves, load_frac=None if opts.get("valves_open") else lf)
        warns = list(res["chw"]["warnings"]) + list((res["cw"] or {}).get("warnings", []))
        res["converged"] = res["chw"]["converged"] and (res["cw"] is None or res["cw"]["converged"])
        res["load_frac"] = lf
        rec = runs.record(m, d, "hydraulic", res, warns)
    elif mode == "annual":
        pc = hydraulic.pump_power_curve(m, d, 6) if opts.get("network_pumps", True) and \
            m["plant"]["topology"] != "constant_primary" else None
        rec = runs.annual(m, d, hours=opts.get("hours"), timestep_min=opts.get("timestep_min"), pump_curve=pc)
        rec["results"]["pump_curve"] = pc
    elif mode == "dynamic":
        rec = dynamic.simulate(m, d)
    elif mode == "refrigerant":
        op = None
        if s.runs.get("design_point"):
            op = s.runs["design_point"]["results"]["operating_point"]
        r = refrigerant.cycle(m, d, t_cond_lvg_c=(op or {}).get("t_cw_out_c"))
        rec = runs.record(m, d, "refrigerant", r, [] if r["valid"] else [r.get("reason", "")])
        rec["converged"] = r["valid"]
    elif mode == "cfd":
        c = cfd.case(m, d)
        res = {"case": c, "result": (m["simulation"].get("cfd") or {}).get("result"), "converged": True}
        rec = runs.record(m, d, "cfd", res, [] if c.get("valid") else [c.get("reason", "")])
    else:
        raise ValueError(f"unknown simulation mode {mode}; use one of {SIM_MODES}")
    s.runs[mode] = rec
    return _jsonable(rec)


def cfd_import(sid: str, result: dict) -> dict:
    """Validate a CFD solver result against the current case; store it only when valid."""
    from .sim import cfd

    s = SESSIONS[sid]
    v = cfd.validate_result(s.model, s.result["data"], result)
    if not v["valid"]:
        return _jsonable({"validation": v, "state": None})
    cur = dict(s.model["simulation"].get("cfd") or {})
    cur["result"] = v
    st = s.apply([{"path": "simulation.cfd", "value": cur}], note="Imported CFD result")
    st["session"] = sid
    return _jsonable({"validation": v, "state": st})


def cfd_clear(sid: str) -> dict:
    s = SESSIONS[sid]
    cur = dict(s.model["simulation"].get("cfd") or {})
    cur["result"] = None
    st = s.apply([{"path": "simulation.cfd", "value": cur}], note="Removed CFD result")
    st["session"] = sid
    return _jsonable(st)


def weather_import(sid: str, epw_text: str) -> dict:
    from .weather import parse_epw

    w = parse_epw(epw_text)
    s = SESSIONS[sid]
    st = s.apply([{"path": "simulation.weather", "value": {"kind": "epw", "data": w, "constant_db_c": None,
                                                          "constant_wb_c": None}}], note=f"Weather file: {w['source']}")
    st["session"] = sid
    return _jsonable(st)


def sim_presets() -> list[dict]:
    from .sim.scenarios import PRESETS

    return _jsonable(PRESETS)


def sim_compare(sid: str, alternatives: list[dict], timestep_min: int = 60) -> dict:
    from .sim import scenarios

    return _jsonable(scenarios.compare(SESSIONS[sid].model, alternatives, timestep_min))


def verify(sid: str | None = None) -> dict:
    """Reference-plant acceptance and the three scenarios; with a session, the current model is checked too."""
    from .sim import verify as V

    out = V.run_all()
    if sid and sid in SESSIONS:
        m = SESSIONS[sid].model
        if (m["brands"].get("equipment") == "reference"):
            out["current_model"] = V.reference_checks(m)
        SESSIONS[sid].verification = out
    return _jsonable(out)


def calc_notes(sid: str, fmt: str = "html") -> str:
    from . import calcnotes

    s = SESSIONS[sid]
    ver = s.verification
    if ver and ver.get("current_model"):
        ver = dict(ver, reference=ver["current_model"])
    if fmt in MATH_FORMATS:
        return math_notes(sid, fmt)
    doc = calcnotes.build(s.model, s.result, s.runs, ver)
    return calcnotes.word(doc) if fmt == "doc" else doc


MATH_FORMATS = ("mathcad_html", "matlab_html", "mathcad_text", "m", "xmcd")


def math_notes(sid: str, fmt: str) -> str:
    """Calculation notes in Mathcad or MATLAB style: previews, copy text, a .m script or an .xmcd worksheet."""
    import datetime as _dt

    from . import __version__, mathnotes
    from .sim import runs as R

    s = SESSIONS[sid]
    rec = s.runs.get("design_point") if s.runs else None
    op = (rec or R.design_point(s.model, s.result["data"]))["results"]["operating_point"]
    sh = mathnotes.build(s.model, s.result, op)
    header = {"version": __version__, "date": _dt.date.today().isoformat(), "hash": R.model_hash(s.model)}
    if fmt == "m":
        return mathnotes.matlab(sh, header)
    if fmt == "xmcd":
        return mathnotes.xmcd(sh, header)
    if fmt == "mathcad_text":
        return mathnotes.mathcad_text(sh)
    return mathnotes.html_preview(sh, "matlab" if fmt == "matlab_html" else "mathcad")


def annual_csv(sid: str) -> str:
    """Every time step of the annual run (configured step) as CSV."""
    from .sim import profiles
    from .sim.plant import context, operate

    s = SESSIONS[sid]
    model, data = s.model, s.result["data"]
    ts = int(model["simulation"].get("timestep_min") or 60)
    wx = profiles.weather_year(model)
    per, _ = profiles.ahu_loads(model, data["loads"]["peak_kw"], wx)
    ids = list(per)
    tot = [sum(per[a][h] for a in ids) for h in range(8760)]
    k = max(1, 60 // ts)
    load = profiles.steps(tot, ts)
    dbs = profiles.steps(wx["dry_bulb_c"], ts)
    wbs = profiles.steps(wx["wet_bulb_c"], ts)
    ctx = context(model, data)
    lines = ["step,hour,load_kw,delivered_kw,unmet_kw,chillers_on,chiller_kw,chw_pump_kw,cw_pump_kw,fan_kw,plant_kw,"
             "db_c,wb_c,t_cw_in_c,plant_cop"]
    cache: dict = {}
    for i, q in enumerate(load):
        key = (round(q, 1), round(dbs[i], 1), round(wbs[i], 2))
        r = cache.get(key) or operate(ctx, q, dbs[i], wbs[i])
        cache[key] = r
        pk = r["plant_kw"] if q > 0 else 0.0
        tcw = "" if r["t_cw_in_c"] is None else f"{r['t_cw_in_c']:.2f}"
        cop = r["delivered_kw"] / pk if pk else 0.0
        lines.append(f"{i},{i / k:.3f},{q:.2f},{r['delivered_kw']:.2f},{r['unmet_kw']:.2f},{r['n_on']},"
                     f"{r['chiller_kw']:.2f},{r['chw_pump_kw']:.2f},{r['cw_pump_kw']:.2f},{r['fan_kw']:.2f},{pk:.2f},"
                     f"{dbs[i]:.2f},{wbs[i]:.2f},{tcw},{cop:.3f}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------------------------
# Phase 4: drawings
# ---------------------------------------------------------------------------------------------

def _sheets(sid: str, only: list[str] | None = None):
    from .drawings import sheets

    s = SESSIONS[sid]
    revs = [{k: r[k] for k in ("label", "at", "description", "boq_total")} for r in s.revisions]
    return sheets.build_all(s.model, s.result["data"], revs, __version__, only=only,
                            devices=s.result["data"]["instruments"]["devices"])


def drawings_index(sid: str) -> dict:
    """Sheet list, sizes and the plant-room arrangement summary."""
    from .drawings import plantroom, sheets
    from .drawings.canvas import LAYERS, SHEETS

    s = SESSIONS[sid]
    lay = plantroom.layout(s.model, s.result["data"])
    return _jsonable({"sheets": sheets.index(s.model, s.result["data"]), "sizes": list(SHEETS),
                      "room": lay["room"], "roof": [i["tag"] for i in lay["roof"]],
                      "layers": [{"name": k, "desc": v["desc"]} for k, v in LAYERS.items()]})


def drawing_svg(sid: str, code: str) -> dict:
    from .drawings.svg import sheet_svg

    sh = _sheets(sid, [code])[0]
    return {"number": sh.number, "title": sh.title, "scale": sh.scale, "size": sh.size, "svg": sheet_svg(sh),
            "notes": sh.notes}


def drawings_pdf_b64(sid: str, codes: list[str] | None = None) -> str:
    from .drawings.pdf import document

    s = SESSIONS[sid]
    return base64.b64encode(document(_sheets(sid, codes or None), s.model["meta"]["name"] + " drawings",
                                     (s.model.get("drawings") or {}).get("company") or "")).decode()


def drawing_dxf(sid: str, code: str) -> str:
    from .drawings.dxf import sheet_dxf

    return sheet_dxf(_sheets(sid, [code])[0])


def drawings_dxf_zip_b64(sid: str) -> str:
    import io
    import zipfile

    from .drawings.dxf import sheet_dxf

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for sh in _sheets(sid):
            z.writestr(f"{sh.number}.dxf", sheet_dxf(sh))
    return base64.b64encode(buf.getvalue()).decode()


def model_ifc(sid: str) -> str:
    from .drawings.ifc import model_ifc as build

    s = SESSIONS[sid]
    return build(s.model, s.result["data"], __version__)


# ---------------------------------------------------------------------------------------------
# Phase 5: controls
# ---------------------------------------------------------------------------------------------

def controls_doc(sid: str, fmt: str = "html") -> str:
    """Sequences of operation, points list, alarms and controller sizing as one document."""
    from . import calcnotes
    from .controls.sequences import as_html

    s = SESSIONS[sid]
    c = s.result["data"]["controls"]
    doc = as_html(s.model, c["sequences"], c)
    return calcnotes.word(doc) if fmt == "doc" else doc


def points_csv(sid: str) -> str:
    import csv
    import io

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["point", "group", "tag", "name", "description", "type", "bacnet_object", "units", "io", "trend"])
    for p in SESSIONS[sid].result["data"]["controls"]["points"]:
        w.writerow([p["point"], p["group"], p["tag"], p["name"], p["desc"], p["type"], p["object"], p["units"],
                    p["io"], p["trend"]])
    return buf.getvalue()
