# ChillerDesign

Chilled-water plant design from **one live project model**: loads, plant configuration, equipment selection,
pipe and pump sizing, BOQ (and, in later phases, the 8,760-hour simulation, CAD drawings, calculation notes and
controls) are all generated from the same model and update automatically when anything changes.

**Try it:** https://macie-miracle.github.io/chiller-design-/ (the calculation engine runs in your browser; nothing to install).

> **Data policy.** The app ships with brand-neutral **GENERIC_SAMPLE** equipment data and **PLACEHOLDER** unit rates,
> labelled everywhere they are used. It never invents manufacturer performance data. Load real catalogs or AHRI
> certified data through the documented [import format](libraries/schema/README.md), and your own rates in the BOQ tab.

## Status

| Phase | Scope | Status |
| --- | --- | --- |
| 1 | Architecture, data model, dependency graph | Done ([plan](docs/architecture.md)) |
| 2 | MVP: Brand tab, plant configurator, calculations, live BOQ | **This release** |
| 3 | 8,760-hour simulation, what-if sliders, calculation notes (PDF/Word) | Next |
| 4 | CAD drawings (DXF/PDF/IFC), printing with title blocks | Planned |
| 5 | Controls (Guideline 36 sequences, BACnet points), revision comparison UI | Planned |

### What Phase 2 does

- **Live schematic canvas** (React Flow): drag a duty or standby chiller onto the canvas, delete one, move items.
  Pipes show size and velocity, coloured by temperature or by velocity against the limit, with animated flow.
- **Brand tab**: Brand-neutral, Carrier, Trane, Daikin, YORK, LG, Armstrong, custom brands; BMS brands (Johnson Controls,
  Siemens, Honeywell, Schneider Electric, Trane, generic BACnet); per-category overrides; catalog import; side-by-side
  brand comparison (capex, kW/TR, IPLV, lifecycle cost, footprint) for brands with data loaded.
- **Project**: location and design conditions, SI/IP and TR/kW toggles, codes, currency, time-of-use tariff with demand charge.
- **Loads**: quick estimate by building type and area, peak from HAP/TRACE, or an imported 8,760-hour CSV.
- **Plant**: water/air-cooled, centrifugal/screw, variable primary or primary-secondary, N or N+1, temperatures, fluid
  (glycol in server mode), and an **option generator** that ranks 3-5 alternatives by capex, kW/TR, annual energy and lifecycle cost.
- **Calculations** (every value clickable: *Explain this number* shows formula, inputs and reference): fluid properties,
  chiller selection and IPLV (AHRI 550/590), flows, Darcy-Weisbach/Colebrook pipe sizing for every pipe, index-circuit pump
  head and motor selection, cooling tower heat rejection/approach/range, expansion tank, make-up water, bypass valve Kv/Cv.
- **BOQ**: 12 sections with quantities from the model (pipe lengths and fitting counts from the topology), editable rates,
  waste and contingency, **Excel export with live formulas**, change log with the BOQ cost difference of each change, and
  saved revisions with a quantity/cost comparison.
- Inline warnings with suggested fixes, quick/expert modes, light/dark mode, desktop and tablet layouts, three sample
  projects (office, hospital, data centre).

## Run locally

```bash
# Engine + API
cd services/engine
pip install -e ".[dev,server]"
pytest -q                                # 42 tests, hand calculations included
uvicorn chillerdesign.server:app --reload  # http://localhost:8000/docs

# Web app (in-browser engine)
cd apps/web
npm install
npm run dev
# or against the Python server (adds CoolProp, glycol):
VITE_API_URL=http://localhost:8000 npm run dev
```

## Repository layout

```
apps/web/                 React + TypeScript client (React Flow canvas, tabs, Pyodide worker)
services/engine/          Python engine (pure Python; CoolProp optional) + FastAPI server
  chillerdesign/model.py      project model (inputs only, SI internally)
  chillerdesign/graph.py      dependency graph with dirty-marking and early cut-off
  chillerdesign/engine.py     calculation nodes wired into the graph
  chillerdesign/calcs/        fluids, pipes, chillers, pumps, tower, auxiliaries, topology, loads
  chillerdesign/boq.py        quantity take-off, pricing, revision diff
  chillerdesign/options.py    option generator and ranking
  chillerdesign/data/         GENERIC_SAMPLE library, placeholder rates, sample projects
libraries/schema/         catalog import format
docs/                     architecture and formula references
```

## Licence

MIT, see [LICENSE](LICENSE). Brand names are trademarks of their owners and are used only to identify data sources.
