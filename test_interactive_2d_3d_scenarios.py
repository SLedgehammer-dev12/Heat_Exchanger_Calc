"""100-scenario dynamic cyclic 2D/3D verification, transition tests & Advanced menu checks."""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest

from orc_schematic_component import get_orc_schematic_html

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node bulunamadı")

LINE_KEYS_13 = [
    "oil_sup",
    "oil_sh_in",
    "oil_mid",
    "oil_ret",
    "oil_mixed",
    "bypass",
    "cp_vap",
    "cp_sup",
    "cp_exh",
    "cp_cond",
    "cp_liq",
    "coolant",
    "coolant_out",
]
LINE_BAR_KEYS_10 = [
    "oil_sup",
    "oil_sh_in",
    "bypass",
    "oil_mid",
    "oil_ret",
    "cp_vap",
    "cp_sup",
    "cp_exh",
    "cp_cond",
    "cp_liq",
]


def _make_dom_harness() -> str:
    return """
const makeClassList = () => {
  const s = new Set();
  return {
    add: (...xs) => xs.forEach(x => s.add(x)),
    remove: (...xs) => xs.forEach(x => s.delete(x)),
    toggle: (x, force) => force === undefined ? (s.has(x) ? (s.delete(x), false) : (s.add(x), true)) : (force ? (s.add(x), true) : (s.delete(x), false)),
    contains: x => s.has(x),
    list: () => [...s]
  };
};
const elems = {};
const getEl = (id) => {
  if (!elems[id]) {
    elems[id] = {
      id,
      innerHTML: '',
      innerText: '',
      textContent: '',
      value: '',
      style: { display: '', opacity: '', stroke: '', strokeWidth: '', strokeDasharray: '', color: '', visibility: '', transform: '', setProperty() {} },
      classList: makeClassList(),
      dataset: {},
      attributes: {},
      setAttribute(k, v) { this.attributes[k] = v; },
      getAttribute(k) { return this.attributes[k]; },
      addEventListener() {},
      removeAttribute() {},
      insertAdjacentHTML() {},
      replaceChildren() {},
      appendChild() {},
      scrollIntoView() {},
      getBoundingClientRect: () => ({ top: 100, width: 800, height: 600 }),
      getComputedTextLength: () => 40,
      matches: () => false,
      closest: () => null,
      querySelector: () => null,
      querySelectorAll: () => [],
      clientWidth: 800,
      clientHeight: 600,
    };
  }
  return elems[id];
};
const scrollBox = getEl('__schematic_scroll__');
const docListeners = {};
const document = {
  hidden: false,
  getElementById: (id) => getEl(id),
  querySelector: (sel) => sel === '.schematic-scroll' ? scrollBox : sel === '.inspector-box' ? getEl('__insp_box__') : null,
  querySelectorAll: () => [],
  activeElement: null,
  addEventListener: (ev, fn) => { (docListeners[ev] = docListeners[ev] || []).push(fn); },
  createElement: () => getEl('__tmp_' + Math.random()),
  body: getEl('__body__'),
};
const window = {
  innerWidth: 1280,
  innerHeight: 800,
  addEventListener() {},
  removeEventListener() {},
  parent: { postMessage() {} },
  matchMedia: () => ({ matches: false }),
};
const requestAnimationFrame = () => 1;
const cancelAnimationFrame = () => {};
"""


def _run_both_scripts(runner_js: str) -> dict:
    html = get_orc_schematic_html()
    scripts = [s for s in re.findall(r"<script>(.*?)</script>", html, re.S) if s.strip()]
    assert len(scripts) == 2
    payload = _make_dom_harness() + scripts[0] + "\n" + scripts[1] + "\n" + runner_js
    assert NODE is not None
    done = subprocess.run([NODE, "-"], input=payload, capture_output=True, encoding="utf-8", timeout=90)
    assert done.returncode == 0, done.stderr[-2500:]
    return json.loads(done.stdout)


