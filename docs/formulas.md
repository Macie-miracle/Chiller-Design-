# Formulas and references

| Calculation | Formula | Reference |
| --- | --- | --- |
| Design flow | Q = P / (ρ cp ΔT) | Energy balance |
| Pipe friction | Δp/L = f/D · ρv²/2, f from Colebrook-White | ASHRAE Handbook Fundamentals 2021, Ch. 22 |
| Pipe selection | smallest size with v ≤ v_max(DN) and Δp/L ≤ limit (400 Pa/m default) | ASHRAE Fundamentals Ch. 22 |
| Fittings | Δp = ΣK · ρv²/2 (GENERIC_SAMPLE K values) | ASHRAE Fundamentals Ch. 22 |
| Pump head | H = (Σ pipe + Σ fittings + Σ equipment) × (1 + margin) / ρg | ASHRAE HVAC Systems & Equipment Ch. 44 |
| Pump power | P = ρ g Q H / η; motor = next IEC 60072 size ≥ 1.15 P | IEC 60072-1 |
| IPLV | 1 / (0.01/A + 0.42/B + 0.45/C + 0.12/D), kW/TR | AHRI 550/590 (2023) |
| Tower | Q_rej = Q_evap + P_comp; flow = Q_rej/(ρ cp range); approach = CWS − WB | ASHRAE HVAC S&E Ch. 40 |
| Expansion tank | Vt = Vs[(v2/v1 − 1) − 3αΔt] / (1 − P1/P2) | ASHRAE HVAC S&E 2020 Ch. 13 |
| Make-up water | M = E + D + B; E = Q_rej/h_fg; B = E/(CoC − 1) − D | ASHRAE HVAC S&E Ch. 40 |
| Valve | Kv = Q/√(Δp/SG) (m³/h, bar); Cv = 1.156 Kv | IEC 60534-2-1 |
| Lifecycle cost | Capex + annual cost × [1 − (1 + r)^−n]/r | NIST Handbook 135 |
| Annual energy | Σ over time steps of plant power × step (chillers + pumps + fans + auxiliaries); KPI uses 576 representative hours | [simulation.md](simulation.md) |
| Chiller at any condition | P = Q × EIR_rated × f_PLR × COP_c,rated / COP_c; Q_cond = Q + P | [simulation.md](simulation.md) |
| Psychrometrics | h = 1.006 t + W (2501 + 1.86 t); p_ws Hyland-Wexler | ASHRAE Fundamentals 2021 Ch. 1 |

Unit tests in `services/engine/tests/test_calcs.py` reproduce each formula with a written hand calculation.
