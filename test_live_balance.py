"""Canlı tesis hesabının tek döngüde dengeye geldiğini, sayfanın kendi JavaScript'ini çalıştırarak doğrular."""

import json
import re
import shutil
import subprocess

import CoolProp.CoolProp as CP
import pytest

from fluids_db import OIL_LABELS, get_fluid_data, materialize_fluid_data
from orc_3d_plant_component import get_orc_3d_plant_js
from orc_schematic_component import get_orc_schematic_html

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node bulunamadı")

# Sayfadaki öğelerin yerine geçen, her özelliği ve çağrıyı kabul eden sahte DOM
HARNESS = """
const fake = () => new Proxy(function () {}, {
  get: (t, k) => k === Symbol.toPrimitive ? () => '' : k === Symbol.iterator ? function* () {}
    : k === 'length' ? 0 : k in t ? t[k] : (t[k] = fake()),
  set: (t, k, v) => { t[k] = v; return true; },
  apply: () => fake()
});
const el = fake();
const document = { getElementById: () => el, querySelectorAll: () => [], querySelector: () => null,
                   activeElement: null, addEventListener() {}, createElement: fake, body: fake() };
const window = { addEventListener() {}, parent: { postMessage() {} } };
"""
RUNNER = """
selectEquipment = () => {};
const run = CASES.map(({ init, set, split }) => {
  applyInitData(init);
  Object.entries(set || {}).forEach(([k, v]) => {
    if (k.startsWith('b_')) state.boilers.forEach(b => { b[k.slice(2)] = v; }); else state[k] = v;
  });
  if (split) setBoilerSplit(0, split);
  const r = solvePlant(state, solveDesignPoint());
  recalculate();
  return { ...r, splits: state.boilers.slice(0, state.n_boilers).map(b => b.split) };
});
console.log(JSON.stringify(run));
"""


def run_page(runner):
    scripts = re.findall(r"<script>(.*?)</script>", get_orc_schematic_html(), re.S)
    page = next(s for s in scripts if "function solvePlant" in s)
    done = subprocess.run([NODE, "-"], input=HARNESS + page + runner, capture_output=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout)


def solve(*cases):
    return run_page(RUNNER.replace("CASES", json.dumps([{"init": {}, **c} for c in cases])))


def energy_gap_kw(r):
    return (r["q_boiler"] - r["q_pipe_loss"] - r["q_orc_total"]) / 1000


def test_design_point_keeps_the_given_pressures():
    uneven = [{"m_flue": 18.0, "T_flue_in": 480.0, "UA": 35.0, "split": x} for x in (0.9, 0.1, 0.0, 0.0, 0.0)]
    inits = [{"n_boilers": n} for n in (1, 2, 3, 5)] + [{"live_state": {"boilers": {"v": uneven}}}]
    for r in solve(*({"init": init} for init in inits)):
        assert r["converged"]
        assert r["p_evap"] == pytest.approx(14.0, abs=0.01)
        assert r["p_cond_actual"] == pytest.approx(2.0, abs=0.01)


def test_one_change_moves_the_whole_plant():
    base, more_oil, hot_air, cool_gas = solve(
        {}, {"set": {"m_oil": 45.0}}, {"set": {"T_air_in": 40.0}}, {"set": {"b_T_flue_in": 380.0}}
    )
    # Yağ debisi: kazan ısısı -> buhar debisi -> buharlaşma basıncı -> türbin -> kondenser basıncı
    for key in ("q_boiler", "m_cp_actual", "p_evap", "p_cond_actual", "w_turb_kw", "w_pump_kw"):
        assert more_oil[key] > base[key] * 1.002, key
    # Sıcak hava yoğuşma basıncını yükseltir, türbin gücü düşer
    assert hot_air["p_cond_actual"] > base["p_cond_actual"] + 0.3
    assert hot_air["w_turb_kw"] < base["w_turb_kw"]
    # Soğuk baca gazında daha az buhar, daha düşük basınç
    assert cool_gas["p_evap"] < base["p_evap"] - 1.0


def test_balance_holds_over_the_input_range():
    cases = [
        {"set": {"m_oil": m, "b_T_flue_in": t, "bypass_ratio": b, "delta_T_pipe_loss": loss, "T_air_in": air}}
        for m in (10.0, 32.0, 80.0)
        for t in (250.0, 480.0, 650.0)
        for b in (0.0, 0.5, 1.0)
        for loss in (0.0, 40.0)
        for air in (5.0, 45.0)
    ]
    for case, r in zip(cases, solve(*cases), strict=True):
        assert r["converged"], case
        assert abs(energy_gap_kw(r)) <= 0.5, case
        assert r["t_oil_ret_mixed"] > 0, case


def test_boiler_shares_add_up_and_supply_cannot_gain_heat():
    split, manual = solve({"split": 0.7}, {"set": {"is_manual_t_sh_in": True, "T_oil_sh_in": 349.0, "m_oil": 60.0}})
    assert sum(split["splits"]) == pytest.approx(1.0)
    assert manual["t_oil_sh_in_final"] <= manual["t_oil_sup"]
    assert all(r["converged"] and abs(energy_gap_kw(r)) <= 0.5 for r in (split, manual))


def test_design_point_from_the_app_is_kept_after_edits():
    design = {"m_oil": 20.0, "UA_ph": 45.0, "UA_sh": 15.0}
    same, moved = solve({"init": design}, {"init": {**design, "m_oil": 30.0, "UA_ph": 90.0, "design": design}})
    assert same["p_evap"] == pytest.approx(14.0, abs=0.01)
    assert moved["p_evap"] != pytest.approx(14.0, abs=0.05)
    assert moved["q_boiler"] > same["q_boiler"]


