# Simulation (Phase 3)

All simulation modes read the same project model as the calculations, schematic and BOQ. Equipment IDs
(CH-i, CHWP-i, PCHWP-i, SCHWP-i, CWP-i, CT, AHU-k / CV-AHU-k, J-Sk / J-Rk, P-...) are identical everywhere.
Every run returns a **run record**: inputs, assumptions, units, curve sources (with what each manufacturer power
curve includes), the model version (`chillerdesign-sim 0.3.0`) and an inputs hash, so a result can be reproduced.
Code: `services/engine/chillerdesign/sim/`.

## Modes

| Mode | What it solves | Main results |
| --- | --- | --- |
| Design point | Coincident peak from imported AHU/zone profiles (or design load split by AHU share), required vs selected capacity, then the plant operating point at the design weather | Peak, required/selected kW and TR, margin, CHW and CW flow, chiller power, heat rejection, plant COP, AHU air side |
| Hydraulic network | Flow and pressure in every pipe, fitting, valve, coil, evaporator/condenser and pump (Newton-Raphson on node pressures) | Flow at each coil, dp by component, most demanding circuit, pump operating points, branches with insufficient flow, decoupler direction |
| Annual energy | Hourly or sub-hourly (5-60 min) weather and load through the plant model with staging | Chiller and plant kW/kWh, peak demand, plant COP, operating hours, unmet cooling, TOU + demand cost, monthly table, CSV of every step |
| Dynamic & controls | Reduced-order transient: water volumes, thermal storage, sensor lag, valve travel, pump speed, chiller start delay, ramp, minimum run/off, staging delays | Temperature and power trends, start/stop events, setpoint recovery time, unmet periods, water-side energy balance |
| Refrigerant cycle | Single-stage vapour-compression cycle with CoolProp properties | State points, compressor power, COP, p-h diagram (only when the property model is loaded and the cycle is valid) |
| CFD | Case export (geometry, mesh guidance, BCs) for an external solver; validated result import | Intake temperature rise per unit, applied to condenser air (air-cooled) or tower wet-bulb (water-cooled) |

## Equipment models

**Vapour-compression chiller** (generic, `sim/equipment.py`)

- Rated part-load points (AHRI 550/590) are normalised to the full-load lift (the AHRI condenser relief is removed),
  giving f_PLR = EIR(PLR)/EIR(100 %) at constant lift.
- Lift: P = Q × EIR_rated × f_PLR × COP_c,rated / COP_c, with COP_c = T_e/(T_c − T_e), T_e = T_chws − 2 K,
  T_c = T_cond,leaving + 2 K (water) or T_air + 15 K × PLR (air).
- Condenser coupling: Q_cond = Q_evap + P (all input reaches the condenser, minus recovered heat when heat recovery is on);
  the condenser leaving temperature depends on Q_cond, so P and Q_cond are solved together (fixed point, 1e-6).
- Available capacity = nominal × (1 + c × (T_cond − T_cond,rated)), c = −1 %/K (GENERIC_SAMPLE).
- Below minimum turndown the chiller cycles (power scaled from the minimum-load point).
- At the rating condition the model returns exactly the rated COP (tested).

**Absorption chiller**: Q_gen = Q_evap / COP_th(PLR) (GENERIC_SAMPLE thermal COP curve), Q_rej = Q_evap + Q_gen + P_pump,
electrical input = solution pump. Generator heat is reported separately as thermal energy.

**Cooling tower**: approach = approach_d × (Q/Q_d)^0.75 at full fan speed; fans modulate (approach ∝ s^−0.5,
P_fan ∝ s³) to hold the condenser-water setpoint; design approach = CWS − design WB.

**Pumps**: quadratic curve through the design point, shut-off 1.25 × design head (GENERIC_SAMPLE). Variable-speed pumps
hold the DP setpoint at the index AHU; the annual run uses pump power from network solves at 7 load points.

**Coils / air side**: psychrometrics (Hyland-Wexler saturation pressure, ASHRAE Fundamentals 2021 Ch. 1); mixed air from
the outdoor-air fraction, leaving air at the supply setpoint and 95 % RH, moisture removed only below the dew point.

## Plant operating point (each time step)

Staging: chillers on = smallest count with load ≤ n × capacity × stage-up PLR. Water-cooled plants iterate
tower leaving water → condenser inlet → compressor power → condenser duty → tower until the change is below 0.005 K,
never below the chillers' minimum condenser water (tower bypass). Whole-plant electricity = chillers + CHW pumps +
CW pumps + tower or condenser fans + auxiliaries, each counted once (air-cooled condenser fans are not added when the
chiller curve already includes them).

## Verification (automated)

`sim/verify.py`, run by `pytest` (`tests/test_simulation.py`) and the Verification panel in the app.

Reference plant (`data/samples/reference.json`, editable): 1,000 kW evaporator duty, COP 5.0 compressor-only, CHW 7/12 °C,
CW 31→36 °C, 37 °C DB / 28 °C WB, water cp 4.18 kJ/kg·K, ρ 1,000 kg/m³, steady, all compressor input to the condenser,
no heat recovery, 30 kW additional auxiliaries.

| Check | Hand calculation | Specification |
| --- | --- | --- |
| CHW flow | 1000 / (4.18 × 5) | 47.8 L/s |
| Compressor power | 1000 / 5.0 | 200 kW |
| Condenser heat rejection | 1000 + 200 | 1,200 kW |
| CW flow | 1200 / (4.18 × 5) | 57.4 L/s |
| Tower range / approach | 36 − 31 / 31 − 28 | 5 / 3 K |
| Whole-plant demand | 200 + 30 | 230 kW |
| Plant COP / energy after 1 h | 1000 / 230 ; 230 × 1 h | 4.35 / 230 kWh |

When the reference plant is edited, the expected values are recomputed by hand from the edited inputs.

Scenarios: (1) closing one coil valve in a two-branch network gives zero flow in that branch and every junction balances;
(2) raising the load above one chiller's capacity in a two-chiller plant starts the second chiller exactly after the
stage-up delay plus the start delay; (3) switching the reference plant to dry air cooling removes the towers, CW pumps and
their BOQ lines, makes the condenser follow the outdoor dry-bulb, and changes the electrical loads.

## Limitations

- Generic equipment curves are GENERIC_SAMPLE data, not manufacturer data; import catalog data for design decisions.
- The dynamic model is reduced-order (well-mixed volumes); use it for control-sequence checks, not detailed transients.
- The refrigerant cycle is an idealised single-stage cycle; the plant simulation keeps using the chiller data.
- CFD is not solved in the app; only validated results from an external solver are shown or used.
- The plant-room layout and its IFC model (Phase 4, [drawings.md](drawings.md)) reuse the same equipment IDs.
