"""Regression and Python↔JS parity tests for the 10-step cyclic thermo & hydraulic audit."""

from __future__ import annotations

import math
import shutil
import unittest.mock as mock

import CoolProp.CoolProp as CP
import pytest

from heat_exchanger import EXCHANGER_TYPE_SHELL, FinTubeHeatExchanger, Fluid, _bell_delaware_shell_dp
from mechanical import api661_fan_power_check, api661_noise_level, mechanical_design_report
from orc_schematic_component import get_orc_schematic_html
from orc_system_model import solve_orc_system
from test_live_balance import run_page

NODE = shutil.which("node")


def test_solve_with_refinement_preserves_inlet_mass_flow_and_damps():
    hot = Fluid("hot", cp=1100.0, density=0.5, mu=3e-5, k_cond=0.05)
    cold = Fluid("cold", cp=2200.0, density=850.0, mu=0.001, k_cond=0.12)
    hx = FinTubeHeatExchanger(hot, cold, U=80.0, A=40.0, flow_type="counter", exchanger_type=EXCHANGER_TYPE_SHELL)

    seen_masses: list[tuple[float, float]] = []
    toggle = {"flip": False}

    def _rebuild(th_mid, tc_mid, m_h, m_c):
        seen_masses.append((m_h, m_c))
        # Oscillating U simulates Re=2000-3500 transition; damping must settle cleanly
        toggle["flip"] = not toggle["flip"]
        u_val = 95.0 if toggle["flip"] else 65.0
        return (
            m_h,
            m_c,
            FinTubeHeatExchanger(hot, cold, U=u_val, A=40.0, flow_type="counter", exchanger_type=EXCHANGER_TYPE_SHELL),
        )

    m_h_out, m_c_out, _, results = hx.solve_with_refinement(
        m_hot=12.0, m_cold=8.0, T_hot_in=450.0, T_cold_in=150.0, rebuild=_rebuild
    )
    assert m_h_out == pytest.approx(12.0)
    assert m_c_out == pytest.approx(8.0)
    assert all(mh == 12.0 and mc == 8.0 for mh, mc in seen_masses)
    assert len(seen_masses) <= 8
    assert results[0]["Q [W]"] > 0


def test_multizone_condenser_uses_psat_cp_and_distinct_default_zone_u():
    for t_sat_c, t_hot_in, t_sub in ((150.0, 200.0, 120.0), (50.0, 100.0, 35.0)):
        p_sat = float(CP.PropsSI("P", "T", t_sat_c + 273.15, "Q", 0, "Water"))
        h_fg = float(
            CP.PropsSI("H", "T", t_sat_c + 273.15, "Q", 1, "Water")
            - CP.PropsSI("H", "T", t_sat_c + 273.15, "Q", 0, "Water")
        )
        cp_v_true = float(CP.PropsSI("C", "T", 0.5 * (t_hot_in + t_sat_c) + 273.15, "P", p_sat, "Water"))
        cp_l_true = float(CP.PropsSI("C", "T", 0.5 * (t_sat_c + t_sub) + 273.15, "P", p_sat, "Water"))

        # Deliberately pass 1 atm pressure on Fluid to prove _zone_cp overrides with P_sat(T_sat)
        hot = Fluid("Water", is_coolprop=True, calc_temp_c=t_hot_in, pressure=101325.0, h_fg=h_fg)
        cold = Fluid("Water", cp=4184.0, density=998.0, mu=0.001, k_cond=0.6)
        hx = FinTubeHeatExchanger(
            hot, cold, U=1500.0, A=100.0, flow_type="counter", exchanger_type=EXCHANGER_TYPE_SHELL
        )
        res = hx.solve_multizone_condenser(
            m_hot=0.2, m_cold=10.0, T_hot_in=t_hot_in, T_sat=t_sat_c, T_cold_in=20.0, T_subcool=t_sub
        )
        assert res["Q_desuperheat [W]"] == pytest.approx(0.2 * cp_v_true * (t_hot_in - t_sat_c), rel=0.03)
        assert res["Q_subcooling [W]"] == pytest.approx(0.2 * cp_l_true * (t_sat_c - t_sub), rel=0.03)
        assert any("U_desup=" in w and "U_sub=" in w for w in res["warnings"])


