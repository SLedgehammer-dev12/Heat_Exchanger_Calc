"""Regression tests for Audit Group 1 (Security) and Group 2 (PDF/Excel Reporting)."""

import hashlib
import io
import re
import zlib
from pathlib import Path
from unittest.mock import patch

import openpyxl
import pytest

from exceptions import UpdaterError
from reporting import (
    build_calculation_report_pdf,
    export_calculation_excel,
    generate_tema_datasheet_pdf,
)
from updater import _SSL_CONTEXT, download_release_asset, select_release_asset


def _extract_pdf_text_streams(pdf_bytes: bytes) -> str:
    """Decompress FlateDecode streams inside a PDF to inspect rendered text literals."""
    chunks: list[str] = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", pdf_bytes, re.S):
        raw = match.group(1)
        try:
            chunks.append(zlib.decompress(raw).decode("latin-1", errors="ignore"))
        except zlib.error:
            chunks.append(raw.decode("latin-1", errors="ignore"))
    return "\n".join(chunks)


def _sample_exhaust_oil_context(hot_is_tube=False, hot_label="Doğal Gaz Türbin Egzoz Gazı"):
    return {
        "methods": {
            "Hesap amacı": "Sistem Tasarımı (Çıkış Sıcaklıklarını Bul)",
            "Eşanjör tipi": "Kanatçıklı Borulu",
            "Akış tipi": "Çapraz Akış (Cross Flow Unmixed)",
            "Akış tipi internal": "cross_unmixed",
            "U modu": "Geometrik Mod (Malzeme ve Çap ile Hesapla)",
        },
        "inputs": {
            "m_hot_kg_s": 15.0,
            "T_hot_in_C": 450.0,
            "m_cold_kg_s": 5.0,
            "T_cold_in_C": 120.0,
        },
        "fluids": {
            "hot": {"label": hot_label, "density": 0.49, "cp": 1100.0, "k_cond": 0.05, "mu": 3.3e-5},
            "cold": {"label": "Therminol 66", "density": 935.0, "cp": 1950.0, "k_cond": 0.11, "mu": 0.002},
        },
        "geometry": {
            "D_o": 0.0254,
            "D_i": 0.0211,
            "L": 3.0,
            "N_tubes": 100,
            "pitch": 0.060,
            "is_finned": True,
            "fin_height": 0.0159,
            "fin_thickness": 0.0004,
            "fin_density": 400,
            "tube_material": "Paslanmaz Çelik 316L",
            "hot_is_tube": hot_is_tube,
            "design_pressure": 10e5,
            "design_stress": 118e6,
            "corrosion_allowance": 0.003,
            "joint_efficiency": 0.85,
            "tema_class": "R",
        },
        "results": {
            "main": {
                "Method": "epsilon-NTU",
                "Source": "custom",
                "status": "ok",
                "Q [W]": 500000.0,
                "T_hot_out [C]": 419.7,
                "T_cold_out [C]": 171.3,
                "epsilon": 0.155,
                "LMTD": 295.0,
                "F": 0.99,
                "U": 42.0,
                "A": 120.0,
            }
        },
        "geo_result": {
            "U": 42.0,
            "A_total": 120.0,
            "h_i": 800.0,
            "h_o": 48.0,
            "eta_fin": 0.88,
            "eta_o": 0.90,
            "delta_p_tube": 12000.0,
            "delta_p_shell": 450.0,
        },
        "actual_result": None,
        "crosscheck_results": [],
    }


# ---------------------------------------------------------------------------
# Group 1: Security tests
# ---------------------------------------------------------------------------


class _FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
        return False


