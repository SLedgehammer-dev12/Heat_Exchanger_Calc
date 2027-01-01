"""2026-12 motor incelemesinde bulunan hataların regresyon testleri."""

import math

import numpy as np
import pytest

from fluids_db import OIL_LABELS, get_fluid_data, get_mixture_fluid_data, materialize_fluid_data
from heat_exchanger import (
    FinTubeHeatExchanger,
    Fluid,
    _bell_crossflow_area,
    _bell_delaware_shell_h,
    _fin_efficiency,
)
from mechanical import external_pressure_thickness, mechanical_design_report, tema_fiv_analysis
from orc_system_model import solve_orc_system
from reporting import _add_mapping


def _hx(ntu, flow, kind, cr=1.0, **attrs):
    """C_min = 1000 W/K, giriş sıcaklıkları 100/0 °C olan eşanjör."""
    hot = Fluid("h", cp=1000.0, density=1000.0, mu=1e-3, k_cond=0.6, is_coolprop=False)
    cold = Fluid("c", cp=1000.0, density=1000.0, mu=1e-3, k_cond=0.6, is_coolprop=False)
    hx = FinTubeHeatExchanger(hot, cold, U=100.0, A=ntu * 10.0, flow_type=flow, exchanger_type=kind)
    for name, value in attrs.items():
        setattr(hx, name, value)
    return hx, (1.0, 1.0 / cr, 100.0, 0.0)


@pytest.mark.parametrize(
    ("ntu", "cr", "shells", "expected"),
    [(2.0, 1.0, 1, 0.5572), (3.0, 1.0, 1, 0.5788), (1.5, 0.5, 1, 0.6385), (4.0, 1.0, 2, 0.7153)],
)
def test_multipass_shell_effectiveness(ntu, cr, shells, expected):
    hx, args = _hx(ntu, "counter", "shell_and_tube", cr, tube_passes=2 * shells, shell_passes=shells)
    results = [
        hx.solve_ntu(*args),
        hx.solve_ntu(*args, source="ht"),
        hx.solve_lmtd(*args),
        hx.solve_custom_lmtd(*args),
        hx.solve_segmented(*args),
    ]
    assert [r["epsilon"] for r in results] == pytest.approx([expected] * 5, abs=2e-3)


def test_single_tube_pass_stays_counterflow():
    hx, args = _hx(2.0, "counter", "shell_and_tube", tube_passes=1)
    assert hx.solve_ntu(*args)["epsilon"] == pytest.approx(2 / 3)


@pytest.mark.parametrize("flow", ["cross_mixed_unmixed", "cross_unmixed"])
@pytest.mark.parametrize("hot_is_tube", [True, False])
@pytest.mark.parametrize("cr", [1.0, 0.5])
@pytest.mark.parametrize("ntu", [0.5, 2.0, 3.0, 8.0])
def test_crossflow_lmtd_matches_ntu(flow, hot_is_tube, cr, ntu):
    hx, args = _hx(ntu, flow, "finned_tube", cr, hot_is_tube=hot_is_tube)
    expected = hx.solve_ntu(*args)["epsilon"]
    for solve in (hx.solve_lmtd, hx.solve_custom_lmtd, hx.solve_segmented):
        assert solve(*args)["epsilon"] == pytest.approx(expected, abs=2e-3)


def test_lmtd_with_huge_area_does_not_return_zero():
    hx, args = _hx(200.0, "counter", "double_pipe", cr=0.1)
    result = hx.solve_lmtd(*args)
    assert result["status"] != "failed"
    assert result["epsilon"] > 0.999


@pytest.mark.parametrize(
    ("oil", "temp_c", "mu_mpas", "density"),
    [("Therminol 66", 200.0, 0.82, 885.0), ("Dowtherm A", 200.0, 0.39, 913.0), ("Syltherm 800", 100.0, 2.94, 865.0)],
)
def test_thermal_oil_uses_reference_viscosity_and_density(oil, temp_c, mu_mpas, density):
    pytest.importorskip("CoolProp")
    data = materialize_fluid_data(get_fluid_data(oil), temp_c)
    assert data["mu"] * 1000 == pytest.approx(mu_mpas, rel=0.03)
    assert data["density"] == pytest.approx(density, rel=0.01)
    assert not data["warnings"]