def _build_100_scenarios() -> list[dict]:
    scenarios: list[dict] = []

    def add(name: str, **cfg):
        scenarios.append({"name": name, **cfg})

    # 1-5: Boiler train counts (1..5)
    for n in (1, 2, 3, 4, 5):
        add(f"boilers_{n}", n_boilers=n)

    # 6-9: Asymmetric boiler oil splits
    add("asym_2", n_boilers=2, splits=[0.7, 0.3])
    add("asym_3", n_boilers=3, splits=[0.6, 0.2, 0.2])
    add("asym_4", n_boilers=4, splits=[0.4, 0.3, 0.2, 0.1])
    add("asym_5", n_boilers=5, splits=[0.35, 0.25, 0.2, 0.1, 0.1])

    # 10-21: All 6 ORC fluids across ACC (air) and Water condensers
    fluid_specs = [
        ("Cyclopentane", 14.0, 2.0, 1.5),
        ("n-Pentane", 14.0, 2.0, 1.5),
        ("Isopentane", 14.0, 2.0, 1.5),
        ("R245fa", 16.0, 3.0, 2.2),
        ("R1233zd(E)", 16.0, 2.8, 2.0),
        ("Toluene", 8.0, 0.4, 0.3),
    ]
    for fl, pe, pc_air, pc_wat in fluid_specs:
        add(
            f"fluid_{fl}_air",
            set={"orc_fluid_sel": fl, "condenser_type": "air", "P_evap_bar": pe, "P_cond_bar": pc_air},
        )
        add(
            f"fluid_{fl}_water",
            set={"orc_fluid_sel": fl, "condenser_type": "water", "P_evap_bar": pe, "P_cond_bar": pc_wat},
        )

    # 22-26: Bypass ratio sweep (ACC)
    for byp in (0.0, 0.2, 0.5, 0.8, 1.0):
        add(f"bypass_air_{byp}", set={"condenser_type": "air", "bypass_ratio": byp})

    # 27-29: Bypass ratio sweep (Water)
    for byp in (0.3, 0.7, 1.0):
        add(f"bypass_water_{byp}", set={"condenser_type": "water", "P_cond_bar": 1.5, "bypass_ratio": byp})

    # 30-33: Thermal oils
    for oil in ("Therminol 66", "Therminol VP-1", "Dowtherm J", "Custom Oil"):
        extra = {"oil_rho": 860.0, "oil_cp": 2200.0, "oil_mu": 0.0009, "oil_k": 0.115} if oil == "Custom Oil" else {}
        add(f"oil_{oil}", set={"oil_fluid_sel": oil, **extra})

    # 34-36: Pipe heat losses
    for loss in (0.0, 15.0, 35.0):
        add(f"pipe_loss_{loss}", set={"delta_T_pipe_loss": loss})

    # 37-38: Manual SH inlet temperature
    add("manual_sh_280", set={"is_manual_t_sh_in": True, "T_oil_sh_in": 280.0})
    add("manual_sh_320", set={"is_manual_t_sh_in": True, "T_oil_sh_in": 320.0})

    # 39-41: Fouling basis & heavy fouling
    add("fouling_clean", set={"ua_basis": "clean", "sh_shell_fouling": 0.0001, "ph_shell_fouling": 0.0001})
    add("fouling_design_heavy", set={"ua_basis": "design", "sh_shell_fouling": 0.0006, "ph_shell_fouling": 0.0006})
    add("fouling_clean_heavy", set={"ua_basis": "clean", "sh_shell_fouling": 0.0005, "ph_tube_fouling": 0.0003})

    # 42-45: UA sweeps
    add("ua_low_sh", set={"UA_sh": 5.0, "UA_ph": 45.0})
    add("ua_high_sh", set={"UA_sh": 45.0, "UA_ph": 45.0})
    add("ua_low_ph", set={"UA_sh": 15.0, "UA_ph": 15.0})
    add("ua_high_ph", set={"UA_sh": 15.0, "UA_ph": 120.0})

    # 46-49: Flue gas temperature sweeps
    for tf in (300.0, 380.0, 540.0, 620.0):
        add(f"flue_T_{tf}", b_all={"T_flue_in": tf})

    # 50-52: Flue gas mass flow sweeps
    for mf in (10.0, 24.0, 35.0):
        add(f"flue_m_{mf}", b_all={"m_flue": mf})

    # 53-55: Ambient air temperature sweeps (ACC)
    for ta in (10.0, 25.0, 42.0):
        add(f"air_T_{ta}", set={"condenser_type": "air", "T_air_in": ta})

    # 56-57: Cooling water temperature sweeps (Water)
    for tw in (15.0, 32.0):
        add(f"cw_T_{tw}", set={"condenser_type": "water", "P_cond_bar": 1.5, "T_cw_in": tw})

    # 58-59: Multizone subcooling target
    add("multizone_sub_45", set={"enable_multizone": True, "t_subcool": 45.0, "P_cond_bar": 2.0})
    add("multizone_sub_62", set={"enable_multizone": True, "t_subcool": 62.0, "P_cond_bar": 2.0})

    # 60-63: Pressure & oil flow sweeps
    add("pevap_8", set={"P_evap_bar": 8.0, "P_cond_bar": 1.5})
    add("pevap_22", set={"P_evap_bar": 22.0, "P_cond_bar": 2.0})
    add("moil_16", set={"m_oil": 16.0})
    add("moil_64", set={"m_oil": 64.0})

    # 64-72: SH/PH UA & m_cp high-oil-ΔT sweeps
    for ua_sh, ua_ph, m_cp in (
        (10.0, 80.0, 14.0),
        (20.0, 100.0, 18.0),
        (30.0, 150.0, 22.0),
        (60.0, 250.0, 30.0),
        (5.0, 20.0, 5.0),
        (15.0, 60.0, 12.0),
        (25.0, 200.0, 16.0),
        (40.0, 160.0, 25.0),
        (60.0, 120.0, 20.0),
    ):
        add(f"hx_sh{int(ua_sh)}_ph{int(ua_ph)}_mcp{int(m_cp)}", set={"UA_sh": ua_sh, "UA_ph": ua_ph, "m_cp": m_cp})

    # 73-78: Cyclopentane P_evap_bar sweep (CoolProp saturation accuracy)
    for pe in (6.0, 10.0, 14.0, 18.0, 22.0, 25.0):
        add(f"pevap_cp_{int(pe)}", set={"orc_fluid_sel": "Cyclopentane", "P_evap_bar": pe, "P_cond_bar": 1.8})

    # 79-83: P_cond_bar sweep
    for pc in (1.0, 1.5, 2.0, 2.8, 3.5):
        add(f"pcond_cp_{pc}", set={"condenser_type": "air", "P_evap_bar": 14.0, "P_cond_bar": pc})

    # 84-87: Additional thermal oils / high-flow combos
    for tag, cfg in (
        ("oil_vp1_high_duty", {"oil_fluid_sel": "Therminol VP-1", "m_oil": 48.0, "UA_ph": 120.0, "m_cp": 18.0}),
        ("oil_dj_low_flow", {"oil_fluid_sel": "Dowtherm J", "m_oil": 20.0, "UA_ph": 60.0, "m_cp": 9.0}),
        ("oil_t66_5boilers", {"oil_fluid_sel": "Therminol 66", "m_oil": 70.0, "UA_ph": 200.0, "m_cp": 25.0}),
        (
            "oil_custom_high",
            {
                "oil_fluid_sel": "Custom Oil",
                "oil_rho": 820.0,
                "oil_cp": 2350.0,
                "oil_mu": 0.0007,
                "oil_k": 0.12,
                "m_oil": 40.0,
            },
        ),
    ):
        add(tag, n_boilers=5 if "5boilers" in tag else 2, set=cfg)

    # 88-90: Extreme pipe heat losses
    for loss in (5.0, 30.0, 50.0):
        add(f"pipe_loss_ext_{int(loss)}", set={"delta_T_pipe_loss": loss})

    # 91-94: Extreme coolant temperatures
    add("air_extreme_5", set={"condenser_type": "air", "T_air_in": 5.0})
    add("air_extreme_45", set={"condenser_type": "air", "T_air_in": 45.0})
    add("cw_extreme_10", set={"condenser_type": "water", "P_cond_bar": 1.2, "T_cw_in": 10.0})
    add("cw_extreme_38", set={"condenser_type": "water", "P_cond_bar": 2.0, "T_cw_in": 38.0})

    # 95-100: Combined multi-train, bypass, fouling, and subcooling scenarios
    add(
        "combo_3b_byp15_clean",
        n_boilers=3,
        set={"bypass_ratio": 0.15, "ua_basis": "clean", "UA_sh": 25.0, "UA_ph": 90.0, "m_cp": 15.0},
    )
    add(
        "combo_4b_byp25_foul",
        n_boilers=4,
        set={
            "bypass_ratio": 0.25,
            "ua_basis": "design",
            "sh_shell_fouling": 0.0004,
            "ph_shell_fouling": 0.0004,
            "UA_ph": 140.0,
            "m_cp": 20.0,
        },
    )
    add(
        "combo_5b_water_high",
        n_boilers=5,
        set={"condenser_type": "water", "P_cond_bar": 1.5, "m_oil": 80.0, "UA_sh": 45.0, "UA_ph": 220.0, "m_cp": 28.0},
    )
    add(
        "combo_1b_low_gas_sub",
        n_boilers=1,
        b_all={"T_flue_in": 340.0, "m_flue": 14.0},
        set={"enable_multizone": True, "t_subcool": 48.0, "P_evap_bar": 10.0, "UA_ph": 50.0},
    )
    add(
        "combo_2b_r245fa_hot",
        n_boilers=2,
        set={
            "orc_fluid_sel": "R245fa",
            "condenser_type": "air",
            "T_air_in": 38.0,
            "P_evap_bar": 18.0,
            "P_cond_bar": 3.5,
            "UA_ph": 110.0,
            "m_cp": 18.0,
        },
    )
    add(
        "combo_2b_toluene_loss",
        n_boilers=2,
        b_all={"T_flue_in": 560.0},
        set={
            "orc_fluid_sel": "Toluene",
            "P_evap_bar": 12.0,
            "P_cond_bar": 0.5,
            "delta_T_pipe_loss": 20.0,
            "UA_sh": 25.0,
            "UA_ph": 85.0,
        },
    )

    assert len(scenarios) == 100, f"Expected 100 scenarios, got {len(scenarios)}"
    return scenarios


