"""Regression tests for Audit Groups 5 (Engine Edge Cases), 6 (Thermal Accuracy), and 7 (Packaging & UI)."""

import re
from pathlib import Path
from unittest.mock import patch

import pytest

from correlations import _bowman_lmtd_factor
from exceptions import InvalidInputError, TemperatureCrossError
from fluids_db import get_fluid_data, materialize_fluid_data
from heat_exchanger import EXCHANGER_TYPE_FINNED, EXCHANGER_TYPE_SHELL, FinTubeHeatExchanger, Fluid

# ---------------------------------------------------------------------------
# Group 5: Engine edge cases
# ---------------------------------------------------------------------------


def test_bowman_catches_shell_side_temperature_cross_and_returns_zero():
    with pytest.raises(TemperatureCrossError):
        _bowman_lmtd_factor(
            100.0, 0.0, -5.0, 10.5, C_h=1000.0, C_c=10000.0, N_shell_passes=10, hot_is_tube=False, strict=True
        )
    f_val = _bowman_lmtd_factor(
        100.0, 0.0, -5.0, 10.5, C_h=1000.0, C_c=10000.0, N_shell_passes=10, hot_is_tube=False, strict=False
    )
    assert f_val == 0.0


def test_lmtd_solvers_do_not_converge_to_spurious_root_at_high_ntu():
    hot = Fluid("Hot", cp=1000.0, density=900.0, mu=1e-3, k_cond=0.5)
    cold = Fluid("Cold", cp=1000.0, density=900.0, mu=1e-3, k_cond=0.5)
    hx = FinTubeHeatExchanger(hot, cold, U=5000.0, A=100.0, flow_type="counter", exchanger_type=EXCHANGER_TYPE_SHELL)
    hx.tube_passes = 2
    hx.shell_passes = 1
    res_ht = hx.solve_lmtd(1.0, 1.0, 100.0, 0.0, source="ht")
    res_cu = hx.solve_custom_lmtd(1.0, 1.0, 100.0, 0.0)
    # True 1-2 TEMA ceiling at Cr=1 is 2/(2+sqrt(2)) = 0.5858
    assert res_ht["epsilon"] <= 0.59, f"Spurious root in solve_lmtd: eps={res_ht['epsilon']:.4f}"
    assert res_cu["epsilon"] <= 0.59, f"Spurious root in solve_custom_lmtd: eps={res_cu['epsilon']:.4f}"


def test_tema_2_2_f_shell_treated_as_pure_counterflow():
    hot = Fluid("Hot", cp=1000.0, density=900.0, mu=1e-3, k_cond=0.5)
    cold = Fluid("Cold", cp=1000.0, density=900.0, mu=1e-3, k_cond=0.5)
    hx = FinTubeHeatExchanger(hot, cold, U=100.0, A=20.0, flow_type="counter", exchanger_type=EXCHANGER_TYPE_SHELL)
    hx.tube_passes = 2
    hx.shell_passes = 2
    assert not hx._is_multipass_shell()
    assert hx._calc_lmtd_F(100.0, 20.0, 46.7, 73.3, 1000.0, 1000.0) == 1.0
    ntu_res = hx.solve_ntu(1.0, 1.0, 100.0, 20.0, source="custom")
    assert ntu_res["epsilon"] == pytest.approx(2.0 / 3.0, rel=1e-6)


def test_solve_ntu_ht_fallback_matches_custom_and_tags_status():
    hot = Fluid("Hot", cp=1000.0, density=900.0, mu=1e-3, k_cond=0.5)
    cold = Fluid("Cold", cp=1250.0, density=900.0, mu=1e-3, k_cond=0.5)
    hx = FinTubeHeatExchanger(hot, cold, U=300.0, A=10.0, flow_type="counter", exchanger_type="double_pipe")
    ref = hx.solve_ntu(1.0, 1.0, 100.0, 20.0, source="custom")
    with patch("ht.hx.effectiveness_from_NTU", side_effect=RuntimeError("boom")):
        res = hx.solve_ntu(1.0, 1.0, 100.0, 20.0, source="ht")
    assert res["Source"] == "ht-fallback-custom"
    assert res["status"] == "fallback"
    assert res["epsilon"] == pytest.approx(ref["epsilon"], rel=1e-6)
    assert res["warnings"]


