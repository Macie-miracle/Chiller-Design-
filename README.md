# ChillerDesign

Chilled-water plant design from **one live project model**: loads, plant configuration, equipment selection,
pipe and pump sizing, simulation, calculation notes and BOQ (and, in later phases, CAD drawings and control
sequences) are all generated from the same model and update automatically when anything changes.

**Try it:** https://macie-miracle.github.io/Chiller-Design-/ (the calculation engine runs in your browser; nothing to install). The address is case-sensitive.

> **Data policy.** The app ships with brand-neutral **GENERIC_SAMPLE** equipment data and **PLACEHOLDER** unit rates,
> labelled everywhere they are used. It never invents manufacturer performance data. Load real catalogs or AHRI
> certified data through the documented [import format](libraries/schema/README.md), and your own rates in the BOQ tab.

## Status

| Phase | Scope | Status |
| --- | --- | --- |
| 1 | Architecture, data model, dependency graph | Done ([plan](docs/architecture.md)) |
| 2 | MVP: Brand tab, plant configurator, calculations, live BOQ | Done |
| 3 | Simulation (design point, hydraulic network, annual, dynamic, refrigerant cycle, CFD import), calculation notes | Done |
| 4 | Drawings: flow schematic, plant room plan, riser, control schematic, schedules; PDF/DXF/SVG/IFC export with title blocks | Done |
| 5 | Controls: sequences of operation, BACnet points list, alarms, controller sizing, controls BOQ; revision comparison | **This release** |

### What Phase 5 adds

- **Controls tab**: sequences of operation written for this plant (structure after the chilled-water plant
  sequences of ASHRAE Guideline 36-2021, paraphrased), with every number taken from the Controls-tab values; a
  BACnet points list (object types and instances, hardwired / integration / software, trends); an alarm list;
  controller and I/O module sizing with 20 % spare. Export as HTML, Word or CSV. See [docs/controls.md](docs/controls.md).
- **Controls BOQ** from the points list: controllers, modules, every field device, chiller BACnet interfaces, wiring
  and engineering per point (replaces the Phase 2 concept estimate).
- **Revisions tab**: save, then compare any two revisions (or a revision and the current design): input changes
  grouped by tab, key results with % change, equipment added/removed/changed, BOQ by section and by line, CSV.
- **Project file** keeps revisions and the change log; the three samples open with a revision history.

### What Phase 4 adds

- **Drawings tab** with five sheets generated from the live model: M-001 flow schematic, M-101 plant room plan (to a
  standard scale), M-201 riser diagram, M-301 control schematic with tagged field devices, M-401 equipment schedules.
  Change the design and every sheet follows. See [docs/drawings.md](docs/drawings.md).
- **Exports**: PDF set at true paper size (A0-A4), DXF R12 per sheet or zipped (ISO 13567-style layers), SVG, and an
  **IFC4 model** of the plant room and roof (typed equipment with property sets, validated with IfcOpenShell).
- **Title block** with company, project number, drawn/checked/approved, status, sheet numbering prefix, and a
  revision table printed from the saved revisions.
- **Field-device list** (`controls/instruments.py`): temperature, flow and DP transmitters, flow switches, motorised
  and control valves, drives and chiller interfaces, with their I/O. The control schematic uses it now; the Phase 5
  points list will build on the same tags.
- All pure Python with no new runtime dependencies, so it runs in the browser demo as well as on the server.

### What Phase 3 adds

- **Simulation tab** with four modes (design-point sizing, hydraulic network, part-load and annual energy at 5-60 min
  steps, dynamic operation and controls with play/pause/step) and two specialist studies (refrigerant cycle with CoolProp,
  CFD case export and validated result import). See [docs/simulation.md](docs/simulation.md).
- **AHU coil branches** replace the single building load: each AHU has its own share, outdoor-air fraction, room state and
  optional 8,760-h profile (coincident peak), its own control valve in the BOQ, and its own branch in the network.
- **Plant types**: constant primary (3-way valves), variable primary, primary-secondary (decoupler flow and reversal),
  water- and air-cooled vapour compression, single- or double-effect absorption, thermal storage, condenser heat recovery.
- **Schematic layers** (fluid flow, heat, electrical, control signals), arrows from the calculated flow direction, and an
  **inspector**: click a pipe for flow, temperatures and pressure drop; click a component for its operating point, inputs,
  limits and source data. A process view shows the building-air, chilled-water, refrigerant and condenser-water / dry-air paths.
- **Controls tab**: editable setpoints, staging thresholds and delays, minimum run/off times, sensor and actuator response.
- **Compare** alternatives (1 large vs 2 staged chillers, air vs water, CHW reset): delivered cooling, peak power, annual
  energy, operating hours, cost; **Adopt** applies a design alternative to the project (schedule, schematic and BOQ follow).
- **Reference plant** (1,000 kW acceptance test) with automated verification in the app and in `pytest`.
- **Calc Notes tab**: HTML / Word / print-to-PDF document with every formula, input, source and simulation run record.
  Also in **Mathcad** (worksheet, export .xmcd) and **MATLAB** (script, export .m that reproduces the results and checks
  them against the engine) styles, each with a Copy button. See [docs/calc-notes.md](docs/calc-notes.md).
- Annual energy on the KPI bar now comes from the plant simulation (representative days) instead of the EFLH screening.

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
pytest -q                                # 121 tests: calculations, reference plant, drawings, controls, revisions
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
  chillerdesign/sim/          equipment models, hydraulic network, annual/dynamic runs, refrigerant, CFD, verification
  chillerdesign/calcnotes.py  calculation notes (HTML / Word)
  chillerdesign/drawings/     sheets, plant room arrangement, SVG / PDF / DXF / IFC writers
  chillerdesign/controls/     field devices, BACnet points, alarms, controller sizing, sequences of operation
  chillerdesign/data/         GENERIC_SAMPLE library, placeholder rates, sample projects
libraries/schema/         catalog import format
docs/                     architecture and formula references
```

## Licence

MIT, see [LICENSE](LICENSE). Brand names are trademarks of their owners and are used only to identify data sources.
