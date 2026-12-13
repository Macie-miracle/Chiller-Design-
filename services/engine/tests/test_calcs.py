"""Hand-calculation checks for each engineering calculation.

Each test states the hand calculation in its docstring so a reviewer can
re-do it with a calculator.
"""
import math

import pytest

from chillerdesign import fluids
from chillerdesign.calcs import auxiliary, chillers, loads, pipes, pumps, tower

# ---------------------------------------------------------------- fluids


@pytest.mark.skipif(not fluids.HAVE_COOLPROP, reason="needs CoolProp")
@pytest.mark.parametrize("t", [4, 7, 12, 20, 30, 37, 45])
def test_water_correlations_match_coolprop(t):
    a, b = fluids.properties(t), fluids._water_correlations(t)
    assert b.density == pytest.approx(a.density, rel=5e-4)
    assert b.viscosity == pytest.approx(a.viscosity, rel=0.02)
    assert b.cp == pytest.approx(a.cp, rel=1e-3)


@pytest.mark.skipif(not fluids.HAVE_COOLPROP, reason="needs CoolProp")
def test_glycol_is_denser_and_lower_cp_than_water():
    w, g = fluids.properties(5), fluids.properties(5, "ethylene_glycol", 0.3)
    assert g.density > w.density
    assert g.cp < w.cp


def test_water_density_published_value():
    """Kell (1975): water at 4 degC = 999.97 kg/m3 (at 1 atm)."""
    assert fluids._water_correlations(4.0).density == pytest.approx(999.97, abs=0.02)


# ---------------------------------------------------------------- pipes


def test_colebrook_moody_points():
    """Moody chart: Re=1e5, e/D=0.0002 -> f ~ 0.019; smooth Re=1e6 -> f ~ 0.0116."""
    assert pipes.colebrook(1e5, 0.0002) == pytest.approx(0.019, rel=0.02)
    assert pipes.colebrook(1e6, 0.0) == pytest.approx(0.0116, rel=0.01)


def test_colebrook_vs_haaland():
    for re in (2e4, 1e5, 5e5, 2e6):
        for rr in (1e-5, 1e-4, 1e-3):
            haaland = (-1.8 * math.log10((rr / 3.7) ** 1.11 + 6.9 / re)) ** -2
            assert pipes.colebrook(re, rr) == pytest.approx(haaland, rel=0.02)


def test_laminar():
    assert pipes.colebrook(1000, 0.001) == pytest.approx(0.064)


def test_darcy_weisbach_hand_calc():
    """DN150 Sch40: D = 168.28 - 2x7.11 = 154.06 mm, A = pi D^2/4 = 0.018641 m2.
    Q = 40 L/s -> v = 0.040/0.018641 = 2.1458 m/s. rho = 1000, mu = 1e-3 -> Re = 330,580.
    dp/L = f/D x rho v^2 / 2 with f from Colebrook."""
    p = pipes.by_dn(150)
    assert p.id_m == pytest.approx(0.15406, abs=1e-5)
    v, re, f, dpdl = pipes.friction_gradient(0.040, p, 1000.0, 1e-3)
    assert v == pytest.approx(2.1458, rel=1e-3)
    assert re == pytest.approx(330_580, rel=1e-3)
    assert dpdl == pytest.approx(f / 0.15406 * 1000 * 2.1458**2 / 2, rel=1e-3)
    assert 0.016 < f < 0.019


def test_size_pipe_is_smallest_meeting_limits():
    lim = pipes.SizingLimits(400.0)
    q, rho, mu = 0.060, 999.0, 1.2e-3
    chosen, trace, warns = pipes.size_pipe("T", q, rho, mu, lim)
    v, _, _, dpdl = pipes.friction_gradient(q, chosen, rho, mu)
    assert dpdl <= 400 and v <= pipes.velocity_limit(chosen.dn)
    smaller = [p for p in pipes.catalogue() if p.dn < chosen.dn][-1]
    v2, _, _, dp2 = pipes.friction_gradient(q, smaller, rho, mu)
    assert dp2 > 400 or v2 > pipes.velocity_limit(smaller.dn)
    assert not warns
    assert trace.inputs["Q"][0] == 60.0


# ---------------------------------------------------------------- chillers


def test_iplv_ahri_formula():
    """IPLV = 1/(0.01/0.56 + 0.42/0.48 + 0.45/0.42 + 0.12/0.50) = 1/2.204286 = 0.45366 kW/TR."""
    plv = {"100": 0.56, "75": 0.48, "50": 0.42, "25": 0.50}
    assert chillers.iplv_kw_per_tr(plv) == pytest.approx(0.45366, abs=1e-5)


def test_part_load_interpolation():
    plv = {"100": 0.56, "75": 0.48, "50": 0.42, "25": 0.50}
    assert chillers.kw_per_tr_at(plv, 0.875) == pytest.approx(0.52)
    assert chillers.kw_per_tr_at(plv, 0.10) == 0.50  # clamped to 25 %