def test_degenerate_inputs_still_give_finite_results():
    cases = [
        {"set": {"m_oil": 0.0}},
        {"set": {"m_cp": 0.0}},
        {"set": {"b_m_flue": 0.0}},
        {"set": {"P_evap_bar": 1.5, "P_cond_bar": 2.0, "orc_fluid_sel": "Toluene"}},
        {"init": {"T_flue_in": 90.0}},  # tasarım noktasında buhar üretilmiyor
        {"set": {"n_boilers": 5}},
    ]
    for case, r in zip(cases, solve(*cases), strict=True):
        numbers = [v for v in r.values() if not isinstance(v, (dict, list))]
        assert r["converged"], case
        assert None not in numbers, case  # JSON'da NaN ve sonsuz null olur
        assert r["w_turb_kw"] >= 0, case


def test_change_view_compares_with_the_state_before_the_edit():
    out = run_page("""
    const texts = [], summary = fake();
    document.getElementById = id => id === 'change_summary' ? summary : el;
    const net = () => window.latestPlantChange.items.find(c => c.id3d === 'node_turbine');
    const step = f => { f(); recalculate(); texts.push([summary.textContent, net() ? [net().from, net().to] : null]); };
    const settle = () => { clearTimeout(changeView.timer); changeView.timer = null; renderChange(true); };
    selectEquipment = () => {};
    renderChange(true); texts.push([summary.textContent, null]);
    step(() => { state.m_oil = 35; });
    step(() => { state.m_oil = 40; });              // same drag: still compared with 32
    settle();
    step(() => {});                                 // nothing new: the comparison stays
    step(() => { state.T_air_in = 40; }); settle(); // next edit: compared with the plant at 40 kg/s
    setChangeReference('design'); texts.push([summary.textContent, [net().from, net().to]]);
    clearChange(); texts.push([summary.textContent, net() || null]);
    step(() => { state.st_baffle_cut = 35; }); settle();
    step(() => { state.m_oil = 35; }); step(() => { state.m_oil = 40; }); settle(); texts.push([summary.textContent, null]);
    setBoilerCount(3); settle(); texts.push([summary.textContent, null]);
    console.log(JSON.stringify(texts));
    """)
    first, drag, end, idle, air, design, cleared, no_effect, _, _, back, count = out
    assert first[0].startswith("Bir değeri değiştirin")
    assert "32 → 35 kg/s" in drag[0]
    assert "32 → 40 kg/s" in end[0]
    assert end[1][0] == drag[1][0]
    assert idle == end
    assert "30 → 40 °C" in air[0]
    assert air[1][0] == end[1][1]
    assert design[0].startswith("Tasarım noktasına göre")
    assert design[1] == [end[1][0], air[1][1]]
    assert cleared == [first[0], None]
    assert "sonuçlar değişmedi" in no_effect[0]
    assert back[0].startswith("Değer başlangıcına döndü")
    assert "Kazan sayısı 2 → 3" in count[0]


def test_typed_gas_density_does_not_change_the_heat():
    out = run_page("""
    selectEquipment = () => {};
    const q = () => solvePlant(state, solveDesignPoint()).q_boiler;
    applyInitData({});
    const base = q();
    onParamInput('flue_gas_rho', '0.9', 'num'); const rho = q();
    onParamInput('b1_T_flue_in', '520', 'num'); const hotter = [q(), state.flue_gas_rho];
    applyInitData({}); state.flue_gas_is_manual = false; state.flue_cp_auto = false; updateFlueGasPropertiesFromMix();
    onParamInput('b1_T_flue_in', '520', 'num'); const auto = q();
    onParamInput('flue_gas_cp', '1300', 'num');
    const sent = 'flue_gas_cp' in liveSnapshot();
    state.flue_gas_is_manual = false; state.flue_typed = true; state.flue_gas_cp = 1300; onParamInput('flue_gas_rho', '0.8', 'num');
    const typedInApp = state.flue_cp_auto;
    state.flue_typed = false; state.flue_gas_is_manual = true; state.flue_cp_auto = true;
    const autoSent = 'flue_gas_cp' in liveSnapshot(); state.flue_cp_auto = false;
    console.log(JSON.stringify({ base, rho, hotter, auto, cp: [q(), typedInApp], sent, autoSent }));
    """)
    assert out["rho"] == pytest.approx(out["base"], rel=1e-6)
    assert out["hotter"] == [pytest.approx(out["auto"], rel=1e-6), 0.9]
    assert out["cp"][0] > out["auto"] * 1.015
    assert out["cp"][1] is False  # konfigürasyonda girilen cp korunur
    assert out["sent"] and not out["autoSent"]


def test_flow_view_follows_mass_flow_and_isolates_one_fluid():
    out = run_page(
        get_orc_3d_plant_js()
        + """
    selectEquipment = () => {};
    const rates = m => { state.m_oil = m; recalculate(); return flowRate('oil_total', massFlows()); };
    const seen = [];
    window.focusFluid('vapour'); seen.push([...flowOff]);
    window.focusFluid('liquid'); seen.push([...flowOff]);
    window.focusFluid('liquid'); seen.push([...flowOff]);
    window.toggleFluid('oil'); seen.push([...flowOff]);
    window.focusFluid(null); seen.push([...flowOff]);
    console.log(JSON.stringify({ slow: rates(16), fast: rates(48), bypass: flowRate('bypass', massFlows()), seen,
                                 known: Object.keys(FLOW_LINES), given: Object.keys(window.latestCalcResult.lines) }));
    """
    )
    assert out["fast"] == pytest.approx(3 * out["slow"])
    assert out["bypass"] == 0
    assert out["seen"] == [["oil", "liquid", "coolant"], ["oil", "vapour", "coolant"], [], ["oil"], []]
    # Şemadaki ve 3D'deki her borunun adı, debisi ve sıcaklığı tanımlı olmalı
    assert sorted(out["known"]) == sorted(out["given"])
    html = get_orc_schematic_html()
    drawn = set(re.findall(r'data-line="(\w+)"', html)) | set(re.findall(r"""pipeMat\(['"](\w+)['"]\)""", html))
    assert drawn == set(out["known"])


