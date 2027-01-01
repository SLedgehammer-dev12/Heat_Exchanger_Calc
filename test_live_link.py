"""Canlı P&ID sekmesindeki değişikliklerin ana hesaba ulaştığını doğrular."""

import base64
import gzip
import re
import urllib.parse
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import orc_live_link
from orc_schematic_component import get_orc_schematic_html


@pytest.fixture
def app(monkeypatch):
    # Tarayıcı olmadan bileşen çizilemez; olay anahtarı düz bir Session State değeri olur
    monkeypatch.setattr(orc_live_link, "render_live", lambda ss, data: ss.__setitem__("sent", dict(data)))
    monkeypatch.setattr("updater.check_for_update", lambda timeout=3: {"ok": True, "update_available": False})
    return AppTest.from_file("app_web.py", default_timeout=120).run()


def edit(app, event_id, **edits):
    edits = {k.replace("__", "."): v for k, v in edits.items()}
    app.session_state[orc_live_link.EVENT_KEY] = {"id": event_id, "edits": edits}
    app.run()
    assert not app.exception
    return app.session_state["calc_cache"]["res_main"]["Q [W]"]


def click(app, label):
    next(b for b in app.button if label in b.label).click().run()
    return app.session_state["calc_cache"]["res_main"]["Q [W]"]


def boilers(m, t, split=0.5):
    return [{"m_flue": m, "T_flue_in": t, "UA": 35.0, "split": split} for _ in range(5)]


def test_live_edits_reach_inputs_and_recalculate(app):
    base = click(app, "HESAPLA")
    q = edit(app, "a", boilers=boilers(10.0, 500.0), n_boilers=2)
    assert app.number_input(key="cfg_m_hot").value == pytest.approx(20.0)
    assert app.number_input(key="cfg_T_hot_in").value == pytest.approx(500.0)
    assert q > base

    assert edit(app, "b", m_oil=40.0) != q
    assert app.number_input(key="cfg_m_cold").value == 40.0
    assert not app.warning or all("Session State" not in w.value for w in app.warning)


def test_live_choices_match_configuration_tab(app):
    edit(
        app,
        "a",
        whru_exch_type="Çift Borulu",
        whru_flow_type="Paralel Akış (Parallel Flow)",
        whru_solver_method="HT Kütüphanesi (LMTD)",
        condenser_type="water",
        T_cw_in=20.0,
        cw_pump_eff=0.8,
        st_baffle_cut=35.0,
        pipes__supply={"dn": "DN100", "di_mm": 102.3, "length_m": 60.0, "roughness_mm": 0.045},
    )
    sent = app.session_state["sent"]
    assert (sent["exch_type"], sent["flow_type"]) == ("Çift Borulu", "Paralel Akış (Parallel Flow)")
    assert sent["solver_method"] == "HT Kütüphanesi (LMTD)"
    assert (sent["condenser_type"], sent["t_cw_in"], sent["cw_pump_eff"]) == ("water", 20.0, pytest.approx(0.8))
    assert (sent["pipe_dn_sel"], sent["pipe_length_m"]) == ("DN100 (Di=102.3 mm)", 60.0)
    assert sent["st_baffle_cut_pct"] == 35.0


def test_exchanger_type_change_picks_an_allowed_flow(app):
    edit(app, "a", whru_exch_type="Çift Borulu")
    assert app.selectbox(key="cfg_flow_type").value == "Ters Akış (Counter Flow)"


def test_gas_composition_and_typed_properties_change_the_result(app):
    base = click(app, "HESAPLA")
    steam = edit(app, "a", flue_gas_mix={"Water": 100.0, "Nitrogen": 0.0})
    assert app.session_state["hot_mix_data"] == {"Water": 100.0}
    assert abs(steam / base - 1) > 0.01
    typed = edit(app, "b", flue_gas_is_manual=True, flue_gas_cp=900.0, flue_gas_rho=0.5, flue_gas_mu=3e-5)
    assert typed < steam
    # Listedeki yağın özelliği elle değiştirilemez, özel yağınki değiştirilebilir
    assert edit(app, "c", oil_manual=["oil_cp"], oil_cp=3000.0) == typed
    assert not {"oil_manual", "oil_cp"} & app.session_state["live_state"].keys()
    assert all(n.disabled for n in app.number_input if n.label in ("Cold Cp (J/kg.K)", "Cold Density (kg/m³)"))
    typed_oil = edit(app, "c2", oil_fluid_sel="Custom Oil", oil_manual=["oil_cp"], oil_cp=3000.0)
    assert typed_oil != typed
    # Tekrar otomatik: elle girilen gaz özellikleri hesaptan düşer
    edit(app, "d", flue_gas_is_manual=False)
    assert "flue_gas_cp" not in app.session_state["live_state"]