def test_selection_meets_required_capacity():
    plant = {"n_duty": 3, "sizing_margin": 0.1, "redundancy": "N+1", "cooling": "water",
             "compressor": "centrifugal", "chws_c": 6.7, "cwr_c": 37}
    chosen, info, traces, warns = chillers.select(2200.0, plant, "generic")
    assert info["required_each_kw"] == pytest.approx(2200 * 1.1 / 3)
    assert chosen["nominal_kw"] >= info["required_each_kw"]
    assert info["n_total"] == 4


def test_brand_without_data_falls_back_with_warning():
    plant = {"n_duty": 2, "sizing_margin": 0.1, "redundancy": "N", "cooling": "water",
             "compressor": "centrifugal", "chws_c": 6.7, "cwr_c": 37}
    chosen, info, _, warns = chillers.select(2000.0, plant, "trane")
    assert info["brand_used"] == "generic"
    assert any(w.code == "BRAND_NO_DATA" for w in warns)


# ---------------------------------------------------------------- pumps, tower, auxiliaries


def test_pump_power_hand_calc():
    """P = 1000 x 9.80665 x 0.05 x 30 / 0.75 / 1000 = 19.613 kW; 1.15 x 19.613 = 22.56 -> 30 kW motor."""
    sel, _ = pumps.select("P", 0.05, 30 * 1000 * 9.80665, 1000.0, 0.75, 0.93)
    assert sel["head_m"] == pytest.approx(30.0)
    assert sel["shaft_kw"] == pytest.approx(19.613, abs=1e-3)
    assert sel["motor_kw"] == 30


def test_tower_hand_calc():
    """Q_rej = 1000 + 160 = 1160 kW; flow = 1,160,000 / (995 x 4180 x 5) = 0.05578 m3/s; approach = 32 - 28 = 4 K."""
    lib = {"fan_kw_per_kw_rejected": 0.01, "min_approach_k": 2.8}
    d, _, warns = tower.size(1000, 160, 3, 2, 32.0, 37.0, 28.0, 995.0, 4180.0, lib)
    assert d["q_rej_kw_each"] == 1160
    assert d["flow_m3s_each"] == pytest.approx(0.05578, rel=1e-3)
    assert d["approach_k"] == pytest.approx(4.0)
    assert not warns


def test_valve_kv_hand_calc():
    """Kv = 36 / sqrt(0.25 / 1) = 72 m3/h; Cv = 1.156 x 72 = 83.2."""
    v, _ = auxiliary.valve_kvs("V", 0.01, 25_000, 1.0)
    assert v["kv"] == pytest.approx(72.0)
    assert v["cv"] == pytest.approx(83.23, abs=0.01)


def test_expansion_tank_formula():
    vs, t1, t2, h, rho, dp = 20.0, 25.0, 40.0, 40.0, 999.0, 100_000
    d, _ = auxiliary.expansion_tank(vs, t1, t2, h, rho, dp)
    v1 = 1 / fluids.properties(t1).density
    v2 = 1 / fluids.properties(t2).density
    p1 = 101_325 + rho * 9.80665 * h + 30_000
    p2 = p1 + dp
    expected = vs * ((v2 / v1 - 1) - 3 * 11.7e-6 * 15) / (1 - p1 / p2)
    assert d["volume_l"] == pytest.approx(expected * 1000)
    # Hand check: water expands ~0.66 % from 25 to 40 degC, so ~0.12 m3 of 20 m3 must be
    # accepted; with P1/P2 ~ 523/623 kPa the acceptance factor ~0.16 gives ~0.54 m3.
    assert d["volume_l"] * (1 - p1 / p2) == pytest.approx(20 * (v2 / v1 - 1 - 3 * 11.7e-6 * 15) * 1000)
    assert 450 < d["volume_l"] < 650


def test_makeup_water():
    """E = 3000 kW / 2430 kJ/kg ~ 1.235 kg/s ~ 4.46 m3/h; B = E/(CoC-1) - D."""
    d, _ = auxiliary.makeup_water(3000, 0.15, 4.0, 0.005, 30.0)
    assert d["evap_m3h"] == pytest.approx(4.46, rel=0.01)
    assert d["makeup_m3h"] == pytest.approx(d["evap_m3h"] + d["drift_m3h"] + d["blowdown_m3h"])
    assert d["makeup_m3h"] == pytest.approx(d["evap_m3h"] * 4 / 3, rel=1e-6)


def test_quick_load_estimate():
    """110 W/m2 x 20,000 m2 / 1000 = 2,200 kW."""
    peak, eflh, t, _ = loads.design_load({"mode": "quick", "building_type": "office", "area_m2": 20000})
    assert peak == pytest.approx(2200.0)
    assert t.inputs["A"][0] == 20000