def test_oil_without_viscosity_data_says_so():
    data = materialize_fluid_data(get_fluid_data("Kunlun L-QB300"), 200.0)
    assert any("viskozite temsili" in w for w in data["warnings"])


@pytest.mark.parametrize(
    ("oil", "temp_c", "density", "cp", "mu_mpas"),
    [
        ("Dowtherm G", 255.0, 864.8, 2367, 0.39),
        ("Dowtherm T", 171.1, 769.2, 2413, 1.00),  # satırlar arası; İngiliz birimli tablodaki 340 °F satırı
        ("Marlotherm LH", 250.0, 813.0, 2385, 0.30),
        ("Marlotherm SH", 250.0, 882.0, 2405, 0.542),
        ("Syltherm HF", 180.0, 710.0, 2076, 0.35),
        ("Maxtop MTFD 320", 200.0, 913.0, 2310, 0.73),
        ("HP Hytherm S", 200.0, 758.0, 2654, 1.15),
        ("Calflo AF", 260.0, 715.0, 2690, 0.65),
    ],
)
def test_oil_matches_its_datasheet(oil, temp_c, density, cp, mu_mpas):
    data = materialize_fluid_data(get_fluid_data(oil), temp_c)
    assert data["density"] == pytest.approx(density, rel=0.005)
    assert data["cp"] == pytest.approx(cp, rel=0.005)
    assert data["mu"] * 1000 == pytest.approx(mu_mpas, rel=0.03)


def test_oil_database_is_complete_and_physical():
    for name, label in OIL_LABELS.items():
        oil = get_fluid_data(label)
        assert oil["data_grade"] in ("manufacturer", "partial", "screening"), name
        table = oil["property_table"] or []
        for a, b in zip(table, table[1:], strict=False):
            assert a[0] < b[0] and a[1] > b[1] and a[2] < b[2] and a[4] > b[4], (name, b)
            assert a[3] is None or a[3] >= b[3], (name, b)
        warned = materialize_fluid_data(oil, 200.0)["warnings"]
        assert bool(warned) == (oil["data_grade"] != "manufacturer"), name


@pytest.mark.parametrize(("pressure", "ok"), [(10e5, True), (150e5, False)])
def test_tube_wall_is_compared_with_actual(pressure, ok):
    rows = mechanical_design_report(
        {"D_o": 0.01905, "D_i": 0.01656, "design_pressure": pressure, "design_stress": 118e6, "joint_efficiency": 0.85}
    )
    assert next(r for r in rows if r["label"].startswith("Boru min. et"))["ok"] is ok


def test_vibration_uses_window_tube_span():
    geom = {"D_o": 0.01905, "D_i": 0.01483, "pitch": 0.0238, "baffle_spacing": 0.5, "design_pressure": 10e5}
    rows = mechanical_design_report(geom | {"v_cross": 1.0, "rho_shell": 850.0})
    fn = tema_fiv_analysis(0.01905, 0.00211, 1.0, 0.0238, 1.0, 850.0)["f_n"]
    assert any(r["value"].startswith(f"{fn:.1f} Hz") for r in rows)


@pytest.mark.parametrize("bypass", [0.0, 0.3, 0.5, 0.8])
@pytest.mark.parametrize("pipe_loss_c", [0.0, 8.0])
def test_orc_bypass_conserves_energy(bypass, pipe_loss_c):
    res = solve_orc_system({"bypass_ratio": bypass, "delta_T_pipe_loss_C": pipe_loss_c})
    q_boiler = res["boiler"]["Q_kW"]
    assert res["orc"]["Q_total_kW"] + res["superheater"]["Q_pipe_loss_kW"] == pytest.approx(q_boiler, rel=1e-3)