def test_segmented_high_ntu_converges_without_negative_kelvin():
    hot = Fluid("Air", is_coolprop=True, calc_temp_c=200.0, pressure=101325.0)
    cold = Fluid("Water", cp=4184.0, density=998.0, mu=0.001, k_cond=0.6)
    hx = FinTubeHeatExchanger(hot, cold, U=500.0, A=20.0, flow_type="counter", exchanger_type=EXCHANGER_TYPE_SHELL)
    # High NTU(1-Cr) regime: m_hot=0.2 (C_h=205), m_cold=5.0 (C_c=20920), NTU ≈ 49, Cr ≈ 0.01
    res = hx.solve_segmented(m_hot=0.2, m_cold=5.0, T_hot_in=300.0, T_cold_in=30.0, n_segments=10)
    assert res["T_hot_out [C]"] >= 29.9
    assert res["T_hot_out [C]"] < 35.0
    assert res["T_cold_out [C]"] <= 300.1
    assert res["epsilon"] > 0.98
    assert not any("kök bulamadı" in w for w in res["warnings"])


def test_crossflow_F_continuous_at_tiny_epsilon():
    hot = Fluid("hot", cp=1000.0, density=1.0, mu=2e-5, k_cond=0.03)
    cold = Fluid("cold", cp=100000.0, density=1000.0, mu=0.001, k_cond=0.6)
    hx = FinTubeHeatExchanger(hot, cold, U=10.0, A=1.0, flow_type="cross_unmixed")
    # Tiny heat transfer => eps ~ 1e-8, Cr = 0.01; F must stay near 1.0, NOT drop to Cr
    F = hx._calc_lmtd_F(100.0, 20.0, 100.0 - 8e-7, 20.0 + 8e-9, 1000.0, 100000.0)
    assert F == pytest.approx(1.0, abs=0.02)  # noqa: SIM300


def test_solve_lmtd_ht_calls_ht_library():
    import ht

    hot = Fluid("hot", cp=1100.0, density=0.6, mu=3e-5, k_cond=0.05)
    cold = Fluid("cold", cp=2200.0, density=850.0, mu=0.001, k_cond=0.12)
    hx = FinTubeHeatExchanger(hot, cold, U=120.0, A=30.0, flow_type="counter", exchanger_type=EXCHANGER_TYPE_SHELL)
    with mock.patch.object(ht, "LMTD", wraps=ht.LMTD) as spy_lmtd:
        r_ht = hx.solve_lmtd(m_hot=5.0, m_cold=3.0, T_hot_in=400.0, T_cold_in=150.0, source="ht")
        assert spy_lmtd.call_count > 0
    r_ntu = hx.solve_ntu(m_hot=5.0, m_cold=3.0, T_hot_in=400.0, T_cold_in=150.0)
    assert r_ht["Q [W]"] == pytest.approx(r_ntu["Q [W]"], rel=0.001)


def test_bell_delaware_laminar_shell_passes_and_1pass_tube_loss():
    j_lam = {"J_b": 0.8, "J_l": 0.75, "F_bp": 0.2, "r_lm": 0.3, "r_s": 0.4, "r_ss": 0.0}
    dp_1 = _bell_delaware_shell_dp(
        m_out=1.0,
        rho=850.0,
        mu=0.5,
        D_shell=0.5,
        D_o=0.01905,
        pitch=0.025,
        L=4.0,
        baffle_spacing=0.25,
        baffle_cut=0.25,
        layout_angle="30",
        j_factors=j_lam,
        tube_count=150,
        shell_passes=1,
    )
    dp_2 = _bell_delaware_shell_dp(
        m_out=1.0,
        rho=850.0,
        mu=0.5,
        D_shell=0.5,
        D_o=0.01905,
        pitch=0.025,
        L=4.0,
        baffle_spacing=0.25,
        baffle_cut=0.25,
        layout_angle="30",
        j_factors=j_lam,
        tube_count=150,
        shell_passes=2,
    )
    assert dp_1 > 5000.0  # Laminar oil pressure drop must not collapse
    assert dp_2 > dp_1 * 4.0  # 2-pass shell significantly increases dP

    # 1-pass tube must include K=1.5 entrance/exit/nozzle loss
    hot = Fluid("Water", cp=4184.0, density=998.0, mu=0.001, k_cond=0.6)
    cold = Fluid("Water", cp=4184.0, density=998.0, mu=0.001, k_cond=0.6)
    hx = FinTubeHeatExchanger(hot, cold, U=500.0, A=10.0, flow_type="counter", exchanger_type=EXCHANGER_TYPE_SHELL)
    res = hx.calculate_geometric_U(
        {
            "D_o": 0.01905,
            "D_i": 0.01655,
            "L": 2.0,
            "N_tubes": 40,
            "D_shell": 0.3,
            "pitch": 0.025,
            "baffle_spacing": 0.2,
            "baffle_cut": 0.25,
            "k_wall": 45.0,
            "tube_passes": 1,
        },
        m_hot=5.0,
        m_cold=5.0,
        hot_is_tube=True,
    )
    assert res["pump_power_tube_el"] > res["pump_power_tube"]
    assert res["pump_power_shell_el"] > res["pump_power_shell"]