def test_oil_properties_follow_the_temperature_of_each_section():
    base, cooler, bypass, typed, custom = solve(
        {},
        {"set": {"b_T_flue_in": 350.0}},
        {"set": {"bypass_ratio": 0.4, "delta_T_pipe_loss": 5.0}},
        {"set": {"oil_manual": ["oil_rho", "oil_mu"], "oil_rho": 900.0, "oil_mu": 0.001}},
        {"set": {"oil_fluid_sel": "Custom Oil", "oil_rho": 900.0, "oil_mu": 0.001}},
    )
    for r in (base, cooler, bypass, typed, custom):
        assert r["converged"]
        assert abs(energy_gap_kw(r)) < 0.7
        oil = r["oil"]
        assert oil["cold"]["t"] == pytest.approx(r["t_oil_ret_mixed"], abs=0.01)
        assert oil["bin"]["t"] == pytest.approx(oil["cold"]["t"], abs=0.01)
        assert oil["bin"]["t"] < oil["boiler"]["t"] < oil["hot"]["t"]
        # Pompa mil gücü pompa girişindeki yoğunlukla, elektrik gücü motor verimi (0.92) dahil
        assert r["w_pump_shaft_kw"] == pytest.approx(32.0 / oil["cold"]["rho"] * r["dp_bar"] * 100.0 / 0.75, rel=1e-3)
        assert r["w_pump_kw"] == pytest.approx(r["w_pump_shaft_kw"] / 0.92, rel=1e-3)
    # Eastman tablosu: dinamik f_evap sonrası pompa girişi ~230 °C => 850-870 kg/m³; sıcak yağ daha hafif ve akıcıdır
    assert 845 <= base["oil"]["cold"]["rho"] <= 875
    assert base["oil"]["hot"]["rho"] < base["oil"]["cold"]["rho"]
    assert base["oil"]["hot"]["mu"] < base["oil"]["cold"]["mu"]
    # Tasarım noktasında verilen kayıplar korunur; aynı debide soğuyan yağın direnci değişir
    assert base["max_dp"] == pytest.approx(0.35, rel=1e-3)
    assert base["dp_hx_bar"] == pytest.approx(0.35, rel=1e-3)
    assert cooler["max_dp"] != pytest.approx(0.35, rel=1e-4)
    # Listedeki yağın tablosu elle girilen değerle ezilemez; yalnızca özel yağ girilen değeri kullanır
    assert typed["oil"] == base["oil"]
    assert {custom["oil"][k]["rho"] for k in ("cold", "hot", "sh")} == {900.0}


def test_boiler_ua_from_the_app_is_shared_and_kept_apart_from_the_orc_exchangers():
    design = {"UA_boilers": 60.0, "n_boilers": 2, "U_value": 500.0, "Area": 120.0}
    runner = """
    const seen = [];
    const look = d => { applyInitData(d); seen.push([state.boilers.map(b => b.UA), state.UA_sh, state.UA_ph]); };
    const design = DESIGN, edited = b => ({ boilers: { v: Array(5).fill({ m_flue: 9.0, T_flue_in: 400.0, split: 0.5, ...b }) } });
    look(design);
    look({ ...design, n_boilers: 3, design });
    look({ ...design, live_state: edited({ UA: 50.0 }), design });
    look({ ...design, live_state: edited({}) });
    look({});
    console.log(JSON.stringify(seen));
    """.replace("DESIGN", json.dumps(design))
    shared, added, typed, new_design, nothing = run_page(runner)
    assert shared == [[30.0] * 5, 15.0, 45.0]
    assert added == shared  # eklenen kazan diğerlerini küçültmez
    assert typed[0] == [50.0] * 5
    assert new_design[0] == [30.0] * 5
    assert nothing == [[35.0] * 5, 15.0, 45.0]


def test_every_listed_oil_is_read_from_the_database():
    page = run_page(
        """
        const out = {};
        Object.keys(OIL_TABLES).forEach(name => {
          selectEquipment = () => {};
          setThermalOil(name);
          const r = solvePlant(state, solveDesignPoint());
          out[name] = { props: oilProps(250.0), manual: state.oil_manual, q: r.q_boiler };
        });
        console.log(JSON.stringify(out));
        """
    )
    assert page.keys() == OIL_LABELS.keys()
    for name, label in OIL_LABELS.items():
        data = materialize_fluid_data(get_fluid_data(label), 250.0)
        live = page[name]
        assert live["manual"] == [] and live["q"] > 0, name
        for short, key in (("rho", "density"), ("cp", "cp"), ("k", "k_cond"), ("mu", "mu")):
            assert live["props"][short] == pytest.approx(data[key], rel=0.02), (name, key)


def test_fitting_loss_and_cold_start():
    base, fitted, cold = run_page(
        """
        selectEquipment = () => {};
        const solved = () => solvePlant(state, solveDesignPoint());
        const base = solved();
        const cold = coldStart(state, base);
        state.fit_dp_bar = 1.0;
        state.pump_motor_kw = 5.0;
        const fitted = solved();
        const full = { ...fitted, cold: coldStart(state, fitted), sum: oilSections(fitted).reduce((a, x) => a + x.dp_bar, 0) };
        console.log(JSON.stringify([base, full, cold]));
        """
    )
    assert base["dp_fit_bar"] == 0
    assert fitted["dp_fit_bar"] == pytest.approx(1.0, rel=0.02)
    assert fitted["sum"] == pytest.approx(fitted["dp_bar"], abs=1e-6)
    assert fitted["w_pump_kw"] == pytest.approx(base["w_pump_kw"] * fitted["dp_bar"] / base["dp_bar"], rel=0.01)
    # Soğuk yağ daha koyudur: kayıp ve güç sıcaklık düştükçe artar, sıcakta çalışma noktasına yaklaşır
    assert [x["dp_bar"] for x in cold] == sorted((x["dp_bar"] for x in cold), reverse=True)
    assert cold[-1]["dp_bar"] > base["dp_bar"]
    assert cold[0]["cSt"] == pytest.approx(materialize_oil_cst("Therminol 66", 20.0), rel=0.01)
    assert not any(x["overload"] for x in cold) and fitted["cold"][0]["overload"]


