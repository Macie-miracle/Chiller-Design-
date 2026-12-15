"""A live project session: model + dependency graph + change log + revisions."""
from __future__ import annotations

import copy
import datetime as _dt

from . import boq as boq_mod
from .engine import collect, new_graph
from .model import get_path, normalise, set_path


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


class Session:
    def __init__(self, model: dict | None = None):
        self.model = normalise(model or {})
        self.graph = new_graph()
        self.log: list[dict] = []
        self.revisions: list[dict] = []
        self.result = collect(self.graph.run(self.model), self.model)
        self.prev_values: dict = {}
        self.runs: dict = {}  # last simulation record per mode (used by the calc notes)
        self.verification: dict | None = None

    def _value_map(self) -> dict:
        return {k: t["value"] for k, t in self.result["traces"].items()}

    def apply(self, patches: list[dict], author: str = "", note: str = "") -> dict:
        """Apply [{"path": "plant.n_duty", "value": 4}, ...] and recompute what changed."""
        before_vals = self._value_map()
        before_total = self.result["data"]["boq"]["total"]
        paths = []
        entries = []
        for p in patches:
            old = set_path(self.model, p["path"], p["value"])
            if old != p["value"]:
                paths.append(p["path"])
                entries.append({"path": p["path"], "old": old, "new": p["value"]})
        if not paths:
            return self.state(changed_keys=[])
        try:
            outputs = self.graph.run(self.model, paths)
            self.result = collect(outputs, self.model)
        except Exception:
            for e in entries:  # roll back a patch the engine cannot evaluate
                set_path(self.model, e["path"], e["old"])
            self.result = collect(self.graph.run(self.model, paths), self.model)
            raise
        if all(p.startswith(("layout.", "drawings.")) for p in paths):  # canvas moves and title-block text are not design changes
            return self.state(changed_keys=[])
        after = self._value_map()
        changed = sorted(k for k in set(before_vals) | set(after) if before_vals.get(k) != after.get(k))
        self.log.append({"at": _now(), "author": author, "note": note, "changes": entries,
                         "boq_total_before": before_total, "boq_total_after": self.result["data"]["boq"]["total"],
                         "recomputed": self.graph.stats["recomputed"]})
        return self.state(changed_keys=changed)

    def state(self, changed_keys: list[str] | None = None) -> dict:
        return {"model": self.model, "results": self.result, "changed": changed_keys or [],
                "recomputed": self.graph.stats.get("recomputed", []), "log": self.log[-50:],
                "revisions": [{k: r[k] for k in ("label", "at", "description", "boq_total")} for r in self.revisions]}

    def save_revision(self, label: str, description: str = "") -> dict:
        label = (label or "").strip()
        if not label:
            raise ValueError("A revision needs a label, e.g. Rev A")
        if any(r["label"] == label for r in self.revisions):
            raise ValueError(f"Revision {label} already exists; use a new label")
        d = self.result["data"]
        rev = {"label": label, "at": _now(), "description": description, "model": copy.deepcopy(self.model),
               "boq": copy.deepcopy(d["boq"]), "boq_total": d["boq"]["total"], "kpis": kpis(d),
               "equipment": equipment(d)}
        self.revisions.append(rev)
        return {k: rev[k] for k in ("label", "at", "description", "boq_total")}

    def _side(self, label: str | None) -> dict:
        if not label:
            d = self.result["data"]
            return {"label": "Current design", "model": self.model, "boq": d["boq"], "kpis": kpis(d),
                    "equipment": equipment(d)}
        r = next((r for r in self.revisions if r["label"] == label), None)
        if r is None:
            raise KeyError(label)
        if "kpis" not in r:  # revision from an older file: recompute its outputs from its inputs
            from .engine import collect, new_graph
            d = collect(new_graph().run(r["model"]), r["model"])["data"]
            r["kpis"], r["equipment"] = kpis(d), equipment(d)
        return r

    def compare(self, label_a: str, label_b: str | None = None) -> dict:
        """What changed from revision a to b (or to the current design): inputs grouped by tab, equipment added,
        removed or changed, key outputs, and the BOQ line by line and by section."""
        a, b = self._side(label_a), self._side(label_b)
        flat = _diff_inputs(a["model"], b["model"])
        groups: dict[str, list] = {}
        for c in flat:
            groups.setdefault(tab_of(c["path"]), []).append(c)
        outs = []
        for key, label, unit in KPI_DEFS:
            va, vb = a["kpis"].get(key), b["kpis"].get(key)
            if va is None and vb is None:
                continue
            row = {"key": key, "label": label, "unit": unit, "a": va, "b": vb}
            if isinstance(va, (int, float)) and isinstance(vb, (int, float)):
                row["diff"] = vb - va
                row["pct"] = (vb - va) / va * 100 if va else None
            outs.append(row)
        ea, eb = a["equipment"], b["equipment"]
        eq = {"added": [eb[t] for t in eb if t not in ea], "removed": [ea[t] for t in ea if t not in eb],
              "changed": [{"tag": t, "a": ea[t]["desc"], "b": eb[t]["desc"]} for t in ea
                          if t in eb and ea[t]["desc"] != eb[t]["desc"]]}
        bd = boq_mod.diff(a["boq"], b["boq"])
        secs = {}
        for side, boq in (("a", a["boq"]), ("b", b["boq"])):
            for sec in boq["sections"]:
                secs.setdefault(sec["id"], {"id": sec["id"], "label": sec["label"], "a": 0.0, "b": 0.0})[side] = sec["subtotal"]
        sections = [dict(v, diff=round(v["b"] - v["a"], 2)) for v in secs.values()]
        return {"a": a["label"], "b": b["label"], "inputs": flat,
                "input_groups": [{"tab": t, "changes": groups[t]} for t in TAB_ORDER if t in groups],
                "equipment": eq, "outputs": outs, "boq": bd, "boq_sections": sections}

    # ---- project file: model + revisions + change log --------------------------------------------
    def export(self) -> dict:
        from . import __version__
        return {"format": PROJECT_FORMAT, "version": __version__, "model": copy.deepcopy(self.model),
                "revisions": copy.deepcopy(self.revisions), "log": copy.deepcopy(self.log)}

    @classmethod
    def from_file(cls, data: dict) -> "Session":
        """Open a saved project: a bundle from :meth:`export`, or a bare model (older files)."""
        if isinstance(data, dict) and data.get("format") == PROJECT_FORMAT:
            s = cls(data.get("model") or {})
            s.revisions = list(data.get("revisions") or [])
            s.log = list(data.get("log") or [])
            return s
        return cls(data)