def test_condenser_and_evaporator_enforce_second_law_and_cr_near_one():
    hot = Fluid("Steam", cp=2000.0, density=1.0, mu=1e-5, k_cond=0.03, h_fg=2e6)
    cold = Fluid("Water", cp=4000.0, density=998.0, mu=1e-3, k_cond=0.6, h_fg=2e6)
    hx = FinTubeHeatExchanger(hot, cold, U=500.0, A=10.0, flow_type="counter", exchanger_type="double_pipe")

    with pytest.raises(InvalidInputError):
        hx.solve_condenser(m_hot=1.0, m_cold=1.0, T_sat=30.0, T_cold_in=40.0, h_fg=2e6)
    with pytest.raises(InvalidInputError):
        hx.solve_evaporator(m_hot=1.0, m_cold=1.0, T_hot_in=80.0, T_sat=100.0, h_fg=2e6)
    with pytest.raises(InvalidInputError):
        hx.solve_condenser(m_hot=0.0, m_cold=1.0, T_sat=100.0, T_cold_in=20.0, h_fg=2e6)
    with pytest.raises(InvalidInputError):
        hx.solve_evaporator(m_hot=1.0, m_cold=-1.0, T_hot_in=120.0, T_sat=80.0, h_fg=2e6)

    # Cr very close to 1.0 with zeotropic glide must stay finite and accurate
    res = hx.solve_condenser(m_hot=1.0, m_cold=5.0, T_sat=100.0, T_cold_in=20.0, h_fg=2e6, glide=100.0 - 1e-5)
    assert res["Q [W]"] > 0.0 and pytest.approx(res["Q [W]"]) == res["Q [W]"]
    assert res["epsilon"] == pytest.approx(0.25 / 1.25, rel=1e-2)


def test_supercritical_iapws_water_works_and_warns():
    water = Fluid(name="Water", is_iapws=True, calc_temp_c=400.0, pressure=25e6)
    assert water.t_sat_at_p is None
    assert water.cp > 0 and water.density > 0
    mu_w = water.viscosity_at(380.0)
    assert mu_w is not None and mu_w > 0

    cold = Fluid(name="Oil", cp=2200.0, density=850.0, mu=0.002, k_cond=0.12)
    hx = FinTubeHeatExchanger(water, cold, U=500.0, A=10.0)
    warns = hx._check_phase_change(400.0, 100.0, 380.0, 120.0)
    assert any("Kritik üstü" in w for w in warns), warns


# ---------------------------------------------------------------------------
# Group 6: Thermal accuracy
# ---------------------------------------------------------------------------


def test_finned_whru_wall_temp_is_area_weighted_and_skips_gas_sieder_tate():
    hot = Fluid(name="FlueGas", cp=1100.0, density=0.5, mu=3.3e-5, k_cond=0.05, calc_temp_c=450.0)
    oil_data = get_fluid_data("Therminol 66")
    oil_200 = materialize_fluid_data(oil_data, 200.0)
    cold = Fluid(
        name="Therminol 66",
        cp=oil_200["cp"],
        density=oil_200["density"],
        mu=oil_200["mu"],
        k_cond=oil_200["k_cond"],
        calc_temp_c=200.0,
        property_data=oil_data,
    )
    hx = FinTubeHeatExchanger(
        hot, cold, U=50.0, A=10.0, flow_type="cross_unmixed", exchanger_type=EXCHANGER_TYPE_FINNED
    )
    res = hx.calculate_geometric_U(
        {
            "D_o": 0.0254,
            "D_i": 0.0211,
            "L": 3.0,
            "N_tubes": 100,
            "pitch": 0.060,
            "k_wall": 45.0,
            "is_finned": True,
            "fin_height": 0.0159,
            "fin_thickness": 0.0004,
            "fin_density": 400.0,
            "k_fin": 237.0,
        },
        m_hot=15.0,
        m_cold=5.0,
        hot_is_tube=False,
    )
    st_warns = [w for w in res["warnings"] if "Sieder-Tate" in w]
    assert st_warns, res["warnings"]
    t_w = float(re.search(r"T_w=([\d.]+)", st_warns[0]).group(1))
    assert t_w > 340.0, f"Wall temp not area-weighted: T_w={t_w:.1f} C"
    assert "h_o ×1.000" in st_warns[0], f"Gas side should skip liquid Sieder-Tate: {st_warns[0]}"


