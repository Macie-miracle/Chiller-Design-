"""Phase 3 simulation: reference-plant acceptance, the three behaviour scenarios and model checks."""
import copy

import pytest

from chillerdesign import api, fluids
from chillerdesign.engine import collect, new_graph
from chillerdesign.model import default_ahus, default_model
from chillerdesign.sim import cfd, dynamic, hydraulic, refrigerant, runs, scenarios, verify
from chillerdesign.sim.equipment import chiller_point, tower_point
from chillerdesign.sim.plant import context, operate


def data_for(m):
    return collect(new_graph().run(m), m)["data"]


# --- acceptance: 1,000 kW reference plant -------------------------------------------------------

@pytest.fixture(scope="module")
def ref():
    m = verify.reference_model()
    return m, data_for(m)


def test_reference_acceptance_values(ref):
    m, d = ref
    dp = runs.design_point(m, d)["results"]
    op = dp["operating_point"]
    an = runs.annual(m, d, hours=1, keep_series=False)["results"]
    assert round(dp["chw_flow_m3s"] * 1000, 1) == 47.8
    assert round(op["chiller_kw"], 1) == 200.0
    assert round(op["q_rej_kw"], 1) == 1200.0
    assert round(dp["cw_flow_m3s"] * 1000, 1) == 57.4
    assert round(op["range_k"], 2) == 5.0 and round(op["approach_k"], 2) == 3.0
    assert round(an["peak_demand_kw"], 1) == 230.0
    assert round(an["plant_cop"], 2) == 4.35
    assert round(an["plant_kwh"], 1) == 230.0


def test_reference_checks_all_pass_and_follow_edits():
    r = verify.reference_checks()
    assert r["all_pass"] and r["unedited_reference"]
    m = verify.reference_model()
    m["loads"]["peak_kw"] = 800.0  # edited reference: hand-calc expectations follow the inputs
    r2 = verify.reference_checks(m)
    assert not r2["unedited_reference"]
    assert r2["all_pass"], [c for c in r2["checks"] if not c["pass"]]
    comp = next(c for c in r2["checks"] if c["name"] == "Compressor power")
    assert comp["expected"] == pytest.approx(160.0, abs=0.01)


def test_scenario_close_one_coil_valve():
    s = verify.scenario_valve_closed()
    assert s["all_pass"], s["checks"]
    assert s["details"]["closed"]["AHU-2"] == 0.0


def test_scenario_second_chiller_follows_staging_delays():
    s = verify.scenario_second_chiller()
    assert s["all_pass"], s["checks"]


def test_scenario_switch_to_air_cooling():
    s = verify.scenario_air_cooled()
    assert s["all_pass"], s["checks"]
    assert s["details"]["air"]["boq_total"] != s["details"]["water"]["boq_total"]


# --- equipment models ---------------------------------------------------------------------------

def test_chiller_model_returns_rated_cop_at_rating():
    from chillerdesign import library

    item = next(c for c in library.generic()["chillers"] if c["model_id"] == "GEN-WC-CEN-300")
    r = item["rating"]
    pt = chiller_point(item, item["nominal_kw"], r["chws_c"], t_cw_in=r["cond_entering_c"])
    assert pt.cop == pytest.approx(3.5169 / item["part_load_kw_per_tr"]["100"], rel=1e-3)
    assert pt.q_cond_kw == pytest.approx(pt.q_evap_kw + pt.power_kw)


def test_condenser_inlet_affects_compressor_power():
    from chillerdesign import library

    item = next(c for c in library.generic()["chillers"] if c["model_id"] == "GEN-WC-CEN-300")
    cold = chiller_point(item, 800, 6.7, t_cw_in=24.0)
    hot = chiller_point(item, 800, 6.7, t_cw_in=32.0)
    assert hot.power_kw > cold.power_kw and hot.q_cond_kw > cold.q_cond_kw


def test_tower_fan_speed_holds_setpoint():
    design = {"q_rej_kw_each": 1200, "approach_k": 3.0, "fan_kw_each": 12.0}
    full = tower_point(1200, 57.4, 4180, 28.0, 1, design, 31.0)
    part = tower_point(900, 57.4, 4180, 28.0, 1, design, 31.0)
    assert full.fan_speed == pytest.approx(1.0) and full.t_out_c == pytest.approx(31.0)
    assert part.fan_speed < 1.0 and part.t_out_c == pytest.approx(31.0, abs=0.05)
    assert part.fan_kw < full.fan_kw