def test_kettle_dome_ratio_sets_the_vapour_velocity_and_not_the_balance():
    small, big, tight = run_page(
        """
        selectEquipment = () => {};
        const at = (ratio, mm) => {
          Object.assign(state, { st_kettle_dome_ratio: ratio, st_bundle_mm: mm });
          const d = solvePlant(state, solveDesignPoint());
          return { ...kettleDome(state, d), p: d.p_evap, m: d.m_cp_actual, w: netPowerKw(d) };
        };
        console.log(JSON.stringify([at(1.4, 700), at(2.0, 700), at(1.2, 200)]));
        """
    )
    rho_v = CP.PropsSI("D", "P", small["p"] * 1e5, "Q", 1, "Cyclopentane")
    rho_l = CP.PropsSI("D", "P", small["p"] * 1e5, "Q", 0, "Cyclopentane")
    assert small["rho_v"] == pytest.approx(rho_v, rel=0.02)
    assert small["v_max"] == pytest.approx(0.2 * ((rho_l - rho_v) / rho_v) ** 0.5, rel=0.02)
    # Sıvı yüzeyi: gövde dairesinin, demet üst hizasındaki kirişi x 6 m
    assert small["v"] == pytest.approx(small["m"] / (rho_v * 2 * (0.7 * 0.28) ** 0.5 * 6), rel=0.02)
    assert big["v"] < small["v"] and big["shell_mm"] == 1400
    assert small["ok"] and big["ok"] and not tight["ok"]
    assert small["w"] == big["w"] == tight["w"]


def test_fouling_lowers_the_power_and_design_fouling_keeps_it():
    r = run_page(
        """
        selectEquipment = () => {};
        const power = (set) => {
          const s = { ...state, ...set };
          return netPowerKw(solvePlant(s, solveDesignPoint()));
        };
        const steam = (set) => solvePlant({ ...state, ...set }, solveDesignPoint()).t_cp_sup;
        console.log(JSON.stringify({
          steam: [steam({}), steam({ sh_shell_fouling: 0.0008 })],
          base: power({}), sh: power({ sh_shell_fouling: 0.0008 }), ph: power({ ph_shell_fouling: 0.0008 }),
          ph_mid: power({ ph_shell_fouling: 0.0004 }), clean: power({ ua_basis: 'clean' }),
          cleaned: power({ ua_basis: 'clean', sh_shell_fouling: 0, sh_tube_fouling: 0, ph_shell_fouling: 0, ph_tube_fouling: 0 }),
          ua: power({ ph_shell_fouling: 0.0008, ph_U_design: 0 }), share: foulingExtra({ ...state, ph_shell_fouling: 0.0008 }, 'ph')
        }));
        """
    )
    assert r["share"] == pytest.approx(350 * 0.0006)
    assert r["ph"] < r["ph_mid"] < r["base"] and r["clean"] < r["base"]
    # Kirli kızdırıcı buharı daha az kızdırır; ısı evaporatöre kaldığı için güç biraz artabilir
    assert r["steam"][1] < r["steam"][0] - 1 and r["sh"] == pytest.approx(r["base"], rel=0.02)
    # Başlangıç kirliliği UA'nın içindeyken ve temiz eşanjör temizken sonuç girilen UA'nın sonucudur
    assert r["cleaned"] == pytest.approx(r["base"], rel=1e-4) and r["ua"] == pytest.approx(r["base"], rel=1e-4)


def test_oil_at_the_boiler_tube_wall():
    r = run_page(
        """
        const at = (set) => { const d = solvePlant({ ...state, ...set }, solveDesignPoint()); return [d.boiler_t_oil_out[0], d.boiler_t_film[0]]; };
        console.log(JSON.stringify({ base: at({}), low: at({ m_oil: 14 }), gas: state.boilers[0].T_flue_in,
                                     limit: THERMAL_OILS['Therminol 66'].t_film_max }));
        """
    )
    # Tasarımda direncin %10'u yağ filminde; debi düşünce film kalınlaşır, yüzey daha çok ısınır
    assert r["base"][1] - r["base"][0] == pytest.approx(0.1 * (r["gas"] - r["base"][0]), rel=0.05)
    assert r["low"][1] - r["low"][0] > r["base"][1] - r["base"][0]
    assert r["base"][1] < r["limit"] == 375 < r["low"][1]


def materialize_oil_cst(oil, temp_c):
    data = materialize_fluid_data(get_fluid_data(oil), temp_c)
    return data["mu"] / data["density"] * 1e6


def test_listed_oil_fields_are_read_only_and_custom_oil_starts_from_them():
    listed, custom, shown, start, restored = run_page(
        """
        const listed = oilField('cp', 'Cp', 1500, 3000, 10, 'J/kgK');
        const shown = shownOil();
        selectEquipment = () => {};
        setThermalOil('Custom Oil');
        const start = { rho: state.oil_rho, cp: state.oil_cp, mu: state.oil_mu, k: state.oil_k };
        const custom = oilField('cp', 'Cp', 1500, 3000, 10, 'J/kgK');
        applyValues({ live_state: { oil_fluid_sel: { v: 'Therminol 66' }, oil_manual: { v: ['oil_cp'] }, oil_cp: { v: 9000 } } });
        console.log(JSON.stringify([listed, custom, shown, start, [state.oil_manual, oilProps(250.0).cp]]));
        """
    )
    assert "readonly" in listed and "oninput" not in listed
    assert "readonly" not in custom and "onParamInput('oil_cp'" in custom
    assert start == shown
    assert restored[0] == [] and restored[1] < 3000


