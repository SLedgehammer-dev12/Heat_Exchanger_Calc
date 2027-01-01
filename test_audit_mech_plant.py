"""Regression tests for Audit Group 3 (Mechanical & Geometry) and Group 4 (ORC Plant Model)."""

import math
import re

import CoolProp.CoolProp as CP
import pytest

from fluids_db import get_fluid_data, materialize_fluid_data
from heat_exchanger import EXCHANGER_TYPE_FINNED, EXCHANGER_TYPE_SHELL, FinTubeHeatExchanger, Fluid
from mechanical import (
    MechanicalDesignError,
    api661_noise_level,
    asme_flat_cover_thickness,
    asme_formed_head_thickness,
    asme_wall_thickness,
    external_pressure_thickness,
    mechanical_design_report,
    tema_fiv_analysis,
    tema_tubesheet_thickness,
)
from orc_system_model import (
    solve_orc_system,
    therminol66_cp,
    therminol66_density,
    therminol66_vapor_pressure,
)
from test_live_balance import run_page, solve
from tubesheet_component import generate_tubesheet_svg, tube_layout

# ---------------------------------------------------------------------------
# Group 3: Mechanical controls & geometry warnings
# ---------------------------------------------------------------------------


def test_fiv_uses_real_tube_material_properties():
    base = {
        "D_o": 0.01905,
        "D_i": 0.01483,
        "pitch": 0.0238,
        "baffle_spacing": 0.4,
        "design_pressure": 10e5,
        "v_cross": 1.0,
        "rho_shell": 850.0,
    }

    def get_fn_vcrit(mat):
        rows = mechanical_design_report(base | {"tube_material": mat})
        fn_row = next(r for r in rows if "Doğal Frekans" in r["label"])
        vc_row = next(r for r in rows if "Akışkan-Elastik" in r["label"])
        fn = float(re.search(r"([\d.]+)\s*Hz", fn_row["value"]).group(1))
        vc = float(re.search(r"vcrit=([\d.]+)", vc_row["value"]).group(1))
        return fn, vc

    fn_steel, vc_steel = get_fn_vcrit("Karbon Çelik (k=45.0)")
    fn_cu, vc_cu = get_fn_vcrit("Bakır (k=400.0)")
    fn_ti, vc_ti = get_fn_vcrit("Titanyum Gr. 2 (k=21.9)")
    fn_al, vc_al = get_fn_vcrit("Alüminyum (k=237.0)")

    assert fn_cu < fn_steel and vc_cu < vc_steel * 0.85
    assert fn_ti < fn_steel and vc_ti < vc_steel * 0.85
    assert fn_al < fn_steel and vc_al < vc_steel * 0.70


def test_fiv_gas_damping_and_added_mass_confinement():
    res_gas = tema_fiv_analysis(0.01905, 0.00211, 1.0, 0.0238125, 2.0, rho_shell=2.0, rho_tube=1000.0)
    res_gas_high_damp = tema_fiv_analysis(
        0.01905, 0.00211, 1.0, 0.0238125, 2.0, rho_shell=2.0, rho_tube=1000.0, delta_0=0.05
    )
    assert res_gas["v_crit"] < res_gas_high_damp["v_crit"] * 0.70

    # At p_ratio = 1.25, Pettigrew/Chen c_m should be ~1.7-2.2, not 4.56
    res_liq = tema_fiv_analysis(0.020, 0.002, 1.0, 0.025, 1.0, rho_shell=1000.0, rho_tube=0.0, rho_metal=0.0)
    m_displaced = 1000.0 * math.pi * (0.020**2) / 4.0
    c_m = res_liq["m_e"] / m_displaced
    assert 1.5 <= c_m <= 2.3, f"Unexpected added mass coefficient c_m={c_m:.2f}"