def test_heat_recovery_reduces_rejection():
    m = verify.reference_model()
    m["plant"]["heat_recovery"] = True
    m["plant"]["heat_recovery_fraction"] = 0.3
    d = data_for(m)
    r = operate(context(m, d), 1000, 37, 28)
    assert r["q_recovered_kw"] == pytest.approx(360, rel=0.01)
    assert r["q_rej_kw"] == pytest.approx(840, rel=0.01)


# --- hydraulic network -----------------------------------------------------------------------------

@pytest.mark.parametrize("topology", ["variable_primary", "primary_secondary", "constant_primary"])
def test_network_converges_and_conserves_mass(topology):
    m = default_model()
    m["plant"]["topology"] = topology
    d = data_for(m)
    r = hydraulic.solve_chw(m, d, load_frac=1.0)
    assert r["converged"]
    assert max(abs(v) for v in r["junction_balance_m3s"].values()) < 1e-6
    for c in r["coils"]:
        if topology == "constant_primary":  # three-way valves at full demand: no throttling, unbalanced
            assert c["flow_m3s"] > 0.9 * c["required_m3s"]
        else:
            assert c["flow_m3s"] == pytest.approx(c["required_m3s"], rel=0.06)
    cw = hydraulic.solve_cw(m, d)
    assert cw["converged"]


def test_variable_speed_pumps_slow_down_at_part_load():
    m = default_model()
    d = data_for(m)
    full = hydraulic.solve_chw(m, d, load_frac=1.0)
    half = hydraulic.solve_chw(m, d, load_frac=0.5)
    assert half["pump_speed"] < full["pump_speed"]
    assert sum(p["elec_kw"] for p in half["pumps"]) < sum(p["elec_kw"] for p in full["pumps"])


def test_primary_secondary_decoupler_reverses():
    m = default_model()
    m["plant"]["topology"] = "primary_secondary"
    d = data_for(m)
    low = hydraulic.solve_chw(m, d, load_frac=0.4)
    assert low["decoupler_flow_m3s"] > 0  # surplus primary flow goes supply -> return
    # starve the primary loop: only one primary pump with the full secondary demand
    pumps_on = {p["tag"]: (p["role"] != "primary_constant" or p["tag"] == "PCHWP-1") and not p["standby"]
                for p in d["pumps"]["list"]}
    hi = hydraulic.solve_chw(m, d, load_frac=1.0, pumps_on=pumps_on)
    assert hi["decoupler_flow_m3s"] < 0
    assert "return to supply" in hi["decoupler_direction"]


# --- plant types ---------------------------------------------------------------------------------------

def test_absorption_plant_reports_heat_input():
    m = default_model()
    m["plant"]["chiller_type"] = "absorption"
    d = data_for(m)
    assert d["chillers"]["model"]["compressor"] == "absorption_single"
    r = operate(context(m, d), 2000, 35, 28)
    assert r["q_gen_kw"] > r["delivered_kw"]  # COP_thermal ~0.7
    assert r["q_rej_kw"] == pytest.approx(r["delivered_kw"] + r["q_gen_kw"] + r["chiller_kw"], rel=1e-6)
    assert any(l["key"].startswith("chiller_water_absorption") for s in d["boq"]["sections"] for l in s["lines"])


def test_constant_primary_uses_three_way_valves():
    m = default_model()
    m["plant"]["topology"] = "constant_primary"
    d = data_for(m)
    assert all(c.get("valve") == "3way" for c in d["topology"]["components"] if c["type"] == "ahu")
    assert any(l["key"].startswith("three_way_valve_each") for s in d["boq"]["sections"] for l in s["lines"])


def test_ahu_list_drives_topology_and_boq():
    m = default_model()
    m["loads"]["ahus"] = default_ahus(6)
    d = data_for(m)
    assert sum(1 for c in d["topology"]["components"] if c["type"] == "ahu") == 6
    n_valves = sum(l["qty"] for s in d["boq"]["sections"] for l in s["lines"] if l["key"].startswith("control_valve_each")
                   and "AHU" in l["description"])
    assert n_valves == 6


# --- run modes ---------------------------------------------------------------------------------------------