def test_thermal_oil_dynamic_viscosity_and_cp():
    oil_data = get_fluid_data("Therminol 66")
    oil_200 = materialize_fluid_data(oil_data, 200.0)
    f = Fluid(
        name="Therminol 66",
        cp=oil_200["cp"],
        density=oil_200["density"],
        mu=oil_200["mu"],
        k_cond=oil_200["k_cond"],
        calc_temp_c=200.0,
        property_data=oil_data,
    )
    assert f.viscosity_at(300.0) < f.viscosity_at(150.0)
    assert f.cp_at(300.0) > f.cp_at(150.0)


def test_bell_delaware_layout_angle_smoothness_and_dp():
    hot = Fluid("WaterHot", cp=4180.0, density=980.0, mu=0.0004, k_cond=0.65)
    cold = Fluid("WaterCold", cp=4180.0, density=998.0, mu=0.001, k_cond=0.60)
    hx = FinTubeHeatExchanger(hot, cold, U=500.0, A=10.0, flow_type="counter", exchanger_type=EXCHANGER_TYPE_SHELL)
    base_geom = {
        "D_o": 0.01905,
        "D_i": 0.01655,
        "L": 3.0,
        "N_tubes": 120,
        "D_shell": 0.50,
        "pitch": 0.025,
        "baffle_spacing": 0.25,
        "baffle_cut": 0.25,
        "k_wall": 45.0,
    }
    r30 = hx.calculate_geometric_U(base_geom | {"tube_layout_angle": "30"}, 12.0, 12.0, hot_is_tube=True)
    r90 = hx.calculate_geometric_U(base_geom | {"tube_layout_angle": "90"}, 12.0, 12.0, hot_is_tube=True)
    assert r30["h_o"] > r90["h_o"], f"Expected 30° h_o > 90° h_o: {r30['h_o']} vs {r90['h_o']}"

    # Continuity around Re_cross = 1000
    from heat_exchanger import _bell_ideal_nu

    nu_990 = _bell_ideal_nu(990.0, 5.0, "30")
    nu_1010 = _bell_ideal_nu(1010.0, 5.0, "30")
    assert abs(nu_1010 - nu_990) / nu_990 < 0.05

    # Bell-Delaware dP should be physically comparable to Kern (0.25x..2.5x)
    rk = hx.calculate_geometric_U(base_geom | {"h_o_method": "kern"}, 12.0, 12.0, hot_is_tube=True)
    ratio = r30["delta_p_shell"] / rk["delta_p_shell"]
    assert 0.25 <= ratio <= 2.5, f"Unexpected Bell-Delaware/Kern dP ratio: {ratio:.2f}"


def test_multizone_condenser_uses_zone_u_and_cp():
    hot = Fluid(name="HotVapor", cp=2000.0, density=800.0, mu=0.001, k_cond=0.15, h_fg=300000.0)
    cold = Fluid(name="CoolingWater", cp=4180.0, density=1000.0, mu=0.0008, k_cond=0.6)
    hx = FinTubeHeatExchanger(hot, cold, U=2000.0, A=2.0)
    r_uniform = hx.solve_multizone_condenser(
        m_hot=0.5,
        m_cold=5.0,
        T_hot_in=140.0,
        T_sat=90.0,
        T_cold_in=25.0,
        T_subcool=60.0,
        U_desup=2000.0,
        U_cond=2000.0,
        U_sub=2000.0,
    )
    r_zoned = hx.solve_multizone_condenser(
        m_hot=0.5,
        m_cold=5.0,
        T_hot_in=140.0,
        T_sat=90.0,
        T_cold_in=25.0,
        T_subcool=60.0,
        U_desup=200.0,
        U_cond=2000.0,
        U_sub=600.0,
    )
    assert r_zoned["Q [W]"] < r_uniform["Q [W]"]


