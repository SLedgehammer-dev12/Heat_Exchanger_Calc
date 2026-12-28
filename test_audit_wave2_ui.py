"""Targeted regression tests for Wave 2 UI, 2D/3D WebGL, SVG, and Desktop fixes."""

from pathlib import Path

import pytest


@pytest.mark.parametrize("passes", [12, 16])
def test_tubesheet_svg_supports_more_than_8_passes_and_batches_paths(passes):
    from tubesheet_component import generate_tubesheet_svg

    svg = generate_tubesheet_svg(
        D_shell_mm=900.0,
        D_o_mm=19.05,
        D_i_mm=16.55,
        pitch_mm=25.0,
        layout_angle="90",
        N_tubes=200,
        tube_passes=passes,
    )
    assert svg.startswith("<svg") and svg.endswith("</svg>")
    assert "<path " in svg
    # Every pass up to `passes` must appear in the legend (no [:8] truncation)
    for p_no in range(1, passes + 1):
        assert f"{p_no}. geçiş:" in svg
    assert "<circle" in svg  # shell/OTL rings and legend/centroid badges


def test_exchanger_3d_four_pass_rear_partition_nozzle_z_and_lifecycle():
    from exchanger_3d_component import get_exchanger_3d_html

    html = get_exchanger_3d_html(
        {
            "D_shell_mm": 600.0,
            "D_o_mm": 19.05,
            "D_i_mm": 16.55,
            "L_m": 4.0,
            "N_tubes": 120,
            "tube_passes": 4,
            "exchanger_type": "shell_and_tube",
        }
    )
    assert "function nozzle(key, mat, x, dir, base, z = 0)" in html
    assert "if (G.passes >= 4)" in html
    assert "nzOff" in html
    for marker in ("webglcontextlost", "webglcontextrestored", "visibilitychange", "pagehide", "requestRender"):
        assert marker in html


def test_orc_3d_plant_delta_time_material_clones_shadow_and_cleanup():
    from orc_3d_plant_component import get_orc_3d_plant_container_html, get_orc_3d_plant_js

    container = get_orc_3d_plant_container_html()
    js = get_orc_3d_plant_js()
    assert "window.selected3DObject=null" in container
    for mat_clone in ("bundleMat.clone()", "steelShellMat.clone()", "frpTowerMat.clone()", "valveMat.clone()"):
        assert mat_clone in js
    for marker in (
        "lastFrameTs3D",
        "Math.min(0.05",
        "let _ringMat = null;",
        "renderer3D.shadowMap.autoUpdate = false",
        "webglcontextlost",
        "webglcontextrestored",
        "visibilitychange",
        "pagehide",
    ):
        assert marker in js


def test_orc_schematic_xss_zoom_modal_escape_and_no_reload():
    from orc_schematic_component import get_orc_schematic_html

    src = Path("orc_schematic_component.py").read_text(encoding="utf-8")
    assert "importlib.reload" not in src
    html = get_orc_schematic_html()
    for marker in (
        "function escHtml(",
        "escHtml(state.orc_fluid_sel)",
        "escHtml(state.oil_fluid_sel)",
        "escHtml(pData.name)",
        "zoomSchematic(",
        "resetSchematicView(",
        "e.key === 'Escape'",
        "repeat(auto-fit, minmax(150px, 1fr))",
        "modalFadeIn",
        "transition-duration: 0.01ms",
    ):
        assert marker in html


def test_app_web_caching_thread_log_filter_finned_check_and_wcag():
    src = Path("app_web.py").read_text(encoding="utf-8")
    assert "importlib.reload" not in src
    for marker in (
        "@st.cache_data(ttl=3600, show_spinner=False)",
        "def _cached_tubesheet_svg(",
        "def _cached_exchanger_3d_html(",
        "threading.get_ident()",
        "record.thread == _tid",
        'exch_type_internal == "finned_tube"',
        'exch_type_internal != "finned_tube"',
        "st.spinner(",
        "flex-wrap: wrap;",
        "#c2410c",
        "#1d4ed8",
        "#047857",
        "#15803d",
    ):
        assert marker in src
    assert 'FLOW_MAP[flow_type].startswith("cross")' not in src


def test_app_desktop_encoding_tempfiles_density_darkmode_and_dedup():
    src = Path("app_desktop.py").read_text(encoding="utf-8")
    for bad in ("G?ncelleme", "s?r?m", "ba?lat", "bulunamad?", "color: #2c3e50;"):
        assert bad not in src
    assert "NamedTemporaryFile" in src
    assert "hot_fluid_obj.density" in src and "cold_fluid_obj.density" in src
    assert "self.filter_and_display_last_log(pychemengg_warning" not in src