def test_last_writer_wins(app):
    edit(app, "a", m_oil=40.0, turb_eta_is=0.7, UA_ph=90.0)
    app.number_input(key="cfg_m_cold").set_value(12.0).run()
    live = app.session_state["live_state"]
    assert "m_oil" not in live and live["turb_eta_is"]["v"] == 0.7
    assert app.session_state["sent"]["m_oil"] == 12.0
    # Aynı değere canlı sekmeden dönmek de çalışır
    edit(app, "b", m_oil=40.0)
    assert app.number_input(key="cfg_m_cold").value == 40.0
    # Kazan hesabı, canlı sekmede girilen siklopentan evaporatörü UA'sına dokunmaz
    click(app, "HESAPLA")
    assert app.session_state["sent"]["UA_ph"] == 90.0
    # Şablon yüklemek canlı değerleri bırakır
    next(b for b in app.button if b.key == "btn_p_tema_water_water").click().run()
    assert app.session_state["live_state"] == {}
    assert app.number_input(key="cfg_m_hot").value == 5.0
    # Tarayıcıdaki widget ancak kendi anahtarı yazılırsa değişir; AppTest bunu göstermez
    assert app.session_state["cfg_m_hot"] == 5.0 and app.session_state["cfg_hot_fluid_sel"] == "Su (Water)"


def test_out_of_range_and_broken_values_do_not_break_the_page(app):
    q = edit(app, "a", T_air_in=99.0, m_cp=float("nan"), P_evap_bar=-3.0, st_baffle_cut=2500.0)
    assert q > 0
    live = app.session_state["live_state"]
    assert (live["T_air_in"]["v"], live["st_baffle_cut"]["v"]) == (55.0, 45.0)
    assert "m_cp" not in live and "P_evap_bar" not in live


def test_saved_file_restores_live_values(app):
    import json

    edit(app, "a", acc_fan_eff=0.7, turb_eta_is=0.7)
    saved = json.loads(json.dumps(app.session_state["sent"]))
    from app_web import normalize_loaded_state

    fresh = AppTest.from_file("app_web.py", default_timeout=120).run()
    fresh.selectbox(key="u_m_cold").set_value("kg/h").run()
    fresh.session_state[orc_live_link.LOAD_KEY] = normalize_loaded_state(saved | {"m_cold": 44, "exch_type": "?"})
    fresh.run()
    assert not fresh.exception
    assert not fresh.exception
    assert fresh.session_state["live_state"]["turb_eta_is"]["v"] == 0.7
    assert fresh.number_input(key="cfg_acc_fan_eff").value == pytest.approx(70.0)
    assert fresh.session_state["sent"]["m_cold"] == 44.0


def test_target_temperatures_are_celsius_whatever_the_unit(app):
    purpose = "Performans Değerlendirmesi (Verim Bul)"
    edit(app, "a", whru_calc_purpose=purpose, whru_T_hot_out_opt=300.0, whru_T_cold_out_opt=200.0)
    app.selectbox(key="u_t_hot_out").set_value("K").run()
    edit(app, "b", whru_T_hot_out_opt=310.0)
    assert app.session_state["sent"]["T_hot_out_opt"] == 310.0


def test_unrelated_inputs_keep_typed_live_values(app):
    edit(app, "a", oil_fluid_sel="Custom Oil", oil_manual=["oil_cp"], oil_cp=3000.0, sh_shell_fouling=0.0004)
    app.number_input(key="cfg_T_cold_in").set_value(121.0).run()
    edit(app, "b", ph_shell_fouling=0.0006)
    live = app.session_state["live_state"]
    assert live["oil_cp"]["v"] == 3000.0 and live["sh_shell_fouling"]["v"] == 0.0004
    # Konfigürasyon sekmesinde elle yazılan özellik canlı değerin yerine geçer
    next(n for n in app.number_input if n.label == "Cold Cp (J/kg.K)").set_value(2500.0).run()
    assert "oil_cp" not in app.session_state["live_state"]


