"""Canlı tesis hesabının tek döngüde dengeye geldiğini, sayfanın kendi JavaScript'ini çalıştırarak doğrular."""

import json
import re
import shutil
import subprocess

import pytest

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


def solve(*cases):
    scripts = re.findall(r"<script>(.*?)</script>", get_orc_schematic_html(), re.S)
    page = next(s for s in scripts if "function solvePlant" in s)
    code = HARNESS + page + RUNNER.replace("CASES", json.dumps([{"init": {}, **c} for c in cases]))
    done = subprocess.run([NODE, "-"], input=code, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout)


def energy_gap_kw(r):
    loss = r["m_active"] * r["oil_op"]["cp"] * r["delta_t_loss_final"]
    return (r["q_boiler"] - loss - r["q_orc_total"]) / 1000 + r["w_pump_kw"]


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