def test_reviewer_must_and_should_fixes():
    from app_desktop import normalize_loaded_data
    from reporting import _excel_safe_value, export_calculation_csv, export_calculation_excel

    # Desktop get_fluid_data single-arg call + legacy u_mode normalization
    desk_src = Path("app_desktop.py").read_text(encoding="utf-8")
    assert 'materialize_fluid_data(get_fluid_data(snapshot.get("hot_selection", "")), t_hot_val)' in desk_src
    assert normalize_loaded_data({"u_mode": "Basit Mod"})["u_mode"] == "Basit Mod (Manuel U Değeri)"

    # Web reports use refined hx.hot_fluid / hx.cold_fluid
    web_src = Path("app_web.py").read_text(encoding="utf-8")
    assert "fluid_report_data(hot_fluid_sel, hot_data, hx.hot_fluid)" in web_src
    assert "fluid_report_data(cold_fluid_sel, cold_data, hx.cold_fluid)" in web_src

    # CSV formula injection & extended prefix list
    assert _excel_safe_value("\t=1+1").startswith("'")
    assert _excel_safe_value("\r+1").startswith("'")
    csv_text = export_calculation_csv(
        {
            "methods": {"M": "=CMD"},
            "fluids": {"hot": {"label": "+EVIL"}, "cold": {"label": "@BAD"}},
            "geometry": {"D_o": "-1"},
        }
    )
    assert "'=CMD" in csv_text and "'+EVIL" in csv_text and "'@BAD" in csv_text

    # Unbounded n_boilers clamped to 5 in Sheet 2
    import io

    import openpyxl

    xlsx = export_calculation_excel({"orc_data": {"n_boilers": 999999}, "fluids": {}, "inputs": {}, "results": {}})
    wb = openpyxl.load_workbook(io.BytesIO(xlsx), data_only=False)
    ws_orc = wb["ORC & WHRU Tesis Verileri"]
    boiler_rows = [r for r in range(1, ws_orc.max_row + 1) if str(ws_orc.cell(r, 1).value or "").startswith("WHRU-")]
    assert len(boiler_rows) == 5

    # Additional XSS escaping and bfcache reset checks
    from orc_3d_plant_component import get_orc_3d_plant_js
    from orc_schematic_component import get_orc_schematic_html

    sch = get_orc_schematic_html()
    assert "escHtml(state.oil_fluid_sel)" in sch
    assert "escHtml(opt.val)" in sch and "escHtml(opt.label)" in sch
    js3d = get_orc_3d_plant_js()
    assert "is3DInitialized = false;" in js3d
    assert "_plantRO3D.disconnect();" in js3d


def test_cycle3_polish_and_updater_sha256_flag(tmp_path):
    import hashlib
    import io
    from unittest.mock import patch

    import updater
    from exchanger_3d_component import get_exchanger_3d_html
    from orc_schematic_component import get_orc_schematic_html

    # 3D exchanger legend must not cap passes at 8
    html_3d = get_exchanger_3d_html(
        {
            "D_shell_mm": 900.0,
            "D_o_mm": 19.05,
            "D_i_mm": 16.55,
            "L_m": 4.0,
            "N_tubes": 160,
            "tube_passes": 12,
            "exchanger_type": "shell_and_tube",
        }
    )
    assert "Math.min(G.passes, 8)" not in html_3d
    assert "p <= G.passes" in html_3d

    # optionTags must escape HTML
    sch = get_orc_schematic_html()
    assert 'value="${escHtml(o)}"' in sch and ">${escHtml(o)}</option>" in sch

    # updater returns sha256_verified flag
    class _FakeResp:
        def __init__(self, data: bytes):
            self._buf = io.BytesIO(data)

        def read(self, n=-1):
            return self._buf.read(n)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    payload = b"release-bytes"
    digest = "sha256:" + hashlib.sha256(payload).hexdigest()
    url = f"https://github.com/{updater.GITHUB_REPO}/releases/download/v2.0/app-desktop.zip"

    with patch("updater._open_download", return_value=_FakeResp(payload)):
        r_ok = updater.download_release_asset(
            {"assets": [{"name": "app-desktop.zip", "download_url": url, "digest": digest}]},
            str(tmp_path / "a"),
        )
    assert r_ok["sha256_verified"] is True

    with patch("updater._open_download", return_value=_FakeResp(payload)):
        r_no = updater.download_release_asset(
            {"assets": [{"name": "app-desktop.zip", "download_url": url, "digest": None}]},
            str(tmp_path / "b"),
        )
    assert r_no["sha256_verified"] is False