def test_json_upload_allowlist_strips_internal_keys():
    from app_web import sanitize_loaded_state

    payload = {
        "exch_type": "Gövde-Boru TEMA",
        "m_hot": 12.5,
        "live_state": {"turb_eta_is": {"v": 0.75, "src": []}},
        "design": {"m_oil": 10.0},
        "plant_parts": {},
        "UA_boilers": 25.0,
        "update_result": {"update_available": True, "assets": [{"name": "../../evil.py"}]},
        "update_checked": True,
        "update_download_dir": "/tmp",
        "last_uploaded_file": "x.json",
        "calc_cache": {"fake": True},
        "orc_live_event": {"id": "pwn"},
        "live_ack": "pwn",
        "live_recalc": True,
        "pending_inputs": {"evil": 1},
        "design_follows_inputs": False,
        "cfg_evil": 123,
        "unknown_random_key": "nope",
    }
    cleaned = sanitize_loaded_state(payload)
    assert cleaned["exch_type"] == "Gövde-Boru TEMA"
    assert cleaned["m_hot"] == 12.5
    assert cleaned["live_state"] == {"turb_eta_is": {"v": 0.75, "src": []}}
    assert cleaned["design"] == {"m_oil": 10.0}
    assert cleaned["UA_boilers"] == 25.0
    for blocked in (
        "update_result",
        "update_checked",
        "update_download_dir",
        "last_uploaded_file",
        "calc_cache",
        "orc_live_event",
        "live_ack",
        "live_recalc",
        "pending_inputs",
        "design_follows_inputs",
        "cfg_evil",
        "unknown_random_key",
    ):
        assert blocked not in cleaned, f"Blocked key leaked through allowlist: {blocked}"


def test_updater_select_release_asset_supports_exe_dmg_and_zip():
    info = {
        "assets": [
            {"name": "HeatExchangerCalc-Desktop-v0.5.0.exe", "download_url": "https://example.com/a.exe"},
            {"name": "HeatExchangerCalc-Web-v0.5.0.exe", "download_url": "https://example.com/b.exe"},
            {"name": "HeatExchangerCalc-Desktop-v0.5.0.dmg", "download_url": "https://example.com/c.dmg"},
            {"name": "HeatExchangerCalc-Web-v0.5.0.dmg", "download_url": "https://example.com/d.dmg"},
            {"name": "SHA256SUMS.txt", "download_url": "https://example.com/sums.txt"},
        ]
    }
    win_web = select_release_asset(info, app_kind="web", platform_name="win32")
    assert win_web is not None and win_web["name"].endswith("Web-v0.5.0.exe")
    mac_desk = select_release_asset(info, app_kind="desktop", platform_name="darwin")
    assert mac_desk is not None and mac_desk["name"].endswith("Desktop-v0.5.0.dmg")
    zip_info = {"assets": [{"name": "HeatExchangerCalc-Web.zip", "download_url": "https://example.com/w.zip"}]}
    assert select_release_asset(zip_info, app_kind="web", platform_name="linux")["name"].endswith(".zip")


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://github.com/SLedgehammer-dev12/Heat_Exchanger_Calc/releases/download/v1/app.zip",
        "https://evil.example.com/app.zip",
        "file:///etc/passwd",
        "https://github.com/other/repo/releases/download/v1/app.zip",
    ],
)
def test_updater_rejects_untrusted_download_urls(tmp_path, bad_url):
    info = {"assets": [{"name": "app.zip", "download_url": bad_url, "digest": ""}]}
    with pytest.raises(UpdaterError):
        download_release_asset(info, str(tmp_path), app_kind="web")


@pytest.mark.parametrize(
    "bad_name",
    ["../../outside.zip", "/tmp/evil.zip", "..\\evil.exe", "..", ".", "sub/dir.zip", ""],
)
def test_updater_rejects_path_traversal_asset_names(tmp_path, bad_name):
    url = "https://github.com/SLedgehammer-dev12/Heat_Exchanger_Calc/releases/download/v1/app.zip"
    info = {"assets": [{"name": bad_name, "download_url": url, "digest": ""}]}
    with (
        patch("updater._open_download", return_value=_FakeResponse(b"ok")),
        pytest.raises(UpdaterError),
    ):
        download_release_asset(info, str(tmp_path), app_kind="web")
    assert not (tmp_path.parent / "outside.zip").exists()