def test_mechanical_report_runs_fiv_and_api661_at_zero_pressure_and_handles_none_ca():
    rows = mechanical_design_report(
        {
            "design_pressure": 0.0,
            "D_o": 0.01905,
            "D_i": 0.01483,
            "pitch": 0.0238,
            "baffle_spacing": 0.4,
            "v_cross": 1.0,
            "rho_shell": 850.0,
            "api_face_velocity": 2.8,
        }
    )
    labels = [r["label"] for r in rows]
    assert not any("ASME UG-27" in lbl for lbl in labels)
    assert any("Doğal Frekans" in lbl for lbl in labels)
    assert any("API 661 hava yüzey hızı" in lbl for lbl in labels)

    # corrosion_allowance=None should use default 3 mm, not 0 mm
    r_none = mechanical_design_report({"design_pressure": 10e5, "D_shell": 0.5, "corrosion_allowance": None})
    r_zero = mechanical_design_report({"design_pressure": 10e5, "D_shell": 0.5, "corrosion_allowance": 0.0})
    t_none = float(re.search(r"([\d.]+)", next(r for r in r_none if "UG-27" in r["label"])["value"]).group(1))
    t_zero = float(re.search(r"([\d.]+)", next(r for r in r_zero if "UG-27" in r["label"])["value"]).group(1))
    assert t_none > t_zero + 2.5


def test_asme_rejects_invalid_joint_efficiency_and_negative_ca():
    with pytest.raises(MechanicalDesignError):
        asme_wall_thickness(10e5, 0.25, 118e6, E=85.0)
    with pytest.raises(MechanicalDesignError):
        asme_formed_head_thickness(10e5, 0.5, 118e6, E=1.5)
    with pytest.raises(MechanicalDesignError):
        asme_formed_head_thickness(10e5, 0.5, 118e6, E=0.85, CA=-0.001)
    with pytest.raises(MechanicalDesignError):
        asme_flat_cover_thickness(10e5, 0.5, 118e6, E=1.2)
    with pytest.raises(MechanicalDesignError):
        asme_flat_cover_thickness(10e5, 0.5, 118e6, E=0.85, CA=-0.001)
    with pytest.raises(MechanicalDesignError):
        tema_tubesheet_thickness(10e5, 0.5, 118e6, 0.032, 0.0254, CA=-0.001)
    with pytest.raises(MechanicalDesignError):
        external_pressure_thickness(1e5, 0.5, 2.0, 118e6, CA=-0.001)


def test_api661_noise_level_uses_gpsa_30log_scaling_and_fan_count():
    pwl_1, spl_1 = api661_noise_level(tip_speed=60.0, fan_power_kw=22.0, distance_m=1.0)
    assert pwl_1 >= 100.0
    assert spl_1 >= 92.0
    pwl_4, spl_4 = api661_noise_level(tip_speed=60.0, fan_power_kw=22.0, distance_m=1.0, num_fans=4)
    assert pwl_4 - pwl_1 == pytest.approx(10.0 * math.log10(4), abs=0.05)
    assert spl_4 - spl_1 == pytest.approx(10.0 * math.log10(4), abs=0.05)


def test_impingement_does_not_flag_clean_pressurized_gas():
    hot = Fluid(name="CompressedAir", cp=1005.0, density=10.0, mu=2e-5, k_cond=0.03, single_phase=True)
    cold = Fluid(name="Water", cp=4180.0, density=998.0, mu=0.001, k_cond=0.6, single_phase=True)
    hx = FinTubeHeatExchanger(hot, cold, U=100.0, A=10.0, flow_type="counter", exchanger_type=EXCHANGER_TYPE_SHELL)
    geom = {
        "D_o": 0.01905,
        "D_i": 0.01655,
        "L": 3.0,
        "N_tubes": 40,
        "D_shell": 0.35,
        "pitch": 0.025,
        "baffle_spacing": 0.15,
        "baffle_cut": 0.25,
        "k_wall": 45.0,
    }
    res = hx.calculate_geometric_U(geom, m_hot=0.5, m_cold=5.0, hot_is_tube=False)
    gas_imp = [
        w for w in res["warnings"] if "impingement" in w.lower() or "çarptırma" in w.lower() or "çarpma" in w.lower()
    ]
    assert gas_imp and any("gaz/buhar" in w.lower() for w in gas_imp), res["warnings"]
    assert not any("> 740" in w for w in gas_imp)

    # Genuine two-phase service should still emit an impingement warning without a false '>' comparison
    res_tp = hx.calculate_geometric_U(geom | {"is_two_phase_shell": True}, m_hot=0.5, m_cold=5.0, hot_is_tube=False)
    tp_warns = [w for w in res_tp["warnings"] if "impingement" in w.lower() or "çarptırma" in w.lower()]
    assert tp_warns, res_tp["warnings"]
    assert not any(
        "> 740" in w and "ρv² = " in w and float(re.search(r"ρv² = ([\d.]+)", w).group(1)) <= 740 for w in tp_warns
    )