def test_clicked_oil_line_shows_the_live_oil_in_it():
    before, after, tables = run_page(
        """
        const all = () => Object.fromEntries(Object.entries(PIPE_OILS).map(([eq, xs]) => [eq, xs.map(([l, , side]) => lineOil(l, side))]));
        recalculate();
        const before = all();
        const tables = Object.keys(PIPE_OILS).map(oilLineTable);
        state.bypass_ratio = 0.3;
        recalculate();
        console.log(JSON.stringify([before, all(), tables]));
        """
    )
    for streams in (before, after):
        for oils in streams.values():
            for o in oils:
                table = materialize_fluid_data(get_fluid_data("Therminol 66"), o["t"])
                assert [o["rho"], o["cp"]] == pytest.approx([table["density"], table["cp"]], rel=0.01)
    assert after["pipe_supply"][0]["t"] != pytest.approx(before["pipe_supply"][0]["t"], abs=0.1)
    # Debi vanada ayrılır; basınç pompa çıkışından girişine doğru düşer
    assert after["pipe_bypass"][0]["m"] == pytest.approx(0.3 * 32)
    assert after["pipe_supply"][1]["m"] == pytest.approx(0.7 * 32)
    path = [("pipe_boiler_inlet", 0), ("pipe_supply", 0), ("pipe_supply", 1), ("pipe_oil_mid", 0), ("pipe_return", 0)]
    bars = [before[eq][i]["bar"] for eq, i in path] + [before["pipe_return"][1]["bar"]]
    assert bars == sorted(bars, reverse=True)
    assert all("NaN" not in t and "undefined" not in t and "Özgül ısı" in t for t in tables)


def test_display_units_change_the_screen_not_the_plant():
    out = run_page("""
    selectEquipment = () => {};
    applyInitData({});
    const plant = () => { const r = solvePlant(state, solveDesignPoint()); return [r.w_turb_kw, r.t_oil_sup, r.dp_bar]; };
    const before = plant(), saved = JSON.stringify(liveSnapshot());
    setUnit('t', '°F'); setUnit('p', 'psi'); setUnit('m', 't/h'); setUnit('m', 'yok');
    const same = JSON.stringify(plant()) === JSON.stringify(before) && JSON.stringify(liveSnapshot()) === saved;
    const text = [uT(100, 0), uDT(10, 0), uP(1, 2), uM(10, 1)];
    makeParamControl('m_oil', 'x', 10, 80, 1, 32, 'kg/s');
    makeParamControl('T_air_in', 'x', 10, 45, 1, 25, '°C');
    makeParamControl('st_pinch_min_target', 'x', 2, 30, 0.5, 5, 'Δ°C');
    makeParamControl('oil_rho', 'x', 700, 1100, 1, 900, 'kg/m³');
    onParamInput('m_oil', '144', 'num'); onParamInput('T_air_in', '86', 'slider');
    onParamInput('st_pinch_min_target', '18', 'num');
    onParamInput('b1_m_oil', '72', 'direct_flow');
    const typed = [state.m_oil, state.T_air_in, state.st_pinch_min_target, state.boilers[0].split];
    // Every slider step in every unit comes back as the round base value
    const drift = [];
    Object.entries({ t: ['°C', 180, 1], p: ['bar', 0.1, 0.05], m: ['kg/s', 4, 0.5] }).forEach(([kind, [base, min, step]]) =>
      Object.keys(UNIT_SETS[kind]).forEach(u => { units[kind] = u;
        for (let i = 0; i < 100; i++) { const v = min + i * step; if (Math.abs(fromShown(toShown(v, base), base) - v) > 1e-6) drift.push([u, v]); } }));
    console.log(JSON.stringify({ same, text, typed, drift }));
    """)
    assert out["same"]
    assert out["text"] == ["212 °F", "18 °F", "14.5 psi", "36.0 t/h"]
    assert out["typed"] == pytest.approx([40, 30, 10, 0.5])
    assert out["drift"] == []


def test_no_fixed_unit_text_left_in_live_values():
    """Ekrana yazılan sayılar birim yardımcılarından geçmeli; elle yazılmış birim seçimi izlemez."""
    for source in (get_orc_schematic_html(), get_orc_3d_plant_js()):
        assert re.findall(r"(?:\}|toFixed\(\d\) \+ ') ?(?:°C|kg/s|bar)\b", source) == []