# ---------------------------------------------------------------------------
# Group 7: Coverage, packaging, verification matrix, UI parity & i18n
# ---------------------------------------------------------------------------


def test_pyproject_and_requirements_hygiene():
    pyproject = Path("pyproject.toml").read_text(encoding="utf-8")
    assert "norecursedirs" in pyproject and "skills" in pyproject
    for mod in ("mechanical", "orc_system_model", "updater", "i18n"):
        assert f'"{mod}"' in pyproject
    reqs = Path("requirements.txt").read_text(encoding="utf-8")
    assert "iapws" in reqs


def test_verify_100_matrix5_varies_with_flue_temp():
    src = Path("verify_100_scenarios.py").read_text(encoding="utf-8")
    assert "m_flue_{" in src or 'f"m_flue_' in src
    assert '"boilers": boilers_cfg' not in src


def test_normalize_loaded_state_supports_live_export_and_desktop_keys():
    from app_web import calc_input_fingerprint, normalize_loaded_state

    live_export = {
        "meta": {"title": "ORC"},
        "plant_configuration": {
            "n_boilers": 3,
            "thermal_oil": {"fluid": "Therminol 66", "m_total_kg_s": 40.0},
            "superheater": {"UA_kW_K": 22.0},
            "preheater_evaporator": {"UA_kW_K": 65.0},
            "orc_power_cycle": {"fluid": "R245fa", "m_cp_kg_s": 14.0, "P_evap_bar": 18.0, "P_cond_bar": 2.2},
            "condenser": {"type": "water", "multizone": True, "t_subcool_C": 80.0},
        },
    }
    norm = normalize_loaded_state(live_export)
    assert norm["n_boilers"] == 3
    assert norm["m_oil"] == 40.0
    assert norm["UA_sh"] == 22.0
    assert norm["UA_ph"] == 65.0
    assert norm["orc_fluid_sel"] == "R245fa"
    assert norm["P_evap_bar"] == 18.0
    assert norm["P_cond_bar"] == 2.2
    assert norm["condenser_type"] == "water"

    desk = normalize_loaded_state(
        {
            "hot_mixture_data": {"Nitrogen": 80.0, "Oxygen": 20.0},
            "design_p_bar": 15.0,
            "exchanger_type": "Gövde-Boru TEMA",
            "baffle_spacing": 200.0,
            "fin_h": 12.0,
        }
    )
    assert desk["hot_mix_data"] == {"Nitrogen": 80.0, "Oxygen": 20.0}
    assert desk["P_design_bar"] == 15.0
    assert desk["exch_type"] == "Gövde-Boru TEMA"
    assert desk["baffle_spacing_mm"] == 200.0
    assert desk["fin_h_mm"] == 12.0

    fp1 = calc_input_fingerprint({"m_hot": 10.0, "T_hot_in": 450.0, "live_state": {"a": 1}})
    fp2 = calc_input_fingerprint({"m_hot": 10.0, "T_hot_in": 450.0, "live_state": {"a": 2}})
    fp3 = calc_input_fingerprint({"m_hot": 12.0, "T_hot_in": 450.0, "live_state": {"a": 1}})
    assert fp1 == fp2 and fp1 != fp3


def test_i18n_imported_underscore_updates_dynamically():
    from i18n import _, get_language, set_language

    prev = get_language()
    try:
        set_language("tr")
        tr_txt = _("Isı Değiştirici Hesap Raporu")
        set_language("en")
        en_txt = _("Isı Değiştirici Hesap Raporu")
        assert tr_txt == "Isı Değiştirici Hesap Raporu"
        assert en_txt == "Heat Exchanger Calculation Report"
    finally:
        set_language(prev)