def test_100_dynamic_cyclic_scenarios_2d_3d_parity():
    scenarios = _build_100_scenarios()
    runner = (
        f"const SCENARIOS = {json.dumps(scenarios)};\n"
        """
        const out = SCENARIOS.map(sc => {
          applyInitData({});
          state.bypass_ratio = 0.0;
          if (sc.n_boilers) setBoilerCount(sc.n_boilers, sc.splits ? [...sc.splits, 0, 0, 0, 0, 0].slice(0, 5) : null);
          if (sc.b_all) state.boilers.forEach(b => Object.assign(b, sc.b_all));
          if (sc.set) Object.entries(sc.set).forEach(([k, v]) => { state[k] = v; });
          const r = solvePlant(state, solveDesignPoint());
          recalculate();
          const t3d = window.latestCalcResult;
          const flows = massFlows();
          const rates = {};
          Object.entries(FLOW_LINES).forEach(([k, info]) => { rates[k] = flowRate(info.flow, flows); });
          return {
            name: sc.name,
            n_boilers: state.n_boilers,
            bypass_ratio: state.bypass_ratio,
            converged: r.converged,
            balance_kw: r.balance_kw,
            condInfeasible: r.condInfeasible,
            t_cp_liq_in: r.t_cp_liq_in,
            tCool: r.tCool,
            t_sat: r.t_sat,
            t_cp_sup: r.t_cp_sup,
            t_oil_sup: r.t_oil_sup,
            t_oil_sh_in: r.t_oil_sh_in_final,
            t_oil_sh_out: r.t_oil_sh_out,
            t_oil_evap_out: r.t_oil_evap_out,
            t_oil_ph_out: r.t_oil_ph_out,
            delta_t_pinch: r.delta_t_pinch,
            m_cp_actual: r.m_cp_actual,
            q_pipe_loss: r.q_pipe_loss,
            w_pump_shaft_kw: r.w_pump_shaft_kw,
            w_turb_kw: r.w_turb_kw,
            q_orc_total: r.q_orc_total,
            q_boiler: r.q_boiler,
            q_cond: r.q_cond,
            w_cond_parasitic_kw: r.w_cond_parasitic_kw,
            eta_carnot: r.eta_carnot,
            w_net_kw: netPowerKw(r),
            plant_eff: r.q_boiler > 10000.0 ? (netPowerKw(r) / (r.q_boiler / 1000.0) * 100.0) : 0.0,
            t3d_ok: Boolean(
              t3d && t3d.superheater && t3d.boiler && t3d.turbine && t3d.condenser
              && t3d.pump_oil && t3d.pump_cp && t3d.valve && t3d.operating_point
              && Number.isFinite(t3d.superheater.T_oil_out)
              && Number.isFinite(t3d.boiler.T_oil_in)
              && Number.isFinite(t3d.boiler.T_oil_evap_out)
              && Number.isFinite(t3d.boiler.Q_evap_kW)
              && Number.isFinite(t3d.boiler.Q_pre_kW)
              && Math.abs(t3d.superheater.T_oil_out - t3d.boiler.T_oil_in) < 1e-4
            ),
            t3d_bypass_line: t3d && t3d.lines ? t3d.lines.bypass : null,
            t3d_boilers_len: t3d && t3d.boilers ? t3d.boilers.length : -1,
            t3d_wt: t3d && t3d.turbine ? t3d.turbine.W_el_kW : null,
            t3d_qc: t3d && t3d.condenser ? t3d.condenser.Q_kW : null,
            lines: t3d ? t3d.lines : {},
            lines_bar: t3d ? t3d.lines_bar : {},
            rates,
          };
        });
        console.log(JSON.stringify(out));
        """
    )
    results = _run_both_scripts(runner)
    assert len(results) == 100

    for res in results:
        tag = res["name"]
        assert res["converged"], f"{tag}: did not converge"
        indep_gap_kw = (res["q_boiler"] - res["q_pipe_loss"] - res["q_orc_total"]) / 1000.0
        assert abs(indep_gap_kw) <= 0.5, f"{tag}: independent energy_gap_kw={indep_gap_kw}"
        assert abs(res["balance_kw"]) <= 0.5, f"{tag}: balance_kw={res['balance_kw']}"
        assert res["q_orc_total"] <= res["q_boiler"] + 500.0, f"{tag}: Q_orc > Q_boiler"
        # 2nd-law monotonic oil temperature cascade across SH -> Evap -> Preheater
        assert res["t_oil_sh_in"] >= res["t_oil_sh_out"] - 1e-4, f"{tag}: oil rose in SH"
        assert res["t_oil_sh_out"] >= res["t_oil_evap_out"] - 1e-4, f"{tag}: oil rose in Evap"
        assert res["t_oil_evap_out"] >= res["t_oil_ph_out"] - 1e-4, f"{tag}: oil rose in Preheater"
        assert res["t_cp_sup"] >= res["t_sat"] - 1e-4, f"{tag}: t_cp_sup < t_sat"
        if res["m_cp_actual"] > 0.01:
            assert res["delta_t_pinch"] >= -1e-4, f"{tag}: negative pinch {res['delta_t_pinch']}"
        if not res["condInfeasible"]:
            if res["q_cond"] > 1000.0:
                assert res["t_cp_liq_in"] > res["tCool"], (
                    f"{tag}: 2nd law violation t_liq={res['t_cp_liq_in']} <= tCool={res['tCool']}"
                )
            else:
                assert res["t_cp_liq_in"] >= res["tCool"], (
                    f"{tag}: 2nd law violation t_liq={res['t_cp_liq_in']} < tCool={res['tCool']}"
                )
        carnot_cap = (res["q_orc_total"] / 1000.0) * (res["eta_carnot"] * 0.85) + 0.05
        assert res["w_turb_kw"] <= carnot_cap, f"{tag}: w_turb={res['w_turb_kw']} > carnot_cap={carnot_cap}"
        if res["q_cond"] <= 1000.0:
            assert res["w_cond_parasitic_kw"] == 0.0, f"{tag}: fan/pump active at zero condenser duty"
        if res["bypass_ratio"] == 1.0:
            assert res["plant_eff"] == 0.0, f"{tag}: plant_eff={res['plant_eff']} at 100% bypass"
            assert res["q_orc_total"] == 0.0, f"{tag}: q_orc_total nonzero at 100% bypass"
            assert res["w_turb_kw"] == 0.0, f"{tag}: w_turb_kw nonzero at 100% bypass"
            assert res["rates"]["oil_sh_in"] == 0.0, f"{tag}: oil_sh_in rate nonzero at 100% bypass"
        if res["bypass_ratio"] == 0.0:
            assert res["rates"]["bypass"] == 0.0, f"{tag}: bypass rate nonzero at 0% bypass"

        assert res["t3d_ok"], f"{tag}: missing 3D telemetry objects or SH/PH oil cascade fields"
        assert res["t3d_bypass_line"] == pytest.approx(res["t_oil_sup"], abs=1e-4), (
            f"{tag}: bypass line temp must match t_oil_sup"
        )
        assert res["t3d_boilers_len"] == res["n_boilers"], f"{tag}: 3D boiler count mismatch"
        assert res["t3d_wt"] == pytest.approx(res["w_turb_kw"], abs=0.2), f"{tag}: 3D turbine parity mismatch"
        assert res["t3d_qc"] == pytest.approx(res["q_cond"] / 1000.0, abs=0.5), f"{tag}: 3D condenser parity mismatch"
        for k in LINE_KEYS_13:
            v = res["lines"].get(k)
            assert isinstance(v, (int, float)) and abs(v) < 2000.0, f"{tag}: invalid lines[{k}]={v}"
        for k in LINE_BAR_KEYS_10:
            v = res["lines_bar"].get(k)
            assert isinstance(v, (int, float)) and 0.0 <= v < 200.0, f"{tag}: invalid lines_bar[{k}]={v}"
        for k, rate in res["rates"].items():
            assert 0.0 <= rate <= 3.0, f"{tag}: invalid flowRate[{k}]={rate}"