def test_updater_verifies_sha256_before_replacing_existing_file_and_uses_ssl_context(tmp_path):
    target_dir = tmp_path / "dl"
    target_dir.mkdir()
    existing = target_dir / "HeatExchangerCalc-Web.zip"
    existing.write_bytes(b"original-good-content")

    url = "https://github.com/SLedgehammer-dev12/Heat_Exchanger_Calc/releases/download/v1/HeatExchangerCalc-Web.zip"
    bad_payload = b"corrupted-payload"
    good_hash = hashlib.sha256(b"expected-payload").hexdigest()
    info = {"assets": [{"name": existing.name, "download_url": url, "digest": f"sha256:{good_hash}"}]}

    seen_contexts = []

    def fake_urlopen(req, timeout=30, context=None):
        seen_contexts.append(context)
        return _FakeResponse(bad_payload)

    with (
        patch("updater._open_download", side_effect=fake_urlopen),
        pytest.raises(UpdaterError),
    ):
        download_release_asset(info, str(target_dir), app_kind="web")

    assert seen_contexts == [_SSL_CONTEXT]
    assert existing.read_bytes() == b"original-good-content"
    assert not (target_dir / (existing.name + ".part")).exists()


def test_run_web_does_not_disable_cors_or_xsrf():
    src = Path("run_web.py").read_text(encoding="utf-8")
    assert "enableCORS=false" not in src
    assert "enableXsrfProtection=false" not in src


def test_app_web_escapes_html_and_gates_local_updater():
    src = Path("app_web.py").read_text(encoding="utf-8")
    assert "html.escape(" in src
    assert 'getattr(sys, "frozen", False)' in src


# ---------------------------------------------------------------------------
# Group 2: PDF & Excel tests
# ---------------------------------------------------------------------------


def test_tema_pdf_assigns_cold_in_tube_correctly():
    from reportlab.platypus import Paragraph, Table

    ctx = _sample_exhaust_oil_context(hot_is_tube=False)
    captured_tables = []

    orig_build = __import__("reportlab.platypus", fromlist=["SimpleDocTemplate"]).SimpleDocTemplate.build

    def capture_build(self, flowables, *args, **kwargs):
        for f in flowables:
            if isinstance(f, Table):
                rows = []
                for row in f._cellvalues:
                    rows.append([c.text if isinstance(c, Paragraph) else str(c) for c in row])
                captured_tables.append(rows)
        return orig_build(self, flowables, *args, **kwargs)

    with patch("reportlab.platypus.SimpleDocTemplate.build", capture_build):
        pdf = generate_tema_datasheet_pdf(ctx)

    assert pdf.startswith(b"%PDF-")
    perf_table = next(t for t in captured_tables if any("BORU TARAFI" in cell for cell in t[0]))
    fluid_row = next(r for r in perf_table if "Akışkan Adı" in r[0])
    assert "Therminol 66" in fluid_row[2], f"Expected Therminol 66 in Tube column, got {fluid_row}"
    assert "Egzoz Gazı" in fluid_row[3], f"Expected Egzoz Gazı in Shell column, got {fluid_row}"


def test_pdfs_have_no_raw_html_tags_and_embed_unicode_font():
    ctx = _sample_exhaust_oil_context(
        hot_is_tube=False,
        hot_label="Şaşırtma Yoğuşma İletim — T < 450 °C, ΔT, ε, η",
    )
    for fn in (generate_tema_datasheet_pdf, build_calculation_report_pdf):
        pdf = fn(ctx)
        assert pdf.startswith(b"%PDF-")
        assert b"DejaVuSans" in pdf, f"{fn.__name__} did not embed DejaVuSans Unicode font"
        streams = _extract_pdf_text_streams(pdf)
        for raw_tag in ("<b>", "</b>", "<font", "</font>"):
            assert raw_tag not in streams, f"{fn.__name__} leaked literal tag {raw_tag!r} into PDF stream"


def test_app_web_passes_hot_is_tube_and_tube_material_into_geometry():
    src = Path("app_web.py").read_text(encoding="utf-8")
    assert 'geom_dict["hot_is_tube"] = bool(hot_is_tube)' in src
    assert 'geom_dict["tube_material"] = tube_material' in src


