"""IFC4 export of the plant room (STEP physical file, no dependencies).

Equipment is placed from the same arrangement as the plant-room plan (``plantroom.layout``) and modelled as
extruded boxes and cylinders with typed IFC entities (IfcChiller, IfcPump, IfcCoolingTower, IfcTank,
IfcElectricDistributionBoard, IfcPipeSegment, IfcWall). Each element carries a property set with its tag, duty and
data source, so a BIM viewer shows the same data as the schedules. GlobalIds are stable per project and tag.
"""
from __future__ import annotations

import datetime as _dt
import time
import uuid

from . import plantroom
from .canvas import clean

_B64 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"


def ifc_guid(seed: str) -> str:
    """22-character IFC GlobalId (compressed UUID), stable for a given seed."""
    n = uuid.uuid5(uuid.NAMESPACE_URL, "chillerdesign:" + seed).int
    out = [_B64[(n >> 126) & 0x3]]
    for i in range(20, -1, -1):
        out.append(_B64[(n >> (6 * i)) & 0x3F])
    return "".join(out)


def _s(v: str) -> str:
    return "'" + clean(str(v)).replace("\\", "\\\\").replace("'", "''") + "'"


def _f(v: float) -> str:
    r = f"{float(v):.6f}".rstrip("0")
    return r + "0" if r.endswith(".") else r


class _File:
    def __init__(self):
        self.lines: list[str] = []

    def add(self, text: str) -> str:
        self.lines.append(text)
        return f"#{len(self.lines)}"

    def body(self) -> str:
        return "\n".join(f"#{i}={t};" for i, t in enumerate(self.lines, start=1))