def test_bell_delaware_friction_factor_parentheses_and_degree_sign():
    from heat_exchanger import _bell_crossflow_area, _bell_delaware_shell_dp, _bell_delaware_shell_h

    # Layout angle with degree symbol must match without degree symbol
    assert _bell_crossflow_area(0.6, 0.019, 0.024, 0.25, "45°") == pytest.approx(
        _bell_crossflow_area(0.6, 0.019, 0.024, 0.25, "45")
    )
    h_deg, _ = _bell_delaware_shell_h(120.0, 0.12, 0.019, 0.6, 0.25, 200, 3.0, 0.25, layout="45°")
    h_plain, _ = _bell_delaware_shell_h(120.0, 0.12, 0.019, 0.6, 0.25, 200, 3.0, 0.25, layout="45")
    assert h_deg == pytest.approx(h_plain)

    # Check Jakob friction sum is multiplied by Re_c**-0.16 (not inflated 2x+ by precedence bug)
    dp_staggered = _bell_delaware_shell_dp(
        m_out=15.0,
        rho=850.0,
        mu=0.001,
        D_shell=0.6,
        D_o=0.02,
        pitch=0.025,
        L=3.0,
        baffle_spacing=0.3,
        baffle_cut=0.25,
        layout_angle="30°",
        j_factors={"J_b": 0.9, "J_l": 0.85},
    )
    dp_inline = _bell_delaware_shell_dp(
        m_out=15.0,
        rho=850.0,
        mu=0.001,
        D_shell=0.6,
        D_o=0.02,
        pitch=0.025,
        L=3.0,
        baffle_spacing=0.3,
        baffle_cut=0.25,
        layout_angle="90°",
        j_factors={"J_b": 0.9, "J_l": 0.85},
    )
    # With proper parenthesization at Re_c ~ 1e4..2e4, dp_staggered drops >2x vs buggy unparenthesized formula
    assert dp_staggered > 0 and dp_inline > 0
    assert dp_staggered < 15000.0, f"Staggered dP looks inflated (missing parens?): {dp_staggered:.1f} Pa"
    assert dp_inline < 8000.0, f"Inline dP looks inflated (missing parens?): {dp_inline:.1f} Pa"


def test_ui_fluid_builders_enable_dynamic_viscosity_and_calc_temp():
    from app_desktop import build_fluid_from_selection
    from app_web import build_manual_fluid
    from fluids_db import get_fluid_data, materialize_fluid_data

    t66 = materialize_fluid_data(get_fluid_data("Therminol 66"), 250.0)
    f_web = build_manual_fluid(t66, t66["cp"], t66["density"], t66["mu"], t66["k_cond"], calc_temp_c=250.0)
    assert f_web.calc_temp_c == 250.0
    assert f_web.viscosity_at(150.0) != pytest.approx(f_web.viscosity_at(250.0), rel=0.05)

    f_desk = build_fluid_from_selection("Therminol 66", t66, None, "mole", 250.0, t66["mu"], t66["k_cond"])
    assert f_desk.calc_temp_c == 250.0
    assert f_desk.viscosity_at(150.0) != pytest.approx(f_desk.viscosity_at(250.0), rel=0.05)


def test_fingerprint_ignores_u_and_area_in_geometric_mode():
    from app_web import U_MODE_OPTIONS, calc_input_fingerprint

    base = {"u_calc_mode": U_MODE_OPTIONS[1], "m_hot": 10.0, "U_value": 50.0, "Area": 100.0}
    after = {**base, "U_value": 123.4, "Area": 88.2}
    assert calc_input_fingerprint(base) == calc_input_fingerprint(after)

    simple = {**base, "u_calc_mode": U_MODE_OPTIONS[0]}
    simple_after = {**after, "u_calc_mode": U_MODE_OPTIONS[0]}
    assert calc_input_fingerprint(simple) != calc_input_fingerprint(simple_after)