def test_edits_without_a_matching_fluid_are_reported(app):
    next(b for b in app.button if b.key == "btn_p_tema_water_water").click().run()
    edit(app, "a", m_oil=77.0, boilers=boilers(10.0, 500.0))
    assert any("yansımıyor" in w.value for w in app.warning)


def test_schematic_uses_the_configuration_labels():
    import app_web

    html = get_orc_schematic_html()
    for label in [*app_web.FLOW_OPTIONS, *app_web.EXCH_TYPE_OPTIONS, *app_web.CALC_PURPOSE_OPTIONS]:
        assert f"'{label}'" in html
    flows = dict(re.findall(r"'([^']+)': \[(FLOW_LABELS[^\]]+)\]", html))
    keys = dict(re.findall(r"(cross|mixed|counter|parallel): '([^']+)'", html))
    for label, listed in flows.items():
        allowed = app_web._get_allowed_flow_labels(app_web.EXCH_TYPE_INTERNAL[label])
        assert {keys[k.split(".")[1]] for k in listed.split(", ")} == set(allowed)


def test_only_the_component_page_talks_to_streamlit():
    assert "enabled: false" in get_orc_schematic_html()
    assert "enabled: true" in get_orc_schematic_html(live_link=True)


def test_design_point_stays_until_the_next_design_calculation(app):
    click(app, "HESAPLA")
    design = app.session_state["sent"]["design"]
    edit(app, "a", m_oil=45.0)
    sent = app.session_state["sent"]
    assert sent["m_oil"] == pytest.approx(45.0)
    assert sent["design"]["m_oil"] == pytest.approx(design["m_oil"])
    click(app, "HESAPLA")
    assert app.session_state["sent"]["design"]["m_oil"] == pytest.approx(45.0)


def test_design_point_follows_inputs_before_the_first_calculation(app):
    app.number_input(key="cfg_m_cold").set_value(12.0).run()
    assert app.session_state["sent"]["design"]["m_oil"] == pytest.approx(12.0)


def test_p_evap_bar_is_decoupled_from_mechanical_shell_design_pressure(app):
    assert app.session_state["sent"]["st_shell_p_des_bar"] == pytest.approx(16.0)
    assert app.session_state["sent"]["P_evap_bar"] == pytest.approx(14.0)
    app.number_input(key="cfg_st_shell_p_des").set_value(20.0).run()
    assert not app.exception
    assert app.session_state["sent"]["st_shell_p_des_bar"] == pytest.approx(20.0)
    assert app.session_state["sent"]["P_evap_bar"] == pytest.approx(14.0)
    # Reverse direction: live P_evap_bar edit must not alter mechanical design pressure
    edit(app, "p_rev", P_evap_bar=18.0)
    assert app.session_state["sent"]["P_evap_bar"] == pytest.approx(18.0)
    assert app.session_state["sent"]["st_shell_p_des_bar"] == pytest.approx(20.0)
    assert app.number_input(key="cfg_st_shell_p_des").value == pytest.approx(20.0)


def test_failed_calculation_keeps_the_design_point(app, monkeypatch):
    click(app, "HESAPLA")
    edit(app, "a", m_oil=45.0)
    monkeypatch.setattr("heat_exchanger.FinTubeHeatExchanger.solve_ntu", lambda *a, **k: 1 / 0)
    next(b for b in app.button if "HESAPLA" in b.label).click().run()
    assert app.run().session_state["sent"]["design"]["m_oil"] == pytest.approx(5.0)


def test_saved_file_restores_the_design_point(app):
    from app_web import normalize_loaded_state

    click(app, "HESAPLA")
    app.number_input(key="cfg_m_cold").set_value(12.0).run()
    saved = dict(app.session_state["sent"])
    fresh = AppTest.from_file("app_web.py", default_timeout=120)
    fresh.session_state[orc_live_link.LOAD_KEY] = normalize_loaded_state(saved)
    fresh.run()
    assert not fresh.exception
    assert fresh.session_state["sent"]["m_oil"] == pytest.approx(12.0)
    assert fresh.session_state["sent"]["design"]["m_oil"] == pytest.approx(5.0)