def test_fin_overlap_clearance_and_shell_tube_fit_warnings():
    hot = Fluid(name="Flue", cp=1100.0, density=0.5, mu=3e-5, k_cond=0.05)
    cold = Fluid(name="Oil", cp=2200.0, density=860.0, mu=0.001, k_cond=0.11)
    hx_f = FinTubeHeatExchanger(
        hot, cold, U=50.0, A=10.0, flow_type="cross_unmixed", exchanger_type=EXCHANGER_TYPE_FINNED
    )
    overlap_res = hx_f.calculate_geometric_U(
        {
            "D_o": 0.0254,
            "D_i": 0.0211,
            "L": 3.0,
            "N_tubes": 50,
            "pitch": 0.050,
            "k_wall": 45.0,
            "is_finned": True,
            "fin_height": 0.020,
            "fin_thickness": 0.0004,
            "fin_density": 400.0,
            "k_fin": 237.0,
        },
        m_hot=10.0,
        m_cold=5.0,
        hot_is_tube=False,
    )
    assert any("çakış" in w.lower() for w in overlap_res["warnings"]), overlap_res["warnings"]

    tight_res = hx_f.calculate_geometric_U(
        {
            "D_o": 0.0254,
            "D_i": 0.0211,
            "L": 3.0,
            "N_tubes": 50,
            "pitch": 0.060,
            "k_wall": 45.0,
            "is_finned": True,
            "fin_height": 0.0159,
            "fin_thickness": 0.0004,
            "fin_density": 400.0,
            "k_fin": 237.0,
        },
        m_hot=10.0,
        m_cold=5.0,
        hot_is_tube=False,
    )
    assert any("3.2 mm" in w for w in tight_res["warnings"]), tight_res["warnings"]

    hx_s = FinTubeHeatExchanger(hot, cold, U=50.0, A=10.0, flow_type="counter", exchanger_type=EXCHANGER_TYPE_SHELL)
    fit_res = hx_s.calculate_geometric_U(
        {
            "D_o": 0.0254,
            "D_i": 0.0211,
            "L": 3.0,
            "N_tubes": 100,
            "D_shell": 0.10,
            "pitch": 0.03175,
            "baffle_spacing": 0.10,
            "k_wall": 45.0,
        },
        m_hot=5.0,
        m_cold=5.0,
        hot_is_tube=False,
    )
    assert any("sığmıyor" in w.lower() for w in fit_res["warnings"]), fit_res["warnings"]


def test_tubesheet_partition_plate_fits_inside_clear_lane():
    layout = tube_layout(D_shell_mm=500.0, D_o_mm=25.4, pitch_mm=31.75, layout_angle="30", N_tubes=120, tube_passes=2)
    min_center_dist = min(abs(y) for _x, y, _p in layout["tubes"])
    clear_gap = 2.0 * (min_center_dist - 25.4 / 2.0)

    svg = generate_tubesheet_svg(
        D_shell_mm=500.0, D_o_mm=25.4, D_i_mm=21.1, pitch_mm=31.75, layout_angle="30", N_tubes=120, tube_passes=2
    )
    # Horizontal partition plate rect height
    m = re.search(r'<rect x="-250\.00" y="-[\d.]+" width="500\.00" height="([\d.]+)"', svg)
    assert m is not None, "Horizontal partition plate rect not found"
    plate_t = float(m.group(1))
    assert plate_t < clear_gap, f"Partition plate ({plate_t:.2f} mm) touches/overlaps tubes (gap {clear_gap:.2f} mm)"