PROJECT_FORMAT = "chillerdesign-project"

TAB_ORDER = ["Project", "Brand", "Loads", "Plant", "Piping and hydronics", "Simulation", "Controls", "BOQ", "Drawings",
             "Other"]
_TABS = {"meta": "Project", "project": "Project", "brands": "Brand", "loads": "Loads", "plant": "Plant",
         "piping": "Piping and hydronics", "hydronics": "Piping and hydronics", "simulation": "Simulation",
         "controls": "Controls", "costs": "BOQ", "drawings": "Drawings"}

KPI_DEFS = [
    ("design_load_kw", "Design load", "kW"), ("chillers", "Chillers", ""), ("chiller_model", "Chiller model", ""),
    ("installed_kw", "Installed duty capacity", "kW"), ("plant_design_kw", "Plant power at design", "kW"),
    ("plant_kw_per_tr", "Plant efficiency at design", "kW/TR"), ("iplv", "Chiller IPLV", "kW/TR"),
    ("annual_kwh", "Annual plant energy", "kWh/yr"), ("annual_cost", "Annual energy cost", ""),
    ("max_pump_head_m", "Highest pump head", "m"), ("pump_motor_kw", "Pump motors installed", "kW"),
    ("chws_main_dn", "CHW main size", "DN"), ("bms_points", "BMS points", "points"),
    ("capex", "BOQ total", ""), ("lcc", "Lifecycle cost", ""),
]


def kpis(d: dict) -> dict:
    ch, e = d["chillers"], d["energy"]
    pl = d["pumps"]["list"]
    out = {"design_load_kw": d["loads"]["peak_kw"], "chillers": f"{ch['n_duty']} + {ch['n_total'] - ch['n_duty']}",
           "chiller_model": (ch.get("model") or {}).get("model_id"), "installed_kw": ch.get("installed_duty_kw"),
           "plant_design_kw": e["design_kw"], "plant_kw_per_tr": e["plant_kw_per_tr"], "iplv": ch.get("iplv"),
           "annual_kwh": e["annual_kwh"], "annual_cost": e["annual_cost"],
           "max_pump_head_m": max((p["head_m"] for p in pl), default=0),
           "pump_motor_kw": sum(p["motor_kw"] for p in pl), "chws_main_dn": d["pipes"]["P-CHWS-MAIN"]["dn"],
           "capex": d["boq"]["total"], "lcc": d["lcc"]["lcc"]}
    if "controls" in d:
        out["bms_points"] = d["controls"]["summary"]["total"]
    return out


def equipment(d: dict) -> dict:
    """Tag -> short description of each piece of equipment (for added / removed / changed)."""
    out = {}
    m = d["chillers"].get("model") or {}
    for c in d["topology"]["components"]:
        if c["type"] == "chiller":
            out[c["tag"]] = {"tag": c["tag"], "type": "Chiller",
                             "desc": f"{m.get('model_id', '')} {d['chillers'].get('capacity_each_kw', 0):,.0f} kW"
                                     + (" standby" if c.get("standby") else "")}
        elif c["type"] == "ahu":
            out[c["tag"]] = {"tag": c["tag"], "type": "AHU coil", "desc": f"{c.get('valve', '2way')} valve, "
                             f"{c['share'] * d['loads']['peak_kw']:,.0f} kW"}
        elif c["type"] in ("valve", "decoupler", "tower_bank"):
            out[c["tag"]] = {"tag": c["tag"], "type": c["label"], "desc": c["label"]}
    for p in d["pumps"]["list"]:
        out[p["tag"]] = {"tag": p["tag"], "type": "Pump", "desc": f"{p['flow_m3s'] * 1000:.1f} L/s, {p['head_m']:.1f} m, "
                         f"{p['motor_kw']:g} kW" + (" standby" if p.get("standby") else "")}
    return out


def tab_of(path: str) -> str:
    return _TABS.get(path.split(".")[0], "Other")


def _diff_inputs(a, b, prefix=""):
    out = []
    keys = set(a) | set(b) if isinstance(a, dict) and isinstance(b, dict) else []
    for k in sorted(keys):
        path = f"{prefix}.{k}" if prefix else k
        va, vb = a.get(k), b.get(k)
        if isinstance(va, dict) and isinstance(vb, dict):
            out += _diff_inputs(va, vb, path)
        elif va != vb:
            out.append({"path": path, "old": va, "new": vb})
    return out


def get(model: dict, path: str):
    return get_path(model, path)