def test_design_point_coincident_peak_from_profiles():
    m = default_model()
    m["loads"]["ahus"] = default_ahus(2)
    m["loads"]["ahus"][0]["hourly_kw"] = [100.0 if h % 24 == 10 else 10.0 for h in range(8760)]
    m["loads"]["ahus"][1]["hourly_kw"] = [100.0 if h % 24 == 16 else 10.0 for h in range(8760)]
    d = data_for(m)
    r = runs.design_point(m, d)["results"]
    assert r["coincident_peak_kw"] == pytest.approx(110.0)
    assert r["sum_of_peaks_kw"] == pytest.approx(200.0)


def test_annual_energy_adds_up_and_typical_year_agrees():
    m = default_model()
    d = data_for(m)
    a = runs.annual(m, d, keep_series=False)["results"]
    parts = a["chiller_kwh"] + a["chw_pump_kwh"] + a["cw_pump_kwh"] + a["fan_kwh"] + a["aux_kwh"]
    assert parts == pytest.approx(a["plant_kwh"], rel=1e-6)
    assert a["cooling_kwh"] + a["unmet_kwh"] == pytest.approx(a["load_kwh"], rel=1e-6)
    ty = runs.typical_year(m, d)
    assert ty["plant_kwh"] == pytest.approx(a["plant_kwh"], rel=0.03)
    assert d["energy"]["annual_kwh"] == pytest.approx(ty["plant_kwh"])


def test_subhourly_run_close_to_hourly():
    m = default_model()
    d = data_for(m)
    h = runs.annual(m, d, hours=24 * 7, keep_series=False)["results"]
    q = runs.annual(m, d, hours=24 * 7, timestep_min=15, keep_series=False)["results"]
    assert q["steps"] == 4 * h["steps"]
    assert q["plant_kwh"] == pytest.approx(h["plant_kwh"], rel=0.03)


def test_run_record_is_reproducible():
    m = default_model()
    d = data_for(m)
    rec = runs.design_point(m, d)
    for k in ("model_version", "engine_inputs_hash", "units", "assumptions", "curve_sources", "inputs"):
        assert rec[k]
    assert runs.design_point(m, d)["engine_inputs_hash"] == rec["engine_inputs_hash"]


def test_dynamic_energy_balance_and_events():
    m = default_model()
    d = data_for(m)
    r = dynamic.simulate(m, d)["results"]
    assert r["converged"]
    assert abs(r["energy_balance_residual_pct"]) < 0.1
    assert any(e["kind"] == "event" for e in r["events"])
    assert len(r["trend"]["t_min"]) > 10


def test_dynamic_closed_valve_and_setpoint_events():
    m = default_model()
    m["simulation"]["dynamic"]["events"] = [{"t_min": 2, "kind": "valve", "target": "AHU-1", "value": 0.0},
                                            {"t_min": 10, "kind": "setpoint", "value": 8.0}]
    d = data_for(m)
    r = dynamic.simulate(m, d)["results"]
    assert r["trend"]["valve_AHU-1"][-1] == 0.0
    assert r["trend"]["setpoint_c"][-1] == 8.0


# --- specialist studies ----------------------------------------------------------------------------------

@pytest.mark.skipif(fluids.coolprop() is None, reason="CoolProp not installed")
def test_refrigerant_cycle_energy_balance():
    m = default_model()
    d = data_for(m)
    r = refrigerant.cycle(m, d)
    assert r["valid"]
    assert r["energy_balance_kw"] == pytest.approx(0.0, abs=1e-6)
    assert 3.0 < r["cop"] < 9.0
    assert r["states"][3]["quality"] > 0


def test_refrigerant_not_shown_without_property_model(monkeypatch):
    monkeypatch.setattr(refrigerant, "property_library", lambda: None)
    m = default_model()
    r = refrigerant.cycle(m, data_for(m))
    assert not r["valid"] and "CoolProp" in r["reason"]


def test_cfd_result_must_match_case_and_converge():
    m = verify.reference_model()
    m["plant"]["cooling"] = "air"
    m["plant"]["compressor"] = "screw"
    d = data_for(m)
    cs = cfd.case(m, d)
    ex = copy.deepcopy(cs["result_example"])
    for u in ex["units"]:
        u["inlet_temp_rise_k"] = 2.0
    assert cfd.validate_result(m, d, ex)["valid"]
    assert not cfd.validate_result(m, d, dict(ex, converged=False))["valid"]
    assert not cfd.validate_result(m, d, dict(ex, case_id="stale"))["valid"]
    assert not cfd.validate_result(m, d, dict(ex, units=[]))["valid"]