def test_each_exchanger_gets_only_its_own_ua(app):
    edit(app, "a", boilers=boilers(7.5, 450.0), n_boilers=2)
    click(app, "HESAPLA")
    sent = app.session_state["sent"]
    # Baca gazı ile yağ hesabı: UA kazanlara gider, siklopentan eşanjörlerine gitmez
    assert sent["UA_boilers"] == pytest.approx(sent["U_value"] * sent["Area"] / 1000.0)
    assert "UA_ph" not in sent and "UA_sh" not in sent
    assert all("UA" not in b for b in sent["live_state"]["boilers"]["v"])
    ua_boilers = sent["UA_boilers"]

    # Akışkan değişince, hesaplanmadan önce kazan UA'sı siklopentan tarafına yazılmaz; kazanın girdileri korunur
    app.selectbox(key="cfg_hot_fluid_sel").set_value("Therminol 66").run()
    app.selectbox(key="cfg_cold_fluid_sel").set_value("Siklopentan (Cyclopentane)").run()
    app.selectbox(key="cfg_calc_purpose").set_value("Buharlaştırıcı (Evaporatör)").run()
    app.number_input(key="cfg_T_hot_in").set_value(300.0).run()
    app.number_input(key="cfg_T_cold_in").set_value(150.0).run()
    sent = app.session_state["sent"]
    assert "UA_ph" not in sent and (sent["m_flue"], sent["T_flue_in"]) == (pytest.approx(15.0), pytest.approx(450.0))

    # Evaporatör hesabı: gizli ısı suyun değil siklopentanın, UA evaporatörün; kazanınki yerinde kalır
    click(app, "HESAPLA")
    sent = app.session_state["sent"]
    assert sent["h_fg"] == pytest.approx(291e3, rel=0.03)
    assert sent["density_cold"] == pytest.approx(594.5, rel=0.01)  # sıvı; 1 atm'de gaz olurdu
    assert sent["UA_ph"] == pytest.approx(sent["U_value"] * sent["Area"] / 1000.0)
    assert (sent["UA_boilers"], sent["orc_fluid_sel"]) == (ua_boilers, "Siklopentan (Cyclopentane)")

    # Kayıt dosyası iki hesabı da taşır
    fresh = AppTest.from_file("app_web.py", default_timeout=120)
    from app_web import normalize_loaded_state

    fresh.session_state[orc_live_link.LOAD_KEY] = normalize_loaded_state(dict(sent))
    fresh.run()
    assert not fresh.exception
    assert {k: fresh.session_state["sent"][k] for k in ("UA_boilers", "UA_ph")} == {
        k: sent[k] for k in ("UA_boilers", "UA_ph")
    }


def test_live_page_is_not_served_by_the_site(monkeypatch):
    """Portalın giriş kapısı X-Frame-Options: DENY gönderir; sayfa adresin içinde gelmeli ve bozulmadan açılmalı."""
    import streamlit.components.v1 as components

    seen = {}
    monkeypatch.setattr(components, "declare_component", lambda name, **kw: seen.update(kw))
    orc_live_link._component.__wrapped__()
    head, body = seen["url"].split(",", 1)
    assert head == "data:text/html;charset=utf-8" and len(body) < 300_000
    loader = urllib.parse.unquote(body)
    assert loader.endswith("<!--")
    packed = re.search(r'atob\("([^"]+)"\)', loader).group(1)
    assert gzip.decompress(base64.b64decode(packed)).decode() == get_orc_schematic_html(live_link=True)


def test_view_stays_on_screen_while_a_value_is_edited():
    """Dar pencerede ayar paneli kendi içinde kayar, ana hesap yenilenirken canlı sekme soluklaşmaz."""
    html = get_orc_schematic_html(live_link=True)
    assert re.search(r"\.main-grid \.inspector-box \{ max-height: 40vh; overflow-y: auto; \}", html)
    app_css = Path("app_web.py").read_text(encoding="utf-8")
    # Streamlit çerçeve başlığını modül ve bileşen adından kurar; ad değişirse kural sessizce boşa düşer
    assert f'iframe[title="{orc_live_link.__name__}.orc_live"]' in app_css


def test_recalc_key_cleared_when_calculation_stops_on_error(app, monkeypatch):
    monkeypatch.setattr("heat_exchanger.FinTubeHeatExchanger.solve_ntu", lambda *a, **k: 1 / 0)
    app.session_state[orc_live_link.RECALC_KEY] = True
    app.run()
    assert not app.exception
    assert app.session_state[orc_live_link.RECALC_KEY] is False
    assert any("Hesaplama motoru hatası" in e.value for e in app.error)