def test_fingerprint_stable_across_new_design_and_add_parts():
    import orc_live_link
    from app_web import calc_input_fingerprint

    data = {
        "hot_fluid_sel": "Doğal Gaz Türbin Egzoz Gazı (Manuel)",
        "cold_fluid_sel": "Therminol 66",
        "calc_purpose": "Sistem Tasarımı (Çıkış Sıcaklıklarını Bul)",
        "m_hot": 15.0,
        "T_hot_in": 450.0,
        "m_cold": 5.0,
        "T_cold_in": 120.0,
    }
    ss = {}
    fp_before = calc_input_fingerprint(data)
    orc_live_link.new_design(ss, data, 42.5)
    after = dict(data)
    orc_live_link.add_parts(ss, after)
    assert calc_input_fingerprint(after) == fp_before


def test_node_runtime_js_security_zoom_thermodynamics_and_raf():
    import json
    import subprocess

    from orc_schematic_component import get_orc_schematic_html

    html = get_orc_schematic_html()
    script = html.split("<script>")[1].split("</script>")[0]
    # Execute real JS helper logic inside a minimal DOM stub via Node
    harness = r"""
const elements = {};
const mkEl = (id) => ({
  id, style: { setProperty(){}, removeProperty(){} }, dataset: {}, value: '', textContent: '', innerHTML: '', innerText: '',
  attrs: {}, classList: { add(){}, remove(){}, toggle(){}, contains(){ return false; } },
  setAttribute(k, v){ this.attrs[k] = String(v); }, getAttribute(k){ return this.attrs[k] || null; },
  insertAdjacentHTML(){},
  addEventListener(){}, removeEventListener(){}, appendChild(){}, removeChild(){},
  getBoundingClientRect(){ return { left: 0, top: 0, width: 1000, height: 500 }; },
  closest(){ return null; }, querySelector(){ return null; }, querySelectorAll(){ return []; },
  scrollIntoView(){},
});
global.window = global;
global.addEventListener = () => {};
global.removeEventListener = () => {};
global.document = {
  hidden: false,
  getElementById(id){ return elements[id] || (elements[id] = mkEl(id)); },
  querySelector(){ return mkEl('qs'); }, querySelectorAll(){ return []; },
  createElement(t){ return mkEl(t); }, addEventListener(){}, removeEventListener(){},
};
global.localStorage = { getItem(){ return null; }, setItem(){}, removeItem(){} };
global.matchMedia = () => ({ matches: false, addEventListener(){} });
global.requestAnimationFrame = () => 1;
global.cancelAnimationFrame = () => {};
global.ResizeObserver = class { observe(){} disconnect(){} };
global.URL = { createObjectURL(){ return 'blob:x'; }, revokeObjectURL(){} };
global.Blob = class {};
"""
    checks = r"""
const out = {};
out.esc = escHtml('<script>"a" & \'b\'</script>');
out.esc_null = escHtml(null);
resetSchematicView();
zoomSchematic(0.01); // clamps to 0.35
out.vb_in = document.getElementById('schematic_svg').getAttribute('viewBox');
zoomSchematic(100); // clamps to 2.5
out.vb_out = document.getElementById('schematic_svg').getAttribute('viewBox');
resetSchematicView();
out.vb_reset = document.getElementById('schematic_svg').getAttribute('viewBox');
// calcHx at tiny UA must NOT generate phantom >2% heat
const tiny = calcHx(10000, 10000, 1.0, 400, 100, { whru_solver_method: 'Kendi Algoritmamız (Epsilon-NTU)', whru_flow_type: FLOW_LABELS.counter });
out.tiny_q = tiny.q;
// parallel LMTD must keep q positive and finite with F=1
const par = calcHxLMTD(10000, 10000, 15000, 400, 100, false, { whru_flow_type: FLOW_LABELS.parallel });
out.par_q = par.q;
// Eucken thermal conductivity sanity (should be ~0.05 W/m.K at 480 C, not ~0.018)
const fg = calcFlueGasMixtureProperties({ Nitrogen: 76, Oxygen: 11, Water: 6, CarbonDioxide: 7 }, 'mole', 480);
out.fg_k = fg.k;
// Near-equal pressure turbine enthalpy drop must stay close to real value (no 0.0 corner drag)
out.dh_small = orcTurbineDhIs('Cyclopentane', 5.0, 3.5, 130, 110, 1700, 1.08);
out.dh_zero = orcTurbineDhIs('Cyclopentane', 2.0, 2.0, 130, 110, 1700, 1.08);
console.log(JSON.stringify(out));
"""
    res = subprocess.run(
        ["node", "-"], input=harness + script + checks, text=True, encoding="utf-8", capture_output=True
    )
    assert res.returncode == 0, res.stderr[-1500:]
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["esc"] == "&lt;script&gt;&quot;a&quot; &amp; &#39;b&#39;&lt;/script&gt;"
    assert out["esc_null"] == ""
    assert out["vb_in"] != out["vb_reset"] and out["vb_out"] != out["vb_reset"]
    assert out["tiny_q"] < 1000.0, f"Phantom heat at UA=1 W/K: {out['tiny_q']}"
    assert 100000.0 < out["par_q"] < 1500000.0
    assert 0.04 < out["fg_k"] < 0.08, f"Eucken k_mix out of range: {out['fg_k']}"
    assert out["dh_small"] > 5000.0 and out["dh_zero"] == 0.0