def test_coolprop_saturation_tables_and_round_trip():
    """Browser JS T_sat, h_fg and P_sat match CoolProp saturation curves for all 6 ORC fluids."""
    fluids = [
        ("Cyclopentane", (1.5, 6.0, 14.0, 24.0)),
        ("n-Pentane", (1.5, 6.0, 14.0, 24.0)),
        ("Isopentane", (1.5, 6.0, 14.0, 24.0)),
        ("R245fa", (2.0, 6.0, 14.0, 24.0)),
        ("R1233zd(E)", (2.0, 6.0, 14.0, 24.0)),
        ("Toluene", (0.4, 2.0, 8.0, 18.0)),
    ]
    queries = [{"fluid": fl, "p": p} for fl, ps in fluids for p in ps]
    out = run_page(
        f"""
        const QS = {json.dumps(queries)};
        console.log(JSON.stringify(QS.map(q => {{
          const t = orcFluidTsat(q.p, q.fluid);
          const pBack = orcFluidPsat(t, q.fluid);
          const hfg = orcFluidHfg(t, q.fluid);
          return {{ ...q, t, pBack, hfg }};
        }})));
        """
    )
    for row in out:
        p_pa = row["p"] * 1e5
        t_cp = CP.PropsSI("T", "P", p_pa, "Q", 0, row["fluid"]) - 273.15
        hfg_cp = CP.PropsSI("H", "P", p_pa, "Q", 1, row["fluid"]) - CP.PropsSI("H", "P", p_pa, "Q", 0, row["fluid"])
        assert row["t"] == pytest.approx(t_cp, abs=0.25), row
        assert row["hfg"] == pytest.approx(hfg_cp, rel=0.01), row
        assert row["pBack"] == pytest.approx(row["p"], rel=1e-4), row

    # Direct Psat(T_cp) vs CoolProp, CpLiq vs CoolProp, and out-of-range Antoine/Watson fallback
    extra = run_page(
        f"""
        const tCp14 = {CP.PropsSI("T", "P", 14e5, "Q", 0, "Cyclopentane") - 273.15};
        const pDirect = orcFluidPsat(tCp14, 'Cyclopentane');
        const cpLiq = orcFluidCpLiq(tCp14, 55.0, 'Cyclopentane', 1900.0);
        const tFallback = orcFluidTsat(0.02, 'Cyclopentane');
        const hFallback = orcFluidHfg(230.0, 'Cyclopentane');
        console.log(JSON.stringify({{ pDirect, cpLiq, tFallback, hFallback }}));
        """
    )
    hl_14 = CP.PropsSI("H", "P", 14e5, "Q", 0, "Cyclopentane")
    t_sat_14 = CP.PropsSI("T", "P", 14e5, "Q", 0, "Cyclopentane") - 273.15
    hl_55 = CP.PropsSI("H", "T", 55.0 + 273.15, "Q", 0, "Cyclopentane")
    cp_liq_cp = (hl_14 - hl_55) / (t_sat_14 - 55.0)
    assert extra["pDirect"] == pytest.approx(14.0, rel=0.01)
    assert extra["cpLiq"] == pytest.approx(cp_liq_cp, rel=0.015)
    assert -25.0 < extra["tFallback"] < 20.0
    assert extra["hFallback"] > 50000.0


def test_f_evap_stays_fixed_off_design_and_hud_shows_oil_cascade():
    out = run_page(
        """
        const hud = fake();
        document.getElementById = id => id === 'insp_live_hud' ? hud : el;
        applyInitData({});
        const des = solveDesignPoint();
        const rDes = solvePlant(state, des);
        const sOff = { ...state, P_evap_bar: 22.0, m_oil: 48.0 };
        const rOff = solvePlant(sOff, des);
        state.selected_eq = 'superheater';
        recalculate();
        const shHud = hud.innerHTML;
        state.selected_eq = 'preheater';
        recalculate();
        const phHud = hud.innerHTML;
        state.bypass_ratio = 1.0;
        recalculate();
        const phHudFullBypass = hud.innerHTML;
        const qOrcFormula = kpiInfoData.q_orc.formula;
        console.log(JSON.stringify({
          fDes: des.f_evap, fBase: rDes.f_evap, fOff: rOff.f_evap,
          pinch: rDes.delta_t_pinch, shHud, phHud, phHudFullBypass, qOrcFormula
        }));
        """
    )
    assert 0.50 < out["fDes"] < 0.68
    assert out["fBase"] == pytest.approx(out["fDes"], abs=1e-6)
    assert out["fOff"] == pytest.approx(out["fDes"], abs=1e-6)
    assert "ΔT=" in out["shHud"]
    assert "Yağ Kademesi (SH→Evap→PH):" in out["phHud"]
    assert "Evap:" in out["phHud"] and "Ön Is.:" in out["phHud"]
    assert out["pinch"] > 50.0 and "Yüksek pinch" in out["phHud"]
    assert "Yüksek pinch" not in out["phHudFullBypass"]
    assert "Q_kazan" in out["qOrcFormula"] and "W_yağ_pompa,mil" not in out["qOrcFormula"]
    assert "Q_hat_kaybı" in out["qOrcFormula"]


def test_saturation_table_covers_090_pcrit_and_pump_hud_tank_label():
    fluids = ("Cyclopentane", "n-Pentane", "Isopentane", "R245fa", "R1233zd(E)", "Toluene")
    queries = [{"fluid": fl, "p": round(0.90 * CP.PropsSI("Pcrit", fl) / 1e5, 2)} for fl in fluids]
    out = run_page(
        f"""
        const QS = {json.dumps(queries)};
        const satRows = QS.map(q => ({{ ...q, t: orcFluidTsat(q.p, q.fluid), hfg: orcFluidHfg(orcFluidTsat(q.p, q.fluid), q.fluid) }}));
        const hud = fake();
        document.getElementById = id => id === 'insp_live_hud' ? hud : el;
        applyInitData({{}});
        state.P_oil_tank_bar = 3.5;
        state.selected_eq = 'pump';
        recalculate();
        console.log(JSON.stringify({{ satRows, pumpHud: hud.innerHTML }}));
        """
    )
    for row in out["satRows"]:
        p_pa = row["p"] * 1e5
        t_cp = CP.PropsSI("T", "P", p_pa, "Q", 0, row["fluid"]) - 273.15
        hfg_cp = CP.PropsSI("H", "P", p_pa, "Q", 1, row["fluid"]) - CP.PropsSI("H", "P", p_pa, "Q", 0, row["fluid"])
        assert row["t"] == pytest.approx(t_cp, abs=0.4), row
        assert row["hfg"] == pytest.approx(hfg_cp, rel=0.025), row
    assert "Tank 3.5 bar" in out["pumpHud"]
    assert "Tank 2 bar" not in out["pumpHud"]