def test_2d_3d_transitions_state_sync_and_lifecycle():
    res = _run_both_scripts(
        """
        applyInitData({});
        // Start in 2D, switch to 3D
        window.switchViewMode('3d');
        const snap3D_1 = {
          scroll: scrollBox.style.display,
          svg: elems['schematic_svg'].style.display,
          cont3d: elems['container_3d'].style.display,
          zoom: elems['svg_zoom_controls'].style.display,
          btn2d: elems['btn_view_2d'].classList.contains('active'),
          btn3d: elems['btn_view_3d'].classList.contains('active'),
        };

        // Edit plant state from 3D controls & sliders
        window.change3DBoilerCount(1);
        window.set3DCondenserType('water');
        window.setAccLook('aframe');
        onParamInput('bypass_ratio', '40', 'slider', true);
        onParamInput('m_oil', '42', 'num', false);
        const mid = {
          n_boilers: state.n_boilers,
          cond: state.condenser_type,
          bypass: state.bypass_ratio,
          m_oil: state.m_oil,
          t3d_n: window.latestCalcResult.n_boilers,
          t3d_cond: window.latestCalcResult.condenser.type,
          has_change: Boolean(window.latestPlantChange && Array.isArray(window.latestPlantChange.items)),
        };

        // Verify dead RAF loop does NOT spin when Three.js is absent
        const activeWhenNoThree = is3DActive;

        // Verify hoveredObject & selected3DObject clear on 3D->2D switch (no stuck HUD)
        hoveredObject = { userData: { type: 'turbine' }, material: { emissive: { setHex() {} } } };
        elems['hud_3d_card'].style.display = 'block';
        window.switchViewMode('2d');
        const snap2D = {
          scroll: scrollBox.style.display,
          svg: elems['schematic_svg'].style.display,
          cont3d: elems['container_3d'].style.display,
          zoom: elems['svg_zoom_controls'].style.display,
          hud3d: elems['hud_3d_card'].style.display,
          hoveredCleared: hoveredObject === null,
          btn2d: elems['btn_view_2d'].classList.contains('active'),
          btn3d: elems['btn_view_3d'].classList.contains('active'),
          is3DActive,
          n_boilers: state.n_boilers,
          cond: state.condenser_type,
        };

        // Switch back to 3D again
        window.switchViewMode('3d');
        const snap3D_2 = {
          scroll: scrollBox.style.display,
          cont3d: elems['container_3d'].style.display,
          btn3d: elems['btn_view_3d'].classList.contains('active'),
        };

        console.log(JSON.stringify({ snap3D_1, mid, snap2D, activeWhenNoThree, snap3D_2 }));
        """
    )

    assert res["snap3D_1"]["scroll"] == "none"
    assert res["snap3D_1"]["svg"] == "none"
    assert res["snap3D_1"]["cont3d"] == "block"
    assert res["snap3D_1"]["zoom"] == "none"
    assert not res["snap3D_1"]["btn2d"] and res["snap3D_1"]["btn3d"]

    assert res["mid"]["n_boilers"] == 3 and res["mid"]["t3d_n"] == 3
    assert res["mid"]["cond"] == "water" and res["mid"]["t3d_cond"] == "water"
    assert res["mid"]["bypass"] == pytest.approx(0.4)
    assert res["mid"]["m_oil"] == pytest.approx(42.0)
    assert res["mid"]["has_change"]

    assert res["snap2D"]["scroll"] == ""
    assert res["snap2D"]["svg"] == "block"
    assert res["snap2D"]["cont3d"] == "none"
    assert res["snap2D"]["zoom"] == "inline-flex"
    assert res["snap2D"]["hud3d"] == "none"
    assert res["snap2D"]["hoveredCleared"]
    assert res["snap2D"]["btn2d"] and not res["snap2D"]["btn3d"]
    assert not res["snap2D"]["is3DActive"]
    assert res["snap2D"]["n_boilers"] == 3 and res["snap2D"]["cond"] == "water"

    assert not res["activeWhenNoThree"]
    assert res["snap3D_2"]["scroll"] == "none" and res["snap3D_2"]["cont3d"] == "block" and res["snap3D_2"]["btn3d"]