def test_api661_si_noise_cold_ambient_and_whru_guard():
    pwl, spl = api661_noise_level(tip_speed=60.0, fan_power_kw=22.0, distance_m=1.0, num_fans=1)
    assert pwl == pytest.approx(36.1 + 10.0 * math.log10(22.0) + 30.0 * math.log10(60.0), abs=0.1)
    assert spl == pytest.approx(pwl - 10.0 * math.log10(2.0 * math.pi), abs=0.1)

    fan = api661_fan_power_check(v_air_m3_s=100.0, dp_static_pa=160.0, t_design_c=30.0, t_ambient_min_c=-10.0)
    assert fan["cold_ambient_bhp_kw"] > fan["fan_brake_power_kw"] * 1.14
    assert fan["recommended_motor_kw"] >= fan["cold_ambient_bhp_kw"]
    assert fan["fan_electrical_power_kw"] == pytest.approx(fan["fan_brake_power_kw"] / 0.92, rel=1e-4)

    # Hot flue gas WHRU must not emit API 661 ambient-air face-velocity check
    rows = mechanical_design_report(
        {"design_pressure": 1.0e6, "api_face_velocity": 8.5, "rho_shell": 0.5, "T_hot_in": 480.0}
    )
    assert not any("hava yüzey hızı" in r["label"] for r in rows)


def test_python_orc_bypass_efficiency_shaft_power_and_npsh_sat():
    base = solve_orc_system({"condenser_type": "air", "enable_dual_whru": True, "P_cond_bar": 2.0})
    assert base["pump"]["W_el_kW"] > base["pump"]["W_shaft_kW"]
    assert base["feed_pump"]["W_el_kW"] > base["feed_pump"]["W_shaft_kW"]
    assert base["condenser"]["W_parasitic_kW"] > base["condenser"]["W_shaft_kW"]
    assert base["orc"]["cycle_eff_gross_pct"] > base["orc"]["cycle_eff_pct"]
    assert "NPSH_a_sat_m" in base["feed_pump"]

    byp = solve_orc_system({"condenser_type": "air", "enable_dual_whru": True, "bypass_ratio": 1.0})
    assert byp["orc"]["plant_eff_pct"] == 0.0
    assert byp["condenser"]["W_fan_kW"] == 0.0
    assert byp["orc"]["W_net_kW"] < 0.0