def test_q_sh_mean_cpv_real_gas_texh_thermal_warning_and_mcp_slider():
    out = run_page(
        """
        const badge = fake(), hud = fake(), ctrl = fake();
        document.getElementById = id => id === 'badge_oil_temp' ? badge : id === 'insp_live_hud' ? hud : id === 'insp_controls' ? ctrl : el;
        document.querySelector = () => el;
        const cases = [
          { name: '8bar', init: { P_evap_bar: 8.0, P_cond_bar: 1.5 } },
          { name: '14bar', init: { P_evap_bar: 14.0, P_cond_bar: 2.0 } },
          { name: '22bar', init: { P_evap_bar: 22.0, P_cond_bar: 2.0 } },
          { name: '32bar', init: { P_evap_bar: 32.0, P_cond_bar: 2.0 } },
        ];
        const rows = cases.map(c => {
          applyInitData(c.init);
          const r = solvePlant(state, solveDesignPoint());
          recalculate();
          const eta_eff = r.dh_is > 0 ? Math.min(1.0, (r.w_turb_mech_kw * 1000.0) / (r.m_cp_actual * r.dh_is)) : r.turb_eta_is;
          const t_exh = orcTurbineTexh(state.orc_fluid_sel, r.p_evap, r.p_cond_actual, r.t_cp_sup, r.t_sat, r.t_c_sat, eta_eff, r.t_c_sat + 2.0);
          return { name: c.name, p_evap: r.p_evap, p_cond: r.p_cond_actual, m_cp: r.m_cp_actual, t_cp_sup: r.t_cp_sup, q_sh: r.q_sh / 1000.0, t_exh };
        });
        // Hot low-flow scenario exceeding Cyclopentane 280 C thermal limit
        applyInitData({ m_oil: 5.0, m_flue: 25.0, T_flue_in: 550.0, n_boilers: 2, UA_boilers: 15.0, UA_sh: 25.0 });
        state.selected_eq = 'superheater';
        recalculate();
        const warnBadge = badge.textContent;
        const shHudWarn = hud.innerHTML;
        selectEquipment('preheater');
        const phCtrl = ctrl.innerHTML;
        console.log(JSON.stringify({ rows, warnBadge, shHudWarn, phCtrl }));
        """
    )
    for row in out["rows"]:
        pe_pa, pc_pa = row["p_evap"] * 1e5, row["p_cond"] * 1e5
        hv = CP.PropsSI("H", "P", pe_pa, "Q", 1, "Cyclopentane")
        h_sup = CP.PropsSI("H", "P", pe_pa, "T", row["t_cp_sup"] + 273.15, "Cyclopentane")
        s_sup = CP.PropsSI("S", "P", pe_pa, "T", row["t_cp_sup"] + 273.15, "Cyclopentane")
        h_2s = CP.PropsSI("H", "P", pc_pa, "S", s_sup, "Cyclopentane")
        h_2 = h_sup - 0.85 * (h_sup - h_2s)
        q_sh_cp = row["m_cp"] * (h_sup - hv) / 1000.0
        t_exh_cp = CP.PropsSI("T", "P", pc_pa, "H", h_2, "Cyclopentane") - 273.15
        assert row["q_sh"] == pytest.approx(q_sh_cp, rel=0.015), row
        assert row["t_exh"] == pytest.approx(t_exh_cp, abs=2.0), row
    assert "termal sınır" in out["warnBadge"]
    assert "Termal sınır" in out["shHudWarn"]
    assert 'id="rng_m_cp"' in out["phCtrl"] and 'min="0.5"' in out["phCtrl"]