def test_orc_uses_one_vapour_flow():
    # Ulaşılamayan tasarım debisi sonucu değiştirmemeli: ikisi de yağın buharlaştırabildiği debide çalışır
    a, b = (solve_orc_system({"m_cp": m})["orc"] for m in (11.5, 25.0))
    assert a["m_cp_actual_kg_s"] < 11.5
    assert a["W_turb_kW"] == pytest.approx(b["W_turb_kW"], rel=1e-3)
    assert a["T_sup_C"] == pytest.approx(b["T_sup_C"], abs=0.2)


def test_orc_oil_temperature_limit_warning():
    assert not solve_orc_system({"n_boilers": 1})["boiler"]["oil_temp_warning"]
    assert solve_orc_system({"n_boilers": 5})["boiler"]["oil_temp_warning"]


def _geo(kind, flow, **geom):
    air = Fluid("a", cp=1006.0, density=1.1, mu=2e-5, k_cond=0.027, is_coolprop=False)
    oil = Fluid("o", cp=2000.0, density=850.0, mu=1e-3, k_cond=0.12, is_coolprop=False)
    hx = FinTubeHeatExchanger(oil, air, U=50.0, A=10.0, flow_type=flow, exchanger_type=kind)
    base = {"D_o": 0.0254, "D_i": 0.0211, "L": 3.0, "N_tubes": 100, "k_wall": 45.0, "pitch": 0.0508}
    return hx.calculate_geometric_U(base | geom, m_hot=5.0, m_cold=5.0, hot_is_tube=True)


def test_double_pipe_ignores_tube_passes():
    results = [_geo("double_pipe", "counter", D_shell=0.05, N_tubes=1, tube_passes=n) for n in (1, 4)]
    assert results[0]["delta_p_tube"] == pytest.approx(results[1]["delta_p_tube"])


def test_air_side_pressure_drop_uses_given_rows():
    two, eight = (_geo("finned_tube", "cross_unmixed", N_rows=n)["delta_p_shell"] for n in (2, 8))
    assert eight == pytest.approx(4 * two, rel=0.05)


def _steam_condenser(**geom):
    steam = Fluid("Water", is_coolprop=True, calc_temp_c=60.0)
    water = Fluid("Water", is_coolprop=True, calc_temp_c=25.0)
    hx = FinTubeHeatExchanger(steam, water, U=1.0, A=1.0, flow_type="counter", exchanger_type="shell_and_tube")
    hx.set_phase_change("condenser", 2.358e6, 60.0, 25.0)
    base = {"D_o": 0.01905, "D_i": 0.0148, "L": 3.0, "N_tubes": 100, "k_wall": 45.0, "D_shell": 0.4}
    return hx.calculate_geometric_U(base | {"pitch": 0.0238, "baffle_spacing": 0.3} | geom, 0.5, 20.0, False)


def test_condensing_film_uses_saturated_liquid_and_keeps_user_value():
    # Nusselt yatay demet, 60 °C doymuş su: 0.729·[g·ρl·Δρ·k³·h_fg/(μ·N^(2/3)·D·ΔT)]^0.25
    expected = 0.729 * (9.81 * 983.2 * 983.1 * 0.6507**3 * 2.358e6 / (4.66e-4 * 10 ** (2 / 3) * 0.01905 * 17.5)) ** 0.25
    assert _steam_condenser()["h_o"] == pytest.approx(expected, rel=0.01)
    assert _steam_condenser(h_two_phase_shell=5000.0)["h_o"] == pytest.approx(5000.0)