def test_desktop_internal_exchanger_and_live_state_aliases():
    from app_web import normalize_loaded_state

    desk = normalize_loaded_state(
        {
            "exchanger_type": "shell_and_tube",
            "tube_mat": "Paslanmaz Çelik 316 (k=16)",
            "hot_tube": "Sıcak Akışkan",
            "fin_t": 0.5,
            "fin_dens": 350,
            "fin_mat": "Alüminyum (k=237)",
            "design_s_mpa": 130.0,
            "ca_mm": 1.5,
            "joint_eff": "1.00",
            "tema_class": "C",
            "hot_mixture_basis": "mass",
            "cold_mixture_basis": "mass",
        }
    )
    assert desk["exch_type"] == "Gövde-Boru TEMA"
    assert desk["tube_material"] == "Paslanmaz Çelik 316 (k=16)"
    assert desk["hot_is_tube"] == "Sıcak Akışkan"
    assert desk["fin_t_mm"] == 0.5
    assert desk["fin_density"] == 350
    assert desk["S_stress_mpa"] == 130.0
    assert desk["CA_mm"] == 1.5
    assert desk["joint_eff_str"].startswith("1.00")
    assert desk["tema_class_str"].startswith("C")
    assert desk["hot_mix_basis"] == "mass"
    assert desk["cold_mix_basis"] == "mass"

    live = normalize_loaded_state(
        {
            "plant_configuration": {
                "n_boilers": 4,
                "orc_power_cycle": {"fluid": "R245fa", "P_evap_bar": 19.0, "P_cond_bar": 2.4},
            }
        }
    )
    assert "live_state" in live
    assert live["live_state"]["n_boilers"]["v"] == 4
    assert live["live_state"]["n_boilers"]["src"] is None
    assert live["live_state"]["P_evap_bar"]["v"] == 19.0
    assert live["st_shell_p_des_bar"] == 19.0


def test_pyinstaller_specs_bundle_visualizers_and_unicode_fonts():
    for spec_name in ("HeatExchangerCalcDesktop.spec", "HeatExchangerCalcWeb.spec"):
        src = Path(spec_name).read_text(encoding="utf-8")
        for mod in (
            "orc_schematic_component",
            "orc_3d_plant_component",
            "exchanger_3d_component",
            "tubesheet_component",
            "orc_system_model",
        ):
            assert mod in src, f"{mod} missing from {spec_name}"
        assert "DejaVuSans*.ttf" in src, f"DejaVuSans*.ttf missing from {spec_name}"


def test_english_locale_translates_datasheet_and_web_chrome():
    import i18n

    i18n._TRANSLATORS.pop("en", None)
    prev = i18n.get_language()
    try:
        i18n.set_language("en")
        assert (
            i18n._("ISI DEGISTIRICI TEKNIK SARTNAME VERI SAYFASI (DATASHEET)")
            == "HEAT EXCHANGER TECHNICAL SPECIFICATION DATASHEET"
        )
        assert i18n._("🚀 HESAPLA") == "🚀 CALCULATE"
        assert i18n._("⚙️ Eşanjör & Tesis Konfigürasyonu") == "⚙️ Exchanger & Plant Configuration"
    finally:
        i18n.set_language(prev)


