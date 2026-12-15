# Controls and revisions (Phase 5)

## One device list

`controls/instruments.py` generates the plant's field devices and equipment interfaces from the topology. Each device
has a tag, the topology item it is mounted on and its signals:

| Kind | Devices | Signals |
| --- | --- | --- |
| Chiller controller (`CH-n-CTL`) | one per chiller | enable (BO), status and common alarm (BI); setpoint, temperatures, % load, demand limit, power, run hours, fault code over BACnet |
| Flow switches (`FS-n01`, `FS-n02`) | evaporator and condenser of each chiller | BI |
| Motorised isolation valves (`MV-n01/02/03`) | chiller CHW (headered pumps), chiller CW, tower cell inlet | open command (BO), end switch (BI) |
| Pump drives / starters | variable-speed pumps: VFD; constant-speed pumps: starter | start/stop, status, fault; VFD speed command and feedback, power over BACnet |
| Tower cell fans | VFD and vibration switch per cell | as pumps, plus vibration trip |
| Plant sensors | CHW supply and return (`TT-101/102`), load flow (`FT-101`), loop DP at the index AHU (`DPT-101`), fill pressure (`PT-101`), outdoor air (`TT-001`, `MT-001`) | AI |
| Topology-specific | VP: chiller flow (`FT-102`) and `CV-BYP`; PS: primary supply and decoupler temperature, decoupler flow; water-cooled: CW temperatures, tower bypass `CV-TBYP`, make-up meter, conductivity | AI / AO / BO |
| AHU coil valves (`CV-AHU-n`) | one per AHU | position command and feedback (for reset requests) |

The same list draws the control schematic (Drawings, M-301), builds the points list, sizes the controllers and
prices the controls BOQ, so a tag means the same thing everywhere.

## Points list

`controls/points.py` turns every signal into a BACnet point: name `<group>.<tag>.<Point>`, object type and a unique
instance per type (`analog-input,1`...), units, I/O class (hardwired, BACnet integration or software) and trend
(15 min + change of value for analog points). The plant controller's own points (enable, mode, active setpoints,
reset requests, stage, lead chiller, plant load, power and efficiency, delta-T) are added as software points.

Export: CSV from the Controls tab, or the controls document (HTML / Word).

## Controller sizing

Hardwired points plus 20 % spare are fitted onto a plant controller (16 universal inputs, 8 AO, 8 BO) and as few
I/O expansion modules (16 UI, 8 AO, 8 BO) as needed; another controller is added when modules or BACnet integration
objects exceed one controller's limits. Universal inputs take AI and BI. These I/O figures are **GENERIC_SAMPLE**:
replace them with the selected BMS brand's product data.

## Controls BOQ

BOQ section 10 now comes from the points list instead of the Phase 2 concept estimate: controllers, I/O modules,
control panels, every field device by type (temperature sensors, flow meters, DP and pressure transmitters, flow
switches, valve actuators, water meter, conductivity controller, vibration switches), chiller BACnet interfaces,
wiring per hardwired point and engineering/commissioning per point. The tower bypass valve is priced in section 6.
All controls rates are PLACEHOLDER until you enter your own.

## Sequences of operation

`controls/sequences.py` writes the sequences for this plant: general, plant enable, chiller start/stop order,
staging (load and temperature conditions, delays, failure staging, minimum run/off times), plant reset by trim and
respond (loop DP first, then CHW supply temperature), pumps (variable primary, primary-secondary or constant
primary), minimum-flow bypass, condenser water and towers (or air-cooled head pressure), alarms and sensor failure.

The structure follows the chilled-water plant sequences of ASHRAE Guideline 36-2021. The text is written for this
project and paraphrased, not copied, so check it against the published Guideline and the equipment manufacturers'
requirements. Every number is a project value with the model path it comes from; edit a value in the Controls tab
and the sequences follow. Two inputs are new in Phase 5: the CHW supply reset range (`controls.chws_reset_k`,
default 2 K) and the minimum DP setpoint as a fraction of full demand (`controls.dp_reset_min_frac`, default 0.5).
The annual and dynamic simulations still use fixed setpoints; the reset is in the sequences only.

## Alarms

One list with device, condition, priority (1 critical to 3 advisory), delay and response: chiller faults and
failure to run, flow proving, drive and starter faults, valve end-switch mismatch, fan vibration, high CHW supply,
low delta-T, low chiller flow (VP) or decoupler deficit flow (PS), low condenser water, conductivity, fill pressure
and sensor failures.

## Revisions

- **Save** a revision with a label and description (Revisions tab). It freezes the inputs, the BOQ, key results and
  the equipment list. Labels must be unique.
- **Compare** any revision with another or with the current design:
  - input changes grouped by tab (Project, Brand, Loads, Plant, Piping and hydronics, Simulation, Controls, BOQ,
    Drawings);
  - key results side by side with the change and percentage: design load, chillers, plant power and kW/TR, IPLV,
    annual energy and cost, highest pump head, pump motors, CHW main size, BMS points, BOQ total, lifecycle cost;
  - equipment added, removed or changed (for example pumps re-selected);
  - BOQ by section and line by line, with the CSV download.
- **Project file**: *Save file* now writes the model, the revisions (with their BOQs) and the change log. Older files
  that hold only a model still open. Revisions saved by an older version are recomputed from their inputs when
  compared.
- The drawings print the revision table from the same records.

The three sample projects open with a short history:

| Sample | Rev A | Rev B |
| --- | --- | --- |
| Office | Concept design | CHW delta-T 5.5 to 7 K |
| Hospital | Primary-secondary pumping | Variable primary pumping |
| Data centre | 2 + 1 chillers | 3 + 1 chillers |

## Verification

`tests/test_controls.py` checks, for variable primary, primary-secondary, constant primary and air-cooled plants:
points equal the device signals, BACnet objects and point names are unique, totals add up; every chiller, pump and
tower cell is controlled; controller sizing covers the I/O plus spare and is minimal; BOQ quantities equal the
device and point counts; sequences quote the Controls-tab values and only existing tags, and match the plant type;
a controls change does not recompute the hydraulics; revision comparison groups inputs by tab, its BOQ section
differences add up, equipment changes are found; project files round-trip with revisions and the change log; the
samples open with their history and the drawings show it.