def test_recuperator_toggle_and_ormat_botas_preset():
    out = run_page(
        """
        document.querySelector = () => el;
        applyInitData({});
        const off = solvePlant(state, solveDesignPoint());
        state.enable_recuperator = true;
        const on = solvePlant(state, solveDesignPoint());
        applyPreset('ormat_botas');
        const orm = solvePlant(state, solveDesignPoint());
        recalculate();
        const t3dRec = window.latestCalcResult.recuperator;
        const ormSupplyPipe = { dn: state.pipes.supply.dn, di_mm: state.pipes.supply.di_mm };
        let exportedJson = null;
        const origCreateObj = URL.createObjectURL;
        URL.createObjectURL = (blob) => { exportedJson = blob; return 'blob:test'; };
        URL.revokeObjectURL = () => {};
        const origBlob = global.Blob;
        global.Blob = class { constructor(parts) { this.text = parts.join(''); } };
        const fakeA = { click() {}, style: {} };
        const origCreateEl = document.createElement;
        document.createElement = (tag) => tag === 'a' ? fakeA : origCreateEl(tag);
        document.body.appendChild = () => {};
        document.body.removeChild = () => {};
        window.exportSimulationJSON();
        URL.createObjectURL = origCreateObj;
        global.Blob = origBlob;
        document.createElement = origCreateEl;
        const exportedOrc = JSON.parse(exportedJson.text).plant_configuration.orc_power_cycle;
        console.log(JSON.stringify({
          off: { conv: off.converged, q_rec: off.q_recup / 1000.0, t_liq: off.t_cp_liq_in, t_pump: off.t_cp_pump_out, eff: netPowerKw(off) / (off.q_boiler / 1000.0) * 100.0 },
          on: { conv: on.converged, bal: on.balance_kw, q_rec: on.q_recup / 1000.0, t_liq: on.t_cp_liq_in, t_pump: on.t_cp_pump_out, t_exh: on.t_cp_exh, t_rec_exh: on.t_cp_recup_exh, t_sat: on.t_sat, eff: netPowerKw(on) / (on.q_boiler / 1000.0) * 100.0 },
          orm: { conv: orm.converged, bal: orm.balance_kw, p_evap: orm.p_evap, p_cond: orm.p_cond_actual, m_cp: orm.m_cp_actual, t_sup: orm.t_cp_sup, t_oil_in: orm.t_oil_sh_in_final, t_oil_out: orm.t_oil_ph_out, q_rec: orm.q_recup / 1000.0, q_orc: orm.q_orc_total / 1000.0, q_boiler: orm.q_boiler / 1000.0, w_net: netPowerKw(orm), eff: netPowerKw(orm) / (orm.q_boiler / 1000.0) * 100.0 },
          t3dRec,
          ormSupplyPipe,
          exportedOrc
        }));
        """
    )
    assert out["off"]["conv"] and out["off"]["q_rec"] == 0.0
    on = out["on"]
    assert on["conv"] and abs(on["bal"]) <= 0.5
    assert on["q_rec"] > 500.0
    assert on["t_pump"] < on["t_liq"] < on["t_sat"]
    assert on["t_rec_exh"] < on["t_exh"]
    assert on["eff"] > out["off"]["eff"] + 1.0

    orm = out["orm"]
    assert orm["conv"] and abs(orm["bal"]) <= 0.5
    assert orm["p_evap"] == pytest.approx(32.3, abs=0.2)
    assert orm["p_cond"] == pytest.approx(0.8, abs=0.05)
    assert orm["m_cp"] > 60.0
    assert orm["q_orc"] <= orm["q_boiler"] + 0.5
    assert orm["q_rec"] > 4000.0
    assert 290.0 <= orm["t_oil_in"] <= 330.0
    assert 100.0 <= orm["t_oil_out"] <= 160.0
    assert orm["w_net"] > 6000.0
    assert orm["eff"] > 17.0
    assert out["t3dRec"]["enabled"] is True
    assert out["t3dRec"]["Q_kW"] == pytest.approx(orm["q_rec"], abs=1.0)
    assert out["ormSupplyPipe"] == {"dn": "DN250", "di_mm": 254.5}
    assert out["exportedOrc"]["subcooling_k"] == pytest.approx(6.0, abs=1e-3)
    assert out["exportedOrc"]["recuperator"] == {"enabled": True, "effectiveness": 0.61}
    # High recup_eff must never drop hot exhaust below dew point + 1 K
    cap_out = run_page(
        """
        document.querySelector = () => el;
        applyInitData({ enable_recuperator: true, recup_eff: 0.90, P_evap_bar: 10.0, P_cond_bar: 2.0 });
        const r = solvePlant(state, solveDesignPoint());
        state.selected_eq = 'condenser';
        recalculate();
        const condT = window.latestCalcResult.pump_cp.T_liq_C;
        console.log(JSON.stringify({ conv: r.converged, tRecExh: r.t_cp_recup_exh, tCSat: r.t_c_sat, tPumpOut: r.t_cp_pump_out, tLiqIn: r.t_cp_liq_in, condT }));
        """
    )
    assert cap_out["conv"]
    assert cap_out["tRecExh"] >= cap_out["tCSat"] + 1.0 - 1e-3
    assert cap_out["condT"] == pytest.approx(cap_out["tPumpOut"], abs=1e-4)
    assert cap_out["tLiqIn"] > cap_out["tPumpOut"]


def test_cycle1_cpv_smooth_ormat_npsh_tcpin_and_velocity_label():
    out = run_page(
        """
        const hud = fake();
        const kpiQBoiler = fake();
        const kpiQOrc = fake();
        document.getElementById = id => id === 'insp_live_hud' ? hud : (id === 'kpi_q_boiler' ? kpiQBoiler : (id === 'kpi_q_orc' ? kpiQOrc : el));
        document.querySelector = () => el;
        applyInitData({});
        const cpTbl = ORC_TURB_TABLES.Cyclopentane;
        const hiIdx = cpTbl.pe.findIndex(p => p >= 30.0);
        const cpv0AtHi = cpTbl.cpv[hiIdx][0];
        const dtGrid = cpTbl.dt;
        applyPreset('ormat_botas');
        const orm = solvePlant(state, solveDesignPoint());
        recalculate();
        const stateTCpIn = state.T_cp_in;
        const qBDisp = Number(kpiQBoiler.textContent.replace(/[^0-9.]/g, ''));
        const qODisp = Number(kpiQOrc.textContent.replace(/[^0-9.]/g, ''));
        state.selected_eq = 'cp_pump';
        updateInspectorLiveHUD(orm);
        const cpPumpHud = hud.innerHTML;
        state.selected_eq = 'pump';
        updateInspectorLiveHUD(orm);
        const oilPumpHud = hud.innerHTML;
        state.m_oil = 15.0;
        state.pipes.supply.dn = 'DN150';
        state.pipes.supply.di_mm = 154.0;
        state.bypass_ratio = 0.0;
        const lowV = solvePlant(state, solveDesignPoint());
        state.selected_eq = 'pipe_supply';
        updateInspectorLiveHUD(lowV);
        const pipeHud = hud.innerHTML;
        console.log(JSON.stringify({
          cpv0AtHi, dtLen: dtGrid.length,
          stateTCpIn, tPumpOut: orm.t_cp_pump_out, tLiqIn: orm.t_cp_liq_in,
          qBDisp, qODisp, cpPumpHud, oilPumpHud, ormDpHx: orm.dp_hx_bar,
          vLow: lowV.res_supply.v, pipeHud
        }));
        """
    )
    assert out["dtLen"] >= 7
    assert 1.0 < out["cpv0AtHi"] < 5.0
    assert out["stateTCpIn"] == pytest.approx(out["tPumpOut"], abs=1e-4)
    assert out["stateTCpIn"] < out["tLiqIn"]
    assert out["qODisp"] <= out["qBDisp"]
    assert out["ormDpHx"] == pytest.approx(0.35, abs=0.05)
    assert "KAVİTASYON" not in out["cpPumpHud"]
    assert "KAVİTASYON" not in out["oilPumpHud"]
    assert 1.0 <= out["vLow"] < 1.2
    assert "Düşük / Çökelme" in out["pipeHud"]
    assert "Yüksek / Aşınma" not in out["pipeHud"]