def test_parallel_boilers_geometric_mode_scales_per_unit_flow_and_area(app):
    app.selectbox(key="cfg_u_calc_mode").set_value("Geometrik Mod (Malzeme ve Çap ile Hesapla)").run()
    edit(app, "b2", boilers=boilers(10.0, 480.0), n_boilers=2, m_oil=20.0)
    click(app, "HESAPLA")
    cc2 = app.session_state["calc_cache"]
    s2 = app.session_state["sent"]
    assert cc2["geo_res"]["n_parallel_units"] == 2
    u2 = cc2["U_value"]
    a2 = cc2["Area"]
    ua_each_2 = s2["UA_boilers"] / 2.0

    # Double parallel boilers AND total flows: per-boiler flow is unchanged, so U and UA/kazan stay invariant
    edit(app, "b4", boilers=boilers(10.0, 480.0), n_boilers=4, m_oil=40.0)
    click(app, "HESAPLA")
    cc4 = app.session_state["calc_cache"]
    s4 = app.session_state["sent"]
    assert cc4["geo_res"]["n_parallel_units"] == 4
    assert cc4["U_value"] == pytest.approx(u2, rel=1e-3)
    assert cc4["Area"] == pytest.approx(a2 * 2.0, rel=1e-3)
    assert cc4["geo_res"]["A_total"] == pytest.approx(cc4["Area"], rel=1e-6)
    assert cc4["geo_res"]["A_single_unit"] == pytest.approx(cc4["Area"] / 4.0, rel=1e-6)
    from reporting import _fmt

    assert f"Hesaplanan toplam alan: {_fmt(cc4['Area'], 4)} m2" in cc4["report_text"]
    assert (s4["UA_boilers"] / 4.0) == pytest.approx(ua_each_2, rel=1e-3)


def test_new_design_reports_replaced_manual_ua_and_action_bar_warns_when_stale(app):
    click(app, "HESAPLA")
    # Echoing boiler UA during a T_flue_in edit must NOT falsely report manual UA replacement
    b_echo = [{"m_flue": 10.0, "T_flue_in": 490.0, "UA": 5.0, "split": 0.5} for _ in range(5)]
    edit(app, "e1", boilers=b_echo, n_boilers=2)
    click(app, "HESAPLA")
    assert not any("elle girilen önceki UA" in t.value for t in app.toast)

    # Actually changing boiler UA in live tab, then pressing HESAPLA -> triggers toast once
    b_manual = [{"m_flue": 10.0, "T_flue_in": 490.0, "UA": 55.0, "split": 0.5} for _ in range(5)]
    edit(app, "m1", boilers=b_manual, n_boilers=2)
    click(app, "HESAPLA")
    assert any("elle girilen önceki UA" in t.value for t in app.toast)

    # Change input without pressing HESAPLA -> action bar warns that results are stale
    app.number_input(key="cfg_m_hot").set_value(25.0).run()
    assert any("sonuç güncel değil" in w.value for w in app.warning)

    # Changing Basit Mod U without recalculating must NOT mislabel widget value as "Son otomatik hesap"
    app.number_input(key="cfg_U_value").set_value(120.0).run()
    assert not any("Son otomatik hesap U×A = **24.0" in s.value for s in app.success)

    # Live edit recalculates calc_cache U*A without moving design UA_boilers -> tab_orc banner reports mismatch
    edit(app, "m2", m_oil=30.0)
    assert any("Son otomatik hesap U×A" in s.value for s in app.success)

    # Changing live boiler count reports drift cleanly against design n_boilers
    edit(app, "m3", n_boilers=3)
    assert any("Canlı kazan sayısı **3**" in s.value for s in app.success)


def test_apply_event_reset_design_clears_previous_design():
    import orc_live_link

    ss = {
        orc_live_link.DESIGN_KEY: {"n_boilers": 2, "m_oil": 32.0},
        orc_live_link.DESIGN_FOLLOWS_KEY: False,
        orc_live_link.EVENT_KEY: {"id": "rst-1", "reset_design": True, "edits": {"n_boilers": 5}},
    }
    changed = orc_live_link.apply_event(ss, {}, {}, lambda _x: [])
    assert changed is True
    assert orc_live_link.DESIGN_KEY not in ss
    assert ss[orc_live_link.DESIGN_FOLLOWS_KEY] is True
