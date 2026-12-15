# Architecture

The full Phase 1 plan (architecture, data model, dependency graph, roadmap) is in the project plan document.
This page summarises what is implemented.

## One live model

`services/engine/chillerdesign/model.py` holds **inputs only** (SI units). Every output is a node in
`engine.py`, wired through `graph.py`:

```
fluids ─┐
loads ── chillers ── flows ── topology ── pipes ── hydraulics ── pumps ─┐
                          └── tower ───────────────────────── aux ──────┤
                                                    energy ── boq ── lcc
                                                   controls ─┘
topology ── instruments ── controls   (field devices -> points list, alarms, controllers, sequences)
```

Drawings are built on demand from the same results (`chillerdesign/drawings/`, see [drawings.md](drawings.md)); the
drawing settings (`model.drawings`) are read only by the drawings, so editing the title block recomputes nothing.

- Each node declares the model paths it reads and the nodes it depends on.
- A patch (`{"path": "plant.n_duty", "value": 4}`) marks only the nodes that read that path, then recomputes them in
  topological order. A node whose output did not change stops propagation (early cut-off), so changing contingency %
  recomputes only `boq` and `lcc`.
- Pipe results are memoised by their inputs, so unchanged pipes are not re-sized.
- Every result carries a **trace** (formula, inputs with units, reference, sample-data flag). The UI's
  *Explain this number* panel and, in Phase 3, the calculation notes read the same traces.

## Two runtimes, one engine

The engine is pure Python (CoolProp is used when installed). The same code runs:

- in **FastAPI** (`chillerdesign/server.py`, JSON RPC at `/api/rpc`), with CoolProp for water and glycol;
- in the **browser** through Pyodide in a Web Worker, which powers the public demo on GitHub Pages. Without CoolProp
  water properties use published correlations (Kell density, Vogel viscosity, IAPWS-fitted cp), tested against CoolProp
  to 0.05 % (density) and 0.1 % (cp) for 4-45 °C.

## Change log and revisions

`session.py` records every patch with old/new values and the BOQ total before and after. Named revisions freeze the
inputs, the BOQ, key results and the equipment list; `compare()` returns the input changes grouped by tab, key result
deltas, equipment added/removed/changed and the BOQ difference by section and line. `export()` / `from_file()` save and
open a project file with the model, revisions and change log (see [controls.md](controls.md#revisions)).