# ---------------------------------------------------------------------------
# Group 4: ORC plant model tests
# ---------------------------------------------------------------------------


def test_full_bypass_shows_negative_net_power():
    out = run_page(
        """
        selectEquipment = () => {};
        applyInitData({});
        state.bypass_ratio = 1.0;
        const r = solvePlant(state, solveDesignPoint());
        console.log(JSON.stringify({ w_net: netPowerKw(r), w_turb: r.w_turb_kw }));
        """
    )
    assert out["w_turb"] == pytest.approx(0.0, abs=0.1)
    assert out["w_net"] < -2.0, f"Negative net power hidden: {out}"


def test_boiler_dp_depends_on_number_of_parallel_boilers():
    r1, r2, r5 = run_page(
        """
        selectEquipment = () => {};
        const out = [1, 2, 5].map(n => {
          applyInitData({});
          setBoilerCount(n);
          return solvePlant(state, solveDesignPoint());
        });
        console.log(JSON.stringify(out));
        """
    )
    assert r2["max_dp"] == pytest.approx(0.35, rel=0.02)
    assert r1["max_dp"] > r2["max_dp"] * 2.5
    assert r5["max_dp"] < r2["max_dp"] * 0.3


@pytest.mark.parametrize("fluid", ["Cyclopentane", "R245fa", "R1233zd(E)"])
def test_js_turbine_uses_real_fluid_enthalpy_drop(fluid):
    (r,) = solve({"set": {"orc_fluid_sel": fluid, "P_evap_bar": 14.0, "P_cond_bar": 2.0}})
    pe_pa = r["p_evap"] * 1e5
    pc_pa = r["p_cond_actual"] * 1e5
    t_sat_c = CP.PropsSI("T", "P", pe_pa, "Q", 1, fluid) - 273.15
    t_sup_k = max(t_sat_c + 0.1, r["t_cp_sup"]) + 273.15
    h1 = CP.PropsSI("H", "P", pe_pa, "T", t_sup_k, fluid)
    s1 = CP.PropsSI("S", "P", pe_pa, "T", t_sup_k, fluid)
    h2s = CP.PropsSI("H", "P", pc_pa, "S", s1, fluid)
    dh_real = max(0.0, h1 - h2s)
    assert r["dh_is"] == pytest.approx(dh_real, rel=0.03), f"{fluid}: JS={r['dh_is']:.0f} vs CoolProp={dh_real:.0f}"


def test_python_therminol66_properties_match_eastman_database():
    from orc_system_model import therminol66_viscosity

    t66 = get_fluid_data("Therminol 66")
    db_250 = materialize_fluid_data(t66, 250.0)
    db_200 = materialize_fluid_data(t66, 200.0)
    assert therminol66_cp(250.0) == pytest.approx(db_250["cp"], rel=0.01)
    assert therminol66_density(250.0) == pytest.approx(db_250["density"], rel=0.01)
    assert therminol66_viscosity(200.0) == pytest.approx(db_200["mu"], rel=0.05)
    assert 1300.0 <= therminol66_vapor_pressure(200.0) <= 2100.0
    assert 26500.0 <= therminol66_vapor_pressure(300.0) <= 34500.0
    res = solve_orc_system()
    assert res["pump"]["dp_pipe_bar"] > 0.0


