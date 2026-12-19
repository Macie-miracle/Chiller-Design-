# Calculation notes: report, Mathcad and MATLAB styles

The Calc Notes tab writes the same design calculations in three styles. All three come from the live model, so
equipment IDs (CH-1, CHWP-1, P-HDR-CHWS, ...) and values are the ones on the schematic, in the schedules and in the BOQ.

| Style | Preview | Copy | Export |
| --- | --- | --- | --- |
| Report | full notes: basis of design, every traced value, schedules, simulation runs, verification | - | HTML, Word (.doc), print to PDF |
| Mathcad | worksheet: inputs with units, equations, results with the engine value beside each | lines in Mathcad typing order (`:` for `:=`, `.` for a subscript) | **.xmcd** worksheet |
| MATLAB | commented script | the whole script, ready to paste in the MATLAB editor | **.m** script |

## What the Mathcad and MATLAB sheets contain

`services/engine/chillerdesign/mathnotes.py` builds one list of steps and writes it three ways:

1. Cooling load and TR; chiller sizing (required capacity, selected model, margin).
2. Chiller input power: rated kW/TR from the equipment data x a design-condition factor from the equipment model.
3. CHW and CW flow per chiller, condenser heat (Q_ev + P + Q_gen), range.
4. Cooling tower approach, total heat rejection, fan power.
5. Pipe sizing per group of pipes with the same flow and diameter (IDs listed): velocity, Reynolds number,
   Colebrook friction factor (`root` in Mathcad, `fzero` in MATLAB), pressure gradient.
6. Pump head (index circuit pressure drops x margin) and shaft power per pump tag.
7. Design-point plant power (chillers + pumps + fans + auxiliaries, counted once), plant COP, kW/TR, energy after 1 h.
8. Annual energy cost (TOU energy + demand charge, + heat input for absorption), present-value factor, life-cycle cost.

Inputs that come from the engine's equipment model or from GENERIC_SAMPLE data say so in their source note.

## MATLAB / Octave

Units are variables (`kW = 1e3`, `L = 1e-3`, `hr = 3600` ...), so `V_chw = Q_ch/(rho_chw*cp_chw*dT_chw)` is the
hand formula and `V_chw/(L/s)` prints it in L/s. The script ends by comparing every result with the engine value
and stops with an error if one differs by more than its tolerance (0.2 %, 0.3 % for pump heads whose inputs are
rounded to 0.01 kPa as in the report). The exported file name is a valid MATLAB identifier so `run` works.
Tested with GNU Octave 8.4 (`tests/test_mathnotes.py` runs it when `octave-cli` is installed).

## Mathcad file format

Export writes **XMCD**, the XML worksheet format of Mathcad 14 and 15 (`worksheet30` / `math30` namespaces,
version 3.0.3). Each input and equation is a live math region with Mathcad's built-in SI units (kW, L, s, Pa, kPa,
hr, ...; TR is defined in the sheet), and each result is an evaluation with a unit override. Mathcad recalculates
on open. Mathcad Prime does not open .xmcd directly; Prime 3.0 and later convert it with the XMCD/MCD converter
included with Prime and save it as .mcdx. Writing .mcdx directly was not done: it is a packaged format without a
published schema, and a file Prime cannot read is worse than a converted one.

Checks done without Mathcad: the XML is well formed, every element/parent pair and attribute used also appears in
worksheets saved by Mathcad 14/15, region IDs are unique, math regions run top to bottom without overlapping, and
every name is defined above its first use. Opening the file in Mathcad itself has not been tested.