def test_cfd_import_raises_condenser_air_temperature():
    st = api.open_project(api.sample("reference"))
    sid = st["session"]
    api.patch(sid, [{"path": "plant.cooling", "value": "air"}, {"path": "plant.compressor", "value": "screw"},
                    {"path": "simulation.auxiliary_override_kw", "value": None}])
    before = api.SESSIONS[sid].result["data"]["energy"]["annual_kwh"]
    cs = api.simulate(sid, "cfd")["results"]["case"]
    ex = copy.deepcopy(cs["result_example"])
    for u in ex["units"]:
        u["inlet_temp_rise_k"] = 3.0
    out = api.cfd_import(sid, ex)
    assert out["validation"]["valid"]
    assert out["state"]["results"]["data"]["energy"]["annual_kwh"] > before


# --- scenarios, API, calc notes ------------------------------------------------------------------------------

def test_compare_one_vs_two_chillers():
    m = default_model()
    res = scenarios.compare(m, scenarios.PRESETS[0]["alternatives"])
    a, b = res["rows"]
    assert a["delivered_cooling_kwh"] == pytest.approx(b["delivered_cooling_kwh"], rel=1e-6)
    assert len(b["chiller_hours"]) == 2 and b["chiller_hours"][1] < b["chiller_hours"][0]
    for r in res["rows"]:
        assert r["peak_power_kw"] > 0 and r["annual_energy_kwh"] > 0


def test_operating_scenario_cannot_change_equipment():
    bad = scenarios.evaluate(default_model(), {"name": "x", "kind": "operating",
                                               "patches": [{"path": "plant.n_duty", "value": 2}]})
    assert "error" in bad


def test_api_simulate_all_modes_and_calc_notes():
    st = api.open_project(api.sample("reference"))
    sid = st["session"]
    for mode in api.SIM_MODES:
        rec = api.simulate(sid, mode, {"hours": 24} if mode == "annual" else {})
        assert rec["mode"] == mode and rec["model_version"]
    api.verify(sid)
    doc = api.calc_notes(sid)
    for text in ("Reference plant acceptance", "PASS", "Q / (rho cp dT)", "Design Point", "chillerdesign-sim"):
        assert text in doc
    assert "FAIL" not in doc
    assert api.calc_notes(sid, "doc").startswith("<!DOCTYPE html><html xmlns:o=")
    with pytest.raises(ValueError):
        api.simulate(sid, "nonsense")


def test_calc_notes_inputs_are_readable_tables():
    from chillerdesign import api

    sid = api.open_sample("reference")["session"]
    api.verify(sid)
    h = api.calc_notes(sid)
    assert "&#x27;value&#x27;" not in h and "{'value'" not in h  # inputs print as value / unit / source columns
    assert "<td>(CHWS + CHWR) / 2</td>" in h
    assert "Reference plant acceptance" in h and "FAIL" not in h


def test_cfd_result_used_only_while_case_matches_design():
    from chillerdesign import api
    from chillerdesign.sim.plant import cfd_result_current, context

    sid = api.open_sample("reference")["session"]
    c = api.simulate(sid, "cfd", {})["results"]["case"]
    ex = dict(c["result_example"], units=[{"id": u["id"], "inlet_temp_rise_k": 1.5} for u in c["result_example"]["units"]])
    assert api.cfd_import(sid, ex)["validation"]["valid"]
    s = api.SESSIONS[sid]
    assert cfd_result_current(s.model, s.result["data"])
    assert context(s.model, s.result["data"])["recirc_rise_k"] == 1.5
    api.simulate(sid, "cfd", {})
    assert "Imported result (validated)" in api.calc_notes(sid)
    api.patch(sid, [{"path": "project.location.design_db_c", "value": 38}])
    s = api.SESSIONS[sid]
    assert not cfd_result_current(s.model, s.result["data"])
    assert context(s.model, s.result["data"])["recirc_rise_k"] == 0.0
    api.simulate(sid, "cfd", {})
    h = api.calc_notes(sid)
    assert "Imported result (validated)" not in h and "earlier version of the design" in h