def test_cuni_material_props_not_matched_as_pure_copper():
    from mechanical import _tube_material_props

    e_9010, rho_9010 = _tube_material_props("Bakır-Nikel 90/10 (k=45)")
    e_7030, rho_7030 = _tube_material_props("Bakır-Nikel 70/30 (k=29)")
    assert e_9010 == pytest.approx(124e9, rel=0.01), f"Cu-Ni 90/10 matched wrong E={e_9010}"
    assert e_7030 == pytest.approx(152e9, rel=0.01), f"Cu-Ni 70/30 matched wrong E={e_7030}"
    assert rho_9010 == pytest.approx(8940.0, rel=0.01) and rho_7030 == pytest.approx(8940.0, rel=0.01)


def test_mechanical_report_passes_num_fans_to_noise_level():
    from mechanical import mechanical_design_report

    base = {"api_tip_speed": 45.0, "fan_power_kw": 25.0, "noise_distance_m": 1.0}
    r1 = mechanical_design_report({**base, "num_fans": 1})
    r4 = mechanical_design_report({**base, "num_fans": 4})

    def _spl(rows):
        row = next(r for r in rows if "Gürültü" in r["label"])
        return float(row["value"].split()[0])

    assert _spl(r4) - _spl(r1) == pytest.approx(10.0 * 0.60206, abs=0.2)


@pytest.mark.parametrize(
    "fluid",
    ["Cyclopentane", "n-Pentane", "Isopentane", "R245fa", "R1233zd(E)", "Toluene"],
)
def test_orc_turbine_tables_contain_all_fluids_including_toluene_vacuum(fluid):
    from orc_schematic_component import _orc_turbine_tables

    tables = _orc_turbine_tables()
    assert fluid in tables, f"{fluid} missing from _orc_turbine_tables"
    assert tables[fluid]["pc"][0] <= 0.25 if fluid == "Toluene" else True
    # Ensure at least one positive dh entry exists
    flat = [v for pe_rows in tables[fluid]["dh"] for pc_rows in pe_rows for v in pc_rows]
    assert max(flat) > 10.0


@pytest.mark.parametrize(
    ("d_mm", "cls", "expected_mm"),
    [
        (152.0, "R", 7.11),
        (254.0, "C", 7.80),
        (305.0, "R", 8.38),
        (500.0, "R", 9.5),
        (500.0, "C", 7.9),
        (800.0, "R", 11.1),
        (800.0, "C", 9.5),
        (1200.0, "R", 12.7),
        (1200.0, "C", 11.1),
        (1800.0, "C", 12.7),
    ],
)
def test_tema_min_shell_thickness_all_tiers(d_mm, cls, expected_mm):
    from mechanical import tema_min_shell_thickness

    assert tema_min_shell_thickness(d_mm / 1000.0, cls) * 1000.0 == pytest.approx(expected_mm, abs=0.05)


def test_tema_tubesheet_and_asme_head_flat_cover_and_external_tube_collapse():
    from mechanical import (
        MechanicalDesignError,
        asme_flat_cover_thickness,
        asme_formed_head_thickness,
        mechanical_design_report,
        tema_tubesheet_thickness,
    )

    # R-7.131: min thickness = max(19.05 mm, Do + CA)
    assert tema_tubesheet_thickness(1e5, 0.3, 120e6, 0.065, 0.0508, CA=0.003, tema_class="R") >= 0.0538
    # CB-7.131: absolute floor 19.05 mm even at CA=0
    assert tema_tubesheet_thickness(1e5, 0.2, 120e6, 0.025, 0.01905, CA=0.0, tema_class="C") >= 0.01905

    # UG-34 bolt moment increases thickness
    t_no_bolt = asme_flat_cover_thickness(10e5, 0.5, 118e6, 0.85, CA=0.003)
    t_bolt = asme_flat_cover_thickness(10e5, 0.5, 118e6, 0.85, CA=0.003, bolt_load_n=120e3, gasket_arm_m=0.025)
    assert t_bolt > t_no_bolt

    # UG-32 rejects thick-wall pressures > 0.385*S*E
    with pytest.raises(MechanicalDesignError):
        asme_formed_head_thickness(500e5, 1.0, 100e6, 0.85)

    # Tube external collapse check catches thin titanium tubes under high shell pressure
    rows = mechanical_design_report(
        {
            "design_pressure": 40e5,
            "design_stress": 120e6,
            "D_shell": 0.6,
            "D_o": 0.0254,
            "D_i": 0.0236,  # thin 0.9 mm wall
            "baffle_spacing": 0.8,
            "tube_material": "Titanyum Gr. 2",
        }
    )
    tube_row = next(r for r in rows if "UG-27/UG-28" in r["label"])
    assert tube_row["ok"] is False


