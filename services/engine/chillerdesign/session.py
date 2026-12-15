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
        rev = {"label": label, "at": _now(), "description": description, "model": copy.deepcopy(self.model),
               "boq": copy.deepcopy(self.result["data"]["boq"]), "boq_total": self.result["data"]["boq"]["total"]}
        self.revisions.append(rev)
        return {k: rev[k] for k in ("label", "at", "description", "boq_total")}

    def compare(self, label_a: str, label_b: str | None = None) -> dict:
        """What changed between revision a and b (or the current model)."""
        ra = next(r for r in self.revisions if r["label"] == label_a)
        if label_b:
            rb = next(r for r in self.revisions if r["label"] == label_b)
            mb, bb = rb["model"], rb["boq"]
        else:
            mb, bb = self.model, self.result["data"]["boq"]
        return {"inputs": _diff_inputs(ra["model"], mb), "boq": boq_mod.diff(ra["boq"], bb)}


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