def test_node_runtime_oil_xss_view_toggle_and_3d_raf_clamping():
    import json
    import subprocess

    from exchanger_3d_component import get_exchanger_3d_html
    from orc_3d_plant_component import get_orc_3d_plant_js
    from orc_schematic_component import get_orc_schematic_html

    # 1. oilLineTable XSS escape + switchViewMode hides #svg_zoom_controls in 3D mode
    html = get_orc_schematic_html()
    s0 = html.split("<script>")[1].split("</script>")[0]
    s1 = get_orc_3d_plant_js()
    harness = r"""
const els = {};
const mkEl = (id) => ({
  id, style: { setProperty(){}, removeProperty(){} }, dataset: {}, value: '', textContent: '', innerHTML: '', innerText: '',
  attrs: {}, classList: { add(){}, remove(){}, toggle(){}, contains(){ return false; } },
  setAttribute(k, v){ this.attrs[k] = String(v); }, getAttribute(k){ return this.attrs[k] || null; },
  insertAdjacentHTML(){},
  addEventListener(){}, removeEventListener(){}, appendChild(){}, removeChild(){},
  getBoundingClientRect(){ return { left: 0, top: 0, width: 1000, height: 500 }; },
  closest(){ return null; }, querySelector(){ return null; }, querySelectorAll(){ return []; },
  scrollIntoView(){},
});
global.window = global;
global.addEventListener = () => {};
global.removeEventListener = () => {};
global.document = {
  hidden: false,
  getElementById(id){ return els[id] || (els[id] = mkEl(id)); },
  querySelector(){ return mkEl('qs'); }, querySelectorAll(){ return []; },
  createElement(t){ return mkEl(t); }, addEventListener(){}, removeEventListener(){},
};
global.localStorage = { getItem(){ return null; }, setItem(){}, removeItem(){} };
global.matchMedia = () => ({ matches: false, addEventListener(){} });
global.requestAnimationFrame = () => 7;
global.cancelAnimationFrame = () => {};
global.ResizeObserver = class { observe(){} disconnect(){} };
global.URL = { createObjectURL(){ return 'blob:x'; }, revokeObjectURL(){} };
global.Blob = class {};
"""
    checks = r"""
state.oil_fluid_sel = '<img src=x onerror=alert(1)>';
window.latestCalcResult = {
  lines: { oil_sup: 280, oil_sh_out: 240, oil_evap_out: 200, oil_ph_out: 180, oil_mixed: 190, bypass: 280 },
  lines_bar: { oil_sup: 6, oil_sh_out: 5.8, oil_evap_out: 5.6, oil_ph_out: 5.4, oil_mixed: 5.2, bypass: 5.5 },
  pump_oil_bar: { inlet: 4, outlet: 6.5 },
  valve: { m_bypass_kg_s: 0, m_active_kg_s: 32 },
  operating_point: { T_oil_return_C: 190 },
};
const tbl = oilLineTable('pipe_supply');
// Test switchViewMode toggles #svg_zoom_controls
init3DPlant = () => {};
on3DWindowResize = () => {};
window.updatePlant3D = () => {};
window.showPlantChange3D = () => {};
switchViewMode('3d');
const z3d = document.getElementById('svg_zoom_controls').style.display;
switchViewMode('2d');
const z2d = document.getElementById('svg_zoom_controls').style.display;
// Test animate3D dt clamp on +5000 ms jump
let gotStep = null;
const origAdvance = advance3D;
advance3D = (step) => { gotStep = step; };
is3DActive = true;
lastFrameTs3D = 1000;
animate3D(6000);
stop3DAnimation();
const tsAfterStop = lastFrameTs3D;
advance3D = origAdvance;
console.log(JSON.stringify({ tbl, z3d, z2d, gotStep, tsAfterStop }));
"""
    res = subprocess.run(
        ["node", "-"], input=harness + s0 + s1 + checks, text=True, encoding="utf-8", capture_output=True
    )
    assert res.returncode == 0, res.stderr[-1500:]
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert "<img" not in out["tbl"] and "&lt;img" in out["tbl"]
    assert out["z3d"] == "none" and out["z2d"] == "inline-flex"
    assert out["gotStep"] == pytest.approx(3.0, abs=1e-6)  # clamped at 0.05s * 60 = 3.0
    assert out["tsAfterStop"] == 0

    # 2. exchanger_3d requestRender deduplication & idle stop
    ex_html = get_exchanger_3d_html(
        {
            "D_shell_mm": 600,
            "D_o_mm": 19.05,
            "D_i_mm": 16.55,
            "L_m": 4,
            "N_tubes": 120,
            "tube_passes": 4,
            "exchanger_type": "shell_and_tube",
        }
    )
    ex_js = ex_html.split("<script>")[1].split("</script>")[0]
    ex_check = r"""
let rafCalls = 0, cancels = 0;
global.requestAnimationFrame = () => { rafCalls++; return 42; };
global.cancelAnimationFrame = () => { cancels++; };
global.document.hidden = false;
renderer = { render(){} };
scene = {}; camera = {};
controls = { update(){ return false; } };
requestRender();
requestRender(); // deduplicated: rafCalls stays 1
const dedupCalls = rafCalls;
animate(100); // no visible flow & controls.update()===false => stops without scheduling next RAF
const afterIdle = rafCalls;
global.document.hidden = true;
requestRender(); // ignored while hidden
const whileHidden = rafCalls;
console.log(JSON.stringify({ dedupCalls, afterIdle, whileHidden, cancels }));
"""
    res2 = subprocess.run(
        ["node", "-"], input=harness + ex_js + ex_check, text=True, encoding="utf-8", capture_output=True
    )
    assert res2.returncode == 0, res2.stderr[-1500:]
    out2 = json.loads(res2.stdout.strip().splitlines()[-1])
    assert out2["dedupCalls"] == 1 and out2["afterIdle"] == 1 and out2["whileHidden"] == 1