def test_shah_uses_the_fluids_own_critical_pressure():
    import ht

    r134a = Fluid("R134a", is_coolprop=True, calc_temp_c=40.0)
    water = Fluid("Water", is_coolprop=True, calc_temp_c=20.0)
    hx = FinTubeHeatExchanger(r134a, water, U=1.0, A=1.0, flow_type="counter", exchanger_type="double_pipe")
    hx.set_phase_change("condenser", 163e3, 40.0, 20.0)
    geom = {"D_o": 0.012, "D_i": 0.01, "L": 3.0, "N_tubes": 1, "k_wall": 380.0, "D_shell": 0.025}
    h_i = hx.calculate_geometric_U(geom, 0.02, 0.3, True)["h_i"]
    # R134a 40 °C doymuş sıvı (CoolProp): P = 10.166 bar, Pc = 40.593 bar
    expected = ht.condensation.Shah(0.02, 0.5, 0.01, 1146.7, 1.612e-4, 0.0747, 1498.0, 10.166e5, 40.593e5)
    assert h_i == pytest.approx(expected, rel=0.02)


def test_multizone_condenser_counts_area_once():
    hot = Fluid("steam", cp=2000.0, density=1.0, mu=1e-5, k_cond=0.03)
    cold = Fluid("water", cp=4180.0, density=1000.0, mu=1e-3, k_cond=0.6)
    hx = FinTubeHeatExchanger(hot, cold, U=200.0, A=5.0, flow_type="counter", exchanger_type="shell_and_tube")
    args = {"m_hot": 0.5, "m_cold": 2.0, "T_sat": 100.0, "T_cold_in": 20.0, "h_fg": 2257e3}
    q = {
        t: hx.solve_multizone_condenser(T_hot_in=t, U_desup=200.0, U_cond=200.0, U_sub=200.0, **args)["Q [W]"]
        for t in (100.0, 150.0)
    }
    assert q[100.0] == pytest.approx(hx.solve_condenser(**args)["Q [W]"], rel=1e-6)
    # Kızgın girişte iki bölgenin alanları toplamı mevcut alana eşit olmalı
    c_cold, q_desup = 2.0 * 4180.0, 0.5 * 2000.0 * 50.0
    t_out = 20.0 + q[150.0] / c_cold
    t_mid = t_out - q_desup / c_cold

    def area(q_zone, dt_1, dt_2):
        return q_zone * math.log(dt_1 / dt_2) / (200.0 * (dt_1 - dt_2))

    total = area(q_desup, 150.0 - t_out, 100.0 - t_mid) + area(q[150.0] - q_desup, 80.0, 100.0 - t_mid)
    assert total == pytest.approx(5.0, rel=1e-3)


def test_external_pressure_thickness_matches_ug28_factor_a():
    # UG-28 geometrik grafiği (şekil G) yaklaşıklığı: A = 1.30/((Do/t)^1.5·(L/Do)), Pa = 2AE/(3·Do/t)
    t = external_pressure_thickness(101325.0, 1.0, 3.0, 118e6)
    d_o = 1.0 + 2 * t
    factor_a = 1.30 / ((d_o / t) ** 1.5 * (3.0 / d_o))
    assert 2 * factor_a * 2.0e11 / (3 * d_o / t) == pytest.approx(101325.0, rel=0.03)


def test_hydrotest_uses_stress_ratio():
    geom = {"design_pressure": 10e5, "design_stress": 118e6, "D_shell": 0.5, "D_o": 0.019, "pitch": 0.0238}
    row = next(r for r in mechanical_design_report(geom | {"test_stress": 138e6}) if r["label"].startswith("Hidro"))
    assert row["value"] == "1.52 MPa"


def test_flue_gas_properties_continuous_at_100c():
    gas = {"Nitrogen": 0.72, "CarbonDioxide": 0.1, "Water": 0.12, "Oxygen": 0.06}
    below, above = (get_mixture_fluid_data(gas, "mole", t) for t in (85.0, 110.0))
    assert below["cp"] == pytest.approx(above["cp"], rel=0.01)
    assert below["k_cond"] == pytest.approx(above["k_cond"], rel=0.08)


