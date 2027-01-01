"""Interactive SVG & Web Component for ORC & Thermal Oil Closed-Loop Plant Simulation.

Renders an interactive P&ID schematic with:
- Dynamic Scalable Waste Heat Recovery Boilers (1 to 5 Parallel WHRU Boilers)
- "+ WHRU Ekle" and "- WHRU Çıkar" controls & quick boiler count selectors (1..5)
- Hydraulic friction and manifold balancing calculations across all active boilers
- High-contrast Fluid Information Badges directly on/over fluid lines (Therminol 66, Cyclopentane, Flue gas, Cooling water)
- Cold oil distribution & hot oil collection manifolds
- Series Superheater + Preheater/Kettle Evaporator (Therminol 66 - Cyclopentane S&T)
- 3-Way Proportional Bypass Valve and Bypass Loop
- Thermal Oil Circulation Pump
- Cyclopentane ORC Power Loop (Turbine, Condenser, Feed Pump)
- Direct Click-to-Edit on equipment with synchronized slider & number inputs
- Real-time thermodynamic live updates
"""

import functools
import json

from fluids_db import OIL_LABELS, get_fluid_data, materialize_fluid_data


@functools.lru_cache(maxsize=1)
def _orc_turbine_tables() -> dict[str, dict]:
    """CoolProp real-fluid isentropic enthalpy drop tables [kJ/kg] for the browser ORC solver."""
    try:
        import CoolProp.CoolProp as CP
    except Exception:
        return {}
    pe_all = (0.8, 1.5, 2.5, 4.0, 6.0, 10.0, 14.0, 18.0, 24.0, 30.0, 36.0, 40.0)
    sat_p_all = (
        0.05,
        0.08,
        0.12,
        0.2,
        0.3,
        0.5,
        0.8,
        1.2,
        1.8,
        2.6,
        3.8,
        5.5,
        7.5,
        10.0,
        13.0,
        16.5,
        20.5,
        25.0,
        30.0,
        36.0,
        40.0,
    )
    pc_grid = [0.2, 0.4, 0.8, 1.5, 2.5, 4.0, 6.0]
    dt_grid = [0.0, 5.0, 15.0, 40.0, 100.0, 180.0, 250.0]
    tables: dict[str, dict] = {}
    for fluid in ("Cyclopentane", "n-Pentane", "Isopentane", "R245fa", "R1233zd(E)", "Toluene"):
        try:
            p_crit_bar = CP.PropsSI("Pcrit", fluid) / 1e5
            pe_grid = [p for p in pe_all if p < 0.96 * p_crit_bar]
            sat_p: list[float] = []
            sat_t: list[float] = []
            sat_hfg: list[float] = []
            sat_hl: list[float] = []
            sat_p_fluid = list(sat_p_all)
            for p_frac in (0.90, 0.95):
                p_hi = round(p_frac * p_crit_bar, 2)
                if p_hi > 0 and p_hi not in sat_p_fluid:
                    sat_p_fluid.append(p_hi)
            sat_p_fluid.sort()
            for ps in sat_p_fluid:
                if ps >= 0.96 * p_crit_bar:
                    continue
                try:
                    ps_pa = ps * 1e5
                    ts_k = CP.PropsSI("T", "P", ps_pa, "Q", 0, fluid)
                    hl_v = CP.PropsSI("H", "P", ps_pa, "Q", 0, fluid) / 1000.0
                    hv_v = CP.PropsSI("H", "P", ps_pa, "Q", 1, fluid) / 1000.0
                    sat_p.append(ps)
                    sat_t.append(round(ts_k - 273.15, 3))
                    sat_hl.append(round(hl_v, 3))
                    sat_hfg.append(round(max(0.0, hv_v - hl_v), 3))
                except Exception:
                    continue
            data: list[list[list[float]]] = []
            t2s_data: list[list[list[float]]] = []
            t2h_data: list[list[list[float]]] = []
            cpv_data: list[list[float]] = []
            tsat_row: list[float] = []
            for pe in pe_grid:
                pe_pa = pe * 1e5
                t_sat_k = CP.PropsSI("T", "P", pe_pa, "Q", 1, fluid)
                h_v_sat = CP.PropsSI("H", "P", pe_pa, "Q", 1, fluid)
                tsat_row.append(round(t_sat_k - 273.15, 2))
                cpv_row: list[float] = []
                for dts in dt_grid:
                    try:
                        if dts <= 0.0:
                            # 2 K chord avoids the divergent cp spike near the critical point at Q=1
                            h_sup_2 = CP.PropsSI("H", "P", pe_pa, "T", t_sat_k + 2.0, fluid)
                            cpv_val = (h_sup_2 - h_v_sat) / 2.0
                        else:
                            h_sup = CP.PropsSI("H", "P", pe_pa, "T", t_sat_k + dts, fluid)
                            cpv_val = (h_sup - h_v_sat) / dts
                        cpv_row.append(round(max(0.5, cpv_val / 1000.0), 4))
                    except Exception:
                        cpv_row.append(cpv_row[-1] if cpv_row else 1.7)
                cpv_data.append(cpv_row)
                pe_rows: list[list[float]] = []
                pe_t2s_rows: list[list[float]] = []
                pe_t2h_rows: list[list[float]] = []
                for pc in pc_grid:
                    pc_pa = pc * 1e5
                    try:
                        t_c_sat_c = CP.PropsSI("T", "P", pc_pa, "Q", 0, fluid) - 273.15
                    except Exception:
                        t_c_sat_c = -273.15
                    pc_rows: list[float] = []
                    pc_t2s_rows: list[float] = []
                    pc_t2h_rows: list[float] = []
                    for dts in dt_grid:
                        if pe <= pc:
                            pc_rows.append(0.0)
                            pc_t2s_rows.append(round(max(t_c_sat_c, t_sat_k - 273.15 + dts), 2))
                            pc_t2h_rows.append(round(max(t_c_sat_c, t_sat_k - 273.15 + dts), 2))
                            continue
                        try:
                            if dts <= 0.0:
                                h1 = h_v_sat
                                s1 = CP.PropsSI("S", "P", pe_pa, "Q", 1, fluid)
                            else:
                                t1_k = t_sat_k + dts
                                h1 = CP.PropsSI("H", "P", pe_pa, "T", t1_k, fluid)
                                s1 = CP.PropsSI("S", "P", pe_pa, "T", t1_k, fluid)
                            h2s = CP.PropsSI("H", "P", pc_pa, "S", s1, fluid)
                            t2s_c = CP.PropsSI("T", "P", pc_pa, "S", s1, fluid) - 273.15
                            t2h_c = CP.PropsSI("T", "P", pc_pa, "H", h1, fluid) - 273.15
                            pc_rows.append(round(max(0.0, (h1 - h2s) / 1000.0), 3))
                            pc_t2s_rows.append(round(max(t_c_sat_c, t2s_c), 2))
                            pc_t2h_rows.append(round(max(t_c_sat_c, t2h_c), 2))
                        except Exception:
                            pc_rows.append(pc_rows[-1] if pc_rows else 0.0)
                            pc_t2s_rows.append(pc_t2s_rows[-1] if pc_t2s_rows else round(max(0.0, t_c_sat_c), 2))
                            pc_t2h_rows.append(pc_t2h_rows[-1] if pc_t2h_rows else round(max(0.0, t_c_sat_c), 2))
                    pe_rows.append(pc_rows)
                    pe_t2s_rows.append(pc_t2s_rows)
                    pe_t2h_rows.append(pc_t2h_rows)
                data.append(pe_rows)
                t2s_data.append(pe_t2s_rows)
                t2h_data.append(pe_t2h_rows)
            tables[fluid] = {
                "pe": pe_grid,
                "pc": pc_grid,
                "dt": dt_grid,
                "dh": data,
                "t2s": t2s_data,
                "t2h": t2h_data,
                "cpv": cpv_data,
                "tsat": tsat_row,
                "sat": {"p": sat_p, "t": sat_t, "hfg": sat_hfg, "hl": sat_hl},
            }
        except Exception:
            continue
    return tables


def _oil_tables() -> dict[str, dict]:
    """Listedeki bütün yağların veritabanındaki özellikleri; canlı döngü bunları güncel sıcaklıkta okur."""
    t0, dt = 0.0, 20.0
    tables = {}
    for name, label in OIL_LABELS.items():
        oil = get_fluid_data(label)
        rows = [materialize_fluid_data(oil, t0 + i * dt) for i in range(21)]
        columns = {
            short: [float(f"{row[key]:.5g}") for row in rows]
            for short, key in (("rho", "density"), ("cp", "cp"), ("mu", "mu"), ("k", "k_cond"))
        }
        info = {"t_max": oil["t_max_c"], "grade": oil["data_grade"], "note": oil["data_note"]}
        if oil["t_film_max_c"]:
            info["t_film_max"] = oil["t_film_max_c"]
        tables[name] = {"t0": t0, "dt": dt, **columns, **info}
    return tables


def get_orc_schematic_html(initial_data: dict | None = None, live_link: bool = False) -> str:
    """Return self-contained HTML/CSS/JS for the interactive ORC plant schematic.

    With live_link the page runs as a Streamlit component: inputs arrive as render arguments and
    every edit is sent back to the app (see orc_live_link.py).
    """
    html_template = """<!DOCTYPE html>
<html lang="tr">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>ORC & Kızgın Yağ Canlı P&ID Şeması (1-5 Dinamik WHRU)</title>
  <script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>
  <script src="https://cdn.jsdelivr.net/npm/three@0.128.0/examples/js/controls/OrbitControls.js"></script>
  <style>
    :root {
      --bg: #f8fafc;
      --card: #ffffff;
      --border: #e2e8f0;
      --text: #0f172a;
      --muted: #64748b;
      --primary: #0f3a5d;
      --accent: #2563eb;
      --hot-red: #dc2626;
      --mid-orange: #ea580c;
      --ret-olive: #ca8a04;
      --cp-cyan: #0284c7;
      --cp-purple: #9333ea;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
    body { background: var(--bg); color: var(--text); padding: 0 12px 12px 12px; }
    .live-sticky-top {
      position: sticky;
      top: 0;
      z-index: 40;
      background: var(--bg);
      padding: 8px 0 6px 0;
      margin-bottom: 8px;
      border-bottom: 1px solid var(--border);
    }
    .kpi-bar {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
      gap: 8px;
      margin-bottom: 6px;
    }
    .kpi-card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 7px 8px;
      box-shadow: 0 1px 3px rgba(0,0,0,0.04);
      text-align: center;
    }
    .kpi-title { font-size: 11px; text-transform: uppercase; color: #475569; font-weight: 700; letter-spacing: 0.2px; }
    .kpi-value { font-size: 18px; font-weight: 800; color: var(--primary); margin-top: 2px; }
    .kpi-sub { font-size: 11px; color: #64748b; font-weight: 500; margin-top: 1px; }

    .main-grid {
      display: grid;
      grid-template-columns: minmax(0, 1fr) 390px;
      gap: 14px;
      align-items: start;
    }
    .schematic-scroll { overflow-x: auto; }
    @media (max-width: 1500px) and (min-width: 1121px) {
      .main-grid { grid-template-columns: minmax(0, 1fr) 340px; gap: 12px; }
    }
    /* Dar pencerede etiketler okunabilsin diye ayar paneli şemanın altına iner */
    @media (max-width: 1120px) {
      .main-grid { grid-template-columns: minmax(0, 1fr); }
      #schematic_svg { min-width: 960px; }
      /* Panel kendi içinde kayar: değer değiştirilirken şema ve 3D görünüm ekranda kalır */
      .main-grid .inspector-box { max-height: 40vh; overflow-y: auto; }
      #container_3d { height: 420px !important; }
    }
    .schematic-box {
      background: #ffffff;
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 12px;
      box-shadow: 0 2px 10px rgba(0,0,0,0.04);
      position: relative;
    }
    .mode-bar {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 0;
      background: #f1f5f9;
      padding: 6px 12px;
      border-radius: 8px;
      border: 1px solid #e2e8f0;
      flex-wrap: wrap;
      gap: 8px;
    }
    .mode-toggle-group {
      display: flex;
      gap: 6px;
      align-items: center;
      flex-wrap: wrap;
    }
    .btn-whru-action {
      padding: 5px 10px;
      font-size: 12px;
      font-weight: 700;
      border-radius: 6px;
      border: 1px solid #cbd5e1;
      cursor: pointer;
      transition: all 0.15s ease;
      display: inline-flex;
      align-items: center;
      gap: 4px;
    }
    .btn-whru-add {
      background: #ecfdf5;
      color: #065f46;
      border-color: #a7f3d0;
    }
    .btn-whru-add:hover {
      background: #10b981;
      color: #ffffff;
      border-color: #059669;
    }
    .btn-whru-del {
      background: #fef2f2;
      color: #991b1b;
      border-color: #fecaca;
    }
    .btn-whru-del:hover {
      background: #ef4444;
      color: #ffffff;
      border-color: #dc2626;
    }
    .mode-toggle-btn {
      padding: 5px 10px;
      font-size: 11.5px;
      font-weight: 700;
      border: 1px solid #cbd5e1;
      background: #ffffff;
      color: #334155;
      border-radius: 6px;
      cursor: pointer;
      transition: all 0.2s ease;
    }
    .mode-toggle-btn:hover {
      background: #e2e8f0;
    }
    .mode-toggle-btn.active {
      background: #0f3a5d;
      color: #ffffff;
      border-color: #0f3a5d;
      box-shadow: 0 1px 4px rgba(15, 58, 93, 0.25);
    }
    .btn-3d-cam {
      padding: 4px 8px;
      font-size: 11px;
      font-weight: 700;
      color: #e2e8f0;
      background: rgba(30, 41, 59, 0.9);
      border: 1px solid rgba(71, 85, 105, 0.8);
      border-radius: 5px;
      cursor: pointer;
      transition: all 0.15s ease;
    }
    .btn-3d-cam:hover {
      background: #0284c7;
      color: #ffffff;
      border-color: #38bdf8;
    }
    .badge-hydraulics {
      font-size: 11px;
      font-weight: 700;
      color: #1e293b;
      background: #ffffff;
      padding: 5px 10px;
      border-radius: 6px;
      border: 1px solid #cbd5e1;
    }

    .power-balance-bar {
      background: #f8fafc;
      border: 1px solid #cbd5e1;
      border-radius: 8px;
      padding: 5px 12px;
      margin-bottom: 6px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      flex-wrap: wrap;
      box-shadow: 0 1px 3px rgba(0,0,0,0.03);
    }
    .pwr-item {
      display: flex;
      align-items: center;
      gap: 6px;
      font-size: 12px;
      font-weight: 600;
    }
    .pwr-label {
      color: #475569;
      font-size: 11.5px;
      font-weight: 700;
    }
    .pwr-val {
      font-size: 13.5px;
      font-weight: 800;
      color: #0f172a;
    }
    .pwr-sign {
      font-size: 16px;
      font-weight: 800;
      color: #94a3b8;
    }
    .pwr-group {
      display: flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
    }
    .pwr-consume-total {
      color: #dc2626;
      margin-right: 4px;
    }
    .pwr-chips {
      display: flex;
      gap: 6px;
      align-items: center;
      flex-wrap: wrap;
    }
    .pwr-chip {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      background: #ffffff;
      border: 1px solid #cbd5e1;
      border-radius: 5px;
      padding: 2px 7px;
      font-size: 11px;
      font-weight: 600;
      color: #334155;
      cursor: pointer;
      transition: all 0.15s ease;
    }
    .pwr-chip:hover {
      background: #e2e8f0;
      border-color: #94a3b8;
    }
    .pwr-chip b {
      color: #0f172a;
    }
    .pwr-net-val {
      color: #16a34a;
      font-size: 14.5px;
    }
    .mini-info-btn {
      background: transparent;
      border: none;
      cursor: pointer;
      font-size: 11.5px;
      padding: 0 2px;
      opacity: 0.75;
      transition: opacity 0.15s;
    }
    .mini-info-btn:hover {
      opacity: 1;
      transform: scale(1.15);
    }

    .inspector-box {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 14px;
      box-shadow: 0 4px 14px rgba(0,0,0,0.05);
      display: flex;
      flex-direction: column;
      gap: 10px;
      max-height: calc(100vh - 195px);
      min-height: 440px;
      overflow-y: auto;
    }
    .inspector-header {
      border-bottom: 1px solid var(--border);
      padding-bottom: 10px;
    }
    .inspector-header h3 { font-size: 16px; color: var(--primary); display: flex; align-items: center; gap: 8px; font-weight: 800; }
    .inspector-header p { font-size: 12.5px; color: #475569; margin-top: 4px; line-height: 1.45; font-weight: 500; }

    .param-group {
      background: #f8fafc;
      border: 1px solid #e2e8f0;
      border-radius: 8px;
      padding: 10px 12px;
      margin-bottom: 10px;
      transition: all 0.15s ease;
    }
    .param-group:hover {
      border-color: #cbd5e1;
      background: #f1f5f9;
    }
    .param-group:focus-within {
      border-color: #2563eb;
      background: #ffffff;
      box-shadow: 0 0 0 2px rgba(37,99,235,0.15);
    }
    .param-title {
      font-size: 12.5px;
      font-weight: 700;
      color: #1e293b;
      margin-bottom: 6px;
      display: flex;
      justify-content: space-between;
      align-items: center;
    }
    .param-controls-row {
      display: grid;
      grid-template-columns: 1fr 126px;
      gap: 10px;
      align-items: center;
    }
    .param-slider {
      width: 100%;
      height: 6px;
      accent-color: #2563eb;
      cursor: pointer;
    }
    .param-num-wrap {
      display: flex;
      align-items: center;
      background: #ffffff;
      border: 1px solid #cbd5e1;
      border-radius: 6px;
      padding: 3px 6px;
      box-shadow: inset 0 1px 2px rgba(0,0,0,0.04);
      transition: border-color 0.15s, box-shadow 0.15s;
    }
    .param-num-wrap:focus-within {
      border-color: #2563eb;
      box-shadow: 0 0 0 2px rgba(37,99,235,0.15);
    }
    .param-num-input {
      width: 100%;
      border: none;
      background: transparent;
      font-size: 13.5px;
      font-weight: 700;
      color: #0f172a;
      text-align: right;
      padding: 2px 2px;
      outline: none;
      -moz-appearance: textfield;
    }
    .param-num-input::-webkit-outer-spin-button,
    .param-num-input::-webkit-inner-spin-button {
      -webkit-appearance: none;
      margin: 0;
    }
    .param-unit-badge {
      font-size: 11.5px;
      font-weight: 700;
      color: #475569;
      margin-left: 4px;
      user-select: none;
      white-space: nowrap;
    }

    .equipment-node { cursor: pointer; transition: transform 0.15s ease, filter 0.15s ease; }
    .equipment-node:hover { filter: drop-shadow(0 0 6px rgba(37, 99, 235, 0.45)); }
    .equipment-node.active { filter: drop-shadow(0 0 8px rgba(220, 38, 38, 0.65)); }

    .pipe-line { fill: none; stroke-linecap: round; transition: stroke 0.3s ease, stroke-width 0.3s ease; }
    .pipe-flow {
      stroke-dasharray: 6, 8;
      animation: flowAnim 1.2s linear infinite; /* duration follows the mass flow, see refreshFlowView */
      marker-end: url(#flowArrow);
    }
    .pipe-hit { fill: none; stroke: transparent; stroke-width: 16; pointer-events: stroke; cursor: pointer; }
    .flow-off { opacity: 0.12 !important; }
    .flow-off.pipe-flow, .flow-off .pipe-flow { visibility: hidden; }
    .oil-table { width: 100%; margin-top: 8px; border-collapse: collapse; font-size: 11px; font-variant-numeric: tabular-nums; color: #0f172a; }
    .oil-table caption { text-align: left; font-weight: 700; color: #0f3a5d; padding-bottom: 4px; }
    .oil-table th, .oil-table td { padding: 3px 2px; text-align: right; font-weight: 500; border-bottom: 1px solid #e2e8f0; }
    .oil-table th:first-child { text-align: left; }
    .oil-table thead th { color: #475569; }
    .oil-table tfoot th, .oil-table tfoot td { font-weight: 700; border-bottom: none; }
    #hud_3d_content .oil-table, #hud_3d_content .oil-table caption, #hud_3d_content .oil-table thead th { color: inherit; }
    .oil-note { margin: 6px 0 0 0; font-size: 11px; color: #475569; line-height: 1.4; }
    .flow-bar { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; margin: 0 0 8px 0; font-size: 12px; color: #475569; }
    .flow-bar button { font: inherit; font-weight: 600; padding: 2px 10px; border: 1px solid #94a3b8; border-radius: 12px; background: #ffffff; color: #0f172a; cursor: pointer; }
    .flow-bar select { font: inherit; padding: 2px 6px; border: 1px solid #94a3b8; border-radius: 5px; background: #ffffff; color: #0f172a; cursor: pointer; }
    .flow-chip::before { content: ""; display: inline-block; width: 9px; height: 9px; margin-right: 6px; border-radius: 50%; background: var(--fluid); }
    .flow-chip[aria-pressed="false"] { background: #e2e8f0; color: #475569; text-decoration: line-through; }
    .flow-chip[aria-pressed="false"]::before { background: transparent; box-shadow: inset 0 0 0 2px var(--fluid); }
    @keyframes flowAnim {
      from { stroke-dashoffset: 28; }
      to { stroke-dashoffset: 0; }
    }

    .pipe-clickable {
      cursor: pointer;
      pointer-events: stroke;
      transition: stroke-width 0.15s ease, filter 0.15s ease, stroke 0.15s ease;
    }
    .pipe-clickable:hover, .pipe-clickable:has(+ .pipe-hit:hover) {
      stroke-width: 8px !important;
      filter: drop-shadow(0 0 6px #0284c7) !important;
    }
    .pipe-clickable.active {
      stroke-width: 8.5px !important;
      stroke: #2563eb !important;
      filter: drop-shadow(0 0 10px #2563eb) !important;
    }

    .insp-section-header {
      font-size: 11px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.3px;
      padding: 5px 8px;
      border-radius: 4px;
      margin: 10px 0 6px 0;
      background: #f1f5f9;
      color: #0f3a5d;
      border-left: 3px solid #0284c7;
      display: flex;
      align-items: center;
      justify-content: space-between;
    }
    .insp-section-header.hot { border-left-color: #dc2626; color: #991b1b; background: #fef2f2; }
    .insp-section-header.oil { border-left-color: #ea580c; color: #9a3412; background: #fff7ed; }
    .insp-section-header.cold { border-left-color: #0284c7; color: #0369a1; background: #f0f9ff; }
    .insp-section-header.orc { border-left-color: #9333ea; color: #6b21a8; background: #faf5ff; }

    .param-select {
      width: 100%;
      padding: 6px 10px;
      background: #ffffff;
      border: 1px solid #cbd5e1;
      border-radius: 6px;
      font-size: 12px;
      font-weight: 600;
      color: #0f172a;
      outline: none;
      cursor: pointer;
      transition: border-color 0.15s ease;
    }
    .param-select:focus {
      border-color: #2563eb;
      box-shadow: 0 0 0 2px rgba(37,99,235,0.15);
    }

    .balance-warning-box {
      background: #fef2f2;
      border: 1px solid #fecaca;
      color: #991b1b;
      padding: 8px 10px;
      border-radius: 6px;
      font-size: 11px;
      line-height: 1.45;
      margin: 8px 0;
    }
    .btn-balance-action {
      margin-top: 6px;
      width: 100%;
      padding: 6px 10px;
      background: #ef4444;
      color: #ffffff;
      border: none;
      border-radius: 5px;
      font-size: 11px;
      font-weight: 700;
      cursor: pointer;
      transition: all 0.15s ease;
    }
    .btn-balance-action:hover {
      background: #dc2626;
    }

    .flue-gas-box {
      background: #f8fafc;
      border: 1px solid #e2e8f0;
      border-radius: 8px;
      padding: 10px;
      margin: 10px 0;
    }
    .flue-gas-preset-row {
      display: flex;
      gap: 6px;
      margin: 8px 0;
      flex-wrap: wrap;
    }
    .btn-preset {
      flex: 1 1 calc(50% - 6px);
      padding: 5px 8px;
      background: #ffffff;
      border: 1px solid #cbd5e1;
      border-radius: 5px;
      font-size: 11px;
      font-weight: 600;
      color: #334155;
      cursor: pointer;
      text-align: center;
      transition: all 0.15s ease;
    }
    .btn-preset:hover {
      background: #f1f5f9;
      border-color: #94a3b8;
    }
    .btn-preset.active {
      background: #fee2e2;
      border-color: #ef4444;
      color: #991b1b;
      font-weight: 700;
    }
    details.insp-advanced {
      margin-top: 10px;
      border: 1px solid #cbd5e1;
      border-radius: 7px;
      background: #f8fafc;
      padding: 6px 10px;
    }
    details.insp-advanced > summary {
      cursor: pointer;
      font-size: 11.5px;
      font-weight: 700;
      color: #0f3a5d;
      list-style: none;
      display: flex;
      align-items: center;
      justify-content: space-between;
      user-select: none;
    }
    details.insp-advanced > summary::-webkit-details-marker { display: none; }
    details.insp-advanced > summary::after {
      content: "▸";
      font-size: 12px;
      color: #64748b;
      transition: transform 0.15s ease;
    }
    details.insp-advanced[open] > summary::after { transform: rotate(90deg); }
    details.insp-advanced > .insp-advanced-body {
      margin-top: 8px;
      padding-top: 8px;
      border-top: 1px solid #e2e8f0;
    }
    .basis-toggle-row {
      display: flex;
      gap: 6px;
      margin-bottom: 8px;
    }
    .btn-basis {
      flex: 1;
      padding: 4px 6px;
      background: #ffffff;
      border: 1px solid #cbd5e1;
      border-radius: 4px;
      font-size: 10.5px;
      font-weight: 600;
      color: #475569;
      cursor: pointer;
      transition: all 0.15s ease;
    }
    .btn-basis.active {
      background: #e0f2fe;
      border-color: #0284c7;
      color: #0369a1;
      font-weight: 700;
    }
    .flue-comp-grid {
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 6px;
      margin: 8px 0;
    }
    .flue-comp-cell {
      background: #ffffff;
      border: 1px solid #e2e8f0;
      border-radius: 5px;
      padding: 4px 6px;
      display: flex;
      align-items: center;
      justify-content: space-between;
    }
    .flue-comp-label {
      font-size: 10.5px;
      font-weight: 600;
      color: #334155;
    }
    .flue-comp-input {
      width: 52px;
      padding: 3px 5px;
      font-size: 11px;
      text-align: right;
      border: 1px solid #cbd5e1;
      border-radius: 4px;
    }
    .badge-auto {
      background: #dcfce7;
      color: #166534;
      border: 1px solid #bbf7d0;
      padding: 2px 6px;
      border-radius: 4px;
      font-size: 10px;
      font-weight: 600;
    }
    .badge-manual {
      background: #fef3c7;
      color: #92400e;
      border: 1px solid #fde68a;
      padding: 2px 6px;
      border-radius: 4px;
      font-size: 10px;
      font-weight: 600;
    }

    .pipe-tab-group {
      display: flex;
      gap: 4px;
      margin-bottom: 10px;
      flex-wrap: wrap;
    }
    .pipe-tab-btn {
      flex: 1;
      min-width: 70px;
      padding: 5px 4px;
      font-size: 10.5px;
      font-weight: 700;
      border: 1px solid #cbd5e1;
      background: #ffffff;
      color: #475569;
      border-radius: 5px;
      cursor: pointer;
      text-align: center;
      transition: all 0.15s ease;
    }
    .pipe-tab-btn:hover { background: #f1f5f9; }
    .pipe-tab-btn.active {
      background: #0f3a5d;
      color: #ffffff;
      border-color: #0f3a5d;
    }

    .preset-btn-group {
      display: flex;
      flex-direction: column;
      gap: 6px;
      margin-top: 8px;
    }
    .preset-btn {
      width: 100%;
      padding: 8px 6px;
      border: 1px solid var(--border);
      background: #f8fafc;
      border-radius: 8px;
      font-size: 11px;
      font-weight: 600;
      color: #334155;
      cursor: pointer;
      transition: all 0.2s ease;
      box-shadow: 0 1px 2px rgba(0,0,0,0.03);
      text-align: center;
    }
    .preset-btn:hover {
      background: #0f3a5d;
      color: #ffffff;
      border-color: #0f3a5d;
      box-shadow: 0 2px 6px rgba(15, 58, 93, 0.2);
    }

    .whru2-element, .whru3-element, .whru4-element, .whru5-element {
      transition: opacity 0.3s ease, transform 0.3s ease;
    }

    /* Fluid Line Information Badges */
    .fluid-badge rect {
      fill: #ffffff;
      stroke-width: 1.2;
      filter: drop-shadow(0 1px 3px rgba(0,0,0,0.12));
    }
    .fluid-badge text { font-size: 13px; font-weight: 700; }
    .fluid-badge .fluid-badge-sub { font-size: 10.5px; font-weight: 600; }

    /* Before/after tags of the last edit */
    .change-bar { display: flex; align-items: center; gap: 10px; margin: 0 0 8px 0; padding: 5px 10px; background: #eff6ff; border: 1px solid #bfdbfe; border-radius: 6px; font-size: 12px; color: #0f172a; }
    .change-bar #change_summary { flex: 1; font-weight: 600; }
    .change-bar label { color: #475569; white-space: nowrap; }
    .change-bar select, .change-bar button { font: inherit; padding: 2px 6px; border: 1px solid #94a3b8; border-radius: 5px; background: #ffffff; color: #0f172a; cursor: pointer; }
    .delta-tag { pointer-events: none; }
    .delta-tag rect { fill: #1e3a8a; stroke: #ffffff; stroke-width: 1; }
    .delta-tag text { fill: #ffffff; font-size: 10px; font-weight: 700; }
    .change-pulse { animation: changePulse 1s ease-out var(--change-delay, 0ms); }
    @keyframes changePulse {
      0%, 100% { filter: drop-shadow(0 0 0 rgba(37, 99, 235, 0)); }
      35% { filter: drop-shadow(0 0 9px rgba(37, 99, 235, 0.95)); }
    }
    @media (prefers-reduced-motion: reduce) {
      .change-pulse, .pipe-flow, .modal-card { animation: none !important; }
      *, *::before, *::after { transition-duration: 0.01ms !important; }
    }

    /* KPI Info Buttons & Modal */
    .kpi-title-wrap {
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 5px;
    }
    .kpi-info-btn {
      background: none;
      border: none;
      cursor: pointer;
      font-size: 12px;
      color: #94a3b8;
      padding: 1px 3px;
      border-radius: 4px;
      line-height: 1;
      transition: all 0.15s ease;
    }
    .kpi-info-btn:hover {
      color: #0f172a;
      background: #e2e8f0;
      transform: scale(1.1);
    }
    .modal-backdrop {
      display: none;
      position: fixed;
      top: 0; left: 0; right: 0; bottom: 0;
      background: rgba(15, 23, 42, 0.6);
      z-index: 99999;
      align-items: center;
      justify-content: center;
      padding: 16px;
      backdrop-filter: blur(2px);
    }
    .modal-content {
      background: #ffffff;
      border-radius: 12px;
      box-shadow: 0 20px 25px -5px rgba(0, 0, 0, 0.25);
      max-width: 540px;
      width: 100%;
      border: 1px solid #cbd5e1;
      overflow: hidden;
      animation: modalFadeIn 0.18s ease-out;
    }
    @keyframes modalFadeIn {
      from { opacity: 0; transform: scale(0.96); }
      to { opacity: 1; transform: scale(1.0); }
    }
    .modal-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding: 14px 18px;
      border-bottom: 1px solid #e2e8f0;
      background: #f8fafc;
    }
    .modal-close {
      background: none;
      border: none;
      font-size: 22px;
      line-height: 1;
      cursor: pointer;
      color: #64748b;
      padding: 2px 6px;
      border-radius: 4px;
    }
    .modal-close:hover {
      color: #0f172a;
      background: #e2e8f0;
    }
    .modal-body {
      padding: 18px 20px;
      font-size: 13px;
      line-height: 1.6;
      color: #334155;
    }
    .modal-formula {
      background: #f1f5f9;
      padding: 9px 13px;
      border-radius: 6px;
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      font-size: 12px;
      color: #0f3a5d;
      margin: 8px 0 12px 0;
      border-left: 3px solid #2563eb;
    }
  </style>
</head>
<body>

  <div class="live-sticky-top">
  <!-- Top KPI Dashboard -->
  <div class="kpi-bar">
    <div class="kpi-card" style="border-top: 3px solid #dc2626;">
      <div class="kpi-title kpi-title-wrap">
        <span>🔥 Toplam Kazan Yükü</span>
        <button class="kpi-info-btn" onclick="showKpiInfo('q_boiler')" title="Hesaplama formülü ve mühendislik detayı">ℹ️</button>
      </div>
      <div class="kpi-value" id="kpi_q_boiler">4,280 kW</div>
      <div class="kpi-sub" id="kpi_boiler_sub">2 Kazan (Paralel)</div>
    </div>
    <div class="kpi-card" style="border-top: 3px solid #16a34a;">
      <div class="kpi-title kpi-title-wrap">
        <span>⚡ Net ORC Gücü</span>
        <button class="kpi-info-btn" onclick="showKpiInfo('w_net')" title="Hesaplama formülü ve mühendislik detayı">ℹ️</button>
      </div>
      <div class="kpi-value" id="kpi_w_net" style="color:#16a34a;">765 kW</div>
      <div class="kpi-sub" id="kpi_w_net_sub">Brüt: 832 kW | İç Tüketim: 67 kW</div>
    </div>
    <div class="kpi-card" style="border-top: 3px solid #ea580c;">
      <div class="kpi-title kpi-title-wrap">
        <span>🔄 ORC Isı Girişi</span>
        <button class="kpi-info-btn" onclick="showKpiInfo('q_orc')" title="Hesaplama formülü ve mühendislik detayı">ℹ️</button>
      </div>
      <div class="kpi-value" id="kpi_q_orc">3,950 kW</div>
      <div class="kpi-sub" id="kpi_q_orc_sub">Süperheater + Evaporatör + Ön Isıtıcı</div>
    </div>
    <div class="kpi-card" style="border-top: 3px solid #9333ea;">
      <div class="kpi-title kpi-title-wrap">
        <span>📊 Tesis Isıl Verimi</span>
        <button class="kpi-info-btn" onclick="showKpiInfo('plant_eff')" title="Hesaplama formülü ve mühendislik detayı">ℹ️</button>
      </div>
      <div class="kpi-value" id="kpi_plant_eff">%17.9</div>
      <div class="kpi-sub">Net Elektrik / Toplam Q</div>
    </div>
    <div class="kpi-card" style="border-top: 3px solid #d97706;">
      <div class="kpi-title kpi-title-wrap">
        <span>🔀 By-Pass Durumu</span>
        <button class="kpi-info-btn" onclick="showKpiInfo('bypass')" title="Hesaplama formülü ve mühendislik detayı">ℹ️</button>
      </div>
      <div class="kpi-value" id="kpi_bypass" style="color:#d97706;">%0 (Kapalı)</div>
      <div class="kpi-sub" id="kpi_bypass_flow">0.0 kg/s yağı by-pass</div>
    </div>
    <div class="kpi-card" id="card_pinch" style="border-top: 3px solid #0284c7;">
      <div class="kpi-title kpi-title-wrap">
        <span>📐 Pinch Yaklaşımı (ΔT)</span>
        <button class="kpi-info-btn" onclick="showKpiInfo('pinch')" title="Hesaplama formülü ve mühendislik detayı">ℹ️</button>
      </div>
      <div class="kpi-value" id="kpi_pinch" style="color:#0284c7;">50.7 °C</div>
      <div class="kpi-sub" id="kpi_pinch_sub">✅ Normal / Güvenli</div>
    </div>
  </div>

  <!-- Electrical Power & Parasitic Consumption Balance Strip -->
  <div class="power-balance-bar">
    <div class="pwr-item pwr-gross">
      <span class="pwr-label">⚡ Brüt Türbin Üretimi (W_türbin):</span>
      <b class="pwr-val" id="pwr_w_turb">832 kW</b>
      <button class="mini-info-btn" onclick="showKpiInfo('w_turb')" title="Türbin brüt üretim hesaplama formülü">ℹ️</button>
    </div>
    <div class="pwr-sign">−</div>
    <div class="pwr-group">
      <span class="pwr-label" style="color:#b91c1c;">🔌 Toplam İç Tüketim:</span>
      <b class="pwr-val pwr-consume-total" id="pwr_w_parasitic_total">67.2 kW</b>
      <div class="pwr-chips">
        <span class="pwr-chip" onclick="showKpiInfo('pump_oil_power')" title="Kızgın yağ sirkülasyon pompası tüketimi ve formülü">
          🔄 Yağ Pompası: <b id="pwr_w_oil_pump">41.8 kW</b> <button class="mini-info-btn" onclick="showKpiInfo('pump_oil_power'); event.stopPropagation();">ℹ️</button>
        </span>
        <span class="pwr-chip" onclick="showKpiInfo('cp_pump_power')" title="Siklopentan sıvı besleme pompası tüketimi ve formülü">
          💧 CP Besleme Pompası: <b id="pwr_w_cp_pump">18.2 kW</b> <button class="mini-info-btn" onclick="showKpiInfo('cp_pump_power'); event.stopPropagation();">ℹ️</button>
        </span>
        <span class="pwr-chip" onclick="showKpiInfo('cond_power')" title="Kondenser aksiyal fan veya kule pompası tüketimi">
          <span id="pwr_lbl_cond_type">💨 ACC Fanı:</span> <b id="pwr_w_cond">7.2 kW</b> <button class="mini-info-btn" onclick="showKpiInfo('cond_power'); event.stopPropagation();">ℹ️</button>
        </span>
      </div>
    </div>
    <div class="pwr-sign">=</div>
    <div class="pwr-item pwr-net">
      <span class="pwr-label" style="color:#15803d;">⚡ Net Tesis Gücü (W_net):</span>
      <b class="pwr-val pwr-net-val" id="pwr_w_net">765 kW</b>
      <button class="mini-info-btn" onclick="showKpiInfo('w_net')" title="Net güç formülü">ℹ️</button>
    </div>
  </div>

  <!-- Mode & WHRU Scaler Bar (Pinned with KPI cards) -->
  <div class="mode-bar">
    <div class="mode-toggle-group">
      <!-- View Switcher (2D P&ID <-> 3D Digital Twin) -->
      <div style="display: flex; gap: 4px; margin-right: 10px; background: #e2e8f0; padding: 2px 4px; border-radius: 7px;">
        <button type="button" id="btn_view_2d" class="mode-toggle-btn active" aria-pressed="true" style="font-size: 11.5px; padding: 4px 9px;" onclick="switchViewMode('2d')">📐 2D P&ID Şema</button>
        <button type="button" id="btn_view_3d" class="mode-toggle-btn" aria-pressed="false" style="font-size: 11.5px; padding: 4px 9px;" onclick="switchViewMode('3d')">🌐 3D Dijital İkiz</button>
      </div>

      <span style="font-size: 12px; font-weight: 700; color: #1e293b;">🏭 Atık Isı Kazanları (WHRU):</span>
      <button id="btn_remove_whru" class="btn-whru-action btn-whru-del" onclick="changeBoilerCount(-1)" title="Bir kazan eksilt">➖ WHRU Çıkar</button>
      <button id="btn_add_whru" class="btn-whru-action btn-whru-add" onclick="changeBoilerCount(1)" title="Bir kazan ekle">➕ WHRU Ekle</button>
      <span style="font-size: 11px; color:#64748b; margin: 0 4px;">|</span>
      <button id="btn_mode_single" class="mode-toggle-btn" onclick="setBoilerCount(1)">1</button>
      <button id="btn_mode_dual" class="mode-toggle-btn active" onclick="setBoilerCount(2)">2</button>
      <button id="btn_mode_3" class="mode-toggle-btn" onclick="setBoilerCount(3)">3</button>
      <button id="btn_mode_4" class="mode-toggle-btn" onclick="setBoilerCount(4)">4</button>
      <button id="btn_mode_5" class="mode-toggle-btn" onclick="setBoilerCount(5)">5</button>
      <span id="lbl_whru_count" style="font-size: 11.5px; font-weight: 700; color: #0f3a5d; margin-left: 6px;">(2 Adet Aktif)</span>
      <span style="font-size: 11px; color:#64748b; margin: 0 6px;">|</span>
      <span style="font-size: 11.5px; font-weight: 700; color: #1e293b;">❄️ Kondenser:</span>
      <button id="btn_cond_mode_air" class="mode-toggle-btn active" style="font-size: 11px; padding: 3px 8px;" onclick="setCondenserType('air')" title="Hava Soğutmalı Kondenser (A-Frame ACC)">💨 ACC (Hava)</button>
      <button id="btn_cond_mode_water" class="mode-toggle-btn" style="font-size: 11px; padding: 3px 8px;" onclick="setCondenserType('water')" title="Su Soğutmalı Yüzey Kondenseri & Soğutma Kulesi">💧 Kule (Su)</button>
      <span style="font-size: 11px; color:#64748b; margin: 0 6px;">|</span>
      <button id="btn_recup_toggle" class="mode-toggle-btn" style="font-size: 11px; padding: 3px 8px;" onclick="setRecuperatorToggle(!state.enable_recuperator)" title="Reküperatör (HE-9302) iç ısı geri kazanımını aç / kapat">🔄 Reküperatör: Kapalı</button>
    </div>
    <div style="display: flex; align-items: center; gap: 8px;">
      <div id="badge_oil_temp" class="badge-hydraulics" role="alert" style="display:none; color:#b91c1c; border-color:#dc2626; background:#fef2f2;"></div>
      <div id="badge_condenser" class="badge-hydraulics" role="alert" style="display:none; color:#b91c1c; border-color:#dc2626; background:#fef2f2;"></div>
      <div id="badge_balance" class="badge-hydraulics" role="status"></div>
      <div id="badge_hydraulics" class="badge-hydraulics">
        ⚖️ Hidrolik: Dengeli (ΔP = 0.35 bar)
      </div>
      <button id="btn_export_json" class="btn-whru-action" style="background:#0284c7; color:#ffffff; border-color:#0284c7; font-weight:600; padding:4px 9px; font-size:11.5px; border-radius:6px; cursor:pointer;" onclick="exportSimulationJSON()" title="Mevcut tesis ve simülasyon parametrelerini JSON veri paketi olarak indir">
        📥 JSON İndir
      </button>
    </div>
  </div>
  </div>

  <!-- KPI Info Modal Dialog -->
  <div id="kpi_modal" class="modal-backdrop" onclick="closeKpiModal(event)">
    <div class="modal-content" onclick="event.stopPropagation()">
      <div class="modal-header">
        <h3 id="modal_title" style="font-size:15px; font-weight:700; color:#0f172a; margin:0;">Hesaplama Detayı</h3>
        <button class="modal-close" onclick="closeKpiModal()">&times;</button>
      </div>
      <div id="modal_body" class="modal-body"></div>
    </div>
  </div>

  <div class="main-grid">
    <!-- SVG Interactive Schematic Canvas (1520 x 620 Expanded ViewBox) -->
    <div class="schematic-box">

      <div class="change-bar">
        <span id="change_summary"></span>
        <label for="sel_change_ref">Karşılaştır:</label>
        <select id="sel_change_ref" onchange="setChangeReference(this.value)">
          <option value="previous">Önceki durum</option>
          <option value="design">Tasarım noktası</option>
        </select>
        <button type="button" id="btn_change_clear" onclick="clearChange()">Temizle</button>
      </div>
      <div class="flow-bar" role="group" aria-label="Birimler">
        <span>Birimler:</span>
        <label>Sıcaklık <select id="sel_unit_t" onchange="setUnit('t', this.value)"></select></label>
        <label>Basınç <select id="sel_unit_p" onchange="setUnit('p', this.value)"></select></label>
        <label>Debi <select id="sel_unit_m" onchange="setUnit('m', this.value)"></select></label>
      </div>
      <div class="flow-bar" role="group" aria-label="Gösterilen akışlar">
        <span>Akışlar:</span>
        <button type="button" class="flow-chip" data-fluid="oil" aria-pressed="true" style="--fluid:#dc2626" onclick="toggleFluid('oil')">Yağ</button>
        <button type="button" class="flow-chip" data-fluid="vapour" aria-pressed="true" style="--fluid:#9333ea" onclick="toggleFluid('vapour')">Buhar</button>
        <button type="button" class="flow-chip" data-fluid="liquid" aria-pressed="true" style="--fluid:#0891b2" onclick="toggleFluid('liquid')">Sıvı</button>
        <button type="button" class="flow-chip" data-fluid="coolant" aria-pressed="true" style="--fluid:#2563eb" onclick="toggleFluid('coolant')">Soğutma havası / suyu</button>
        <button type="button" id="btn_flow_all" style="display:none" onclick="focusFluid(null)">Tümünü göster</button>
        <span id="svg_zoom_controls" style="margin-left:auto; display:inline-flex; gap:4px; align-items:center;">
          <button type="button" onclick="zoomSchematic(0.8)" title="Yakınlaştır" aria-label="Şemayı yakınlaştır">+</button>
          <button type="button" onclick="zoomSchematic(1.25)" title="Uzaklaştır" aria-label="Şemayı uzaklaştır">−</button>
          <button type="button" onclick="resetSchematicView()" title="Sıfırla" aria-label="Şema görünümünü sıfırla">⟲</button>
        </span>
        <span>Boruya tıklayınca yalnız o akışkan kalır.</span>
      </div>

      <div class="schematic-scroll" tabindex="0" role="region" aria-label="P&amp;ID şeması">
      <svg id="schematic_svg" viewBox="0 0 1520 620" style="width: 100%; height: auto;">
        <defs>
          <linearGradient id="gradBoiler1" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#fee2e2"/><stop offset="100%" stop-color="#fecaca"/></linearGradient>
          <linearGradient id="gradBoiler2" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#ffedd5"/><stop offset="100%" stop-color="#fed7aa"/></linearGradient>
          <linearGradient id="gradBoiler3" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#fef3c7"/><stop offset="100%" stop-color="#fde68a"/></linearGradient>
          <linearGradient id="gradBoiler4" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#e0e7ff"/><stop offset="100%" stop-color="#c7d2fe"/></linearGradient>
          <linearGradient id="gradBoiler5" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#f3e8ff"/><stop offset="100%" stop-color="#e9d5ff"/></linearGradient>
          <linearGradient id="gradSH" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#ffedd5"/><stop offset="100%" stop-color="#fed7aa"/></linearGradient>
          <linearGradient id="gradPH" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#fef9c3"/><stop offset="100%" stop-color="#fef08a"/></linearGradient>
          <linearGradient id="gradPump" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#e2e8f0"/><stop offset="100%" stop-color="#cbd5e1"/></linearGradient>
          <linearGradient id="gradCond" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#e0f2fe"/><stop offset="100%" stop-color="#bae6fd"/></linearGradient>
          <linearGradient id="gradCPPump" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#ede9fe"/><stop offset="100%" stop-color="#ddd6fe"/></linearGradient>
          <marker id="flowArrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="13" markerHeight="13" markerUnits="userSpaceOnUse" orient="auto">
            <path d="M 1 1 L 9 5 L 1 9 z" fill="#ffffff" stroke="#0f172a" stroke-width="1.4" stroke-linejoin="round"/>
          </marker>
          <filter id="shadow" x="-5%" y="-5%" width="110%" height="110%">
            <feDropShadow dx="0" dy="2" stdDeviation="2" flood-opacity="0.12"/>
          </filter>
        </defs>

        <!-- ================= PIPELINES (Background Layer) ================= -->

        <!-- 1. Flue Gas Ducts for Boilers 1..5 -->
        <!-- WHRU-1 Ducts -->
        <g id="duct_fg1">
          <path d="M 40 45 L 105 45 L 105 105" stroke="#475569" stroke-width="7" fill="none"/>
          <path d="M 105 245 L 105 315 L 40 315" stroke="#64748b" stroke-width="7" fill="none"/>
        </g>
        <!-- WHRU-2 Ducts (Dynamic) -->
        <g id="duct_fg2" class="whru2-element">
          <path d="M 155 45 L 215 45 L 215 105" stroke="#ea580c" stroke-width="7" fill="none"/>
          <path d="M 215 245 L 215 315 L 155 315" stroke="#64748b" stroke-width="7" fill="none"/>
        </g>
        <!-- WHRU-3 Ducts (Dynamic) -->
        <g id="duct_fg3" class="whru3-element">
          <path d="M 270 45 L 325 45 L 325 105" stroke="#d97706" stroke-width="7" fill="none"/>
          <path d="M 325 245 L 325 315 L 270 315" stroke="#64748b" stroke-width="7" fill="none"/>
        </g>
        <!-- WHRU-4 Ducts (Dynamic) -->
        <g id="duct_fg4" class="whru4-element">
          <path d="M 380 45 L 435 45 L 435 105" stroke="#4338ca" stroke-width="7" fill="none"/>
          <path d="M 435 245 L 435 315 L 380 315" stroke="#64748b" stroke-width="7" fill="none"/>
        </g>
        <!-- WHRU-5 Ducts (Dynamic) -->
        <g id="duct_fg5" class="whru5-element">
          <path d="M 490 45 L 545 45 L 545 105" stroke="#7e22ce" stroke-width="7" fill="none"/>
          <path d="M 545 245 L 545 315 L 490 315" stroke="#64748b" stroke-width="7" fill="none"/>
        </g>

        <!-- 2. Cold Oil Distribution Manifold: Pump -> Bottom Header -> Boilers 1..5 -->
        <!-- Main pump vertical rise to header at y=275 -->
        <path id="pipe_pump_rise" data-line="oil_mixed" d="M 320 420 L 320 275" stroke="#854d0e" stroke-width="6" class="pipe-line pipe-clickable pipe-bin" onclick="selectEquipment('pipe_boiler_inlet')" title="Kazan Dağıtım Hattı (Tıkla & Düzenle)"/>
        <path id="pipe_pump_rise_flow" data-line="oil_mixed" d="M 320 420 L 320 275" stroke="#ffffff" stroke-width="2" class="pipe-line pipe-flow pipe-clickable pipe-bin" onclick="selectEquipment('pipe_boiler_inlet')"/>

        <!-- Common bottom distribution header from WHRU-1 to pump -->
        <path id="pipe_cold_header_base" data-line="oil_mixed" d="M 135 275 L 320 275" stroke="#854d0e" stroke-width="6" class="pipe-line pipe-clickable pipe-bin" onclick="selectEquipment('pipe_boiler_inlet')" title="Kazan Dağıtım Hattı (Tıkla & Düzenle)"/>
        <path id="pipe_cold_header_base_flow" data-line="oil_mixed" d="M 320 275 L 135 275" stroke="#ffffff" stroke-width="2" class="pipe-line pipe-flow pipe-clickable pipe-bin" onclick="selectEquipment('pipe_boiler_inlet')"/>
        <path id="pipe_cold_manifold" d="M 135 275 L 320 275" stroke="none" fill="none" opacity="0"/>

        <!-- WHRU-1 Cold Riser -->
        <g id="pipe_cold_b1_group" data-line="oil_mixed" class="pipe-clickable pipe-bin" onclick="selectEquipment('pipe_boiler_inlet')">
          <path d="M 135 275 L 135 245" stroke="#854d0e" stroke-width="5" class="pipe-line"/>
          <path d="M 135 275 L 135 245" stroke="#ffffff" stroke-width="2" class="pipe-line pipe-flow"/>
          <circle cx="135" cy="275" r="4.5" fill="#854d0e" stroke="#ffffff" stroke-width="1.5"/>
        </g>

        <!-- WHRU-2 Cold Riser (Dynamic) -->
        <g id="pipe_cold_b2_group" data-line="oil_mixed" class="whru2-element pipe-clickable pipe-bin" onclick="selectEquipment('pipe_boiler_inlet')">
          <path d="M 245 275 L 245 245" stroke="#854d0e" stroke-width="5" class="pipe-line"/>
          <path d="M 245 275 L 245 245" stroke="#ffffff" stroke-width="2" class="pipe-line pipe-flow"/>
          <circle cx="245" cy="275" r="4.5" fill="#854d0e" stroke="#ffffff" stroke-width="1.5"/>
        </g>

        <!-- WHRU-3 Cold Header Extension & Riser (Dynamic) -->
        <g id="pipe_cold_b3_group" data-line="oil_mixed" class="whru3-element pipe-clickable pipe-bin" onclick="selectEquipment('pipe_boiler_inlet')">
          <path d="M 320 275 L 355 275 L 355 245" stroke="#854d0e" stroke-width="5" class="pipe-line"/>
          <path d="M 320 275 L 355 275 L 355 245" stroke="#ffffff" stroke-width="2" class="pipe-line pipe-flow"/>
          <circle cx="355" cy="275" r="4.5" fill="#854d0e" stroke="#ffffff" stroke-width="1.5"/>
        </g>

        <!-- WHRU-4 Cold Header Extension & Riser (Dynamic) -->
        <g id="pipe_cold_b4_group" data-line="oil_mixed" class="whru4-element pipe-clickable pipe-bin" onclick="selectEquipment('pipe_boiler_inlet')">
          <path d="M 355 275 L 465 275 L 465 245" stroke="#854d0e" stroke-width="5" class="pipe-line"/>
          <path d="M 355 275 L 465 275 L 465 245" stroke="#ffffff" stroke-width="2" class="pipe-line pipe-flow"/>
          <circle cx="465" cy="275" r="4.5" fill="#854d0e" stroke="#ffffff" stroke-width="1.5"/>
        </g>

        <!-- WHRU-5 Cold Header Extension & Riser (Dynamic) -->
        <g id="pipe_cold_b5_group" data-line="oil_mixed" class="whru5-element pipe-clickable pipe-bin" onclick="selectEquipment('pipe_boiler_inlet')">
          <path d="M 465 275 L 575 275 L 575 245" stroke="#854d0e" stroke-width="5" class="pipe-line"/>
          <path d="M 465 275 L 575 275 L 575 245" stroke="#ffffff" stroke-width="2" class="pipe-line pipe-flow"/>
          <circle cx="575" cy="275" r="4.5" fill="#854d0e" stroke="#ffffff" stroke-width="1.5"/>
        </g>

        <!-- 3. Hot Oil Collection Manifold: Boiler Outlets -> Top Header (y=80) -> 3-Way Valve -->
        <!-- WHRU-1 Hot Riser & Base Top Header -->
        <g id="pipe_hot_b1_group" data-line="oil_sup" class="pipe-clickable pipe-sup" onclick="selectEquipment('pipe_supply')" title="Kızgın Yağ Sıcak Besleme Hattı (Tıkla & Düzenle)">
          <path id="pipe_oil_sup_b1" d="M 135 105 L 135 80" stroke="#dc2626" stroke-width="5" class="pipe-line"/>
          <path d="M 135 105 L 135 80" stroke="#ffffff" stroke-width="2" class="pipe-line pipe-flow"/>
          <circle cx="135" cy="80" r="4.5" fill="#dc2626" stroke="#ffffff" stroke-width="1.5"/>
          <path id="pipe_oil_sup_manifold" d="M 135 80 L 680 80 L 680 140 L 700 140" stroke="#dc2626" stroke-width="6" class="pipe-line"/>
          <path id="pipe_oil_sup_manifold_flow" d="M 135 80 L 680 80 L 680 140 L 700 140" stroke="#ffffff" stroke-width="2" class="pipe-line pipe-flow"/>
        </g>

        <!-- WHRU-2 Hot Riser (Dynamic) -->
        <g id="pipe_hot_b2_group" data-line="oil_sup" class="whru2-element pipe-clickable pipe-sup" onclick="selectEquipment('pipe_supply')">
          <path d="M 245 105 L 245 80" stroke="#dc2626" stroke-width="5" class="pipe-line"/>
          <path d="M 245 105 L 245 80" stroke="#ffffff" stroke-width="2" class="pipe-line pipe-flow"/>
          <circle cx="245" cy="80" r="4.5" fill="#dc2626" stroke="#ffffff" stroke-width="1.5"/>
        </g>

        <!-- WHRU-3 Hot Riser (Dynamic) -->
        <g id="pipe_hot_b3_group" data-line="oil_sup" class="whru3-element pipe-clickable pipe-sup" onclick="selectEquipment('pipe_supply')">
          <path d="M 355 105 L 355 80" stroke="#dc2626" stroke-width="5" class="pipe-line"/>
          <path d="M 355 105 L 355 80" stroke="#ffffff" stroke-width="2" class="pipe-line pipe-flow"/>
          <circle cx="355" cy="80" r="4.5" fill="#dc2626" stroke="#ffffff" stroke-width="1.5"/>
        </g>

        <!-- WHRU-4 Hot Riser (Dynamic) -->
        <g id="pipe_hot_b4_group" data-line="oil_sup" class="whru4-element pipe-clickable pipe-sup" onclick="selectEquipment('pipe_supply')">
          <path d="M 465 105 L 465 80" stroke="#dc2626" stroke-width="5" class="pipe-line"/>
          <path d="M 465 105 L 465 80" stroke="#ffffff" stroke-width="2" class="pipe-line pipe-flow"/>
          <circle cx="465" cy="80" r="4.5" fill="#dc2626" stroke="#ffffff" stroke-width="1.5"/>
        </g>

        <!-- WHRU-5 Hot Riser (Dynamic) -->
        <g id="pipe_hot_b5_group" data-line="oil_sup" class="whru5-element pipe-clickable pipe-sup" onclick="selectEquipment('pipe_supply')">
          <path d="M 575 105 L 575 80" stroke="#dc2626" stroke-width="5" class="pipe-line"/>
          <path d="M 575 105 L 575 80" stroke="#ffffff" stroke-width="2" class="pipe-line pipe-flow"/>
          <circle cx="575" cy="80" r="4.5" fill="#dc2626" stroke="#ffffff" stroke-width="1.5"/>
        </g>

        <g class="pid-downstream">
        <!-- 4. 3-Way Valve straight outlet to Superheater Shell Inlet (Top Nozzle) -->
        <path id="pipe_oil_to_sh" data-line="oil_sh_in" d="M 740 140 L 780 140 L 780 75 L 890 75 L 890 90" stroke="#dc2626" stroke-width="5" class="pipe-line pipe-clickable pipe-sup" onclick="selectEquipment('pipe_supply')" title="Kızgın Yağ Besleme Hattı (Tıkla & Düzenle)"/>
        <path id="pipe_oil_to_sh_flow" data-line="oil_sh_in" d="M 740 140 L 780 140 L 780 75 L 890 75 L 890 90" stroke="#ffffff" stroke-width="2" class="pipe-line pipe-flow pipe-clickable pipe-sup" onclick="selectEquipment('pipe_supply')"/>

        <!-- 5. 3-Way Valve By-Pass Line downward to mixer -->
        <path id="pipe_bypass" data-line="bypass" d="M 720 160 L 720 460 L 820 460" stroke="#f59e0b" stroke-width="4" stroke-dasharray="4,4" class="pipe-line pipe-clickable pipe-byp" onclick="selectEquipment('pipe_bypass')" title="By-Pass Hattı (Tıkla & Düzenle)"/>
        <path id="pipe_bypass_flow" data-line="bypass" d="M 720 160 L 720 460 L 820 460" stroke="#ffffff" stroke-width="1.8" class="pipe-line pipe-flow pipe-clickable pipe-byp" onclick="selectEquipment('pipe_bypass')"/>

        <!-- 6. Series Intermediate Oil Line: Superheater Bottom Shell Outlet -> Preheater U-Tube Inlet -->
        <path id="pipe_oil_mid" data-line="oil_mid" d="M 980 185 L 980 280" stroke="#ea580c" stroke-width="5" class="pipe-line pipe-clickable pipe-mid" onclick="selectEquipment('pipe_oil_mid')"/>
        <path id="pipe_oil_mid_flow" data-line="oil_mid" d="M 980 185 L 980 280" stroke="#ffffff" stroke-width="2" class="pipe-line pipe-flow pipe-clickable pipe-mid" onclick="selectEquipment('pipe_oil_mid')"/>

        <!-- 7. Oil Return from Preheater to Mixer -->
        <path id="pipe_oil_ret" data-line="oil_ret" d="M 860 350 L 820 350 L 820 460" stroke="#ca8a04" stroke-width="5" class="pipe-line pipe-clickable pipe-ret" onclick="selectEquipment('pipe_return')" title="Kızgın Yağ Dönüş / Emiş Hattı (Tıkla & Düzenle)"/>
        <path id="pipe_oil_ret_flow" data-line="oil_ret" d="M 860 350 L 820 350 L 820 460" stroke="#ffffff" stroke-width="2" class="pipe-line pipe-flow pipe-clickable pipe-ret" onclick="selectEquipment('pipe_return')"/>

        </g>
        <!-- 8. Mixed Oil from Mixer back to Circulation Pump -->
        <path id="pipe_mixed_to_pump" data-line="oil_mixed" d="M 820 460 L 350 460 L 350 450" stroke="#854d0e" stroke-width="5" class="pipe-line pipe-clickable pipe-ret" onclick="selectEquipment('pipe_return')" title="Kızgın Yağ Dönüş / Emiş Hattı (Tıkla & Düzenle)"/>
        <path id="pipe_mixed_to_pump_flow" data-line="oil_mixed" d="M 820 460 L 350 460 L 350 450" stroke="#ffffff" stroke-width="2" class="pipe-line pipe-flow pipe-clickable pipe-ret" onclick="selectEquipment('pipe_return')"/>

        <g class="pid-downstream">
        <!-- 9. Cyclopentane Closed Loop Lines -->
        <!-- Saturated vapor from Kettle Reboiler Dome to Superheater -->
        <path id="pipe_cp_vap" data-line="cp_vap" d="M 935 260 L 935 220 L 830 220 L 830 138 L 860 138" stroke="#9333ea" stroke-width="5" class="pipe-line"/>
        <path id="pipe_cp_vap_flow" data-line="cp_vap" d="M 935 260 L 935 220 L 830 220 L 830 138 L 860 138" stroke="#ffffff" stroke-width="1.8" class="pipe-line pipe-flow"/>

        <!-- Superheated vapor from Superheater to Turbine -->
        <path id="pipe_cp_sup" data-line="cp_sup" d="M 1010 138 L 1180 138" stroke="#c026d3" stroke-width="5" class="pipe-line"/>
        <path id="pipe_cp_sup_flow" data-line="cp_sup" d="M 1010 138 L 1180 138" stroke="#ffffff" stroke-width="1.8" class="pipe-line pipe-flow"/>

        <!-- Turbine exhaust low pressure vapor to Condenser -->
        <path id="pipe_turb_to_cond" data-line="cp_exh" d="M 1215 180 L 1215 230" stroke="#a855f7" stroke-width="4.5" class="pipe-line"/>
        <path id="pipe_turb_to_cond_flow" data-line="cp_exh" d="M 1215 180 L 1215 230" stroke="#ffffff" stroke-width="1.5" class="pipe-line pipe-flow"/>

        <!-- Condenser liquid outlet to Feed Pump -->
        <path id="pipe_cond_to_pump" data-line="cp_cond" d="M 1215 315 L 1215 350" stroke="#0284c7" stroke-width="4.5" class="pipe-line"/>
        <path id="pipe_cond_to_pump_flow" data-line="cp_cond" d="M 1215 315 L 1215 350" stroke="#ffffff" stroke-width="1.5" class="pipe-line pipe-flow"/>

        <!-- High pressure liquid feed from Feed Pump to Preheater -->
        <path id="pipe_cp_to_ph" data-line="cp_liq" d="M 1200 370 L 1050 370 L 1050 350 L 1010 350" stroke="#0284c7" stroke-width="4.5" class="pipe-line"/>
        <path id="pipe_cp_to_ph_flow" data-line="cp_liq" d="M 1200 370 L 1050 370 L 1050 350 L 1010 350" stroke="#ffffff" stroke-width="1.5" class="pipe-line pipe-flow"/>

        </g>
        <!-- ================= EQUIPMENT NODES ================= -->

        <!-- 1. WHRU-1 -->
        <g id="node_boiler_1" class="equipment-node" onclick="selectEquipment('boiler_1')">
          <rect x="50" y="105" width="100" height="140" rx="8" fill="url(#gradBoiler1)" stroke="#dc2626" stroke-width="2.2" filter="url(#shadow)"/>
          <text x="100" y="128" text-anchor="middle" font-size="11.5" font-weight="700" fill="#991b1b">🔥 WHRU-1</text>
          <text x="100" y="142" text-anchor="middle" font-size="9" font-weight="600" fill="#7f1d1d">WHRU / Serpantini 1</text>
          <path d="M 68 158 L 132 158 A 5 5 0 0 1 132 168 L 74 168 A 5 5 0 0 0 74 178 L 132 178 A 5 5 0 0 1 132 188 L 74 188 A 5 5 0 0 0 74 198 L 132 198" fill="none" stroke="#dc2626" stroke-width="2.2" stroke-linecap="round"/>
          <rect x="58" y="214" width="84" height="20" rx="4" fill="#ffffff" fill-opacity="0.95" stroke="#dc2626" stroke-width="1.2"/>
          <text id="lbl_boiler1_q" x="100" y="228" text-anchor="middle" font-size="10.5" font-weight="700" fill="#b91c1c">Q1 = 2,140 kW</text>
        </g>

        <!-- 2. WHRU-2 (Dynamic) -->
        <g id="node_boiler_2" class="equipment-node whru2-element" onclick="selectEquipment('boiler_2')">
          <rect x="160" y="105" width="100" height="140" rx="8" fill="url(#gradBoiler2)" stroke="#ea580c" stroke-width="2.2" filter="url(#shadow)"/>
          <text x="210" y="128" text-anchor="middle" font-size="11.5" font-weight="700" fill="#9a3412">🔥 WHRU-2</text>
          <text x="210" y="142" text-anchor="middle" font-size="9" font-weight="600" fill="#c2410c">WHRU / Serpantini 2</text>
          <path d="M 178 158 L 242 158 A 5 5 0 0 1 242 168 L 184 168 A 5 5 0 0 0 184 178 L 242 178 A 5 5 0 0 1 242 188 L 184 188 A 5 5 0 0 0 184 198 L 242 198" fill="none" stroke="#ea580c" stroke-width="2.2" stroke-linecap="round"/>
          <rect x="168" y="214" width="84" height="20" rx="4" fill="#ffffff" fill-opacity="0.95" stroke="#ea580c" stroke-width="1.2"/>
          <text id="lbl_boiler2_q" x="210" y="228" text-anchor="middle" font-size="10.5" font-weight="700" fill="#ea580c">Q2 = 2,140 kW</text>
        </g>

        <!-- 3. WHRU-3 (Dynamic) -->
        <g id="node_boiler_3" class="equipment-node whru3-element" onclick="selectEquipment('boiler_3')">
          <rect x="270" y="105" width="100" height="140" rx="8" fill="url(#gradBoiler3)" stroke="#d97706" stroke-width="2.2" filter="url(#shadow)"/>
          <text x="320" y="128" text-anchor="middle" font-size="11.5" font-weight="700" fill="#b45309">🔥 WHRU-3</text>
          <text x="320" y="142" text-anchor="middle" font-size="9" font-weight="600" fill="#b45309">WHRU / Serpantini 3</text>
          <path d="M 288 158 L 352 158 A 5 5 0 0 1 352 168 L 294 168 A 5 5 0 0 0 294 178 L 352 178 A 5 5 0 0 1 352 188 L 294 188 A 5 5 0 0 0 294 198 L 352 198" fill="none" stroke="#d97706" stroke-width="2.2" stroke-linecap="round"/>
          <rect x="278" y="214" width="84" height="20" rx="4" fill="#ffffff" fill-opacity="0.95" stroke="#d97706" stroke-width="1.2"/>
          <text id="lbl_boiler3_q" x="320" y="228" text-anchor="middle" font-size="10.5" font-weight="700" fill="#b45309">Q3 = 0 kW</text>
        </g>

        <!-- 4. WHRU-4 (Dynamic) -->
        <g id="node_boiler_4" class="equipment-node whru4-element" onclick="selectEquipment('boiler_4')">
          <rect x="380" y="105" width="100" height="140" rx="8" fill="url(#gradBoiler4)" stroke="#4338ca" stroke-width="2.2" filter="url(#shadow)"/>
          <text x="430" y="128" text-anchor="middle" font-size="11.5" font-weight="700" fill="#3730a3">🔥 WHRU-4</text>
          <text x="430" y="142" text-anchor="middle" font-size="9" font-weight="600" fill="#3730a3">WHRU / Serpantini 4</text>
          <path d="M 398 158 L 462 158 A 5 5 0 0 1 462 168 L 404 168 A 5 5 0 0 0 404 178 L 462 178 A 5 5 0 0 1 462 188 L 404 188 A 5 5 0 0 0 404 198 L 462 198" fill="none" stroke="#4338ca" stroke-width="2.2" stroke-linecap="round"/>
          <rect x="388" y="214" width="84" height="20" rx="4" fill="#ffffff" fill-opacity="0.95" stroke="#4338ca" stroke-width="1.2"/>
          <text id="lbl_boiler4_q" x="430" y="228" text-anchor="middle" font-size="10.5" font-weight="700" fill="#3730a3">Q4 = 0 kW</text>
        </g>

        <!-- 5. WHRU-5 (Dynamic) -->
        <g id="node_boiler_5" class="equipment-node whru5-element" onclick="selectEquipment('boiler_5')">
          <rect x="490" y="105" width="100" height="140" rx="8" fill="url(#gradBoiler5)" stroke="#7e22ce" stroke-width="2.2" filter="url(#shadow)"/>
          <text x="540" y="128" text-anchor="middle" font-size="11.5" font-weight="700" fill="#6b21a8">🔥 WHRU-5</text>
          <text x="540" y="142" text-anchor="middle" font-size="9" font-weight="600" fill="#6b21a8">WHRU / Serpantini 5</text>
          <path d="M 508 158 L 572 158 A 5 5 0 0 1 572 168 L 514 168 A 5 5 0 0 0 514 178 L 572 178 A 5 5 0 0 1 572 188 L 514 188 A 5 5 0 0 0 514 198 L 572 198" fill="none" stroke="#7e22ce" stroke-width="2.2" stroke-linecap="round"/>
          <rect x="498" y="214" width="84" height="20" rx="4" fill="#ffffff" fill-opacity="0.95" stroke="#7e22ce" stroke-width="1.2"/>
          <text id="lbl_boiler5_q" x="540" y="228" text-anchor="middle" font-size="10.5" font-weight="700" fill="#6b21a8">Q5 = 0 kW</text>
        </g>

        <g class="pid-downstream">
        <!-- 6. 3-Way Proportional Bypass Valve -->
        <g id="node_valve" class="equipment-node" onclick="selectEquipment('valve')">
          <circle cx="720" cy="140" r="24" fill="#ffffff" stroke="#d97706" stroke-width="2.4" filter="url(#shadow)"/>
          <polygon points="698,131 698,149 720,140" fill="#d97706"/>
          <polygon points="742,131 742,149 720,140" fill="#d97706"/>
          <polygon points="711,161 729,161 720,140" fill="#d97706"/>
          <circle cx="720" cy="140" r="4" fill="#78350f"/>
          <rect x="676" y="66" width="88" height="20" rx="4" fill="#ffffff" stroke="#d97706" stroke-width="1.2" filter="url(#shadow)"/>
          <text x="720" y="80" text-anchor="middle" font-size="11" font-weight="700" fill="#b45309">🔀 BY-PASS</text>
          <rect x="674" y="174" width="92" height="20" rx="4" fill="#ffffff" stroke="#d97706" stroke-width="1.2" filter="url(#shadow)"/>
          <text id="lbl_valve_pct" x="720" y="188" text-anchor="middle" font-size="11" font-weight="700" fill="#92400e">%0 Açık</text>
        </g>

        <!-- 7. Superheater (TEMA BEM Shell & Tube - Stage 1 in series) -->
        <g id="node_sh" class="equipment-node" onclick="selectEquipment('superheater')">
          <rect x="860" y="90" width="150" height="95" rx="8" fill="url(#gradSH)" stroke="#ea580c" stroke-width="2.5" filter="url(#shadow)"/>
          <line x1="880" y1="90" x2="880" y2="185" stroke="#9a3412" stroke-width="3"/>
          <line x1="990" y1="90" x2="990" y2="185" stroke="#9a3412" stroke-width="3"/>
          <line x1="910" y1="90" x2="910" y2="155" stroke="#c2410c" opacity="0.25" stroke-width="2.2"/>
          <line x1="940" y1="120" x2="940" y2="185" stroke="#c2410c" opacity="0.25" stroke-width="2.2"/>
          <line x1="970" y1="90" x2="970" y2="155" stroke="#c2410c" opacity="0.25" stroke-width="2.2"/>
          <text x="935" y="112" text-anchor="middle" font-size="12" font-weight="700" fill="#9a3412">♨️ AŞIRI KIZDIRICI</text>
          <text x="935" y="125" text-anchor="middle" font-size="8.4" font-weight="600" fill="#c2410c">TEMA Shell &amp; Tube (1. Kademe)</text>
          <rect x="890" y="158" width="90" height="20" rx="4" fill="#ffffff" fill-opacity="0.95" stroke="#ea580c" stroke-width="1.2"/>
          <text id="lbl_sh_q" x="935" y="172" text-anchor="middle" font-size="11" font-weight="700" fill="#ea580c">Q = 620 kW</text>
        </g>

        <!-- 8. Preheater & Evaporator (TEMA K Kettle Reboiler - Stage 2 in series) -->
        <g id="node_ph" class="equipment-node" onclick="selectEquipment('preheater')">
          <path d="M 910 280 C 910 262, 960 262, 960 280" fill="url(#gradPH)" stroke="#ca8a04" stroke-width="2.5"/>
          <rect x="860" y="280" width="150" height="100" rx="8" fill="url(#gradPH)" stroke="#ca8a04" stroke-width="2.5" filter="url(#shadow)"/>
          <rect x="862" y="332" width="146" height="46" rx="6" fill="#e0f2fe" fill-opacity="0.85"/>
          <circle cx="885" cy="346" r="2" fill="#38bdf8" fill-opacity="0.75"/>
          <circle cx="915" cy="340" r="1.5" fill="#38bdf8" fill-opacity="0.75"/>
          <circle cx="945" cy="348" r="2.2" fill="#38bdf8" fill-opacity="0.75"/>
          <circle cx="970" cy="342" r="1.8" fill="#38bdf8" fill-opacity="0.75"/>
          <path d="M 980 348 L 895 348 A 6 6 0 0 0 895 360 L 980 360" fill="none" stroke="#d97706" stroke-width="2.2"/>
          <text x="935" y="302" text-anchor="middle" font-size="12" font-weight="700" fill="#854d0e">💧 ÖN ISITICI / EVAP</text>
          <text x="935" y="316" text-anchor="middle" font-size="9" font-weight="600" fill="#a16207">Kettle Reboiler (2. Kademe)</text>
          <rect x="890" y="356" width="90" height="20" rx="4" fill="#ffffff" fill-opacity="0.95" stroke="#ca8a04" stroke-width="1.2"/>
          <text id="lbl_ph_q" x="935" y="370" text-anchor="middle" font-size="11" font-weight="700" fill="#ca8a04">Q = 3,330 kW</text>
        </g>

        </g>
        <!-- 9. Thermal Oil Circulation Pump -->
        <g id="node_pump" class="equipment-node" onclick="selectEquipment('pump')">
          <rect x="245" y="420" width="125" height="96" fill="transparent"/>
          <circle cx="320" cy="445" r="24" fill="url(#gradPump)" stroke="#334155" stroke-width="2.5" filter="url(#shadow)"/>
          <polygon points="310,445 330,435 330,455" fill="#1e293b"/>
          <rect x="250" y="432" width="45" height="28" rx="3" fill="#cbd5e1" stroke="#475569" stroke-width="2"/>
          <text x="320" y="488" text-anchor="middle" font-size="11" font-weight="700" fill="#1e293b">🔄 SİRKÜLASYON POMPASI</text>
          <rect x="275" y="495" width="90" height="18" rx="4" fill="#ffffff" stroke="#475569" stroke-width="1.2" filter="url(#shadow)"/>
          <text id="lbl_pump_w" x="320" y="508" text-anchor="middle" font-size="10.5" font-weight="700" fill="#334155">W_el = 38 kW</text>
        </g>

        <g class="pid-downstream">
        <!-- Mixer Junction -->
        <circle cx="820" cy="460" r="7" fill="#854d0e" stroke="#ffffff" stroke-width="2"/>
        <rect x="834" y="452" width="100" height="16" rx="3" fill="#ffffff" stroke="#854d0e" stroke-width="1" filter="url(#shadow)"/>
        <text x="884" y="464" text-anchor="middle" font-size="9.5" fill="#854d0e" font-weight="700">Karışım Noktası</text>

        <!-- 10. ORC Turbine & Generator -->
        <g id="node_turbine" class="equipment-node" onclick="selectEquipment('turbine')">
          <polygon points="1180,118 1225,132 1225,172 1180,186" fill="#f3e8ff" stroke="#9333ea" stroke-width="2.2" filter="url(#shadow)"/>
          <rect x="1225" y="132" width="26" height="38" rx="3" fill="#e9d5ff" stroke="#7e22ce" stroke-width="2"/>
          <text x="1238" y="155" text-anchor="middle" font-size="12" fill="#7e22ce">⚡</text>
          <text x="1215" y="112" text-anchor="middle" font-size="12" font-weight="700" fill="#7e22ce">TÜRBİN</text>
          <rect x="1165" y="196" width="85" height="18" rx="4" fill="#ffffff" stroke="#9333ea" stroke-width="1.2" filter="url(#shadow)"/>
          <text id="lbl_turb_w" x="1207" y="209" text-anchor="middle" font-size="10.5" font-weight="700" fill="#9333ea">P = 820 kW</text>
        </g>

        <!-- 11. ORC Condenser (Dynamic ACC / Water Shell & Tube) -->
        <g id="node_condenser" class="equipment-node" onclick="selectEquipment('condenser')">
          <rect x="1160" y="230" width="110" height="85" rx="6" fill="url(#gradCond)" stroke="#0284c7" stroke-width="2.2" filter="url(#shadow)"/>
          <!-- ACC Finned Tube Bundle (flat or A-frame, follows the 3D look) + Axial Fan Visual (Default Active) -->
          <g id="svg_cond_acc">
            <g id="svg_acc_flat">
              <rect x="1174" y="251" width="82" height="14" rx="1.5" fill="#e0f2fe" stroke="#0369a1" stroke-width="1.8"/>
              <path d="M 1177 255.5 H 1253 M 1177 260.5 H 1253" stroke="#0284c7" stroke-width="1.4" stroke-dasharray="2,1.5"/>
              <path d="M 1178 265 V 279 M 1252 265 V 279" stroke="#0369a1" stroke-width="1.6"/>
            </g>
            <g id="svg_acc_aframe" style="display:none;">
              <polygon points="1175,274 1215,248 1255,274" fill="none" stroke="#0369a1" stroke-width="2.2" stroke-linejoin="round"/>
              <line x1="1185" y1="268" x2="1215" y2="248" stroke="#0284c7" stroke-width="1.2" stroke-dasharray="2,2"/>
              <line x1="1245" y1="268" x2="1215" y2="248" stroke="#0284c7" stroke-width="1.2" stroke-dasharray="2,2"/>
            </g>
            <ellipse cx="1200" cy="279" rx="11" ry="4" fill="#38bdf8" stroke="#0369a1" stroke-width="1.2"/>
            <ellipse cx="1230" cy="279" rx="11" ry="4" fill="#38bdf8" stroke="#0369a1" stroke-width="1.2"/>
          </g>
          <!-- Water-Cooled Shell & Tube Serpentine Coil Visual -->
          <g id="svg_cond_water" style="display:none;">
            <path id="cond_coils" d="M 1172 250 L 1258 250 A 4 4 0 0 1 1258 258 L 1172 258 A 4 4 0 0 0 1172 266 L 1258 266" fill="none" stroke="#0369a1" stroke-width="1.8"/>
            <rect x="1162" y="285" width="106" height="28" rx="3" fill="#bae6fd" fill-opacity="0.9"/>
          </g>
          <text id="lbl_cond_title" x="1215" y="244" text-anchor="middle" font-size="9.5" font-weight="700" fill="#0369a1">💨 KONDENSER (ACC)</text>
          <rect x="1177" y="291" width="76" height="16" rx="3" fill="#ffffff" stroke="#0284c7" stroke-width="1"/>
          <text id="lbl_cond_q" x="1215" y="303" text-anchor="middle" font-size="10" font-weight="700" fill="#0284c7">Q_c = 3.5 MW</text>
        </g>

        <!-- 12b. Optional Recuperator (HE-9302) -->
        <g id="node_recuperator" class="equipment-node" style="display:none;" onclick="selectEquipment('recuperator')">
          <path d="M 1136 268 H 1160 M 1136 296 H 1160 M 1040 296 H 1018 V 352 H 985" fill="none" stroke="#0d9488" stroke-width="2" stroke-dasharray="5,3" stroke-linecap="round"/>
          <rect x="1040" y="252" width="96" height="60" rx="6" fill="#ecfdf5" stroke="#0d9488" stroke-width="2.2" filter="url(#shadow)"/>
          <text x="1088" y="266" text-anchor="middle" font-size="9" font-weight="700" fill="#0f766e">🔄 REKÜPERATÖR</text>
          <path d="M 1052 272 H 1124 M 1052 287 H 1124" stroke="#0d9488" stroke-width="1.4" stroke-dasharray="4,2"/>
          <text x="1088" y="283" text-anchor="middle" font-size="8.2" font-weight="700" fill="#115e59">HE-9302</text>
          <rect x="1050" y="292" width="76" height="16" rx="3" fill="#ffffff" stroke="#0d9488" stroke-width="1"/>
          <text id="lbl_recup_q" x="1088" y="304" text-anchor="middle" font-size="9.5" font-weight="700" fill="#0f766e">Q = 0 kW</text>
        </g>

        <!-- 12. ORC Feed Pump -->
        <g id="node_cp_pump" class="equipment-node" onclick="selectEquipment('cp_pump')">
          <circle cx="1215" cy="370" r="18" fill="url(#gradCPPump)" stroke="#7c3aed" stroke-width="2" filter="url(#shadow)"/>
          <polygon points="1205,370 1225,360 1225,380" fill="#7c3aed"/>
          <rect x="1235" y="360" width="18" height="20" rx="2" fill="#ddd6fe" stroke="#6d28d9" stroke-width="1.2"/>
          <text x="1215" y="402" text-anchor="middle" font-size="10.5" font-weight="700" fill="#6d28d9">ORC POMPA</text>
          <rect x="1181" y="406" width="68" height="16" rx="3" fill="#ffffff" stroke="#7c3aed" stroke-width="1"/>
          <text id="lbl_cp_pump_w" x="1215" y="418" text-anchor="middle" font-size="10" font-weight="700" fill="#7c3aed">W = 29 kW</text>
        </g>

        <!-- ================= FLUID LINE INFORMATION BADGES (Live Overlays) ================= -->

        <!-- 1. Hot Oil Supply Header Badge (Top Manifold Header) -->
        <g id="badge_line_oil_sup" data-line="oil_sup" class="fluid-badge" transform="translate(522, 90)">
          <rect width="150" height="36" rx="5" stroke="#dc2626"/>
          <text id="txt_oil_sup_fluid" text-anchor="middle" fill="#dc2626"><tspan x="75" y="15"></tspan><tspan class="fluid-badge-sub" x="75" y="30"></tspan></text>
        </g>

        <!-- 1b. Superheater Oil Inlet Badge (After pipe loss / manual setting) -->
        <g id="badge_line_sh_in" data-line="oil_sh_in" class="fluid-badge" transform="translate(785, 30)">
          <rect width="150" height="36" rx="5" stroke="#ea580c"/>
          <text id="txt_sh_in_fluid" text-anchor="middle" fill="#ea580c"><tspan x="75" y="15"></tspan><tspan class="fluid-badge-sub" x="75" y="30"></tspan></text>
        </g>

        <!-- 2. Intermediate Oil Line Badge (Between SH and Evap) -->
        <g id="badge_line_oil_mid" data-line="oil_mid" class="fluid-badge" transform="translate(990, 204)">
          <rect width="150" height="36" rx="5" stroke="#ea580c"/>
          <text id="txt_oil_mid_fluid" text-anchor="middle" fill="#ea580c"><tspan x="75" y="15"></tspan><tspan class="fluid-badge-sub" x="75" y="30"></tspan></text>
        </g>

        <!-- 3. Oil Return Line Badge (After Evaporator to Mixer) -->
        <g id="badge_line_oil_ret" data-line="oil_ret" class="fluid-badge" transform="translate(832, 392)">
          <rect width="150" height="36" rx="5" stroke="#ca8a04"/>
          <text id="txt_oil_ret_fluid" text-anchor="middle" fill="#ca8a04"><tspan x="75" y="15"></tspan><tspan class="fluid-badge-sub" x="75" y="30"></tspan></text>
        </g>

        <!-- 4. Mixed Oil Return to Pump Line Badge -->
        <g id="badge_line_oil_mixed" data-line="oil_mixed" class="fluid-badge" transform="translate(650, 470)">
          <rect width="150" height="36" rx="5" stroke="#854d0e"/>
          <text id="txt_oil_mixed_fluid" text-anchor="middle" fill="#854d0e"><tspan x="75" y="15"></tspan><tspan class="fluid-badge-sub" x="75" y="30"></tspan></text>
        </g>

        <!-- 5. Cyclopentane Saturated Vapor (Evap Dome -> SH) -->
        <g id="badge_line_cp_vap" data-line="cp_vap" class="fluid-badge" transform="translate(728, 226)">
          <rect width="130" height="36" rx="5" stroke="#9333ea"/>
          <text id="txt_cp_vap_fluid" text-anchor="middle" fill="#9333ea"><tspan x="65" y="15"></tspan><tspan class="fluid-badge-sub" x="65" y="30"></tspan></text>
        </g>

        <!-- 6. Cyclopentane Superheated Vapor (SH -> Turbine) -->
        <g id="badge_line_cp_sup" data-line="cp_sup" class="fluid-badge" transform="translate(1018, 92)">
          <rect width="150" height="36" rx="5" stroke="#c026d3"/>
          <text id="txt_cp_sup_fluid" text-anchor="middle" fill="#c026d3"><tspan x="75" y="15"></tspan><tspan class="fluid-badge-sub" x="75" y="30"></tspan></text>
        </g>

        <!-- 7. Cyclopentane Turbine Exhaust to Condenser -->
        <g id="badge_line_cp_exh" data-line="cp_exh" class="fluid-badge" transform="translate(1260, 184)">
          <rect width="160" height="36" rx="5" stroke="#a855f7"/>
          <text id="txt_cp_exh_fluid" text-anchor="middle" fill="#a855f7"><tspan x="80" y="15"></tspan><tspan class="fluid-badge-sub" x="80" y="30"></tspan></text>
        </g>

        <!-- 8. Cyclopentane Liquid Return to Preheater -->
        <g id="badge_line_cp_liq" data-line="cp_liq" class="fluid-badge" transform="translate(1010, 392)">
          <rect width="150" height="36" rx="5" stroke="#0284c7"/>
          <text id="txt_cp_liq_fluid" text-anchor="middle" fill="#0284c7"><tspan x="75" y="15"></tspan><tspan class="fluid-badge-sub" x="75" y="30"></tspan></text>
        </g>

        <!-- 9. Condenser Cooling Water Badge -->
        <g id="badge_line_cw" data-line="coolant" class="fluid-badge" transform="translate(1280, 248)">
          <rect width="170" height="36" rx="5" stroke="#0284c7"/>
          <text id="txt_cw_fluid" text-anchor="middle" fill="#0284c7"><tspan x="85" y="15"></tspan><tspan class="fluid-badge-sub" x="85" y="30"></tspan></text>
        </g>

        </g>
        <text id="txt_pid_fluids" x="40" y="548" font-size="13" font-weight="600" fill="#334155"></text>

        <!-- Flue Gas Duct In/Out Badges -->
        <g id="b_fg1_in" transform="translate(47, 20)"><rect width="106" height="20" rx="4" fill="#ffffff" stroke="#dc2626" stroke-width="1.2" filter="url(#shadow)"/><text id="txt_fg1_in" x="53" y="14" text-anchor="middle" font-size="10" font-weight="700" fill="#dc2626">B1 Giriş: 480 °C (18 kg/s)</text></g>
        <g id="b_fg1_out" transform="translate(47, 320)"><rect width="106" height="20" rx="4" fill="#ffffff" stroke="#475569" stroke-width="1.2" filter="url(#shadow)"/><text id="txt_fg1_out" x="53" y="14" text-anchor="middle" font-size="10" font-weight="700" fill="#475569">B1 Çıkış: 168 °C</text></g>

        <g id="b_fg2_in" class="whru2-element" transform="translate(157, 20)"><rect width="106" height="20" rx="4" fill="#ffffff" stroke="#ea580c" stroke-width="1.2" filter="url(#shadow)"/><text id="txt_fg2_in" x="53" y="14" text-anchor="middle" font-size="10" font-weight="700" fill="#ea580c">B2 Giriş: 480 °C (18 kg/s)</text></g>
        <g id="b_fg2_out" class="whru2-element" transform="translate(157, 320)"><rect width="106" height="20" rx="4" fill="#ffffff" stroke="#475569" stroke-width="1.2" filter="url(#shadow)"/><text id="txt_fg2_out" x="53" y="14" text-anchor="middle" font-size="10" font-weight="700" fill="#475569">B2 Çıkış: 168 °C</text></g>

        <g id="b_fg3_in" class="whru3-element" transform="translate(267, 20)"><rect width="106" height="20" rx="4" fill="#ffffff" stroke="#d97706" stroke-width="1.2" filter="url(#shadow)"/><text id="txt_fg3_in" x="53" y="14" text-anchor="middle" font-size="10" font-weight="700" fill="#d97706">B3 Giriş: 480 °C</text></g>
        <g id="b_fg3_out" class="whru3-element" transform="translate(267, 320)"><rect width="106" height="20" rx="4" fill="#ffffff" stroke="#475569" stroke-width="1.2" filter="url(#shadow)"/><text id="txt_fg3_out" x="53" y="14" text-anchor="middle" font-size="10" font-weight="700" fill="#475569">B3 Çıkış: 168 °C</text></g>

        <g id="b_fg4_in" class="whru4-element" transform="translate(377, 20)"><rect width="106" height="20" rx="4" fill="#ffffff" stroke="#4338ca" stroke-width="1.2" filter="url(#shadow)"/><text id="txt_fg4_in" x="53" y="14" text-anchor="middle" font-size="10" font-weight="700" fill="#4338ca">B4 Giriş: 480 °C</text></g>
        <g id="b_fg4_out" class="whru4-element" transform="translate(377, 320)"><rect width="106" height="20" rx="4" fill="#ffffff" stroke="#475569" stroke-width="1.2" filter="url(#shadow)"/><text id="txt_fg4_out" x="53" y="14" text-anchor="middle" font-size="10" font-weight="700" fill="#475569">B4 Çıkış: 168 °C</text></g>

        <g id="b_fg5_in" class="whru5-element" transform="translate(487, 20)"><rect width="106" height="20" rx="4" fill="#ffffff" stroke="#7e22ce" stroke-width="1.2" filter="url(#shadow)"/><text id="txt_fg5_in" x="53" y="14" text-anchor="middle" font-size="10" font-weight="700" fill="#7e22ce">B5 Giriş: 480 °C</text></g>
        <g id="b_fg5_out" class="whru5-element" transform="translate(487, 320)"><rect width="106" height="20" rx="4" fill="#ffffff" stroke="#475569" stroke-width="1.2" filter="url(#shadow)"/><text id="txt_fg5_out" x="53" y="14" text-anchor="middle" font-size="10" font-weight="700" fill="#475569">B5 Çıkış: 168 °C</text></g>

      </svg>
      </div>
      <!-- 3D Digital Twin Container Placeholder -->
      __CONTAINER_3D_PLACEHOLDER__
    </div>

    <!-- Right Dynamic Component Inspector (Click to Edit) -->
    <div class="inspector-box">
      <div class="inspector-header">
        <h3 id="insp_title">🔥 Atık Isı Baca Kazanı 1 (WHRU-1)</h3>
        <p id="insp_desc">Bileşene tıklayarak parametrelerini canlı ayarlayabilirsiniz.</p>
      </div>

      <!-- Dynamic Controls Container -->
      <div id="insp_controls"></div>

      <!-- Dynamic Live Telemetry HUD -->
      <div id="insp_live_hud"></div>

      <div class="preset-btn-group">
        <button class="preset-btn" onclick="applyPreset('single')">1️⃣ Tek Kazan (%100 Yük - WHRU-1)</button>
        <button class="preset-btn" onclick="applyPreset('dual_balanced')">2️⃣ Çift Kazan (%50/%50 Paralel Dengeli)</button>
        <button class="preset-btn" onclick="applyPreset('tri_balanced')">3️⃣ 3 Kazan Dengeli Paylaşım</button>
        <button class="preset-btn" onclick="applyPreset('five_train')">5️⃣ 5 Kazan Tam Kapasite Treni</button>
        <button class="preset-btn" onclick="applyPreset('part_bypass')">🔀 %30 By-Pass Modu</button>
        <button class="preset-btn" onclick="applyPreset('ormat_botas')" style="border-color:#0d9488; color:#0f766e;">🏭 ORMAT-BOTAŞ (32.3 bar + Reküperatör)</button>
      </div>
    </div>
  </div>

  <script>
    // Thermodynamic property dictionaries for selectable ORC working fluids and thermal oils
    const ORC_FLUIDS = {
      'Cyclopentane': {
        name: 'Siklopentan (Cyclopentane - Retrograde)',
        t_boil: 49.25,
        t_crit: 238.6,
        p_crit: 45.15,
        antoine: [6.88676, 1121.1, 230.56], // log10(P_mmHg) = A - B / (T_C + C)
        cp_liq: 2250.0,
        cp_vap: 1680.0,
        h_fg_ref: 395000.0,
        gamma: 1.08,
        rho_liq: 705.0,
        t_max_c: 250.0,
        retrograde: true
      },
      'n-Pentane': {
        name: 'n-Pentan (n-Pentane)',
        t_boil: 36.1,
        t_crit: 196.5,
        p_crit: 33.7,
        antoine: [6.85221, 1064.63, 232.0],
        cp_liq: 2320.0,
        cp_vap: 1750.0,
        h_fg_ref: 358000.0,
        gamma: 1.07,
        rho_liq: 626.0,
        t_max_c: 250.0,
        retrograde: true
      },
      'Isopentane': {
        name: 'İzopentan (Isopentane)',
        t_boil: 27.8,
        t_crit: 187.2,
        p_crit: 33.8,
        antoine: [6.78967, 1020.01, 233.1],
        cp_liq: 2360.0,
        cp_vap: 1790.0,
        h_fg_ref: 342000.0,
        gamma: 1.07,
        rho_liq: 620.0,
        t_max_c: 250.0,
        retrograde: true
      },
      'R245fa': {
        name: 'R245fa (HFC - Düşük Sıcaklık)',
        t_boil: 15.3,
        t_crit: 154.0,
        p_crit: 36.5,
        antoine: [7.1524, 1122.5, 239.5],
        cp_liq: 1360.0,
        cp_vap: 980.0,
        h_fg_ref: 196000.0,
        gamma: 1.09,
        rho_liq: 1340.0,
        t_max_c: 220.0,
        retrograde: true
      },
      'R1233zd(E)': {
        name: 'R1233zd(E) (HFO - Çevre Dostu)',
        t_boil: 18.3,
        t_crit: 166.4,
        p_crit: 36.2,
        antoine: [7.085, 1115.0, 238.0],
        cp_liq: 1290.0,
        cp_vap: 920.0,
        h_fg_ref: 194000.0,
        gamma: 1.09,
        rho_liq: 1280.0,
        t_max_c: 220.0,
        retrograde: true
      },
      'Toluene': {
        name: 'Toluen (Toluene - Yüksek Sıcaklık)',
        t_boil: 110.6,
        t_crit: 318.6,
        p_crit: 41.26,
        antoine: [6.95334, 1343.94, 219.38],
        cp_liq: 1750.0,
        cp_vap: 1420.0,
        h_fg_ref: 363000.0,
        gamma: 1.06,
        rho_liq: 867.0,
        t_max_c: 350.0,
        retrograde: true
      }
    };

    // Saturated densities from CoolProp: [bar, vapour kg/m3, liquid kg/m3]
    const SAT_DENSITY = {
      'Cyclopentane': [[2, 5.2, 692], [6, 14.8, 640], [10, 24.7, 606], [15, 37.9, 572], [20, 52.5, 542], [25, 68.9, 514], [30, 88.2, 484]],
      'n-Pentane': [[2, 5.6, 587], [6, 16.5, 536], [10, 27.9, 502], [15, 44.0, 466], [20, 63.1, 432], [25, 87.4, 395], [30, 124.5, 347]],
      'Isopentane': [[2, 5.8, 590], [6, 16.8, 539], [10, 28.5, 505], [15, 45.0, 469], [20, 64.5, 435], [25, 89.4, 398], [30, 126.2, 353]],
      'R245fa': [[2, 11.3, 1316], [6, 33.0, 1207], [10, 56.0, 1135], [15, 87.9, 1059], [20, 125.2, 989], [25, 171.1, 916], [30, 233.0, 832]],
      'R1233zd(E)': [[2, 10.9, 1231], [6, 31.7, 1126], [10, 53.8, 1056], [15, 84.6, 983], [20, 120.7, 914], [25, 165.4, 843], [30, 227.0, 759]],
      'Toluene': [[2, 5.8, 752], [6, 16.8, 692], [10, 28.3, 653], [15, 44.1, 613], [20, 62.1, 576], [25, 83.5, 539], [30, 110.1, 501]]
    };

    // Vapour leaving the liquid surface of the kettle. Liquid stands at the top of the bundle, which lies on the shell floor.
    const kettleDome = (s, d) => {
      const table = SAT_DENSITY[s.orc_fluid_sel] || SAT_DENSITY['Cyclopentane'];
      const p = Math.min(30, Math.max(2, d.p_evap));
      const i = Math.max(1, table.findIndex(r => r[0] >= p));
      const [a, b] = [table[i - 1], table[i]];
      const at = k => a[k] + (b[k] - a[k]) * (p - a[0]) / (b[0] - a[0]);
      const rho_v = at(1), rho_l = at(2);
      const bundle = s.st_bundle_mm / 1000.0, shell = bundle * s.st_kettle_dome_ratio;
      const freeboard = shell - bundle;
      const area = 2.0 * Math.sqrt(bundle * freeboard) * s.st_bundle_length_m;
      const v = d.m_cp_actual / (rho_v * area);
      const v_max = 0.2 * Math.sqrt((rho_l - rho_v) / rho_v);
      return { shell_mm: shell * 1000.0, freeboard_mm: freeboard * 1000.0, rho_v, rho_l, v, v_max, load: v / v_max, ok: v <= v_max && freeboard >= 0.25 };
    };

    // Every oil of the app's fluid database with its properties tabulated over temperature
    const OIL_TABLES = __OIL_TABLES__;
    const ORC_TURB_TABLES = __ORC_TURB_TABLES__;

    // Log-pressure bracket helper for smooth real-fluid interpolation
    const lnBracket = (arr, x) => {
      const v = Math.max(arr[0], Math.min(arr[arr.length - 1], x));
      let i = 0;
      while (i < arr.length - 2 && arr[i + 1] < v) i++;
      const l0 = Math.log(arr[i]), l1 = Math.log(arr[i + 1]);
      const f = l1 > l0 ? (Math.log(v) - l0) / (l1 - l0) : 0.0;
      return [i, f];
    };
    const linBracket = (arr, x) => {
      const v = Math.max(arr[0], Math.min(arr[arr.length - 1], x));
      let i = 0;
      while (i < arr.length - 2 && arr[i + 1] < v) i++;
      const f = arr[i + 1] > arr[i] ? (v - arr[i]) / (arr[i + 1] - arr[i]) : 0.0;
      return [i, f];
    };

    // Interpolate CoolProp saturation temperature from table to avoid Antoine superheat bias
    const orcTableTsat = (tbl, ie, fe) => (tbl && tbl.tsat ? tbl.tsat[ie] + (tbl.tsat[ie + 1] - tbl.tsat[ie]) * fe : null);

    // Real-fluid vapor specific heat cp_v [J/(kg·K)] via ln(P) x dT_sup interpolation
    function orcFluidCpVap(fluidKey, p_evap, t_sup, t_sat, fallbackCp) {
      const tbl = ORC_TURB_TABLES[fluidKey];
      if (!tbl || !tbl.cpv) return fallbackCp;
      const [ie, fe] = lnBracket(tbl.pe, Math.max(tbl.pe[0], p_evap));
      const t_sat_ref = p_evap < tbl.pe[0] ? t_sat : (orcTableTsat(tbl, ie, fe) ?? t_sat);
      const [id, fd] = linBracket(tbl.dt, Math.max(0.0, t_sup - t_sat_ref));
      const lerp = (a, b, f) => a + (b - a) * f;
      const c0 = lerp(tbl.cpv[ie][id], tbl.cpv[ie][id + 1], fd);
      const c1 = lerp(tbl.cpv[ie + 1][id], tbl.cpv[ie + 1][id + 1], fd);
      return Math.max(500.0, lerp(c0, c1, fe) * 1000.0);
    }

    // Trilinear (ln(Pe), ln(Pc), dT_sup) interpolation of CoolProp isentropic enthalpy drop [J/kg]
    function orcTurbineDhIs(fluidKey, p_evap, p_cond, t_sup, t_sat, cp_vap, gamma) {
      if (!(p_evap > p_cond)) return 0.0;
      const tbl = ORC_TURB_TABLES[fluidKey];
      if (!tbl) {
        const pr = Math.max(1.0, p_evap / Math.max(0.05, p_cond));
        return cp_vap * (t_sup + 273.15) * (1.0 - Math.pow(1.0 / pr, (gamma - 1.0) / gamma));
      }
      const [ie, fe] = lnBracket(tbl.pe, p_evap);
      const [ic, fc] = lnBracket(tbl.pc, p_cond);
      const t_sat_ref = orcTableTsat(tbl, ie, fe) ?? t_sat;
      const [id, fd] = linBracket(tbl.dt, Math.max(0.0, t_sup - t_sat_ref));
      const lerp = (a, b, f) => a + (b - a) * f;
      const at = (i, j) => lerp(tbl.dh[i][j][id], tbl.dh[i][j][id + 1], fd);
      const c00 = at(ie, ic), c01 = at(ie, ic + 1), c10 = at(ie + 1, ic), c11 = at(ie + 1, ic + 1);
      if (c00 > 0 && c01 > 0 && c10 > 0 && c11 > 0) {
        return Math.max(0.0, lerp(lerp(c00, c01, fc), lerp(c10, c11, fc), fe) * 1000.0);
      }
      // Near the pe=pc diagonal: scale each valid corner by ln(Pe/Pc)/ln(pe_i/pc_j) so grid points stay exact and pe->pc goes to 0
      const w00 = (1.0 - fe) * (1.0 - fc), w01 = (1.0 - fe) * fc, w10 = fe * (1.0 - fc), w11 = fe * fc;
      const lnPr = Math.log(p_evap / p_cond);
      const pts = [[c00, w00, ie, ic], [c01, w01, ie, ic + 1], [c10, w10, ie + 1, ic], [c11, w11, ie + 1, ic + 1]];
      let wSum = 0.0, vSum = 0.0;
      for (const [val, w, i, j] of pts) {
        if (val > 0 && w > 0) {
          const maxLn = Math.log(tbl.pe[i] / tbl.pc[j]);
          const f = maxLn > 0 ? Math.max(0.0, Math.min(1.0, lnPr / maxLn)) : 0.0;
          vSum += val * f * w;
          wSum += w;
        }
      }
      if (wSum > 0) return Math.max(0.0, (vSum / wSum) * 1000.0);
      const pr = Math.max(1.0, p_evap / Math.max(0.05, p_cond));
      return cp_vap * (t_sup + 273.15) * (1.0 - Math.pow(1.0 / pr, (gamma - 1.0) / gamma));
    }

    // Real-gas turbine exhaust temperature [°C] from CoolProp isentropic (t2s) and isenthalpic (t2h) tables
    function orcTurbineTexh(fluidKey, p_evap, p_cond, t_sup, t_sat, t_c_sat, eta_is, fallbackTexh) {
      if (!(p_evap > p_cond)) return t_c_sat + 2.0;
      const tbl = ORC_TURB_TABLES[fluidKey];
      if (!tbl || !tbl.t2s || !tbl.t2h) return fallbackTexh;
      const [ie, fe] = lnBracket(tbl.pe, p_evap);
      const [ic, fc] = lnBracket(tbl.pc, p_cond);
      const t_sat_ref = orcTableTsat(tbl, ie, fe) ?? t_sat;
      const [id, fd] = linBracket(tbl.dt, Math.max(0.0, t_sup - t_sat_ref));
      const lerp = (a, b, f) => a + (b - a) * f;
      const tri = (grid) => {
        const at = (i, j) => lerp(grid[i][j][id], grid[i][j][id + 1], fd);
        return lerp(lerp(at(ie, ic), at(ie, ic + 1), fc), lerp(at(ie + 1, ic), at(ie + 1, ic + 1), fc), fe);
      };
      const t2s = tri(tbl.t2s);
      const t2h = tri(tbl.t2h);
      const eta = Math.max(0.0, Math.min(1.0, eta_is));
      return Math.max(t_c_sat + 0.5, t2h - eta * Math.max(0.0, t2h - t2s));
    }
    const THERMAL_OILS = {
      ...OIL_TABLES,
      'Custom Oil': { rho: 880.0, cp: 2250.0, mu: 0.00090, k: 0.115 }
    };

    // Option labels are the configuration tab's own, so a choice means the same thing in both tabs
    const FLOW_LABELS = {
      cross: 'Çapraz Akış (Cross Flow Unmixed)',
      mixed: 'Çapraz Akış (Mixed/Unmixed)',
      counter: 'Ters Akış (Counter Flow)',
      parallel: 'Paralel Akış (Parallel Flow)'
    };
    const EXCH_FLOWS = {
      'Kanatçıklı Borulu': [FLOW_LABELS.cross, FLOW_LABELS.mixed],
      'Gövde-Boru TEMA': [FLOW_LABELS.mixed, FLOW_LABELS.counter],
      'Çift Borulu': [FLOW_LABELS.counter, FLOW_LABELS.parallel]
    };
    const PURPOSE_OPTIONS = [
      'Sistem Tasarımı (Çıkış Sıcaklıklarını Bul)',
      'Performans Değerlendirmesi (Verim Bul)',
      'Yoğuşturucu (Kondenser)',
      'Buharlaştırıcı (Evaporatör)'
    ];
    const optionTags = (options, selected) => options.map(o => `<option value="${escHtml(o)}" ${o === selected ? 'selected' : ''}>${escHtml(o)}</option>`).join('');

    // State of all thermodynamic, hydraulic & equipment parameters
    const state = {
      n_boilers: 2, // 1 to 5 active boilers
      boilers: [
        { m_flue: 18.0, T_flue_in: 480.0, UA: 35.0, split: 0.50 },
        { m_flue: 18.0, T_flue_in: 480.0, UA: 35.0, split: 0.50 },
        { m_flue: 18.0, T_flue_in: 480.0, UA: 35.0, split: 0.0 },
        { m_flue: 18.0, T_flue_in: 480.0, UA: 35.0, split: 0.0 },
        { m_flue: 18.0, T_flue_in: 480.0, UA: 35.0, split: 0.0 }
      ],
      whru_solver_method: 'Kendi Algoritmamız (Epsilon-NTU)', // Matches SOLVER_OPTIONS exactly
      whru_exch_type: 'Kanatçıklı Borulu',
      whru_flow_type: FLOW_LABELS.cross,
      whru_calc_purpose: PURPOSE_OPTIONS[0],
      whru_u_mode: 'Basit Mod (Manuel U Değeri)',
      whru_T_hot_out_opt: 200.0,
      whru_T_cold_out_opt: 280.0,
      // Hot Side Flue Gas Mixture & Properties
      flue_gas_preset: 'Doğal Gaz',
      flue_gas_basis: 'mole', // 'mole' or 'mass'
      flue_gas_mix: {
        Nitrogen: 76.0,
        Oxygen: 11.0,
        Water: 6.0,
        CarbonDioxide: 7.0,
        SulfurDioxide: 0.0,
        Argon: 0.0,
        CarbonMonoxide: 0.0
      },
      flue_gas_is_manual: false,
      flue_cp_auto: false, // manual gas data, but only density or viscosity was typed
      flue_gas_cp: 1144.0,
      flue_gas_rho: 0.469,
      flue_gas_mu: 0.0000348,
      flue_gas_k: 0.054,

      // Cold Side Thermal Oil & Properties
      oil_fluid_sel: 'Therminol 66',
      oil_rho: 880.0,
      oil_cp: 2300.0,
      oil_mu: 0.00085,
      oil_k: 0.115,
      flue_typed: false,
      oil_manual: [], // oil properties typed by the user, not taken from the fluid data
      m_oil: 32.0,
      pump_eff: 0.75,
      static_elevation_m: 8.0,
      hx_dp_bar: 0.35,
      fit_dp_bar: 0.0, // valves, bends and filter, at 32 kg/s; 0 until the user enters it
      pump_motor_kw: 0.0, // 0 = not entered

      // Segmented Piping Network (Darcy-Weisbach)
      pipe_roughness_mm: 0.045,
      pipes: {
        supply: { name: 'Kızgın Yağ Sıcak Besleme Hattı', dn: 'DN150', di_mm: 154.0, length_m: 45.0, roughness_mm: 0.045 },
        boiler_inlet: { name: 'Kazan Giriş Dağıtım Hattı', dn: 'DN150', di_mm: 154.0, length_m: 25.0, roughness_mm: 0.045 },
        bypass: { name: '3 Yollu By-Pass Hattı', dn: 'DN100', di_mm: 102.3, length_m: 15.0, roughness_mm: 0.045 },
        return_line: { name: 'Kızgın Yağ Soğuk Dönüş / Emiş Hattı', dn: 'DN150', di_mm: 154.0, length_m: 35.0, roughness_mm: 0.045 }
      },
      pipe_di_mm: 154.0, // Default DN150
      pipe_length_m: 80.0, // Default equivalent length

      // Flow Control & Superheater
      bypass_ratio: 0.0,
      UA_sh: 15.0,
      UA_ph: 45.0,
      is_manual_t_sh_in: false,
      T_oil_sh_in: null,
      delta_T_pipe_loss: 0.0,
      sh_tema_type: 'BEM',
      sh_shell_fluid: 'Therminol 66 (Kızgın Yağ)',
      sh_tube_fluid: 'Siklopentan (ORC Çevrim Akışkanı)',
      sh_shell_p_des: 16.0,
      sh_tube_p_des: 10.0,
      sh_shell_fouling: 0.0002,
      sh_tube_fouling: 0.0001,

      // Preheater & Evaporator (Kettle Reboiler)
      st_tema_type: 'K (Kettle Reboiler Evaporatör - Genişletilmiş Kubbeli)',
      st_shell_fluid: 'Therminol 66 (Kızgın Yağ)',
      st_tube_fluid: 'Siklopentan (ORC Çevrim Akışkanı)',
      st_kettle_dome_ratio: 1.80,
      st_demister_type: 'SS316 Tel Örgü Ped (Wire Mesh Pad - 100 mm)',
      st_bundle_mm: 500.0, // assumed until the user enters the real bundle
      st_bundle_length_m: 6.0,
      st_baffle_cut: 25.0,
      st_baffle_pitch: 150.0,
      st_pinch_min_target: 8.0,
      ph_shell_fouling: 0.0002,
      ph_tube_fouling: 0.0001,
      glide_c: 0.0,
      ua_basis: 'design', // 'design': entered UA holds the design fouling, 'clean': it holds none
      sh_U_design: 150.0, // W/m2K, assumed until the exchanger data sheets are entered
      ph_U_design: 350.0,

      // ORC Power Cycle & Working Fluid
      orc_fluid_sel: 'Cyclopentane',
      P_evap_bar: 14.0,
      P_cond_bar: 2.0,
      m_cp: 11.5,
      T_cp_in: 55.0,
      turb_eta_is: 0.85,
      turb_eta_gen: 0.96,
      z_hw: 1.5,
      feed_pump_eff: 0.70,
      eta_motor: 0.92,
      eta_drive: 0.95,
      dp_acc_fan_pa: 160.0,
      dp_orc_hx_bar: 0.5,
      P_oil_tank_bar: 2.0,
      subcooling_k: 3.0,
      enable_recuperator: false,
      recup_eff: 0.61,

      // Condenser & Cooling (Default: Air-Cooled Condenser ACC)
      condenser_type: 'air', // 'air' (ACC) or 'water'
      T_cw_in: 25.0,
      T_air_in: 30.0,
      cw_pump_eff: 0.75,
      acc_fan_eff: 0.65,
      enable_multizone: false,
      t_subcool: 95.0,

      selected_eq: 'boiler_1',
      selected_pipe_tab: 'supply',

      // Backward compatible aliases
      get enable_dual_whru() { return this.n_boilers >= 2; },
      set enable_dual_whru(val) { this.n_boilers = val ? 2 : 1; },
      get m_flue_1() { return this.boilers[0].m_flue; },
      set m_flue_1(val) { this.boilers[0].m_flue = val; },
      get T_flue_in_1() { return this.boilers[0].T_flue_in; },
      set T_flue_in_1(val) { this.boilers[0].T_flue_in = val; },
      get UA_boiler_1() { return this.boilers[0].UA; },
      set UA_boiler_1(val) { this.boilers[0].UA = val; },
      get m_flue_2() { return this.boilers[1].m_flue; },
      set m_flue_2(val) { this.boilers[1].m_flue = val; },
      get T_flue_in_2() { return this.boilers[1].T_flue_in; },
      set T_flue_in_2(val) { this.boilers[1].T_flue_in = val; },
      get UA_boiler_2() { return this.boilers[1].UA; },
      set UA_boiler_2(val) { this.boilers[1].UA = val; },
      get split_oil_whru() { return this.boilers[0].split; },
      set split_oil_whru(val) { this.boilers[0].split = val; if (this.n_boilers === 2) this.boilers[1].split = 1.0 - val; }
    };

    const advancedOpen = {};
    function makeAdvancedSection(key, title, bodyHtml, autoOpen = false) {
      const isOpen = advancedOpen[key] !== undefined ? Boolean(advancedOpen[key]) : Boolean(autoOpen);
      return `<details class="insp-advanced" id="adv_${key}" ${isOpen ? 'open' : ''} ontoggle="advancedOpen['${key}']=this.open">`
        + `<summary>⚙️ ${title}</summary><div class="insp-advanced-body">${bodyHtml}</div></details>`;
    }

    const liveLink = {
      enabled: __LIVE_LINK__, session: Math.random().toString(36).slice(2), seq: 0, lastId: null,
      known: {}, unconfirmed: {}, args: null, applied: '', applying: false, confirming: false, timer: null
    };

    function setBoilerMode(isDual) {
      setBoilerCount(isDual ? 2 : 1);
    }

    function changeBoilerCount(delta) {
      const target = Math.max(1, Math.min(5, state.n_boilers + delta));
      setBoilerCount(target);
    }

    function setBoilerCount(count, splits = null) {
      state.n_boilers = Math.max(1, Math.min(5, count));
      window.currentBoilerCount = state.n_boilers;

      // Update quick toggle buttons
      [1, 2, 3, 4, 5].forEach(i => {
        const btnId = (i === 1) ? 'btn_mode_single' : (i === 2) ? 'btn_mode_dual' : `btn_mode_${i}`;
        const btn = document.getElementById(btnId);
        if (btn) {
          if (i === state.n_boilers) btn.classList.add('active');
          else btn.classList.remove('active');
        }
      });

      const lbl = document.getElementById('lbl_whru_count');
      if (lbl) lbl.innerText = `(${state.n_boilers} Adet Aktif)`;

      // Equal flow split initialization across active boilers
      const equalSplit = 1.0 / state.n_boilers;
      for (let i = 0; i < 5; i++) {
        if (!state.boilers[i]) {
          state.boilers[i] = { m_flue: 18.0, T_flue_in: 480.0, UA: 35.0, split: 0.0 };
        }
        state.boilers[i].split = splits ? splits[i] : (i < state.n_boilers) ? equalSplit : 0.0;
      }

      // Toggle SVG visibility for elements 2..5
      for (let i = 2; i <= 5; i++) {
        const isShown = (i <= state.n_boilers);
        document.querySelectorAll(`.whru${i}-element`).forEach(el => {
          el.style.display = isShown ? '' : 'none';
        });
      }

      layoutSchematic();

      const boilerSub = document.getElementById('kpi_boiler_sub');
      if (boilerSub) {
        boilerSub.innerText = `${state.n_boilers} Kazan (${state.n_boilers === 1 ? 'Tekil' : 'Paralel'})`;
      }

      // Fallback selection if current selected boiler was removed
      const selIdxMatch = state.selected_eq.match(/boiler_([1-5])/);
      if (selIdxMatch) {
        const selIdx = parseInt(selIdxMatch[1]);
        if (selIdx > state.n_boilers) {
          state.selected_eq = `boiler_${state.n_boilers}`;
        }
      }

      refreshInspector();
      recalculate();
      if (typeof window.sync3DBoilerCount === "function") {
        try { window.sync3DBoilerCount(state.n_boilers); } catch (e) {}
      }
    }

    // Close the gap that unused boiler positions leave, so the drawing fills the panel
    let _svgBaseVB = [30, 8, 1435, 552];
    let _svgZoom = { scale: 1, dx: 0, dy: 0 };
    function applySchematicViewBox() {
      const [bx, by, bw, bh] = _svgBaseVB;
      const nw = bw * _svgZoom.scale, nh = bh * _svgZoom.scale;
      const nx = bx + (bw - nw) / 2 + _svgZoom.dx;
      const ny = by + (bh - nh) / 2 + _svgZoom.dy;
      const svg = document.getElementById('schematic_svg');
      if (svg) svg.setAttribute('viewBox', `${nx.toFixed(1)} ${ny.toFixed(1)} ${nw.toFixed(1)} ${nh.toFixed(1)}`);
    }
    function zoomSchematic(factor) {
      _svgZoom.scale = Math.max(0.35, Math.min(2.5, _svgZoom.scale * factor));
      applySchematicViewBox();
    }
    function resetSchematicView() {
      _svgZoom = { scale: 1, dx: 0, dy: 0 };
      applySchematicViewBox();
    }
    window.zoomSchematic = zoomSchematic;
    window.resetSchematicView = resetSchematicView;

    function layoutSchematic() {
      const dx = 90 - (5 - Math.max(2, state.n_boilers)) * 110;
      document.querySelectorAll('.pid-downstream').forEach(g => g.setAttribute('transform', `translate(${dx}, 0)`));
      const setD = (id, d) => ['', '_flow', '_hit'].forEach(suffix => {
        const el = document.getElementById(id + suffix); // the _hit copy exists only after initFlowView2D
        if (el) el.setAttribute('d', d);
      });
      setD('pipe_oil_sup_manifold', `M 135 80 L ${680 + dx} 80 L ${680 + dx} 140 L ${700 + dx} 140`);
      setD('pipe_mixed_to_pump', `M ${820 + dx} 460 L 350 460 L 350 450`);
      _svgBaseVB = [30, 8, 1435 + dx, 552];
      applySchematicViewBox();
    }

    function setCondenserType(type) {
      state.condenser_type = type;
      if (type === 'air') {
        if (state.P_cond_bar < 1.8) state.P_cond_bar = 2.0;
        if (state.T_cp_in < 55.0) state.T_cp_in = 55.0;
      } else {
        if (state.P_cond_bar > 1.8) state.P_cond_bar = 1.5;
        if (state.T_cp_in > 50.0) state.T_cp_in = 45.0;
      }
      recalculate();
      if (state.selected_eq === 'condenser') {
        selectEquipment('condenser');
      }
    }

    function setShInletMode(manual) {
      state.is_manual_t_sh_in = manual;
      if (manual && state.T_oil_sh_in === null) {
        state.T_oil_sh_in = 288.0;
      }
      recalculate();
      if (state.selected_eq === 'superheater') {
        selectEquipment('superheater');
      }
    }

    // Active ORC fluid helper
    function getActiveOrcFluid() {
      return ORC_FLUIDS[state.orc_fluid_sel] || ORC_FLUIDS['Cyclopentane'];
    }

    // Monotonic linear interpolation helper for CoolProp saturation tables
    function _satInterp(xs, ys, x, logX = false) {
      const n = xs.length;
      if (n < 2 || x < xs[0] || x > xs[n - 1]) return null;
      let i = 0;
      while (i < n - 2 && xs[i + 1] < x) i++;
      const x0 = logX ? Math.log(xs[i]) : xs[i];
      const x1 = logX ? Math.log(xs[i + 1]) : xs[i + 1];
      const xv = logX ? Math.log(x) : x;
      const w = x1 > x0 ? (xv - x0) / (x1 - x0) : 0.0;
      return ys[i] + w * (ys[i + 1] - ys[i]);
    }

    // Saturation temperature for selectable ORC fluid (CoolProp log-P table with Antoine fallback)
    function orcFluidTsat(p_bar, fluidKey) {
      const key = fluidKey || state.orc_fluid_sel;
      const sat = (typeof ORC_TURB_TABLES !== 'undefined' && ORC_TURB_TABLES[key]) ? ORC_TURB_TABLES[key].sat : null;
      if (sat && sat.p && sat.p.length >= 2) {
        const t = _satInterp(sat.p, sat.t, p_bar, true);
        if (t !== null) return t;
      }
      const f = ORC_FLUIDS[key] || ORC_FLUIDS['Cyclopentane'];
      const p_mmhg = Math.max(0.05, Math.min(f.p_crit * 0.95, p_bar)) * 750.06168;
      const log_p = Math.log10(p_mmhg);
      const [A, B, C] = f.antoine;
      const denom = A - log_p;
      if (denom <= 0.02) return f.t_crit * 0.98;
      const t_calc = (B / denom) - C;
      return Math.max(-20.0, Math.min(f.t_crit, t_calc));
    }

    // Exact inverse of orcFluidTsat: pressure at which the fluid condenses at t_c
    function orcFluidPsat(t_c, fluidKey) {
      const key = fluidKey || state.orc_fluid_sel;
      const sat = (typeof ORC_TURB_TABLES !== 'undefined' && ORC_TURB_TABLES[key]) ? ORC_TURB_TABLES[key].sat : null;
      if (sat && sat.t && sat.t.length >= 2 && t_c >= sat.t[0] && t_c <= sat.t[sat.t.length - 1]) {
        if (!sat._lnp) sat._lnp = sat.p.map(Math.log);
        const lnP = _satInterp(sat.t, sat._lnp, t_c, false);
        if (lnP !== null) return Math.exp(lnP);
      }
      const f = ORC_FLUIDS[key] || ORC_FLUIDS['Cyclopentane'];
      const [A, B, C] = f.antoine;
      return Math.min(f.p_crit * 0.95, Math.pow(10, A - B / (t_c + C)) / 750.06168);
    }

    // Latent heat of vaporization (CoolProp saturation table with Watson fallback)
    function orcFluidHfg(t_c, fluidKey) {
      const key = fluidKey || state.orc_fluid_sel;
      const sat = (typeof ORC_TURB_TABLES !== 'undefined' && ORC_TURB_TABLES[key]) ? ORC_TURB_TABLES[key].sat : null;
      if (sat && sat.t && sat.t.length >= 2) {
        const hfgKj = _satInterp(sat.t, sat.hfg, t_c, false);
        if (hfgKj !== null) return hfgKj * 1000.0;
      }
      const f = ORC_FLUIDS[key] || ORC_FLUIDS['Cyclopentane'];
      const t = Math.max(-20.0, Math.min(f.t_crit - 1.0, t_c));
      const tr = Math.max(0.01, (f.t_crit - t) / (f.t_crit - f.t_boil));
      return f.h_fg_ref * Math.pow(tr, 0.38);
    }

    // Mean liquid cp between t_liq_in and t_sat from CoolProp saturated liquid enthalpy (fallback: constant cp_liq)
    function orcFluidCpLiq(t_sat, t_liq_in, fluidKey, fallbackCp) {
      const key = fluidKey || state.orc_fluid_sel;
      const sat = (typeof ORC_TURB_TABLES !== 'undefined' && ORC_TURB_TABLES[key]) ? ORC_TURB_TABLES[key].sat : null;
      if (sat && sat.t && sat.hl && sat.t.length >= 2 && t_sat > t_liq_in + 0.5) {
        const hlSat = _satInterp(sat.t, sat.hl, t_sat, false);
        const hlIn = _satInterp(sat.t, sat.hl, t_liq_in, false);
        if (hlSat !== null && hlIn !== null && hlSat > hlIn) {
          return ((hlSat - hlIn) * 1000.0) / (t_sat - t_liq_in);
        }
      }
      return fallbackCp;
    }

    // Backward compatibility alias for tests
    function cyclopentaneTsat(p_bar) {
      return orcFluidTsat(p_bar, 'Cyclopentane');
    }

    // ---- Units on screen. State, solver and saved files always stay in °C, bar and kg/s ----
    const UNIT_SETS = { // shown = value * factor + offset
      t: { '°C': [1, 0], '°F': [1.8, 32], 'K': [1, 273.15] },
      p: { 'bar': [1, 0], 'kPa': [100, 0], 'MPa': [0.1, 0], 'psi': [14.503774, 0], 'kg/cm²': [1.0197162, 0] },
      m: { 'kg/s': [1, 0], 'kg/h': [3600, 0], 't/h': [3.6, 0], 'lb/s': [2.2046226, 0] }
    };
    const UNIT_KIND = { '°C': 't', 'Δ°C': 't', 'bar': 'p', 'kg/s': 'm' }; // Δ°C is a temperature difference: no offset
    const units = { t: '°C', p: 'bar', m: 'kg/s' };
    try { // a preference of this browser, not part of the plant
      const saved = JSON.parse(localStorage.getItem('orc_units') || '{}');
      Object.keys(units).forEach(kind => { if (UNIT_SETS[kind][saved[kind]]) units[kind] = saved[kind]; });
    } catch (e) { /* storage blocked: the choice lasts until the page closes */ }

    function unitInfo(base) {
      const kind = UNIT_KIND[base];
      if (!kind) return { k: 1, offset: 0, name: base };
      const [k, offset] = UNIT_SETS[kind][units[kind]];
      return { k, offset: base === 'Δ°C' ? 0 : offset, name: units[kind] };
    }
    const uName = base => unitInfo(base).name;
    const toShown = (v, base) => { const u = unitInfo(base); return v * u.k + u.offset; };
    const fromShown = (v, base) => { const u = unitInfo(base); return u.k === 1 && !u.offset ? v : +((v - u.offset) / u.k).toFixed(6); };
    // Same precision as in the base unit: 0.35 bar is 35 kPa, 32.0 kg/s is 115200 kg/h
    const uNum = (v, digits, base) => toShown(v, base).toFixed(Math.max(0, digits - Math.floor(Math.log10(unitInfo(base).k) + 0.3)));
    const uT = (v, digits) => `${uNum(v, digits, '°C')} ${uName('°C')}`;
    const uDT = (v, digits) => `${uNum(v, digits, 'Δ°C')} ${uName('Δ°C')}`;
    const uP = (v, digits) => `${uNum(v, digits, 'bar')} ${uName('bar')}`;
    const uM = (v, digits) => `${uNum(v, digits, 'kg/s')} ${uName('kg/s')}`;

    function setUnit(kind, name) {
      if (!UNIT_SETS[kind][name]) return;
      units[kind] = name;
      try { localStorage.setItem('orc_units', JSON.stringify(units)); } catch (e) { /* see above */ }
      selectEquipment(state.selected_eq);
      recalculate();
      renderChange(false);
    }

    function escHtml(s) {
      return String(s ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
    }

    function fillUnitSelects() {
      Object.entries(UNIT_SETS).forEach(([kind, set]) => {
        const sel = document.getElementById('sel_unit_' + kind);
        if (sel) sel.innerHTML = Object.keys(set).map(u => `<option value="${escHtml(u)}" ${units[kind] === u ? 'selected' : ''}>${escHtml(u)}</option>`).join('');
      });
    }

    // Oil properties at a temperature. A listed oil always follows its table; only an oil without one uses typed values
    function oilProps(tempC, s = state) {
      const out = { t: tempC, rho: s.oil_rho || 880.0, cp: s.oil_cp || 2300.0, mu: s.oil_mu || 0.00085, k: s.oil_k || 0.115 };
      const table = OIL_TABLES[s.oil_fluid_sel];
      if (table) {
        const x = Math.max(0.0, Math.min(table.cp.length - 1.001, (tempC - table.t0) / table.dt));
        const i = Math.floor(x);
        ['rho', 'cp', 'mu', 'k'].forEach(k => { out[k] = table[k][i] * Math.pow(table[k][i + 1] / table[k][i], x - i); });
      }
      return out;
    }

    function oilSource(name) {
      const oil = OIL_TABLES[name];
      if (!oil) return '';
      if (oil.note) return '⚠️ ' + oil.note;
      return oil.grade === 'manufacturer' ? 'Kaynak: üretici verisi, ara sıcaklıklar interpolasyonla bulunur.'
        : '⚠️ Bu yağın üretici tablosu bulunamadı, değerler yaklaşıktır.';
    }

    // Oil properties at the pump inlet, as the property fields show them
    function shownOil() {
      const oil = oilProps(window.latestCalcResult ? window.latestCalcResult.operating_point.T_oil_return_C : 250.0);
      return { rho: Math.round(oil.rho), cp: Math.round(oil.cp), mu: +oil.mu.toFixed(5), k: +oil.k.toFixed(4) };
    }

    // Listed oil: read-only, taken from its table. Custom oil: editable
    function oilField(prop, label, min, max, step, unit) {
      const val = shownOil()[prop];
      if (!OIL_TABLES[state.oil_fluid_sel]) return makeParamControl('oil_' + prop, label, min, max, step, val, unit);
      return `
        <div class="param-group">
          <div class="param-title">
            <span>🔒 ${label}</span>
            <div class="param-num-wrap">
              <input type="number" class="param-num-input" id="num_oil_${prop}" value="${val}" readonly aria-label="${label}, yağ tablosundan">
              <span class="param-unit-badge">${unit}</span>
            </div>
          </div>
        </div>
      `;
    }

    // Oil streams in each pipe panel: [line, column title, pump side for a line whose pressure depends on it]
    const PIPE_OILS = {
      pipe_supply: [['oil_sup', 'Kazan çıkışı'], ['oil_sh_in', 'Kızdırıcı girişi']],
      pipe_boiler_inlet: [['oil_mixed', 'Pompa çıkışı', 'out']],
      pipe_bypass: [['bypass', 'By-pass']],
      pipe_return: [['oil_ret', 'Evaporatör çıkışı'], ['oil_mixed', 'Pompa girişi', 'in']],
      pipe_oil_mid: [['oil_mid', 'Kızdırıcı çıkışı']]
    };

    // The oil flowing in one line right now
    function lineOil(line, pumpSide) {
      const res = window.latestCalcResult;
      const m = { oil_sup: state.m_oil, oil_mixed: state.m_oil, bypass: res.valve.m_bypass_kg_s }[line] ?? res.valve.m_active_kg_s;
      return { ...oilProps(res.lines[line]), m, bar: pumpSide ? res.pump_oil_bar[pumpSide] : res.lines_bar[line] };
    }

    function oilLineTable(eq) {
      if (!window.latestCalcResult || !PIPE_OILS[eq]) return '';
      const oils = PIPE_OILS[eq].map(([line, , side]) => lineOil(line, side));
      const row = (name, get) => `<tr><th scope="row">${name}</th>${oils.map(o => `<td>${get(o)}</td>`).join('')}</tr>`;
      return `
        <table class="oil-table">
          <caption>Bu hattaki yağ, canlı (${escHtml(state.oil_fluid_sel)})</caption>
          <thead><tr><th scope="col"></th>${PIPE_OILS[eq].map(x => `<th scope="col">${x[1]}</th>`).join('')}</tr></thead>
          <tbody>
            ${row(`Sıcaklık, ${uName('°C')}`, o => uNum(o.t, 1, '°C'))}
            ${row(`Basınç, ${uName('bar')}`, o => uNum(o.bar, 2, 'bar'))}
            ${row(`Debi, ${uName('kg/s')}`, o => uNum(o.m, 1, 'kg/s'))}
            ${row('Yoğunluk, kg/m³', o => o.rho.toFixed(0))}
            ${row('Özgül ısı, J/kgK', o => o.cp.toFixed(0))}
            ${row('Viskozite, mPa·s', o => (o.mu * 1000).toFixed(2))}
            ${row('Kinematik viskozite, cSt', o => (o.mu / o.rho * 1e6).toFixed(2))}
            ${row('Isıl iletkenlik, W/mK', o => o.k.toFixed(4))}
          </tbody>
        </table>`;
    }

    // Where and at what temperature the locked oil fields are read
    function oilLiveNote() {
      const t = window.latestCalcResult ? window.latestCalcResult.operating_point.T_oil_return_C : 250.0;
      return OIL_TABLES[state.oil_fluid_sel] ? `🔒 Canlı değerler: pompa girişindeki yağ, ${uT(t, 1)}` : '';
    }

    function refreshOilFields() {
      const table = document.getElementById('oil_line_live'), note = document.getElementById('oil_live_note');
      if (table) table.innerHTML = oilLineTable(state.selected_eq);
      if (note) note.textContent = oilLiveNote();
      Object.entries(shownOil()).forEach(([k, v]) => ['num_oil_', 'rng_oil_'].forEach(id => {
        const field = document.getElementById(id + k);
        if (field && field !== document.activeElement) field.value = v;
      }));
    }

    // Mean cp between two temperatures, from the oil's enthalpy: sections that meet at the same temperature then
    // carry exactly the same heat, whatever cp each of them uses
    function oilCpMean(t1, t2, s = state) {
      if (Math.abs(t1 - t2) < 0.01) return oilProps((t1 + t2) / 2.0, s).cp;
      const lo = Math.min(t1, t2), hi = Math.max(t1, t2);
      const nodes = [lo];
      for (let t = Math.floor(lo / 20.0) * 20.0 + 20.0; t < hi; t += 20.0) nodes.push(t);
      nodes.push(hi);
      let heat = 0.0;
      for (let i = 1; i < nodes.length; i++) {
        const a = nodes[i - 1], b = nodes[i];
        heat += (b - a) * (oilProps(a, s).cp + 4.0 * oilProps((a + b) / 2.0, s).cp + oilProps(b, s).cp) / 6.0;
      }
      return heat / (hi - lo);
    }

    // Oil-side film and pressure loss against the design point, for the oil at its new temperature (flow is scaled apart)
    const oilFilmRatio = (oil, ref, flowExp) => ref
      ? Math.pow(oil.k / ref.k, 2.0 / 3.0) * Math.pow(oil.cp / ref.cp, 1.0 / 3.0) * Math.pow(ref.mu / oil.mu, flowExp - 1.0 / 3.0) : 1.0;
    // shortcut: turbulent flow (dp ~ m^1.85), below about 100 °C the real loss is higher
    const oilLossRatio = (oil, ref) => ref ? (ref.rho / oil.rho) * Math.pow(oil.mu / ref.mu, 0.15) : 1.0;

    // LMTD cross-flow / counterflow solver (supports Custom & HT formulation)
    function calcHxLMTD(c_hot, c_cold, ua, t_h_in, t_c_in, isHt = false, s = state) {
      if (c_hot <= 1e-4 || c_cold <= 1e-4 || ua <= 1e-4 || t_h_in <= t_c_in) {
        return { q: 0.0, t_h_out: t_h_in, t_c_out: t_c_in };
      }
      const q_max = Math.min(c_hot, c_cold) * (t_h_in - t_c_in);
      const isParallel = s.whru_flow_type === FLOW_LABELS.parallel;
      let F = 0.95; // Cross-flow serpentine default
      if (s.whru_flow_type === FLOW_LABELS.counter || isParallel) {
        F = 1.0;
      }
      const ntu = ua / Math.min(c_hot, c_cold);
      const cr = Math.min(c_hot, c_cold) / Math.max(c_hot, c_cold);
      let eps = isParallel
        ? (1.0 - Math.exp(-ntu * (1.0 + cr))) / (1.0 + cr)
        : (cr < 1.0)
          ? (1.0 - Math.exp(-ntu * (1.0 - cr))) / (1.0 - cr * Math.exp(-ntu * (1.0 - cr)))
          : ntu / (1.0 + ntu);
      let q = Math.max(0.0, Math.min(q_max * 0.98, eps * q_max * F));

      for (let step = 0; step < 6; step++) {
        const t_h_out = t_h_in - q / c_hot;
        const t_c_out = t_c_in + q / c_cold;
        const raw1 = isParallel ? (t_h_in - t_c_in) : (t_h_in - t_c_out);
        const raw2 = isParallel ? (t_h_out - t_c_out) : (t_h_out - t_c_in);
        if (raw1 <= 0.0 || raw2 <= 0.0) {
          q *= 0.5;
          continue;
        }
        const dt1 = Math.max(0.05, raw1);
        const dt2 = Math.max(0.05, raw2);
        let lmtd = (Math.abs(dt1 - dt2) < 0.05) ? (dt1 + dt2) / 2.0 : (dt1 - dt2) / Math.log(dt1 / dt2);
        if (isHt && s.whru_flow_type !== FLOW_LABELS.counter && !isParallel) {
          const P = Math.max(0.01, Math.min(0.95, (t_c_out - t_c_in) / Math.max(0.1, t_h_in - t_c_in)));
          const R = Math.max(0.05, Math.min(20.0, (t_h_in - t_h_out) / Math.max(0.1, t_c_out - t_c_in)));
          F = Math.max(0.5, Math.min(0.99, 1.0 - (0.08 / (1.0 + R)) * Math.pow(P, 1.4)));
        }
        const q_calc = ua * F * lmtd;
        q = 0.5 * q + 0.5 * q_calc;
        q = Math.max(0.0, Math.min(q_max * 0.99, q));
      }
      return {
        q: q,
        t_h_out: t_h_in - q / c_hot,
        t_c_out: t_c_in + q / c_cold
      };
    }

    // Heat exchanger solver router matching SOLVER_OPTIONS
    function calcHx(c_hot, c_cold, ua, t_h_in, t_c_in, s = state) {
      const method = s.whru_solver_method || 'Kendi Algoritmamız (Epsilon-NTU)';
      if (String(method).toLowerCase().includes('lmtd')) {
        const isHt = String(method).toLowerCase().includes('ht');
        return calcHxLMTD(c_hot, c_cold, ua, t_h_in, t_c_in, isHt, s);
      }
      // Epsilon-NTU routing (Kendi Algoritmamız or HT Kütüphanesi)
      if (c_hot <= 1e-4 || c_cold <= 1e-4 || ua <= 1e-4 || t_h_in <= t_c_in) {
        return { q: 0.0, t_h_out: t_h_in, t_c_out: t_c_in };
      }
      const c_min = Math.min(c_hot, c_cold);
      const c_max = Math.max(c_hot, c_cold);
      const cr = c_min / c_max;
      const ntu = ua / c_min;

      let eps = 0.5;
      if (s.whru_flow_type === FLOW_LABELS.counter) {
        eps = (cr < 1.0)
          ? (1.0 - Math.exp(-ntu * (1.0 - cr))) / (1.0 - cr * Math.exp(-ntu * (1.0 - cr)))
          : ntu / (1.0 + ntu);
      } else if (s.whru_flow_type === FLOW_LABELS.parallel) {
        eps = (1.0 - Math.exp(-ntu * (1.0 + cr))) / (1.0 + cr);
      } else if (s.whru_flow_type === FLOW_LABELS.mixed && cr >= 1e-4) {
        // Flue gas (outside the tubes) is the mixed stream, as in heat_exchanger.solve_ntu
        eps = (c_hot >= c_cold)
          ? (1.0 / cr) * (1.0 - Math.exp(-cr * (1.0 - Math.exp(-ntu))))
          : 1.0 - Math.exp(-(1.0 / cr) * (1.0 - Math.exp(-cr * ntu)));
      } else {
        // Çapraz Akış (Her İki Akışkan Karışmamış) - Cross-flow unmixed
        if (cr < 1e-4) {
          eps = 1.0 - Math.exp(-ntu);
        } else {
          const inner = Math.exp(-Math.min(100.0, cr * Math.pow(ntu, 0.78))) - 1.0;
          const outer = (1.0 / cr) * Math.pow(ntu, 0.22) * inner;
          eps = 1.0 - Math.exp(Math.max(-100.0, outer));
        }
      }
      eps = Math.max(0.0, Math.min(0.98, eps));
      const q = eps * c_min * (t_h_in - t_c_in);
      return {
        q: q,
        t_h_out: t_h_in - q / c_hot,
        t_c_out: t_c_in + q / c_cold
      };
    }

    // Darcy-Weisbach & Swamee-Jain rigorous hydraulic calculation helper
    function calcPipeDarcy(di_mm, length_m, mass_flow_kg_s, rho, mu, roughness_mm = 0.045) {
      const d_m = Math.max(0.02, di_mm / 1000.0);
      const l_m = Math.max(1.0, length_m);
      const rough_m = Math.max(1e-6, roughness_mm / 1000.0);
      const area = (Math.PI * d_m * d_m) / 4.0;
      const v = (mass_flow_kg_s > 0 && area > 0) ? (mass_flow_kg_s / rho) / area : 0.0;
      const re = (v > 0) ? (rho * v * d_m) / mu : 0.0;

      let f = 0.02;
      if (re > 0) {
        if (re < 2300) {
          f = 64.0 / re;
        } else if (re < 4000) {
          // Smooth transition between laminar and turbulent Swamee-Jain
          const f_lam_trans = 64.0 / 2300.0;
          const term1 = (rough_m / d_m) / 3.7;
          const term2 = 5.74 / Math.pow(4000.0, 0.9);
          const f_turb_trans = 0.25 / Math.pow(Math.log10(term1 + term2), 2);
          const weight = (re - 2300.0) / (4000.0 - 2300.0);
          f = (1.0 - weight) * f_lam_trans + weight * f_turb_trans;
        } else {
          const term1 = (rough_m / d_m) / 3.7;
          const term2 = 5.74 / Math.pow(re, 0.9);
          f = 0.25 / Math.pow(Math.log10(term1 + term2), 2);
          f = Math.max(0.008, Math.min(0.08, f));
        }
      }
      f = Math.max(0.008, f);
      const dp_pa = f * (l_m / d_m) * (rho * v * v / 2.0);
      const dp_bar = dp_pa / 1e5;
      return { v, re, f, dp_bar, dp_pa };
    }

    // Valves, bends and filter: grows with flow squared, includes laminar Crane/Hooper loss factor
    const fittingLoss = (s, rho, re = 1e5) => {
      const lamFactor = re < 2300.0 ? (1.0 + 300.0 / Math.max(10.0, re)) : 1.0;
      return (s.fit_dp_bar || 0.0) * Math.pow(s.m_oil / 32.0, 2) * (850.0 / rho) * lamFactor;
    };

    // ANSI/HI 9.6.7 centrifugal pump viscosity efficiency derating factor (approximate curve)
    const hiViscEtaFactor = (cSt) => {
      if (cSt <= 10.0) return 1.0;
      const f = 1.0 - 0.37 * Math.log10(cSt / 10.0);
      return Math.max(0.30, Math.min(1.0, f));
    };

    // Eastman Therminol 66 vapor pressure [Pa] (matches orc_system_model.py)
    const oilVaporPressurePa = (t_c) => {
      const t = Math.max(0.0, Math.min(360.0, t_c));
      const log10_p_bar = 4.190 - (2235.0 / (t + 175.0));
      return Math.max(10.0, Math.pow(10.0, Math.max(-6.0, Math.min(1.0, log10_p_bar))) * 1e5);
    };

    // The oil circuit at start-up: the same flow with the whole loop full of oil at one low temperature.
    // shortcut: boilers and exchangers scale like a 25 mm tube at 1.5 m/s, until their real tube sizes are linked
    function coldStart(s, d) {
      const tubeLoss = (oil, ref) => calcPipeDarcy(25.0, 1.0, 1.5 * ref.rho * Math.PI * 0.025 * 0.025 / 4.0, oil.rho, oil.mu).dp_bar;
      const scaled = (dp, oil, ref) => dp * tubeLoss(oil, ref) / tubeLoss(ref, ref);
      const eta_motor = s.eta_motor || 0.92;
      return [20.0, 50.0, 80.0, 120.0, 160.0].map(t => {
        const oil = oilProps(t, s);
        const line = (p, m) => calcPipeDarcy(p.di_mm, p.length_m, m, oil.rho, oil.mu, p.roughness_mm);
        const main = line(s.pipes.return_line, s.m_oil);
        const dp_hx_cold = scaled(d.dp_sh_bar, oil, d.oil.sh) + scaled(d.dp_ph_bar, oil, d.oil.ph);
        const dp_branch = Math.max(line(s.pipes.supply, d.m_active).dp_bar + dp_hx_cold, s.bypass_ratio > 0.01 ? line(s.pipes.bypass, d.m_bypass).dp_bar : 0.0);
        const dp_bar = line(s.pipes.boiler_inlet, s.m_oil).dp_bar + main.dp_bar + dp_branch + scaled(d.max_dp, oil, d.oil.boiler) + fittingLoss(s, oil.rho, main.re);
        const cSt = oil.mu / oil.rho * 1e6;
        const eta_eff = (s.pump_eff || 0.75) * hiViscEtaFactor(cSt);
        const W_kW = (s.m_oil / oil.rho) * dp_bar * 1e5 / (eta_eff * eta_motor) / 1000.0;
        return { t, cSt, re: main.re, dp_bar, W_kW, thick: cSt > 300.0, overload: s.pump_motor_kw > 0 && W_kW > s.pump_motor_kw };
      });
    }

    // Automatically balance flow across active WHRU boilers
    function autoBalanceBoilerFlows() {
      const eqSplit = 1.0 / state.n_boilers;
      for (let i = 0; i < state.n_boilers; i++) {
        state.boilers[i].split = eqSplit;
        const numEl = document.getElementById(`num_b${i+1}_split`);
        if (numEl) numEl.value = Math.round(eqSplit * 100);
        const rngEl = document.getElementById(`rng_b${i+1}_split`);
        if (rngEl) rngEl.value = Math.round(eqSplit * 100);
        const flowEl = document.getElementById(`num_b${i+1}_m_oil`);
        if (flowEl) flowEl.value = uNum(eqSplit * state.m_oil, 1, 'kg/s');
      }
      recalculate();
      if (state.selected_eq && state.selected_eq.startsWith('boiler')) {
        selectEquipment(state.selected_eq);
      }
    }

    // Change active ORC working fluid
    function setOrcFluid(fluidKey) {
      if (!ORC_FLUIDS[fluidKey]) return;
      state.orc_fluid_sel = fluidKey;
      if (fluidKey === 'Toluene') {
        state.P_evap_bar = 8.0;
        state.P_cond_bar = 0.4;
      } else if (fluidKey.includes('R245fa') || fluidKey.includes('R1233zd')) {
        state.P_evap_bar = 18.0;
        state.P_cond_bar = 2.5;
      } else {
        state.P_evap_bar = 14.0;
        state.P_cond_bar = 1.5;
      }
      selectEquipment('turbine');
      recalculate();
    }

    // Change active thermal oil
    function setThermalOil(oilKey) {
      if (!THERMAL_OILS[oilKey]) return;
      const custom = oilKey === 'Custom Oil';
      const shown = shownOil(); // a custom oil starts from the values on screen, so nothing jumps
      state.oil_fluid_sel = oilKey;
      // A custom oil has no entry of its own in the app's fluid list, so its properties go with it
      state.oil_manual = custom ? ['oil_rho', 'oil_cp', 'oil_mu', 'oil_k'] : [];
      const o = custom ? shown : oilProps(250.0);
      ['rho', 'cp', 'mu', 'k'].forEach(k => { state['oil_' + k] = o[k]; });
      selectEquipment('pump');
      recalculate();
    }

    // Change WHRU solver algorithm (matches SOLVER_OPTIONS)
    function setWhruSolverMethod(method) {
      state.whru_solver_method = method;
      recalculate();
      if (state.selected_eq && state.selected_eq.startsWith('boiler')) {
        selectEquipment(state.selected_eq);
      }
    }

    // Change WHRU flow type
    function setWhruFlowType(ft) {
      state.whru_flow_type = ft;
      recalculate();
      if (state.selected_eq && state.selected_eq.startsWith('boiler')) {
        selectEquipment(state.selected_eq);
      }
    }

    // Change WHRU calculation purpose
    function setWhruCalcPurpose(cp) {
      state.whru_calc_purpose = cp;
      // The target temperatures only appear in this mode; send the shown values along with it
      if (cp === PURPOSE_OPTIONS[1]) ['whru_T_hot_out_opt', 'whru_T_cold_out_opt'].forEach(k => delete liveLink.known[k]);
      recalculate();
      if (state.selected_eq && state.selected_eq.startsWith('boiler')) {
        selectEquipment(state.selected_eq);
      }
    }

    // Change WHRU U mode
    function setWhruUMode(um) {
      state.whru_u_mode = um;
      recalculate();
      if (state.selected_eq && state.selected_eq.startsWith('boiler')) {
        selectEquipment(state.selected_eq);
      }
    }

    // Change WHRU Exchanger Type
    function setWhruExchType(et) {
      state.whru_exch_type = et;
      const flows = EXCH_FLOWS[et];
      if (flows && !flows.includes(state.whru_flow_type)) state.whru_flow_type = flows[0];
      recalculate();
      if (state.selected_eq && state.selected_eq.startsWith('boiler')) {
        selectEquipment(state.selected_eq);
      }
    }

    // Change SH TEMA Type
    function setShTemaType(val) {
      state.sh_tema_type = val;
      recalculate();
      if (state.selected_eq === 'superheater') {
        selectEquipment('superheater');
      }
    }

    function setUaBasis(val) {
      state.ua_basis = val;
      recalculate();
      selectEquipment(state.selected_eq);
    }

    // What the entered UA stands for, and what the fouling does to it
    const foulingControls = (hx) => `
        <div class="param-group">
          <div class="param-title"><span>Girilen UA Değeri</span></div>
          <select class="param-select" aria-label="Girilen UA değeri" onchange="setUaBasis(this.value)">
            <option value="design" ${state.ua_basis === 'design' ? 'selected' : ''}>Tasarım kirliliği dahil</option>
            <option value="clean" ${state.ua_basis === 'clean' ? 'selected' : ''}>Temiz eşanjör</option>
          </select>
        </div>
        ${makeParamControl(`${hx}_U_design`, 'Tasarım Isı Geçiş Katsayısı (U)', 20, 1500, 10, state[`${hx}_U_design`], 'W/m²K')}
        <p class="oil-note" id="${hx}_fouling_note" style="margin-bottom:8px;">${foulingNote(hx)}</p>`;
    const foulingNote = (hx) => {
      const change = (1.0 / (1.0 + foulingExtra(state, hx)) - 1.0) * 100.0;
      return `Kirlilik ısı geçişini ${Math.abs(change) < 0.05 ? 'şu an değiştirmiyor' : `şu an %${Math.abs(change).toFixed(1)} ${change < 0 ? 'düşürüyor' : 'artırıyor'}`}. ${state.ua_basis === 'clean' ? 'Girilen UA temiz eşanjör değeri kabul edildi.' : `Girilen UA'nın içinde ${DESIGN_FOULING} m²K/W toplam tasarım kirliliği olduğu kabul edildi.`} U için ${hx === 'sh' ? 150 : 350} W/m²K başlangıç varsayımıdır, veri sayfasındaki değeri girin.`;
    };

    // Change Preheater/Evaporator TEMA Type
    function setStTemaType(val) {
      state.st_tema_type = val;
      recalculate();
      if (state.selected_eq === 'preheater') {
        selectEquipment('preheater');
      }
    }

    // Change Steam Dome Demister Type
    function setStDemisterType(val) {
      state.st_demister_type = val;
      recalculate();
      if (state.selected_eq === 'preheater') {
        selectEquipment('preheater');
      }
    }

    // Toggle Condenser Multi-Zone Analysis
    function setMultizoneToggle(checked) {
      state.enable_multizone = checked;
      recalculate();
      if (state.selected_eq === 'condenser') {
        selectEquipment('condenser');
      }
    }

    // Toggle internal Recuperator (HE-9302)
    function setRecuperatorToggle(checked) {
      state.enable_recuperator = Boolean(checked);
      recalculate();
      if (state.selected_eq === 'recuperator') {
        selectEquipment('recuperator');
      }
    }

    // Rigorous thermophysical properties of flue gas mixture (Ideal gas, Shomate Cp, Sutherland & Wilke viscosity)
    function calcFlueGasMixtureProperties(comp, basis = 'mole', tempC = 480.0) {
      const MW = {
        Nitrogen: 28.0134, Oxygen: 31.998, CarbonDioxide: 44.0095,
        Water: 18.0153, SulfurDioxide: 64.066, Argon: 39.948,
        CarbonMonoxide: 28.0101, Methane: 16.0425, Hydrogen: 2.01588
      };
      const t_c = Math.max(20.0, Math.min(800.0, tempC));
      const t_k = t_c + 273.15;

      let tot = 0;
      for (const k in comp) {
        const val = parseFloat(comp[k]);
        if (!isNaN(val) && val > 0 && MW[k]) tot += val;
      }
      if (tot <= 0) tot = 100.0;

      const raw = {};
      for (const k in comp) {
        const val = parseFloat(comp[k]);
        if (!isNaN(val) && val > 0 && MW[k]) raw[k] = val / tot;
      }

      let x = {}, w = {}, mw_mix = 28.9;
      if (basis === 'mass') {
        w = raw;
        let tot_moles = 0;
        for (const k in w) tot_moles += w[k] / MW[k];
        mw_mix = 1.0 / (tot_moles || 0.0345);
        for (const k in w) x[k] = (w[k] / MW[k]) / (tot_moles || 1.0);
      } else {
        x = raw;
        let tot_mass = 0;
        for (const k in x) tot_mass += x[k] * MW[k];
        mw_mix = tot_mass || 28.9;
        for (const k in x) w[k] = (x[k] * MW[k]) / (tot_mass || 1.0);
      }

      // Density (Ideal Gas Law at 101325 Pa)
      const rho = (101325.0 * mw_mix) / (8314.46 * t_k);

      // Pure gas cp [J/kgK]
      function getCpI(name, t) {
        if (name === 'Nitrogen') return 1030.0 + 0.165 * t;
        if (name === 'Oxygen') return 915.0 + 0.235 * t;
        if (name === 'CarbonDioxide') return 825.0 + 0.685 * t - 0.00018 * t * t;
        if (name === 'Water') return 1855.0 + 0.420 * t;
        if (name === 'SulfurDioxide') return 610.0 + 0.320 * t;
        if (name === 'Argon') return 520.3;
        if (name === 'CarbonMonoxide') return 1035.0 + 0.170 * t;
        if (name === 'Methane') return 2150.0 + 3.40 * t;
        if (name === 'Hydrogen') return 14300.0 + 0.85 * t;
        return 1050.0;
      }

      // Pure gas viscosity [Pa.s]
      function getMuI(name, tk) {
        const pMap = {
          Nitrogen: [1.78e-5, 0.72], Oxygen: [2.07e-5, 0.74],
          CarbonDioxide: [1.50e-5, 0.78], Water: [1.00e-5, 1.05],
          SulfurDioxide: [1.28e-5, 0.80], Argon: [2.29e-5, 0.72],
          CarbonMonoxide: [1.78e-5, 0.72], Methane: [1.12e-5, 0.78],
          Hydrogen: [0.89e-5, 0.68]
        };
        const p = pMap[name] || [1.8e-5, 0.72];
        return p[0] * Math.pow(tk / 300.0, p[1]);
      }

      // Mixture Cp
      let cp_mix = 0;
      for (const k in w) {
        cp_mix += w[k] * getCpI(k, t_c);
      }

      // Wilke Viscosity
      const keys = Object.keys(x);
      const n = keys.length;
      let mu_mix = 0.000032;
      if (n > 0) {
        const mu_list = keys.map(k => getMuI(k, t_k));
        const mw_list = keys.map(k => MW[k]);
        const x_list = keys.map(k => x[k]);

        const phi = Array.from({ length: n }, () => new Array(n).fill(1.0));
        for (let i = 0; i < n; i++) {
          for (let j = 0; j < n; j++) {
            if (i !== j) {
              const num = Math.pow(1.0 + Math.sqrt(mu_list[i] / mu_list[j]) * Math.pow(mw_list[j] / mw_list[i], 0.25), 2);
              const den = Math.sqrt(8.0 * (1.0 + mw_list[i] / mw_list[j]));
              phi[i][j] = num / den;
            }
          }
        }
        mu_mix = 0;
        for (let i = 0; i < n; i++) {
          let denom = 0;
          for (let j = 0; j < n; j++) denom += x_list[j] * phi[i][j];
          if (denom > 1e-12) mu_mix += (x_list[i] * mu_list[i]) / denom;
        }
      }

      const k_mix = mu_mix * (cp_mix + 1.25 * (8314.46 / mw_mix));

      return {
        cp: cp_mix,
        density: rho,
        mu: mu_mix,
        k: k_mix,
        mw: mw_mix
      };
    }

    function meanFlueInlet(s) {
      const active = s.boilers.slice(0, s.n_boilers);
      const m = active.reduce((a, b) => a + b.m_flue, 0.0);
      return m > 0 ? active.reduce((a, b) => a + b.m_flue * b.T_flue_in, 0.0) / m : active[0].T_flue_in;
    }

    // Update flue gas properties automatically from composition
    function updateFlueGasPropertiesFromMix() {
      if (state.flue_gas_is_manual && !state.flue_cp_auto) return;
      const t_fg = meanFlueInlet(state);
      const res = calcFlueGasMixtureProperties(state.flue_gas_mix, state.flue_gas_basis, t_fg);
      state.flue_gas_cp = res.cp;
      if (state.flue_gas_is_manual) return;
      state.flue_gas_rho = res.density;
      state.flue_gas_mu = res.mu;
      state.flue_gas_k = res.k;
    }

    // Apply standard combustion gas preset
    function applyFlueGasPreset(presetName, bNum = 1) {
      state.flue_gas_preset = presetName;
      if (presetName === 'Doğal Gaz') {
        state.flue_gas_mix = { Nitrogen: 76.0, Oxygen: 11.0, Water: 6.0, CarbonDioxide: 7.0, SulfurDioxide: 0.0, Argon: 0.0 };
      } else if (presetName === 'Kömür') {
        state.flue_gas_mix = { Nitrogen: 72.0, Oxygen: 6.0, Water: 6.0, CarbonDioxide: 15.0, SulfurDioxide: 1.0, Argon: 0.0 };
      } else if (presetName === 'Biyogaz') {
        state.flue_gas_mix = { Nitrogen: 65.0, Oxygen: 5.0, Water: 15.0, CarbonDioxide: 15.0, SulfurDioxide: 0.0, Argon: 0.0 };
      }
      state.flue_gas_is_manual = false;
      updateFlueGasPropertiesFromMix();
      recalculate();
      selectEquipment(`boiler_${bNum}`);
    }

    // Set mixture basis (mole vs mass)
    function setFlueGasBasis(basis, bNum = 1) {
      state.flue_gas_basis = basis;
      state.flue_gas_is_manual = false;
      updateFlueGasPropertiesFromMix();
      recalculate();
      selectEquipment(`boiler_${bNum}`);
    }

    // On component percentage change
    function onFlueGasCompChange(compName, val, bNum = 1) {
      const num = parseFloat(val) || 0.0;
      state.flue_gas_mix[compName] = Math.max(0.0, num);
      state.flue_gas_preset = 'Özel (Custom)';
      state.flue_gas_is_manual = false;
      updateFlueGasPropertiesFromMix();
      recalculate();
      selectEquipment(`boiler_${bNum}`);
    }

    // Reset manual overrides and recalculate from mixture
    function resetFlueGasToAuto(bNum = 1) {
      state.flue_gas_is_manual = false;
      updateFlueGasPropertiesFromMix();
      recalculate();
      selectEquipment(`boiler_${bNum}`);
    }

    // Select nominal DN for pipe segment
    function onPipeDnSelect(pKey, dn) {
      const dnMap = { 'DN80': 82.5, 'DN100': 102.3, 'DN125': 127.0, 'DN150': 154.0, 'DN200': 204.9, 'DN250': 254.5, 'DN300': 303.2 };
      if (state.pipes && state.pipes[pKey]) {
        state.pipes[pKey].dn = dn;
        if (dnMap[dn]) {
          state.pipes[pKey].di_mm = dnMap[dn];
          if (pKey === 'supply') state.pipe_di_mm = dnMap[dn];
        }
      }
      selectEquipment('pipe_' + (pKey === 'return_line' ? 'return' : pKey));
      recalculate();
    }

    // UA at other flows than the design flows: each side's film resistance follows (flow ratio)^exponent.
    // shortcut: resistance shares and exponents are typical values and leave out viscosity; replace with rated exchanger data
    const UA_FILMS = {
      boiler: { oil: 0.10, oilExp: 0.8, otherExp: 0.6 }, // oil in tubes, flue gas across finned tubes
      sh: { oil: 0.35, oilExp: 0.55, otherExp: 0.8 }, // oil in shell, vapour in tubes
      evap: { oil: 0.70, oilExp: 0.55, otherExp: 0.0 }, // oil side governs, boiling side kept
      pre: { oil: 0.50, oilExp: 0.55, otherExp: 0.8 }
    };
    function uaRatio(film, oilRatio, otherRatio, oilFilm = 1.0) {
      const r = x => Math.max(0.01, x);
      return 1.0 / (film.oil / (Math.pow(r(oilRatio), film.oilExp) * oilFilm) + (1.0 - film.oil) / Math.pow(r(otherRatio), film.otherExp));
    }

    const M_CP_NOTE = '<p class="oil-note" style="margin-bottom:8px;">Besleme pompasının tasarım üst debisidir. Yağdan alınan ısı bu debiye yetmezse gerçek buhar debisi düşürülür.</p>';
    const DESIGN_FOULING = 0.0003; // m2K/W, both sides together: 0.0002 shell + 0.0001 tube
    // Extra resistance against the entered UA, as a share of its own resistance: U x (fouling now - fouling inside UA).
    // shortcut: tube inside and outside areas are taken as equal, use the area ratio once tube sizes are entered
    const foulingExtra = (s, hx) =>
      s[`${hx}_U_design`] * (s[`${hx}_shell_fouling`] + s[`${hx}_tube_fouling`] - (s.ua_basis === 'clean' ? 0.0 : DESIGN_FOULING));

    let designState = null; // plant values at the design point
    const MAX_PASSES = 1000;
    // Assumed expansion tank pressure comes from state.P_oil_tank_bar (default 2.0 bar)

    // Solves the whole plant as one loop: every pass feeds the boilers, oil circuit, pump, exchangers, turbine and
    // condenser with the previous pass's results, until temperatures, pressures and the energy balance stop changing.
    // `design` holds the solved design point; without it UA values and both ORC pressures stay at the given values.
    function solvePlant(s, design = null) {
      const orcFluid = ORC_FLUIDS[s.orc_fluid_sel] || ORC_FLUIDS['Cyclopentane'];
      const cp_cp_liq = orcFluid.cp_liq;
      const cp_cp_vap = orcFluid.cp_vap;
      const gamma = orcFluid.gamma || 1.08;
      const isAirCond = (s.condenser_type === 'air');
      const tCool = isAirCond ? (s.T_air_in ?? 30.0) : (s.T_cw_in ?? 25.0);
      const turb_eta_is = s.turb_eta_is ?? 0.85;
      const turb_eta_gen = s.turb_eta_gen ?? 0.96;
      const feed_pump_eff = s.feed_pump_eff || 0.70;
      const m_active = s.m_oil * (1.0 - s.bypass_ratio);
      const m_bypass = s.m_oil * s.bypass_ratio;

      const splitSum = s.boilers.slice(0, s.n_boilers).reduce((a, b) => a + b.split, 0.0);
      const boiler_split = s.boilers.map((b, i) => (i < s.n_boilers && splitSum > 0) ? b.split / splitSum : 0.0);

      // Flue gas cp at each boiler's mean gas temperature
      const t_flue_ref = meanFlueInlet(s);
      const gasCp = t => calcFlueGasMixtureProperties(s.flue_gas_mix, s.flue_gas_basis, t).cp;
      const cp_flue_slope = (s.flue_typed || (s.flue_gas_is_manual && !s.flue_cp_auto)) ? 0.0 : (gasCp(t_flue_ref) / gasCp(t_flue_ref - 200.0) - 1.0) / 200.0;
      const flueCp = t => (s.flue_gas_cp || 1100.0) * (1.0 + cp_flue_slope * (t - t_flue_ref));

      // Condenser: with its area and coolant flow fixed, the approach to the coolant follows the heat rejected
      const p_cond_design = Math.max(0.1, s.P_cond_bar || 1.5);
      const t_c_design = orcFluidTsat(p_cond_design, s.orc_fluid_sel);
      const itd_design = t_c_design - (design ? design.tCool : tCool);
      const condInfeasible = itd_design - 3.0 < 1.0;
      const floatCond = design && !condInfeasible && design.q_cond > 0;
      const dtAirDesign = Math.max(1.0, Math.min(itd_design - 3.0, Math.max(8.0, Math.min(18.0, itd_design * 0.50))));
      const dtCoolRated = isAirCond ? dtAirDesign : Math.max(1.0, Math.min(itd_design - 3.0, 8.0));

      const boiler_q = [0, 0, 0, 0, 0];
      const boiler_t_fg_out = s.boilers.map(b => b.T_flue_in);
      const boiler_t_oil_out = [0, 0, 0, 0, 0];
      const boiler_dp = [0, 0, 0, 0, 0];
      const boiler_t_film = [0, 0, 0, 0, 0]; // oil at the tube wall, at the hot gas end

      // Values carried from one pass to the next
      let t_oil_sup = 295.0;
      let new_t_oil_sup = 295.0;
      let t_oil_ret_mixed = 190.0;
      let p_evap = s.P_evap_bar;
      let t_c_sat = t_c_design;
      let t_cp_exh_prev = t_c_design + 40.0;
      let t_cp_liq_in_prev = t_c_design;
      let w_pump_kw = 0.0;
      let r = {};
      let passes = 0, converged = false, relax = 0.5, lastDrift = 0.0;
      const eta_motor = s.eta_motor || 0.92;
      const eta_drive = s.eta_drive || 0.95;

      while (!converged && passes < MAX_PASSES) {
        passes++;
        const p_cond_actual = floatCond ? Math.max(0.1, orcFluidPsat(t_c_sat, s.orc_fluid_sel)) : p_cond_design;
        // Physical subcooling wired to state.t_subcool in multizone mode; prevents 2nd-law violation below tCool
        const target_sub = s.enable_multizone ? s.t_subcool : (t_c_sat - (s.subcooling_k ?? 3.0));
        const t_cp_pump_out = (t_c_sat > tCool + 2.0)
          ? Math.max(tCool + 2.0, Math.min(t_c_sat - 0.5, target_sub))
          : Math.min(t_c_sat, Math.max(tCool + 0.5, t_c_sat - 0.5));
        const t_sat = orcFluidTsat(p_evap, s.orc_fluid_sel);
        const h_fg = orcFluidHfg(t_sat, s.orc_fluid_sel);
        // Optional internal recuperator (HE-9302): preheats feed liquid using hot turbine exhaust (relaxed across passes)
        let t_cp_liq_in_new = t_cp_pump_out;
        let dh_rec = 0.0;
        let cp_exh_rec = cp_cp_vap;
        const m_rec_prev = r.m_cp_actual ?? 0.0;
        if (s.enable_recuperator && m_rec_prev > 0.05 && t_cp_exh_prev > t_cp_pump_out + 2.0 && t_sat > t_cp_pump_out + 3.0) {
          cp_exh_rec = orcFluidCpVap(s.orc_fluid_sel, p_cond_actual, t_cp_exh_prev, t_c_sat, cp_cp_vap);
          const cp_rec_l = orcFluidCpLiq(Math.min(t_sat - 1.0, Math.max(t_cp_pump_out + 2.0, t_cp_liq_in_prev)), t_cp_pump_out, s.orc_fluid_sel, cp_cp_liq);
          const c_min_rec = Math.min(cp_exh_rec, cp_rec_l);
          const rec_eff = Math.max(0.0, Math.min(0.90, s.recup_eff ?? 0.61));
          dh_rec = Math.min(
            rec_eff * c_min_rec * (t_cp_exh_prev - t_cp_pump_out),
            cp_rec_l * Math.max(0.0, t_sat - 2.0 - t_cp_pump_out),
            cp_exh_rec * Math.max(0.0, t_cp_exh_prev - (t_c_sat + 1.0))
          );
          t_cp_liq_in_new = t_cp_pump_out + dh_rec / cp_rec_l;
        }
        const t_cp_liq_in = s.enable_recuperator
          ? Math.min(Math.max(t_cp_pump_out, t_sat - 2.0), Math.max(t_cp_pump_out, t_cp_liq_in_prev))
          : t_cp_pump_out;
        const cp_cp_liq_real = orcFluidCpLiq(t_sat, t_cp_liq_in, s.orc_fluid_sel, cp_cp_liq);
        const oil_op = oilProps((t_oil_sup + t_oil_ret_mixed) / 2.0, s);
        // Oil temperatures along the loop, from the previous pass where this one has not reached yet
        const t_mid = (t_oil_sup + t_oil_ret_mixed) / 2.0;
        const { t_oil_sh_out: t_sh_prev = t_mid, t_oil_evap_out: t_evap_prev = t_mid, t_oil_ph_out: t_ph_prev = t_oil_ret_mixed, t_cp_sup: t_sup_prev = t_sat + 20.0 } = r;
        const cp_vap_real = orcFluidCpVap(s.orc_fluid_sel, p_evap, t_sup_prev, t_sat, cp_cp_vap);
        const oil_ref = design ? design.oil : {};

        // Boilers; pump shaft/electrical power stays in hydraulic and W_net balances (thermal loop: Q_orc = Q_boiler - Q_pipe_loss)
        const t_boiler_in = t_oil_ret_mixed;
        const cp_boiler = oilCpMean(t_boiler_in, t_oil_sup, s);
        const oil_boiler = oilProps((t_boiler_in + t_oil_sup) / 2.0, s);
        let q_boiler = 0.0, sum_m_t_oil = 0.0, t_oil_max = 0.0;
        for (let i = 0; i < s.n_boilers; i++) {
          const b = s.boilers[i];
          const m_oil_i = s.m_oil * boiler_split[i];
          const film = oilFilmRatio(oil_boiler, oil_ref.boiler, UA_FILMS.boiler.oilExp);
          const flows = design ? [m_oil_i / design.m_oil_boiler[i], b.m_flue / design.m_flue[i]] : [1.0, 1.0];
          const ua_ratio = uaRatio(UA_FILMS.boiler, flows[0], flows[1], film);
          const ua = b.UA * 1000.0 * ua_ratio;
          const c_f_i = b.m_flue * flueCp((b.T_flue_in + boiler_t_fg_out[i]) / 2.0);
          const c_o_i = m_oil_i * cp_boiler;
          // Oil hotter than the gas (nothing takes the heat at full bypass) gives heat back to it
          const q_i = b.T_flue_in >= t_boiler_in
            ? calcHx(c_f_i, c_o_i, ua, b.T_flue_in, t_boiler_in, s).q
            : -calcHx(c_o_i, c_f_i, ua, t_boiler_in, b.T_flue_in, s).q;
          boiler_q[i] = q_i;
          boiler_t_fg_out[i] = b.T_flue_in - (c_f_i > 0 ? q_i / c_f_i : 0.0);
          boiler_t_oil_out[i] = t_boiler_in + (c_o_i > 0 ? q_i / c_o_i : 0.0);
          // The oil film takes the same share of the local gas-oil difference as of the resistance
          // shortcut: even heat around the tube, local hot spots are hotter; use the boiler maker's heat flux once known
          const film_share = ua_ratio * UA_FILMS.boiler.oil / (Math.pow(Math.max(0.01, flows[0]), UA_FILMS.boiler.oilExp) * film);
          boiler_t_film[i] = boiler_t_oil_out[i] + film_share * Math.max(0.0, b.T_flue_in - boiler_t_oil_out[i]);
          q_boiler += q_i;
          if (m_oil_i > 0) t_oil_max = Math.max(t_oil_max, boiler_t_oil_out[i]);
          sum_m_t_oil += m_oil_i * boiler_t_oil_out[i];
        }
        new_t_oil_sup = (s.m_oil > 0 && splitSum > 0) ? sum_m_t_oil / s.m_oil : t_boiler_in;

        // Supply line: oil can neither gain heat on the way nor cool below the surroundings
        const t_oil_sh_in = (s.is_manual_t_sh_in && s.T_oil_sh_in !== null)
          ? Math.min(new_t_oil_sup, s.T_oil_sh_in)
          : Math.max(Math.min(new_t_oil_sup, s.T_air_in ?? 30.0), new_t_oil_sup - (s.delta_T_pipe_loss || 0.0));

        // Superheater -> evaporator -> preheater for a given vapour flow
        const c_oil_sh = m_active * oilCpMean(t_oil_sh_in, t_sh_prev, s);
        const c_oil_evap = m_active * oilCpMean(t_sh_prev, t_evap_prev, s);
        const c_oil_pre = m_active * oilCpMean(t_evap_prev, t_ph_prev, s);
        const oil_sh = oilProps((t_oil_sh_in + t_sh_prev) / 2.0, s);
        const oil_evap = oilProps((t_sh_prev + t_evap_prev) / 2.0, s);
        const oil_pre = oilProps((t_evap_prev + t_ph_prev) / 2.0, s);
        const counterflow = (ntu, cr) => (cr < 1.0)
          ? (1.0 - Math.exp(-ntu * (1.0 - cr))) / (1.0 - cr * Math.exp(-ntu * (1.0 - cr)))
          : ntu / (1.0 + ntu);
        const scaleUa = (name, m_vap, oil) => {
          if (!design) return 1.0;
          const hx = name === 'sh' ? 'sh' : 'ph';
          const uDes = s[`${hx}_U_design`];
          const rBase = s.ua_basis === 'clean' ? 0.0 : DESIGN_FOULING;
          const rNow = s[`${hx}_shell_fouling`] + s[`${hx}_tube_fouling`];
          const ratio = uaRatio(UA_FILMS[name], m_active / design.m_active, m_vap / design.m_vap, oilFilmRatio(oil, oil_ref[name], UA_FILMS[name].oilExp));
          return 1.0 / (Math.max(0.05, 1.0 - uDes * rBase) / ratio + uDes * rNow);
        };
        const solveOrcExchangers = (m_vap) => {
          const c_cp_v = m_vap * cp_vap_real;
          const c_min_sh = Math.min(c_oil_sh, c_cp_v);
          const ua_sh = s.UA_sh * 1000.0 * scaleUa('sh', m_vap, oil_sh);
          const eps_sh = Math.min(0.88, counterflow(ua_sh / c_min_sh, c_min_sh / Math.max(c_oil_sh, c_cp_v)));
          const q_sh = eps_sh * c_min_sh * Math.max(0.0, t_oil_sh_in - t_sat);
          const t_cp_sup = t_sat + q_sh / c_cp_v;
          const t_oil_sh_out = t_oil_sh_in - q_sh / c_oil_sh;

          // Dynamic enthalpy-based Evap/Preheater UA split at design (kept fixed off-design)
          const q_evap_dem = m_vap * h_fg;
          const c_cp_l = m_vap * cp_cp_liq_real;
          const q_pre_dem = c_cp_l * Math.max(0.0, t_sat - t_cp_liq_in);
          const f_evap_calc = Math.max(0.35, Math.min(0.85, q_evap_dem / Math.max(1.0, q_evap_dem + q_pre_dem)));
          const f_evap = (design && design.f_evap) ? design.f_evap : f_evap_calc;
          const ua_evap = s.UA_ph * f_evap * 1000.0 * scaleUa('evap', m_vap, oil_evap);
          const eps_evap = Math.min(0.95, 1.0 - Math.exp(-ua_evap / c_oil_evap));
          const q_evap = Math.min(q_evap_dem, eps_evap * c_oil_evap * Math.max(0.0, t_oil_sh_out - t_sat));
          const t_oil_evap_out = t_oil_sh_out - q_evap / c_oil_evap;

          // Liquid preheater
          const c_min_pre = Math.min(c_oil_pre, c_cp_l);
          const ua_pre = s.UA_ph * (1.0 - f_evap) * 1000.0 * scaleUa('pre', m_vap, oil_pre);
          const eps_pre = Math.min(0.92, counterflow(ua_pre / c_min_pre, c_min_pre / Math.max(c_oil_pre, c_cp_l)));
          const q_pre = Math.min(q_pre_dem, eps_pre * c_min_pre * Math.max(0.0, t_oil_evap_out - t_cp_liq_in));
          return {
            served: q_evap >= q_evap_dem - 1e-6 && q_pre >= q_pre_dem - 1e-6,
            m_vap, q_sh, q_evap, q_pre, f_evap, t_cp_sup, t_oil_sh_out, t_oil_evap_out,
            t_oil_ph_out: t_oil_evap_out - q_pre / c_oil_pre
          };
        };

        // The largest working-fluid flow (<= the feed pump's design flow) the oil can fully evaporate
        let orc = {
          m_vap: 0.0, q_sh: 0.0, q_evap: 0.0, q_pre: 0.0, f_evap: (design && design.f_evap) ? design.f_evap : 0.65, t_cp_sup: t_sat,
          t_oil_sh_out: t_oil_sh_in, t_oil_evap_out: t_oil_sh_in, t_oil_ph_out: t_oil_sh_in
        };
        if (m_active >= 0.1 && t_oil_sh_in > t_sat && s.m_cp > 0) {
          const full = solveOrcExchangers(s.m_cp);
          if (full.served) {
            orc = full;
          } else {
            let lo = 0.0, hi = s.m_cp;
            for (let k = 0; k < 40; k++) {
              const mid = 0.5 * (lo + hi);
              if (solveOrcExchangers(mid).served) lo = mid; else hi = mid;
            }
            if (lo > 1e-6) orc = solveOrcExchangers(lo);
          }
        }
        const m_cp_actual = orc.m_vap;
        const q_ph = orc.q_evap + orc.q_pre;
        const q_orc_total = orc.q_sh + q_ph;
        const q_pipe_loss = m_active * oilCpMean(new_t_oil_sup, t_oil_sh_in, s) * (new_t_oil_sup - t_oil_sh_in);
        // Mixed return: the temperature whose heat content is the mean of the two streams
        const h_byp = s.bypass_ratio * (new_t_oil_sup - orc.t_oil_ph_out) * oilCpMean(new_t_oil_sup, orc.t_oil_ph_out, s);
        let new_t_ret = orc.t_oil_ph_out + s.bypass_ratio * (new_t_oil_sup - orc.t_oil_ph_out);
        for (let k = 0; k < 4; k++) new_t_ret = orc.t_oil_ph_out + h_byp / oilCpMean(new_t_ret, orc.t_oil_ph_out, s);

        // Oil circuit pressure loss and pump power, with the oil at its own temperature in each line
        let max_dp = 0.0, min_dp = 999.0;
        for (let i = 0; i < s.n_boilers; i++) {
          const m_i = s.m_oil * boiler_split[i];
          boiler_dp[i] = (m_i > 0) ? 0.35 * Math.pow(m_i / 16.0, 1.85) * oilLossRatio(oil_boiler, oil_ref.boiler) : 0.0;
          max_dp = Math.max(max_dp, boiler_dp[i]);
          min_dp = Math.min(min_dp, boiler_dp[i]);
        }
        const oil_hot = oilProps(new_t_oil_sup, s);
        const oil_supply = oilProps((new_t_oil_sup + t_oil_sh_in) / 2.0, s);
        const oil_cold = oilProps(new_t_ret, s);
        const oil_bin = oilProps(t_boiler_in, s); // after the pump
        const pipeLoss = (p, m, oil) => calcPipeDarcy(p.di_mm, p.length_m, m, oil.rho, oil.mu, p.roughness_mm);
        const res_supply = pipeLoss(s.pipes.supply, m_active, oil_supply);
        const res_bin = pipeLoss(s.pipes.boiler_inlet, s.m_oil, oil_bin);
        const res_ret = pipeLoss(s.pipes.return_line, s.m_oil, oil_cold);
        const res_byp = pipeLoss(s.pipes.bypass, m_bypass, oil_hot);
        const dp_pipes_sum_bar = res_bin.dp_bar + res_ret.dp_bar + Math.max(res_supply.dp_bar, s.bypass_ratio > 0.01 ? res_byp.dp_bar : 0.0);
        const dp_static_bar = (oil_cold.rho * 9.81 * (s.static_elevation_m ?? 8.0)) / 1e5;
        // shortcut: the given exchanger loss is shared equally by superheater and evaporator/preheater, until each has its own
        const mHxRef = (design && design.m_active > 1.0) ? design.m_active : Math.max(32.0, s.m_oil * (1.0 - s.bypass_ratio));
        const dp_hx_half = m_active > 0 ? 0.5 * (s.hx_dp_bar ?? 0.35) * Math.pow(m_active / mHxRef, 1.85) : 0.0;
        const oil_ph = oilProps((t_sh_prev + t_ph_prev) / 2.0, s);
        const dp_sh_bar = dp_hx_half * oilLossRatio(oil_sh, oil_ref.sh);
        const dp_ph_bar = dp_hx_half * oilLossRatio(oil_ph, oil_ref.ph);
        const dp_hx_bar = dp_sh_bar + dp_ph_bar;
        const dp_fit_bar = fittingLoss(s, oil_bin.rho, res_bin.re);
        // Parallel bypass and active HX branch: pump overcomes the controlling (max) branch
        const dp_parallel_path = Math.max(res_supply.dp_bar + dp_hx_bar, s.bypass_ratio > 0.01 ? res_byp.dp_bar : 0.0);
        // shortcut: closed circulation loop static elevation head cancels out between riser and downcomer
        const dp_bar = res_bin.dp_bar + res_ret.dp_bar + max_dp + dp_parallel_path + dp_fit_bar;
        const new_w_pump_shaft_kw = ((s.m_oil / oil_cold.rho) * dp_bar * 1e5) / (s.pump_eff || 0.75) / 1000.0;
        const new_w_pump_kw = new_w_pump_shaft_kw / eta_motor;

        // Turbine (CoolProp real-fluid enthalpy drop table, ln(P) interpolation)
        const pr = Math.max(1.0, p_evap / p_cond_actual);
        const dh_is = orcTurbineDhIs(s.orc_fluid_sel, p_evap, p_cond_actual, orc.t_cp_sup, t_sat, cp_vap_real, gamma);
        let w_turb_mech_kw = (m_cp_actual * dh_is * turb_eta_is) / 1000.0;
        let w_turb_kw = w_turb_mech_kw * turb_eta_gen;
        // Second Law Enforced: Carnot ceiling (eta_carnot * Q_orc)
        const eta_carnot = Math.max(0.0, 1.0 - (t_c_sat + 273.15) / (orc.t_cp_sup + 273.15));
        const w_turb_carnot_max = (q_orc_total / 1000.0) * (eta_carnot * 0.85);
        w_turb_kw = Math.min(w_turb_kw, w_turb_carnot_max);
        if (turb_eta_gen > 0) w_turb_mech_kw = Math.min(w_turb_mech_kw, w_turb_kw / turb_eta_gen);

        // Feed pump (includes ORC HX/piping ΔP allowance and motor efficiency) and condenser 1st-law balance
        const dp_orc_hx_bar = (m_cp_actual > 0.01) ? (s.dp_orc_hx_bar ?? 0.5) : 0.0;
        const w_cp_pump_shaft_kw = (m_cp_actual * Math.max(0.0, p_evap - p_cond_actual + dp_orc_hx_bar) * 1e5) / (orcFluid.rho_liq * feed_pump_eff) / 1000.0;
        const w_cp_pump_kw = w_cp_pump_shaft_kw / eta_motor;
        const q_cond = Math.max(0.0, q_orc_total + w_cp_pump_shaft_kw * 1000.0 - w_turb_mech_kw * 1000.0);

        // Real-gas turbine exhaust and recuperator exit temperatures
        const t_exh_fb = (m_cp_actual > 0.05 && w_turb_kw > 0)
          ? Math.max(t_c_sat + 2.0, orc.t_cp_sup - ((w_turb_mech_kw * 1000.0) / (m_cp_actual * cp_vap_real)))
          : (t_c_sat + 2.0);
        const eta_eff_loop = (m_cp_actual > 0.05 && dh_is > 0)
          ? Math.min(1.0, (w_turb_mech_kw * 1000.0) / (m_cp_actual * dh_is))
          : turb_eta_is;
        const t_cp_exh_now = (m_cp_actual > 0.05 && w_turb_kw > 0)
          ? orcTurbineTexh(s.orc_fluid_sel, p_evap, p_cond_actual, orc.t_cp_sup, t_sat, t_c_sat, eta_eff_loop, t_exh_fb)
          : (t_c_sat + 2.0);
        const q_recup = (s.enable_recuperator && m_cp_actual > 0.05) ? m_cp_actual * dh_rec : 0.0;
        const t_cp_recup_exh = (s.enable_recuperator && m_cp_actual > 0.05 && cp_exh_rec > 0)
          ? Math.max(t_c_sat + 1.0, t_cp_exh_now - dh_rec / cp_exh_rec)
          : t_cp_exh_now;

        // Pressures the turbine (swallowing capacity: p ~ m * sqrt(T)) and the condenser settle at for this vapour flow
        let new_p_evap = s.P_evap_bar;
        if (design) {
          const swallow = (m_cp_actual * Math.sqrt(orc.t_cp_sup + 273.15)) / (design.m_vap * Math.sqrt(design.t_cp_sup + 273.15));
          const p_low = Math.min(s.P_evap_bar, 1.5 * p_cond_actual);
          new_p_evap = Math.max(p_low, Math.min(0.9 * orcFluid.p_crit, s.P_evap_bar * swallow));
        }
        const new_t_c_sat = floatCond ? Math.min(orcFluid.t_crit - 10.0, tCool + itd_design * q_cond / design.q_cond) : t_c_design;

        // Balanced when another pass would change nothing and the oil gives off exactly the heat it takes up
        const balance_kw = (q_boiler - q_pipe_loss - q_orc_total) / 1000.0;
        const step = Math.max(
          Math.abs(new_t_oil_sup - t_oil_sup),
          Math.abs(new_t_ret - t_oil_ret_mixed),
          Math.abs(new_t_c_sat - t_c_sat),
          Math.abs(t_cp_exh_now - t_cp_exh_prev),
          Math.abs(t_cp_liq_in_new - t_cp_liq_in)
        );
        converged = step < 0.001 && Math.abs(new_p_evap - p_evap) < 0.0005 && Math.abs(balance_kw) <= 0.5;

        r = {
          p_cond_actual, t_cp_pump_out, t_cp_liq_in, t_cp_exh: t_cp_exh_now, t_cp_recup_exh, q_recup, t_sat, cp_cp_vap: cp_vap_real, oil_op, m_active, m_bypass, q_boiler, q_sh: orc.q_sh, q_evap: orc.q_evap, q_pre: orc.q_pre, f_evap: orc.f_evap, q_ph, q_orc_total,
          t_oil_sh_in_final: t_oil_sh_in, delta_t_loss_final: new_t_oil_sup - t_oil_sh_in, t_cp_sup: orc.t_cp_sup,
          t_oil_sh_out: orc.t_oil_sh_out, t_oil_evap_out: orc.t_oil_evap_out, t_oil_ph_out: orc.t_oil_ph_out, q_pipe_loss, delta_t_pinch: orc.t_oil_evap_out - t_sat, m_cp_actual,
          t_oil_max, max_dp, min_dp, dp_diff: s.n_boilers > 1 ? max_dp - min_dp : 0.0,
          res_supply, res_bin, res_ret, res_byp, dp_pipes_sum_bar, dp_static_bar, dp_hx_bar, dp_sh_bar, dp_ph_bar, dp_fit_bar, dp_bar,
          oil: { cold: oil_cold, bin: oil_bin, boiler: oil_boiler, hot: oil_hot, supply: oil_supply, sh: oil_sh, evap: oil_evap, pre: oil_pre, ph: oil_ph },
          pr, dh_is, w_turb_mech_kw, w_turb_kw, w_cp_pump_kw, w_cp_pump_shaft_kw, q_cond, eta_carnot, balance_kw,
          t_oil_sup: new_t_oil_sup, t_oil_ret_mixed: new_t_ret, p_evap, t_c_sat, w_pump_kw: new_w_pump_kw, w_pump_shaft_kw: new_w_pump_shaft_kw
        };
        // Longer steps while the return temperature creeps one way, shorter ones when it swings back (clamped <= 0.85)
        const drift = new_t_ret - t_oil_ret_mixed;
        relax = drift * lastDrift < 0 ? Math.max(0.05, relax * 0.5) : Math.min(0.85, relax * 1.1);
        lastDrift = drift;
        t_oil_sup += relax * (new_t_oil_sup - t_oil_sup);
        t_oil_ret_mixed += relax * (new_t_ret - t_oil_ret_mixed);
        p_evap += relax * (new_p_evap - p_evap);
        t_c_sat += relax * (new_t_c_sat - t_c_sat);
        t_cp_exh_prev += relax * (t_cp_exh_now - t_cp_exh_prev);
        t_cp_liq_in_prev += relax * (t_cp_liq_in_new - t_cp_liq_in_prev);
        w_pump_kw = new_w_pump_kw;
      }

      // Harmonized API 661 ACC fan / CW pump model with VFD turndown and zero-load shutoff
      let w_cond_parasitic_kw = 0.0, w_cond_shaft_kw = 0.0, mCool = 0.0, dtCool = 0.0;
      if (r.q_cond > 1000.0) {
        const q_cond_rated = floatCond ? design.q_cond : r.q_cond;
        const mCoolRated = q_cond_rated / ((isAirCond ? 1006.0 : 4184.0) * dtCoolRated);
        const wRatedShaft = isAirCond
          ? ((mCoolRated / 1.15) * (s.dp_acc_fan_pa || 160.0) / ((s.acc_fan_eff || 0.65) * eta_drive)) / 1000.0
          : ((mCoolRated / 1000.0) * 1.8e5 / (s.cw_pump_eff || 0.75)) / 1000.0;
        const loadFrac = floatCond ? Math.max(0.0, Math.min(1.0, r.q_cond / q_cond_rated)) : 1.0;
        const vfdFactor = floatCond ? Math.max(0.15, Math.pow(loadFrac, 2.2)) : 1.0;
        w_cond_shaft_kw = wRatedShaft * vfdFactor;
        w_cond_parasitic_kw = w_cond_shaft_kw / eta_motor;
        mCool = floatCond ? mCoolRated * Math.max(0.25, loadFrac) : mCoolRated;
        dtCool = mCool > 0 ? r.q_cond / (mCool * (isAirCond ? 1006.0 : 4184.0)) : 0.0;
      }

      return {
        ...r, passes, converged, isAirCond, tCool, dtCool, mCool, condInfeasible, w_cond_parasitic_kw, w_cond_shaft_kw, turb_eta_is, turb_eta_gen,
        boiler_split, boiler_q, boiler_t_fg_out, boiler_t_oil_out, boiler_dp, boiler_t_film
      };
    }

    // Design point for the machine now selected: fluids, condenser type and set pressures are the current ones,
    // flows, inlet temperatures and UA values are those of the last design calculation
    function solveDesignPoint() {
      const d = { ...designState };
      ['orc_fluid_sel', 'oil_fluid_sel', 'oil_manual', 'oil_rho', 'oil_cp', 'oil_mu', 'oil_k', 'condenser_type', 'P_evap_bar', 'P_cond_bar', 'whru_solver_method', 'enable_recuperator', 'recup_eff']
        .forEach(k => { d[k] = state[k]; });
      const r = solvePlant(d);
      if (!(r.m_cp_actual > 0.01)) return null; // no vapour at the design point: nothing to rate the plant against
      return {
        m_vap: r.m_cp_actual, t_cp_sup: r.t_cp_sup, q_cond: r.q_cond, tCool: r.tCool, m_active: r.m_active, oil: r.oil, f_evap: r.f_evap,
        m_oil_boiler: r.boiler_split.map(x => d.m_oil * (x > 0 ? x : 1.0 / d.n_boilers)), m_flue: d.boilers.map((b, i) => (i < d.n_boilers ? b : d.boilers[0]).m_flue)
      };
    }

    // ---- What changed: before and after of the last edit, in calculation order ----
    // x, y: centre of the 2D tag inside the node's own group; id3d: equipment that carries the value in the 3D view
    const kw = f => r => f(r) / 1000.0;
    const CHANGE_POINTS = [
      ...[0, 1, 2, 3, 4].map(i => ({ node: `node_boiler_${i + 1}`, id3d: `boiler_${i + 1}`, x: 100 + 110 * i, y: 180, name: `WHRU-${i + 1}`,
        unit: 'kW', digits: 0, get: (r, s) => i < s.n_boilers ? r.boiler_q[i] / 1000.0 : null })),
      { node: 'badge_line_oil_sup', x: 75, y: 47, name: 'Sıcak yağ', unit: '°C', digits: 1, get: r => r.t_oil_sup },
      { node: 'node_sh', id3d: 'node_sh', x: 935, y: 142, name: 'Kızdırıcı', unit: 'kW', digits: 0, get: kw(r => r.q_sh) },
      { node: 'node_ph', id3d: 'node_ph', x: 935, y: 336, name: 'Evaporatör', unit: 'kW', digits: 0, get: kw(r => r.q_ph) },
      { node: 'badge_line_cp_vap', id3d: 'node_ph', x: 56, y: 47, name: 'Buhar', unit: 'kg/s', digits: 2, get: r => r.m_cp_actual },
      { node: 'badge_line_cp_vap', id3d: 'node_ph', x: 56, y: 66, name: 'Buhar basıncı', unit: 'bar', digits: 2, get: r => r.p_evap },
      { node: 'badge_line_cp_sup', x: 75, y: -11, name: 'Kızgın buhar', unit: '°C', digits: 1, get: r => r.t_cp_sup },
      { node: 'node_turbine', id3d: 'node_turbine', x: 1238, y: 90, name: 'Türbin', unit: 'kW', digits: 0, get: r => r.w_turb_kw },
      { node: 'node_condenser', id3d: 'node_condenser', x: 1340, y: 296, name: 'Kondenser', unit: 'kW', digits: 0, get: kw(r => r.q_cond) },
      { node: 'badge_line_cp_exh', id3d: 'node_condenser', x: 80, y: -11, name: 'Kondenser basıncı', unit: 'bar', digits: 2, get: r => r.p_cond_actual },
      { node: 'node_cp_pump', id3d: 'node_cp_pump', x: 1316, y: 370, name: 'ORC pompası', unit: 'kW', digits: 1, get: r => r.w_cp_pump_kw },
      { node: 'badge_line_cp_liq', x: 75, y: 47, name: 'Besleme', unit: '°C', digits: 1, get: r => r.t_cp_liq_in },
      { node: 'badge_line_oil_mixed', x: 75, y: 47, name: 'Dönüş yağı', unit: '°C', digits: 1, get: r => r.t_oil_ret_mixed },
      { node: 'node_pump', id3d: 'node_pump', x: 320, y: 524, name: 'Yağ pompası', unit: 'kW', digits: 1, get: r => r.w_pump_kw },
      { name: 'net güç', unit: 'kW', digits: 0, get: r => netPowerKw(r) }
    ];

    // Names of inputs that have no slider in this tab; the sliders add their own when they are drawn.
    // An input further up explains the change better, so it is named first
    const inputInfo = {
      n_boilers: { label: 'Kazan sayısı' }, ua_basis: { label: 'UA değerinin anlamı' }, condenser_type: { label: 'Kondenser tipi' }, orc_fluid_sel: { label: 'ORC akışkanı' },
      oil_fluid_sel: { label: 'Yağ tipi' }, flue_gas_mix: { label: 'Baca gazı bileşimi' }, whru_solver_method: { label: 'Çözüm yöntemi' },
      whru_flow_type: { label: 'Akış tipi' }, is_manual_t_sh_in: { label: 'Kızdırıcı giriş modu' },
      m_oil: { label: 'Yağ debisi', unit: 'kg/s' }, m_cp: { label: 'ORC debisi', unit: 'kg/s' }, T_air_in: { label: 'Hava sıcaklığı', unit: '°C' },
      T_cw_in: { label: 'Soğutma suyu sıcaklığı', unit: '°C' }, P_evap_bar: { label: 'Buharlaşma basıncı', unit: 'bar' },
      P_cond_bar: { label: 'Kondenser basıncı', unit: 'bar' }, bypass_ratio: { label: 'By-pass', unit: '%', isPct: true },
      UA_sh: { label: 'Kızdırıcı UA', unit: 'kW/K' }, UA_ph: { label: 'Evaporatör UA', unit: 'kW/K' }
    };
    const BOILER_INPUTS = { m_flue: ['baca gazı debisi', 'kg/s'], T_flue_in: ['baca gazı girişi', '°C'], UA: ['UA', 'kW/K'], split: ['yağ payı', '%', true] };
    // These follow from the choice on the left
    const FOLLOWERS = { n_boilers: /^b[1-5]_/, condenser_type: /^P_cond/, orc_fluid_sel: /^P_/, oil_fluid_sel: /^oil_/, flue_gas_mix: /^flue_/, is_manual_t_sh_in: /^T_oil_sh_in/ };

    const changeView = { ref: 'previous', before: null, last: null, timer: null, design: null };

    function netPowerKw(r) {
      // Net power is turbine power minus the plant's own use; negative values stay visible
      const w_parasitic = r.w_pump_kw + r.w_cp_pump_kw + r.w_cond_parasitic_kw;
      if (!(r.q_boiler > 0) || r.condInfeasible) return -w_parasitic;
      const net = r.w_turb_kw - w_parasitic;
      return net > 0 ? Math.min(net, (r.q_boiler / 1000.0) * r.eta_carnot) : net;
    }

    function changeInputs() {
      const out = {};
      const put = (k, v) => { out[k] = typeof v === 'number' ? +v.toPrecision(6) : typeof v === 'object' && v ? JSON.stringify(v) : v; };
      Object.entries(liveSnapshot()).forEach(([k, json]) => {
        const v = JSON.parse(json);
        if (k === 'boilers') v.slice(0, state.n_boilers).forEach((b, i) => Object.keys(BOILER_INPUTS).forEach(p => put(`b${i + 1}_${p}`, b[p])));
        else if (k.startsWith('pipes.')) ['di_mm', 'length_m', 'roughness_mm'].forEach(p => put(`pipe_${k.slice(6)}_${p}`, v[p]));
        else if (!/_manual$|_typed$|_auto$|_preset$|_basis$/.test(k)) put(k, v);
      });
      return out;
    }

    function describeCause(before, after, newDesign) {
      let keys = Object.keys({ ...before, ...after }).filter(k => before[k] !== after[k]);
      Object.entries(FOLLOWERS).forEach(([k, re]) => { if (keys.includes(k)) keys = keys.filter(x => x === k || !re.test(x)); });
      if (!keys.length) return newDesign ? 'Yeni tasarım hesabı' : 'Değer başlangıcına döndü';
      const order = Object.keys(inputInfo);
      const rank = k => order.includes(k) ? order.indexOf(k) : order.length;
      keys.sort((a, b) => rank(a) - rank(b));
      const k = keys[0];
      const b = k.match(/^b([1-5])_(.+)$/);
      const p = k.match(/^pipe_(supply|boiler_inlet|bypass|return_line)_/);
      const known = b ? { label: `WHRU-${b[1]} ${BOILER_INPUTS[b[2]][0]}`, unit: BOILER_INPUTS[b[2]][1], isPct: BOILER_INPUTS[b[2]][2] } : inputInfo[k];
      const { label, unit, isPct } = known || { label: 'Ayar değişikliği' };
      const show = v => typeof v === 'number' ? String(+(isPct ? v * 100.0 : toShown(v, unit)).toPrecision(4)) : null;
      const from = show(before[k]), to = show(after[k]);
      return (p ? state.pipes[p[1]].name + ', ' : '') + label + (known && from !== null && to !== null ? ` ${from} → ${to} ${uName(unit || '')}`.trimEnd() : '')
        + (keys.length > 1 ? ` ve ${keys.length - 1} ayar daha` : '');
    }

    // Called with every solution. A slider drag counts as one edit: "before" is the plant as it was when the drag began
    function recordChange(solved) {
      const now = { values: CHANGE_POINTS.map(p => p.get(solved, state)), inputs: changeInputs(), converged: solved.converged, passes: solved.passes, design: JSON.stringify(designState) };
      const last = changeView.last;
      changeView.last = now;
      const shown = x => JSON.stringify([x.inputs, x.values.map((v, i) => v === null ? v : v.toFixed(CHANGE_POINTS[i].digits))]);
      if (last && shown(last) === shown(now)) return; // view switch, or the app confirming what is already here
      if (last && !changeView.timer && !(liveLink.confirming && changeView.before)) changeView.before = last;
      clearTimeout(changeView.timer);
      changeView.timer = last ? setTimeout(() => { changeView.timer = null; renderChange(true); }, 900) : null;
      renderChange(false);
    }

    function setChangeReference(ref) {
      changeView.ref = ref;
      renderChange(true);
    }

    function clearChange() {
      changeView.before = null;
      document.getElementById('sel_change_ref').value = 'previous';
      setChangeReference('previous');
    }

    function changeReference() {
      if (changeView.ref !== 'design') return changeView.before;
      if (!changeView.design || changeView.design.of !== designState) {
        changeView.design = { of: designState, values: CHANGE_POINTS.map(p => p.get(solvePlant(designState), designState)) };
      }
      return changeView.design;
    }

    function renderChange(settled) {
      const now = changeView.last;
      const before = changeReference();
      document.querySelectorAll('.delta-tag').forEach(el => el.remove());
      document.querySelectorAll('.change-pulse').forEach(el => el.classList.remove('change-pulse'));
      const changes = !before ? [] : CHANGE_POINTS.map((p, i) => {
        const a = before.values[i], b = now.values[i];
        if (a === null || b === null || a.toFixed(p.digits) === b.toFixed(p.digits)) return null;
        const from = uNum(a, p.digits, p.unit), to = uNum(b, p.digits, p.unit);
        if (from === to) return null; // too small to show in the chosen unit
        const d = +to - +from;
        return { ...p, unit: uName(p.unit), from, to, delta: `${d > 0 ? '▲ +' : '▼ −'}${Math.abs(d).toFixed((to.split('.')[1] || '').length)}` };
      }).filter(Boolean);

      let step = 0;
      const steps = {};
      changes.filter(c => c.node).forEach(c => {
        const node = document.getElementById(c.node);
        if (!node) return;
        if (steps[c.node] === undefined) steps[c.node] = step++;
        c.delay = steps[c.node] * 180;
        const unit = c.node.startsWith('node_boiler') ? '' : ` ${c.unit}`; // no room between the boilers
        const text = `${c.delta}${unit} · önce ${c.from}`;
        const w = text.length * 5.5 + 10;
        node.insertAdjacentHTML('beforeend', `<g class="delta-tag" transform="translate(${c.x}, ${c.y})"><title>${c.name}: ${c.from} → ${c.to} ${c.unit}</title>`
          + `<rect x="${-w / 2}" y="-8.5" width="${w}" height="17" rx="8.5"/><text y="3.5" text-anchor="middle">${text}</text></g>`);
        if (settled) {
          node.style.setProperty('--change-delay', `${c.delay}ms`);
          void node.getBoundingClientRect(); // restarts the animation
          node.classList.add('change-pulse');
        }
      });

      const el = document.getElementById('change_summary');
      if (el) {
        el.setAttribute('aria-live', settled ? 'polite' : 'off');
        const byDesign = changeView.ref === 'design';
        const net = changes.find(c => !c.node);
        const cause = !before ? '' : byDesign ? 'Tasarım noktasına göre' : describeCause(before.inputs, now.inputs, before.design !== now.design);
        el.textContent = !before ? 'Bir değeri değiştirin: tesisteki etkisi burada, şemada ve 3D görünümde hesap sırasıyla gösterilir.'
          : !changes.length ? `${cause}: gösterilen sonuçlar değişmedi.`
          : `${cause}: ${net ? `net güç ${net.delta} kW (${net.from} → ${net.to})` : 'net güç aynı kaldı'}, `
            + (now.converged ? `${now.passes} turda dengelendi.` : 'denge bulunamadı, farklar geçici.');
      }
      const clearBtn = document.getElementById('btn_change_clear');
      if (clearBtn) clearBtn.style.visibility = before ? 'visible' : 'hidden';

      window.latestPlantChange = { settled, items: changes.filter(c => c.id3d) };
      if (typeof window.showPlantChange3D === 'function') {
        try { window.showPlantChange3D(window.latestPlantChange); } catch (err3d) { console.warn('3D change labels warning:', err3d); }
      }
    }

    // Solve entire network live
    function recalculate() {
      queueLiveEdit();
      const design = solveDesignPoint();
      const solved = solvePlant(state, design);
      const {
        p_evap, p_cond_actual, t_c_sat, t_sat, t_cp_liq_in, cp_cp_vap, oil_op, m_active, m_bypass, passes, converged, balance_kw,
        q_boiler, q_sh, q_evap, q_pre, q_ph, q_orc_total, q_cond, m_cp_actual, t_cp_sup, delta_t_pinch,
        t_oil_sup, t_oil_ret_mixed, t_oil_sh_in_final, delta_t_loss_final, t_oil_sh_out, t_oil_evap_out, t_oil_ph_out, t_oil_max,
        max_dp, min_dp, dp_diff, res_supply, res_bin, res_ret, res_byp, dp_pipes_sum_bar, dp_static_bar, dp_hx_bar, dp_sh_bar, dp_ph_bar, dp_fit_bar, dp_bar, oil,
        pr, dh_is, turb_eta_is, turb_eta_gen, eta_carnot, w_turb_mech_kw, w_turb_kw, w_pump_kw, w_cp_pump_kw, w_cond_parasitic_kw,
        isAirCond, tCool, dtCool, mCool, condInfeasible, boiler_split, boiler_q, boiler_t_fg_out, boiler_t_oil_out, boiler_dp
      } = solved;
      const { v: v_oil, re: re_oil, f: f_darcy } = res_supply;
      state.T_cp_in = solved.t_cp_pump_out ?? t_cp_liq_in;

      const balanceEl = document.getElementById('badge_balance');
      if (balanceEl) {
        const overPressure = p_evap > 1.2 * state.P_evap_bar; // vessels are rated for 1.2 x the design pressure
        balanceEl.textContent = converged
          ? `🔁 Denge: ${passes} tur, enerji farkı ${Math.abs(balance_kw).toFixed(2)} kW` + (overPressure ? ` | ⚠️ Buhar basıncı ${uP(p_evap, 1)}, tasarımın üstünde` : '')
            + (design ? '' : ' | ⚠️ Tasarım noktasında buhar üretilmiyor: UA ve basınçlar sabit tutuldu')
          : `⚠️ Denge bulunamadı (${passes} tur, enerji farkı ${Math.abs(balance_kw).toFixed(0)} kW): sonuçlar geçici`;
        balanceEl.style.color = converged && !overPressure && design ? '' : '#b91c1c';
      }

      // Oil degradation limit: hottest boiler outlet against the fluid's maximum bulk temperature
      const t_oil_limit = (THERMAL_OILS[state.oil_fluid_sel] || {}).t_max;
      ['sh', 'ph'].forEach(hx => {
        const note = document.getElementById(`${hx}_fouling_note`);
        if (note) note.textContent = foulingNote(hx);
      });
      const oilTempEl = document.getElementById('badge_oil_temp');
      if (oilTempEl) {
        const film_limit = (THERMAL_OILS[state.oil_fluid_sel] || {}).t_film_max;
        const t_film = Math.max(...solved.boiler_t_film.slice(0, state.n_boilers));
        const over = [];
        if (t_oil_limit !== undefined && t_oil_max > t_oil_limit) over.push(`⚠️ Yağ ${uT(t_oil_max, 0)}, ${state.oil_fluid_sel} sınırı ${uT(t_oil_limit, 0)}`);
        if (film_limit !== undefined && t_film > film_limit) over.push(`⚠️ Kazan borusu yüzeyinde yağ ${uT(t_film, 0)}, film sınırı ${uT(film_limit, 0)}`);
        const t_orc_limit = (ORC_FLUIDS[state.orc_fluid_sel] || {}).t_max_c;
        if (m_cp_actual > 0.05 && t_orc_limit !== undefined && t_cp_sup > t_orc_limit) {
          over.push(`⚠️ ${state.orc_fluid_sel} buharı ${uT(t_cp_sup, 0)}, termal sınır ${uT(t_orc_limit, 0)}`);
        }
        oilTempEl.style.display = over.length ? '' : 'none';
        oilTempEl.textContent = over.join(' | ');
      }

      // Update Hydraulic Badge
      const hydEl = document.getElementById('badge_hydraulics');
      if (hydEl) {
        if (state.n_boilers === 1) {
          hydEl.innerHTML = `⚖️ Hidrolik: Tek Hat (Kazan ΔP = ${uP(max_dp, 2)}, Toplam = ${uP(dp_bar, 2)})`;
        } else if (dp_diff < 0.05) {
          hydEl.innerHTML = `⚖️ Hidrolik: Dengeli ${state.n_boilers} Kazan (ΔP_kazan = ${uP(max_dp, 2)}, Toplam = ${uP(dp_bar, 2)})`;
        } else {
          hydEl.innerHTML = `⚠️ Balans Farkı: <b>${uP(dp_diff, 2)}</b> (Maks: ${uNum(max_dp, 2, 'bar')}, Min: ${uNum(min_dp, 2, 'bar')})`;
        }
      }

      const svgCondAcc = document.getElementById('svg_cond_acc');
      const svgCondWater = document.getElementById('svg_cond_water');
      if (svgCondAcc) svgCondAcc.style.display = isAirCond ? '' : 'none';
      if (svgCondWater) svgCondWater.style.display = isAirCond ? 'none' : '';
      const btnCondAir = document.getElementById('btn_cond_mode_air');
      const btnCondWater = document.getElementById('btn_cond_mode_water');
      if (btnCondAir) btnCondAir.classList.toggle('active', isAirCond);
      if (btnCondWater) btnCondWater.classList.toggle('active', !isAirCond);
      const condTitle = document.getElementById('lbl_cond_title');
      if (condTitle) condTitle.textContent = isAirCond ? '💨 KONDENSER (ACC)' : '❄️ KONDENSER (SU)';

      const w_net_kw = netPowerKw(solved);
      const w_turb_shown = (condInfeasible || !(q_boiler > 0)) ? 0.0 : w_turb_kw;
      const plant_eff = (q_boiler > 10000.0) ? (w_net_kw / (q_boiler / 1000.0) * 100.0) : 0.0;

      // Safe DOM helper
      const setTxt = (id, text) => {
        const el = document.getElementById(id);
        if (el) el.textContent = text;
      };
      const setBadge = (id, main, detail) => {
        const lines = document.querySelectorAll(`#${id} tspan`);
        if (lines.length !== 2) return;
        const svgEl = lines[0].ownerSVGElement;
        const visible = svgEl && svgEl.style.display !== 'none' && svgEl.getBoundingClientRect().width > 0;
        [main, detail].forEach((text, i) => {
          lines[i].textContent = text;
          lines[i].style.fontSize = '';
          if (!visible) return;
          const box = lines[i].closest('g').querySelector('rect').width.baseVal.value;
          const wide = lines[i].getComputedTextLength() / (box - 8); // long units such as kg/h get smaller text
          if (wide > 1) lines[i].style.fontSize = `${parseFloat(getComputedStyle(lines[i]).fontSize) / wide}px`;
        });
      };

      // Update Top KPIs
      const w_parasitic_total_kw = w_pump_kw + w_cp_pump_kw + w_cond_parasitic_kw;
      setTxt('kpi_q_boiler', (q_boiler / 1000.0).toFixed(0) + ' kW');
      setTxt('kpi_w_net', w_net_kw.toFixed(0) + ' kW');
      const kpiNetEl = document.getElementById('kpi_w_net');
      if (kpiNetEl) kpiNetEl.style.color = w_net_kw < 0 ? '#dc2626' : '#16a34a';
      setTxt('kpi_w_net_sub', `Brüt: ${w_turb_shown.toFixed(0)} kW | İç Tüketim: ${w_parasitic_total_kw.toFixed(1)} kW`);
      const q_loss_disp = solved.q_pipe_loss || 0.0;
      const q_orc_disp_w = (converged && q_orc_total > q_boiler - q_loss_disp && q_orc_total - (q_boiler - q_loss_disp) <= 500.0)
        ? Math.max(0.0, q_boiler - q_loss_disp)
        : q_orc_total;
      setTxt('kpi_q_orc', (q_orc_disp_w / 1000.0).toFixed(0) + ' kW');
      setTxt('kpi_q_orc_sub', m_cp_actual < state.m_cp - 0.05
        ? `Buhar ${uM(m_cp_actual, 1)} (tasarım ${uNum(state.m_cp, 1, 'kg/s')})`
        : 'Süperheater + Evaporatör + Ön Isıtıcı');
      setTxt('kpi_plant_eff', '%' + plant_eff.toFixed(1));
      setTxt('kpi_bypass', (state.bypass_ratio === 0) ? '%0 (Kapalı)' : '%' + (state.bypass_ratio * 100).toFixed(0));
      setTxt('kpi_bypass_flow', uM(m_bypass, 1) + ' yağı by-pass');

      // Update Power & Parasitic Consumption Balance Strip
      setTxt('pwr_w_turb', w_turb_shown.toFixed(0) + ' kW');
      setTxt('pwr_w_parasitic_total', w_parasitic_total_kw.toFixed(1) + ' kW');
      setTxt('pwr_w_oil_pump', w_pump_kw.toFixed(1) + ' kW');
      setTxt('pwr_w_cp_pump', w_cp_pump_kw.toFixed(1) + ' kW');
      setTxt('pwr_w_cond', w_cond_parasitic_kw.toFixed(1) + ' kW');
      setTxt('pwr_w_net', w_net_kw.toFixed(0) + ' kW');
      const pwrNetEl = document.getElementById('pwr_w_net');
      if (pwrNetEl) pwrNetEl.style.color = w_net_kw < 0 ? '#dc2626' : '#16a34a';
      const condTypeLbl = document.getElementById('pwr_lbl_cond_type');
      if (condTypeLbl) {
        condTypeLbl.textContent = (state.condenser_type === 'air') ? '💨 ACC Fanı:' : '❄️ Kule Pompası:';
      }

      const pinchEl = document.getElementById('kpi_pinch');
      const pinchSub = document.getElementById('kpi_pinch_sub');
      if (pinchEl) {
        pinchEl.textContent = uDT(delta_t_pinch, 1);
        if (delta_t_pinch < 5.0) {
          pinchEl.style.color = '#dc2626';
          if (pinchSub) pinchSub.innerHTML = '⚠️ <span style="color:#dc2626; font-weight:700;">Pinch İhlali!</span>';
        } else if (delta_t_pinch < 15.0) {
          pinchEl.style.color = '#d97706';
          if (pinchSub) pinchSub.innerHTML = '⚠️ Sınırda Aralık';
        } else {
          pinchEl.style.color = '#0284c7';
          if (pinchSub) pinchSub.innerHTML = '✅ Normal / Güvenli';
        }
      }

      // Update Boiler Node Badges
      for (let i = 1; i <= 5; i++) {
        setTxt(`lbl_boiler${i}_q`, `Q${i} = ${(boiler_q[i - 1] / 1000.0).toFixed(0)} kW`);
        if (state.boilers && state.boilers[i - 1]) {
          setTxt(`txt_fg${i}_in`, `${uT(state.boilers[i-1].T_flue_in, 0)} · ${uM(state.boilers[i-1].m_flue, 1)}`);
        }
        setTxt(`txt_fg${i}_out`, `Çıkış ${uT(boiler_t_fg_out[i-1], 0)}`);
      }

      // Equipment Labels
      setTxt('lbl_sh_q', 'Q = ' + (q_sh / 1000.0).toFixed(0) + ' kW');
      setTxt('lbl_ph_q', 'Q = ' + (q_ph / 1000.0).toFixed(0) + ' kW');
      setTxt('lbl_pump_w', 'W_el = ' + w_pump_kw.toFixed(1) + ' kW');
      setTxt('lbl_turb_w', 'P = ' + w_turb_kw.toFixed(0) + ' kW');
      setTxt('lbl_valve_pct', '%' + (state.bypass_ratio * 100).toFixed(0) + ' By-Pass');
      setTxt('lbl_cond_q', 'Q = ' + (q_cond / 1e6).toFixed(2) + ' MW');
      setTxt('lbl_cp_pump_w', 'W = ' + w_cp_pump_kw.toFixed(1) + ' kW');
      const recupNode = document.getElementById('node_recuperator');
      if (recupNode) recupNode.style.display = state.enable_recuperator ? '' : 'none';
      const recupBtn = document.getElementById('btn_recup_toggle');
      if (recupBtn) {
        recupBtn.classList.toggle('active', Boolean(state.enable_recuperator));
        recupBtn.textContent = state.enable_recuperator ? '🔄 Reküperatör: Açık' : '🔄 Reküperatör: Kapalı';
      }
      setTxt('lbl_recup_q', 'Q = ' + ((solved.q_recup || 0) / 1000.0).toFixed(0) + ' kW');

      // ================= DIRECT FLUID LINE BADGE UPDATES =================
      // Oil pressures along the loop: expansion tank / pump inlet pressure plus losses still ahead of the oil
      const pOilIn = state.P_oil_tank_bar || 2.0;
      const p_ret = pOilIn + res_ret.dp_bar;
      const p_oil_ret_bar = p_ret;
      const p_oil_mid_bar = p_ret + dp_ph_bar;
      const p_oil_sup_bar = p_ret + dp_hx_bar + res_supply.dp_bar;

      const t_cp_exh = solved.t_cp_exh ?? (t_c_sat + 2.0);


      const oilName = state.oil_fluid_sel || 'Therminol 66';
      const orcName = state.orc_fluid_sel || 'Siklopentan';

      const kgs = m => uM(m, 1);
      setBadge('txt_oil_sup_fluid', `${uT(t_oil_sup, 1)} · ${uP(p_oil_sup_bar, 2)}`, `Kazan manifoldu · ${kgs(state.m_oil)}`);
      setBadge('txt_sh_in_fluid', `${uT(t_oil_sh_in_final, 1)} · ${kgs(m_active)}`, `SH girişi · kayıp ${uDT(delta_t_loss_final, 1)}`);
      setBadge('txt_oil_mid_fluid', `${uT(t_oil_sh_out, 1)} · ${uP(p_oil_mid_bar, 2)}`, `Yağ, SH çıkışı · ${kgs(m_active)}`);
      setBadge('txt_oil_ret_fluid', `${uT(t_oil_ph_out, 1)} · ${uP(p_oil_ret_bar, 2)}`, `Yağ, PH/Evap çıkışı · ${kgs(m_active)}`);
      setBadge('txt_oil_mixed_fluid', `${uT(t_oil_ret_mixed, 1)}`, `Dönüş yağı · ${kgs(state.m_oil)}`);
      setBadge('txt_cp_vap_fluid', `${uT(t_sat, 1)} · ${uP(p_evap, 1)}`, `Doymuş · ${kgs(m_cp_actual)}`);
      setBadge('txt_cp_sup_fluid', `${uT(t_cp_sup, 1)} · ${uP(p_evap, 1)}`, `Kızgın buhar · ${kgs(m_cp_actual)}`);
      setBadge('txt_cp_exh_fluid', `${uT(t_cp_exh, 1)} · ${uP(p_cond_actual, 1)}`, `Türbin egzozu · ${kgs(m_cp_actual)}`);
      setBadge('txt_cp_liq_fluid', `${uT(t_cp_liq_in, 1)} · ${uP(p_evap, 1)}`, `Sıvı besleme · ${kgs(m_cp_actual)}`);
      const condEl = document.getElementById('badge_condenser');
      if (condEl) {
        condEl.style.display = condInfeasible ? '' : 'none';
        condEl.textContent = condInfeasible ? `⚠️ Kondenser çalışamaz: tasarım yoğuşması ${uT(t_c_sat, 0)}, soğutucu girişi ${uT(tCool, 0)}` : '';
      }
      setBadge('txt_cw_fluid', `${uNum(tCool, 0, '°C')} → ${uT(tCool + dtCool, 0)}`,
        `${isAirCond ? 'Hava' : 'Su'} ${kgs(mCool)} · ${isAirCond ? 'fan' : 'pompa'} ${w_cond_parasitic_kw.toFixed(0)} kW`);
      setTxt('txt_pid_fluids', `Isı transfer yağı: ${oilName}   |   ORC akışkanı: ${orcName}`);

      // Bypass pipe visuals
      const bypassPipe = document.getElementById('pipe_bypass');
      if (bypassPipe) {
        if (state.bypass_ratio > 0.02) {
          bypassPipe.style.stroke = '#f59e0b';
          bypassPipe.style.strokeWidth = 3 + state.bypass_ratio * 4;
          bypassPipe.style.opacity = '1.0';
          bypassPipe.style.strokeDasharray = 'none';
        } else {
          bypassPipe.style.opacity = '0.25';
          bypassPipe.style.strokeDasharray = '';
        }
      }

      const orcOpacity = (state.bypass_ratio >= 0.98) ? '0.3' : '1.0';
      const pipeOilSh = document.getElementById('pipe_oil_to_sh');
      if (pipeOilSh) pipeOilSh.style.opacity = orcOpacity;
      const pipeOilMid = document.getElementById('pipe_oil_mid');
      if (pipeOilMid) pipeOilMid.style.opacity = orcOpacity;
      const pipeOilRet = document.getElementById('pipe_oil_ret');
      if (pipeOilRet) pipeOilRet.style.opacity = orcOpacity;

      // Update Live Diagnostic HUD in Right-Side Inspector
      updateInspectorLiveHUD({
        q_boiler: q_boiler / 1000.0,
        q_sh: q_sh / 1000.0,
        q_evap: q_evap / 1000.0,
        q_pre: q_pre / 1000.0,
        q_ph: q_ph / 1000.0,
        q_orc_total: q_orc_total / 1000.0,
        q_cond: q_cond / 1000.0,
        w_turb_mech_kw: w_turb_mech_kw,
        w_turb_kw: w_turb_kw,
        w_net_kw: w_net_kw,
        w_pump_kw: w_pump_kw,
        w_pump_shaft_kw: solved.w_pump_shaft_kw,
        w_cp_pump_kw: w_cp_pump_kw,
        w_cp_pump_shaft_kw: solved.w_cp_pump_shaft_kw,
        w_cond_parasitic_kw: w_cond_parasitic_kw,
        m_active: m_active,
        m_bypass: m_bypass,
        m_cp_actual: m_cp_actual,
        t_oil_sup: t_oil_sup,
        t_oil_sh_in: t_oil_sh_in_final,
        t_oil_sh_out: t_oil_sh_out,
        t_oil_evap_out: t_oil_evap_out,
        t_oil_ph_out: t_oil_ph_out,
        t_oil_ret_mixed: t_oil_ret_mixed,
        t_sat: t_sat,
        t_cp_sup: t_cp_sup,
        t_cp_exh: t_cp_exh,
        t_cp_recup_exh: solved.t_cp_recup_exh ?? t_cp_exh,
        t_cp_pump_out: solved.t_cp_pump_out ?? t_cp_liq_in,
        q_recup: (solved.q_recup || 0) / 1000.0,
        t_c_sat: t_c_sat,
        t_cp_liq_in: t_cp_liq_in,
        delta_t_pinch: delta_t_pinch,
        boiler_q: boiler_q.map(q => q / 1000.0),
        boiler_t_fg_out: boiler_t_fg_out,
        boiler_dp: boiler_dp,
        boiler_t_film: solved.boiler_t_film,
        p_evap: p_evap,
        oil_op: oil_op,
        boiler_t_oil_out: boiler_t_oil_out,
        boiler_split: boiler_split,
        dp_bar: dp_bar,
        dp_pipes_sum_bar: dp_pipes_sum_bar,
        dp_static_bar: dp_static_bar,
        dp_hx_bar: dp_hx_bar,
        dp_sh_bar: dp_sh_bar,
        dp_ph_bar: dp_ph_bar,
        dp_fit_bar: dp_fit_bar,
        oil: oil,
        v_oil: v_oil,
        re_oil: re_oil,
        f_darcy: f_darcy,
        max_dp: max_dp,
        p_cond_actual: p_cond_actual,
        pr: pr,
        dh_is: dh_is / 1000.0, // in kJ/kg
        res_supply: res_supply,
        res_bin: res_bin,
        res_ret: res_ret,
        res_byp: res_byp
      });

      const boilerTelemetry = [];
      for (let i = 0; i < state.n_boilers; i++) {
        const m_i = state.m_oil * boiler_split[i];
        boilerTelemetry.push({
          index: i + 1,
          Q_kW: (boiler_q[i] || 0) / 1000.0,
          T_oil_out_C: boiler_t_oil_out[i],
          T_flue_out_C: boiler_t_fg_out[i] || 0,
          m_oil_kg_s: m_i,
          dp_bar: boiler_dp[i] || 0
        });
      }

      const plant3DTelemetry = {
        n_boilers: state.n_boilers,
        boilers: boilerTelemetry,
        superheater: { Q_kW: q_sh / 1000.0, T_oil_in: t_oil_sh_in_final, T_oil_out: t_oil_sh_out, T_cp_out: t_cp_sup },
        boiler: { Q_kW: q_ph / 1000.0, Q_evap_kW: q_evap / 1000.0, Q_pre_kW: q_pre / 1000.0, T_oil_in: t_oil_sh_out, T_oil_evap_out: t_oil_evap_out, T_oil_out: t_oil_ph_out, T_sat: t_sat },
        recuperator: {
          enabled: Boolean(state.enable_recuperator),
          eff: state.recup_eff ?? 0.61,
          Q_kW: (solved.q_recup || 0) / 1000.0,
          T_hot_in: t_cp_exh,
          T_hot_out: solved.t_cp_recup_exh ?? t_cp_exh,
          T_cold_in: solved.t_cp_pump_out ?? t_cp_liq_in,
          T_cold_out: t_cp_liq_in
        },
        turbine: { W_mech_kW: w_turb_mech_kw, W_el_kW: w_turb_kw, eta_is: turb_eta_is, dh_is_kJ: dh_is / 1000.0, pr: pr },
        condenser: { Q_kW: q_cond / 1000.0, type: state.condenser_type, W_parasitic_kW: w_cond_parasitic_kw, T_coolant_in_C: tCool, T_coolant_out_C: tCool + dtCool, m_cw_kg_s: mCool },
        pump_oil: { W_kW: w_pump_kw, m_oil: state.m_oil, dp_bar: dp_bar },
        pump_cp: { W_kW: w_cp_pump_kw, m_cp: m_cp_actual, T_liq_C: solved.t_cp_pump_out ?? t_cp_liq_in, dp_bar: Math.max(0.0, p_evap - p_cond_actual) },
        valve: { bypass_pct: state.bypass_ratio * 100.0, m_bypass_kg_s: m_bypass, m_active_kg_s: m_active },
        operating_point: {
          converged: converged, passes: passes, energy_gap_kW: balance_kw, P_evap_bar: p_evap, P_cond_bar: p_cond_actual,
          T_oil_supply_C: t_oil_sup, T_oil_return_C: t_oil_ret_mixed, oil_cp: oil_op.cp, oil_rho: oil_op.rho, oil_mu: oil_op.mu,
          sections: oilSections({ ...solved, res_supply, res_bin, res_ret, res_byp })
        },
        // Stream temperatures by pipe run, for the 3D pipe colours
        lines: {
          oil_sup: t_oil_sup, oil_sh_in: t_oil_sh_in_final, oil_mid: t_oil_sh_out, oil_ret: t_oil_ph_out, oil_mixed: t_oil_ret_mixed, bypass: t_oil_sup,
          cp_vap: t_sat, cp_sup: t_cp_sup, cp_exh: t_cp_exh, cp_cond: t_c_sat, cp_liq: t_cp_liq_in, coolant: tCool, coolant_out: tCool + dtCool
        },
        // Pressures shown on the line badges, for the pipe tooltips
        lines_bar: {
          oil_sup: p_oil_sup_bar, oil_sh_in: p_ret + dp_hx_bar, bypass: p_ret + dp_hx_bar, oil_mid: p_oil_mid_bar, oil_ret: p_oil_ret_bar,
          cp_vap: p_evap, cp_sup: p_evap, cp_exh: p_cond_actual, cp_cond: p_cond_actual, cp_liq: p_evap
        },
        pump_oil_bar: { in: pOilIn, out: pOilIn + dp_bar },
        fluids: { oil: oilName, orc: orcName, coolant: isAirCond ? 'Hava' : 'Su' },
        orc: { W_net_kW: w_net_kw, fluid: state.orc_fluid_sel, eta_cycle: (q_orc_total > 10000.0 ? ((w_turb_kw - w_cp_pump_kw) / (q_orc_total / 1000.0)) : 0.0) }
      };
      window.latestCalcResult = plant3DTelemetry;
      refreshOilFields();

      if (typeof window.updatePlant3D === "function") {
        try {
          window.updatePlant3D(plant3DTelemetry);
        } catch (err3d) {
          console.warn("3D plant sync warning:", err3d);
        }
      }
      recordChange(solved);
    }

    function normalizeEquipmentId(rawEq) {
      let canon = String(rawEq || 'boiler_1').replace(/^node_/, '');
      if (canon === 'sh') canon = 'superheater';
      if (canon === 'ph') canon = 'preheater';
      return canon;
    }

    // Update Live Diagnostic HUD in Right-Side Inspector
    function updateInspectorLiveHUD(data) {
      const hud = document.getElementById('insp_live_hud');
      if (!hud) return;

      const eq = normalizeEquipmentId(state.selected_eq || 'boiler_1');
      let title = '';
      let badge = '';
      let rows = [];
      let extra = '';

      const bMatch = eq.match(/^boiler_?([1-5])?$/);
      if (bMatch || eq === 'boiler') {
        const bNum = bMatch && bMatch[1] ? parseInt(bMatch[1]) : 1;
        const bIdx = Math.max(0, Math.min(state.n_boilers - 1, bNum - 1));
        const q_b = (data.boiler_q && data.boiler_q[bIdx] !== undefined) ? data.boiler_q[bIdx] : 0;
        const t_fg_out = (data.boiler_t_fg_out && data.boiler_t_fg_out[bIdx] !== undefined) ? data.boiler_t_fg_out[bIdx] : 0;
        const dp_b = (data.boiler_dp && data.boiler_dp[bIdx] !== undefined) ? data.boiler_dp[bIdx] : 0;
        const splitPct = Math.round(data.boiler_split[bIdx] * 100);
        const m_oil_b = data.boiler_split[bIdx] * state.m_oil;

        const methodLabel = state.whru_solver_method || 'Kendi Algoritmamız (Epsilon-NTU)';
        const isLmtd = String(methodLabel).toLowerCase().includes('lmtd');
        const dt_pinch_boiler = t_fg_out - data.t_oil_ret_mixed;
        const pinchSafe = dt_pinch_boiler >= 15.0;
        const t_film = data.boiler_t_film[bIdx], film_limit = (THERMAL_OILS[state.oil_fluid_sel] || {}).t_film_max;
        const pinchStatus = pinchSafe
          ? `✅ Güvenli (${uDT(dt_pinch_boiler, 1)})`
          : `⚠️ DÜŞÜK PINCH (${uNum(dt_pinch_boiler, 1, 'Δ°C')} < ${uDT(15, 0)})`;

        title = `📊 WHRU-${bIdx + 1} Canlı Telemetri (${isLmtd ? 'LMTD' : 'ε-NTU'})`;
        badge = `${q_b.toFixed(0)} kW`;
        rows = [
          { label: 'Kazan Isıl Gücü (Q_kazan):', val: `${q_b.toFixed(0)} kW`, color: '#ea580c' },
          { label: 'Ana Çözücü Algoritması:', val: escHtml(methodLabel), color: '#0f3a5d' },
          { label: 'Akış Tipi & U Modu:', val: `${escHtml((state.whru_flow_type || 'Çapraz').split(' ')[0])} / ${escHtml((state.whru_u_mode || 'Basit').split(' ')[0])}`, color: '#475569' },
          { label: 'Baca Gazı Giriş / Çıkış:', val: `${uT(state.boilers[bIdx].T_flue_in, 1)} ➔ ${uT(t_fg_out, 1)}`, color: '#0f172a' },
          { label: 'Kızgın Yağ Debisi (Pay):', val: `${uM(m_oil_b, 1)} (%${splitPct})`, color: '#0284c7' },
          { label: 'Yağ Döngüsü Sıcaklıkları:', val: `${uT(data.t_oil_ret_mixed, 1)} ➔ ${uT(data.boiler_t_oil_out[bIdx], 1)}`, color: '#0f172a' },
          { label: 'Boru Yüzeyinde Yağ (yaklaşık):', val: `${uT(t_film, 0)} ${film_limit === undefined ? '(film sınırı kayıtlı değil)' : `${t_film > film_limit ? '⚠️' : '✅'} sınır ${uT(film_limit, 0)}`}`, color: film_limit === undefined ? '#475569' : t_film > film_limit ? '#dc2626' : '#16a34a' },
          { label: 'Kazan Pinch Farkı (ΔT_pinch):', val: pinchStatus, color: pinchSafe ? '#16a34a' : '#dc2626' },
          { label: 'Hidrolik Direnç (ΔP):', val: `${uP(dp_b, 2)}`, color: '#475569' }
        ];
      } else if (eq === 'pipe_oil_mid') {
        hud.innerHTML = ''; // no pipe size of its own, so no friction figures
        return;
      } else if (eq.startsWith('pipe_')) {
        let pKey = eq.replace('pipe_', '');
        if (pKey === 'return') pKey = 'return_line';
        const pObj = (state.pipes && state.pipes[pKey]) ? state.pipes[pKey] : state.pipes.supply;
        const pRes = (pKey === 'boiler_inlet') ? data.res_bin : (pKey === 'bypass') ? data.res_byp : (pKey === 'return_line') ? data.res_ret : data.res_supply;

        const v = pRes ? pRes.v : 0;
        const velSafe = (v >= 1.2 && v <= 2.6);
        const velStatus = velSafe ? '✅ İdeal Hız' : (v < 1.2 ? '⚠️ Düşük / Çökelme' : '⚠️ Yüksek / Aşınma');
        title = `🔄 ${escHtml(pObj.name)} (${escHtml(pObj.dn)})`;
        badge = `${uP(pRes ? pRes.dp_bar : 0, 3)}`;
        rows = [
          { label: 'Nominal Çap / İç Çap:', val: `${escHtml(pObj.dn)} (Di = ${pObj.di_mm.toFixed(1)} mm)`, color: '#0f3a5d' },
          { label: 'Eşdeğer Hat Uzunluğu:', val: `${pObj.length_m.toFixed(1)} m`, color: '#0f172a' },
          { label: 'Akış Hızı (v):', val: `${v.toFixed(2)} m/s (${velStatus})`, color: velSafe ? '#16a34a' : '#d97706' },
          { label: 'Reynolds Sayısı (Re):', val: `${Math.round(pRes ? pRes.re : 0).toLocaleString('en-US')}`, color: '#0f172a' },
          { label: 'Darcy Sürtünme Faktörü (f):', val: `${(pRes ? pRes.f : 0.02).toFixed(4)}`, color: '#475569' },
          { label: 'Segment Basınç Kaybı (ΔP):', val: `${uP(pRes ? pRes.dp_bar : 0, 3)}`, color: '#ea580c' },
          { label: 'Toplam Hatlar Kaybı (ΣΔP_hat):', val: `${uP(data.dp_pipes_sum_bar, 3)}`, color: '#0284c7' }
        ];
      } else if (eq === 'valve') {
        const isBypassActive = state.bypass_ratio > 0.01;
        const isFullBypass = state.bypass_ratio >= 0.98;
        title = '🔀 By-Pass Hattı Hidrolik Dengesi';
        badge = isFullBypass ? '🔴 Tam By-Pass' : (isBypassActive ? `🟡 %${Math.round(state.bypass_ratio * 100)} By-Pass` : '🟢 Tam Kapalı');
        rows = [
          { label: 'Eşanjörlere Giden Aktif Debi:', val: `${uM(data.m_active, 1)} (%${Math.round((1 - state.bypass_ratio) * 100)})`, color: '#16a34a' },
          { label: 'By-Pass Edilen Yağ Debisi:', val: `${uM(data.m_bypass, 1)} (%${Math.round(state.bypass_ratio * 100)})`, color: isBypassActive ? '#ea580c' : '#64748b' },
          { label: 'Kızgın Yağ Dağıtım Sıcaklığı:', val: `${uT(data.t_oil_sup, 1)}`, color: '#0f172a' },
          { label: 'Dönüş Karışım Sıcaklığı:', val: `${uT(data.t_oil_ret_mixed, 1)}`, color: '#0f172a' },
          { label: 'ORC Eşanjör Isı Transferi:', val: `${data.q_orc_total.toFixed(0)} kW`, color: '#0284c7' }
        ];
      } else if (eq === 'superheater') {
        title = `♨️ Süperheater (TEMA ${escHtml(state.sh_tema_type)})`;
        badge = `${data.q_sh.toFixed(0)} kW`;
        const dt_sup = data.t_cp_sup - data.t_sat;
        const p_des_sh = Math.max(16.0, Math.max(state.P_evap_bar, data.p_evap) * 1.20);
        const r_sh_mm = 250.0;
        const ca_mm = 1.5;
        const s_mpa = 118.0;
        const e_eff = 0.85;
        const p_mpa = p_des_sh * 0.1;
        const t_min_sh = ((p_mpa * (r_sh_mm + ca_mm)) / (s_mpa * e_eff - 0.6 * p_mpa)) + ca_mm;

        const tMaxOrc = getActiveOrcFluid().t_max_c;
        const orcOverLimit = (data.m_cp_actual > 0.05 && tMaxOrc !== undefined && data.t_cp_sup > tMaxOrc);
        rows = [
          { label: 'Kızdırıcı Isıl Gücü (Q_sh):', val: `${data.q_sh.toFixed(0)} kW`, color: '#ea580c' },
          { label: 'Yağ Giriş / Çıkış:', val: `${uT(data.t_oil_sh_in, 1)} ➔ ${uT(data.t_oil_sh_out, 1)} (ΔT=${uDT(Math.max(0, data.t_oil_sh_in - data.t_oil_sh_out), 1)})`, color: '#0f172a' },
          { label: 'ORC Akışkan Doyma / Aşırı Kızdırma:', val: `${uT(data.t_sat, 1)} ➔ ${uT(data.t_cp_sup, 1)}${orcOverLimit ? ` ⚠️ Termal sınır (${uT(tMaxOrc, 0)}) aşıldı` : ''}`, color: orcOverLimit ? '#dc2626' : '#0284c7' },
          { label: 'Aşırı Kızdırma Farkı (ΔT_sup):', val: `${uDT(dt_sup, 1)} ${dt_sup < 5.0 ? '⚠️ Düşük' : '✅ Kuru Buhar'}`, color: dt_sup < 5.0 ? '#dc2626' : '#16a34a' },
          { label: 'ASME UG-27 Cidar Kalınlığı (t_min):', val: `${t_min_sh.toFixed(1)} mm (P_des=${uP(p_des_sh, 1)}, CA=${ca_mm}mm)`, color: '#0f3a5d' },
          { label: 'Aktif Yağ Debisi:', val: `${uM(data.m_active, 1)}`, color: '#475569' }
        ];
      } else if (eq === 'preheater') {
        title = `💧 Kettle Reboiler (${escHtml((state.st_tema_type || 'K').split(' ')[0])}) & Evap`;
        badge = `${data.q_ph.toFixed(0)} kW`;
        const targetPinch = state.st_pinch_min_target || 8.0;
        const pinchTargetMet = data.delta_t_pinch >= targetPinch;
        const p_des_ph = Math.max(16.0, Math.max(state.P_evap_bar, data.p_evap) * 1.20);
        const isKettle = (state.st_tema_type || 'K').startsWith('K');
        const dome = kettleDome(state, data);
        const r_ph_mm = (isKettle ? dome.shell_mm : state.st_bundle_mm) / 2;
        const ca_mm_ph = 1.5;
        const p_mpa_ph = p_des_ph * 0.1;
        const t_min_ph = ((p_mpa_ph * (r_ph_mm + ca_mm_ph)) / (118.0 * 0.85 - 0.6 * p_mpa_ph)) + ca_mm_ph;
        const highPinchNote = (data.delta_t_pinch > 50.0 && data.m_active > 0.1)
          ? ' | ℹ️ Yüksek pinch — daha fazla yağ ΔT için UA_ph / m_cp artırılabilir'
          : '';
        rows = [
          { label: 'Buharlaştırıcı + Ön Isıtıcı Gücü:', val: `${data.q_ph.toFixed(0)} kW (Evap: ${(data.q_evap ?? 0).toFixed(0)} + Ön Is.: ${(data.q_pre ?? 0).toFixed(0)})`, color: '#ea580c' },
          { label: 'TEMA Tipi & Buhar Kubbesi:', val: `${escHtml((state.st_tema_type || 'K').split(' ')[0])} | Kubbe Çap Oranı: ${state.st_kettle_dome_ratio.toFixed(2)}`, color: '#0f3a5d' },
          ...(isKettle ? [
            { label: 'Gövde Çapı / Buhar Boşluğu:', val: `${dome.shell_mm.toFixed(0)} mm / ${dome.freeboard_mm.toFixed(0)} mm ${dome.freeboard_mm >= 250 ? '✅' : '⚠️ 250 mm altında'}`, color: dome.freeboard_mm >= 250 ? '#16a34a' : '#dc2626' },
            { label: 'Sıvı Yüzeyinde Buhar Hızı:', val: `${dome.v.toFixed(2)} m/s, sınır ${dome.v_max.toFixed(2)} m/s ${dome.load <= 1 ? '✅' : '⚠️ Damla sürüklenir'}`, color: dome.load <= 1 ? '#16a34a' : '#dc2626' }
          ] : []),
          { label: 'Demister (Damla Tutucu):', val: `${escHtml((state.st_demister_type || 'SS316').split(' ')[0])}`, color: '#475569' },
          { label: 'Yağ Kademesi (SH→Evap→PH):', val: `${uT(data.t_oil_sh_out, 1)} ➔ ${uT(data.t_oil_evap_out, 1)} ➔ ${uT(data.t_oil_ph_out, 1)} (ΔT=${uDT(Math.max(0, data.t_oil_sh_out - data.t_oil_ph_out), 1)})`, color: '#0f172a' },
          { label: 'Doyma Sıcaklığı (T_sat):', val: `${uT(data.t_sat, 1)} (${uP(data.p_evap, 1)})`, color: '#0284c7' },
          { label: 'Pinch Yaklaşımı (ΔT_pinch):', val: `${uDT(data.delta_t_pinch, 1)} (Hedef: ≥${uDT(targetPinch, 1)}) ${pinchTargetMet ? '✅ Sağlandı' : '⚠️ PINCH İHLALİ'}${highPinchNote}`, color: pinchTargetMet ? '#16a34a' : '#dc2626' },
          { label: 'ASME UG-27 Kettle Gövde (t_min):', val: `${t_min_ph.toFixed(1)} mm (Gövde R=${r_ph_mm.toFixed(0)}mm, P_des=${uP(p_des_ph, 1)})`, color: '#0f3a5d' },
          { label: 'ORC Buharlaşma Debisi:', val: `${uM(data.m_cp_actual, 2)}`, color: '#0891b2' },
          { label: 'Şaşırtma Kesme / Aralık (bilgi):', val: `%${state.st_baffle_cut.toFixed(0)} / ${state.st_baffle_pitch.toFixed(0)} mm`, color: '#64748b' }
        ];
      } else if (eq === 'condenser') {
        const isAir = (state.condenser_type === 'air');
        const itd = isAir ? (data.t_c_sat - state.T_air_in) : (data.t_c_sat - state.T_cw_in);
        const tCondOut = data.t_cp_pump_out ?? data.t_cp_liq_in;
        const tCondIn = data.t_cp_recup_exh ?? data.t_cp_exh;
        const subcool = Math.max(0.0, data.t_c_sat - tCondOut);
        title = isAir ? '💨 ACC Hava Soğutmalı Kondenser' : '❄️ Su Soğutmalı Kondenser (Shell & Tube)';
        badge = `${data.q_cond.toFixed(0)} kW`;
        rows = [
          { label: 'Atılan Isı Yükü (Q_cond):', val: `${data.q_cond.toFixed(0)} kW`, color: '#0284c7' },
          { label: 'Yoğuşma Sıcaklığı / Basıncı:', val: `${uT(data.t_c_sat, 1)} (${uP(data.p_cond_actual, 2)})`, color: '#0f172a' },
          { label: 'Sıvı Kondensat Çıkış Sıcaklığı:', val: `${uT(tCondOut, 1)}`, color: '#0f172a' },
          { label: 'Aşırı Soğutma (Subcooling):', val: `${uDT(subcool, 1)} ✅ Güvenli`, color: '#16a34a' },
          { label: 'Giriş Sıcaklık Farkı (ITD):', val: `${uDT(itd, 1)} ${itd < 10.0 ? '⚠️ Düşük ITD' : '✅ Normal'}`, color: itd < 10.0 ? '#dc2626' : '#16a34a' },
          { label: 'Kondenser Parazitik Güç:', val: `${data.w_cond_parasitic_kw.toFixed(1)} kW`, color: '#64748b' }
        ];

        if (state.enable_multizone) {
          const cp_v = getActiveOrcFluid().cp_vap || 1700.0;
          const cp_l = getActiveOrcFluid().cp_liq || 2200.0;
          const q_desup_kw = (data.m_cp_actual * cp_v * Math.max(0.0, tCondIn - data.t_c_sat)) / 1000.0;
          const q_sub_kw = (data.m_cp_actual * cp_l * Math.max(0.0, data.t_c_sat - tCondOut)) / 1000.0;
          const q_cond_latent_kw = Math.max(0.0, data.q_cond - q_desup_kw - q_sub_kw);

          rows.push({
            label: '🔬 3-Bölge Isı Dağılımı:',
            val: `Kızgınlık: ${q_desup_kw.toFixed(0)} kW | Yoğuşma: ${q_cond_latent_kw.toFixed(0)} kW | Aşırı Soğutma: ${q_sub_kw.toFixed(0)} kW`,
            color: '#7c3aed'
          });
        }
      } else if (eq === 'cp_pump') {
        const activeOrcFluid = getActiveOrcFluid();
        const tPumpSuction = data.t_cp_pump_out ?? data.t_cp_liq_in;
        const [antA, antB, antC] = activeOrcFluid.antoine || [6.88676, 1121.1, 230.56];
        const p_sat_cp = Math.max(0.05, Math.pow(10, antA - antB / (tPumpSuction + antC)) / 750.06168);
        // Auto-size suction ID so liquid velocity <= 1.2 m/s (floor DN100 = 102.3 mm); scale NPSH_r by pump design flow
        const mCpDes = Math.max(11.5, state.m_cp || 11.5);
        const cpSuctDi = Math.max(102.3, Math.sqrt((4.0 * (mCpDes / activeOrcFluid.rho_liq)) / (Math.PI * 1.2)) * 1000.0);
        const h_f_cp = calcPipeDarcy(cpSuctDi, 5.0, data.m_cp_actual, activeOrcFluid.rho_liq, 0.00035).dp_pa / (activeOrcFluid.rho_liq * 9.81);
        const npsh_a = Math.max(0.0, ((data.p_cond_actual - p_sat_cp) * 1e5 / (activeOrcFluid.rho_liq * 9.81)) + state.z_hw - h_f_cp);
        const npsh_a_sat = Math.max(0.0, state.z_hw - h_f_cp);
        const npsh_r = 1.6 + 1.0 * Math.pow(data.m_cp_actual / mCpDes, 2);
        const margin = npsh_a - npsh_r;
        const cavSafe = margin >= 0.5;
        const hotwellOk = npsh_a_sat >= npsh_r;
        title = '⚡ ORC Sıvı Besleme Pompası';
        badge = `${data.w_cp_pump_kw.toFixed(1)} kW`;
        rows = [
          { label: 'Elektrik / Mil Gücü (W_el / BHP):', val: `${data.w_cp_pump_kw.toFixed(1)} / ${(data.w_cp_pump_shaft_kw || 0).toFixed(1)} kW`, color: '#7c3aed' },
          { label: 'Basınç Yükseltme (ΔP):', val: `${uNum(data.p_cond_actual, 2, 'bar')} ➔ ${uP(data.p_evap + (state.dp_orc_hx_bar ?? 0.5), 1)}`, color: '#0f172a' },
          { label: 'Sıvı Kütlesel Debisi:', val: `${uM(data.m_cp_actual, 2)}`, color: '#0284c7' },
          { label: 'NPSH Payı (Aşırı soğutmalı):', val: `${margin.toFixed(2)} m ${cavSafe ? '✅ Güvenli' : '⚠️ KAVİTASYON RİSKİ'}`, color: cavSafe ? '#16a34a' : '#dc2626' },
          { label: 'Doymuş Hotwell NPSH_a / NPSH_r:', val: `${npsh_a_sat.toFixed(2)} / ${npsh_r.toFixed(2)} m ${hotwellOk ? '✅' : '⚠️ Aşırı soğutmaya bağımlı'}`, color: hotwellOk ? '#16a34a' : '#d97706' },
          { label: 'Hotwell Kotu / Emiş Kaybı:', val: `${state.z_hw.toFixed(1)} m / ${h_f_cp.toFixed(2)} m`, color: '#475569' }
        ];
      } else if (eq === 'turbine') {
        const isDry = data.t_cp_exh > data.t_c_sat;
        title = `⚡ ORC Türbini (${escHtml(state.orc_fluid_sel)})`;
        badge = `${data.w_turb_kw.toFixed(0)} kW`;
        rows = [
          { label: 'İzantropik Entalpi Farkı (Δh_is):', val: `${data.dh_is.toFixed(1)} kJ/kg`, color: '#9333ea' },
          { label: 'Basınç Oranı (PR):', val: `${data.pr.toFixed(2)} (P_in=${data.p_evap.toFixed(1)} / P_exh=${data.p_cond_actual.toFixed(2)})`, color: '#0f172a' },
          { label: 'Brüt Mekanik Güç (W_mech):', val: `${data.w_turb_mech_kw.toFixed(0)} kW (η_is = %${Math.round((state.turb_eta_is || 0.85)*100)})`, color: '#16a34a' },
          { label: 'Jeneratör Elektrik Gücü (W_el):', val: `${data.w_turb_kw.toFixed(0)} kW (η_gen = %${Math.round((state.turb_eta_gen || 0.96)*100)})`, color: '#0284c7' },
          { label: 'Giriş / Egzoz Sıcaklığı:', val: `${uT(data.t_cp_sup, 1)} ➔ ${uT(data.t_cp_exh, 1)}`, color: '#0f172a' },
          { label: 'Kuru Buhar / Aşınma Durumu:', val: isDry ? '✅ Kuru Genleşme (Sıfır Aşınma)' : '⚠️ Sıvı Yoğuşma Riski', color: isDry ? '#16a34a' : '#dc2626' }
        ];
      } else if (eq === 'recuperator') {
        title = '🔄 Reküperatör (HE-9302) İç Isı Geri Kazanımı';
        badge = state.enable_recuperator ? `${(data.q_recup || 0).toFixed(0)} kW` : 'Kapalı';
        rows = [
          { label: 'Durum:', val: state.enable_recuperator ? '✅ Aktif' : '⏸ Devre Dışı', color: state.enable_recuperator ? '#16a34a' : '#64748b' },
          { label: 'Geri Kazanılan Isı (Q_recup):', val: `${(data.q_recup || 0).toFixed(0)} kW`, color: '#0f766e' },
          { label: 'Türbin Egzoz (Sıcak Taraf):', val: `${uT(data.t_cp_exh, 1)} ➔ ${uT(data.t_cp_recup_exh, 1)}`, color: '#ea580c' },
          { label: 'Besleme Sıvısı (Soğuk Taraf):', val: `${uT(data.t_cp_pump_out, 1)} ➔ ${uT(data.t_cp_liq_in, 1)}`, color: '#0284c7' },
          { label: 'Etkinlik (ε_recup):', val: `%${Math.round((state.recup_eff ?? 0.61) * 100)}`, color: '#0f3a5d' }
        ];
      } else if (eq === 'pump') {
        const p_tank_pa = (state.P_oil_tank_bar || 2.0) * 1e5;
        const p_sat_oil_pa = oilVaporPressurePa(data.oil.cold.t);
        const h_f_oil = calcPipeDarcy(state.pipes.return_line.di_mm, 15.0, state.m_oil, data.oil.cold.rho, data.oil.cold.mu).dp_pa / (data.oil.cold.rho * 9.81);
        const npsh_a_oil = Math.max(0.0, ((p_tank_pa - p_sat_oil_pa) / (data.oil.cold.rho * 9.81)) + 1.5 - h_f_oil);
        const mOilDes = Math.max(32.0, state.m_oil || 32.0);
        const npsh_r_oil = 1.8 + 1.2 * Math.pow(state.m_oil / mOilDes, 2);
        const npsh_margin_oil = npsh_a_oil - npsh_r_oil;
        title = `🔄 Yağ Sirkülasyon Pompası (${escHtml(state.oil_fluid_sel)})`;
        badge = `${data.w_pump_kw.toFixed(1)} kW`;
        rows = [
          { label: 'Elektrik / Mil Gücü (W_el / BHP):', val: `${data.w_pump_kw.toFixed(1)} / ${(data.w_pump_shaft_kw || 0).toFixed(1)} kW`, color: '#ea580c' },
          { label: 'Pompa Girişindeki Yağ:', val: `${uT(data.oil.cold.t, 1)}, ρ=${data.oil.cold.rho.toFixed(0)} kg/m³, μ=${(data.oil.cold.mu * 1000).toFixed(2)} mPa·s`, color: '#0f3a5d' },
          { label: 'Toplam Karşı Basınç (ΔP_toplam):', val: `${uP(data.dp_bar, 3)}`, color: '#0f172a' },
          { label: `Yağ NPSH Payı (Tank ${uP(state.P_oil_tank_bar || 2.0, 1)}):`, val: `${npsh_margin_oil.toFixed(2)} m (${npsh_a_oil.toFixed(1)}/${npsh_r_oil.toFixed(1)} m) ${npsh_margin_oil >= 0.5 ? '✅' : '⚠️ KAVİTASYON'}`, color: npsh_margin_oil >= 0.5 ? '#16a34a' : '#dc2626' },
          { label: 'Statik Kot Farkı (kapalı devre, toplama girmez):', val: `${uP(data.dp_static_bar, 3)} (${(state.static_elevation_m ?? 8.0).toFixed(1)} m)`, color: '#475569' }
        ];
        if (state.pump_motor_kw > 0) {
          const load = data.w_pump_kw / state.pump_motor_kw;
          rows.push({ label: 'Motor Yükü:', val: `%${(load * 100).toFixed(0)} (${state.pump_motor_kw.toFixed(1)} kW motor) ${load > 1 ? '⚠️ Motor yetersiz' : ''}`, color: load > 1 ? '#dc2626' : '#16a34a' });
        }
        extra = oilSectionTable(data) + coldStartTable(data);
      }

      hud.innerHTML = `
        <div style="background:#f8fafc; border:1px solid #cbd5e1; border-radius:8px; padding:10px; margin-top:10px; box-shadow:0 1px 3px rgba(0,0,0,0.04);">
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px; border-bottom:1px solid #e2e8f0; padding-bottom:5px;">
            <span style="font-size:12px; font-weight:700; color:#0f3a5d;">${title}</span>
            <span style="font-size:11px; font-weight:800; background:#e0f2fe; color:#0369a1; padding:2px 6px; border-radius:4px;">${badge}</span>
          </div>
          <div style="display:flex; flex-direction:column; gap:4px;">
            ${rows.map(r => `
              <div style="display:flex; justify-content:space-between; font-size:11.5px;">
                <span style="color:#64748b; font-weight:500;">${r.label}</span>
                <b style="color:${r.color};">${r.val}</b>
              </div>
            `).join('')}
          </div>
          ${extra}
        </div>
      `;
    }

    // Every section of the oil loop in flow order: the oil at its own temperature, its pressure loss, its share of the pump power
    function oilSections(d) {
      const kwPerBar = state.m_oil / d.oil.cold.rho * 1e5 / ((state.pump_eff || 0.75) * (state.eta_motor || 0.92)) / 1000.0;
      const bypActive = state.bypass_ratio > 0.01;
      const hxBranchDp = d.res_supply.dp_bar + d.dp_sh_bar + d.dp_ph_bar;
      const bypBranchDp = bypActive ? d.res_byp.dp_bar : 0.0;
      const bypControls = bypActive && bypBranchDp > hxBranchDp;
      return [
        ...(d.dp_fit_bar > 0 ? [['Vana, dirsek, filtre', d.oil.bin, null, d.dp_fit_bar, true]] : []),
        ['Kazan giriş hattı', d.oil.bin, d.res_bin.v, d.res_bin.dp_bar, true],
        ['Kazanlar', d.oil.boiler, null, d.max_dp, true],
        ['Kazan çıkış hattı', d.oil.supply, d.res_supply.v, d.res_supply.dp_bar, !bypControls],
        ['Kızdırıcı', d.oil.sh, null, d.dp_sh_bar, !bypControls],
        ['Evaporatör, ön ısıtıcı', d.oil.ph, null, d.dp_ph_bar, !bypControls],
        ...(bypActive ? [['By-pass hattı (paralel)', d.oil.hot, d.res_byp.v, bypBranchDp, bypControls]] : []),
        ['Dönüş hattı', d.oil.cold, d.res_ret.v, d.res_ret.dp_bar, true]
      ].map(([name, oil, v, dp_bar, counted]) => ({ name: counted ? name : `${name} (paralel, küçük dal)`, T_C: oil.t, rho: oil.rho, mu: oil.mu, cp: oil.cp, v, dp_bar, W_kW: dp_bar * kwPerBar, counted }));
    }

    function oilSectionTable(d) {
      const rows = oilSections(d);
      const total = k => rows.filter(x => x.counted).reduce((a, x) => a + x[k], 0.0);
      return `
        <table class="oil-table">
          <caption>Hat hat yağ özellikleri, basınç kaybı ve pompa gücündeki payı</caption>
          <thead><tr><th scope="col">Bölüm</th><th scope="col">${uName('°C')}</th><th scope="col">kg/m³</th><th scope="col">mPa·s</th><th scope="col">m/s</th><th scope="col">${uName('bar')}</th><th scope="col">kW</th></tr></thead>
          <tbody>${rows.map(x => `<tr><th scope="row">${x.name}</th><td>${uNum(x.T_C, 0, '°C')}</td><td>${x.rho.toFixed(0)}</td><td>${(x.mu * 1000).toFixed(2)}</td><td>${x.v === null ? '-' : x.v.toFixed(2)}</td><td>${uNum(x.dp_bar, 3, 'bar')}</td><td>${x.W_kW.toFixed(2)}</td></tr>`).join('')}</tbody>
          <tfoot><tr><th scope="row">Toplam</th><td colspan="4"></td><td>${uNum(total('dp_bar'), 3, 'bar')}</td><td>${total('W_kW').toFixed(2)}</td></tr></tfoot>
        </table>
        <p class="oil-note">${d.dp_fit_bar > 0 ? '' : 'Vana, dirsek ve filtre kayıpları dahil değil, aşağıdaki alandan girilebilir. '}Şemadaki yağ basınçları pompa girişinde ${uP(state.P_oil_tank_bar || 2.0, 1)} kabulüyle hesaplanır.</p>`;
    }

    function coldStartTable(d) {
      if (!OIL_TABLES[state.oil_fluid_sel]) return '<p class="oil-note">Soğuk çalıştırma kontrolü için sıcaklık tablosu olan bir yağ seçin.</p>';
      const rows = coldStart(state, d);
      const growth = (oilProps(20.0).rho / oilProps(d.t_oil_sup).rho - 1.0) * 100.0;
      const status = x => x.overload ? '⚠️ Motor yetmez' : x.thick ? '⚠️ Çok koyu' : x.re < 4000 ? '⚠️ Akış yavaş ısınır' : '✅ Uygun';
      return `
        <table class="oil-table">
          <caption>Soğuk çalıştırma: aynı debi (${uM(state.m_oil, 0)}) soğuk yağla basılırsa</caption>
          <thead><tr><th scope="col">Yağ ${uName('°C')}</th><th scope="col">cSt</th><th scope="col">${uName('bar')}</th><th scope="col">Pompa kW</th><th scope="col">Durum</th></tr></thead>
          <tbody>${rows.map(x => `<tr><th scope="row">${uNum(x.t, 0, '°C')}</th><td>${x.cSt.toFixed(x.cSt < 10 ? 1 : 0)}</td><td>${uNum(x.dp_bar, 2, 'bar')}</td><td>${x.W_kW.toFixed(1)}</td><td>${status(x)}</td></tr>`).join('')}</tbody>
        </table>
        <p class="oil-note">Çok koyu: 300 cSt üstü, santrifüj pompa için genel üst sınır. Akış yavaş ısınır: ana hatta akış laminer veya geçiş bölgesinde, kazan borusunda yağ yerel olarak aşırı ısınabilir. ${state.pump_motor_kw > 0 ? '' : 'Motor kontrolü için motor gücünü aşağıdan girin. '}Yağ ${uT(20, 0)} ile ${uT(d.t_oil_sup, 0)} arasında hacimce %${growth.toFixed(0)} genleşir; genleşme tankı bunu almalı. Kazan ve eşanjör kayıpları 25 mm boru kabulüyle ölçeklenir; HI 9.6.7 viskozite verim düşümü ve motor verimi dahildir.</p>`;
    }

    // Equipment Inspector selection & rendering
    function makeParamControl(key, label, min, max, step, val, unit, isPct = false) {
      inputInfo[key] = { label: label.replace(/<[^>]*>/g, '').replace(/:$/, ''), unit, isPct };
      const displayVal = isPct ? Math.round(val * 100.0) : UNIT_KIND[unit] ? +toShown(val, unit).toPrecision(5) : val;
      const minVal = isPct ? Math.round(min * 100.0) : toShown(min, unit);
      const maxVal = isPct ? Math.round(max * 100.0) : toShown(max, unit);
      const stepVal = isPct ? Math.round(step * 100.0) : step * unitInfo(unit).k;

      return `
        <div class="param-group">
          <div class="param-title">
            <span>${label}</span>
          </div>
          <div class="param-controls-row">
            <input type="range" class="param-slider" id="rng_${key}" data-pct="${isPct}" min="${minVal}" max="${maxVal}" step="${stepVal}" value="${displayVal}"
              oninput="onParamInput('${key}', this.value, 'slider', ${isPct})">
            <div class="param-num-wrap">
              <input type="number" class="param-num-input" id="num_${key}" data-pct="${isPct}" min="${minVal}" max="${maxVal}" step="any" value="${displayVal}"
                oninput="onParamInput('${key}', this.value, 'num', ${isPct})">
              <span class="param-unit-badge">${uName(unit)}</span>
            </div>
          </div>
        </div>
      `;
    }

    // The shares add up to the whole oil flow: what one boiler takes, the others give in proportion
    function setBoilerSplit(bIdx, split) {
      const others = state.boilers.slice(0, state.n_boilers).filter((_, i) => i !== bIdx);
      const sum = others.reduce((a, b) => a + b.split, 0.0);
      others.forEach(b => { b.split = (1.0 - split) * (sum > 0 ? b.split / sum : 1.0 / others.length); });
      state.boilers[bIdx].split = split;
    }

    function onParamInput(key, val, source, isPct = false) {
      const typed = parseFloat(val);
      if (isNaN(typed)) return;

      // Check if updating an array boiler property (e.g. b1_T_flue_in, b1_split, b1_m_oil)
      const bMatch = key.match(/^b([1-5])_(.+)$/);
      // The field is in the chosen unit, the calculation always in °C, bar and kg/s
      const numVal = fromShown(typed, bMatch && bMatch[2] === 'm_oil' ? 'kg/s' : (inputInfo[key] || {}).unit);
      if (bMatch) {
        const bIdx = parseInt(bMatch[1]) - 1;
        const prop = bMatch[2];
        if (prop === 'split') {
          const newSplit = (state.n_boilers === 1) ? 1.0 : Math.max(0.0, Math.min(1.0, isPct ? numVal / 100.0 : numVal));
          setBoilerSplit(bIdx, newSplit);
          const flowEl = document.getElementById(`num_b${bIdx + 1}_m_oil`);
          if (flowEl) flowEl.value = uNum(newSplit * state.m_oil, 1, 'kg/s');
        } else if (prop === 'm_oil') {
          // Direct flow in kg/s: compute split
          const newFlow = Math.max(0.0, numVal);
          const newSplit = (state.n_boilers === 1) ? 1.0 : (state.m_oil > 0 ? Math.min(1.0, newFlow / state.m_oil) : 0.0);
          setBoilerSplit(bIdx, newSplit);
          const numSplit = document.getElementById(`num_b${bIdx + 1}_split`);
          if (numSplit) numSplit.value = Math.round(newSplit * 100);
          const rngSplit = document.getElementById(`rng_b${bIdx + 1}_split`);
          if (rngSplit) rngSplit.value = Math.round(newSplit * 100);
        } else {
          if (isPct) {
            state.boilers[bIdx][prop] = numVal / 100.0;
          } else {
            state.boilers[bIdx][prop] = numVal;
          }
          if (prop === 'T_flue_in' && (!state.flue_gas_is_manual || state.flue_cp_auto)) {
            updateFlueGasPropertiesFromMix();
            const cpEl = document.getElementById('num_flue_gas_cp');
            if (cpEl) cpEl.value = Math.round(state.flue_gas_cp);
            const rngCp = document.getElementById('rng_flue_gas_cp');
            if (rngCp) rngCp.value = Math.round(state.flue_gas_cp);

            const rhoEl = document.getElementById('num_flue_gas_rho');
            if (rhoEl) rhoEl.value = state.flue_gas_rho.toFixed(2);
            const rngRho = document.getElementById('rng_flue_gas_rho');
            if (rngRho) rngRho.value = state.flue_gas_rho.toFixed(2);

            const muEl = document.getElementById('num_flue_gas_mu');
            if (muEl) muEl.value = state.flue_gas_mu.toFixed(6);
            const rngMu = document.getElementById('rng_flue_gas_mu');
            if (rngMu) rngMu.value = state.flue_gas_mu.toFixed(6);
          }
        }
      } else {
        // Check if pipe property e.g. pipe_supply_di_mm
        const pMatch = key.match(/^pipe_([a-z_]+)_(di_mm|length_m|roughness_mm)$/);
        if (pMatch && state.pipes) {
          let pKey = pMatch[1];
          if (pKey === 'return') pKey = 'return_line';
          const pProp = pMatch[2];
          if (state.pipes[pKey]) {
            state.pipes[pKey][pProp] = numVal;
            if (pKey === 'supply' && pProp === 'di_mm') state.pipe_di_mm = numVal;
            if (pKey === 'supply' && pProp === 'length_m') state.pipe_length_m = numVal;
          }
        } else {
          if (isPct) {
            state[key] = numVal / 100.0;
          } else {
            state[key] = numVal;
          }
          if (/^oil_(rho|cp|mu|k)$/.test(key) && !state.oil_manual.includes(key)) state.oil_manual = [...state.oil_manual, key];
          if (key === 'flue_gas_cp' || key === 'flue_gas_rho' || key === 'flue_gas_mu') {
            state.flue_cp_auto = key !== 'flue_gas_cp' && !state.flue_typed && (state.flue_cp_auto || !state.flue_gas_is_manual);
            state.flue_gas_is_manual = true;
            const badge = document.getElementById('flue_gas_status_badge');
            if (badge) badge.innerHTML = '<span class="badge-manual">📝 Manuel Giriş</span>';
          }
        }
      }

      if (source === 'slider') {
        const numInput = document.getElementById('num_' + key);
        if (numInput) numInput.value = UNIT_KIND[(inputInfo[key] || {}).unit] ? +typed.toPrecision(5) : typed;
      } else if (source === 'num') {
        const slider = document.getElementById('rng_' + key);
        if (slider) slider.value = typed;
      }

      recalculate();
    }

    function selectEquipment(rawEq) {
      const eq = normalizeEquipmentId(rawEq);
      if (eq !== state.selected_eq) document.querySelector('.inspector-box').scrollTop = 0;
      state.selected_eq = eq;
      if (typeof window.sync3DSelectedEquipment === "function") {
        try { window.sync3DSelectedEquipment(eq); } catch (e) {}
      }
      document.querySelectorAll('.equipment-node').forEach(el => el.classList.remove('active'));
      document.querySelectorAll('.pipe-clickable').forEach(el => el.classList.remove('active'));

      const eqMap = {
        boiler: 'boiler_1',
        boiler_1: 'boiler_1',
        boiler_2: 'boiler_2',
        boiler_3: 'boiler_3',
        boiler_4: 'boiler_4',
        boiler_5: 'boiler_5',
        valve: 'valve',
        superheater: 'sh',
        preheater: 'ph',
        pump: 'pump',
        turbine: 'turbine',
        condenser: 'condenser',
        cp_pump: 'cp_pump',
        recuperator: 'recuperator'
      };
      const activeEl = document.getElementById('node_' + (eqMap[eq] || eq));
      if (activeEl) activeEl.classList.add('active');

      // Highlight active clicked pipe
      if (eq === 'pipe_supply') {
        document.querySelectorAll('.pipe-sup').forEach(el => el.classList.add('active'));
      } else if (eq === 'pipe_boiler_inlet') {
        document.querySelectorAll('.pipe-bin').forEach(el => el.classList.add('active'));
      } else if (eq === 'pipe_bypass') {
        document.querySelectorAll('.pipe-byp').forEach(el => el.classList.add('active'));
      } else if (eq === 'pipe_return') {
        document.querySelectorAll('.pipe-ret').forEach(el => el.classList.add('active'));
      } else if (eq === 'pipe_oil_mid') {
        document.querySelectorAll('.pipe-mid').forEach(el => el.classList.add('active'));
      }

      const title = document.getElementById('insp_title');
      const desc = document.getElementById('insp_desc');
      const c = document.getElementById('insp_controls');

      // Check if a boiler was selected (boiler_1 .. boiler_5)
      const bMatch = eq.match(/^boiler_?([1-5])?$/);
      if (bMatch || eq === 'boiler') {
        const bNum = bMatch && bMatch[1] ? parseInt(bMatch[1]) : 1;
        const bIdx = bNum - 1;
        const b = state.boilers[bIdx];

        title.innerHTML = `🔥 Atık Isı Baca Kazanı ${bNum} (WHRU-${bNum})`;
        desc.innerText = `${bNum}. Hat Baca Kazanı mimarisi, çözücü yöntemi ve akışkan parametreleri.`;

        const curFlow = ((b.split || 0) * state.m_oil);
        const sumFlow = state.boilers.slice(0, state.n_boilers).reduce((acc, curr) => acc + (curr.split || 0) * state.m_oil, 0);
        const isUnbalanced = Math.abs(sumFlow - state.m_oil) > 0.05;

        const flueMixTotal = Object.values(state.flue_gas_mix || {}).reduce((a, b) => a + (parseFloat(b) || 0), 0);
        const isNormOk = Math.abs(flueMixTotal - 100.0) < 0.2;

        const boilerBasicHtml = `
          <div class="insp-section-header hot">🔥 Temel Kazan Parametreleri</div>
          ${makeParamControl(`b${bNum}_T_flue_in`, `Baca Gazı ${bNum} Giriş Sıcaklığı`, 350, 550, 5, b.T_flue_in, '°C')}
          ${makeParamControl(`b${bNum}_m_flue`, `Baca Gazı ${bNum} Debisi`, 5, 45, 0.5, b.m_flue, 'kg/s')}
          ${makeParamControl(`b${bNum}_UA`, `Kazan ${bNum} Isı Transfer Katsayısı (UA)`, 0.01, 80, 1, b.UA, 'kW/K')}
          ${makeParamControl(`b${bNum}_split`, `Kızgın Yağ Debisi Payı (% WHRU-${bNum})`, 0, 1, 0.05, b.split, '%', true)}
          <div class="param-group">
            <div class="param-title"><span>WHRU-${bNum} Yağ Kütlesel Debisi</span></div>
            <div class="param-controls-row">
              <input type="number" class="param-num-input" id="num_b${bNum}_m_oil" min="0" max="${toShown(state.m_oil, 'kg/s')}" step="any" value="${uNum(curFlow, 1, 'kg/s')}"
                oninput="onParamInput('b${bNum}_m_oil', this.value, 'direct_flow')" style="flex:1;">
              <span class="param-unit-badge">${uName('kg/s')}</span>
            </div>
          </div>
          ${isUnbalanced ? `
            <div class="balance-warning-box">
              ⚠️ <b>Hidrolik Debi Uyuşmazlığı:</b><br>
              WHRU Kazanları Toplamı: <b>${uM(sumFlow, 1)}</b> ≠ Pompa: <b>${uM(state.m_oil, 1)}</b> (Fark: ${uM(sumFlow - state.m_oil, 1)})
              <button class="btn-balance-action" onclick="autoBalanceBoilerFlows()">⚖️ Otomatik Dengele (%${(100/state.n_boilers).toFixed(0)} Eşit Paylaştır)</button>
            </div>
          ` : ''}
        `;

        const boilerAdvHtml = `
          <div class="insp-section-header oil">⚙️ WHRU Mimarisi & Çözücü Ayarları</div>
          <div class="param-group">
            <div class="param-title"><span>Eşanjör Tipi (WHRU Mimarisi)</span></div>
            <select class="param-select" onchange="setWhruExchType(this.value)">
              ${optionTags(Object.keys(EXCH_FLOWS), state.whru_exch_type)}
            </select>
          </div>
          <div class="param-group">
            <div class="param-title"><span>Ana Çözücü Algoritması</span></div>
            <select class="param-select" onchange="setWhruSolverMethod(this.value)">
              <option value="Kendi Algoritmamız (Epsilon-NTU)" ${state.whru_solver_method === 'Kendi Algoritmamız (Epsilon-NTU)' ? 'selected' : ''}>Kendi Algoritmamız (Epsilon-NTU)</option>
              <option value="Kendi Algoritmamız (LMTD)" ${state.whru_solver_method === 'Kendi Algoritmamız (LMTD)' ? 'selected' : ''}>Kendi Algoritmamız (LMTD)</option>
              <option value="HT Kütüphanesi (Epsilon-NTU)" ${state.whru_solver_method === 'HT Kütüphanesi (Epsilon-NTU)' ? 'selected' : ''}>HT Kütüphanesi (Epsilon-NTU)</option>
              <option value="HT Kütüphanesi (LMTD)" ${state.whru_solver_method === 'HT Kütüphanesi (LMTD)' ? 'selected' : ''}>HT Kütüphanesi (LMTD)</option>
            </select>
          </div>
          <div class="param-group">
            <div class="param-title"><span>Akış Konfigürasyonu</span></div>
            <select class="param-select" onchange="setWhruFlowType(this.value)">
              ${optionTags(EXCH_FLOWS[state.whru_exch_type] || Object.values(FLOW_LABELS), state.whru_flow_type)}
            </select>
          </div>
          <div class="param-group">
            <div class="param-title"><span>Hesaplama Amacı</span></div>
            <select class="param-select" onchange="setWhruCalcPurpose(this.value)">
              ${optionTags(PURPOSE_OPTIONS, state.whru_calc_purpose)}
            </select>
          </div>
          ${state.whru_calc_purpose === PURPOSE_OPTIONS[1] ? `
            ${makeParamControl('whru_T_hot_out_opt', 'Hedef Baca Gazı Çıkış (T_hot,out)', 100, 350, 5, state.whru_T_hot_out_opt, '°C')}
            ${makeParamControl('whru_T_cold_out_opt', 'Hedef Yağ Çıkış Sıcaklığı (T_cold,out)', 150, 330, 5, state.whru_T_cold_out_opt, '°C')}
          ` : ''}
          <div class="param-group">
            <div class="param-title"><span>U Katsayısı Yöntemi</span></div>
            <select class="param-select" onchange="setWhruUMode(this.value)">
              <option value="Basit Mod (Manuel U Değeri)" ${state.whru_u_mode === 'Basit Mod (Manuel U Değeri)' ? 'selected' : ''}>Basit Mod (Manuel U Değeri)</option>
              <option value="Geometrik Mod (Malzeme ve Çap ile Hesapla)" ${state.whru_u_mode === 'Geometrik Mod (Malzeme ve Çap ile Hesapla)' ? 'selected' : ''}>Geometrik Mod (Malzeme ve Çap ile Hesapla)</option>
            </select>
          </div>

          <div class="flue-gas-box">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px;">
              <span style="font-weight:700; font-size:11.5px; color:#991b1b;">🔧 Egzoz Gazı Kompozisyonu</span>
              <span id="flue_gas_status_badge">${state.flue_gas_is_manual ? '<span class="badge-manual">📝 Manuel Giriş</span>' : '<span class="badge-auto">⚡ Otomatik Hesap</span>'}</span>
            </div>

            <div style="font-size:10px; color:#64748b; margin-bottom:4px;">Hazır Şablonlar:</div>
            <div class="flue-gas-preset-row">
              <button type="button" class="btn-preset ${state.flue_gas_preset === 'Doğal Gaz' ? 'active' : ''}" onclick="applyFlueGasPreset('Doğal Gaz', ${bNum})">🔥 Doğal Gaz</button>
              <button type="button" class="btn-preset ${state.flue_gas_preset === 'Kömür' ? 'active' : ''}" onclick="applyFlueGasPreset('Kömür', ${bNum})">⛏️ Kömür</button>
              <button type="button" class="btn-preset ${state.flue_gas_preset === 'Biyogaz' ? 'active' : ''}" onclick="applyFlueGasPreset('Biyogaz', ${bNum})">🌱 Biyogaz</button>
              <button type="button" class="btn-preset ${state.flue_gas_preset === 'Özel (Custom)' ? 'active' : ''}" onclick="applyFlueGasPreset('Özel (Custom)', ${bNum})">⚙️ Özel</button>
            </div>

            <div style="font-size:10px; color:#64748b; margin:6px 0 2px 0;">Kompozisyon Bazı:</div>
            <div class="basis-toggle-row">
              <button type="button" class="btn-basis ${state.flue_gas_basis === 'mole' ? 'active' : ''}" onclick="setFlueGasBasis('mole', ${bNum})">Molar Yüzde (%)</button>
              <button type="button" class="btn-basis ${state.flue_gas_basis === 'mass' ? 'active' : ''}" onclick="setFlueGasBasis('mass', ${bNum})">Kütlesel Yüzde (%)</button>
            </div>

            <div class="flue-comp-grid">
              <div class="flue-comp-cell">
                <span class="flue-comp-label">N₂ (Azot)</span>
                <input type="number" class="flue-comp-input" step="0.5" min="0" max="100" value="${(state.flue_gas_mix.Nitrogen || 0).toFixed(1)}" oninput="onFlueGasCompChange('Nitrogen', this.value, ${bNum})">
              </div>
              <div class="flue-comp-cell">
                <span class="flue-comp-label">O₂ (Oksijen)</span>
                <input type="number" class="flue-comp-input" step="0.5" min="0" max="100" value="${(state.flue_gas_mix.Oxygen || 0).toFixed(1)}" oninput="onFlueGasCompChange('Oxygen', this.value, ${bNum})">
              </div>
              <div class="flue-comp-cell">
                <span class="flue-comp-label">CO₂ (Karbondioksit)</span>
                <input type="number" class="flue-comp-input" step="0.5" min="0" max="100" value="${(state.flue_gas_mix.CarbonDioxide || 0).toFixed(1)}" oninput="onFlueGasCompChange('CarbonDioxide', this.value, ${bNum})">
              </div>
              <div class="flue-comp-cell">
                <span class="flue-comp-label">H₂O (Su Buharı)</span>
                <input type="number" class="flue-comp-input" step="0.5" min="0" max="100" value="${(state.flue_gas_mix.Water || 0).toFixed(1)}" oninput="onFlueGasCompChange('Water', this.value, ${bNum})">
              </div>
              <div class="flue-comp-cell">
                <span class="flue-comp-label">SO₂ (Kükürtdioksit)</span>
                <input type="number" class="flue-comp-input" step="0.1" min="0" max="100" value="${(state.flue_gas_mix.SulfurDioxide || 0).toFixed(1)}" oninput="onFlueGasCompChange('SulfurDioxide', this.value, ${bNum})">
              </div>
              <div class="flue-comp-cell">
                <span class="flue-comp-label">Ar (Argon)</span>
                <input type="number" class="flue-comp-input" step="0.1" min="0" max="100" value="${(state.flue_gas_mix.Argon || 0).toFixed(1)}" oninput="onFlueGasCompChange('Argon', this.value, ${bNum})">
              </div>
            </div>

            <div style="display:flex; justify-content:space-between; align-items:center; font-size:10.5px; padding:3px 2px; color:#475569;">
              <span>Toplam: <b>%${flueMixTotal.toFixed(1)}</b></span>
              <span>${isNormOk ? '<span style="color:#16a34a; font-weight:700;">✅ Dengeli</span>' : '<span style="color:#dc2626; font-weight:700;">⚠️ Normalize Edilecek</span>'}</span>
            </div>
            ${state.flue_gas_is_manual ? `
              <button type="button" class="btn-balance-action" style="background:#0284c7; margin-top:6px;" onclick="resetFlueGasToAuto(${bNum})">🔄 Kompozisyondan Yeniden Hesapla</button>
            ` : ''}
          </div>

          <div style="font-size:11px; font-weight:700; color:#334155; margin:10px 0 4px 0;">
            Termofiziksel Özellikler (Kompozisyondan veya Manuel):
          </div>
          ${makeParamControl('flue_gas_cp', 'Baca Gazı Özgül Isısı (Cp,hot)', 900, 1400, 10, state.flue_gas_cp, 'J/kgK')}
          ${makeParamControl('flue_gas_rho', 'Baca Gazı Yoğunluğu (ρ_hot)', 0.30, 1.20, 0.02, state.flue_gas_rho, 'kg/m³')}
          ${makeParamControl('flue_gas_mu', 'Baca Gazı Viskozitesi (μ_hot)', 0.000015, 0.000055, 0.000001, state.flue_gas_mu, 'Pa.s')}

          <div class="insp-section-header cold">🔵 Kızgın Yağ Canlı Özellikleri</div>
          <p class="oil-note" id="oil_live_note" style="margin-bottom:6px;">${oilLiveNote()}</p>
          ${oilField('cp', 'Kızgın Yağ Özgül Isı (Cp,oil)', 1500, 3000, 10, 'J/kgK')}
          ${oilField('rho', 'Kızgın Yağ Yoğunluğu (ρ_oil)', 700, 1100, 5, 'kg/m³')}
        `;

        let actionsHtml = `
          <div style="margin-top:8px; display:flex; gap:6px;">
            <button class="btn-whru-action btn-whru-add" style="flex:1; justify-content:center; padding:7px;" onclick="changeBoilerCount(1)">
              ➕ Yeni WHRU Kazanı Ekle (${state.n_boilers}/5)
            </button>
            ${state.n_boilers > 1 ? `
            <button class="btn-whru-action btn-whru-del" style="flex:1; justify-content:center; padding:7px;" onclick="changeBoilerCount(-1)">
              ➖ 1 Kazan Eksilt
            </button>` : ''}
          </div>
        `;
        c.innerHTML = boilerBasicHtml + actionsHtml + makeAdvancedSection('boiler', 'Gelişmiş Ayarlar (Çözücü, Egzoz Kompozisyonu &amp; Özellikler)', boilerAdvHtml);
      } else if (eq.startsWith('pipe_')) {
        let pKey = eq.replace('pipe_', '');
        if (pKey === 'return') pKey = 'return_line';
        const isMid = pKey === 'oil_mid';
        if (!isMid && (!state.pipes || !state.pipes[pKey])) pKey = 'supply';

        const pData = state.pipes[pKey];
        title.innerHTML = isMid ? '🔄 Kızdırıcı ile Evaporatör Arası Yağ Hattı' : `🔄 ${escHtml(pData.name)}`;
        desc.innerText = isMid ? 'Bu kısa hattın boru kaybı ayrı hesaplanmaz, eşanjör kaybının içindedir.'
          : 'Darcy-Weisbach ve Swamee-Jain formülleriyle hat sürtünmesi ve basınç kaybı hesabı.';

        let tabsHtml = `
          <div class="pipe-tab-group">
            <button class="pipe-tab-btn ${pKey === 'supply' ? 'active' : ''}" onclick="selectEquipment('pipe_supply')">🔥 Sıcak Besleme</button>
            <button class="pipe-tab-btn ${pKey === 'boiler_inlet' ? 'active' : ''}" onclick="selectEquipment('pipe_boiler_inlet')">📥 Kazan Giriş</button>
            <button class="pipe-tab-btn ${pKey === 'bypass' ? 'active' : ''}" onclick="selectEquipment('pipe_bypass')">🔀 By-Pass</button>
            <button class="pipe-tab-btn ${pKey === 'return_line' ? 'active' : ''}" onclick="selectEquipment('pipe_return')">📤 Soğuk Dönüş</button>
            <button class="pipe-tab-btn ${isMid ? 'active' : ''}" onclick="selectEquipment('pipe_oil_mid')">♨️ Eşanjör Arası</button>
          </div>
          <div id="oil_line_live">${oilLineTable(eq)}</div>
        `;

        const dnOptions = [
          { val: 'DN80', label: 'DN80 (Di=82.5 mm)' },
          { val: 'DN100', label: 'DN100 (Di=102.3 mm)' },
          { val: 'DN125', label: 'DN125 (Di=127.0 mm)' },
          { val: 'DN150', label: 'DN150 (Di=154.0 mm)' },
          { val: 'DN200', label: 'DN200 (Di=204.9 mm)' },
          { val: 'DN250', label: 'DN250 (Di=254.5 mm)' },
          { val: 'DN300', label: 'DN300 (Di=303.2 mm)' },
          { val: 'Custom', label: 'Özel / Manuel' }
        ];

        let selectDnHtml = isMid ? '' : `
          <div class="param-group">
            <div class="param-title"><span>Boru Nominal Çapı (DN)</span></div>
            <select class="param-select" onchange="onPipeDnSelect('${pKey}', this.value)">
              ${dnOptions.map(opt => `<option value="${opt.val}" ${pData.dn === opt.val ? 'selected' : ''}>${opt.label}</option>`).join('')}
            </select>
          </div>
        `;

        const pipeAdvHtml =
          makeParamControl(`pipe_${pKey}_di_mm`, 'Boru İç Çapı (Di)', 40, 350, 1, pData.di_mm, 'mm') +
          makeParamControl(`pipe_${pKey}_roughness_mm`, 'Boru Yüzey Pürüzlülüğü (ε)', 0.01, 0.20, 0.005, pData.roughness_mm, 'mm') +
          `<p style="font-size:11px; color:#475569; line-height:1.4; margin-top:8px; background:#f8fafc; padding:8px; border-radius:6px; border-left:3px solid #0f3a5d;">
            ⚡ <b>Hidrolik Dağılım:</b> Bu borunun basınç kaybı toplam pompa karşı basıncına (ΔP_toplam = ΣΔP_hat + ΔP_kazan + ΔP_eşanjör + ΔP_statik) eklenir.
          </p>`;

        let controlsHtml = isMid ? tabsHtml : tabsHtml + selectDnHtml +
          makeParamControl(`pipe_${pKey}_length_m`, 'Eşdeğer Hat Uzunluğu (Leq)', 2, 250, 1, pData.length_m, 'm') +
          makeAdvancedSection('pipe', 'Gelişmiş Ayarlar (İç Çap &amp; Pürüzlülük)', pipeAdvHtml, pData.dn === 'Custom');

        c.innerHTML = controlsHtml;
      } else if (eq === 'valve') {
        title.innerHTML = '🔀 Oransal By-Pass Vanası & Hattı';
        desc.innerText = 'Kızgın yağı eşanjörlere sokmadan doğrudan dönüşe yönlendirir.';
        c.innerHTML =
          makeParamControl('bypass_ratio', 'By-Pass Açıklık Oranı', 0, 1, 0.02, state.bypass_ratio, '%', true) +
          `<p style="font-size:11.5px; color:#64748b; line-height:1.4; margin-top:6px;">
            ℹ️ <b>By-Pass Fonksiyonu:</b> %100 açıldığında tüm kızgın yağ döngüsü aşırı kızdırıcı ve evaporatörü atlayarak doğrudan pompaya döner; ORC türbini devre dışı kalır.
          </p>`;
      } else if (eq === 'superheater') {
        title.innerHTML = '♨️ Siklopentan Aşırı Kızdırıcı (SH)';
        desc.innerText = 'Kızgın Yağ & Siklopentan S&T Eşanjörü (Therminol 66 / ORC).';
        const isManual = state.is_manual_t_sh_in;
        let modeHtml = `
          <div class="insp-section-header oil">🔥 SH Giriş Sıcaklığı Belirleme Yöntemi</div>
          <div style="display:flex; gap:6px; margin-bottom:10px;">
            <button class="btn-mode-toggle ${!isManual ? 'active' : ''}" style="flex:1; padding:6px; font-size:11.5px; font-weight:700; border-radius:5px; cursor:pointer;" onclick="setShInletMode(false)">
              🔗 Otomatik (Kazan)
            </button>
            <button class="btn-mode-toggle ${isManual ? 'active' : ''}" style="flex:1; padding:6px; font-size:11.5px; font-weight:700; border-radius:5px; cursor:pointer;" onclick="setShInletMode(true)">
              ✏️ Manuel Giriş
            </button>
          </div>
        `;
        let tempControls = '';
        if (isManual) {
          const currentVal = (state.T_oil_sh_in !== null) ? state.T_oil_sh_in : 288.0;
          tempControls = makeParamControl('T_oil_sh_in', 'SH Kızgın Yağ Giriş Sıcaklığı', 180, 340, 1, currentVal, '°C');
        } else {
          tempControls = makeParamControl('delta_T_pipe_loss', 'Boru Hattı Isı Kaybı (ΔT)', 0, 40, 0.5, state.delta_T_pipe_loss || 0, 'Δ°C');
        }
        const shAdvBody = `
              <div class="insp-section-header hot">⚙️ TEMA Tasarım & Isı Yüzeyi</div>
              <div class="param-group">
                <div class="param-title"><span>TEMA Eşanjör Tipi</span></div>
                <select class="param-select" onchange="setShTemaType(this.value)">
                  <option value="BEM" ${state.sh_tema_type === 'BEM' ? 'selected' : ''}>BEM (Sabit Boru Aynası - Tek Geçişli Gövde)</option>
                  <option value="BEU" ${state.sh_tema_type === 'BEU' ? 'selected' : ''}>BEU (U-Borulu Demet - Termal Genleşmeye Dayanıklı)</option>
                  <option value="AKT" ${state.sh_tema_type === 'AKT' ? 'selected' : ''}>AKT (Kayan Kafalı - Temizlenebilir Boru Demeti)</option>
                  <option value="AES" ${state.sh_tema_type === 'AES' ? 'selected' : ''}>AES (Bölünmüş Halka Yüzer Başlıklı)</option>
                </select>
              </div>
              <div class="param-group" style="display:flex; justify-content:space-between; font-size:11.5px; background:#f8fafc; padding:6px 8px; border-radius:5px; border:1px solid #e2e8f0; margin-bottom:8px;">
                <span style="color:#64748b;">Gövde Akışkanı:</span>
                <b style="color:#0f3a5d;">${escHtml(state.sh_shell_fluid || 'Therminol 66 (Kızgın Yağ)')}</b>
              </div>
              <div class="param-group" style="display:flex; justify-content:space-between; font-size:11.5px; background:#f8fafc; padding:6px 8px; border-radius:5px; border:1px solid #e2e8f0; margin-bottom:8px;">
                <span style="color:#64748b;">Boru Akışkanı:</span>
                <b style="color:#0284c7;">${escHtml(state.sh_tube_fluid || 'Siklopentan (ORC Çevrim Akışkanı)')}</b>
              </div>
              ${makeParamControl('sh_shell_p_des', 'Gövde Tasarım Basıncı (P_des,shell)', 5, 30, 0.5, state.sh_shell_p_des, 'bar')}
              ${makeParamControl('sh_tube_p_des', 'Boru Tasarım Basıncı (P_des,tube)', 5, 30, 0.5, state.sh_tube_p_des, 'bar')}
              ${makeParamControl('sh_shell_fouling', 'Gövde Kirlilik Direnci (R_f,shell)', 0.0001, 0.0008, 0.00005, state.sh_shell_fouling, 'm²K/W')}
              ${makeParamControl('sh_tube_fouling', 'Boru Kirlilik Direnci (R_f,tube)', 0.00005, 0.0005, 0.00005, state.sh_tube_fouling, 'm²K/W')}
              ${foulingControls('sh')}
        `;
        c.innerHTML = modeHtml + tempControls + makeParamControl('UA_sh', 'Süperheater Tasarım UA (UA_sh)', 1, 250, 1, state.UA_sh, 'kW/K')
          + makeAdvancedSection('superheater', 'Gelişmiş Ayarlar (TEMA, Tasarım Basıncı &amp; Kirlilik)', shAdvBody);
      } else if (eq === 'preheater') {
        title.innerHTML = '💧 Siklopentan Ön Isıtıcı & Evap (PH)';
        desc.innerText = '2. Seri Kademe: Sıvı siklopentanı ısıtır ve buharlaştırır (Kettle Reboiler, 3-Bölge Termodinamik & Pinch Analizi).';

        const temaOptions = [
          'K (Kettle Reboiler Evaporatör - Genişletilmiş Kubbeli)',
          'BEM (Sabit Boru Aynası - Tek Geçişli Gövde)',
          'BEU (U-Borulu Demet - Termal Genleşmeye Dayanıklı)'
        ];

        const demisterOptions = [
          'SS316 Tel Örgü Ped (Wire Mesh Pad - 100 mm)',
          'Vane / Kanatçıklı Damla Tutucu (Chevron Type)',
          'Siklonik Ayırıcı Giriş Difüzörü'
        ];

        const phAdvBody = `
              <div class="insp-section-header cold">🛢️ Kettle Reboiler S&T & Termodinamik</div>
              <div class="param-group">
                <div class="param-title"><span>TEMA Eşanjör Tipi</span></div>
                <select class="param-select" onchange="setStTemaType(this.value)">
                  ${temaOptions.map(opt => `<option value="${opt}" ${state.st_tema_type.includes(opt.split(' ')[0]) ? 'selected' : ''}>${opt}</option>`).join('')}
                </select>
              </div>
              <div class="param-group">
                <div class="param-title"><span>Buhar Kubbesi Demister (Damla Tutucu) Tipi</span></div>
                <select class="param-select" onchange="setStDemisterType(this.value)">
                  ${demisterOptions.map(opt => `<option value="${opt}" ${state.st_demister_type.includes(opt.split(' ')[0]) ? 'selected' : ''}>${opt}</option>`).join('')}
                </select>
              </div>
              ${makeParamControl('st_kettle_dome_ratio', 'Kettle Kubbe Çap Oranı (D_dome/D_bundle)', 1.2, 3.0, 0.05, state.st_kettle_dome_ratio, '')}
              ${makeParamControl('st_bundle_mm', 'Boru Demeti Çapı', 200, 3000, 10, state.st_bundle_mm, 'mm')}
              ${makeParamControl('st_bundle_length_m', 'Boru Demeti Boyu', 1, 15, 0.1, state.st_bundle_length_m, 'm')}
              <p class="oil-note" style="margin-bottom:8px;">Kubbe oranı ile demet çapı ve boyu, buhar hızı, buhar boşluğu ve gövde kalınlığı kontrolünde kullanılır. Güç ve sıcaklık sonuçlarını değiştirmez. 500 mm ve 6 m başlangıç varsayımıdır, gerçek ölçüleri girin. Sıvı seviyesi boru demetinin üst hizasında kabul edilir, damla tutucunun etkisi hesaba katılmaz.</p>
              ${makeParamControl('st_baffle_cut', 'Şaşırtma Kesme Oranı / Baffle Cut', 15, 45, 5, state.st_baffle_cut, '%')}
              ${makeParamControl('st_baffle_pitch', 'Şaşırtma Aralığı (Baffle Pitch)', 50, 1000, 25, state.st_baffle_pitch, 'mm')}
              <p class="oil-note" style="margin-bottom:8px;">Şaşırtma kesme oranı ve aralığı bilgi amaçlıdır, hesabı etkilemez.</p>
              ${makeParamControl('st_pinch_min_target', 'Hedef Min. Pinch Payı ΔT', 2.0, 30.0, 0.5, state.st_pinch_min_target, 'Δ°C')}
              ${makeParamControl('ph_shell_fouling', 'Gövde Kirlilik Rf (Therminol 66)', 0.0001, 0.0008, 0.00005, state.ph_shell_fouling, 'm²K/W')}
              ${makeParamControl('ph_tube_fouling', 'Boru Kirlilik Rf (Siklopentan)', 0.00005, 0.0005, 0.00005, state.ph_tube_fouling, 'm²K/W')}
              ${foulingControls('ph')}
              ${makeParamControl('glide_c', 'Zeotropik Sıcaklık Kayması (Glide)', 0.0, 50.0, 0.5, state.glide_c, 'Δ°C')}
              <p class="oil-note" style="margin-bottom:8px;">Sıcaklık kayması bilgi amaçlıdır, hesabı etkilemez. Listedeki akışkanlar tek bileşenlidir, bu yüzden sabit sıcaklıkta buharlaşır.</p>
        `;

        let orcControlsHtml = `
          <div class="insp-section-header hot">⚡ Basınç, Debi & Isı Yüzeyi</div>
          ${makeParamControl('P_evap_bar', 'Tasarım Buharlaşma Basıncı (P_evap)', 4, 38, 0.5, state.P_evap_bar, 'bar')}
          ${makeParamControl('m_cp', 'Siklopentan Tasarım Debisi', 0.5, 100, 0.5, state.m_cp, 'kg/s')}
          ${M_CP_NOTE}
          ${makeParamControl('UA_ph', 'Ön Isıtıcı / Evap Tasarım UA Toplamı', 1, 800, 1, state.UA_ph, 'kW/K')}
          <p style="font-size:11.5px; color:#475569; line-height:1.4; margin-top:8px; background:#f1f5f9; padding:8px; border-radius:6px; border-left:3px solid #0284c7;">
            📐 <b>Pinch Noktası Kontrolü:</b> Buharlaşma basıncı (P_evap) arttıkça doyma sıcaklığı (T_sat) artar ve evaporatör çıkışındaki yağ ile buharlaşma sıcaklığı arasındaki fark (ΔT_pinch) daralır. Hedef pinch eşiğinin (${uDT(state.st_pinch_min_target, 1)}) altına düşüldüğünde uyarı verilir.
          </p>
        `;
        c.innerHTML = orcControlsHtml + makeAdvancedSection('preheater', 'Gelişmiş Ayarlar (TEMA, Kettle Kubbe, Kirlilik &amp; Pinch)', phAdvBody);
      } else if (eq === 'condenser') {
        const isAir = (state.condenser_type === 'air');
        title.innerHTML = isAir ? '💨 Hava Soğutmalı Kondenser (ACC)' : '❄️ Su Soğutmalı Kondenser (Shell & Tube)';
        desc.innerText = isAir
          ? 'ORC Kondenseri (Yoğuşturucu) Tipi & Soğutma Kaynağı: Cebri çekişli aksiyal fanlar ile çevre havasına yoğuşturma.'
          : 'ORC Kondenseri (Yoğuşturucu) Tipi & Soğutma Kaynağı: Su soğutmalı kule suyu ile yoğuşturma.';

        let typeToggleHtml = `
          <div class="insp-section-header cold">❄️ Kondenser Soğutma Yöntemi</div>
          <div style="display:flex; gap:8px; margin-bottom:12px;">
            <button class="btn-mode-toggle ${!isAir ? 'active' : ''}" style="flex:1; padding:7px; font-size:12px; font-weight:700; border-radius:6px; cursor:pointer;" onclick="setCondenserType('water')">
              💧 Su Soğutmalı
            </button>
            <button class="btn-mode-toggle ${isAir ? 'active' : ''}" style="flex:1; padding:7px; font-size:12px; font-weight:700; border-radius:6px; cursor:pointer;" onclick="setCondenserType('air')">
              💨 Hava Soğutmalı (ACC)
            </button>
          </div>
        `;

        let paramControls = isAir
          ? makeParamControl('T_air_in', 'Çevre Havası Sıcaklığı (T_air)', 10, 45, 1, state.T_air_in, '°C')
          : makeParamControl('T_cw_in', 'Soğutma Suyu Sıcaklığı (T_cw)', 15, 35, 1, state.T_cw_in, '°C');
        paramControls += makeParamControl('P_cond_bar', 'Tasarım Kondenser Basıncı (P_cond)', 0.3, 3.5, 0.1, state.P_cond_bar, 'bar');

        const condAdvBody = (isAir
          ? makeParamControl('acc_fan_eff', 'ACC Fan Verimi (η_fan)', 0.40, 0.90, 0.05, state.acc_fan_eff, '%', true)
          : makeParamControl('cw_pump_eff', 'Kule Pompası Verimi (η_cw)', 0.40, 0.90, 0.05, state.cw_pump_eff, '%', true))
          + `
          <div class="insp-section-header cold">🔬 3 Bölgeli Analiz (Multi-Zone)</div>
          <div class="param-group" style="display:flex; justify-content:space-between; align-items:center; background:#f8fafc; padding:8px 10px; border-radius:6px; border:1px solid #e2e8f0; margin-bottom:8px;">
            <label style="font-size:11.5px; font-weight:600; color:#0f3a5d; cursor:pointer;" for="chk_multizone">
              3 Bölgeli Analiz (Kızgınlık+Yoğuşma+Aşırı Soğutma)
            </label>
            <input type="checkbox" id="chk_multizone" ${state.enable_multizone ? 'checked' : ''} onchange="setMultizoneToggle(this.checked)" style="width:16px; height:16px; cursor:pointer;">
          </div>
          ${state.enable_multizone ? makeParamControl('t_subcool', 'Aşırı Soğutma Hedefi T_sub', 25.0, 120.0, 1.0, state.t_subcool, '°C') : ''}
        `;

        c.innerHTML = typeToggleHtml + paramControls
          + makeAdvancedSection('condenser', 'Gelişmiş Ayarlar (Fan/Pompa Verimi &amp; 3-Bölge Analizi)', condAdvBody);
      } else if (eq === 'cp_pump') {
        title.innerHTML = '⚡ Siklopentan Sıvı Besleme Pompası';
        desc.innerText = 'Kondenserden sıvıyı emerek yüksek basınca (P_evap) basar.';
        const cpAdvBody =
          makeParamControl('z_hw', 'Kondenser Hotwell Emiş Yüksekliği', 0.5, 4.0, 0.2, state.z_hw, 'm') +
          makeParamControl('feed_pump_eff', 'Besleme Pompa Verimi', 0.4, 0.9, 0.05, state.feed_pump_eff, '%', true);
        c.innerHTML =
          makeParamControl('m_cp', 'Siklopentan Tasarım Debisi', 0.5, 100, 0.5, state.m_cp, 'kg/s') + M_CP_NOTE +
          makeAdvancedSection('cp_pump', 'Gelişmiş Ayarlar (Hotwell Kotu &amp; Pompa Verimi)', cpAdvBody);
      } else if (eq === 'turbine') {
        title.innerHTML = '⚡ ORC Türbini & Jeneratör Güç Üretimi';
        desc.innerText = 'Yüksek basınçlı kızgın buharın izantropik genleşmesinden mekanik ve elektrik üretimi.';

        const orcOptions = [
          { val: 'Cyclopentane', label: 'Siklopentan (Cyclopentane - Retrograde)' },
          { val: 'n-Pentane', label: 'n-Pentan (n-Pentane)' },
          { val: 'Isopentane', label: 'İzopentan (Isopentane)' },
          { val: 'R245fa', label: 'R245fa (HFC - Düşük Sıcaklık)' },
          { val: 'R1233zd(E)', label: 'R1233zd(E) (HFO - Çevre Dostu)' },
          { val: 'Toluene', label: 'Toluen (Toluene - Yüksek Sıcaklık)' }
        ];

        const fluidSelectHtml = `
          <div class="insp-section-header orc">🧪 ORC Akışkanı &amp; Verim</div>
          <div class="param-group">
            <div class="param-title"><span>Çevrim Akışkanı</span></div>
            <select class="param-select" onchange="setOrcFluid(this.value)">
              ${orcOptions.map(opt => `<option value="${opt.val}" ${state.orc_fluid_sel === opt.val ? 'selected' : ''}>${opt.label}</option>`).join('')}
            </select>
          </div>
          ${makeParamControl('turb_eta_is', 'Türbin İzantropik Verimi (η_is)', 0.60, 0.95, 0.01, state.turb_eta_is, '%', true)}
        `;

        const turbAdvBody = `
          ${makeParamControl('turb_eta_gen', 'Jeneratör Elektrik Verimi (η_gen)', 0.85, 0.99, 0.01, state.turb_eta_gen, '%', true)}
          <p style="font-size:11.5px; color:#475569; line-height:1.5; background:#faf5ff; padding:8px 10px; border-radius:6px; border-left:3px solid #9333ea; margin-top:10px;">
            ⚡ <b>İzantropik Güç:</b> Gerçek akışkan izantropik entalpi düşüşü Δh_is = h(P_evap, T_sup) − h_s(P_cond, s_1) CoolProp Helmholtz EOS tablolarından ln(P) enterpolasyonuyla (yedek durumda ideal gaz) okunur. Mekanik güç W_turb,mech = m_orc × Δh_is × η_is, jeneratör çıkışı W_turb,el = W_turb,mech × η_gen olarak canlı hesaplanır.
          </p>
        `;

        c.innerHTML = fluidSelectHtml + makeAdvancedSection('turbine', 'Gelişmiş Ayarlar (Jeneratör Verimi &amp; Formül)', turbAdvBody);
      } else if (eq === 'recuperator') {
        title.innerHTML = '🔄 Reküperatör (HE-9302)';
        desc.innerText = 'Türbin egzoz buharından besleme sıvısına iç ısı geri kazanımı (ACC yükünü düşürür, verimi artırır).';
        c.innerHTML = `
          <div class="insp-section-header orc">🔄 Reküperatör Kontrolü</div>
          <div class="param-group" style="display:flex; justify-content:space-between; align-items:center; background:#ecfdf5; padding:8px 10px; border-radius:6px; border:1px solid #99f6e4; margin-bottom:10px;">
            <label style="font-size:12px; font-weight:700; color:#0f766e; cursor:pointer;" for="chk_recup">Reküperatörü Aktif Et (HE-9302)</label>
            <input type="checkbox" id="chk_recup" ${state.enable_recuperator ? 'checked' : ''} onchange="setRecuperatorToggle(this.checked)" style="width:16px; height:16px; cursor:pointer;">
          </div>
          ${makeParamControl('recup_eff', 'Reküperatör Etkinliği (ε_recup)', 0.30, 0.88, 0.01, state.recup_eff ?? 0.61, '%', true)}
          <p class="oil-note">ORMAT-BOTAŞ referansında (HE-9302) 6.1 MW ısı geri kazanımıyla besleme sıvısı 36.2 °C ➔ 77.2 °C ısınır ve egzoz 121.3 °C ➔ 69.5 °C soğur.</p>
        `;
      } else if (eq === 'pump') {
        title.innerHTML = '🔄 Kızgın Yağ Sirkülasyon Pompası & Döngü Akışkanı';
        desc.innerText = 'Tab 1 Soğuk Akışkan (Cold Side) termofiziksel özellikleri ve döngü hidrolik gereksinimleri.';

        const gradeText = { manufacturer: '', partial: ' (kısmi üretici verisi)', screening: ' (yaklaşık)' };
        const oilOptions = Object.keys(OIL_TABLES).map(name => ({ val: name, label: name + gradeText[OIL_TABLES[name].grade] }));
        oilOptions.push({ val: 'Custom Oil', label: 'Özel Yağ (Manuel Tanım)' });
        if (!oilOptions.some(o => o.val === state.oil_fluid_sel)) oilOptions.unshift({ val: state.oil_fluid_sel, label: state.oil_fluid_sel });

        const pumpBasicHtml = `
          <div class="insp-section-header cold">🔵 Temel Akışkan &amp; Pompa Ayarları</div>
          <div class="param-group">
            <div class="param-title"><span>Kızgın Yağ Cinsi</span></div>
            <select class="param-select" onchange="setThermalOil(this.value)">
              ${oilOptions.map(opt => `<option value="${escHtml(opt.val)}" ${state.oil_fluid_sel === opt.val ? 'selected' : ''}>${escHtml(opt.label)}</option>`).join('')}
            </select>
          </div>
          ${makeParamControl('m_oil', 'Kızgın Yağ Toplam Debisi', 5, 140, 1, state.m_oil, 'kg/s')}
          ${makeParamControl('pump_eff', 'Pompa Verimi (η_pompa)', 0.40, 0.95, 0.05, state.pump_eff, '%', true)}
        `;

        const pumpAdvBody = `
          <p class="oil-note" id="oil_live_note" style="margin-bottom:6px;">${oilLiveNote()}</p>
          ${oilField('rho', 'Yağ Yoğunluğu (ρ_oil)', 700, 1100, 5, 'kg/m³')}
          ${oilField('cp', 'Özgül Isı (Cp,oil)', 1500, 3000, 10, 'J/kgK')}
          ${oilField('mu', 'Dinamik Viskozite (μ_oil)', 0.0002, 0.0100, 0.0001, 'Pa.s')}
          ${oilField('k', 'Isıl İletkenlik (k_oil)', 0.08, 0.20, 0.005, 'W/mK')}
          <p class="oil-note">${OIL_TABLES[state.oil_fluid_sel]
            ? 'Değerler her hatta sıcaklığa göre yağın tablosundan hesaplanır ve elle değiştirilemez. Bir hattın değerlerini görmek için o hatta tıklayın. Kendi değerlerinizi girmek için listeden Özel Yağ seçin.'
            : 'Bu yağın sıcaklık tablosu yok: yoğunluk, viskozite ve ısıl iletkenlik bütün hatlarda sabit alınır.'}</p>
          <p class="oil-note">${oilSource(state.oil_fluid_sel)}</p>
          <div class="insp-section-header oil">⚙️ Hidrolik Dirençler &amp; Motor Kontrolü</div>
          ${makeParamControl('static_elevation_m', 'Statik Kot / Yükseklik Farkı (Δz)', 0.0, 30.0, 0.5, state.static_elevation_m, 'm')}
          ${makeParamControl('hx_dp_bar', 'Eşanjörler Direnç Kaybı (ΔP_eşanjör)', 0.10, 1.50, 0.05, state.hx_dp_bar, 'bar')}
          ${makeParamControl('fit_dp_bar', `Vana, Dirsek ve Filtre Kaybı (${uM(32, 0)} için)`, 0.0, 5.0, 0.05, state.fit_dp_bar, 'bar')}
          ${makeParamControl('pump_motor_kw', 'Pompa Motor Gücü (0: girilmedi)', 0.0, 200.0, 0.5, state.pump_motor_kw, 'kW')}
        `;

        c.innerHTML = pumpBasicHtml + makeAdvancedSection('pump', 'Gelişmiş Ayarlar (Yağ Özellikleri, Direnç Kayıpları &amp; Motor)', pumpAdvBody, state.oil_fluid_sel === 'Custom Oil');
      }

      recalculate();
    }

    function applyPreset(preset) {
      if (preset === 'single') {
        setBoilerCount(1);
        state.bypass_ratio = 0.0;
      } else if (preset === 'dual_balanced') {
        setBoilerCount(2);
        state.bypass_ratio = 0.0;
      } else if (preset === 'tri_balanced') {
        setBoilerCount(3);
        state.bypass_ratio = 0.0;
      } else if (preset === 'five_train') {
        setBoilerCount(5);
        state.bypass_ratio = 0.0;
      } else if (preset === 'part_bypass') {
        state.bypass_ratio = 0.30;
      } else if (preset === 'ormat_botas') {
        state.n_boilers = 5;
        state.boilers.forEach(b => { b.m_flue = 45.0; b.T_flue_in = 490.0; b.UA = 55.0; b.split = 0.2; });
        state.oil_fluid_sel = 'Therminol 66';
        state.m_oil = 102.6;
        state.pipes.supply.dn = 'DN250';
        state.pipes.supply.di_mm = 254.5;
        state.pipes.boiler_inlet.dn = 'DN250';
        state.pipes.boiler_inlet.di_mm = 254.5;
        state.pipes.return_line.dn = 'DN250';
        state.pipes.return_line.di_mm = 254.5;
        state.pipes.bypass.dn = 'DN200';
        state.pipes.bypass.di_mm = 204.9;
        state.pipe_di_mm = 254.5;
        state.bypass_ratio = 0.0;
        state.enable_multizone = false;
        state.is_manual_t_sh_in = false;
        state.T_oil_sh_in = null;
        state.delta_T_pipe_loss = 0.0;
        state.orc_fluid_sel = 'Cyclopentane';
        state.P_evap_bar = 32.3;
        state.P_cond_bar = 0.8;
        state.condenser_type = 'air';
        state.T_air_in = 20.0;
        state.subcooling_k = 6.0;
        state.m_cp = 75.6;
        state.turb_eta_is = 0.811;
        state.UA_sh = 55.0;
        state.UA_ph = 760.0;
        state.enable_recuperator = true;
        state.recup_eff = 0.61;
        designState = JSON.parse(JSON.stringify(ownState()));
        liveLink.resetDesign = true;
        setBoilerCount(5, [0.2, 0.2, 0.2, 0.2, 0.2]);
        return;
      }
      selectEquipment(state.selected_eq);
      recalculate();
      if (typeof window.sync3DBoilerCount === "function") {
        try { window.sync3DBoilerCount(state.n_boilers); } catch (e) {}
      }
    }

    // Interactive KPI Engineering & Formula Info Modal
    const kpiInfoData = {
      q_boiler: {
        title: "🔥 Toplam Kazan Yükü (Q_kazan) Hesaplaması",
        formula: "Q_kazan = Σ [ ε_i × C_min,i × (T_flue_in,i - T_oil_ret) ]  (i=1..N)",
        desc: "Atık Isı Baca Kazanlarından (1 ila 5 adet WHRU) kızgın yağa (Therminol 66) aktarılan toplam ısıl güçtür. Her kazan için baca gazı ve termal yağ debileriyle ε-NTU (Etkinlik-Geçiş Sayısı) eşanjör çözücüsü çalışır. Yağ debisi paralel kazanlar arasında manifold bölünme katsayılarına göre hidrolik basınç dengesiyle paylaştırılır."
      },
      w_net: {
        title: "⚡ Net ORC Gücü (W_net) Hesaplaması",
        formula: "W_net = W_türbin - W_yağ_pompa - W_besleme_pompa - W_kondenser_parazitik ≤ Q_kazan × η_carnot",
        desc: "Siklopentan buharının genleşmesinden elde edilen türbin izantropik gücünden, döngüdeki yağ sirkülasyon pompası, siklopentan sıvı besleme pompası ve ACC fan / kule pompası iç tüketimleri düşülerek hesaplanır. Termodinamiğin 1. ve 2. Yasası uyarınca üretilen net elektrik gücü, eşanjörlerden çekilen gerçek buharlaşma ısısı (Q_orc) ve Carnot tavanı ile kesin sınırlandırılmıştır; asla kazan yükünü aşamaz."
      },
      q_orc: {
        title: "🔄 ORC Isı Girişi (Q_orc) Hesaplaması",
        formula: "Q_orc = Q_sh + Q_evap + Q_pre = Q_kazan − Q_hat_kaybı",
        desc: "Kazan kolektöründen gelen kızgın yağın, aşırı kızdırıcı (SH), buharlaştırıcı (Evap) ve ön ısıtıcıya (Pre) aktardığı toplam ısıl güçtür. Pompanın mekanik ve elektrik gücü yalnızca hidrolik ve net elektrik (W_net) dengesinde yer alır; ısıl dengede Q_orc asla toplam kazan yükünü (Q_kazan) aşmaz."
      },
      plant_eff: {
        title: "📊 Tesis Isıl Verimi (η_tesis) Hesaplaması",
        formula: "η_tesis = (W_net / Q_kazan) × 100",
        desc: "Toplam kazan atık ısı girişine göre sisteme kazandırılan net elektriksel dönüşüm verimidir. Bu değer Siklopentan için Carnot tavanı (η_carnot = 1 - T_soğuk / T_sıcak) ve türbin/pompa izantropik kayıpları ile fiziksel olarak sınırlandırılmıştır (tipik subkritik ORC aralığı %12 - %22)."
      },
      bypass: {
        title: "🔀 By-Pass Durumu & Debi Hesaplaması",
        formula: "m_bypass = m_yağ_toplam × By-Pass_oranı",
        desc: "3 yollu oransal kontrol vanası açıklık yüzdesine göre kızgın yağ debisinin eşanjörlere girmeden doğrudan ana sirkülasyon pompasına döndürülen kısmıdır. By-pass %100 yapıldığında ORC türbini ve eşanjörleri devre dışı kalarak tesis koruma moduna geçer."
      },
      pinch: {
        title: "📐 Pinch Noktası Sıcaklık Farkı (ΔT_pinch) Hesaplaması",
        formula: "ΔT_pinch = T_yağ_evap_çıkış - T_sat(P_evap)",
        desc: "Evaporatör çıkışındaki kızgın yağ sıcaklığı ile siklopentanın buharlaşma doyma sıcaklığı (T_sat) arasındaki minimum sıcaklık yaklaşımıdır. Bu fark 5 °C (9 °F) altına düşerse sistem termodinamik pinch ihlali (ters ısı transferi riski) uyarısı verir."
      },
      w_turb: {
        title: "⚡ Brüt ORC Türbin Gücü (W_türbin) Hesaplaması",
        formula: "W_türbin [kW] = [ m_cp_gerçek × Δh_is(CoolProp) × η_is × η_gen ] / 1000 ≤ Q_orc × η_carnot × 0.85",
        desc: "Yüksek basınçlı kızgın ORC buharının (P_evap, T_cp_sup) türbin kanatlarında kondenser basıncına (P_cond) genleşmesiyle elde edilen brüt elektriksel güçtür. Δh_is değeri CoolProp Helmholtz EOS tablolarından ln(P) enterpolasyonuyla (yedek durumda ideal gaz) okunur. Varsayılan izantropik verim η_is=%85 ve jeneratör verimi η_gen=%96’dır."
      },
      pump_oil_power: {
        title: "🔄 Kızgın Yağ Sirkülasyon Pompası Güç Tüketimi (W_yağ_pompa) Hesaplaması",
        formula: "W_mil = V × ΔP_toplam / η_pompa  |  W_el = W_mil / η_motor (η_motor=0.92)",
        desc: "Kızgın yağ döngüsünde sirkülasyon pompasının elektrik tüketimidir. Her hatta sıcaklığa bağlı yoğunluk ve viskoziteyle Darcy-Weisbach sürtünmesi hesaplanır; paralel aktif/by-pass dallarından büyük olan (max) ile kazan ΔP toplamı emiş yoğunluğundaki hacimsel debiyle (V = m_yağ / ρ_giriş) çarpılır. Yağa geçen ısı yalnızca mil gücüdür (W_mil); motor kaybı çevreye atılır."
      },
      cp_pump_power: {
        title: "💧 Siklopentan Sıvı Besleme Pompası Tüketimi (W_cp_pompa) Hesaplaması",
        formula: "W_mil = m_cp × (P_evap - P_cond + ΔP_hx) × 10⁵ / (ρ_sıvı × η_besleme)  |  W_el = W_mil / η_motor",
        desc: "Kondenser hotwell haznesinden alınan sıvının evaporatör basıncına ve ORC eşanjör/boru kaybına (varsayılan ΔP_hx=0.5 bar) basılması için harcanan elektrik gücüdür (η_besleme=%70, η_motor=%92)."
      },
      cond_power: {
        title: "❄️ / 💨 Kondenser Soğutma Parazitik Tüketimi (W_kond) Hesaplaması",
        formula: "ACC: W_el = (V_hava × ΔP_fan) / (η_fan × η_kayış × η_motor) × VFD(yük)  |  Su: W_el = (V_su × 1.8 bar) / (η_cw × η_motor)",
        desc: "Hava soğutmalı kondenserde (ACC) API 661 tabanlı fan gücü (ΔP_fan=160 Pa, η_kayış=%95, η_motor=%92) kullanılır ve kısmi yükte VFD devir düşüşü uygulanır; %100 by-pass’ta (Q_cond ≈ 0) fanlar durur (0.0 kW). Su soğutmalı modda kule devridaim pompası hesaplanır."
      }
    };

    window.showKpiInfo = function(key) {
      const data = kpiInfoData[key];
      if (!data) return;
      const modal = document.getElementById('kpi_modal');
      const t = document.getElementById('modal_title');
      const b = document.getElementById('modal_body');
      if (t) t.innerText = data.title;
      if (b) {
        b.innerHTML = `
          <div style="font-weight:700; color:#475569; font-size:12px; margin-bottom:4px;">Matematiksel Formül:</div>
          <div class="modal-formula">${data.formula}</div>
          <div style="font-weight:700; color:#475569; font-size:12px; margin:12px 0 4px 0;">Mühendislik Açıklaması:</div>
          <p style="margin:0; line-height:1.55; color:#334155;">${data.desc}</p>
        `;
      }
      if (modal) modal.style.display = 'flex';
    };

    window.closeKpiModal = function(e) {
      if (!e || e.target === document.getElementById('kpi_modal') || (e.target && e.target.classList && e.target.classList.contains('modal-close'))) {
        const modal = document.getElementById('kpi_modal');
        if (modal) modal.style.display = 'none';
      }
    };
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        const modal = document.getElementById('kpi_modal');
        if (modal && modal.style.display !== 'none') modal.style.display = 'none';
      }
    });

    // Initialize configuration with live inputs
    const initData = __INIT_DATA_PLACEHOLDER__;
    const stateDefaults = JSON.stringify(ownState());

    function applyValues(initData) {
      Object.assign(state, JSON.parse(stateDefaults));
      if (initData.solver_method) {
        const sm = String(initData.solver_method);
        if (sm.includes('HT') && sm.includes('LMTD')) state.whru_solver_method = 'HT Kütüphanesi (LMTD)';
        else if (sm.includes('HT')) state.whru_solver_method = 'HT Kütüphanesi (Epsilon-NTU)';
        else if (sm.includes('LMTD')) state.whru_solver_method = 'Kendi Algoritmamız (LMTD)';
        else state.whru_solver_method = 'Kendi Algoritmamız (Epsilon-NTU)';
      }
      if (initData.flow_type) state.whru_flow_type = String(initData.flow_type);
      if (initData.calc_purpose) state.whru_calc_purpose = String(initData.calc_purpose);
      if (initData.u_calc_mode) state.whru_u_mode = String(initData.u_calc_mode);
      if (initData.condenser_type) state.condenser_type = initData.condenser_type;
      if (initData.T_air_in !== undefined && !isNaN(parseFloat(initData.T_air_in))) state.T_air_in = parseFloat(initData.T_air_in);
      if (initData.T_cw_in !== undefined && !isNaN(parseFloat(initData.T_cw_in))) state.T_cw_in = parseFloat(initData.T_cw_in);
      if (initData.n_boilers !== undefined && !isNaN(parseInt(initData.n_boilers))) state.n_boilers = Math.max(1, Math.min(5, parseInt(initData.n_boilers)));
      if (initData.is_manual_t_sh_in !== undefined) state.is_manual_t_sh_in = Boolean(initData.is_manual_t_sh_in);
      if (initData.T_oil_sh_in_C !== undefined && initData.T_oil_sh_in_C !== null) {
        state.T_oil_sh_in = parseFloat(initData.T_oil_sh_in_C);
        state.is_manual_t_sh_in = true;
      } else if (initData.sh_t_oil_in !== undefined && initData.sh_t_oil_in !== null) {
        state.T_oil_sh_in = parseFloat(initData.sh_t_oil_in);
        state.is_manual_t_sh_in = true;
      }
      if (initData.delta_T_pipe_loss_C !== undefined && !isNaN(parseFloat(initData.delta_T_pipe_loss_C))) {
        state.delta_T_pipe_loss = parseFloat(initData.delta_T_pipe_loss_C);
      } else if (initData.sh_pipe_loss_c !== undefined && !isNaN(parseFloat(initData.sh_pipe_loss_c))) {
        state.delta_T_pipe_loss = parseFloat(initData.sh_pipe_loss_c);
      }

      // Live flow rates, temperatures & pressures from main app inputs
      const mOilVal = initData.m_oil !== undefined ? initData.m_oil : initData.m_hot;
      if (mOilVal !== undefined && !isNaN(parseFloat(mOilVal)) && parseFloat(mOilVal) > 0) {
        state.m_oil = parseFloat(mOilVal);
      }
      const mCpVal = initData.m_cp !== undefined ? initData.m_cp : initData.m_cold;
      if (mCpVal !== undefined && !isNaN(parseFloat(mCpVal)) && parseFloat(mCpVal) > 0) {
        state.m_cp = parseFloat(mCpVal);
      }
      const tCpVal = initData.T_cp_in !== undefined ? initData.T_cp_in : initData.T_cold_in;
      if (tCpVal !== undefined && !isNaN(parseFloat(tCpVal))) {
        const parsedTCp = parseFloat(tCpVal);
        if (parsedTCp <= 115.0) {
          state.T_cp_in = parsedTCp;
        }
      }
      const pEvapVal = initData.P_evap_bar;
      if (pEvapVal !== undefined && !isNaN(parseFloat(pEvapVal)) && parseFloat(pEvapVal) > 0) {
        state.P_evap_bar = parseFloat(pEvapVal);
      }
      if (initData.P_cond_bar !== undefined && !isNaN(parseFloat(initData.P_cond_bar)) && parseFloat(initData.P_cond_bar) > 0) {
        state.P_cond_bar = parseFloat(initData.P_cond_bar);
      }
      if (initData.bypass_ratio !== undefined && !isNaN(parseFloat(initData.bypass_ratio))) {
        state.bypass_ratio = Math.max(0.0, Math.min(1.0, parseFloat(initData.bypass_ratio)));
      }
      const pumpEffVal = initData.pump_eff !== undefined ? initData.pump_eff : initData.pump_efficiency;
      if (pumpEffVal !== undefined && !isNaN(parseFloat(pumpEffVal))) {
        const pe = parseFloat(pumpEffVal);
        state.pump_eff = pe > 1.0 ? pe / 100.0 : pe;
      }
      if (initData.acc_fan_eff !== undefined && !isNaN(parseFloat(initData.acc_fan_eff))) {
        const fe = parseFloat(initData.acc_fan_eff);
        state.acc_fan_eff = fe > 1.0 ? fe / 100.0 : fe;
      }
      if (initData.cw_pump_eff !== undefined && !isNaN(parseFloat(initData.cw_pump_eff))) {
        const cwe = parseFloat(initData.cw_pump_eff);
        state.cw_pump_eff = cwe > 1.0 ? cwe / 100.0 : cwe;
      }
      // Each exchanger takes only its own UA; one that was not calculated keeps the page's starting value
      const rawUaSh = parseFloat(initData.UA_sh);
      const rawUaPh = parseFloat(initData.UA_ph);
      state.UA_sh = (Number.isFinite(rawUaSh) && rawUaSh > 0) ? rawUaSh : 15.0;
      state.UA_ph = (Number.isFinite(rawUaPh) && rawUaPh > 0) ? rawUaPh : 45.0;
      // The configuration tab sizes all boilers as one flue gas - oil exchanger, shared here by identical boilers
      const rawUaBoilers = parseFloat(initData.UA_boilers);
      const uaBoiler = (Number.isFinite(rawUaBoilers) && rawUaBoilers > 0)
        ? Math.max(0.01, +(rawUaBoilers / (state.n_boilers || 1)).toFixed(2))
        : 35.0;
      state.boilers.forEach(b => { b.UA = uaBoiler; });
      if (initData.pipe_di_mm !== undefined && !isNaN(parseFloat(initData.pipe_di_mm))) {
        state.pipe_di_mm = Math.max(40.0, parseFloat(initData.pipe_di_mm));
        if (state.pipes && state.pipes.supply) state.pipes.supply.di_mm = state.pipe_di_mm;
        if (initData.pipe_dn_sel) state.pipes.supply.dn = /^DN\\d+/.test(initData.pipe_dn_sel) ? initData.pipe_dn_sel.split(' ')[0] : 'Custom';
      }
      if (initData.pipe_length_m !== undefined && !isNaN(parseFloat(initData.pipe_length_m))) {
        state.pipe_length_m = Math.max(5.0, parseFloat(initData.pipe_length_m));
        if (state.pipes && state.pipes.supply) state.pipes.supply.length_m = state.pipe_length_m;
      }

      // Fluid thermo properties from Tab 1
      if (initData.hot_mix_data && typeof initData.hot_mix_data === 'object') {
        // A component missing in the configuration tab is absent from the gas, not at its default share
        Object.keys(state.flue_gas_mix).forEach(k => { state.flue_gas_mix[k] = 0.0; });
        Object.assign(state.flue_gas_mix, initData.hot_mix_data);
      }
      if (initData.hot_mix_basis) state.flue_gas_basis = initData.hot_mix_basis;
      const cpFgVal = initData.flue_gas_cp !== undefined ? initData.flue_gas_cp : initData.cp_hot;
      if (cpFgVal !== undefined && !isNaN(parseFloat(cpFgVal))) state.flue_gas_cp = parseFloat(cpFgVal);
      const rhoFgVal = initData.flue_gas_rho !== undefined ? initData.flue_gas_rho : initData.density_hot;
      if (rhoFgVal !== undefined && !isNaN(parseFloat(rhoFgVal))) state.flue_gas_rho = parseFloat(rhoFgVal);
      const muFgVal = initData.flue_gas_mu !== undefined ? initData.flue_gas_mu : initData.mu_hot;
      if (muFgVal !== undefined && !isNaN(parseFloat(muFgVal))) state.flue_gas_mu = parseFloat(muFgVal);
      const kFgVal = initData.flue_gas_k !== undefined ? initData.flue_gas_k : initData.k_hot;
      if (kFgVal !== undefined && !isNaN(parseFloat(kFgVal))) state.flue_gas_k = parseFloat(kFgVal);

      // Thermal Oil Selection & Properties
      const rawOilSel = initData.oil_fluid_sel || (initData.cold_fluid_sel && Object.keys(THERMAL_OILS).some(k => initData.cold_fluid_sel.includes(k)) ? initData.cold_fluid_sel : initData.hot_fluid_sel);
      if (rawOilSel && typeof rawOilSel === 'string') {
        const matched = Object.keys(THERMAL_OILS).find(k => rawOilSel.includes(k));
        if (matched) state.oil_fluid_sel = matched;
        else if (initData.oil_fluid_sel) state.oil_fluid_sel = initData.oil_fluid_sel;
      }
      const cpOilVal = initData.oil_cp !== undefined ? initData.oil_cp : initData.cp_cold;
      if (cpOilVal !== undefined && !isNaN(parseFloat(cpOilVal))) state.oil_cp = parseFloat(cpOilVal);
      const rhoOilVal = initData.oil_rho !== undefined ? initData.oil_rho : initData.density_cold;
      if (rhoOilVal !== undefined && !isNaN(parseFloat(rhoOilVal))) state.oil_rho = parseFloat(rhoOilVal);
      const muOilVal = initData.oil_mu !== undefined ? initData.oil_mu : initData.mu_cold;
      if (muOilVal !== undefined && !isNaN(parseFloat(muOilVal))) state.oil_mu = parseFloat(muOilVal);
      const kOilVal = initData.oil_k !== undefined ? initData.oil_k : initData.k_cold;
      if (kOilVal !== undefined && !isNaN(parseFloat(kOilVal))) state.oil_k = parseFloat(kOilVal);

      // ORC Fluid Selection
      const rawOrcSel = initData.orc_fluid_sel || initData.cold_fluid_sel;
      if (rawOrcSel && typeof rawOrcSel === 'string') {
        const matchedOrc = Object.keys(ORC_FLUIDS).find(k => rawOrcSel.toLowerCase().includes(k.toLowerCase()));
        if (matchedOrc) state.orc_fluid_sel = matchedOrc;
      }

      if (initData.exch_type) state.whru_exch_type = String(initData.exch_type);
      if (initData.T_hot_out_opt !== undefined && !isNaN(parseFloat(initData.T_hot_out_opt)) && parseFloat(initData.T_hot_out_opt) > 0) {
        state.whru_T_hot_out_opt = parseFloat(initData.T_hot_out_opt);
      }
      if (initData.T_cold_out_opt !== undefined && !isNaN(parseFloat(initData.T_cold_out_opt)) && parseFloat(initData.T_cold_out_opt) > 0) {
        state.whru_T_cold_out_opt = parseFloat(initData.T_cold_out_opt);
      }

      if (initData.st_tema_type) {
        state.st_tema_type = String(initData.st_tema_type);
        const code = String(initData.st_tema_type).split(' ')[0];
        if (['BEM', 'BEU', 'AKT', 'AES'].includes(code)) state.sh_tema_type = code;
      }
      if (initData.st_shell_fluid) {
        state.st_shell_fluid = String(initData.st_shell_fluid);
        state.sh_shell_fluid = String(initData.st_shell_fluid);
      }
      if (initData.st_tube_fluid) {
        state.st_tube_fluid = String(initData.st_tube_fluid);
        state.sh_tube_fluid = String(initData.st_tube_fluid);
      }
      if (initData.st_kettle_dome_ratio !== undefined && !isNaN(parseFloat(initData.st_kettle_dome_ratio))) {
        state.st_kettle_dome_ratio = parseFloat(initData.st_kettle_dome_ratio);
      }
      if (initData.st_demister_type) state.st_demister_type = String(initData.st_demister_type);
      if (initData.st_baffle_cut_pct !== undefined && !isNaN(parseFloat(initData.st_baffle_cut_pct))) {
        state.st_baffle_cut = parseFloat(initData.st_baffle_cut_pct);
      }
      if (initData.st_baffle_spacing_mm !== undefined && !isNaN(parseFloat(initData.st_baffle_spacing_mm))) {
        state.st_baffle_pitch = parseFloat(initData.st_baffle_spacing_mm);
      }
      if (initData.st_pinch_min_target_c !== undefined && !isNaN(parseFloat(initData.st_pinch_min_target_c))) {
        state.st_pinch_min_target = parseFloat(initData.st_pinch_min_target_c);
      }
      if (initData.st_shell_fouling !== undefined && !isNaN(parseFloat(initData.st_shell_fouling))) {
        state.sh_shell_fouling = parseFloat(initData.st_shell_fouling);
        state.ph_shell_fouling = parseFloat(initData.st_shell_fouling);
      }
      if (initData.st_tube_fouling !== undefined && !isNaN(parseFloat(initData.st_tube_fouling))) {
        state.sh_tube_fouling = parseFloat(initData.st_tube_fouling);
        state.ph_tube_fouling = parseFloat(initData.st_tube_fouling);
      }
      if (initData.glide_c !== undefined && !isNaN(parseFloat(initData.glide_c))) {
        state.glide_c = parseFloat(initData.glide_c);
      }
      if (initData.enable_multizone !== undefined) {
        state.enable_multizone = Boolean(initData.enable_multizone);
      }
      if (initData.enable_recuperator !== undefined) {
        state.enable_recuperator = Boolean(initData.enable_recuperator);
      }
      const recEffVal = initData.recup_eff !== undefined ? initData.recup_eff : initData.recuperator_eff;
      if (recEffVal !== undefined && !isNaN(parseFloat(recEffVal))) {
        state.recup_eff = Math.max(0.0, Math.min(0.90, parseFloat(recEffVal)));
      }
      if (initData.subcooling_k !== undefined && !isNaN(parseFloat(initData.subcooling_k))) {
        state.subcooling_k = Math.max(0.5, Math.min(25.0, parseFloat(initData.subcooling_k)));
      }
      if (initData.t_subcool !== undefined && !isNaN(parseFloat(initData.t_subcool))) {
        state.t_subcool = parseFloat(initData.t_subcool);
      }

      // Boiler array or flue gas inputs
      if (Array.isArray(initData.boilers)) {
        for (let i = 0; i < Math.min(initData.boilers.length, 5); i++) {
          Object.assign(state.boilers[i], initData.boilers[i]);
        }
      } else {
        if (initData.T_flue_in !== undefined && !isNaN(parseFloat(initData.T_flue_in))) {
          const tfg = parseFloat(initData.T_flue_in);
          for (let i = 0; i < 5; i++) state.boilers[i].T_flue_in = tfg;
        }
        if (initData.m_flue !== undefined && !isNaN(parseFloat(initData.m_flue))) {
          const mfg = parseFloat(initData.m_flue) / (state.n_boilers || 1);
          for (let i = 0; i < 5; i++) state.boilers[i].m_flue = mfg;
        }
      }

      // Values the user set in this tab win over the ones derived from the configuration tab
      const live = Object.entries(initData.live_state || {}).map(([k, e]) => [k, JSON.parse(JSON.stringify(e.v))]);
      live.forEach(([k, v]) => {
        if (k.startsWith('pipes.')) state.pipes[k.slice(6)] = v;
        else if (k === 'boilers') v.forEach((b, i) => Object.assign(state.boilers[i], b)); // UA is left out after a new design
        else state[k] = v;
      });
      if (state.pipes.supply.di_mm !== state.pipe_di_mm) state.pipe_di_mm = state.pipes.supply.di_mm;
      if (OIL_TABLES[state.oil_fluid_sel]) state.oil_manual = []; // older files may hold typed values for a listed oil
      state.flue_typed = Boolean(initData.flue_typed);
      return Object.fromEntries(live);
    }

    // The app keeps the design point fixed between two design calculations; without it, the given values are the design
    function applyInitData(initData) {
      const design = initData.design || initData;
      const designLive = applyValues(design);
      if (!designLive.boilers) state.boilers.forEach(b => { b.split = 1.0 / state.n_boilers; });
      designState = JSON.parse(JSON.stringify(ownState()));
      const live = applyValues(initData);
      ['UA_sh', 'UA_ph'].forEach(k => { if (live[k] === undefined) state[k] = designState[k]; });
      state.boilers.forEach((b, i) => { if (!live.boilers || live.boilers[i]?.UA === undefined) b.UA = designState.boilers[i].UA; });
      setBoilerCount(state.n_boilers || 2, live.boilers && live.boilers.map(b => b.split));
    }

    // ---- Two-way link with the app (Streamlit component protocol) ----
    function ownState() {
      const out = {};
      Object.entries(Object.getOwnPropertyDescriptors(state)).forEach(([k, d]) => {
        if (!d.get && !['selected_eq', 'selected_pipe_tab'].includes(k)) out[k] = d.value;
      });
      return out;
    }

    // Everything the user can edit here; values this page computes or repeats are left out
    function liveSnapshot() {
      const { T_cp_in, pipe_di_mm, pipe_length_m, pipe_roughness_mm, flue_gas_k, pipes, ...out } = ownState();
      Object.entries(pipes).forEach(([k, v]) => { out['pipes.' + k] = v; });
      if (!state.flue_gas_is_manual) ['flue_gas_cp', 'flue_gas_rho', 'flue_gas_mu'].forEach(k => delete out[k]);
      if (state.flue_cp_auto) delete out.flue_gas_cp;
      ['oil_rho', 'oil_cp', 'oil_mu', 'oil_k'].forEach(k => { if (!state.oil_manual.includes(k)) delete out[k]; });
      return Object.fromEntries(Object.entries(out).map(([k, v]) => [k, JSON.stringify(v)]));
    }

    function liveDelta() {
      return Object.entries(liveSnapshot()).filter(([k, v]) => v !== liveLink.known[k]);
    }

    const toStreamlit = (type, extra) => window.parent.postMessage({ isStreamlitMessage: true, type: 'streamlit:' + type, ...extra }, '*');

    // Wait until a slider comes to rest, then send every edit the app has not confirmed yet
    function queueLiveEdit() {
      if (!liveLink.enabled || liveLink.applying) return;
      clearTimeout(liveLink.timer);
      liveLink.timer = setTimeout(() => {
        const delta = liveDelta();
        if (delta.length) {
          delta.forEach(([k, v]) => { liveLink.known[k] = v; liveLink.unconfirmed[k] = JSON.parse(v); });
          liveLink.lastId = `${liveLink.session}-${++liveLink.seq}`;
          const payload = { id: liveLink.lastId, edits: liveLink.unconfirmed };
          if (liveLink.resetDesign) {
            payload.reset_design = true;
            liveLink.resetDesign = false;
          }
          toStreamlit('setComponentValue', { dataType: 'json', value: payload });
        }
        applyFromApp();
      }, 400);
    }

    // Take over the app's values, unless the user has edits the app has not seen
    function applyFromApp() {
      const args = liveLink.args;
      if (!args) return;
      if (args.ack === liveLink.lastId && Object.keys(liveLink.unconfirmed).length) {
        liveLink.unconfirmed = {};
        liveLink.confirming = true;
        liveLink.applied = ' '; // take the app's values once more: it may have limited or refused an edit
      }
      if (Object.keys(liveLink.unconfirmed).length || (liveLink.applied && liveDelta().length)) {
        liveLink.confirming = false;
        return;
      }
      const json = JSON.stringify(args.data);
      if (json === liveLink.applied) return;
      if (!liveLink.applied) changeView.last = null; // the page's own defaults are not a "before"
      liveLink.applied = json;
      liveLink.applying = true;
      try { applyInitData(args.data); } finally { liveLink.applying = liveLink.confirming = false; }
      liveLink.known = liveSnapshot();
    }

    // Refresh the inspector; while the user is in one of its fields, update the others in place
    function refreshInspector() {
      const focused = document.activeElement;
      if (!liveLink.applying || !focused || !focused.matches('#insp_controls input')) {
        selectEquipment(state.selected_eq);
        return;
      }
      syncInspectorInputs(focused.id.replace(/^(num|rng)_/, ''));
      focused.addEventListener('blur', () => syncInspectorInputs(null), { once: true });
    }

    function syncInspectorInputs(skipKey) {
      document.querySelectorAll('#insp_controls input[id]').forEach(el => {
        const key = el.id.replace(/^(num|rng)_/, '');
        if (key === skipKey) return;
        const b = key.match(/^b([1-5])_(.+)$/);
        const p = key.match(/^pipe_([a-z_]+)_(di_mm|length_m|roughness_mm)$/);
        const boiler = b && state.boilers[b[1] - 1];
        const value = b ? (b[2] === 'm_oil' ? +(boiler.split * state.m_oil).toFixed(1) : boiler[b[2]])
          : p ? state.pipes[p[1]][p[2]] : state[key];
        if (typeof value === 'number') el.value = el.dataset.pct === 'true' ? Math.round(value * 100) : value;
      });
    }

    fillUnitSelects();
    applyInitData(initData || {});
    liveLink.known = liveSnapshot();
    if (liveLink.enabled) {
      window.addEventListener('message', (e) => {
        if (e.source !== window.parent || !e.data || e.data.type !== 'streamlit:render') return;
        liveLink.args = e.data.args;
        applyFromApp();
      });
      toStreamlit('componentReady', { apiVersion: 1 });
      toStreamlit('setFrameHeight', { height: 920 });
    }

    window.exportSimulationJSON = function() {
      const exportData = {
        meta: {
          title: "ORC & WHRU Canlı Simülasyon Veri Paketi",
          exported_at: new Date().toISOString(),
          version: "2.4.2-web"
        },
        plant_configuration: {
          n_boilers: state.n_boilers,
          whru_solver: state.whru_solver_method,
          whru_type: state.whru_exch_type,
          flue_gas: {
            preset: state.flue_gas_preset,
            basis: state.flue_gas_basis,
            composition: state.flue_gas_mix,
            cp: state.flue_gas_cp,
            rho: state.flue_gas_rho,
            mu: state.flue_gas_mu,
            k: state.flue_gas_k
          },
          thermal_oil: {
            fluid: state.oil_fluid_sel,
            m_total_kg_s: state.m_oil,
            rho: state.oil_rho,
            cp: state.oil_cp,
            pump_eff: state.pump_eff
          },
          piping_network: state.pipes,
          superheater: {
            tema: state.sh_tema_type,
            UA_kW_K: state.UA_sh,
            fouling_shell: state.sh_shell_fouling,
            fouling_tube: state.sh_tube_fouling
          },
          preheater_evaporator: {
            tema: state.st_tema_type,
            UA_kW_K: state.UA_ph,
            kettle_dome_ratio: state.st_kettle_dome_ratio,
            demister: state.st_demister_type,
            pinch_target_C: state.st_pinch_min_target
          },
          orc_power_cycle: {
            fluid: state.orc_fluid_sel,
            m_cp_kg_s: state.m_cp,
            P_evap_bar: state.P_evap_bar,
            P_cond_bar: state.P_cond_bar,
            turb_eta_is: state.turb_eta_is,
            turb_eta_gen: state.turb_eta_gen,
            subcooling_k: state.subcooling_k,
            recuperator: {
              enabled: Boolean(state.enable_recuperator),
              effectiveness: state.recup_eff
            }
          },
          condenser: {
            type: state.condenser_type,
            multizone: state.enable_multizone,
            t_subcool_C: state.t_subcool
          }
        },
        live_telemetry: window.latestCalcResult || null
      };
      const blob = new Blob([JSON.stringify(exportData, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `orc_simulasyon_${new Date().toISOString().replace(/[:.]/g, "-")}.json`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    };

    // Panel şemanın altındayken seçilen ekipmanın ayarları, şema ekrandan çıkmadan görünür alana gelsin
    function showInspector() {
      const panel = document.querySelector('.inspector-box');
      if (!panel) return;
      const rect = panel.getBoundingClientRect();
      if (rect.top > window.innerHeight * 0.72) {
        const sticky = document.querySelector('.live-sticky-top');
        const stickyBottom = sticky ? sticky.getBoundingClientRect().bottom : 0;
        const delta = Math.max(0, Math.min(rect.top - stickyBottom - 8, rect.bottom - window.innerHeight + 12));
        if (delta > 0) window.scrollBy({ top: delta, behavior: 'smooth' });
      }
    }
    const _svgEl = document.getElementById('schematic_svg');
    let _svgPan = null;
    _svgEl.addEventListener('wheel', (e) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      zoomSchematic(e.deltaY > 0 ? 1.12 : 0.89);
    }, { passive: false });
    _svgEl.addEventListener('pointerdown', (e) => {
      if (e.target.closest('.equipment-node') || _svgZoom.scale >= 0.999) return;
      _svgPan = { x: e.clientX, y: e.clientY, dx: _svgZoom.dx, dy: _svgZoom.dy };
    });
    window.addEventListener('pointermove', (e) => {
      if (!_svgPan) return;
      const r = _svgEl.getBoundingClientRect();
      if (!r.width || !r.height) return;
      _svgZoom.dx = _svgPan.dx - (e.clientX - _svgPan.x) * (_svgBaseVB[2] * _svgZoom.scale / r.width);
      _svgZoom.dy = _svgPan.dy - (e.clientY - _svgPan.y) * (_svgBaseVB[3] * _svgZoom.scale / r.height);
      applySchematicViewBox();
    });
    window.addEventListener('pointerup', () => { _svgPan = null; });
    _svgEl.addEventListener('click', (e) => {
      if (e.target.closest('.equipment-node')) showInspector();
    });

    window.selectNode = (id) => { selectEquipment(id); showInspector(); };
    window.setCondenserType = setCondenserType;
    window.setBoilerCount = setBoilerCount;
    window.changeBoilerCount = changeBoilerCount;
    window.recalculate = recalculate;
    window.applySchematicViewBox = applySchematicViewBox;
  </script>
  <script>
    __PLANT_3D_JS_PLACEHOLDER__
  </script>
</body>
</html>
"""
    from orc_3d_plant_component import get_orc_3d_plant_container_html, get_orc_3d_plant_js

    res_html = html_template.replace(
        "__INIT_DATA_PLACEHOLDER__",
        json.dumps(initial_data or {}).replace("</", "<\\/"),
    )
    res_html = res_html.replace("__OIL_TABLES__", json.dumps(_oil_tables()).replace("</", "<\\/"))
    res_html = res_html.replace("__ORC_TURB_TABLES__", json.dumps(_orc_turbine_tables()).replace("</", "<\\/"))
    res_html = res_html.replace("__LIVE_LINK__", "true" if live_link else "false")
    res_html = res_html.replace("__CONTAINER_3D_PLACEHOLDER__", get_orc_3d_plant_container_html())
    res_html = res_html.replace("__PLANT_3D_JS_PLACEHOLDER__", get_orc_3d_plant_js())
    return res_html