def model_ifc(model: dict, data: dict, version: str = "") -> str:
    lay = plantroom.layout(model, data)
    lv = plantroom.levels(model, data)
    name = model["meta"].get("name") or "Project"
    seed = name + "|"
    f = _File()
    person = f.add("IFCPERSON($,$,'ChillerDesign',$,$,$,$,$)")
    org = f.add("IFCORGANIZATION($,'ChillerDesign',$,$,$)")
    po = f.add(f"IFCPERSONANDORGANIZATION({person},{org},$)")
    app = f.add(f"IFCAPPLICATION({org},{_s(version or '0')},'ChillerDesign','ChillerDesign')")
    oh = f.add(f"IFCOWNERHISTORY({po},{app},$,.ADDED.,$,$,$,{int(time.time())})")
    units = [f.add("IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.)"), f.add("IFCSIUNIT(*,.AREAUNIT.,$,.SQUARE_METRE.)"),
             f.add("IFCSIUNIT(*,.VOLUMEUNIT.,$,.CUBIC_METRE.)"), f.add("IFCSIUNIT(*,.POWERUNIT.,$,.WATT.)"),
             f.add("IFCSIUNIT(*,.MASSUNIT.,.KILO.,.GRAM.)"), f.add("IFCSIUNIT(*,.PLANEANGLEUNIT.,$,.RADIAN.)")]
    ua = f.add(f"IFCUNITASSIGNMENT(({','.join(units)}))")
    origin = f.add("IFCCARTESIANPOINT((0.,0.,0.))")
    dz = f.add("IFCDIRECTION((0.,0.,1.))")
    dx = f.add("IFCDIRECTION((1.,0.,0.))")
    dy = f.add("IFCDIRECTION((0.,1.,0.))")
    world = f.add(f"IFCAXIS2PLACEMENT3D({origin},{dz},{dx})")
    ctx = f.add(f"IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-05,{world},$)")
    body = f.add(f"IFCGEOMETRICREPRESENTATIONSUBCONTEXT('Body','Model',*,*,*,*,{ctx},$,.MODEL_VIEW.,$)")
    project = f.add(f"IFCPROJECT('{ifc_guid(seed + 'project')}',{oh},{_s(name)},{_s('Chilled-water plant')},$,$,$,({ctx}),{ua})")

    def lp(rel, x=0.0, y=0.0, z=0.0, axis=None, ref=None):
        pt = f.add(f"IFCCARTESIANPOINT(({_f(x)},{_f(y)},{_f(z)}))")
        ax = f.add(f"IFCAXIS2PLACEMENT3D({pt},{axis or '$'},{ref or '$'})")
        return f.add(f"IFCLOCALPLACEMENT({rel},{ax})")

    site_lp = lp("$")
    site = f.add(f"IFCSITE('{ifc_guid(seed + 'site')}',{oh},'Site',$,$,{site_lp},$,$,.ELEMENT.,$,$,$,$,$)")
    bld_lp = lp(site_lp)
    loc = model["project"]["location"]
    bld = f.add(f"IFCBUILDING('{ifc_guid(seed + 'building')}',{oh},{_s(loc.get('city') or 'Building')},$,$,{bld_lp},$,$,.ELEMENT.,$,$,$)")
    pr_lp = lp(bld_lp)
    plant_st = f.add(f"IFCBUILDINGSTOREY('{ifc_guid(seed + 'plantroom')}',{oh},'Plant room',$,$,{pr_lp},$,$,.ELEMENT.,0.)")
    roof_z = lv["roof_level"] * lv["floor_height_m"]
    roof_lp = lp(bld_lp, z=roof_z)
    roof_st = f.add(f"IFCBUILDINGSTOREY('{ifc_guid(seed + 'roof')}',{oh},'Roof',$,$,{roof_lp},$,$,.ELEMENT.,{_f(roof_z)})")
    f.add(f"IFCRELAGGREGATES('{ifc_guid(seed + 'agg1')}',{oh},$,$,{project},({site}))")
    f.add(f"IFCRELAGGREGATES('{ifc_guid(seed + 'agg2')}',{oh},$,$,{site},({bld}))")
    f.add(f"IFCRELAGGREGATES('{ifc_guid(seed + 'agg3')}',{oh},$,$,{bld},({plant_st},{roof_st}))")

    def box(L, W, H):
        p2 = f.add("IFCCARTESIANPOINT((" + _f(L / 2) + "," + _f(W / 2) + "))")
        a2 = f.add(f"IFCAXIS2PLACEMENT2D({p2},$)")
        prof = f.add(f"IFCRECTANGLEPROFILEDEF(.AREA.,$,{a2},{_f(L)},{_f(W)})")
        solid = f.add(f"IFCEXTRUDEDAREASOLID({prof},{world},{dz},{_f(H)})")
        rep = f.add(f"IFCSHAPEREPRESENTATION({body},'Body','SweptSolid',({solid}))")
        return f.add(f"IFCPRODUCTDEFINITIONSHAPE($,$,({rep}))")

    def cyl(D, H, along_x=False):
        p2 = f.add("IFCCARTESIANPOINT((" + _f(D / 2) + "," + _f(D / 2) + "))") if not along_x else \
            f.add("IFCCARTESIANPOINT((0.,0.))")
        a2 = f.add(f"IFCAXIS2PLACEMENT2D({p2},$)")
        prof = f.add(f"IFCCIRCLEPROFILEDEF(.AREA.,$,{a2},{_f(D / 2)})")
        pos = world if not along_x else f.add(f"IFCAXIS2PLACEMENT3D({origin},{dx},{dy})")
        solid = f.add(f"IFCEXTRUDEDAREASOLID({prof},{pos},{dz},{_f(H)})")
        rep = f.add(f"IFCSHAPEREPRESENTATION({body},'Body','SweptSolid',({solid}))")
        return f.add(f"IFCPRODUCTDEFINITIONSHAPE($,$,({rep}))")

    def pset(el, tag, props: dict):
        vals = []
        for k, v in props.items():
            if v is None or v == "":
                continue
            if isinstance(v, bool):
                nv = f"IFCBOOLEAN(.{'T' if v else 'F'}.)"
            elif isinstance(v, (int, float)):
                nv = f"IFCREAL({_f(v)})"
            else:
                nv = f"IFCLABEL({_s(v)})"
            vals.append(f.add(f"IFCPROPERTYSINGLEVALUE({_s(k)},$,{nv},$)"))
        ps = f.add(f"IFCPROPERTYSET('{ifc_guid(seed + tag + ':pset')}',{oh},'ChillerDesign_Data',$,({','.join(vals)}))")
        f.add(f"IFCRELDEFINESBYPROPERTIES('{ifc_guid(seed + tag + ':rel')}',{oh},$,$,({el}),{ps})")

    plant = model["plant"]
    ch = data["chillers"]
    cm = ch.get("model") or {}
    pumps = {p["tag"]: p for p in data["pumps"]["list"]}
    in_plant, on_roof = [], []
    # walls (four, 0.2 m)
    room = lay["room"]
    wt = plantroom.WALL_M
    for k, (x, y, L, W) in enumerate([(-wt, -wt, room["w"] + 2 * wt, wt), (-wt, room["d"], room["w"] + 2 * wt, wt),
                                      (-wt, 0, wt, room["d"]), (room["w"], 0, wt, room["d"])]):
        el = f.add(f"IFCWALL('{ifc_guid(seed + f'wall{k}')}',{oh},'Plant room wall {k + 1}',$,$,{lp(pr_lp, x, y)},"
                   f"{box(L, W, room['h'])},$,.STANDARD.)")
        in_plant.append(el)
    for it in lay["items"]:
        tag = it["tag"]
        place = lp(pr_lp, it["x"], it["y"], it["z"])
        if it["kind"] == "chiller":
            ptype = ".WATERCOOLED." if plant["cooling"] == "water" else ".AIRCOOLED."
            otype = "$"
            if plant.get("chiller_type") == "absorption":
                ptype, otype = ".USERDEFINED.", "'ABSORPTION'"
            el = f.add(f"IFCCHILLER('{ifc_guid(seed + tag)}',{oh},{_s(tag)},{_s(cm.get('model_id', ''))},{otype},{place},"
                       f"{box(it['L'], it['W'], it['H'])},{_s(tag)},{ptype})")
            pset(el, tag, {"Tag": tag, "Duty": "Standby" if it.get("standby") else "Duty", "Model": cm.get("model_id"),
                           "NominalCapacity_kW": round(ch.get("capacity_each_kw", 0), 1),
                           "OperatingWeight_kg": cm.get("operating_weight_kg"), "DataSource": cm.get("source")})
        elif it["kind"] == "pump":
            p = pumps.get(tag, {})
            el = f.add(f"IFCPUMP('{ifc_guid(seed + tag)}',{oh},{_s(tag)},{_s(p.get('role', '').replace('_', ' '))},$,{place},"
                       f"{box(it['L'], it['W'], it['H'])},{_s(tag)},.ENDSUCTION.)")
            pset(el, tag, {"Tag": tag, "Duty": "Standby" if p.get("standby") else "Duty",
                           "Flow_Ls": round(p.get("flow_m3s", 0) * 1000, 2), "Head_m": round(p.get("head_m", 0), 2),
                           "Motor_kW": p.get("motor_kw"), "FootprintSource": "GENERIC_SAMPLE estimate"})
        elif it["kind"] == "tank":
            el = f.add(f"IFCTANK('{ifc_guid(seed + tag)}',{oh},{_s(tag)},{_s(it['label'])},$,{place},"
                       f"{cyl(it['L'], it['H'])},{_s(tag)},.EXPANSION.)")
            pset(el, tag, {"Tag": tag, "Volume_L": data["aux"]["expansion_tank"]["volume_l"]})
        elif it["kind"] == "panel" and it["tag"].startswith("MCC"):
            el = f.add(f"IFCELECTRICDISTRIBUTIONBOARD('{ifc_guid(seed + tag)}',{oh},{_s(tag)},{_s(it['label'])},$,{place},"
                       f"{box(it['L'], it['W'], it['H'])},{_s(tag)},.MOTORCONTROLCENTRE.)")
            pset(el, tag, {"Tag": tag, "Note": "Allowance"})
        else:
            shape = cyl(it["L"], it["H"]) if it["kind"] == "separator" else box(it["L"], it["W"], it["H"])
            el = f.add(f"IFCBUILDINGELEMENTPROXY('{ifc_guid(seed + tag)}',{oh},{_s(tag)},{_s(it['label'])},$,{place},"
                       f"{shape},{_s(tag)},.ELEMENT.)")
            pset(el, tag, {"Tag": tag, "Description": it["label"]})
        in_plant.append(el)
    # headers as pipe segments along the pump row, at high level
    for hd in lay["headers"]:
        pid = "P-HDR-CHWS" if hd["id"] == "chw" and "P-HDR-CHWS" in data["pipes"] else (
            "P-HDR-SD" if hd["id"] == "chw" else "P-HDR-CWS")
        dn = (data["pipes"].get(pid) or {}).get("dn", 200)
        L = hd["x1"] - hd["x0"]
        place = lp(pr_lp, hd["x0"], hd["y"], room["h"] - 0.6)
        tag = f"HDR-{hd['id'].upper()}"
        el = f.add(f"IFCPIPESEGMENT('{ifc_guid(seed + tag)}',{oh},{_s(hd['label'])},$,$,{place},{cyl(dn / 1000 * 1.1, L, True)},"
                   f"{_s(tag)},.RIGIDSEGMENT.)")
        pset(el, tag, {"Tag": tag, "NominalSize": f"DN{dn}"})
        in_plant.append(el)
    for it in lay["roof"]:
        tag = it["tag"]
        el = f.add(f"IFCCOOLINGTOWER('{ifc_guid(seed + tag)}',{oh},{_s(tag)},$,$,{lp(roof_lp, it['x'], it['y'])},"
                   f"{box(it['L'], it['W'], it['H'])},{_s(tag)},.MECHANICALINDUCEDDRAFT.)")
        tw = data["tower"]
        pset(el, tag, {"Tag": tag, "Duty": "Standby" if it.get("standby") else "Duty",
                       "HeatRejection_kW": round(tw["q_rej_kw_each"], 1), "Flow_Ls": round(tw["flow_m3s_each"] * 1000, 2),
                       "FootprintSource": "GENERIC_SAMPLE estimate"})
        on_roof.append(el)
    f.add(f"IFCRELCONTAINEDINSPATIALSTRUCTURE('{ifc_guid(seed + 'cont1')}',{oh},$,$,({','.join(in_plant)}),{plant_st})")
    if on_roof:
        f.add(f"IFCRELCONTAINEDINSPATIALSTRUCTURE('{ifc_guid(seed + 'cont2')}',{oh},$,$,({','.join(on_roof)}),{roof_st})")

    stamp = _dt.datetime.now().replace(microsecond=0).isoformat()
    fname = clean(name).replace("'", "")
    head = ("ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('ViewDefinition [ReferenceView]'),'2;1');\n"
            f"FILE_NAME('{fname}.ifc','{stamp}',(''),(''),'ChillerDesign {version}','ChillerDesign','');\n"
            "FILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n")
    return head + f.body() + "\nENDSEC;\nEND-ISO-10303-21;\n"
