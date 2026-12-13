"""Equipment library, brands and unit rates.

The shipped library is GENERIC_SAMPLE data. Manufacturer data is added only
through the documented import format (see libraries/schema/README.md).
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data"


@lru_cache(maxsize=None)
def _load(name: str) -> dict:
    return json.loads((DATA / name).read_text())


def generic() -> dict:
    return _load("generic_library.json")


def brands() -> dict:
    return _load("brands.json")


def rates() -> dict:
    return _load("rates_placeholder.json")


IMPORTED: list[dict] = []  # chillers added through import_package()
CUSTOM_BRANDS: list[dict] = []

REQUIRED_CHILLER_FIELDS = ["model_id", "cooling", "compressor", "nominal_kw", "part_load_kw_per_tr", "evap_dp_kpa",
                           "dimensions_m", "operating_weight_kg"]


def all_chillers() -> list[dict]:
    return generic()["chillers"] + IMPORTED


def chillers(cooling: str, compressor: str, brand: str = "generic") -> list[dict]:
    """Chiller models for a brand. Brands without loaded data return []."""
    items = [c for c in all_chillers() if c["cooling"] == cooling and c["compressor"] == compressor
             and c.get("brand", "generic") == brand]
    return sorted(items, key=lambda c: c["nominal_kw"])


def brand_list() -> dict:
    out = {"equipment": [dict(b) for b in brands()["equipment"]] + [dict(b) for b in CUSTOM_BRANDS],
           "bms": [dict(b) for b in brands()["bms"]]}
    have = {c.get("brand", "generic") for c in all_chillers()}
    for b in out["equipment"]:
        b["data_loaded"] = b["id"] in have
        b["models"] = sum(1 for c in all_chillers() if c.get("brand", "generic") == b["id"])
    return out


def brand_has_data(kind: str, brand_id: str) -> bool:
    return any(b["id"] == brand_id and b["data_loaded"] for b in brand_list()[kind])


def add_custom_brand(name: str) -> dict:
    bid = "custom_" + "".join(ch.lower() if ch.isalnum() else "_" for ch in name).strip("_")
    if not any(b["id"] == bid for b in CUSTOM_BRANDS):
        CUSTOM_BRANDS.append({"id": bid, "name": name, "data_loaded": False, "custom": True})
    return {"id": bid, "name": name}


def import_package(pkg: dict) -> dict:
    """Validate and load a chiller catalog package (see libraries/schema/README.md).

    Returns {"loaded": n, "errors": [...]}. Nothing is loaded if any row fails.
    """
    errors = []
    man = pkg.get("manifest") or {}
    for f in ("brand", "source_type", "source_reference", "issue_date"):
        if not man.get(f):
            errors.append(f"manifest.{f} is required")
    if man.get("units", "SI") != "SI":
        errors.append("manifest.units must be SI (convert I-P data before import)")
    rows = pkg.get("chillers") or []
    if not rows:
        errors.append("no chillers in package")
    for i, c in enumerate(rows):
        for f in REQUIRED_CHILLER_FIELDS:
            if c.get(f) in (None, ""):
                errors.append(f"chillers[{i}].{f} is required")
        plv = c.get("part_load_kw_per_tr") or {}
        if set(plv) != {"100", "75", "50", "25"}:
            errors.append(f"chillers[{i}].part_load_kw_per_tr needs keys 100, 75, 50, 25")
        elif not all(0.2 < float(v) < 2.5 for v in plv.values()):
            errors.append(f"chillers[{i}].part_load_kw_per_tr values must be 0.2-2.5 kW/TR")
        if c.get("cooling") not in ("water", "air"):
            errors.append(f"chillers[{i}].cooling must be water or air")
    if errors:
        return {"loaded": 0, "errors": errors}
    brand = man["brand"]
    IMPORTED[:] = [c for c in IMPORTED if c.get("brand") != brand]
    for c in rows:
        item = dict(c)
        item["brand"] = brand
        item["category"] = "chiller"
        item.setdefault("nominal_tr", round(float(c["nominal_kw"]) / 3.516852842, 1))
        item.setdefault("min_evap_flow_pct", 40)
        item.setdefault("cond_dp_kpa", None)
        item["source"] = f"{man['source_type']}: {man['source_reference']} ({man['issue_date']})"
        IMPORTED.append(item)
    if not any(b["id"] == brand for b in brands()["equipment"] + CUSTOM_BRANDS):
        CUSTOM_BRANDS.append({"id": brand, "name": man.get("brand_name", brand), "data_loaded": True, "custom": True})
    return {"loaded": len(rows), "errors": []}