def test_excel_computes_a_req_and_safe_margin_and_escapes_formulas():
    ctx = _sample_exhaust_oil_context(hot_is_tube=False, hot_label="=CMD|'/C calc'!A0")
    xlsx = export_calculation_excel(ctx)
    wb = openpyxl.load_workbook(io.BytesIO(xlsx), data_only=False)
    ws = wb["TEMA Hesap Föyü"]

    # Formula injection guard on fluid name
    hot_fluid_cell = next(
        ws.cell(row=r, column=2).value for r in range(1, 20) if ws.cell(row=r, column=1).value == "Sıcak Taraf"
    )
    assert str(hot_fluid_cell).startswith("'="), f"Fluid formula not neutralized: {hot_fluid_cell!r}"

    # Locate thermal performance rows
    rows = {ws.cell(row=r, column=1).value: r for r in range(1, ws.max_row + 1)}
    q_row = rows["Isı Yükü (Q)"]
    lmtd_row = rows["LMTD"]
    f_row = rows["Düzeltme Faktörü (F)"]
    u_row = rows["Toplam Isı Transfer Katsayısı (U)"]
    a_req_row = rows["Gerekli Isı Transfer Alanı (A_req)"]
    a_act_row = rows["Mevcut Isı Transfer Alanı (A_actual)"]
    margin_row = rows["Termal Aşım Oranı (Margin)"]

    a_req_val = ws.cell(row=a_req_row, column=2).value
    assert a_req_val != 0 and a_req_val != 0.0
    assert isinstance(a_req_val, str) and a_req_val.startswith("=IFERROR(")
    assert f"B{q_row}" in a_req_val
    assert f"B{u_row}" in a_req_val
    assert f"B{f_row}" in a_req_val
    assert f"B{lmtd_row}" in a_req_val

    margin_val = ws.cell(row=margin_row, column=2).value
    assert isinstance(margin_val, str) and margin_val.startswith(f"=IF(B{a_req_row}>0,")
    assert f"B{a_act_row}" in margin_val
    assert "MAX(0.001" not in margin_val


def test_updater_handles_none_digest_and_strict_hosts(tmp_path):
    import updater

    # Strict host validation: reject wildcard githubusercontent & path traversal
    for bad_url in (
        "https://raw.githubusercontent.com/org/repo/main/app.zip",
        f"https://github.com/{updater.GITHUB_REPO}/releases/../../evil/app.zip",
    ):
        with pytest.raises(updater.UpdaterError):
            updater._validate_download_url(bad_url)

    # GitHub API may return "digest": null (None)
    update_info = {
        "assets": [
            {
                "name": "HeatExchangerCalc-desktop.zip",
                "download_url": f"https://github.com/{updater.GITHUB_REPO}/releases/download/v2.0/HeatExchangerCalc-desktop.zip",
                "size": 4,
                "digest": None,
            }
        ]
    }
    resp = io.BytesIO(b"test")

    class _FakeResp:
        def __enter__(self):
            return resp

        def __exit__(self, *args):
            return False

    with patch("updater._open_download", return_value=_FakeResp()):
        result = updater.download_release_asset(update_info, str(tmp_path), app_kind="desktop")
    assert Path(result["path"]).read_bytes() == b"test"

    # Encoded traversal and untrusted redirect targets must be rejected
    with pytest.raises(updater.UpdaterError):
        updater._validate_download_url(f"https://github.com/{updater.GITHUB_REPO}/releases/%2e%2e/%2e%2e/evil/app.zip")
    handler = updater._SafeRedirectHandler()
    req = updater.urllib.request.Request(update_info["assets"][0]["download_url"])
    with pytest.raises(updater.UpdaterError):
        handler.redirect_request(req, None, 302, "Found", {}, "https://evil.example.com/app.zip")


def test_excel_sheet2_escapes_formulas_and_handles_none_methods():
    ctx = _sample_exhaust_oil_context()
    ctx["methods"] = None
    ctx["orc_data"] = {
        "pipe_dn_sel": "=HYPERLINK('http://evil')",
        "orc_fluid_sel": "+CMD|' /C calc'!A0",
        "oil_fluid_sel": "@SUM(1+1)",
        "boilers": [{"m_flue": 10.0, "T_flue_in": 400.0}],
    }
    xlsx = export_calculation_excel(ctx)
    wb = openpyxl.load_workbook(io.BytesIO(xlsx), data_only=False)
    ws_orc = wb["ORC & WHRU Tesis Verileri"]
    vals = {
        ws_orc.cell(row=r, column=1).value: ws_orc.cell(row=r, column=2).value for r in range(1, ws_orc.max_row + 1)
    }
    assert str(vals["Nominal Boru Çapı (DN)"]).startswith("'=")
    assert str(vals["ORC Çevrim Akışkanı"]).startswith("'+")
    assert str(vals["Termal Yağ Akışkanı"]).startswith("'@")