@pytest.mark.parametrize("kind", ["water", "air"])
def test_orc_condenser_respects_second_law(kind):
    hot_coolant = {"condenser_type": kind, "P_cond_bar": 1.0, "T_cw_in": 40.0, "T_air_in": 40.0, "T_cp_in": 45.0}
    cond = solve_orc_system(hot_coolant)["condenser"]
    assert cond["T_coolant_out_C"] <= cond["T_sat_C"] - 2.9
    impossible = solve_orc_system(hot_coolant | {"T_cw_in": 60.0, "T_air_in": 60.0})
    assert impossible["condenser"]["infeasible"] and impossible["condenser"]["warning"]
    assert impossible["net_power_blocked"]


def test_report_mapping_accepts_numpy_values():
    lines = []
    _add_mapping(lines, {"a": np.float64(1.5), "sifir": np.float64(0.0), "bos": "", "yok": None}, skip_empty=True)
    assert lines == ["- a: 1.5", "- sifir: 0.0"]


@pytest.mark.parametrize("hot_is_tube", [True, False])
def test_boiling_film_is_consistent_with_its_heat_flux(hot_is_tube):
    import ht

    films = []
    for T_hot in (120.0, 160.0):
        hot = Fluid("Water", is_coolprop=True, calc_temp_c=T_hot)
        cold = Fluid("Water", is_coolprop=True, calc_temp_c=99.0)
        hx = FinTubeHeatExchanger(hot, cold, U=1.0, A=1.0, flow_type="counter", exchanger_type="shell_and_tube")
        hx.set_phase_change("evaporator", 2.257e6, T_hot, 100.0)
        geom = {"D_o": 0.01905, "D_i": 0.01483, "L": 4.0, "N_tubes": 120, "k_wall": 45.0, "D_shell": 0.4}
        res = hx.calculate_geometric_U(geom | {"pitch": 0.0238, "baffle_spacing": 0.2}, 10.0, 5.0, hot_is_tube)
        C_hot = 10.0 * hot.cp
        duty = C_hot * (1.0 - math.exp(-res["U"] * res["A_total"] / C_hot)) * (T_hot - 99.0)
        if hot_is_tube:  # Cooper havuz kaynaması, 1 atm doymuş su
            q = duty / res["A_total"]
            assert res["h_o"] == pytest.approx(
                ht.boiling_nucleic.Cooper(P=97758, Pc=22.064e6, MW=18.015, q=q), rel=0.02
            )
        films.append(res["h_o"] if hot_is_tube else res["h_i"])
    assert films[1] > films[0]


def test_bell_delaware_geometry():
    # Ds=0.4, otl=0.386, B=0.2, Pt=23.8 mm: S_m = 0.2·(0.014 + 0.36695/0.0238·0.00475)
    assert _bell_crossflow_area(0.4, 0.01905, 0.0238, 0.2) == pytest.approx(0.01745, rel=0.001)
    factors = [
        _bell_delaware_shell_h(100.0, 0.6, 0.01905, 0.4, cut, 120, 4.0, 0.2, pitch=0.0238)[1]["J_c"]
        for cut in (0.15, 0.25, 0.45)
    ]
    assert factors[1] == pytest.approx(1.02, abs=0.02)
    assert factors[0] > factors[1] > factors[2]


def test_schmidt_equivalent_radius_depends_on_arrangement():
    args = (100.0, 200.0, 0.0004, 0.0159, 0.0254)
    inline = _fin_efficiency("plate", *args, pitch=0.0635, pitch_parallel=0.055)
    assert inline == pytest.approx(_fin_efficiency("plate", *args, pitch=0.055, pitch_parallel=0.0635))
    assert _fin_efficiency("plate", *args, pitch=0.0635, pitch_parallel=0.055, staggered=True) > inline