def test_bowman_r_neq_1_crossflow_strict_and_actual_infeasible():
    from correlations import _bowman_lmtd_factor
    from exceptions import TemperatureCrossError
    from heat_exchanger import FinTubeHeatExchanger, Fluid

    # R = C_c/C_h = 2.0, P = 0.45 => R*P = 0.90 < 1, yet S_max = 2/(2+1+sqrt(5)) = 0.382 < P (1-shell crosses!)
    warns: list[str] = []
    f_val = _bowman_lmtd_factor(200.0, 20.0, 38.0, 101.0, 1000.0, 2000.0, N_shell_passes=1, warnings=warns)
    assert f_val == 0.0 and warns
    with pytest.raises(TemperatureCrossError):
        _bowman_lmtd_factor(200.0, 20.0, 38.0, 101.0, 1000.0, 2000.0, N_shell_passes=1, strict=True)
    # 2 shell passes makes the same duty feasible
    f_two = _bowman_lmtd_factor(200.0, 20.0, 38.0, 101.0, 1000.0, 2000.0, N_shell_passes=2)
    assert 0.5 < f_two <= 1.0
    # delta_T_max <= 0 guard
    assert _bowman_lmtd_factor(50.0, 60.0, 50.0, 60.0, 1000.0, 1000.0) == 1.0

    # _calc_crossflow_F(strict=True) must raise on impossible cross_mixed_unmixed epsilon
    hot = Fluid("Hot", cp=1000.0, density=1.0, mu=1e-5, k_cond=0.03)
    cold = Fluid("Cold", cp=1000.0, density=1.0, mu=1e-5, k_cond=0.03)
    hx = FinTubeHeatExchanger(hot, cold, U=500.0, A=10.0, flow_type="cross_mixed_unmixed", exchanger_type="finned_tube")
    with pytest.raises(TemperatureCrossError):
        hx._calc_lmtd_F(200.0, 100.0, 110.0, 190.0, 1000.0, 1000.0, strict=True)
    # calculate_actual_performance reports infeasible instead of ok
    res_inf = hx.calculate_actual_performance(1.0, 1.0, 200.0, 100.0, 110.0, 190.0)
    assert res_inf["status"] == "infeasible" and res_inf["temperature_cross"] is True


def test_geometry_input_units_and_fin_efficiency_edge_cases(caplog):
    from unittest.mock import patch

    import pytest

    from heat_exchanger import _fin_efficiency
    from model_types import CalcResult, GeometryInput
    from units import from_celsius, to_celsius, to_kg_s

    # GeometryInput validation + CalcResult.to_dict
    g_ok = GeometryInput(D_o=0.025, D_i=0.020, L=3.0, N_tubes=50, pitch=0.05)
    assert g_ok.pitch_parallel == 0.05
    g_ok.validate()
    with pytest.raises(ValueError):
        GeometryInput(D_o=0.02, D_i=0.025, L=3.0, N_tubes=50).validate()
    with pytest.raises(ValueError):
        GeometryInput(D_o=0.025, D_i=0.020, L=-1.0, N_tubes=50).validate()
    cr = CalcResult(method="NTU", source="custom", q=1000.0, epsilon=0.5, t_hot_out=100.0, t_cold_out=50.0)
    assert cr.to_dict()["Q [W]"] == 1000.0

    # units.py NFKC, mojibake, None, and unknown-unit passthrough
    assert to_celsius(100.0, "°C") == pytest.approx(100.0)
    assert to_celsius(100.0, "Â°C") == pytest.approx(100.0)
    assert from_celsius(0.0, "K") == pytest.approx(273.15)
    assert to_kg_s(3600.0, "m³/h", density=1000.0) == pytest.approx(1000.0)
    assert to_kg_s(5.0, None) == pytest.approx(5.0)
    with caplog.at_level("WARNING", logger="units"):
        assert to_kg_s(5.0, "bogus_unit") == pytest.approx(5.0)
    assert "bogus_unit" in caplog.text

    # Plate fin (staggered & inline) and Bessel annular fallback vs Kern-Kraus
    eta_stag = _fin_efficiency(
        "plate", 60.0, 237.0, 0.0004, 0.015, 0.025, pitch=0.06, pitch_parallel=0.05, staggered=True
    )
    eta_inl = _fin_efficiency(
        "plate", 60.0, 237.0, 0.0004, 0.015, 0.025, pitch=0.06, pitch_parallel=0.05, staggered=False
    )
    assert 0.3 < eta_stag < 1.0 and 0.3 < eta_inl < 1.0
    eta_kk = _fin_efficiency("annular", 60.0, 237.0, 0.0004, 0.015, 0.025)
    with (
        patch("ht.fin_efficiency_Kern_Kraus", side_effect=RuntimeError("boom")),
        pytest.warns(RuntimeWarning),
    ):
        eta_bessel = _fin_efficiency("annular", 60.0, 237.0, 0.0004, 0.015, 0.025)
    assert eta_bessel == pytest.approx(eta_kk, rel=0.02)
