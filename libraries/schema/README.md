# Equipment catalog import format

ChillerDesign never invents manufacturer performance data. Real data enters only through a package in this
format. Until then the app uses the **GENERIC_SAMPLE** library, labelled wherever it is used.

A package is one JSON file (Phase 2 supports chillers; pumps, towers, prices and control points follow the same
pattern in later phases).

```json
{
  "manifest": {
    "brand": "acme",                       // id used in the Brand tab
    "brand_name": "ACME",                  // optional display name
    "units": "SI",                         // required: SI (convert I-P data first)
    "source_type": "AHRI_CERTIFIED",       // AHRI_CERTIFIED | CATALOG | SELECTION_SOFTWARE | EXAMPLE
    "source_reference": "AHRI cert. 1234567 / catalog XYZ rev 3",
    "issue_date": "2026-11-01"
  },
  "chillers": [
    {
      "model_id": "ACME-WC-1200",
      "cooling": "water",                  // water | air
      "compressor": "centrifugal",         // centrifugal | screw
      "nominal_kw": 1200,
      "part_load_kw_per_tr": {"100": 0.60, "75": 0.52, "50": 0.46, "25": 0.52},  // AHRI 550/590 rating points
      "evap_dp_kpa": 55,
      "cond_dp_kpa": 60,                   // water-cooled only
      "min_evap_flow_pct": 40,             // optional, default 40
      "dimensions_m": {"L": 4.5, "W": 1.8, "H": 2.4},
      "operating_weight_kg": 8000,
      "electrical": {"voltage": 400, "phase": 3, "hz": 50},
      "ahri_cert": "1234567"               // optional
    }
  ]
}
```

Validation rejects the whole package if any row fails: missing fields, part-load keys other than 100/75/50/25,
kW/TR outside 0.2-2.5, or non-SI units. Every result that uses imported data cites `source_type: source_reference
(issue_date)` in its trace.

See [example-catalog.json](example-catalog.json) (a fictional brand, for testing the import only).