def test_cyclopentane_exchangers_advanced_menu_and_recalc():
    res = _run_both_scripts(
        """
        applyInitData({});
        selectEquipment('preheater');
        const phClosed = elems['insp_controls'].innerHTML;

        advancedOpen.preheater = true;
        selectEquipment('preheater');
        const phOpen = elems['insp_controls'].innerHTML;

        const qBefore = window.latestCalcResult.turbine.W_el_kW;
        onParamInput('ph_shell_fouling', '0.0007', 'num', false);
        const qAfter = window.latestCalcResult.turbine.W_el_kW;

        selectEquipment('superheater');
        const shClosed = elems['insp_controls'].innerHTML;

        advancedOpen.superheater = true;
        selectEquipment('superheater');
        const shOpen = elems['insp_controls'].innerHTML;

        const snapHasAdv = 'advancedOpen' in liveSnapshot();
        console.log(JSON.stringify({ phClosed, phOpen, shClosed, shOpen, qBefore, qAfter, snapHasAdv }));
        """
    )

    # Preheater: closed by default, core controls BEFORE <details>, advanced INSIDE <details>
    ph = res["phClosed"]
    assert '<details class="insp-advanced" id="adv_preheater"' in ph
    det_idx = ph.index("<details")
    assert " open " not in ph[det_idx : det_idx + 120]
    for core_key in ("num_P_evap_bar", "num_m_cp", "num_UA_ph"):
        assert ph.index(core_key) < det_idx, f"{core_key} should be outside Advanced"
    for adv_key in ("num_st_kettle_dome_ratio", "num_st_baffle_cut", "num_ph_shell_fouling", "num_glide_c"):
        assert ph.index(adv_key) > det_idx, f"{adv_key} should be inside Advanced"
    assert " open " in res["phOpen"][res["phOpen"].index("<details") : res["phOpen"].index("<details") + 140]

    # Superheater: closed by default, UA_sh BEFORE <details>, TEMA/pressure/fouling INSIDE <details>
    sh = res["shClosed"]
    assert '<details class="insp-advanced" id="adv_superheater"' in sh
    sh_det = sh.index("<details")
    assert " open " not in sh[sh_det : sh_det + 120]
    assert sh.index("num_UA_sh") < sh_det
    for adv_key in ("num_sh_shell_p_des", "num_sh_tube_p_des", "num_sh_shell_fouling"):
        assert sh.index(adv_key) > sh_det, f"{adv_key} should be inside Advanced"
    assert " open " in res["shOpen"][res["shOpen"].index("<details") : res["shOpen"].index("<details") + 140]

    # Advanced menu open state must NOT pollute liveSnapshot(), and fouling edits must recalculate
    assert not res["snapHasAdv"]
    assert res["qAfter"] != res["qBefore"]