@pytest.mark.skipif(NODE is None, reason="node bulunamadı")
def test_python_js_orc_parity_subcooling_turbine_and_cold_start():
    py_acc = solve_orc_system(
        {
            "condenser_type": "air",
            "enable_dual_whru": True,
            "m_oil": 32.0,
            "m_cp": 11.5,
            "P_evap_bar": 14.0,
            "P_cond_bar": 2.0,
            "T_cp_in": 67.0,
            "T_flue_in": 480.0,
            "m_flue": 36.0,
            "UA_sh_kW_K": 15.0,
            "UA_ph_kW_K": 45.0,
        }
    )

    out = run_page(
        """
        selectEquipment = () => {};
        applyInitData({});
        state.condenser_type = 'air';
        state.P_evap_bar = 14.0;
        state.P_cond_bar = 2.0;
        const r_acc = solvePlant(state, solveDesignPoint());
        const d_acc = solveDesignPoint();

        // 100% bypass
        state.bypass_ratio = 1.0;
        const r_byp = solvePlant(state, d_acc);
        state.bypass_ratio = 0.0;

        // Multizone t_subcool wiring
        state.enable_multizone = true;
        state.t_subcool = 55.0;
        const r_sub = solvePlant(state, null);
        state.enable_multizone = false;

        // Low-load / zero-load 2nd law check
        state.T_air_in = 35.0;
        state.P_cond_bar = 1.0;
        const r_low = solvePlant(state, null);

        // Turbine smoothness across sliding-pressure part load
        const dh_curve = [2.5, 3.0, 4.0, 5.0, 6.0].map(pe =>
          orcTurbineDhIs('Cyclopentane', pe, 1.5, orcFluidTsat(pe, 'Cyclopentane') + 20.0, orcFluidTsat(pe, 'Cyclopentane'), 1680.0, 1.08)
        );
        const cpv_14 = orcFluidCpVap('Cyclopentane', 14.0, 180.0, 160.0, 1680.0);

        // Cold-start HI 9.6.7 derating + laminar fitting loss
        state.fit_dp_bar = 0.5;
        const cs = coldStart(state, r_acc);
        const fit_20 = fittingLoss(state, 995.0, 120.0);
        const fit_160 = fittingLoss(state, 900.0, 50000.0);

        console.log(JSON.stringify({
          acc: {
            w_fan: r_acc.w_cond_parasitic_kw,
            w_net: netPowerKw(r_acc),
            eta_cyc: (r_acc.w_turb_kw - r_acc.w_cp_pump_kw) / (r_acc.q_orc_total / 1000.0) * 100.0,
            t_liq_in: r_acc.t_cp_liq_in
          },
          byp: {
            w_fan: r_byp.w_cond_parasitic_kw,
            plant_eff: r_byp.q_boiler > 10000.0 ? netPowerKw(r_byp) / (r_byp.q_boiler / 1000.0) * 100.0 : 0.0
          },
          sub_t_liq: r_sub.t_cp_liq_in,
          low: { t_liq: r_low.t_cp_liq_in, t_cool: r_low.tCool },
          dh_curve,
          cpv_14,
          cs_20: cs.find(x => x.t === 20.0).W_kW,
          cs_160: cs.find(x => x.t === 160.0).W_kW,
          fit_20,
          fit_160
        }));
        """
    )

    # 1) ACC fan power parity within ±15%
    assert out["acc"]["w_fan"] == pytest.approx(py_acc["condenser"]["W_fan_kW"], rel=0.15)
    # 2) JS eta_cycle matches Python cycle_eff_pct within ±1.0 pp
    assert abs(out["acc"]["eta_cyc"] - py_acc["orc"]["cycle_eff_pct"]) <= 1.0
    # 3) 100% bypass: fan off and plant_eff == 0.0
    assert out["byp"]["w_fan"] == 0.0
    assert out["byp"]["plant_eff"] == 0.0
    # 4) Subcooling wired to t_subcool and never violates 2nd law below tCool
    assert out["sub_t_liq"] == pytest.approx(55.0, abs=0.5)
    assert out["low"]["t_liq"] > out["low"]["t_cool"]
    # 5) Turbine dh_is monotonic and matches CoolProp across sliding-pressure part load (no ideal-gas jump)
    dh = out["dh_curve"]
    assert all(dh[i] < dh[i + 1] for i in range(len(dh) - 1))
    for pe, dh_js in zip((2.5, 3.0, 4.0, 5.0, 6.0), dh, strict=True):
        t_sat_c = CP.PropsSI("T", "P", pe * 1e5, "Q", 1, "Cyclopentane") - 273.15
        t_sup_k = t_sat_c + 20.0 + 273.15
        h1 = CP.PropsSI("H", "P", pe * 1e5, "T", t_sup_k, "Cyclopentane")
        s1 = CP.PropsSI("S", "P", pe * 1e5, "T", t_sup_k, "Cyclopentane")
        dh_cp = h1 - CP.PropsSI("H", "P", 1.5e5, "S", s1, "Cyclopentane")
        assert dh_js == pytest.approx(dh_cp, rel=0.05), f"pe={pe}: JS={dh_js:.0f} vs CP={dh_cp:.0f}"
    # 6) Real Cyclopentane cp_vap > 1900 J/(kg·K) at 14 bar, 180 °C
    assert out["cpv_14"] > 1900.0
    # 7) Cold-start fittingLoss increases in laminar regime & HI 9.6.7 derates pump power
    assert out["fit_20"] > out["fit_160"] * 2.0
    assert out["cs_20"] > out["cs_160"] * 2.0
    # Sanity check page HTML contains updated M_CP_NOTE
    assert "tasarım üst debisidir" in get_orc_schematic_html()