def test_fiv_pitch_strouhal_and_resonance_triggers():
    from mechanical import tema_fiv_analysis

    # Tighter pitch P/Do=1.25 produces higher Strouhal vortex shedding than P/Do=2.0
    r_tight = tema_fiv_analysis(0.02, 0.002, 1.0, 0.025, 2.0, 800.0)
    r_wide = tema_fiv_analysis(0.02, 0.002, 1.0, 0.040, 2.0, 800.0)
    assert r_tight["f_v"] > r_wide["f_v"] * 1.8

    # High crossflow triggers vortex lock-in (>=0.8) and fluidelastic instability
    r_high = tema_fiv_analysis(0.02, 0.0015, 2.0, 0.025, 8.0, 900.0, c_sonic=1200.0, D_shell=0.8)
    assert r_high["vortex_resonance_risk"] is True
    assert r_high["fluidelastic_risk"] is True


def test_cycles5_6_annulus_friction_bypass_dp_tubesheet_and_api661_velocity_head():
    from unittest.mock import patch

    import heat_exchanger as hx_mod
    from mechanical import api661_fan_power_check
    from orc_system_model import solve_orc_system
    from tubesheet_component import tube_layout

    # Double-pipe concentric annulus laminar friction (non-fluids path > circular 64/Re)
    hot = hx_mod.Fluid("Oil", cp=2200.0, density=850.0, mu=0.05, k_cond=0.12)
    cold = hx_mod.Fluid("Water", cp=4180.0, density=998.0, mu=0.001, k_cond=0.60)
    hx_dp = hx_mod.FinTubeHeatExchanger(hot, cold, U=1.0, A=1.0, flow_type="counter", exchanger_type="double_pipe")
    with patch.object(hx_mod, "FLUIDS_AVAILABLE", False):
        r_dp = hx_dp.calculate_geometric_U(
            {"D_o": 0.025, "D_i": 0.021, "D_shell": 0.05, "L": 3.0, "N_tubes": 1, "k_wall": 45.0},
            m_hot=0.2,
            m_cold=0.5,
            hot_is_tube=False,
        )
    assert r_dp["delta_p_shell"] > 0.0

    # 100% bypass: HX pressure drop drops to 0 bar (only piping/boiler loop remains)
    res_full_byp = solve_orc_system({"bypass_ratio": 1.0})
    res_no_byp = solve_orc_system({"bypass_ratio": 0.0})
    assert res_full_byp["pump"]["dp_bar"] < res_no_byp["pump"]["dp_bar"]
    assert res_full_byp["orc"]["Q_total_kW"] == 0.0

    # Tubesheet TEMA RCB-9.131 lane width & OTL clearance
    lay_sm = tube_layout(500.0, 19.05, 25.0, "30", 120, 2)
    lay_lg = tube_layout(700.0, 19.05, 25.0, "30", 200, 2)
    assert lay_sm["clear_lane"] >= 19.0
    assert lay_lg["clear_lane"] >= 22.2
    assert lay_lg["r_otl"] == pytest.approx(350.0 - (6.0 + 0.0025 * 700.0))

    # Non-ferrous tube unsupported span factor = 52*Do (warns where steel 60*Do would pass)
    hx_nf = hx_mod.FinTubeHeatExchanger(
        hot, cold, U=1.0, A=1.0, flow_type="cross_mixed_unmixed", exchanger_type="shell_and_tube"
    )
    r_nf = hx_nf.calculate_geometric_U(
        {
            "D_o": 0.0254,
            "D_i": 0.0211,
            "D_shell": 0.6,
            "L": 4.0,
            "N_tubes": 120,
            "pitch": 0.03175,
            "baffle_spacing": 0.72,  # 2*0.72 = 1.44m > 52*0.0254 = 1.32m, < 60*0.0254 = 1.52m
            "k_wall": 237.0,
            "tube_material": "Alüminyum (k=237)",
        },
        m_hot=5.0,
        m_cold=5.0,
        hot_is_tube=True,
    )
    assert any("desteklenmeyen boru boyu" in w.lower() for w in r_nf["warnings"])

    # API 661 fan power includes exit velocity head when fan_diameter is supplied
    fp_static = api661_fan_power_check(100.0, 125.0, num_fans=2)
    fp_dyn = api661_fan_power_check(100.0, 125.0, num_fans=2, fan_diameter=3.0)
    assert fp_dyn["fan_brake_power_kw"] > fp_static["fan_brake_power_kw"]