def test_all_equipment_panels_basic_vs_advanced_grouping():
    res = _run_both_scripts(
        """
        applyInitData({});
        const panels = {};
        ['boiler_1', 'pipe_supply', 'superheater', 'preheater', 'condenser', 'cp_pump', 'turbine', 'pump'].forEach(eq => {
          selectEquipment(eq);
          panels[eq] = elems['insp_controls'].innerHTML;
        });

        // Auto-open checks: Custom DN on pipe_supply, Custom Oil on pump
        state.pipes.supply.dn = 'Custom';
        selectEquipment('pipe_supply');
        const pipeCustom = elems['insp_controls'].innerHTML;
        state.pipes.supply.dn = 'DN150';

        state.oil_fluid_sel = 'Custom Oil';
        selectEquipment('pump');
        const pumpCustom = elems['insp_controls'].innerHTML;
        state.oil_fluid_sel = 'Therminol 66';

        // Editing values inside Advanced must still recalculate live
        const w0 = window.latestCalcResult.turbine.W_el_kW;
        onParamInput('turb_eta_gen', '90', 'num', true);
        const wAfterGen = window.latestCalcResult.turbine.W_el_kW;

        onParamInput('flue_gas_cp', '1300', 'num', false);
        const qAfterFlueCp = window.latestCalcResult.boilers[0].Q_kW;

        const dp0 = window.latestCalcResult.pump_oil.dp_bar;
        onParamInput('fit_dp_bar', '1.0', 'num', false);
        const dpAfterFit = window.latestCalcResult.pump_oil.dp_bar;

        const snapHasAdv = 'advancedOpen' in liveSnapshot();
        console.log(JSON.stringify({ panels, pipeCustom, pumpCustom, w0, wAfterGen, qAfterFlueCp, dp0, dpAfterFit, snapHasAdv }));
        """
    )

    specs = {
        "boiler_1": (
            "adv_boiler",
            ("num_b1_T_flue_in", "num_b1_m_flue", "num_b1_UA", "num_b1_split"),
            ("num_flue_gas_cp", "num_flue_gas_rho", "setWhruSolverMethod"),
        ),
        "pipe_supply": (
            "adv_pipe",
            ("num_pipe_supply_length_m", "onPipeDnSelect"),
            ("num_pipe_supply_di_mm", "num_pipe_supply_roughness_mm"),
        ),
        "superheater": (
            "adv_superheater",
            ("num_UA_sh",),
            ("num_sh_shell_p_des", "num_sh_tube_p_des", "num_sh_shell_fouling"),
        ),
        "preheater": (
            "adv_preheater",
            ("num_P_evap_bar", "num_m_cp", "num_UA_ph"),
            ("num_st_kettle_dome_ratio", "num_st_baffle_cut", "num_ph_shell_fouling"),
        ),
        "condenser": ("adv_condenser", ("num_T_air_in", "num_P_cond_bar"), ("num_acc_fan_eff", "chk_multizone")),
        "cp_pump": ("adv_cp_pump", ("num_m_cp",), ("num_z_hw", "num_feed_pump_eff")),
        "turbine": ("adv_turbine", ("setOrcFluid", "num_turb_eta_is"), ("num_turb_eta_gen",)),
        "pump": (
            "adv_pump",
            ("setThermalOil", "num_m_oil", "num_pump_eff"),
            ("num_static_elevation_m", "num_hx_dp_bar", "num_fit_dp_bar", "num_pump_motor_kw"),
        ),
    }
    for eq, (adv_id, basic_keys, adv_keys) in specs.items():
        html = res["panels"][eq]
        marker = f'<details class="insp-advanced" id="{adv_id}"'
        assert marker in html, f"{eq}: missing {marker}"
        idx = html.index(marker)
        assert " open " not in html[idx : idx + len(marker) + 20], f"{eq}: should be closed by default"
        for k in basic_keys:
            assert html.index(k) < idx, f"{eq}: basic control {k} must be before Advanced"
        for k in adv_keys:
            assert html.index(k) > idx, f"{eq}: advanced control {k} must be inside Advanced"

    assert (
        " open " in res["pipeCustom"][res["pipeCustom"].index("<details") : res["pipeCustom"].index("<details") + 120]
    )
    assert (
        " open " in res["pumpCustom"][res["pumpCustom"].index("<details") : res["pumpCustom"].index("<details") + 120]
    )
    assert not res["snapHasAdv"]
    assert res["wAfterGen"] < res["w0"]
    assert res["dpAfterFit"] > res["dp0"]
    assert res["qAfterFlueCp"] > 0.0