def test_fin_contact_resistance_acts_on_the_tube_surface():
    hot = Fluid("h", cp=4180.0, density=970.0, mu=3e-4, k_cond=0.66)
    air = Fluid("a", cp=1006.0, density=1.16, mu=1.9e-5, k_cond=0.026)
    hx = FinTubeHeatExchanger(hot, air, U=1.0, A=1.0, flow_type="cross_unmixed", exchanger_type="finned_tube")
    geom = {"D_o": 0.0254, "D_i": 0.0211, "L": 3.0, "N_tubes": 60, "k_wall": 45.0, "is_finned": True}
    geom |= {"fin_height": 0.0159, "fin_thickness": 0.0004, "fin_density": 400.0, "k_fin": 200.0, "pitch": 0.0635}
    ua = [
        (lambda r: r["U"] * r["A_total"])(hx.calculate_geometric_U(geom | extra, 10.0, 15.0, True))
        for extra in ({}, {"fin_attachment": "L-Fin"})
    ]
    assert 1.0 / ua[1] - 1.0 / ua[0] == pytest.approx(7e-5 / (math.pi * 0.0254 * 3.0 * 60), rel=1e-3)


@pytest.mark.parametrize(
    ("oil", "T", "rho", "cp", "k", "mu"),
    [
        ("Therminol 55", 50.0, 852, 2010, 0.1249, 11.1e-3),
        ("Therminol XP", 55.0, 856, 1980, 0.1129, 11.5e-3),
        ("Therminol 59", 93.33, 921, 1922, 0.1156, 1.446e-3),
    ],
)
def test_oils_follow_the_manufacturer_table(oil, T, rho, cp, k, mu):
    data = materialize_fluid_data(get_fluid_data(oil), T)
    assert [data["density"], data["cp"], data["k_cond"], data["mu"]] == pytest.approx([rho, cp, k, mu], rel=0.02)


@pytest.mark.parametrize(
    "flow, kind", [("counter", "double_pipe"), ("parallel", "double_pipe"), ("cross_unmixed", "finned_tube")]
)
def test_solvers_report_lmtd_and_f(flow, kind):
    hx, args = _hx(1.0, flow, kind, cr=0.8)
    for res in hx.run_solvers(*args):
        if flow == "cross_unmixed":
            assert 0.8 < res["F"] < 1.0
        else:
            assert res["F"] == pytest.approx(1.0, abs=1e-3)
        perf = hx.calculate_actual_performance(*args, res["T_hot_out [C]"], res["T_cold_out [C]"])
        assert res["LMTD"] == pytest.approx(perf["LMTD"])


def test_ntu_solver_omits_lmtd_when_terminal_difference_vanishes():
    hx, args = _hx(1000.0, "counter", "double_pipe", cr=0.5)
    result = hx.run_solvers(*args)[0]
    assert result["epsilon"] == pytest.approx(1.0)
    assert "LMTD" not in result and "F" not in result


def test_bell_delaware_shell_h_scales_with_shell_passes():
    from heat_exchanger import _bell_delaware_shell_h

    args = (85.0, 0.12, 0.0254, 0.6, 0.25, 160, 4.0, 0.35)
    h1, j1 = _bell_delaware_shell_h(*args, Re_shell=4000.0, pitch=0.03175, layout="30", shell_passes=1)
    h2, j2 = _bell_delaware_shell_h(*args, Re_shell=4000.0, pitch=0.03175, layout="30", shell_passes=2)
    assert h1 > 0 and h2 > 0
    assert j1["J_l"] == pytest.approx(j2["J_l"], rel=1e-6) or j1["F_bp"] == pytest.approx(j2["F_bp"], rel=1e-6)
    hx, _ = _hx(1.0, "counter", "shell_and_tube", cr=0.8)
    hx.shell_passes = 2
    res = hx.calculate_geometric_U(
        {
            "D_o": 0.0254,
            "D_i": 0.0211,
            "D_shell": 0.6,
            "L": 4.0,
            "N_tubes": 160,
            "pitch": 0.03175,
            "baffle_spacing": 0.35,
            "k_wall": 45.0,
        },
        m_hot=12.0,
        m_cold=10.0,
        hot_is_tube=False,
    )
    assert res["h_o"] > 0 and res["U"] > 0