def test_ug28_tube_external_pressure_failure_is_not_swallowed(monkeypatch):
    import mechanical as mech

    def _fail_ext(*_args, **_kwargs):
        raise mech.MechanicalDesignError("UG-28 collapse capacity exceeded")

    monkeypatch.setattr(mech, "external_pressure_thickness", _fail_ext)
    rows = mech.mechanical_design_report(
        {
            "design_pressure": 20e5,
            "design_stress": 120e6,
            "D_shell": 0.6,
            "D_o": 0.0254,
            "D_i": 0.0211,
            "baffle_spacing": 0.8,
            "tube_material": "Alüminyum (k=237)",
        }
    )
    tube_row = next(r for r in rows if "UG-27/UG-28" in r["label"])
    assert tube_row["ok"] is False
    assert "UG-28" in tube_row["status"]


def test_cycle2_fiv_supercritical_span_and_impingement_checks():
    from mechanical import mechanical_design_report

    rows = mechanical_design_report(
        {
            "design_pressure": 10e5,
            "design_stress": 120e6,
            "D_shell": 0.8,
            "D_o": 0.020,
            "D_i": 0.016,
            "pitch": 0.025,
            "baffle_spacing": 0.85,  # 2*0.85/0.020 = 85 > 60
            "v_cross": 6.0,
            "v_nozzle": 4.0,
            "rho_shell": 800.0,  # rho*v^2 = 12800 > 2230
            "rho_tube": 750.0,
        }
    )
    fiv_row = next(r for r in rows if "Doğal Frekans" in r["label"])
    span_row = next(r for r in rows if "Desteklenmeyen Boru Açıklığı" in r["label"])
    imp_row = next(r for r in rows if "RCB-4.62" in r["label"])
    assert fiv_row["ok"] is False
    assert "> 1.2" in fiv_row["status"] or "0.8 ≤ fv/fn ≤ 1.2" in fiv_row["status"]
    assert span_row["ok"] is False
    assert imp_row["ok"] is False

    # Non-ferrous (52·Do) vs carbon steel (60·Do) unsupported span limit at 2*0.72/0.0254 = 56.7
    al_rows = mechanical_design_report(
        {"design_pressure": 10e5, "D_o": 0.0254, "baffle_spacing": 0.72, "tube_material": "Alüminyum (k=237)"}
    )
    cs_rows = mechanical_design_report(
        {"design_pressure": 10e5, "D_o": 0.0254, "baffle_spacing": 0.72, "tube_material": "Karbon Çelik"}
    )
    al_span = next(r for r in al_rows if "Desteklenmeyen Boru Açıklığı" in r["label"])
    cs_span = next(r for r in cs_rows if "Desteklenmeyen Boru Açıklığı" in r["label"])
    assert al_span["ok"] is False and "52" in al_span["value"]
    assert cs_span["ok"] is True and "60" in cs_span["value"]