def test_sticky_results_view_switcher_and_stable_app_web_slots():
    from pathlib import Path

    html = get_orc_schematic_html(live_link=True)
    # 1. Sticky top dock wraps KPI cards, power strip, and 2D/3D switcher
    assert ".live-sticky-top {" in html
    assert "position: sticky;" in html
    sticky_start = html.index('<div class="live-sticky-top">')
    modal_start = html.index('<div id="kpi_modal"')
    sticky_block = html[sticky_start:modal_start]
    for marker in (
        'class="kpi-bar"',
        'class="power-balance-bar"',
        'class="mode-bar"',
        'id="btn_view_2d"',
        'id="btn_view_3d"',
    ):
        assert marker in sticky_block, f"Missing {marker} inside .live-sticky-top"
    assert 'class="mode-bar"' not in html[modal_start:]

    # 2. showInspector scrolls only inside the iframe and accounts for sticky dock
    show_insp = html[html.index("function showInspector()") : html.index("const _svgEl")]
    assert "window.scrollBy(" in show_insp
    assert ".live-sticky-top" in show_insp
    assert "scrollIntoView" not in show_insp
    assert 'aria-pressed="true"' in html and 'id="btn_view_2d"' in html

    # 3. app_web keeps stable st.empty() slots above orc_live_link.render_live
    app_src = Path("app_web.py").read_text(encoding="utf-8")
    tab_orc_block = app_src[app_src.index("with tab_orc:") : app_src.index("orc_live_link.render_live(")]
    assert "_orc_sync_slot = st.empty()" in tab_orc_block
    assert "_orc_unlinked_slot = st.empty()" in tab_orc_block
    assert "_orc_unlinked_slot.empty()" in tab_orc_block