def test_portal_link_no_sidebar_and_top_toolbar_apptest(monkeypatch):
    from pathlib import Path

    from streamlit.testing.v1 import AppTest

    import orc_live_link

    src = Path("app_web.py").read_text(encoding="utf-8")
    assert "st.sidebar" not in src
    assert 'initial_sidebar_state="collapsed"' in src
    assert "Portala Dön" in src
    assert "st.popover(" in src

    monkeypatch.setattr(orc_live_link, "render_live", lambda ss, data: None)
    monkeypatch.setattr("updater.check_for_update", lambda timeout=3: {"ok": True, "update_available": False})

    # Default portal URL
    monkeypatch.delenv("PORTAL_URL", raising=False)
    at = AppTest.from_file("app_web.py", default_timeout=120).run()
    assert not at.exception
    html_blocks = "\n".join(m.value for m in at.markdown)
    assert 'href="https://erbaseng.com"' in html_blocks
    assert "Portala Dön" in html_blocks
    assert any(b.key == "btn_p_tema_water_water" for b in at.button)

    # Custom safe PORTAL_URL
    monkeypatch.setenv("PORTAL_URL", "https://portal.example.org/")
    at2 = AppTest.from_file("app_web.py", default_timeout=120).run()
    assert 'href="https://portal.example.org"' in "\n".join(m.value for m in at2.markdown)

    # Unsafe scheme rejected -> falls back to https://erbaseng.com
    monkeypatch.setenv("PORTAL_URL", "javascript:alert(1)")
    at3 = AppTest.from_file("app_web.py", default_timeout=120).run()
    blocks3 = "\n".join(m.value for m in at3.markdown)
    assert "javascript:" not in blocks3
    assert 'href="https://erbaseng.com"' in blocks3
