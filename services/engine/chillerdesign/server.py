"""FastAPI server. Run: uvicorn chillerdesign.server:app --reload"""
from __future__ import annotations

import base64

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel

from . import api

app = FastAPI(title="ChillerDesign engine", version=api.info()["version"])
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


class OpenReq(BaseModel):
    model: dict | None = None
    sample: str | None = None


class PatchReq(BaseModel):
    patches: list[dict]
    note: str = ""


class RevReq(BaseModel):
    label: str
    description: str = ""


RPC_ALLOWED = {"info", "sample", "open_project", "patch", "options", "compare_brands", "save_revision", "compare",
               "import_library", "add_brand", "boq_xlsx_b64", "simulate", "cfd_import", "cfd_clear", "weather_import",
               "sim_presets", "sim_compare", "verify", "calc_notes", "annual_csv",
               "drawings_index", "drawing_svg", "drawings_pdf_b64", "drawing_dxf", "drawings_dxf_zip_b64", "model_ifc",
               "open_sample", "export_project", "controls_doc", "points_csv"}


class RpcReq(BaseModel):
    fn: str
    args: list = []


@app.post("/api/rpc")
def rpc(req: RpcReq):
    """Same JSON calls the in-browser engine accepts, so the web app runs against either."""
    if req.fn not in RPC_ALLOWED:
        raise HTTPException(404, "Unknown function")
    try:
        return getattr(api, req.fn)(*req.args)
    except KeyError as e:
        raise HTTPException(404, f"Not found: {e}")
    except Exception as e:
        raise HTTPException(422, str(e))


@app.get("/api/info")
def info():
    return api.info()


@app.post("/api/projects")
def open_project(req: OpenReq):
    if req.sample:
        return api.open_sample(req.sample)
    return api.open_project(req.model)


def _sid(sid: str):
    if sid not in api.SESSIONS:
        raise HTTPException(404, "Unknown project session")


@app.post("/api/projects/{sid}/patch")
def patch(sid: str, req: PatchReq):
    _sid(sid)
    try:
        return api.patch(sid, req.patches, req.note)
    except Exception as e:  # engine rejected the change; model was rolled back
        raise HTTPException(422, f"Change could not be evaluated: {e}")


@app.get("/api/projects/{sid}/options")
def options(sid: str):
    _sid(sid)
    return api.options(sid)


@app.post("/api/projects/{sid}/revisions")
def save_revision(sid: str, req: RevReq):
    _sid(sid)
    return api.save_revision(sid, req.label, req.description)


@app.get("/api/projects/{sid}/compare")
def compare(sid: str, a: str, b: str | None = None):
    _sid(sid)
    return api.compare(sid, a, b)


@app.get("/api/projects/{sid}/boq.xlsx")
def boq_xlsx(sid: str):
    _sid(sid)
    return Response(base64.b64decode(api.boq_xlsx_b64(sid)),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename=boq.xlsx"})


@app.get("/api/projects/{sid}/drawings.pdf")
def drawings_pdf(sid: str):
    _sid(sid)
    return Response(base64.b64decode(api.drawings_pdf_b64(sid)), media_type="application/pdf",
                    headers={"Content-Disposition": "attachment; filename=drawings.pdf"})


@app.get("/api/projects/{sid}/drawings/{code}.dxf")
def drawing_dxf(sid: str, code: str):
    _sid(sid)
    return Response(api.drawing_dxf(sid, code), media_type="application/dxf",
                    headers={"Content-Disposition": f"attachment; filename={code}.dxf"})


@app.get("/api/projects/{sid}/model.ifc")
def model_ifc(sid: str):
    _sid(sid)
    return Response(api.model_ifc(sid), media_type="application/x-step",
                    headers={"Content-Disposition": "attachment; filename=model.ifc"})