def test_tiny_ua_boilers_does_not_jump_to_default_35():
    res = _run_both_scripts(
        """
        applyInitData({ n_boilers: 2, UA_boilers: 0.004, UA_sh: -5, UA_ph: 0 });
        const tinyUa = state.boilers[0].UA;
        const badSh = state.UA_sh;
        const badPh = state.UA_ph;
        applyInitData({ n_boilers: 2, UA_boilers: 0.0 });
        const zeroUa = state.boilers[0].UA;
        applyInitData({ n_boilers: 2, UA_boilers: -10 });
        const negUa = state.boilers[0].UA;
        applyInitData({ n_boilers: 2 });
        const omittedUa = state.boilers[0].UA;
        applyInitData({ n_boilers: 2, UA_boilers: 10.0 });
        const normalUa = state.boilers[0].UA;
        console.log(JSON.stringify({ tinyUa, badSh, badPh, zeroUa, negUa, omittedUa, normalUa }));
        """
    )
    assert res["tinyUa"] == pytest.approx(0.01)
    assert res["badSh"] == pytest.approx(15.0)
    assert res["badPh"] == pytest.approx(45.0)
    assert res["zeroUa"] == pytest.approx(35.0)
    assert res["negUa"] == pytest.approx(35.0)
    assert res["omittedUa"] == pytest.approx(35.0)
    assert res["normalUa"] == pytest.approx(5.0)
