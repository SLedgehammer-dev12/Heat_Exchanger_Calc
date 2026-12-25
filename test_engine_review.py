"""2026-12 motor incelemesinde bulunan hataların regresyon testleri."""

import pytest

from fluids_db import get_fluid_data, materialize_fluid_data
from heat_exchanger import FinTubeHeatExchanger, Fluid
from mechanical import mechanical_design_report, tema_fiv_analysis
from orc_system_model import solve_orc_system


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
    hx, args = _hx(ntu, "counter", "shell_and_tube", cr, tube_passes=2, shell_passes=shells)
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
    assert any("viskozite verisi yok" in w for w in data["warnings"])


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
