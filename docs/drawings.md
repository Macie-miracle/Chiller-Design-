# Drawings (Phase 4)

Every sheet is generated from the live project model and the engine results. There is nothing to redraw: change
the chiller count, the pumping arrangement or a design temperature and the schematic, the plant room, the riser,
the control schematic and the schedules follow, with the same tags, pipe IDs and DN sizes as the calculations, the
points list and the BOQ.

## Sheets

| No. | Title | Scale | Generated from |
| --- | --- | --- | --- |
| M-001 | Chilled and condenser water flow schematic | NTS | topology, pipe sizing, pump and chiller selection, tower sizing |
| M-101 | Plant room layout, plan | standard scale that fits the sheet (1:20 to 1:500) | `drawings/plantroom.py` arrangement |
| M-201 | Riser diagram | NTS | main and branch sizes, AHU list, static height, floor height |
| M-301 | Control schematic | NTS | the schematic plus the field-device list (`controls/instruments.py`) |
| M-401 | Equipment schedules | - | chiller, pump, tower, valve, ancillary and pipe-length data |

Numbers take the project prefix when one is set (`PRJ01-M-001`). Sheet sizes are ISO 216 A0 to A4, landscape.
Border margins follow ISO 5457 (20 mm binding edge, 10 mm elsewhere).

## Title block and revisions

The title block shows company, project number, project and client, drawing title, status (default
*PRELIMINARY - NOT FOR CONSTRUCTION*), drawn / checked / approved, scale and sheet size, date, drawing number,
revision and sheet count. When the design uses GENERIC_SAMPLE equipment data the title block says so.

The revision table prints the revisions saved in the BOQ tab (label, date, description, BOQ total) from the same
records as the change log, so the drawings and the revision history cannot disagree. The current revision is the
latest saved one.

## Outputs

| Format | What you get | Notes |
| --- | --- | --- |
| PDF | One page per sheet at true paper size | Vector, standard Helvetica fonts. Print at 100 % for the stated scale. |
| DXF | AutoCAD R12 (AC1009) ASCII, one file per sheet or all sheets in a zip | Readable by every CAD program. Units are sheet millimetres (1 unit = 1 mm on paper); for M-101 multiply by the scale for real-world size. |
| SVG | One sheet, in millimetres | Used for the in-app preview. |
| IFC | IFC4 model of the plant room and roof | Typed elements (IfcChiller, IfcPump, IfcCoolingTower, IfcTank, IfcElectricDistributionBoard, IfcPipeSegment, IfcWall, IfcBuildingElementProxy) with a `ChillerDesign_Data` property set each. GlobalIds are stable per project and tag. |

DWG is not produced: writing DWG needs a licensed library (ODA). Every CAD program that opens DWG also opens DXF.

### Layers

Layers follow an ISO 13567-style naming (agent - element - presentation):

| Layer | Content | Colour (ACI) | Line |
| --- | --- | --- | --- |
| `M-PIPE-CHWS` / `M-PIPE-CHWR` | Chilled-water supply / return | 5 / 4 | continuous / dashed |
| `M-PIPE-CWS` / `M-PIPE-CWR` | Condenser-water supply / return | 3 / 30 | continuous / dashed |
| `M-PIPE-BYPS` | Bypass and decoupler | 6 | continuous |
| `M-EQPM`, `M-EQPM-STBY`, `M-EQPM-CLRN` | Equipment, standby equipment, service clearances | 7, 8, 9 | |
| `M-VALV`, `M-INST`, `M-CTRL-SGNL` | Valves, instruments, control network | 7, 6, 6 | |
| `M-ANNO-TEXT`, `M-ANNO-DIMS`, `M-ANNO-TABL` | Labels, dimensions, schedules | 7, 8, 7 | |
| `A-WALL`, `A-GRID` | Plant room walls, levels | 8, 9 | |
| `G-ANNO-BORD`, `G-ANNO-TTLB`, `G-ANNO-TEXT` | Border, title block, notes | 7 | |

## Plant room arrangement

`drawings/plantroom.py` places the chillers in a row with the catalogue footprint (L x W x H), the service
clearance from the library (1.2 m generic) between them and a tube-pull zone equal to the chiller length at one end
(water-cooled). Pumps sit in a row across a 1.5 m access aisle, with the headers alongside; expansion tank, air
separator, water treatment skid, MCC/VFD panels and the plant controller panel sit at the end of the pump row.

Chiller sizes come from the selected catalogue item. Pump, tank, panel and tower footprints have no catalogue data in
the generic library, so they are **GENERIC_SAMPLE estimates** (pump length 0.9 + 0.35 kW^0.4 m; tank height twice
its diameter; tower cell plan area about 90 kW of heat rejection per m²). The arrangement is for space planning and
must be checked against the selected manufacturers' dimension drawings.

The scale of M-101 is the largest standard scale (1:20 ... 1:500) at which the room, its dimensions and labels fit
the content area of the chosen sheet, so the printed plan measures true at that scale.

## Riser

Levels are spaced at the floor-to-floor height (Drawings tab, default 4 m) over the static height entered in the
piping settings; the roof is one level above. AHUs are spread over the levels with the index (last) AHU at the top.
To place an AHU on a specific level, add `"level": n` to that AHU in the project file.

## Readability

Not-to-scale sheets are fitted to the content area. When the smallest lettering on a sheet falls below 1.4 mm (large
plants on small sheets) the sheet notes say so and recommend A1 or A0; ISO 3098 recommends at least 1.8 mm.

## Verification

`tests/test_drawings.py` checks, for every plant type (variable primary, primary-secondary, constant primary,
air-cooled, absorption):

- every sheet builds and stays inside the sheet border, on every sheet size;
- every DN on the schematic comes from the pipe sizing and every pump and chiller tag appears;
- the schedules list each selected chiller and pump;
- the plan is at a standard scale, uses the catalogue chiller footprint, has no overlapping equipment and its
  overall dimension text matches the layout;
- PDF: one page per sheet at true size; DXF: read back by ezdxf with no audit errors; IFC: no schema errors in
  IfcOpenShell's validator, element counts match the design, GlobalIds unique and stable;
- title-block settings and saved revisions appear on the sheets, and changing drawing settings recomputes no
  calculation and adds nothing to the change log.
