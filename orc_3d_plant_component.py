"""Interactive 3D Digital Twin & Industrial Plant Visualizer for ORC & WHRU Systems.

Renders a high-fidelity WebGL 3D industrial plant scene with:
- Concrete plant slab with expansion joints, asphalt roads, marked walkways, surrounding land and plant personnel
- Individual elevated concrete pedestals/plinths under all equipment
- Structural steel pipe racks (H-beam / I-beam columns & cross-beams) and pipe shoes
- Parametric 3D equipment models:
  * 1 to 5 Dynamic WHRU Boilers with flue gas inlet ducts, flanged exhaust stacks, and rising smoke
  * Cold distribution and hot collection manifolds with vertical support columns
  * TEMA Shell & Tube Superheater (SH) with insulation cladding, elliptical heads, and saddle supports
  * TEMA Shell & Tube Preheater/Evaporator (PH) with saddles and nozzles
  * ORC Turbo-expander with spiral volute casing driving a ribbed alternator on a structural skid
  * Air-Cooled Condenser (ACC) A-frame structure with rotating 4-blade fans
  * Thermal Oil & Cyclopentane centrifugal pumps with electric motors on vibration plinths
  * 3-Way proportional bypass valve with pneumatic/electric actuator
- Traditional orthogonal industrial plant piping routes (North-South, East-West, Vertical drops/risers):
  * Composed of discrete piping elements: straight pipe spools, standard 90° elbows, flanges, and U-turn expansion loops
  * Rigorously traced from equipment outlet to destination equipment inlet
- Pipes coloured by temperature; fluid particle streams coloured by fluid and moving at the solved mass flow
- Interactive Raycaster (Hover highlight + Click to Inspect live telemetry HUD)
- Camera navigation (Orbit, Pan, Zoom) and preset angles (Isometric, Top P&ID, Front, Turbine close-up)
- Full client-side synchronization with the 2D P&ID flowsheet and thermodynamic solver
"""

from __future__ import annotations

import json
from typing import Any


def get_orc_3d_plant_container_html() -> str:
    """Return the container HTML element and toolbar for the 3D plant digital twin."""
    return """
      <!-- 3D Digital Twin Container (Toggled via View Switcher) -->
      <div id="container_3d" style="display: none; position: relative; width: 100%; height: clamp(440px, calc(100vh - 285px), 600px); background: linear-gradient(180deg, #dbeafe 0%, #eff6ff 55%, #e2e8f0 100%); border-radius: 10px; overflow: hidden; border: 1px solid #cbd5e1; box-shadow: inset 0 2px 8px rgba(15,23,42,0.08);">
        <!-- 3D Canvas Mount Point -->
        <div id="canvas_3d_mount" style="width: 100%; height: 100%; cursor: grab;"></div>

        <!-- Before/After Labels of the Last Edit -->
        <div id="labels_3d" style="position: absolute; inset: 0; z-index: 15; overflow: hidden; pointer-events: none;"></div>

        <!-- 3D Camera & View Controls Toolbar -->
        <div class="toolbar-3d" style="position: absolute; top: 12px; left: 12px; display: flex; gap: 6px; flex-wrap: wrap; z-index: 20; background: rgba(15, 23, 42, 0.88); backdrop-filter: blur(8px); padding: 6px 10px; border-radius: 8px; border: 1px solid rgba(51, 65, 85, 0.7);">
          <button type="button" class="btn-3d-cam" onclick="window.set3DCameraPreset && window.set3DCameraPreset('iso')" title="İzometrik Genel Görünüm">🎥 İzometrik</button>
          <button type="button" class="btn-3d-cam" onclick="window.set3DCameraPreset && window.set3DCameraPreset('top')" title="Üstten P&ID Plan Açısı">📐 Üstten P&ID</button>
          <button type="button" class="btn-3d-cam" onclick="window.set3DCameraPreset && window.set3DCameraPreset('front')" title="Ön Cephe (Elevation)">🏢 Ön Cephe</button>
          <button type="button" class="btn-3d-cam" onclick="window.set3DCameraPreset && window.set3DCameraPreset('turbine')" title="ORC Türbin & Jeneratör">⚡ Türbin Odak</button>
          <button type="button" class="btn-3d-cam" onclick="window.set3DCameraPreset && window.set3DCameraPreset('condenser')" title="Kondenser & Soğutma Kulesi Odak">❄️ Kondenser Odak</button>
          <button type="button" class="btn-3d-cam" onclick="window.set3DCameraPreset && window.set3DCameraPreset('units')" title="Turbo Kompresör Üniteleri">🌀 Kompresörler</button>
          <button type="button" class="btn-3d-cam" onclick="window.set3DCameraPreset && window.set3DCameraPreset('grid')" title="Trafo ve Şebeke Bağlantısı">🔌 Şebeke</button>
          <button type="button" id="btn_3d_halls" class="btn-3d-cam" onclick="window.toggle3DHalls && window.toggle3DHalls()" title="Kompresör binalarını şeffaf ya da kapalı göster">🏢 Binalar: Şeffaf</button>
          <button type="button" class="btn-3d-cam" onclick="window.reset3DCamera && window.reset3DCamera()" title="Kamerayı Varsayılana Sıfırla">🔄 Sıfırla</button>
          <button type="button" id="btn_3d_theme" class="btn-3d-cam" onclick="window.toggle3DTheme && window.toggle3DTheme()" title="Koyu / Açık 3D Tema">🌙 Koyu Tema</button>
          <span style="color:#475569; margin:0 2px;">|</span>
          <button type="button" class="btn-3d-cam" onclick="window.change3DBoilerCount && window.change3DBoilerCount(-1)" title="Atık Isı Baca Kazanı Eksilt" aria-label="Kazan eksilt">−</button>
          <span id="lbl_3d_whru_count" style="display:inline-flex; align-items:center; font-size:11.5px; font-weight:700; color:#f8fafc; padding:0 4px;">🏭 WHRU: 2 Kazan</span>
          <button type="button" class="btn-3d-cam" onclick="window.change3DBoilerCount && window.change3DBoilerCount(1)" title="Atık Isı Baca Kazanı Ekle" aria-label="Kazan ekle">+</button>
          <span style="color:#475569; margin:0 2px;">|</span>
          <button type="button" id="btn_3d_cond_air" class="btn-3d-cam" style="border-color:#38bdf8;" onclick="window.set3DCondenserType && window.set3DCondenserType('air')" title="Hava Soğutmalı Kondenser (ACC)">💨 ACC (Hava)</button>
          <button type="button" id="btn_3d_cond_water" class="btn-3d-cam" onclick="window.set3DCondenserType && window.set3DCondenserType('water')" title="Su Soğutmalı Yüzey Kondenseri & Soğutma Kulesi">💧 Kule (Su)</button>
          <select id="sel_3d_acc_look" class="btn-3d-cam" aria-label="Hava soğutucu görünüşü" title="Hava soğutucu görünüşü (hesabı değiştirmez)" onchange="window.setAccLook(this.value)">
            <option value="flat">Düz, fan altta</option>
            <option value="aframe">A tipi</option>
          </select>
          <span style="display: inline-flex; align-items: center; font-size: 11px; color: #cbd5e1; margin-left: 6px; font-weight: 500;">
            🖱️ Sol Tık: Döndür | Sağ Tık: Kaydır | Tekerlek: Zoom
          </span>
        </div>

        <!-- Legend Overlay in 3D Viewport -->
        <div style="position: absolute; bottom: 12px; left: 12px; z-index: 20; background: rgba(15, 23, 42, 0.88); backdrop-filter: blur(6px); padding: 6px 12px; border-radius: 6px; border: 1px solid rgba(51, 65, 85, 0.6); display: flex; gap: 12px; font-size: 11px; font-weight: 600; color: #e2e8f0; pointer-events: none; flex-wrap: wrap;">
          <span style="display: flex; align-items: center; gap: 5px;"><span style="width: 10px; height: 10px; border-radius: 50%; background: #ef4444; box-shadow: 0 0 6px #ef4444;"></span> <span id="leg3d_oil_hot">Sıcak Yağ İletim</span></span>
          <span style="display: flex; align-items: center; gap: 5px;"><span style="width: 10px; height: 10px; border-radius: 50%; background: #eab308; box-shadow: 0 0 6px #eab308;"></span> <span id="leg3d_oil_ret">Dönüş Yağ</span></span>
          <span style="display: flex; align-items: center; gap: 5px;"><span style="width: 10px; height: 10px; border-radius: 50%; background: #c084fc; box-shadow: 0 0 6px #c084fc;"></span> <span id="leg3d_cp_vap">Kızgın Buhar</span></span>
          <span style="display: flex; align-items: center; gap: 5px;"><span style="width: 10px; height: 10px; border-radius: 50%; background: #06b6d4; box-shadow: 0 0 6px #06b6d4;"></span> <span id="leg3d_cp_liq">Sıvı Siklopentan</span></span>
          <span style="display: flex; align-items: center; gap: 5px;"><span style="width: 10px; height: 10px; border-radius: 50%; background: #3b82f6; box-shadow: 0 0 6px #3b82f6;"></span> <span id="leg3d_coolant">Soğutma Suyu</span></span>
          <span style="display: flex; align-items: center; gap: 5px;">Boru rengi: <span id="leg3d_min">20 °C</span> <span style="width: 70px; height: 8px; border-radius: 4px; background: linear-gradient(90deg, #2563eb, #dc2626);"></span> <span id="leg3d_max">350 °C</span></span>
        </div>

        <!-- Interactive 3D Equipment Telemetry HUD Card -->
        <div id="hud_3d_card" style="display: none; position: absolute; top: 12px; right: 12px; z-index: 25; width: 270px; background: rgba(15, 23, 42, 0.94); backdrop-filter: blur(10px); border: 1px solid rgba(59, 130, 246, 0.55); border-radius: 8px; padding: 12px; box-shadow: 0 8px 24px rgba(0,0,0,0.65); color: #f8fafc; font-family: -apple-system, BlinkMacSystemFont, sans-serif;">
          <div style="display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid rgba(51, 65, 85, 0.6); padding-bottom: 6px; margin-bottom: 8px;">
            <div id="hud_3d_title" style="font-size: 13px; font-weight: 800; color: #60a5fa;">Ekipman Telemetrisi</div>
            <button type="button" onclick="document.getElementById('hud_3d_card').style.display='none'; if (window.selected3DObject && window.selected3DObject.material && window.selected3DObject.material.emissive) window.selected3DObject.material.emissive.setHex(0x000000); window.selected3DObject=null;" style="background: none; border: none; color: #94a3b8; cursor: pointer; font-size: 14px;" aria-label="Kapat">✕</button>
          </div>
          <div id="hud_3d_content" style="font-size: 11.5px; line-height: 1.6; color: #cbd5e1;"></div>
        </div>
      </div>
    """


def get_orc_3d_plant_js() -> str:
    """Return the client-side JavaScript for building, animating, and interacting with the 3D plant."""
    return """
  /* =========================================================================
   * 3D DIGITAL TWIN & INDUSTRIAL PLANT VISUALIZER (Three.js WebGL Engine)
   * ========================================================================= */
  let scene3D, camera3D, renderer3D, controls3D;
  let _plantRO3D = null;
  let is3DInitialized = false;
  let themeLights = {};
  let themeGrounds = []; // [material, light colour, dark colour]
  let walkers3D = [];
  let plant3DGroup = null;
  let boilers3D = [];
  let plinths3D = [];
  let boilerRisers3D = [];
  let places3D = []; // what stands at each boiler place: rack, header length, exhaust duct, turbo compressor, hall
  let headerEnds3D = null;
  let hallShells3D = [], hallsOpaque3D = false;
  let gasTurbines3D = [];
  let cameraPreset3D = "iso";
  let flowStreams3D = [];
  let airArrows3D = [];
  let pipeMeshes3D = [];
  let accGroup = null;
  let recupGroup = null;
  let recupPipingGroup = null;
  let waterCondenserGroup = null;
  let accFanRotors = [];
  let towerFanRotor = null;
  let coolingTowerMist = null;
  let accPipingGroup = null;
  let waterPipingGroup = null;
  let accLook = "flat"; // drawing only: "flat" = horizontal bundle, fans below; "aframe" = sloped bundles
  let accLooks3D = {};
  let raycaster3D, mouse3D;
  let interactiveObjects = [];
  let hoveredObject = null;
  let pointerDown3D = [0, 0];
  let lineMats3D = {};
  let turbineRotor = null;
  let fanRate3D = 1.0, turbineRate3D = 1.0; // 1 = the drawn speed at the flows and powers in FULL_SPEED_3D
  let changeLabels3D = [];
  const reduceMotion3D = Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  const FULL_SPEED_3D = { oil_active: 32, oil_total: 32, bypass: 32, cp: 9, coolant_water: 150, fan_kW: 130, turbine_kW: 900 };
  const TEMP_SCALE_3D = { min: 20, max: 350, cold: 0x2563eb, hot: 0xdc2626 }; // same ends as the legend bar

  /* -------------------------------------------------------------------------
   * 0. Fluid Flow View (shared by the 2D schematic and the 3D plant)
   * ------------------------------------------------------------------------- */
  const FLOW_LINES = {
    oil_sup: { fluid: "oil", flow: "oil_total", name: "Sıcak yağ, kazan çıkışı" },
    oil_sh_in: { fluid: "oil", flow: "oil_active", name: "Sıcak yağ, kızdırıcı girişi" },
    oil_mid: { fluid: "oil", flow: "oil_active", name: "Yağ, kızdırıcı çıkışı" },
    oil_ret: { fluid: "oil", flow: "oil_active", name: "Yağ, evaporatör çıkışı" },
    oil_mixed: { fluid: "oil", flow: "oil_total", name: "Kazanlara dönen yağ" },
    bypass: { fluid: "oil", flow: "bypass", name: "By-pass yağı" },
    cp_vap: { fluid: "vapour", flow: "cp", name: "Doymuş buhar" },
    cp_sup: { fluid: "vapour", flow: "cp", name: "Kızgın buhar" },
    cp_exh: { fluid: "vapour", flow: "cp", name: "Türbin egzoz buharı" },
    cp_cond: { fluid: "liquid", flow: "cp", name: "Kondensat" },
    cp_liq: { fluid: "liquid", flow: "cp", name: "Besleme sıvısı" },
    coolant: { fluid: "coolant", flow: "coolant_water", name: "Soğutucu akışkan, giriş" },
    coolant_out: { fluid: "coolant", flow: "coolant_water", name: "Soğutucu akışkan, çıkış" }
  };
  // Panel that a clicked 3D oil pipe opens
  const OIL_LINE_PANEL = { oil_sup: "pipe_supply", oil_sh_in: "pipe_supply", oil_mid: "pipe_oil_mid", oil_ret: "pipe_return", oil_mixed: "pipe_boiler_inlet", bypass: "pipe_bypass" };
  const FLUIDS = ["oil", "vapour", "liquid", "coolant"];
  let flowOff = new Set(); // fluids the user switched off

  function massFlows() {
    const res = window.latestCalcResult || {}, valve = res.valve || {};
    return { oil_active: valve.m_active_kg_s, bypass: valve.m_bypass_kg_s, oil_total: (res.pump_oil || {}).m_oil,
             cp: (res.pump_cp || {}).m_cp, coolant_water: (res.condenser || {}).m_cw_kg_s };
  }

  // 1 = the flow in FULL_SPEED_3D; also 1 while nothing is solved yet
  function flowRate(flow, flows) {
    return Number.isFinite(flows[flow]) ? Math.min(3, Math.max(0, flows[flow]) / FULL_SPEED_3D[flow]) : 1;
  }

  function refreshFlowView() {
    const flows = massFlows();
    document.querySelectorAll("#schematic_svg [data-line]").forEach(el => {
      const info = FLOW_LINES[el.dataset.line], rate = flowRate(info.flow, flows);
      el.classList.toggle("flow-off", flowOff.has(info.fluid));
      (el.matches(".pipe-flow") ? [el] : el.querySelectorAll(".pipe-flow")).forEach(p => {
        p.style.display = rate > 0.001 ? "" : "none";
        const duration = `${Math.min(12, 1.2 / Math.max(rate, 0.01)).toFixed(2)}s`;
        if (p.style.animationDuration !== duration) p.style.animationDuration = duration;
      });
    });
    document.querySelectorAll(".flow-chip").forEach(b => b.setAttribute("aria-pressed", String(!flowOff.has(b.dataset.fluid))));
    const all = document.getElementById("btn_flow_all");
    if (all) all.style.display = flowOff.size ? "" : "none";
    if (is3DInitialized) refreshFlowView3D(flows);
  }

  function refreshFlowView3D(flows) {
    if (!accGroup) return;
    const isAir = accGroup.visible;
    const lookSel = document.getElementById("sel_3d_acc_look");
    if (lookSel) lookSel.style.display = isAir ? "" : "none";
    flowStreams3D.forEach(st => {
      st.rate = flowRate(st.flow, flows);
      st.mesh.visible = st.rate > 0.001 && !flowOff.has(st.fluid) && (!st.mode || (st.mode === "air") === isAir) && (!st.look || st.look === accLook);
    });
    airArrows3D.forEach(a => { a.mesh.visible = !flowOff.has("coolant"); });
    Object.entries(lineMats3D).forEach(([line, mat]) => {
      const off = flowOff.has(FLOW_LINES[line].fluid);
      mat.transparent = off;
      mat.opacity = off ? 0.15 : 1;
    });
  }

  window.toggleFluid = function(fluid) {
    if (!flowOff.delete(fluid)) flowOff.add(fluid);
    refreshFlowView();
  };

  // Show one fluid alone; the same choice again brings the others back
  window.focusFluid = function(fluid) {
    const others = FLUIDS.filter(f => f !== fluid);
    const alone = !flowOff.has(fluid) && others.every(f => flowOff.has(f));
    flowOff = new Set(alone || !fluid ? [] : others);
    refreshFlowView();
  };

  function showFlowTip(line, x, y) {
    let tip = document.getElementById("flow_tip");
    if (!line) {
      if (tip) tip.style.display = "none";
      return;
    }
    if (!tip) {
      tip = document.createElement("div");
      tip.id = "flow_tip";
      tip.style.cssText = "position:fixed; z-index:60; pointer-events:none; padding:6px 10px; border-radius:6px; background:#0f172a; color:#f8fafc; border:1px solid #64748b; font-size:12px; line-height:1.45; white-space:pre;";
      document.body.appendChild(tip);
    }
    const res = window.latestCalcResult || {}, info = FLOW_LINES[line];
    const part = (v, digits, unit) => Number.isFinite(v) ? [`${v.toFixed(digits)} ${unit}`] : [];
    const inUnit = (v, show) => Number.isFinite(v) ? [show(v, 1)] : [];
    const values = [...inUnit(massFlows()[info.flow], uM), ...inUnit((res.lines || {})[line], uT), ...inUnit((res.lines_bar || {})[line], uP)];
    const oil = info.fluid === "oil" && res.lines && typeof lineOil === "function" ? lineOil(line) : {};
    const props = [...part(oil.rho, 0, "kg/m³"), ...part(oil.cp, 0, "J/kgK"), ...part(oil.mu * 1000, 2, "mPa·s"), ...part(oil.k, 3, "W/mK")];
    const fluidName = (res.fluids || {})[info.fluid === "vapour" || info.fluid === "liquid" ? "orc" : info.fluid];
    tip.textContent = [info.name + (fluidName ? ` (${fluidName})` : ""), values.join(" · "), props.join(" · ")].filter(Boolean).join(String.fromCharCode(10));
    tip.style.display = "block";
    tip.style.left = `${Math.max(4, Math.min(x + 14, window.innerWidth - tip.offsetWidth - 6))}px`;
    tip.style.top = `${Math.max(4, y - tip.offsetHeight - 10)}px`;
  }

  // Pipes of the 2D schematic: a wide invisible copy makes the thin lines easy to hit
  function initFlowView2D() {
    const svg = document.getElementById("schematic_svg");
    if (!svg) return;
    svg.querySelectorAll("[data-line] path.pipe-line:not(.pipe-flow), path.pipe-line[data-line]:not(.pipe-flow)").forEach(p => {
      const hit = p.cloneNode(false);
      if (p.id) hit.id = p.id + "_hit";
      hit.setAttribute("class", "pipe-hit");
      hit.removeAttribute("style");
      hit.removeAttribute("stroke-dasharray");
      p.after(hit);
    });
    const lineAt = e => {
      const el = e.target.matches("path") && e.target.closest("[data-line]");
      return el ? el.dataset.line : null;
    };
    svg.addEventListener("pointermove", e => showFlowTip(lineAt(e), e.clientX, e.clientY));
    svg.addEventListener("pointerleave", () => showFlowTip(null));
    document.addEventListener("pointerdown", () => showFlowTip(null), true); // touch has no hover to end
    svg.addEventListener("click", e => {
      const line = lineAt(e);
      if (!line) return;
      window.focusFluid(FLOW_LINES[line].fluid);
      showFlowTip(line, e.clientX, e.clientY);
    });
  }

  // Changes the drawing of the air cooler only, never the calculation
  window.setAccLook = function(look) {
    accLook = look === "aframe" ? "aframe" : "flat";
    ["flat", "aframe"].forEach(name => {
      const symbol = document.getElementById("svg_acc_" + name);
      if (symbol) symbol.style.display = name === accLook ? "" : "none";
      if (accLooks3D[name]) accLooks3D[name].visible = name === accLook;
    });
    const select = document.getElementById("sel_3d_acc_look");
    if (select) select.value = accLook;
    refreshFlowView();
    window.showPlantChange3D(window.latestPlantChange);
    const card = document.getElementById("hud_3d_card"), sel = window.selected3DObject;
    if (sel && sel.userData.type === "condenser" && card && card.style.display !== "none") show3DTelemetryHUD(sel.userData);
  };

  function init3DPlant() {
    if (is3DInitialized) return;
    const container = document.getElementById("canvas_3d_mount");
    if (!container) return;

    if (typeof THREE === "undefined") {
      console.warn("Three.js kütüphanesi yüklenemedi; 3D görünüm pasif.");
      container.innerHTML = '<div style="display:flex;align-items:center;justify-content:center;height:100%;color:#94a3b8;font-size:13px;">⚠️ 3D WebGL motoru başlatılamadı. Lütfen internet bağlantınızı kontrol ediniz.</div>';
      return;
    }

    const width = container.clientWidth || 800;
    const height = container.clientHeight || 600;

    // 1. Scene & Camera Setup (Bright Daylight / Engineering Studio Atmosphere)
    scene3D = new THREE.Scene();
    scene3D.background = new THREE.Color(0xe8f0fe);
    scene3D.fog = new THREE.FogExp2(0xe8f0fe, 0.0022);

    camera3D = new THREE.PerspectiveCamera(45, width / height, 0.5, 1200);
    camera3D.position.set(0, 52, 90);

    // 2. WebGL Renderer
    try {
      renderer3D = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
    } catch (e) {
      console.warn("WebGL renderer hatası:", e);
      container.innerHTML = '<div style="display:flex;align-items:center;justify-content:center;height:100%;color:#ef4444;font-size:13px;font-weight:600;">⚠️ Tarayıcınızda WebGL donanım hızlandırması başlatılamadı.</div>';
      return;
    }
    renderer3D.setSize(width, height);
    renderer3D.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer3D.shadowMap.enabled = true;
    renderer3D.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer3D.shadowMap.autoUpdate = false;
    renderer3D.shadowMap.needsUpdate = true;
    renderer3D.domElement.addEventListener("webglcontextlost", (e) => { e.preventDefault(); stop3DAnimation(); }, false);
    renderer3D.domElement.addEventListener("webglcontextrestored", () => { if (renderer3D) renderer3D.shadowMap.needsUpdate = true; start3DAnimation(); }, false);
    if (!window._orc3dLifecycleBound) {
      window._orc3dLifecycleBound = true;
      document.addEventListener("visibilitychange", () => {
        const box = document.getElementById("container_3d");
        if (document.hidden) stop3DAnimation();
        else if (is3DInitialized && box && box.style.display !== "none") start3DAnimation();
      });
      window.addEventListener("resize", on3DWindowResize, false);
      window.addEventListener("pagehide", () => {
        stop3DAnimation();
        if (_plantRO3D) { _plantRO3D.disconnect(); _plantRO3D = null; }
        is3DInitialized = false;
        if (renderer3D) { renderer3D.dispose(); renderer3D = null; }
      });
    }
    if (typeof THREE.ACESFilmicToneMapping !== "undefined") {
      renderer3D.toneMapping = THREE.ACESFilmicToneMapping;
      renderer3D.toneMappingExposure = 0.62; // the light rig sums to ~5, higher values clip to white
    }
    container.innerHTML = "";
    container.appendChild(renderer3D.domElement);

    // 3. OrbitControls
    if (typeof THREE.OrbitControls !== "undefined") {
      controls3D = new THREE.OrbitControls(camera3D, renderer3D.domElement);
      controls3D.enableDamping = true;
      controls3D.dampingFactor = 0.08;
      controls3D.maxPolarAngle = Math.PI / 2 - 0.03; // Don't go below ground
      controls3D.minDistance = 15;
      controls3D.maxDistance = 340;
      controls3D.addEventListener("start", () => { cameraPreset3D = null; });
      controls3D.target.set(0, 10, 0);
    }

    // 4. High-Brightness Industrial Daylight & Studio Lighting Rig
    const ambientLight = new THREE.AmbientLight(0xffffff, 1.15);
    scene3D.add(ambientLight);

    const hemiLight = new THREE.HemisphereLight(0xffffff, 0xcbd5e1, 0.95);
    hemiLight.position.set(0, 120, 0);
    scene3D.add(hemiLight);
    themeLights = { ambientLight, hemiLight };

    const sunLight = new THREE.DirectionalLight(0xfffbeb, 1.45);
    sunLight.position.set(55, 85, 50);
    sunLight.castShadow = true;
    sunLight.shadow.mapSize.width = 2048;
    sunLight.shadow.mapSize.height = 2048;
    sunLight.shadow.camera.near = 10;
    sunLight.shadow.camera.far = 260;
    scene3D.add(sunLight, sunLight.target);

    const blueFillLight = new THREE.DirectionalLight(0xe0f2fe, 0.85);
    blueFillLight.position.set(-55, 60, -45);
    scene3D.add(blueFillLight);

    const frontFillLight = new THREE.DirectionalLight(0xffffff, 0.65);
    frontFillLight.position.set(0, 45, 90);
    scene3D.add(frontFillLight);
    Object.assign(themeLights, { sunLight, blueFillLight, frontFillLight });

    // 5. Build Plant Hierarchy
    themeGrounds = [];
    boilers3D = [];
    plinths3D = [];
    boilerRisers3D = [];
    hallShells3D = [];
    gasTurbines3D = [];
    interactiveObjects = [];
    flowStreams3D = [];
    airArrows3D = [];
    pipeMeshes3D = [];
    lineMats3D = {};
    accLooks3D = {};
    siteGroup = null;
    plant3DGroup = new THREE.Group();
    scene3D.add(plant3DGroup);

    buildConcreteFoundation();
    buildPipeRacksAndSupports();
    buildPlantEquipment();
    buildCompressorUnits();
    buildSubstation();
    buildOrthogonalPipingNetwork();
    buildParticleFlowStreams();
    buildWorkers();
    plant3DGroup.traverse(o => { if (o.isMesh && o.material.userData.line) pipeMeshes3D.push(o); });

    // Sync initial WHRU boiler count with 2D schematic / initialData
    const initBoilerCount = (window.latestCalcResult && window.latestCalcResult.boilers && window.latestCalcResult.boilers.length)
      ? window.latestCalcResult.boilers.length
      : ((window.latestCalcResult && typeof window.latestCalcResult.n_boilers === "number")
        ? window.latestCalcResult.n_boilers
        : ((typeof window.currentBoilerCount === "number" && window.currentBoilerCount >= 1)
          ? window.currentBoilerCount
          : ((typeof initialData !== "undefined" && initialData && initialData.n_boilers)
            ? parseInt(initialData.n_boilers)
            : ((typeof initData !== "undefined" && initData && initData.n_boilers)
              ? parseInt(initData.n_boilers)
              : 2))));
    if (typeof window.sync3DBoilerCount === "function") {
      window.sync3DBoilerCount(initBoilerCount);
    }

    // 6. Raycaster & Mouse Interactivity
    raycaster3D = new THREE.Raycaster();
    mouse3D = new THREE.Vector2();

    renderer3D.domElement.addEventListener("mousemove", on3DMouseMove, false);
    renderer3D.domElement.addEventListener("click", on3DMouseClick, false);
    renderer3D.domElement.addEventListener("mouseleave", () => {
      showFlowTip(null);
      if (hoveredObject && hoveredObject.material && hoveredObject.material.emissive) hoveredObject.material.emissive.setHex(0x000000);
      hoveredObject = null;
    }, false);
    container.addEventListener("pointerdown", e => { pointerDown3D = [e.clientX, e.clientY]; }, true);
    if (window.ResizeObserver && container) {
      try {
        _plantRO3D = new ResizeObserver(() => on3DWindowResize());
        _plantRO3D.observe(container);
      } catch (e) { /* fallback to window resize */ }
    }

    is3DInitialized = true;
    window.setAccLook(accLook);
    window.set3DCameraPreset("iso");
    if (window.current3DTheme === "dark") window.set3DTheme("dark");
    start3DAnimation();
  }

  /* -------------------------------------------------------------------------
   * 1. Concrete Plant Slab & Equipment Foundation Plinths (Beton Kaideler)
   * ------------------------------------------------------------------------- */
  function buildConcreteFoundation() {
    // Ana Endüstriyel Zemin Plakası (Bright Light-Gray Industrial Concrete Slab)
    const slabGeo = new THREE.BoxGeometry(165, 1.2, 115);
    const slabMat = new THREE.MeshStandardMaterial({
      color: 0xb4c0cf,
      roughness: 0.85,
      metalness: 0.05,
    });
    const mainSlab = new THREE.Mesh(slabGeo, slabMat);
    mainSlab.receiveShadow = true;
    plant3DGroup.add(mainSlab);

    mainSlab3D = mainSlab;
    buildSiteMaterials(slabMat);

    // Ekipman Beton Kaideleri (Elevated Plinths / Pedestals)
    const plinthMat = new THREE.MeshStandardMaterial({
      color: 0x94a3b8,
      roughness: 0.78,
      metalness: 0.08,
    });

    // WHRU Kazan Kaideleri (1..5) - Dairesel/Pahlı Yükseltilmiş Beton Pabuçlar
    whruXCoords.forEach((x, idx) => {
      const plinthGeo = new THREE.CylinderGeometry(4.8, 5.2, 0.8, 24);
      const plinth = new THREE.Mesh(plinthGeo, plinthMat);
      plinth.position.set(x, 0.4, -18);
      plinth.receiveShadow = true;
      plinth.castShadow = true;
      plinth.userData = { boilerIndex: idx + 1 };
      plant3DGroup.add(plinth);
      plinths3D.push(plinth);
    });

    // E-101 Superheater İkiz Semer Beton Kaideleri
    [-2, 6].forEach(dx => {
      const shPad = new THREE.Mesh(new THREE.BoxGeometry(2.4, 0.9, 5.5), plinthMat);
      shPad.position.set(24 + dx, 0.45, -18);
      shPad.receiveShadow = true;
      shPad.castShadow = true;
      plant3DGroup.add(shPad);
    });

    // E-102 Evaporator / Ön Isıtıcı İkiz Kaideleri
    [-3, 5].forEach(dx => {
      const phPad = new THREE.Mesh(new THREE.BoxGeometry(2.8, 0.9, 6.5), plinthMat);
      phPad.position.set(44 + dx, 0.45, -18);
      phPad.receiveShadow = true;
      phPad.castShadow = true;
      plant3DGroup.add(phPad);
    });

    // Pompa ve Motor Ortak Titreşim Kaideleri
    const pumpPad1 = new THREE.Mesh(new THREE.BoxGeometry(5.0, 0.7, 4.0), plinthMat);
    pumpPad1.position.set(34, 0.35, -2);
    pumpPad1.receiveShadow = true;
    plant3DGroup.add(pumpPad1);

    const pumpPad2 = new THREE.Mesh(new THREE.BoxGeometry(4.5, 0.7, 3.5), plinthMat);
    pumpPad2.position.set(-15, 0.35, 12);
    pumpPad2.receiveShadow = true;
    plant3DGroup.add(pumpPad2);

    // ORC Türbin & Jeneratör Ağır Beton Temeli (Turbine Table Plinth)
    const turbPlinth = new THREE.Mesh(new THREE.BoxGeometry(16, 1.4, 9.5), plinthMat);
    turbPlinth.position.set(38, 0.7, 32);
    turbPlinth.receiveShadow = true;
    turbPlinth.castShadow = true;
    plant3DGroup.add(turbPlinth);
  }

  // Boiler places, each behind its own turbo compressor hall. With n boilers the n places nearest the oil equipment are used,
  // so the pipe rack, the halls and the west road end where the units end
  const whruXCoords = [-80, -58, -36, -14, 8];
  const UNIT_PITCH = 22;
  let unitCount3D = 4;
  const firstPlace = () => whruXCoords.length - unitCount3D;

  // Layout of the site on the slab for four units, in plant metres [x0, z0, x1, z1]; checked against the equipment footprint
  const SITE_ROADS = [
    [-77, -70, -70, 52], [61, -70, 68, 52],                        // west, east
    [-70, -70, 61, -63], [-70, 45, 61, 52], [-70, 1.7, 61, 7.7],   // north, south, between boilers and condenser
    [-480, 45, -77, 52]                                            // access road from outside
  ];
  const SITE_WALKWAYS = [
    [-70, 8.0, 61, 9.4], [-60, -6.4, 14, -5.0],                    // along the middle road, boiler front
    [-32, -5.0, -30.6, 1.7], [10, -5.0, 11.4, 1.7],                // boiler front to the crossings
    [-32, 9.4, -30.6, 45], [50, 9.4, 51.4, 45], [56, -63, 57.4, 1.7] // air cooler, turbine, evaporator
  ];
  const SITE_CROSSINGS = [-31.3, 10.7, 56.7]; // x, over the middle road
  // The west side moves with the number of units; the air cooler needs the room of three
  const siteX = x => x <= -58 ? x - UNIT_PITCH * (Math.max(3, unitCount3D) - 4) : x;
  const CABLE_TRENCH = [[46, 34.5, 60, 35.5], [59, -46, 60, 34.5], [54, -46, 59, -45]]; // generator to switchgear

  // Tileable surface: base colour, soft patches, grain. size = metres per tile
  function groundTexture(base, patches, grain, size, draw) {
    const n = 1024, c = document.createElement("canvas");
    c.width = c.height = n;
    const ctx = c.getContext("2d");
    ctx.fillStyle = base;
    ctx.fillRect(0, 0, n, n);
    for (let i = 0; i < 40; i++) {
      const r = n * (0.06 + 0.14 * Math.random()), x = Math.random() * n, y = Math.random() * n, color = patches[i % patches.length];
      [-n, 0, n].forEach(dx => [-n, 0, n].forEach(dy => { // repeated over the edges, so tiles join without a seam
        const g = ctx.createRadialGradient(x + dx, y + dy, 0, x + dx, y + dy, r);
        g.addColorStop(0, `rgba(${color}, 0.12)`);
        g.addColorStop(1, `rgba(${color}, 0)`);
        ctx.fillStyle = g;
        ctx.fillRect(x + dx - r, y + dy - r, 2 * r, 2 * r);
      }));
    }
    const img = ctx.getImageData(0, 0, n, n);
    for (let i = 0; i < img.data.length; i += 4) {
      const d = (Math.random() - 0.5) * grain;
      for (let k = 0; k < 3; k++) img.data[i + k] += d;
    }
    ctx.putImageData(img, 0, 0);
    if (draw) draw(ctx, n);
    const tex = new THREE.CanvasTexture(c);
    tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
    tex.repeat.set(1 / size, 1 / size); // the ground shapes carry metres as texture coordinates
    tex.anisotropy = Math.min(8, renderer3D.capabilities.getMaxAnisotropy());
    return tex;
  }

  // Concrete slab, asphalt roads, painted walkways and the land around the plant
  let siteMats = null, siteGroup = null, mainSlab3D = null;
  function buildSiteMaterials(slabMat) {
    const surface = (map, light, dark, roughness) => {
      const mat = new THREE.MeshStandardMaterial({ map, color: light, roughness, metalness: 0 });
      themeGrounds.push([mat, light, dark]);
      return mat;
    };
    // Cast in 5 m panels with sealed joints
    const concrete = surface(groundTexture("#c9c8c2", ["120, 116, 106", "235, 233, 226", "96, 92, 84"], 26, 20, (ctx, n) => {
      ctx.fillStyle = "rgba(70, 68, 62, 0.75)";
      [0, 1, 2, 3].forEach(i => { ctx.fillRect(i * n / 4, 0, 2, n); ctx.fillRect(0, i * n / 4, n, 2); });
    }), 0x85857f, 0x3a4048, 0.92);
    themeGrounds.push([slabMat, 0x74746f, 0x2b3037]); // its sides form the kerb

    const land = surface(groundTexture("#8b9a5e", ["92, 112, 52", "160, 150, 98", "70, 92, 44"], 44, 14), 0x656c4a, 0x1c2620, 1);

    const asphalt = surface(groundTexture("#5b5d60", ["40, 41, 44", "120, 121, 122"], 46, 6), 0x4c4e52, 0x30343a, 0.95);
    const gravel = surface(groundTexture("#8d8b86", ["70, 68, 64", "170, 168, 160"], 90, 4), 0x7d7d78, 0x3b4047, 1);
    const paint = (light, dark) => surface(null, light, dark, 0.8);
    siteMats = { concrete, land, asphalt, gravel, white: paint(0xc4c4be, 0x9aa0a6), yellow: paint(0xc48a00, 0xa07a08), green: paint(0x1c5434, 0x24503a), cover: paint(0x3a3d40, 0x59616b) };
  }

  function buildSiteGround() {
    const { concrete, land, asphalt, gravel, white, yellow, green, cover } = siteMats;
    const kit = partKit();
    const shape = pts => new THREE.ShapeGeometry(new THREE.Shape(pts.map(([x, z]) => new THREE.Vector2(x, -z)))).rotateX(-Math.PI / 2);
    const rect = ([x0, z0, x1, z1], mat, y) => kit.add(shape([[x0, z1], [x1, z1], [x1, z0], [x0, z0]]), mat, 0, y, 0);
    const west = siteX(-85.5), roads = SITE_ROADS.map(([x0, z0, x1, z1]) => [siteX(x0), z0, siteX(x1), z1]);
    mainSlab3D.scale.set((82.5 - west) / 165, 1, 141 / 115);
    mainSlab3D.position.set((82.5 + west) / 2, -0.6, -13);
    rect([west, -83.5, 82.5, 57.5], concrete, 0.01);
    rect([-900, -900, 900, 900], land, -0.25);
    rect(SUBSTATION, gravel, 0.02);
    roads.forEach(r => rect(r, asphalt, 0.03));
    // Rounded inner corners where the roads meet
    [[siteX(-70), 1, [[-63, 1], [1.7, -1], [7.7, 1], [45, -1]]], [61, -1, [[-63, 1], [1.7, -1], [7.7, 1], [45, -1]]]].forEach(([x, sx, corners]) => {
      corners.forEach(([z, sz]) => {
        const r = 3, arc = [];
        for (let i = 0; i <= 8; i++) {
          const a = Math.PI / 2 * i / 8;
          arc.push([x + sx * r * (1 - Math.sin(a)), z + sz * r * (1 - Math.cos(a))]);
        }
        kit.add(shape([[x, z], ...arc]), asphalt, 0, 0.032, 0);
      });
    });

    const strip = (x0, z0, x1, z1, mat, y) => rect([Math.min(x0, x1), Math.min(z0, z1), Math.max(x0, x1), Math.max(z0, z1)], mat, y);
    const atCrossing = x => SITE_CROSSINGS.some(cx => Math.abs(x - cx) < 4);
    roads.forEach(([x0, z0, x1, z1], i) => {
      const alongX = x1 - x0 > z1 - z0, a0 = alongX ? Math.max(x0, -200) : z0, a1 = alongX ? x1 : z1, mid = alongX ? (z0 + z1) / 2 : (x0 + x1) / 2;
      for (let a = a0 + 5; a < a1 - 6; a += 7) { // dashed centre line, left out at the crossings
        if (i === 4 && atCrossing(a + 1.5)) continue;
        if (alongX) strip(a, mid - 0.09, a + 3, mid + 0.09, white, 0.045);
        else strip(mid - 0.09, a, mid + 0.09, a + 3, white, 0.045);
      }
    });
    SITE_CROSSINGS.forEach(x => {
      for (let z = 2.1; z < 7.4; z += 1.0) strip(x - 1.5, z, x + 1.5, z + 0.5, white, 0.05);
    });
    SITE_WALKWAYS.map(([x0, z0, x1, z1]) => [siteX(x0), z0, x1, z1]).forEach(([x0, z0, x1, z1]) => {
      strip(x0, z0, x1, z1, green, 0.03);
      if (x1 - x0 > z1 - z0) [z0, z1 - 0.12].forEach(z => strip(x0, z, x1, z + 0.12, yellow, 0.04));
      else [x0, x1 - 0.12].forEach(x => strip(x, z0, x + 0.12, z1, yellow, 0.04));
    });

    // Covered cable trench from the generator to the switchgear room
    CABLE_TRENCH.forEach(([x0, z0, x1, z1]) => {
      strip(x0, z0, x1, z1, cover, 0.06);
      const alongX = x1 - x0 > z1 - z0;
      for (let a = alongX ? x0 : z0; a < (alongX ? x1 : z1); a += 1.2) alongX ? strip(a, z0, a + 0.05, z1, white, 0.065) : strip(x0, a, x1, a + 0.05, white, 0.065);
    });

    if (siteGroup) {
      plant3DGroup.remove(siteGroup);
      siteGroup.children.forEach(m => m.geometry.dispose());
    }
    siteGroup = kit.bake();
    siteGroup.children.forEach(m => { m.castShadow = false; });
    plant3DGroup.add(siteGroup);
  }

  /* -------------------------------------------------------------------------
   * 1b. Plant Personnel (drawing only: no effect on the calculation)
   * ------------------------------------------------------------------------- */
  // Rounds on the walkways [x, z]; each worker walks to the end and back
  const WORKER_ROUNDS = [
    [[-60, 8.7], [58, 8.7]],
    [[-31.3, 43], [-31.3, -5.7], [10.7, -5.7], [10.7, 8.7]],
    [[50.7, 43], [50.7, 8.7], [56.7, 8.7], [56.7, -60]],
    [[-58, -5.7], [12, -5.7]]
  ];
  // Workers at the equipment: x, z, the point they look at, tablet in hand
  const WORKERS_AT_WORK = [
    [38.2, -1.4, 34, -2, true], [40, -10.8, 44, -18, true], [-19.8, 12, -15, 12, true], [2.6, -4.2, 8, -12, false],
    [-28.4, 31, -20, 32, false], [48.6, 30, 48.6, 31.4, true], [48.6, 31.4, 48.6, 30, false],
    [43, -31, 42, -42, true], [17.6, -35, 17.5, -39, false]
  ];

  // One person, about 1.8 m tall; colours are baked into the vertices so all share one material
  function buildWorker(vest, helmet, mat) {
    const part = pieces => {
      const kit = partKit(), colors = [];
      pieces.forEach(([geo, color, x, y, z]) => {
        const c = new THREE.Color(color), n = (geo.index || geo.attributes.position).count;
        for (let i = 0; i < n; i++) colors.push(c.r, c.g, c.b);
        kit.add(geo, mat, x, y, z);
      });
      const mesh = kit.bake().children[0];
      mesh.geometry.setAttribute("color", new THREE.Float32BufferAttribute(colors, 3));
      return mesh;
    };
    const cyl = (r1, r2, h, flat) => new THREE.CylinderGeometry(r1, r2, h, 12).scale(1, 1, flat || 1);
    const navy = 0x1e2f4d, skin = 0xc68a63, reflective = 0xe5e7eb, boot = 0x17191d;
    const worker = new THREE.Group();
    worker.add(part([
      [cyl(0.17, 0.17, 0.18, 0.7), navy, 0, 0.93, 0],
      [cyl(0.21, 0.18, 0.5, 0.65), vest, 0, 1.24, 0],
      [cyl(0.2, 0.2, 0.05, 0.66), reflective, 0, 1.1, 0],
      [cyl(0.212, 0.212, 0.05, 0.66), reflective, 0, 1.27, 0],
      [cyl(0.055, 0.06, 0.1), skin, 0, 1.52, 0],
      [new THREE.SphereGeometry(0.11, 14, 10).scale(0.92, 1.1, 1), skin, 0, 1.64, 0],
      [new THREE.SphereGeometry(0.145, 14, 7, 0, 2 * Math.PI, 0, Math.PI / 2), helmet, 0, 1.67, 0],
      [cyl(0.17, 0.17, 0.02, 1.15), helmet, 0, 1.675, 0.02]
    ]));
    const limb = (pieces, x, y) => {
      const mesh = part(pieces);
      mesh.position.set(x, y, 0);
      worker.add(mesh);
      return mesh;
    };
    const leg = [[cyl(0.085, 0.065, 0.8), navy, 0, -0.42, 0], [new THREE.BoxGeometry(0.11, 0.1, 0.27), boot, 0, -0.85, 0.05]];
    const arm = [[cyl(0.06, 0.045, 0.55), vest, 0, -0.26, 0], [new THREE.SphereGeometry(0.05, 8, 6), skin, 0, -0.56, 0]];
    worker.userData.limbs = [limb(leg, -0.1, 0.9), limb(leg, 0.1, 0.9), limb(arm, 0.26, 1.44), limb(arm, -0.26, 1.44)];
    return worker;
  }

  function buildWorkers() {
    walkers3D = [];
    const mat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.75, metalness: 0 });
    const screen = new THREE.MeshStandardMaterial({ color: 0x111827, roughness: 0.3 });
    const vests = [0xf97316, 0xd9e021], helmets = [0xf8fafc, 0xfacc15, 0x2563eb];
    const crew = new THREE.Group();
    WORKERS_AT_WORK.forEach(([x, z, lookX, lookZ, tablet], i) => {
      const w = buildWorker(vests[i % 2], helmets[i % 3], mat), arms = w.userData.limbs.slice(2);
      w.position.set(x, 0.03, z);
      w.rotation.y = Math.atan2(lookX - x, lookZ - z);
      if (tablet) {
        arms.forEach(a => { a.rotation.x = -1.05; });
        const pad = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.03, 0.28), screen);
        pad.position.set(0, 1.2, 0.5);
        pad.rotation.x = 0.5;
        w.add(pad);
      } else arms[0].rotation.x = -1.3; // pointing at the equipment
      crew.add(w);
    });
    WORKER_ROUNDS.forEach((path, i) => {
      const w = buildWorker(vests[(i + 1) % 2], helmets[(i + 1) % 3], mat);
      crew.add(w);
      walkers3D.push({ mesh: w, path, start: 0.25 + 0.4 * i });
    });
    plant3DGroup.add(crew);
  }

  function layWalkerRounds() {
    walkers3D.forEach(w => {
      const path = w.path.map(([x, z]) => [siteX(x), z]);
      w.legs = path.slice(1).map((to, k) => ({ from: path[k], to, len: Math.hypot(to[0] - path[k][0], to[1] - path[k][1]) }));
      w.length = w.legs.reduce((sum, l) => sum + l.len, 0);
      w.at = w.length * w.start;
      placeWalker(w);
    });
  }

  function placeWalker(w) {
    const back = w.at % (2 * w.length) > w.length;
    let d = w.at % (2 * w.length);
    if (back) d = 2 * w.length - d;
    let leg = w.legs[0];
    for (leg of w.legs) {
      if (d <= leg.len) break;
      d -= leg.len;
    }
    const k = Math.min(1, d / leg.len), dir = back ? -1 : 1, dx = leg.to[0] - leg.from[0], dz = leg.to[1] - leg.from[1];
    w.mesh.position.set(leg.from[0] + k * dx, 0.05, leg.from[1] + k * dz);
    w.mesh.rotation.y = Math.atan2(dir * dx, dir * dz);
    const swing = 0.5 * Math.sin(w.at * 2 * Math.PI / 1.5); // one pair of steps every 1.5 m
    w.mesh.userData.limbs.forEach((limb, i) => { limb.rotation.x = (i % 2 ? -1 : 1) * swing * (i < 2 ? 1 : 0.7); });
  }

  /* -------------------------------------------------------------------------
   * 2. Structural Steel Pipe Racks & Supports (Boru Köprüleri ve Mesnetler)
   * ------------------------------------------------------------------------- */
  function buildPipeRacksAndSupports() {
    const steelMat = new THREE.MeshStandardMaterial({
      color: 0x475569,
      metalness: 0.35,
      roughness: 0.40,
    });

    // Pipe Rack 1: WHRU Kazanları Önünde Boylu Boyunca Uzanan Çelik Boru Köprüsü (her ünite yerinde iki çerçeve)
    const rackXPositions = [-87.5, -72.5, -65.5, -50.5, -43.5, -28.5, -21.5, -6.5, 0.5, 13.5]; // either side of each boiler, clear of its platforms
    places3D = whruXCoords.map(() => {
      const place = new THREE.Group();
      plant3DGroup.add(place);
      return place;
    });
    rackXPositions.forEach((rx, i) => {
      const place = places3D[Math.floor(i / 2)];
      // Dikey H-Kolonlar (Vertical Columns)
      [-26, -10].forEach(rz => {
        const col = new THREE.Mesh(new THREE.BoxGeometry(0.5, 12.0, 0.5), steelMat);
        col.position.set(rx, 6.0, rz);
        col.castShadow = true;
        place.add(col);
      });

      // Yatay I-Kiriş Taşıyıcı Traversler (Horizontal Transom Beams)
      const beamLow = new THREE.Mesh(new THREE.BoxGeometry(0.4, 0.5, 16.5), steelMat);
      beamLow.position.set(rx, 4.2, -18);
      place.add(beamLow);

      const beamHigh = new THREE.Mesh(new THREE.BoxGeometry(0.4, 0.5, 16.5), steelMat);
      beamHigh.position.set(rx, 11.2, -18);
      place.add(beamHigh);

      // Boru Pabuçları (Pipe Shoes)
      const shoe1 = new THREE.Mesh(new THREE.BoxGeometry(0.6, 0.25, 0.7), steelMat);
      shoe1.position.set(rx, 4.45, -24);
      place.add(shoe1);

      const shoe2 = new THREE.Mesh(new THREE.BoxGeometry(0.6, 0.25, 0.7), steelMat);
      shoe2.position.set(rx, 11.45, -12);
      place.add(shoe2);
    });

    // Boyuna Bağlantı Kirişleri (Longitudinal Stringers)
    [-26, -10].forEach(rz => {
      places3D.forEach((place, i) => {
        const x0 = rackXPositions[2 * i], x1 = i < 4 ? rackXPositions[2 * i + 2] : rackXPositions[9];
        const longBeam = new THREE.Mesh(new THREE.BoxGeometry(x1 - x0, 0.45, 0.45), steelMat);
        longBeam.position.set((x0 + x1) / 2, 11.2, rz);
        place.add(longBeam);
      });
    });

    // Intermediate Pipe Rack: Kuzey-Güney Ana Buhar Köprüsü (x = 26.0 hattını iki yandan destekleyen portal)
    [0, 10, 22].forEach(pz => {
      [24.0, 28.0].forEach(px => {
        const midCol = new THREE.Mesh(new THREE.BoxGeometry(0.45, 11.4, 0.45), steelMat);
        midCol.position.set(px, 5.7, pz);
        plant3DGroup.add(midCol);
      });
      // Transverse Portal Beam supporting x = 26.0, y = 11.8 vapor line from underneath
      const crossBeam = new THREE.Mesh(new THREE.BoxGeometry(4.6, 0.45, 0.45), steelMat);
      crossBeam.position.set(26.0, 11.15, pz);
      plant3DGroup.add(crossBeam);

      const vapShoe = new THREE.Mesh(new THREE.BoxGeometry(0.6, 0.22, 0.6), steelMat);
      vapShoe.position.set(26.0, 11.38, pz);
      plant3DGroup.add(vapShoe);
    });
  }

  // Horizontal bundle, forced draft: 3 bays with 2 fans each, tubes along z.
  // shortcut: bay, fan and row counts are typical values, set them from the plant's layout drawing when it is available
  function buildFlatAirCooler(data, gantryMat, yellowMat, steelMat, stainlessMat, motorMat) {
    const g = new THREE.Group();
    const plateMat = new THREE.MeshStandardMaterial({ color: 0xc3ccd6, metalness: 0.35, roughness: 0.5, side: THREE.DoubleSide });
    const galvMat = new THREE.MeshStandardMaterial({ color: 0xa8b3c0, metalness: 0.45, roughness: 0.42 });
    const ringMat = new THREE.MeshStandardMaterial({ color: 0xf59e0b, metalness: 0.20, roughness: 0.45, side: THREE.DoubleSide });
    const bladeMat = new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.35, side: THREE.DoubleSide });
    const V = (x, y, z) => new THREE.Vector3(x, y, z);
    const turn = { x: [0, 0, Math.PI / 2], y: [0, 0, 0], z: [Math.PI / 2, 0, 0] };
    const add = (geo, mat, x, y, z, axis) => {
      const m = new THREE.Mesh(geo, mat);
      m.position.set(x, y, z);
      m.rotation.set(...turn[axis || "y"]);
      m.castShadow = m.receiveShadow = true;
      g.add(m);
      return m;
    };
    const box = (w, h, d, mat, x, y, z) => add(new THREE.BoxGeometry(w, h, d), mat, x, y, z);
    const rod = (radius, len, mat, x, y, z, axis) => add(new THREE.CylinderGeometry(radius, radius, len, 20), mat, x, y, z, axis);
    // The same part at many places in one draw call
    const many = (geo, mat, places, axis) => {
      const mesh = new THREE.InstancedMesh(geo, mat, places.length), q = new THREE.Quaternion().setFromEuler(new THREE.Euler(...turn[axis || "y"]));
      places.forEach((p, i) => mesh.setMatrixAt(i, new THREE.Matrix4().compose(V(...p), q, V(1, 1, 1))));
      mesh.castShadow = mesh.receiveShadow = true;
      g.add(mesh);
    };
    const brace = (a, b) => {
      const d = b.clone().sub(a), m = rod(0.07, d.length(), gantryMat, 0, 0, 0);
      m.position.copy(a).add(b).multiplyScalar(0.5);
      m.quaternion.setFromUnitVectors(V(0, 1, 0), d.normalize());
    };
    const bays = [-10, 0, 10], ends = [-1, 1];

    // Steel structure: H columns, beams, wind bracing
    const columns = [-15, -5, 5, 15].flatMap(x => [[x, -6], [x, 6]]);
    many(new THREE.BoxGeometry(1.3, 0.5, 1.3), plateMat, columns.map(([x, z]) => [x, 0.25, z]));
    many(new THREE.BoxGeometry(0.42, 5.3, 0.06), gantryMat, columns.flatMap(([x, z]) => [[x, 3.1, z - 0.2], [x, 3.1, z + 0.2]]));
    many(new THREE.BoxGeometry(0.06, 5.3, 0.4), gantryMat, columns.map(([x, z]) => [x, 3.1, z]));
    many(new THREE.BoxGeometry(0.4, 0.46, 12.4), gantryMat, [-15, -5, 5, 15].map(x => [x, 5.6, 0]));
    many(new THREE.BoxGeometry(30.4, 0.46, 0.4), gantryMat, [[0, 5.6, -6], [0, 5.6, 6]]);
    [-6, 6].forEach(z => [[-15, -5], [5, 15]].forEach(([a, b]) => {
      brace(V(a, 0.6, z), V(b, 5.3, z));
      brace(V(b, 0.6, z), V(a, 5.3, z));
    }));

    // Fin pattern along the tubes
    const c = document.createElement("canvas");
    c.width = 64;
    c.height = 8;
    const p = c.getContext("2d");
    p.fillStyle = "#e8edf2";
    p.fillRect(0, 0, 64, 8);
    p.fillStyle = "#6f7d8c";
    for (let i = 0; i < 64; i += 8) p.fillRect(i, 0, 3, 8);
    const fins = new THREE.CanvasTexture(c);
    fins.wrapS = fins.wrapT = THREE.RepeatWrapping;
    fins.rotation = Math.PI / 2;
    fins.repeat.set(9, 1);
    fins.anisotropy = 8;
    const finMat = new THREE.MeshStandardMaterial({ map: fins, metalness: 0.45, roughness: 0.4 });

    const floorShape = new THREE.Shape([[-4.8, -5.6], [4.8, -5.6], [4.8, 5.6], [-4.8, 5.6]].map(([x, y]) => new THREE.Vector2(x, y)));
    [-2.8, 2.8].forEach(y => {
      const hole = new THREE.Path();
      hole.absarc(0, y, 2.45, 0, Math.PI * 2);
      floorShape.holes.push(hole);
    });
    const floorGeo = new THREE.ShapeGeometry(floorShape, 32).rotateX(-Math.PI / 2);
    const bellGeo = new THREE.LatheGeometry([[2.95, 0], [2.65, 0.15], [2.5, 0.4], [2.45, 0.8], [2.45, 1.3]].map(([x, y]) => new THREE.Vector2(x, y)), 40);
    const bladeShape = new THREE.Shape([[0.3, -0.16], [0.9, -0.42], [2.35, -0.26], [2.35, 0.2], [0.9, 0.34], [0.3, 0.16]].map(([x, y]) => new THREE.Vector2(x, y)));
    const bladeGeo = new THREE.ExtrudeGeometry(bladeShape, { depth: 0.05, bevelEnabled: false }).rotateX(-Math.PI / 2 + 0.35);

    bays.forEach(bx => {
      // Plenum: fan floor and stiffened side walls
      add(floorGeo, plateMat, bx, 5.86, 0);
      ends.forEach(e => {
        box(9.6, 2.2, 0.08, plateMat, bx, 6.95, e * 5.6);
        box(0.08, 2.2, 11.2, plateMat, bx + e * 4.8, 6.95, 0);
        box(0.14, 1.5, 11.6, galvMat, bx + e * 4.7, 8.8, 0);
        box(9.4, 1.6, 0.7, steelMat, bx, 8.85, e * 6.0); // header box
      });
      // Fans, fan rings and motors below the bundle
      [-2.8, 2.8].forEach(z => {
        add(bellGeo, ringMat, bx, 4.6, z);
        box(9.6, 0.16, 0.3, gantryMat, bx, 4.25, z);
        rod(0.42, 1.0, motorMat, bx, 3.65, z);
        const rotor = new THREE.Group();
        rotor.position.set(bx, 5.25, z);
        rotor.add(new THREE.Mesh(new THREE.CylinderGeometry(0.38, 0.38, 0.35, 20), galvMat));
        const blades = new THREE.InstancedMesh(bladeGeo, bladeMat, 6);
        for (let i = 0; i < 6; i++) blades.setMatrixAt(i, new THREE.Matrix4().makeRotationY(i * Math.PI / 3));
        rotor.add(blades);
        g.add(rotor);
        accFanRotors.push(rotor);
      });
    });
    many(new THREE.BoxGeometry(0.12, 1.4, 0.12), gantryMat, bays.flatMap(x => ends.flatMap(e => [[x + e * 4.75, 4.9, -2.8], [x + e * 4.75, 4.9, 2.8]])));
    many(new THREE.BoxGeometry(0.12, 2.2, 0.1), galvMat, bays.flatMap(x => [-4, -2, 0, 2, 4].flatMap(d => ends.map(e => [x + d, 6.95, e * 5.68]))));
    many(new THREE.BoxGeometry(9.3, 0.1, 0.16), galvMat, bays.flatMap(x => [-2.8, 0, 2.8].map(z => [x, 9.78, z])));

    // Bundle: 4 staggered rows of finned tubes, header plugs opposite the tubes
    const row17 = [...Array(17).keys()], plugs = [...Array(12).keys()];
    many(new THREE.CylinderGeometry(0.235, 0.235, 11.2, 12), finMat,
         bays.flatMap(x => [0, 1, 2, 3].flatMap(k => row17.map(i => [x - 4.4 + i * 0.54 + (k % 2) * 0.2, 8.3 + k * 0.4, 0]))), "z");
    many(new THREE.CylinderGeometry(0.09, 0.09, 0.12, 10), stainlessMat,
         bays.flatMap(x => ends.flatMap(e => plugs.flatMap(i => [0, 1, 2].map(k => [x - 4.1 + i * 0.75, 8.4 + k * 0.45, e * 6.4])))), "z");

    // Every bay has its own inlet and outlet header, fed by a manifold beside the unit; nothing passes over the bundle
    const ball = (radius, line, x, y, z) => add(new THREE.SphereGeometry(radius, 20, 14), pipeMat(line), x, y, z);
    const header = (radius, len, line, x, y, z) => {
      rod(radius, len, pipeMat(line), x, y, z, "x");
      ends.forEach(e => ball(radius, line, x + e * len / 2, y, z));
    };
    const nozzles = bays.flatMap(x => [-3, 0, 3].map(d => x + d));
    bays.forEach(x => {
      header(0.5, 7.4, "cp_exh", x, 8.85, -7.7);
      header(0.24, 7.4, "cp_cond", x, 7.5, 6.3);
    });
    many(new THREE.CylinderGeometry(0.3, 0.3, 1.3, 20), pipeMat("cp_exh"), nozzles.map(x => [x, 8.85, -7.0]), "z");
    many(new THREE.CylinderGeometry(0.46, 0.46, 0.14, 20), steelMat, nozzles.map(x => [x, 8.85, -6.5]), "z");
    many(new THREE.CylinderGeometry(0.42, 0.42, 1.9, 20), pipeMat("cp_exh"), bays.map(x => [x, 7.9, -7.7]));
    many(new THREE.CylinderGeometry(0.14, 0.14, 0.6, 16), pipeMat("cp_cond"), nozzles.map(x => [x, 7.8, 6.3]));
    many(new THREE.CylinderGeometry(0.2, 0.2, 1.1, 16), pipeMat("cp_cond"), bays.map(x => [x, 6.95, 6.3]));
    // Vapour manifold on brackets, then the condensate manifold
    rod(0.7, 28, pipeMat("cp_exh"), 4, 6.7, -7.7, "x");
    ball(0.7, "cp_exh", -10, 6.7, -7.7);
    many(new THREE.BoxGeometry(0.3, 0.3, 2.6), gantryMat, [-5, 5, 15].map(x => [x, 5.85, -7.3]));
    rod(0.35, 26.6, pipeMat("cp_cond"), -3.3, 6.4, 6.3, "x");
    ball(0.35, "cp_cond", 10, 6.4, 6.3);
    ball(0.35, "cp_cond", -16.6, 6.4, 6.3);
    rod(0.35, 0.5, pipeMat("cp_cond"), -16.6, 6.4, 6.05, "z");
    ball(0.35, "cp_cond", -16.6, 6.4, 5.8);
    rod(0.35, 1.1, pipeMat("cp_cond"), -16.6, 5.85, 5.8);

    // Header walkway, handrail and ladder
    const posts = [...Array(13).keys()].map(i => -15 + i * 2.5);
    box(31, 0.1, 1.5, galvMat, 0, 7.4, 7.6);
    posts.forEach(x => brace(V(x, 5.8, 6.2), V(x, 7.35, 8.2)));
    many(new THREE.CylinderGeometry(0.05, 0.05, 1.1, 8), yellowMat, posts.map(x => [x, 7.95, 8.3]));
    many(new THREE.CylinderGeometry(0.05, 0.05, 30.5, 8), yellowMat, [[0, 8.0, 8.3], [0, 8.5, 8.3]], "x");
    many(new THREE.CylinderGeometry(0.05, 0.05, 8.4, 8), yellowMat, [[15.9, 4.3, 7.3], [15.9, 4.3, 7.9]]);
    many(new THREE.CylinderGeometry(0.035, 0.035, 0.6, 8), yellowMat, [...Array(17).keys()].map(i => [15.9, 0.5 + i * 0.45, 7.6]), "z");

    // Not drawn; takes the mouse and carries the change label for the whole unit
    const hull = new THREE.Mesh(new THREE.BoxGeometry(30, 6, 12.8), new THREE.MeshBasicMaterial({ visible: false }));
    hull.position.set(0, 6.9, 0);
    hull.userData = data;
    g.add(hull);
    interactiveObjects.push(hull);
    return g;
  }

  // Cooling air: blue arrows into the fans, red arrows out of the bundle
  function addAirArrows(group, fans, reach, hotFrom) {
    const spots = fans.flatMap(([x, z]) => [...Array(7).keys()].map(i => [x + Math.sin(i * 2.4) * reach, z + Math.cos(i * 2.4) * reach, (i * 0.37) % 1]));
    [[0x2563eb, 0.8, 3.6], [0xdc2626, hotFrom, hotFrom + 4.2]].forEach(([color, y0, y1]) => {
      const mesh = new THREE.InstancedMesh(new THREE.ConeGeometry(0.3, 0.95, 10), new THREE.MeshBasicMaterial({ color, toneMapped: false }), spots.length);
      mesh.frustumCulled = false;
      group.add(mesh);
      const arrows = { mesh, spots, y0, y1, progress: 0 };
      airArrows3D.push(arrows);
      placeAirArrows(arrows);
    });
  }

  function placeAirArrows(a) {
    const m = new THREE.Matrix4();
    a.spots.forEach(([x, z, phase], i) => a.mesh.setMatrixAt(i, m.makeTranslation(x, a.y0 + (a.y1 - a.y0) * ((phase + a.progress) % 1), z)));
    a.mesh.instanceMatrix.needsUpdate = true;
  }

  // One material per pipe run, coloured by the run's temperature in updatePlant3D
  function pipeMat(line) {
    if (!lineMats3D[line]) {
      lineMats3D[line] = new THREE.MeshStandardMaterial({ color: 0x94a3b8, metalness: 0.30, roughness: 0.32 });
      lineMats3D[line].userData.line = line;
    }
    return lineMats3D[line];
  }

  // Collects many small parts and draws them as one mesh per material
  function partKit() {
    const turn = { x: [0, 0, Math.PI / 2], y: [0, 0, 0], z: [Math.PI / 2, 0, 0] }, byMat = new Map();
    const kit = {
      add(geo, mat, x, y, z, axis) {
        const g = geo.index ? geo.toNonIndexed() : geo.clone();
        g.applyMatrix4(new THREE.Matrix4().makeRotationFromEuler(new THREE.Euler(...turn[axis || "y"])).setPosition(x, y, z));
        if (!byMat.has(mat)) byMat.set(mat, []);
        byMat.get(mat).push(g);
      },
      box(w, h, d, mat, x, y, z) { kit.add(new THREE.BoxGeometry(w, h, d), mat, x, y, z); },
      rod(r, len, mat, x, y, z, axis) { kit.add(new THREE.CylinderGeometry(r, r, len, r > 1 ? 40 : r > 0.2 ? 20 : 8), mat, x, y, z, axis); },
      // n bolts on a circle of radius r around the axis
      bolts(r, n, mat, x, y, z, axis, size, len) {
        for (let i = 0; i < n; i++) {
          const a = r * Math.cos(2 * Math.PI * i / n), b = r * Math.sin(2 * Math.PI * i / n);
          const [dx, dy, dz] = axis === "x" ? [0, a, b] : axis === "z" ? [a, b, 0] : [a, 0, b];
          kit.add(new THREE.CylinderGeometry(size, size, len || 0.35, 6), mat, x + dx, y + dy, z + dz, axis);
        }
      },
      // Caged ladder on the west side of a round body
      ladder(x, z, y0, y1) {
        const steel = kit.ladderMat || (kit.ladderMat = new THREE.MeshStandardMaterial({ color: 0xeab308, metalness: 0.20, roughness: 0.45 }));
        [-0.28, 0.28].forEach(d => kit.rod(0.045, y1 - y0, steel, x, (y0 + y1) / 2, z + d));
        for (let y = y0 + 0.3; y < y1; y += 0.4) kit.rod(0.03, 0.56, steel, x, y, z, "z");
        const hoop = new THREE.TorusGeometry(0.42, 0.03, 5, 10, Math.PI).rotateX(Math.PI / 2).rotateY(-Math.PI / 2);
        for (let y = y0 + 2.2; y < y1; y += 1.0) kit.add(hoop, steel, x, y, z);
        if (y1 - y0 > 2.6) [-0.3, 0, 0.3].forEach(d => kit.rod(0.025, y1 - y0 - 2.2, steel, x - Math.sqrt(0.176 - d * d), (y0 + 2.2 + y1) / 2, z + d));
      },
      bake() {
        const out = new THREE.Group();
        byMat.forEach((geos, mat) => {
          const merged = new THREE.BufferGeometry();
          [["position", 3], ["normal", 3], ["uv", 2]].forEach(([name, size]) => {
            const data = new Float32Array(geos.reduce((n, g) => n + g.attributes[name].array.length, 0));
            let at = 0;
            geos.forEach(g => { data.set(g.attributes[name].array, at); at += g.attributes[name].array.length; });
            merged.setAttribute(name, new THREE.BufferAttribute(data, size));
          });
          const mesh = new THREE.Mesh(merged, mat);
          mesh.castShadow = mesh.receiveShadow = true;
          out.add(mesh);
        });
        return out;
      }
    };
    return kit;
  }

  /* -------------------------------------------------------------------------
   * 3b. Turbo Compressor Units, Halls and Grid Connection (drawing only)
   * ------------------------------------------------------------------------- */
  // Round bar between two points [x, y, z]
  function strut(kit, a, b, r, mat) {
    const from = new THREE.Vector3(...a), dir = new THREE.Vector3(...b).sub(from), len = dir.length();
    const geo = new THREE.CylinderGeometry(r, r, len, 6).applyMatrix4(new THREE.Matrix4().makeRotationFromQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.normalize())));
    kit.add(geo, mat, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2);
  }

  // Gas turbine driving a pipeline gas compressor; its exhaust feeds the boiler in front of the hall. x from the boiler axis, z in plant metres
  function buildCompressorUnits() {
    const std = (color, metalness, roughness) => new THREE.MeshStandardMaterial({ color, metalness, roughness });
    const clad = std(0xd5dce3, 0.40, 0.42), steel = std(0x64748b, 0.35, 0.40), dark = std(0x1e293b, 0.05, 0.85), blue = std(0x0369a1, 0.30, 0.40);
    const bright = std(0xf1f5f9, 0.35, 0.28), hot = std(0x8a7f76, 0.40, 0.45), gasYellow = std(0xeab308, 0.20, 0.45), green = std(0x15803d, 0.25, 0.45), floor = std(0x8b929a, 0.05, 0.85);
    const u = partKit(), HALL = { x: 7.5, z0: -54, z1: -34, eave: 9.6, ridge: 11.6 };

    // Exhaust duct: turbine collector, hall wall, diverter with bypass stack, boiler
    u.box(2.9, 2.9, 1.6, clad, 0, 6.4, -21.9);
    u.box(2.4, 2.4, 6.6, clad, 0, 6.4, -25.9);
    u.box(2.6, 2.6, 0.75, dark, 0, 6.4, -23.4); // fabric expansion joint
    [-22.75, -25.2, -27.2, -29.1, -32.4, -36, -39.5].forEach(z => u.box(2.75, 2.75, 0.14, steel, 0, 6.4, z));
    u.box(3.0, 3.0, 3.0, clad, 0, 6.4, -30.7);
    u.box(0.6, 1.0, 0.6, blue, 1.8, 6.4, -30.7); // diverter drive
    u.rod(1.15, 9.0, clad, 0, 12.4, -30.7);
    [8.1, 11.5, 15].forEach(y => u.rod(1.25, 0.16, steel, 0, y, -30.7));
    u.rod(1.22, 0.3, dark, 0, 16.95, -30.7);
    [-29.5, -31.9].forEach(z => [-1.3, 1.3].forEach(x => { u.box(0.26, 4.9, 0.26, steel, x, 2.45, z); u.box(0.7, 0.1, 0.7, steel, x, 0.06, z); }));
    [-1.3, 1.3].forEach(x => strut(u, [x, 0.3, -29.5], [x, 4.7, -31.9], 0.07, steel));
    u.box(2.4, 2.4, 9.9, clad, 0, 6.4, -37.1);
    u.box(2.6, 2.6, 2.6, clad, 0, 6.4, -43.3);
    u.box(2.2, 1.6, 2.2, dark, 0, 4.5, -43.3);

    // Turbine train on its skid, from the south: compressor, shaft, exhaust collector, gas turbine, air plenum
    u.box(15.4, 0.12, 20.4, floor, 0, 0.06, -44);
    [-1.5, 1.5].forEach(x => u.box(0.4, 0.7, 17, steel, x, 0.47, -44.3));
    for (let z = -52.4; z < -35; z += 2.4) u.box(3.4, 0.5, 0.35, steel, 0, 0.47, z);
    u.rod(1.25, 3.4, green, 0, 2.6, -38.9, "z");
    [-40.5, -37.3].forEach(z => { u.rod(1.5, 0.28, green, 0, 2.6, z, "z"); u.bolts(1.36, 18, dark, 0, 2.6, z, "z", 0.07, 0.42); });
    u.rod(0.7, 0.6, steel, 0, 2.6, -36.9, "z");
    [-39.9, -37.9].forEach(z => u.box(2.2, 1.0, 0.4, steel, 0, 1.2, z));
    u.rod(0.45, 1.7, gasYellow, 0, 2.6, -41.4, "z"); // coupling guard
    u.rod(1.75, 2.0, hot, 0, 2.6, -43.3, "z");
    [-44.35, -42.25].forEach(z => u.rod(1.85, 0.14, steel, 0, 2.6, z, "z"));
    [-43.3, -47.2, -50.2].forEach(z => u.box(1.8, 1.1, 0.4, steel, 0, 1.2, z));
    for (let i = 0; i < 10; i++) { // fuel lines around the combustor
      const a = 2 * Math.PI * i / 10;
      strut(u, [1.62 * Math.cos(a), 2.6 + 1.62 * Math.sin(a), -47.0], [1.2 * Math.cos(a), 2.6 + 1.2 * Math.sin(a), -48.6], 0.07, bright);
    }
    u.box(3.0, 3.6, 1.8, clad, 0, 2.6, -52.0);
    u.box(2.2, 2.6, 1.6, clad, 0, 5.4, -52.0);
    u.box(2.4, 2.4, 4.8, clad, 0, 6.8, -53.6);
    // Lube oil console and control cabinets
    u.box(1.8, 1.4, 3.4, blue, 4.9, 0.85, -48.5);
    [-49.5, -48.5].forEach(z => u.rod(0.28, 1.1, bright, 4.9, 2.1, z));
    u.box(0.9, 2.2, 4.8, bright, -6.2, 1.25, -48.5);
    // Air filter house behind the hall, with weather louvres
    u.box(6.4, 5.0, 3.4, bright, 0, 7.0, -57.6);
    for (let y = 5.0; y < 9.4; y += 0.55) { u.box(6.1, 0.12, 0.3, steel, 0, y, -59.4); [-3.3, 3.3].forEach(x => u.box(0.25, 0.12, 3.0, steel, x, y, -57.6)); }
    [-2.9, 2.9].forEach(x => [-56.2, -59.0].forEach(z => u.box(0.3, 4.5, 0.3, steel, x, 2.25, z)));
    // Pipeline gas in and out, underground outside the hall
    [-1, 1].forEach(e => {
      u.rod(0.45, 8.6, gasYellow, e * 5.5, 2.6, -38.9, "x");
      u.add(new THREE.SphereGeometry(0.45, 16, 12), gasYellow, e * 9.8, 2.6, -38.9);
      u.rod(0.45, 2.6, gasYellow, e * 9.8, 1.3, -38.9);
      [1.6, 8.0, 9.2].forEach(x => u.rod(0.7, 0.2, steel, e * x, 2.6, -38.9, "x"));
      u.add(new THREE.SphereGeometry(0.72, 18, 14), blue, e * 8.6, 2.6, -38.9);
      u.rod(0.12, 0.9, steel, e * 8.6, 3.6, -38.9);
      u.rod(0.4, 0.6, blue, e * 8.6, 4.2, -38.9);
      u.box(0.5, 1.7, 0.5, steel, e * 8.6, 0.9, -38.9);
    });
    // Portal frames, crane, roller door
    [HALL.z1 - 0.2, -41.2, -47.6, HALL.z0 + 0.2].forEach(z => {
      [-1, 1].forEach(e => {
        u.box(0.35, HALL.eave, 0.4, steel, e * 7.2, HALL.eave / 2, z);
        strut(u, [e * 7.2, HALL.eave - 0.2, z], [0, HALL.ridge - 0.2, z], 0.17, steel);
      });
    });
    [-1, 1].forEach(e => u.box(0.3, 0.4, 19.4, steel, e * 6.7, 8.2, -44));
    u.box(13.2, 0.55, 0.6, gasYellow, 0, 8.6, -49.5);
    u.box(1.0, 0.7, 1.1, dark, 2.4, 8.55, -49.5);
    u.box(3.8, 4.4, 0.12, blue, 4.9, 2.2, HALL.z1 + 0.08);
    for (let y = 0.5; y < 4.4; y += 0.5) u.box(3.8, 0.05, 0.05, dark, 4.9, y, HALL.z1 + 0.16);
    [-51, -44, -37].forEach(z => { u.rod(0.45, 0.8, bright, 0, HALL.ridge + 0.45, z); u.rod(0.75, 0.14, steel, 0, HALL.ridge + 0.9, z); });
    const detail = u.bake();

    // Hall skin: drawn see-through until the user closes it
    const c = document.createElement("canvas");
    c.width = 64; c.height = 8;
    const p = c.getContext("2d");
    p.fillStyle = "#dfe6ee"; p.fillRect(0, 0, 64, 8);
    p.fillStyle = "#b4c0ce"; p.fillRect(0, 0, 14, 8);
    const ribs = new THREE.CanvasTexture(c);
    ribs.wrapS = ribs.wrapT = THREE.RepeatWrapping;
    ribs.repeat.set(1.4, 1);
    const skin = partKit(), skinMat = new THREE.MeshStandardMaterial({ map: ribs, color: 0xc3d0de, metalness: 0.15, roughness: 0.6, side: THREE.DoubleSide });
    const gable = new THREE.Shape([[-HALL.x, 0], [HALL.x, 0], [HALL.x, HALL.eave], [0, HALL.ridge], [-HALL.x, HALL.eave]].map(q => new THREE.Vector2(...q)));
    [HALL.z0, HALL.z1].forEach(z => skin.add(new THREE.ShapeGeometry(gable), skinMat, 0, 0, z));
    const depth = HALL.z1 - HALL.z0, plane = (w, h) => new THREE.PlaneGeometry(w, h), metres = (g, w, h) => {
      const uv = g.attributes.uv;
      for (let i = 0; i < uv.count; i++) uv.setXY(i, uv.getX(i) * w, uv.getY(i) * h);
      return g;
    };
    const rise = HALL.ridge - HALL.eave, slope = Math.hypot(HALL.x + 0.4, rise), tilt = Math.atan2(rise, HALL.x);
    [-1, 1].forEach(e => {
      skin.add(metres(plane(depth, HALL.eave), depth, HALL.eave).rotateY(e * Math.PI / 2), skinMat, e * HALL.x, HALL.eave / 2, -44);
      skin.add(metres(plane(depth + 0.8, slope), depth, slope).rotateX(-Math.PI / 2).rotateY(Math.PI / 2).rotateZ(-e * tilt), skinMat, e * HALL.x / 2, (HALL.eave + HALL.ridge) / 2 + 0.1, -44);
    });
    const shellGeo = skin.bake().children[0].geometry;

    // Gas turbine casing, the part that takes the mouse: bellmouth, axial compressor, combustor, turbine
    const casing = new THREE.LatheGeometry([[0, 0], [1.25, 0], [1.0, 0.7], [1.05, 1.6], [0.85, 2.6], [0.95, 2.9], [1.45, 3.2], [1.5, 4.6], [1.15, 5.0], [1.2, 6.0], [1.5, 6.7], [0, 6.7]].map(q => new THREE.Vector2(...q)), 40).rotateX(Math.PI / 2);
    places3D.forEach((place, i) => {
      const unit = new THREE.Group();
      unit.position.x = whruXCoords[i];
      const turbine = new THREE.Mesh(casing, std(0xe2a93b, 0.35, 0.38));
      turbine.position.set(0, 2.6, -51.1);
      turbine.castShadow = true;
      const shell = new THREE.Mesh(shellGeo, skinMat.clone());
      [turbine, shell].forEach(m => { m.userData = { type: "gas_turbine", place: i, boilerIndex: i + 1 }; });
      unit.add(detail.clone(), turbine, shell);
      place.add(unit);
      gasTurbines3D.push(turbine);
      hallShells3D.push(shell);
      interactiveObjects.push(turbine, shell);
    });
    showHalls3D();
  }

  function showHalls3D() {
    hallShells3D.forEach(m => {
      Object.assign(m.material, { transparent: !hallsOpaque3D, opacity: hallsOpaque3D ? 1 : 0.24, depthWrite: hallsOpaque3D });
      m.material.needsUpdate = true;
      m.castShadow = m.receiveShadow = hallsOpaque3D;
    });
    const btn = document.getElementById("btn_3d_halls");
    if (btn) btn.textContent = hallsOpaque3D ? "🏢 Binalar: Kapalı" : "🏢 Binalar: Şeffaf";
  }
  window.toggle3DHalls = function() {
    hallsOpaque3D = !hallsOpaque3D;
    showHalls3D();
  };

  // Switchgear room, step-up transformer, switchyard and overhead line to the grid
  const SUBSTATION = [28, -60, 54, -33]; // x0, z0, x1, z1
  function buildSubstation() {
    const std = (color, metalness, roughness) => new THREE.MeshStandardMaterial({ color, metalness, roughness });
    const steel = std(0x94a3b8, 0.40, 0.45), tank = std(0x5f7a6b, 0.25, 0.45), porcelain = std(0x8a4b2d, 0.10, 0.35), concrete = std(0x94a3b8, 0.05, 0.85);
    const wall = std(0xe5e7eb, 0.10, 0.70), roof = std(0x475569, 0.20, 0.60), door = std(0x0369a1, 0.20, 0.50), wire = std(0x374151, 0.40, 0.40), warn = std(0xfacc15, 0.10, 0.50);
    const k = partKit(), [x0, z0, x1, z1] = SUBSTATION, phases = [-2.2, 0, 2.2], X = 40;
    const insulator = (x, y, z, h) => {
      k.rod(0.09, h, porcelain, x, y + h / 2, z);
      for (let q = 0.1; q < h; q += 0.17) k.rod(0.21, 0.06, porcelain, x, y + q, z);
      k.rod(0.1, 0.14, steel, x, y + h, z);
    };

    // Switchgear room, where the generator cable arrives
    k.box(5.4, 0.5, 9.4, concrete, 50.6, 0.25, -45.5);
    k.box(5.0, 3.4, 9.0, wall, 50.6, 2.2, -45.5);
    k.box(5.6, 0.25, 9.6, roof, 50.6, 4.0, -45.5);
    [-48, -43].forEach(z => k.box(0.08, 2.3, 1.3, door, 48.06, 1.65, z));
    [-46.4, -44.7].forEach(z => k.box(0.08, 0.6, 1.1, roof, 48.06, 2.9, z));
    [-1.3, 1.3].forEach(d => k.box(0.9, 0.9, 0.7, steel, 50.6 + d, 3.0, -40.8));

    // Step-up transformer: pit, tank, radiators, conservator, bushings, low voltage bus duct
    k.box(8.4, 0.35, 6.6, concrete, X, 0.18, -41.5);
    k.box(4.6, 2.8, 2.4, tank, X, 2.0, -41.5);
    k.box(4.9, 0.16, 2.7, tank, X, 3.45, -41.5);
    [-1, 1].forEach(e => { for (let x = -1.8; x <= 1.81; x += 0.36) k.box(0.08, 2.2, 0.9, tank, X + x, 2.0, -41.5 + e * 1.75); });
    k.rod(0.45, 2.8, tank, X + 1.2, 4.7, -40.6, "x");
    [0.2, 2.2].forEach(x => k.rod(0.07, 0.9, steel, X + x, 3.95, -40.6));
    phases.forEach(d => insulator(X + d * 0.75, 3.5, -42.2, 1.5));
    k.box(6.2, 0.6, 0.8, steel, 45.2, 2.9, -41.5);
    k.box(0.05, 0.5, 0.5, warn, X + 2.36, 2.3, -41.5);

    // One switching bay: arresters, breaker, disconnector, then the line gantry
    phases.forEach(d => {
      const x = X + d;
      [[-46, 1.2], [-49, 1.6], [-51.6, 1.2], [-53, 1.2]].forEach(([z, h]) => { k.box(0.3, 2.4, 0.3, steel, x, 1.2, z); insulator(x, 2.4, z, h); });
      k.rod(0.28, 1.5, steel, x, 4.3, -49);
      strut(k, [X + d * 0.75, 5.0, -42.2], [x, 3.6, -46], 0.05, wire);
      strut(k, [x, 3.6, -46], [x, 4.9, -49], 0.05, wire);
      strut(k, [x, 4.9, -49], [x, 3.6, -51.6], 0.05, wire);
      strut(k, [x, 3.6, -51.6], [x, 3.6, -53], 0.07, steel); // disconnector blade
      strut(k, [x, 3.6, -53], [x, 9.1, -57], 0.05, wire);
    });
    // Lattice post: four legs with cross bracing
    const lattice = (x, z, w0, w1, h, n) => {
      const at = (i, t) => { const w = (w0 + (w1 - w0) * t) / 2; return [x + [w, w, -w, -w][i % 4], h * t, z + [w, -w, -w, w][i % 4]]; };
      for (let i = 0; i < 4; i++) {
        strut(k, at(i, 0), at(i, 1), 0.02 + w0 * 0.028, steel);
        for (let j = 0; j < n; j++) {
          strut(k, at(i, j / n), at(i + 1, (j + 1) / n), 0.02 + w0 * 0.012, steel);
          strut(k, at(i, (j + 1) / n), at(i + 1, (j + 1) / n), 0.02 + w0 * 0.012, steel);
        }
      }
    };
    [X - 4.6, X + 4.6].forEach(x => lattice(x, -57, 0.9, 0.6, 10.5, 7));
    [-0.25, 0.25].forEach(z => [9.6, 10.2].forEach(y => k.box(9.6, 0.1, 0.1, steel, X, y, -57 + z)));
    for (let x = X - 4.4; x < X + 4.4; x += 0.8) strut(k, [x, 9.6, -56.75], [x + 0.8, 10.2, -56.75], 0.04, steel);

    // Towers outside the site, conductors hanging between them
    const towers = [[46, -112], [62, -200], [84, -300], [110, -410]];
    towers.forEach(([x, z]) => {
      lattice(x, z, 5.0, 1.0, 26, 8);
      [19, 22.5].forEach((y, i) => { const w = i ? 3.6 : 5.0; k.box(2 * w, 0.22, 0.5, steel, x, y, z); [-1, 1].forEach(e => strut(k, [x + e * w, y, z], [x, y + 1.7, z], 0.09, steel)); });
      [[-4.7, 19], [4.7, 19], [3.3, 22.5]].forEach(([d, y]) => k.rod(0.16, 1.7, porcelain, x + d, y - 0.9, z));
    });
    [[-2.2, -4.7, 19], [0, 3.3, 22.5], [2.2, 4.7, 19]].forEach(([gantry, d, y]) => {
      const pts = [[X + gantry, 9.4, -57], ...towers.map(([x, z]) => [x + d, y - 1.8, z])];
      pts.slice(1).forEach((b, i) => {
        const a = pts[i], sag = i ? 4.5 : 2.0, at = t => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t - 4 * sag * t * (1 - t), a[2] + (b[2] - a[2]) * t];
        for (let j = 0; j < 14; j++) strut(k, at(j / 14), at((j + 1) / 14), 0.07, wire);
      });
    });

    // Fence with a gate on the south side
    const mesh = new THREE.MeshStandardMaterial({ color: 0x94a3b8, transparent: true, opacity: 0.22, side: THREE.DoubleSide, depthWrite: false });
    const fence = (ax, az, bx, bz) => {
      const len = Math.hypot(bx - ax, bz - az), n = Math.round(len / 3);
      for (let i = 0; i <= n; i++) k.rod(0.05, 2.3, steel, ax + (bx - ax) * i / n, 1.15, az + (bz - az) * i / n);
      [0.2, 2.2].forEach(y => strut(k, [ax, y, az], [bx, y, bz], 0.035, steel));
      k.add(new THREE.PlaneGeometry(len, 2.0).rotateY(ax === bx ? Math.PI / 2 : 0), mesh, (ax + bx) / 2, 1.2, (az + bz) / 2);
    };
    fence(x0, z0, x1, z0); fence(x0, z0, x0, z1); fence(x1, z0, x1, z1); fence(x0, z1, 36, z1); fence(41, z1, x1, z1);
    [36.9, 40.1].forEach(x => k.box(0.6, 0.5, 0.04, warn, x > 38 ? 42.4 : 34.6, 1.5, z1 + 0.06));

    const yard = k.bake();
    yard.children.forEach(m => { if (m.material === mesh || m.material === wire) m.castShadow = false; });
    plant3DGroup.add(yard);
    // Simple bodies that take the mouse, so the whole transformer and the room open the grid card
    [[5.6, 5.6, 5.2, X, 2.8, -41.5], [5.6, 4.2, 9.6, 50.6, 2.1, -45.5], [8, 8, 12, X, 4, -51.5]].forEach(([w, h, d, x, y, z]) => {
      const body = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), new THREE.MeshBasicMaterial({ visible: false }));
      body.position.set(x, y, z);
      body.userData = { type: "grid", name: "Trafo ve Şebeke Bağlantısı" };
      plant3DGroup.add(body);
      interactiveObjects.push(body);
    });
  }

  /* -------------------------------------------------------------------------
   * 3. Industrial Plant Equipment Models (Gerçekçi 3D Ekipmanlar)
   * ------------------------------------------------------------------------- */
  function buildPlantEquipment() {
    const steelShellMat = new THREE.MeshStandardMaterial({ color: 0x64748b, metalness: 0.35, roughness: 0.38 });
    const stainlessMat = new THREE.MeshStandardMaterial({ color: 0xf1f5f9, metalness: 0.35, roughness: 0.28 });
    const motorBlueMat = new THREE.MeshStandardMaterial({ color: 0x0284c7, metalness: 0.30, roughness: 0.38 });
    const darkExhaustMat = new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.30, roughness: 0.45 });
    const turbineGoldMat = new THREE.MeshStandardMaterial({ color: 0xf59e0b, metalness: 0.40, roughness: 0.30 });

    const paintMat = new THREE.MeshStandardMaterial({ color: 0x7b8fa3, metalness: 0.30, roughness: 0.45 });
    const gratingMat = new THREE.MeshStandardMaterial({ color: 0x9aa7b5, metalness: 0.40, roughness: 0.50, side: THREE.DoubleSide });
    const railMat = new THREE.MeshStandardMaterial({ color: 0xeab308, metalness: 0.20, roughness: 0.45 });
    const jointMat = new THREE.MeshStandardMaterial({ color: 0x1e293b, metalness: 0.05, roughness: 0.85 });
    const guardMat = new THREE.MeshStandardMaterial({ color: 0xf97316, metalness: 0.15, roughness: 0.50 });
    // Aluminium insulation cladding with sheet seams; cloned per vessel so that hovering tints only that vessel
    const cladding = (around, along) => {
      const c = document.createElement("canvas");
      c.width = c.height = 128;
      const p = c.getContext("2d");
      p.fillStyle = "#e6ebf0";
      p.fillRect(0, 0, 128, 128);
      p.fillStyle = "#8b98a6";
      p.fillRect(0, 0, 128, 4);
      p.fillRect(0, 0, 2, 128);
      p.fillStyle = "#ffffff";
      p.fillRect(0, 4, 128, 2);
      const seams = new THREE.CanvasTexture(c);
      seams.wrapS = seams.wrapT = THREE.RepeatWrapping;
      seams.repeat.set(around, along);
      seams.anisotropy = 8;
      return new THREE.MeshStandardMaterial({ map: seams, metalness: 0.40, roughness: 0.42 });
    };
    const plainCladMat = new THREE.MeshStandardMaterial({ color: 0xd5dce3, metalness: 0.40, roughness: 0.42 });
    const ellipsoidHead = (r, depth) => new THREE.SphereGeometry(r, 28, 12, 0, Math.PI * 2, 0, Math.PI / 2).scale(1, depth / r, 1);

    // A. WHRU Atık Isı Kazanları (1..5 Dynamic WHRU Boilers)
    // One set of details, shared by all boilers: skirt, bands, flue gas duct, stack, platforms, ladders, manways
    const bk = partKit();
    bk.rod(3.95, 0.25, steelShellMat, 0, 0.92, 0);
    bk.bolts(4.35, 16, stainlessMat, 0, 1.0, 0, "y", 0.12);
    bk.rod(4.6, 0.12, steelShellMat, 0, 0.86, 0);
    [3.4, 6.0, 11.2].forEach(y => bk.rod(3.67, 0.14, stainlessMat, 0, y, 0));
    bk.add(new THREE.CylinderGeometry(1.45, 3.6, 2.0, 32), plainCladMat, 0, 12.8, 0);
    bk.rod(1.4, 6.8, plainCladMat, 0, 17.2, 0);
    [13.9, 15.5, 18.6].forEach(y => bk.rod(1.5, 0.16, steelShellMat, 0, y, 0));
    bk.bolts(1.62, 16, stainlessMat, 0, 13.9, 0, "y", 0.07);
    bk.rod(1.62, 0.14, steelShellMat, 0, 13.82, 0);
    bk.rod(1.5, 0.3, darkExhaustMat, 0, 20.6, 0);
    bk.rod(1.25, 0.04, jointMat, 0, 20.77, 0); // dark stack mouth
    // Platforms: around the casing and at the stack sampling ports
    [[3.65, 4.8, 8.4], [1.42, 2.4, 16.4]].forEach(([r0, r1, y]) => {
      bk.add(new THREE.RingGeometry(r0, r1, 40).rotateX(-Math.PI / 2), gratingMat, 0, y, 0);
      bk.add(new THREE.CylinderGeometry(r1, r1, 0.22, 40, 1, true), railMat, 0, y, 0);
      [0.6, 1.1].forEach(h => bk.add(new THREE.TorusGeometry(r1, 0.045, 6, 40).rotateX(Math.PI / 2), railMat, 0, y + h, 0));
      const n = r1 > 3 ? 14 : 8;
      for (let i = 0; i < n; i++) {
        const a = (i + 0.5) * 2 * Math.PI / n;
        bk.rod(0.045, 1.1, railMat, r1 * Math.cos(a), y + 0.55, r1 * Math.sin(a));
        bk.add(new THREE.BoxGeometry(r1 - r0, 0.3, 0.1).translate((r0 + r1) / 2, 0, 0).rotateY(-a), steelShellMat, 0, y - 0.17, 0);
      }
    });
    bk.rod(0.2, 0.7, stainlessMat, 0, 17.3, 1.6, "z");
    bk.rod(0.2, 0.7, stainlessMat, 1.6, 17.3, 0, "x");
    bk.ladder(-4.95, 0, 0.8, 9.6);
    bk.ladder(-3.75, 0.9, 8.4, 11.9);
    bk.ladder(-1.65, 0, 13.0, 17.6);
    // Manways at the lower casing and above the platform
    [[5.0, -0.75], [9.7, -0.75], [5.0, 0.8]].forEach(([y, a]) => {
      const put = (r, len, d, mat) => bk.add(new THREE.CylinderGeometry(r, r, len, 24).rotateX(Math.PI / 2).translate(0, 0, d).rotateY(a), mat, 0, y, 0);
      put(0.62, 0.6, 3.75, plainCladMat);
      put(0.8, 0.12, 4.05, steelShellMat);
      put(0.78, 0.1, 4.18, stainlessMat);
    });
    // Oil nozzles
    [10.0, 2.5].forEach(y => {
      bk.rod(0.45, 1.2, stainlessMat, 3.8, y, 0, "x");
      bk.rod(0.66, 0.14, stainlessMat, 3.75, y, 0, "x");
    });
    const boilerDetail = bk.bake();

    whruXCoords.forEach((x, idx) => {
      const boilerGrp = new THREE.Group();
      boilerGrp.position.set(x, 0, -18);

      // Ana Dikey Kazan Gövdesi
      const body = new THREE.Mesh(new THREE.CylinderGeometry(3.6, 3.6, 11.0, 40), cladding(8, 5));
      body.position.y = 6.3;
      body.castShadow = true;
      body.receiveShadow = true;
      boilerGrp.add(body, boilerDetail.clone());

      boilerGrp.userData = {
        id: "boiler_" + (idx + 1),
        name: "WHRU-" + (idx + 1) + " Atık Isı Kazanı",
        boilerIndex: idx + 1,
        type: "boiler"
      };

      plant3DGroup.add(boilerGrp);
      boilers3D.push(boilerGrp);
      interactiveObjects.push(body);
      body.userData = boilerGrp.userData;
    });

    // Saddle support of a horizontal vessel: web, ribs, base plate, wear plate
    const saddle = (kit, x, r, axisY, width) => {
      const h = axisY - 0.6 * r - 0.9;
      kit.box(0.3, h, width, paintMat, x, 0.9 + h / 2, 0);
      [-0.42, 0, 0.42].forEach(k => kit.box(0.9, h * 0.9, 0.12, paintMat, x, 0.9 + h * 0.45, k * width));
      kit.box(1.3, 0.14, width + 0.3, paintMat, x, 0.97, 0);
      kit.add(new THREE.CylinderGeometry(r + 0.06, r + 0.06, 1.1, 32, 1, true, -Math.PI / 3, 2 * Math.PI / 3).rotateY(-Math.PI / 2), paintMat, x, axisY, 0, "x");
    };
    const girthFlange = (kit, x, y, r) => {
      kit.rod(r, 0.22, stainlessMat, x - 0.14, y, 0, "x");
      kit.rod(r, 0.22, stainlessMat, x + 0.14, y, 0, "x");
      kit.bolts(r - 0.14, 24, darkExhaustMat, x, y, 0, "x", 0.07, 0.75);
    };
    // Relief valve on a vessel top: inlet, body, bonnet, side outlet
    const reliefValve = (kit, x, y) => {
      kit.rod(0.14, 0.5, stainlessMat, x, y, 0);
      kit.rod(0.26, 0.1, stainlessMat, x, y + 0.25, 0);
      kit.rod(0.22, 0.5, guardMat, x, y + 0.55, 0);
      kit.rod(0.13, 0.6, guardMat, x, y + 1.05, 0);
      kit.rod(0.14, 0.5, stainlessMat, x, y + 0.55, 0.4, "z");
    };

    // B. Siklopentan Aşırı Kızdırıcı (Superheater - SH)
    const shGrp = new THREE.Group();
    shGrp.position.set(26, 0, -18);

    const shBody = new THREE.Mesh(new THREE.CylinderGeometry(2.4, 2.4, 9.5, 40), cladding(6, 4));
    shBody.rotation.z = Math.PI / 2;
    shBody.position.y = 3.6;
    shBody.castShadow = true;
    shGrp.add(shBody);

    const shKit = partKit();
    [-4.75, 4.75].forEach(x => girthFlange(shKit, x, 3.6, 2.75));
    // West: bolted channel with flat cover; east: bonnet
    shKit.rod(2.4, 1.3, paintMat, -5.6, 3.6, 0, "x");
    shKit.rod(2.75, 0.3, paintMat, -6.35, 3.6, 0, "x");
    shKit.bolts(2.58, 24, darkExhaustMat, -6.35, 3.6, 0, "x", 0.07, 0.5);
    shKit.rod(2.4, 0.3, paintMat, 5.0, 3.6, 0, "x");
    shKit.add(ellipsoidHead(2.4, 1.0).rotateZ(-Math.PI / 2), paintMat, 5.15, 3.6, 0);
    [-3, 3].forEach(x => saddle(shKit, x, 2.4, 3.6, 4.4));
    reliefValve(shKit, 1.6, 6.2);

    // Flanşlı Nozullar
    const shNozIn = [-1.5, 6.0, 0];    // Gövde üstü kızgın yağ girişi
    const shNozOut = [2.0, 1.6, 0];    // Gövde altı kızgın yağ çıkışı
    const shVapIn = [5.9, 3.6, 0];     // Doğu ayna buhar girişi
    const shVapOut = [-5.5, 6.0, 0];   // Batı ayna kızgın buhar çıkışı
    shKit.rod(0.42, 1.0, stainlessMat, ...shNozIn);
    shKit.rod(0.66, 0.2, stainlessMat, shNozIn[0], 6.5, 0);
    shKit.rod(0.40, 1.0, stainlessMat, ...shNozOut);
    shKit.rod(0.38, 0.8, stainlessMat, ...shVapIn, "x");
    shKit.rod(0.45, 0.8, stainlessMat, ...shVapOut);
    shKit.rod(0.62, 0.2, stainlessMat, shVapOut[0], 6.4, 0);
    shGrp.add(shKit.bake());

    shGrp.userData = { id: "node_sh", name: "Siklopentan Aşırı Kızdırıcı (SH)", type: "sh" };
    plant3DGroup.add(shGrp);
    interactiveObjects.push(shBody);
    shBody.userData = shGrp.userData;

    // C. Ön Isıtıcı / Evaporatör (PH / Kettle Evaporator)
    const phGrp = new THREE.Group();
    phGrp.position.set(45, 0, -18);

    const phBody = new THREE.Mesh(new THREE.CylinderGeometry(2.8, 2.8, 9.9, 40), cladding(7, 4));
    phBody.rotation.z = Math.PI / 2;
    phBody.position.set(0.55, 3.9, 0);
    phBody.castShadow = true;
    phGrp.add(phBody);

    const phKit = partKit();
    // Kettle shape: the bundle enters through a smaller channel, the shell widens over an eccentric cone (flat bottom line)
    const cone = new THREE.CylinderGeometry(1.7, 2.8, 1.2, 40, 1, true), cp = cone.attributes.position;
    for (let i = 0; i < cp.count; i++) if (cp.getY(i) > 0) cp.setX(i, cp.getX(i) - 1.1);
    phKit.add(cone, plainCladMat, -5.0, 3.9, 0, "x");
    girthFlange(phKit, -5.75, 2.8, 2.0);
    phKit.rod(1.7, 0.5, paintMat, -6.1, 2.8, 0, "x");
    phKit.rod(2.0, 0.2, paintMat, -6.4, 2.8, 0, "x");
    phKit.add(ellipsoidHead(2.8, 1.3).rotateZ(-Math.PI / 2), plainCladMat, 5.5, 3.9, 0);
    [-3.75, 3.75].forEach(x => saddle(phKit, x, 2.8, 3.9, 5.2));
    [2.2, 3.4].forEach(x => reliefValve(phKit, x, 6.9));
    // Level gauge on the south side, manway in the east head
    phKit.rod(0.13, 2.6, stainlessMat, 1.0, 4.4, 3.2);
    [3.3, 5.5].forEach(y => phKit.rod(0.07, 1.0, stainlessMat, 1.0, y, 2.75, "z"));
    phKit.box(0.1, 2.0, 0.06, guardMat, 1.0, 4.4, 3.35);
    phKit.rod(0.7, 0.8, plainCladMat, 6.75, 3.9, 0, "x");
    phKit.rod(0.92, 0.2, stainlessMat, 7.2, 3.9, 0, "x");

    // Buhar kubbesi ve nozullar
    const phDome = [0, 7.1, 0], phDomeFlange = [0, 7.8, 0];
    const phNozOilIn = [-3.5, 7.0, 0], phNozOilOut = [3.0, 1.6, 0], phNozLiqIn = [-6.7, 3.5, 0];
    phKit.rod(1.6, 1.4, plainCladMat, ...phDome);
    phKit.rod(1.85, 0.22, stainlessMat, ...phDomeFlange);
    phKit.bolts(1.7, 20, darkExhaustMat, ...phDomeFlange, "y", 0.07, 0.42);
    phKit.rod(0.40, 1.2, stainlessMat, ...phNozOilIn);
    phKit.rod(0.62, 0.2, stainlessMat, phNozOilIn[0], 7.4, 0);
    phKit.rod(0.40, 1.0, stainlessMat, ...phNozOilOut);
    phKit.rod(0.30, 0.8, stainlessMat, ...phNozLiqIn, "x");
    phGrp.add(phKit.bake());

    phGrp.userData = { id: "node_ph", name: "Siklopentan Evaporatör & Ön Isıtıcı (PH)", type: "ph" };
    plant3DGroup.add(phGrp);
    interactiveObjects.push(phBody);
    phBody.userData = phGrp.userData;

    // D. ORC Türbini & Jeneratör Seti (Turbo-Expander & Generator Skid)
    const turbGrp = new THREE.Group();
    turbGrp.position.set(38, 0, 32);

    // Inlet volute: takes the mouse and carries the label for the whole set
    const turbCasing = new THREE.Mesh(new THREE.TorusGeometry(1.5, 0.7, 20, 40), turbineGoldMat);
    turbCasing.rotation.y = Math.PI / 2;
    turbCasing.position.set(-3.5, 4.4, 0);
    turbCasing.castShadow = true;
    turbGrp.add(turbCasing);

    const tk = partKit();
    // Skid frame with cross members
    [-3.95, 3.95].forEach(z => tk.box(15, 0.6, 0.5, steelShellMat, 0, 1.7, z));
    [-7.2, -4.8, -2.0, 0.6, 5.2, 7.2].forEach(x => tk.box(0.5, 0.6, 7.6, steelShellMat, x, 1.7, 0));
    tk.box(14.6, 0.06, 8.0, gratingMat, 0, 2.02, 0);
    // Casing, turned profile along the shaft: bearing end, wheel casing, exhaust hood
    const turbExhaustHood = new THREE.LatheGeometry([[0, 2.0], [0.75, 2.0], [0.8, 2.5], [1.5, 2.6], [1.6, 4.2], [1.95, 4.7], [1.95, 6.5], [1.5, 7.0], [0, 7.1]].map(([r, d]) => new THREE.Vector2(r, d)), 40);
    tk.add(turbExhaustHood, paintMat, 0, 4.4, 0, "x");
    tk.box(4.6, 0.24, 4.3, paintMat, -4.8, 4.4, 0); // horizontal split flange
    [-2.0, 2.0].forEach(z => [-6.8, -6.1, -5.4, -4.7, -4.0, -3.3].forEach(x => tk.rod(0.09, 0.46, darkExhaustMat, x, 4.4, z)));
    [[-6.3, 1.2], [-3.0, 1.0]].forEach(([x, w]) => tk.box(w, 1.5, 3.0, steelShellMat, x, 2.7, 0));
    // HP inlet nozzle (world 34.5, 5.6, 32) and LP exhaust nozzle (world 32.5, 6.2, 32)
    const turbInletNoz = [-3.5, 6.4, 0], turbExhaustNoz = [-5.5, 6.2, 0];
    tk.rod(0.48, 0.9, stainlessMat, ...turbInletNoz);
    tk.rod(0.7, 0.2, stainlessMat, -3.5, 6.8, 0);
    tk.rod(0.75, 0.9, stainlessMat, ...turbExhaustNoz);
    tk.rod(1.05, 0.2, stainlessMat, -5.5, 6.65, 0);
    // Shaft, bearing pedestals
    tk.rod(0.28, 2.4, stainlessMat, -1.1, 4.4, 0, "x");
    [-1.9, -0.55].forEach(x => {
      tk.rod(0.65, 0.5, paintMat, x, 4.4, 0, "x");
      tk.box(0.5, 2.3, 1.2, paintMat, x, 3.1, 0);
    });
    // Generator: ribbed frame, end shields, feet, top cooler, terminal box, exciter
    tk.rod(2.0, 5.4, motorBlueMat, 2.8, 4.4, 0, "x");
    [0.1, 5.5].forEach(x => tk.rod(2.2, 0.35, motorBlueMat, x, 4.4, 0, "x"));
    for (let x = 0.9; x < 5.0; x += 0.45) tk.rod(2.14, 0.1, motorBlueMat, x, 4.4, 0, "x");
    [-1.7, 1.7].forEach(z => tk.box(4.6, 0.9, 0.6, motorBlueMat, 2.8, 2.5, z));
    tk.box(4.4, 1.3, 2.9, motorBlueMat, 2.8, 6.8, 0);
    tk.box(4.6, 0.12, 3.1, steelShellMat, 2.8, 7.5, 0);
    [-1.48, 1.48].forEach(z => { for (let y = 6.4; y < 7.3; y += 0.2) tk.box(3.8, 0.07, 0.08, darkExhaustMat, 2.8, y, z); });
    tk.box(1.8, 1.5, 0.9, darkExhaustMat, 3.4, 4.6, 2.5);
    tk.rod(1.0, 1.1, paintMat, 6.2, 4.4, 0, "x");
    // Lube oil unit beside the turbine: tank, twin filter, pump, cooler, supply pipe
    tk.box(2.6, 1.1, 1.2, paintMat, -1.2, 2.6, 3.2);
    [-2.1, -1.4].forEach(x => tk.rod(0.24, 0.9, stainlessMat, x, 3.6, 3.2));
    tk.rod(0.3, 0.8, motorBlueMat, -0.5, 3.55, 3.2);
    tk.rod(0.09, 3.2, stainlessMat, -1.9, 3.3, 1.9, "z");
    turbGrp.add(tk.bake());

    // Coupling between turbine and generator: the visible turning part
    turbineRotor = new THREE.Group();
    turbineRotor.position.set(-1.22, 4.4, 0);
    const ck = partKit();
    [-0.3, 0.3].forEach(x => ck.rod(0.85, 0.14, stainlessMat, x, 0, 0, "x"));
    ck.bolts(0.62, 6, guardMat, 0, 0, 0, "x", 0.11, 0.8);
    turbineRotor.add(ck.bake());
    turbGrp.add(turbineRotor);

    turbGrp.userData = { id: "node_turbine", name: "ORC Türbini & Jeneratör (Expander)", type: "turbine" };
    plant3DGroup.add(turbGrp);
    interactiveObjects.push(turbCasing);
    turbCasing.userData = turbGrp.userData;

    // E1. Hava Soğutmalı Kondenser (A-Frame ACC & Gantry Taşıyıcı Konstrüksiyon)
    accGroup = new THREE.Group();
    accGroup.position.set(-8, 0, 32);
    const aFrameGroup = new THREE.Group();

    const gantryMat = new THREE.MeshStandardMaterial({ color: 0x64748b, metalness: 0.35, roughness: 0.38 });
    const safetyYellowMat = new THREE.MeshStandardMaterial({ color: 0xfacc15, roughness: 0.4 });
    const bundleMat = new THREE.MeshStandardMaterial({ color: 0xcbd5e1, metalness: 0.35, roughness: 0.35 });

    // 6 Vertical Structural Columns on Concrete Pedestals
    [-14, 0, 14].forEach(cx => {
      [-5.8, 5.8].forEach(cz => {
        // Concrete Pedestal under Column Base
        const ped = new THREE.Mesh(new THREE.BoxGeometry(1.5, 0.6, 1.5), new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.80 }));
        ped.position.set(cx, 0.3, cz);
        aFrameGroup.add(ped);

        // Vertical Column (H-Beam / Steel Cylinder)
        const col = new THREE.Mesh(new THREE.CylinderGeometry(0.32, 0.32, 4.4, 16), gantryMat);
        col.position.set(cx, 2.8, cz);
        col.castShadow = true;
        aFrameGroup.add(col);
      });

      // Transverse Structural Cross-Beam connecting column pair in Z
      const beamZ = new THREE.Mesh(new THREE.BoxGeometry(0.4, 0.45, 12.0), gantryMat);
      beamZ.position.set(cx, 4.8, 0);
      aFrameGroup.add(beamZ);

      // Diagonal Cross-Bracing between column pair in Z
      const brace1 = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.08, 12.5, 8), gantryMat);
      brace1.rotation.x = 0.36;
      brace1.position.set(cx, 2.8, 0);
      aFrameGroup.add(brace1);
      const brace2 = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.08, 12.5, 8), gantryMat);
      brace2.rotation.x = -0.36;
      brace2.position.set(cx, 2.8, 0);
      aFrameGroup.add(brace2);
    });

    // Longitudinal Perimeter Gantry Girders in X
    [-5.8, 5.8].forEach(cz => {
      const beamX = new THREE.Mesh(new THREE.BoxGeometry(32.0, 0.45, 0.4), gantryMat);
      beamX.position.set(0, 4.8, cz);
      aFrameGroup.add(beamX);

      // Longitudinal X-Bracing between bays
      [-7, 7].forEach(bx => {
        const braceX1 = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.08, 14.5, 8), gantryMat);
        braceX1.rotation.z = 0.32;
        braceX1.position.set(bx, 2.8, cz);
        aFrameGroup.add(braceX1);
        const braceX2 = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.08, 14.5, 8), gantryMat);
        braceX2.rotation.z = -0.32;
        braceX2.position.set(bx, 2.8, cz);
        aFrameGroup.add(braceX2);
      });
    });

    // Fan Deck Grating Platform (Yürüyüş ve Fan Katı)
    const fanDeck = new THREE.Mesh(new THREE.BoxGeometry(32.0, 0.15, 12.8), new THREE.MeshStandardMaterial({ color: 0x64748b, metalness: 0.30, roughness: 0.45 }));
    fanDeck.position.set(0, 5.0, 0);
    fanDeck.receiveShadow = true;
    aFrameGroup.add(fanDeck);

    // Safety Perimeter Handrails around Fan Deck
    [-6.2, 6.2].forEach(rz => {
      const topRail = new THREE.Mesh(new THREE.BoxGeometry(32.0, 0.06, 0.06), safetyYellowMat);
      topRail.position.set(0, 6.1, rz);
      aFrameGroup.add(topRail);
      const midRail = new THREE.Mesh(new THREE.BoxGeometry(32.0, 0.04, 0.04), safetyYellowMat);
      midRail.position.set(0, 5.6, rz);
      aFrameGroup.add(midRail);
      for (let sx = -15; sx <= 15; sx += 3.0) {
        const post = new THREE.Mesh(new THREE.CylinderGeometry(0.04, 0.04, 1.1, 8), safetyYellowMat);
        post.position.set(sx, 5.55, rz);
        aFrameGroup.add(post);
      }
    });

    // Vertical Access Ladder with Safety Cage
    const ladder = new THREE.Mesh(new THREE.BoxGeometry(0.6, 5.0, 0.1), safetyYellowMat);
    ladder.position.set(15.8, 2.5, 5.8);
    aFrameGroup.add(ladder);

    // Apex Steam Distribution Header
    const steamHeader = new THREE.Mesh(new THREE.CylinderGeometry(0.85, 0.85, 30.0, 24), steelShellMat);
    steamHeader.rotation.z = Math.PI / 2;
    steamHeader.position.set(0, 12.0, 0);
    steamHeader.castShadow = true;
    aFrameGroup.add(steamHeader);

    // Header 2:1 Dished Heads on Ends & East Steam Inlet Nozzle (World: x=7.0, y=12.0, z=32.0)
    [-15.0, 15.0].forEach(hx => {
      const dHead = new THREE.Mesh(new THREE.SphereGeometry(0.85, 16, 12), steelShellMat);
      dHead.scale.set(hx > 0 ? 0.4 : -0.4, 1, 1);
      dHead.position.set(hx, 12.0, 0);
      aFrameGroup.add(dHead);
    });
    const accSteamInNoz = new THREE.Mesh(new THREE.CylinderGeometry(0.68, 0.68, 0.8, 20), stainlessMat);
    accSteamInNoz.rotation.z = Math.PI / 2;
    accSteamInNoz.position.set(15.2, 12.0, 0);
    aFrameGroup.add(accSteamInNoz);

    // Two Sloped A-Frame Finned Tube Banks
    const bank1 = new THREE.Mesh(new THREE.BoxGeometry(30.0, 8.8, 0.7), bundleMat.clone());
    bank1.rotation.x = 0.65;
    bank1.position.set(0, 8.5, -3.2);
    bank1.castShadow = true;
    aFrameGroup.add(bank1);

    const bank2 = new THREE.Mesh(new THREE.BoxGeometry(30.0, 8.8, 0.7), bundleMat.clone());
    bank2.rotation.x = -0.65;
    bank2.position.set(0, 8.5, 3.2);
    bank2.castShadow = true;
    aFrameGroup.add(bank2);

    // Bottom Condensate Drain Headers (Extended to West Outlet Manifold at local x = -16.6 -> World x = -24.6)
    [-5.8, 5.8].forEach(cz => {
      const condHeader = new THREE.Mesh(new THREE.CylinderGeometry(0.35, 0.35, 31.6, 16), steelShellMat);
      condHeader.rotation.z = Math.PI / 2;
      condHeader.position.set(-0.8, 5.3, cz);
      aFrameGroup.add(condHeader);

      const accCondNoz = new THREE.Mesh(new THREE.CylinderGeometry(0.32, 0.32, 0.5, 16), stainlessMat);
      accCondNoz.rotation.z = Math.PI / 2;
      accCondNoz.position.set(-16.6, 5.3, cz);
      aFrameGroup.add(accCondNoz);
    });

    // 3 Forced-Draft Axial Fans Mounted Horizontally on the Fan Deck
    accFanRotors = [];
    [-10, 0, 10].forEach(fx => {
      // Fixed Aerodynamic Bellmouth Cowl / Shroud Ring
      const cowl = new THREE.Mesh(new THREE.CylinderGeometry(3.3, 3.3, 1.2, 28, 1, true), darkExhaustMat);
      cowl.position.set(fx, 5.0, 0);
      aFrameGroup.add(cowl);

      // Motor Support Spider Spokes
      for (let s = 0; s < 4; s++) {
        const spoke = new THREE.Mesh(new THREE.BoxGeometry(3.3, 0.12, 0.12), gantryMat);
        spoke.rotation.y = (s * Math.PI) / 4;
        spoke.position.set(fx, 4.4, 0);
        aFrameGroup.add(spoke);
      }

      // Stationary Electric Motor
      const motor = new THREE.Mesh(new THREE.CylinderGeometry(0.55, 0.55, 0.85, 16), motorBlueMat);
      motor.position.set(fx, 4.4, 0);
      aFrameGroup.add(motor);

      // Rotating Rotor Group (Centric Local Axis)
      const fanRotor = new THREE.Group();
      fanRotor.position.set(fx, 5.0, 0);

      // Central Spinner Hub
      const hub = new THREE.Mesh(new THREE.CylinderGeometry(0.7, 0.7, 0.4, 16), motorBlueMat);
      fanRotor.add(hub);

      // 6 Aerodynamic Pitched Fan Blades
      for (let i = 0; i < 6; i++) {
        const bladeGrp = new THREE.Group();
        bladeGrp.rotation.y = (i * Math.PI) / 3;

        const blade = new THREE.Mesh(new THREE.BoxGeometry(2.4, 0.06, 0.42), steelShellMat);
        blade.position.set(1.6, 0, 0);
        blade.rotation.x = 0.24; // Realistic blade pitch
        bladeGrp.add(blade);

        fanRotor.add(bladeGrp);
      }

      aFrameGroup.add(fanRotor);
      accFanRotors.push(fanRotor);
    });

    accGroup.userData = { id: "node_condenser", name: "Hava Soğutmalı Kondenser (ACC)", type: "condenser" };
    plant3DGroup.add(accGroup);
    interactiveObjects.push(bank1, bank2);
    bank1.userData = accGroup.userData;
    bank2.userData = accGroup.userData;
    accLooks3D = { flat: buildFlatAirCooler(accGroup.userData, gantryMat, safetyYellowMat, steelShellMat, stainlessMat, motorBlueMat), aframe: aFrameGroup };
    addAirArrows(accLooks3D.flat, [-10, 0, 10].flatMap(x => [[x, -2.8], [x, 2.8]]), 2.0, 10.2);
    addAirArrows(aFrameGroup, [[-10, 0], [0, 0], [10, 0]], 2.6, 12.8);
    accGroup.add(accLooks3D.flat, aFrameGroup);

    // E2. Su Soğutmalı Yüzey Kondenseri ve Sulu Soğutma Kulesi
    waterCondenserGroup = new THREE.Group();
    waterCondenserGroup.position.set(-8, 0, 32);

    const frpTowerMat = new THREE.MeshStandardMaterial({ color: 0x94a3b8, metalness: 0.20, roughness: 0.55 });
    const louverMat = new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.25, roughness: 0.45 });
    const waterMat = new THREE.MeshStandardMaterial({ color: 0x0284c7, metalness: 0.1, roughness: 0.15, transparent: true, opacity: 0.85 });

    // --- BÖLÜM 1: TEMA Gövde-Boru Yüzey Kondenseri (Surface Condenser C-101) ---
    const sCondGrp = new THREE.Group();
    sCondGrp.position.set(22, 0, 0); // World coords ~ (14, 0, 32)

    // Concrete Plinth & Steel Saddles
    const sPlinth = new THREE.Mesh(new THREE.BoxGeometry(9.0, 0.6, 5.0), new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.80 }));
    sPlinth.position.set(0, 0.3, 0);
    sCondGrp.add(sPlinth);

    [-2.8, 2.8].forEach(sx => {
      const sad = new THREE.Mesh(new THREE.BoxGeometry(0.7, 0.9, 3.4), gantryMat);
      sad.position.set(sx, 0.75, 0);
      sCondGrp.add(sad);
    });

    // Horizontal Cylindrical Shell (TEMA E-Type)
    const sShell = new THREE.Mesh(new THREE.CylinderGeometry(1.5, 1.5, 7.2, 24), steelShellMat.clone());
    sShell.rotation.z = Math.PI / 2;
    sShell.position.set(0, 2.4, 0);
    sShell.castShadow = true;
    sCondGrp.add(sShell);

    // Front and Rear Channel Heads
    [-3.6, 3.6].forEach(hx => {
      const chHead = new THREE.Mesh(new THREE.SphereGeometry(1.5, 20, 16), steelShellMat);
      chHead.scale.set(hx > 0 ? 0.4 : -0.4, 1, 1);
      chHead.position.set(hx, 2.4, 0);
      sCondGrp.add(chHead);

      const chFlange = new THREE.Mesh(new THREE.CylinderGeometry(1.65, 1.65, 0.25, 24), stainlessMat);
      chFlange.rotation.z = Math.PI / 2;
      chFlange.position.set(hx > 0 ? 3.5 : -3.5, 2.4, 0);
      sCondGrp.add(chFlange);
    });

    const sk = partKit();
    [-3.5, 3.5].forEach(x => girthFlange(sk, x, 2.4, 1.75));
    sk.bolts(1.18, 16, darkExhaustMat, 0, 4.4, 0, "y", 0.06, 0.45);
    [-1.8, 1.8].forEach(x => sk.rod(1.53, 0.12, stainlessMat, x, 2.4, 0, "x"));
    [-2.8, 2.8].forEach(x => [-0.42, 0, 0.42].forEach(k => sk.box(1.0, 0.7, 0.12, gantryMat, x, 0.85, k * 3.2)));
    reliefValve(sk, 2.4, 4.0);
    sCondGrp.add(sk.bake());

    // Top Large Steam Inlet Nozzle Dome
    const sDome = new THREE.Mesh(new THREE.CylinderGeometry(1.1, 1.1, 1.6, 20), steelShellMat);
    sDome.position.set(0, 3.7, 0);
    sCondGrp.add(sDome);
    const sDomeFlange = new THREE.Mesh(new THREE.CylinderGeometry(1.3, 1.3, 0.25, 20), stainlessMat);
    sDomeFlange.position.set(0, 4.4, 0);
    sCondGrp.add(sDomeFlange);

    // Bottom Condensate Hotwell Sump & Suction Nozzle
    const hotwell = new THREE.Mesh(new THREE.CylinderGeometry(0.75, 0.75, 1.0, 16), darkExhaustMat);
    hotwell.position.set(0, 1.4, 0);
    sCondGrp.add(hotwell);
    const hotwellNoz = new THREE.Mesh(new THREE.CylinderGeometry(0.32, 0.32, 1.0, 16), stainlessMat);
    hotwellNoz.rotation.x = Math.PI / 2;
    hotwellNoz.position.set(0, 1.5, -0.7);
    sCondGrp.add(hotwellNoz);

    // Cooling Water Channel Nozzles (Supply & Return)
    const cwInNoz = new THREE.Mesh(new THREE.CylinderGeometry(0.35, 0.35, 0.8, 16), motorBlueMat);
    cwInNoz.position.set(-3.9, 1.9, 0.8);
    cwInNoz.rotation.z = Math.PI / 2;
    sCondGrp.add(cwInNoz);

    const cwOutNoz = new THREE.Mesh(new THREE.CylinderGeometry(0.35, 0.35, 0.8, 16), motorBlueMat);
    cwOutNoz.position.set(-3.9, 2.9, -0.8);
    cwOutNoz.rotation.z = Math.PI / 2;
    sCondGrp.add(cwOutNoz);

    sCondGrp.userData = { id: "node_condenser", name: "Su Soğutmalı Yüzey Kondenseri (TEMA C-101)", type: "condenser" };
    waterCondenserGroup.add(sCondGrp);
    interactiveObjects.push(sShell);
    sShell.userData = sCondGrp.userData;

    // --- BÖLÜM 2: Mekanik Çekmeli Sulu Soğutma Kulesi (Wet Cooling Tower CT-101) ---
    const towerGrp = new THREE.Group();
    towerGrp.position.set(-8, 0, 0); // World coords ~ (-16, 0, 32)

    // Reinforced Concrete Basin (Sump)
    const basin = new THREE.Mesh(new THREE.BoxGeometry(16.0, 1.2, 12.0), new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.80 }));
    basin.position.set(0, 0.6, 0);
    towerGrp.add(basin);

    // Water Surface Inside Basin
    const waterSurf = new THREE.Mesh(new THREE.BoxGeometry(15.2, 0.08, 11.2), waterMat);
    waterSurf.position.set(0, 1.1, 0);
    towerGrp.add(waterSurf);

    // Tower Main Casing (Upper Housing)
    const towerBody = new THREE.Mesh(new THREE.BoxGeometry(14.4, 6.2, 10.6), frpTowerMat.clone());
    towerBody.position.set(0, 6.4, 0);
    towerBody.castShadow = true;
    towerGrp.add(towerBody);

    const wk = partKit();
    for (let x = -7; x <= 7; x += 0.7) [-5.34, 5.34].forEach(z => wk.box(0.16, 6.2, 0.1, frpTowerMat, x, 6.4, z));
    for (let z = -4.9; z <= 4.9; z += 0.7) [-7.24, 7.24].forEach(x => wk.box(0.1, 6.2, 0.16, frpTowerMat, x, 6.4, z));
    wk.box(14.8, 0.18, 11.0, gratingMat, 0, 9.55, 0);
    [10.1, 10.65].forEach(y => {
      [-5.4, 5.4].forEach(z => wk.rod(0.05, 14.6, railMat, 0, y, z, "x"));
      [-7.3, 7.3].forEach(x => wk.rod(0.05, 10.8, railMat, x, y, 0, "z"));
    });
    for (let x = -7.3; x <= 7.4; x += 1.825) [-5.4, 5.4].forEach(z => wk.rod(0.05, 1.1, railMat, x, 10.1, z));
    [-2.7, 0, 2.7].forEach(z => [-7.3, 7.3].forEach(x => wk.rod(0.05, 1.1, railMat, x, 10.1, z)));
    [-6.9, 0, 6.9].forEach(x => [-4.9, 4.9].forEach(z => wk.box(0.35, 2.4, 0.35, frpTowerMat, x, 2.3, z)));
    wk.ladder(-7.6, 3.5, 0.2, 10.6);
    // Fan motor on the deck, shaft through the stack wall
    wk.rod(0.5, 1.3, motorBlueMat, 5.6, 10.3, 0, "x");
    wk.box(1.5, 0.3, 1.0, steelShellMat, 5.6, 9.75, 0);
    wk.rod(0.12, 5.0, stainlessMat, 2.6, 10.3, 0, "x");
    towerGrp.add(wk.bake());

    // Lower Air Intake Louver Slats (Panjurlar)
    [-5.3, 5.3].forEach(lz => {
      for (let ly = 1.6; ly <= 3.3; ly += 0.42) {
        const louver = new THREE.Mesh(new THREE.BoxGeometry(14.0, 0.08, 0.38), louverMat);
        louver.rotation.x = lz > 0 ? 0.6 : -0.6;
        louver.position.set(0, ly, lz);
        towerGrp.add(louver);
      }
    });
    [-7.2, 7.2].forEach(lx => {
      for (let ly = 1.6; ly <= 3.3; ly += 0.42) {
        const louverSide = new THREE.Mesh(new THREE.BoxGeometry(0.38, 0.08, 10.0), louverMat);
        louverSide.rotation.z = lx > 0 ? -0.6 : 0.6;
        louverSide.position.set(lx, ly, 0);
        towerGrp.add(louverSide);
      }
    });

    // Top Fan Stack (Induced-Draft Diffuser Shroud)
    const towerStack = new THREE.Mesh(new THREE.CylinderGeometry(3.6, 3.2, 2.0, 32, 1, true), darkExhaustMat);
    towerStack.position.set(0, 10.4, 0);
    towerGrp.add(towerStack);

    const stackRim = new THREE.Mesh(new THREE.TorusGeometry(3.6, 0.16, 12, 32), steelShellMat);
    stackRim.rotation.x = Math.PI / 2;
    stackRim.position.set(0, 11.4, 0);
    towerGrp.add(stackRim);

    // Fan Motor Support Bridge Beams
    const motorBeam = new THREE.Mesh(new THREE.BoxGeometry(7.2, 0.2, 0.2), gantryMat);
    motorBeam.position.set(0, 10.4, 0);
    towerGrp.add(motorBeam);

    const towerMotor = new THREE.Mesh(new THREE.CylinderGeometry(0.6, 0.6, 0.85, 16), motorBlueMat);
    towerMotor.position.set(0, 10.4, 0);
    towerGrp.add(towerMotor);

    // Induced-Draft Top Axial Cooling Fan Rotor
    towerFanRotor = new THREE.Group();
    towerFanRotor.position.set(0, 10.8, 0);

    const tHub = new THREE.Mesh(new THREE.CylinderGeometry(0.8, 0.8, 0.35, 16), motorBlueMat);
    towerFanRotor.add(tHub);

    // 6 Wide-Chord Cooling Tower Blades
    for (let i = 0; i < 6; i++) {
      const bGrp = new THREE.Group();
      bGrp.rotation.y = (i * Math.PI) / 3;

      const tBlade = new THREE.Mesh(new THREE.BoxGeometry(2.5, 0.06, 0.52), stainlessMat);
      tBlade.position.set(1.7, 0, 0);
      tBlade.rotation.x = 0.28;
      bGrp.add(tBlade);

      towerFanRotor.add(bGrp);
    }
    towerGrp.add(towerFanRotor);

    // Cooling Tower Rising Vapor / Mist Particles
    const mistGeo = new THREE.BufferGeometry();
    const mistCount = 45;
    const mistPos = new Float32Array(mistCount * 3);
    for (let m = 0; m < mistCount; m++) {
      const rad = Math.random() * 2.8;
      const ang = Math.random() * Math.PI * 2;
      mistPos[m * 3] = Math.cos(ang) * rad;
      mistPos[m * 3 + 1] = 11.4 + Math.random() * 7.5;
      mistPos[m * 3 + 2] = Math.sin(ang) * rad;
    }
    mistGeo.setAttribute("position", new THREE.BufferAttribute(mistPos, 3));
    const puff = document.createElement("canvas");
    puff.width = puff.height = 64;
    const pc = puff.getContext("2d"), fade = pc.createRadialGradient(32, 32, 0, 32, 32, 32);
    fade.addColorStop(0, "rgba(255,255,255,1)");
    fade.addColorStop(1, "rgba(255,255,255,0)");
    pc.fillStyle = fade;
    pc.fillRect(0, 0, 64, 64);
    const mistMat = new THREE.PointsMaterial({
      map: new THREE.CanvasTexture(puff),
      depthWrite: false,
      color: 0xe2e8f0,
      size: 1.8,
      transparent: true,
      opacity: 0.35,
      blending: THREE.AdditiveBlending
    });
    coolingTowerMist = new THREE.Points(mistGeo, mistMat);
    towerGrp.add(coolingTowerMist);

    // Circulating Cooling Water Pipes between Tower and Condenser (Orthogonal with Elbows)
    // CW Supply (Cold, Dark Blue): from Tower basin (x = -0.8, y = 1.9, z = 0.8) to C-101 cwInNoz (x = 18.1, y = 1.9, z = 0.8)
    const cwSupplyPipe = new THREE.Mesh(new THREE.CylinderGeometry(0.35, 0.35, 18.9, 16), pipeMat("coolant"));
    cwSupplyPipe.rotation.z = Math.PI / 2;
    cwSupplyPipe.position.set(8.65, 1.9, 0.8);
    waterCondenserGroup.add(cwSupplyPipe);

    // CW Return (Warm, Cyan): from C-101 cwOutNoz (x = 18.1, y = 2.9, z = -0.8) -> riser at x = 16.0 -> Tower header (x = -0.8, y = 7.0, z = -0.8)
    const cwRetMat = pipeMat("coolant_out");
    const cwRetHoriz1 = new THREE.Mesh(new THREE.CylinderGeometry(0.35, 0.35, 1.5, 16), cwRetMat);
    cwRetHoriz1.rotation.z = Math.PI / 2;
    cwRetHoriz1.position.set(17.35, 2.9, -0.8);
    waterCondenserGroup.add(cwRetHoriz1);

    const cwElbow1 = new THREE.Mesh(
      new THREE.TubeGeometry(
        new THREE.QuadraticBezierCurve3(
          new THREE.Vector3(16.6, 2.9, -0.8),
          new THREE.Vector3(16.0, 2.9, -0.8),
          new THREE.Vector3(16.0, 3.5, -0.8)
        ), 12, 0.35, 16, false
      ),
      cwRetMat
    );
    waterCondenserGroup.add(cwElbow1);

    const cwRetRiser = new THREE.Mesh(new THREE.CylinderGeometry(0.35, 0.35, 2.9, 16), cwRetMat);
    cwRetRiser.position.set(16.0, 4.95, -0.8);
    waterCondenserGroup.add(cwRetRiser);

    const cwElbow2 = new THREE.Mesh(
      new THREE.TubeGeometry(
        new THREE.QuadraticBezierCurve3(
          new THREE.Vector3(16.0, 6.4, -0.8),
          new THREE.Vector3(16.0, 7.0, -0.8),
          new THREE.Vector3(15.4, 7.0, -0.8)
        ), 12, 0.35, 16, false
      ),
      cwRetMat
    );
    waterCondenserGroup.add(cwElbow2);

    const cwReturnPipe = new THREE.Mesh(new THREE.CylinderGeometry(0.35, 0.35, 16.2, 16), cwRetMat);
    cwReturnPipe.rotation.z = Math.PI / 2;
    cwReturnPipe.position.set(7.3, 7.0, -0.8);
    waterCondenserGroup.add(cwReturnPipe);

    towerGrp.userData = { id: "node_condenser", name: "Mekanik Çekmeli Sulu Soğutma Kulesi (CT-101)", type: "condenser" };
    waterCondenserGroup.add(towerGrp);
    interactiveObjects.push(towerBody);
    towerBody.userData = towerGrp.userData;

    plant3DGroup.add(waterCondenserGroup);

    // Initial Condenser Visibility based on initialData or latestCalcResult (Default: ACC / "air")
    const initCond = (typeof initialData !== "undefined" && initialData && (initialData.condenser_type || (initialData.condenser && initialData.condenser.type))) ||
                     (window.latestCalcResult && window.latestCalcResult.condenser && window.latestCalcResult.condenser.type) || "air";
    const isAirInit = (initCond === "air" || initCond === "acc" || initCond === "hava" || initCond === "air_cooled");
    accGroup.visible = isAirInit;
    waterCondenserGroup.visible = !isAirInit;

    // Centrifugal pump set along x: base frame, bearing housing, coupling guard, finned motor with fan cowl and terminal box
    const pumpSet = (axisY, s) => {
      const k = partKit(), X = d => -1.0 * s + d * s;
      k.box(4.9 * s, 0.16, 2.0 * s, steelShellMat, X(1.25), 0.78, 0);
      k.box(0.5 * s, axisY - 0.8, 1.0 * s, paintMat, X(0), (axisY + 0.8) / 2, 0);
      k.rod(1.12 * s, 0.16 * s, paintMat, X(0.42), axisY, 0, "x");
      k.bolts(1.02 * s, 12, stainlessMat, X(0.42), axisY, 0, "x", 0.06 * s, 0.32 * s);
      k.rod(0.5 * s, 0.9 * s, paintMat, X(0.95), axisY, 0, "x");
      k.box(0.4 * s, axisY - 0.8, 0.7 * s, paintMat, X(1.1), (axisY + 0.8) / 2, 0);
      k.rod(0.42 * s, 0.55 * s, guardMat, X(1.6), axisY, 0, "x");
      k.rod(0.78 * s, 1.5 * s, motorBlueMat, X(2.65), axisY, 0, "x");
      for (let i = 0; i < 20; i++) k.add(new THREE.BoxGeometry(1.4 * s, 0.05 * s, 0.16 * s).translate(0, 0, 0.84 * s).rotateX(i * Math.PI / 10), motorBlueMat, X(2.65), axisY, 0);
      k.rod(0.86 * s, 0.35 * s, darkExhaustMat, X(3.55), axisY, 0, "x");
      k.box(0.6 * s, 0.45 * s, 0.5 * s, darkExhaustMat, X(2.5), axisY + 1.05 * s, 0);
      [2.2, 3.1].forEach(d => k.box(0.3 * s, axisY - 0.8, 1.4 * s, motorBlueMat, X(d), (axisY + 0.8) / 2, 0));
      return k;
    };

    // F. Kızgın Yağ Sirkülasyon Pompası (P-101 - API 610 End-Suction Centrifugal)
    const pumpGrp = new THREE.Group();
    pumpGrp.position.set(34, 0, -2);

    const pumpVolute = new THREE.Mesh(new THREE.CylinderGeometry(1.0, 1.0, 0.75, 32), paintMat.clone());
    pumpVolute.rotation.z = Math.PI / 2;
    pumpVolute.position.set(-1.0, 1.85, 0);
    pumpVolute.castShadow = true;
    pumpGrp.add(pumpVolute);

    const pk = pumpSet(1.8, 1);
    pk.rod(0.42, 1.0, stainlessMat, -1.8, 1.8, 0, "x");
    pk.rod(0.42 * 1.55, 0.16, stainlessMat, -2.2, 1.8, 0, "x");
    pk.rod(0.38, 1.0, stainlessMat, -1.0, 2.8, 0, "y");
    pk.rod(0.38 * 1.55, 0.16, stainlessMat, -1.0, 3.05, 0, "y");
    pumpGrp.add(pk.bake());

    pumpGrp.userData = { id: "node_pump", name: "Kızgın Yağ Sirkülasyon Pompası", type: "pump" };
    plant3DGroup.add(pumpGrp);
    interactiveObjects.push(pumpVolute);
    pumpVolute.userData = pumpGrp.userData;

    // G. Siklopentan Besleme Pompası (CP-Pump - API 610)
    const cpPumpGrp = new THREE.Group();
    cpPumpGrp.position.set(-15, 0, 12);

    const cpVolute = new THREE.Mesh(new THREE.CylinderGeometry(0.72, 0.72, 0.65, 32), paintMat.clone());
    cpVolute.rotation.z = Math.PI / 2;
    cpVolute.position.set(-0.8, 1.52, 0);
    cpVolute.castShadow = true;
    cpPumpGrp.add(cpVolute);

    const cpk = pumpSet(1.5, 0.8);
    cpk.rod(0.32, 1.0, stainlessMat, -0.8, 1.5, 0.95, "z");
    cpk.rod(0.32 * 1.55, 0.16, stainlessMat, -0.8, 1.5, 1.35, "z");
    cpk.rod(0.30, 1.0, stainlessMat, -0.8, 2.3, 0, "y");
    cpk.rod(0.30 * 1.55, 0.16, stainlessMat, -0.8, 2.55, 0, "y");
    cpPumpGrp.add(cpk.bake());

    cpPumpGrp.userData = { id: "node_cp_pump", name: "Siklopentan Besleme Pompası", type: "cp_pump" };
    plant3DGroup.add(cpPumpGrp);
    interactiveObjects.push(cpVolute);
    cpVolute.userData = cpPumpGrp.userData;

    // H. İsteğe Bağlı Reküperatör (HE-9302)
    recupGroup = new THREE.Group();
    recupGroup.position.set(18, 0, 20);
    const recupShellMat = new THREE.MeshStandardMaterial({ color: 0x0d9488, metalness: 0.35, roughness: 0.30 });
    const recupMat = new THREE.MeshStandardMaterial({ color: 0x0f766e, metalness: 0.40, roughness: 0.32 });
    const recupPlinthMat = new THREE.MeshStandardMaterial({ color: 0x94a3b8, metalness: 0.05, roughness: 0.85 });
    const recupPlinth = new THREE.Mesh(new THREE.BoxGeometry(7.2, 0.35, 2.8), recupPlinthMat);
    recupPlinth.position.set(0, 0.175, 0);
    recupGroup.add(recupPlinth);
    const recupShell = new THREE.Mesh(new THREE.CylinderGeometry(1.15, 1.15, 8.2, 24), recupShellMat);
    recupShell.rotation.z = Math.PI / 2;
    recupShell.position.set(0, 2.3, 0);
    recupShell.castShadow = true;
    recupGroup.add(recupShell);
    // Dished elliptical heads at both shell ends
    [-4.1, 4.1].forEach(hx => {
      const head = new THREE.Mesh(new THREE.SphereGeometry(1.15, 16, 12), recupShellMat);
      head.scale.set(0.45, 1.0, 1.0);
      head.position.set(hx, 2.3, 0);
      recupGroup.add(head);
    });
    [-2.8, 2.8].forEach(sx => {
      const saddle = new THREE.Mesh(new THREE.BoxGeometry(0.6, 1.25, 2.1), steelShellMat);
      saddle.position.set(sx, 0.975, 0);
      recupGroup.add(saddle);
    });
    // 4 flanged nozzle stubs (2 top LP vapor, 2 side HP liquid) toggled with recupGroup
    [[-2.2, 3.65, 0], [2.2, 3.65, 0]].forEach(([nx, ny, nz]) => {
      const stub = new THREE.Mesh(new THREE.CylinderGeometry(0.32, 0.32, 1.2, 14), recupMat);
      stub.position.set(nx, ny, nz);
      const flange = new THREE.Mesh(new THREE.CylinderGeometry(0.48, 0.48, 0.14, 14), steelShellMat);
      flange.position.set(nx, ny + 0.56, nz);
      recupGroup.add(stub, flange);
    });
    [[-2.2, 2.3, -1.45], [2.2, 2.3, -1.45]].forEach(([nx, ny, nz]) => {
      const stub = new THREE.Mesh(new THREE.CylinderGeometry(0.24, 0.24, 0.9, 14), recupMat);
      stub.rotation.x = Math.PI / 2;
      stub.position.set(nx, ny, nz);
      const flange = new THREE.Mesh(new THREE.CylinderGeometry(0.38, 0.38, 0.12, 14), steelShellMat);
      flange.rotation.x = Math.PI / 2;
      flange.position.set(nx, ny, nz - 0.42);
      recupGroup.add(stub, flange);
    });
    recupGroup.visible = Boolean(typeof initialData !== "undefined" && initialData && initialData.enable_recuperator);
    recupGroup.userData = { id: "node_recuperator", name: "Reküperatör (HE-9302)", type: "recuperator" };
    recupShell.userData = recupGroup.userData;
    plant3DGroup.add(recupGroup);
    interactiveObjects.push(recupShell);
  }

  /* -------------------------------------------------------------------------
   * 4. Traditional Plant Orthogonal Piping System (Düz Boru, Dirsek, U-Turn, Flanş)
   * ------------------------------------------------------------------------- */
  function buildOrthogonalPipingNetwork() {
    const flangeMat = new THREE.MeshStandardMaterial({ color: 0xcbd5e1, metalness: 0.38, roughness: 0.28 });
    const valveMat = new THREE.MeshStandardMaterial({ color: 0x0284c7, metalness: 0.32, roughness: 0.35 });
    const stainlessMat = new THREE.MeshStandardMaterial({ color: 0xf1f5f9, metalness: 0.35, roughness: 0.28 });

    // --- PIPING ELEMENT HELPERS ---

    // 1. Düz Boru Parçası (Straight Pipe Spool)
    function addStraightSpool(p1, p2, radius, mat, parentGrp) {
      const v1 = (p1 instanceof THREE.Vector3) ? p1 : new THREE.Vector3(p1[0], p1[1], p1[2]);
      const v2 = (p2 instanceof THREE.Vector3) ? p2 : new THREE.Vector3(p2[0], p2[1], p2[2]);
      const dist = v1.distanceTo(v2);
      if (dist < 0.05) return;

      const cylGeo = new THREE.CylinderGeometry(radius, radius, dist, 16);
      const mesh = new THREE.Mesh(cylGeo, mat);
      mesh.castShadow = true;

      // Position at midpoint
      mesh.position.copy(v1).add(v2).multiplyScalar(0.5);

      // Rotate cylinder (default orientation along Y) to align with direction vector
      const dir = new THREE.Vector3().subVectors(v2, v1).normalize();
      const up = new THREE.Vector3(0, 1, 0);
      if (!dir.equals(up)) {
        if (dir.equals(new THREE.Vector3(0, -1, 0))) {
          mesh.rotation.z = Math.PI;
        } else {
          mesh.quaternion.setFromUnitVectors(up, dir);
        }
      }

      (parentGrp || plant3DGroup).add(mesh);
      return mesh;
    }

    // 2. Standart 90° Dirsek (90° Butt-Weld Elbow — C1 Tangent-Continuous)
    function addElbow90(center, dirIn, dirOut, bendRadius, pipeRadius, mat, parentGrp) {
      const c = (center instanceof THREE.Vector3) ? center : new THREE.Vector3(center[0], center[1], center[2]);
      const dIn = dirIn.clone().normalize();
      const dOut = dirOut.clone().normalize();

      // Exact weld endpoints matching incoming spool endPt and outgoing spool startPt
      const pStart = c.clone().addScaledVector(dIn, -bendRadius);
      const pEnd = c.clone().addScaledVector(dOut, bendRadius);

      const curve = new THREE.QuadraticBezierCurve3(pStart, c, pEnd);
      const tubeGeo = new THREE.TubeGeometry(curve, 14, pipeRadius, 16, false);
      const mesh = new THREE.Mesh(tubeGeo, mat);
      mesh.castShadow = true;

      (parentGrp || plant3DGroup).add(mesh);
      return mesh;
    }

    // 3. Flanş Çifti (Flange Pair)
    function addFlangePair(position, axisDir, pipeRadius, parentGrp) {
      const p = (position instanceof THREE.Vector3) ? position : new THREE.Vector3(position[0], position[1], position[2]);
      const dir = axisDir.clone().normalize();
      const flGeo = new THREE.CylinderGeometry(pipeRadius * 1.55, pipeRadius * 1.55, 0.22, 18);
      const flMesh = new THREE.Mesh(flGeo, flangeMat);
      flMesh.position.copy(p);

      const up = new THREE.Vector3(0, 1, 0);
      if (!dir.equals(up)) {
        if (dir.y < -0.9999) {
          flMesh.rotation.z = Math.PI;
        } else {
          flMesh.quaternion.setFromUnitVectors(up, dir);
        }
      }
      (parentGrp || plant3DGroup).add(flMesh);
    }

    // 4. Geleneksel Ortogonal Hat Oluşturucu (Build Orthogonal Line with Elbows & Flanges)
    function buildOrthogonalRun(waypoints, pipeRadius, mat, parentGrp) {
      const rawPts = waypoints.map(wp => (wp instanceof THREE.Vector3) ? wp.clone() : new THREE.Vector3(...wp));
      // Filter out collinear or duplicate intermediate points so straight spools are never broken
      const pts = [rawPts[0]];
      for (let k = 1; k < rawPts.length - 1; k++) {
        const prev = pts[pts.length - 1];
        const curr = rawPts[k];
        const next = rawPts[k + 1];
        if (curr.distanceTo(prev) < 0.05 || next.distanceTo(curr) < 0.05) continue;
        const d1 = new THREE.Vector3().subVectors(curr, prev).normalize();
        const d2 = new THREE.Vector3().subVectors(next, curr).normalize();
        if (d1.dot(d2) > 0.995) continue;
        pts.push(curr);
      }
      pts.push(rawPts[rawPts.length - 1]);

      const baseBend = Math.min(0.8, pipeRadius * 2.2);
      const cornerRadii = new Array(pts.length).fill(0);
      for (let k = 1; k < pts.length - 1; k++) {
        const lenPrev = pts[k].distanceTo(pts[k - 1]);
        const lenNext = pts[k + 1].distanceTo(pts[k]);
        cornerRadii[k] = Math.min(baseBend, 0.42 * lenPrev, 0.42 * lenNext);
      }

      for (let i = 0; i < pts.length - 1; i++) {
        const pA = pts[i];
        const pB = pts[i + 1];
        const segDir = new THREE.Vector3().subVectors(pB, pA).normalize();

        const startPt = pA.clone().addScaledVector(segDir, cornerRadii[i]);
        const endPt = pB.clone().addScaledVector(segDir, -cornerRadii[i + 1]);

        addStraightSpool(startPt, endPt, pipeRadius, mat, parentGrp);

        // Add 90° elbow at corner welding endPt of segment i to startPt of segment i+1
        if (i < pts.length - 2) {
          const pC = pts[i + 2];
          const nextDir = new THREE.Vector3().subVectors(pC, pB).normalize();
          addElbow90(pB, segDir, nextDir, cornerRadii[i + 1], pipeRadius, mat, parentGrp);
        }
      }

      // Add connection flanges at line start and end
      const firstDir = new THREE.Vector3().subVectors(pts[1], pts[0]).normalize();
      addFlangePair(pts[0], firstDir, pipeRadius, parentGrp);

      const lastIdx = pts.length - 1;
      const lastDir = new THREE.Vector3().subVectors(pts[lastIdx], pts[lastIdx - 1]).normalize();
      addFlangePair(pts[lastIdx], lastDir, pipeRadius, parentGrp);
    }

    // --- PLANT PIPING NETWORK EXECUTION ---

    // A. Manifoldlar (Headers)
    // 1. Üst Sıcak Yağ Toplama Manifoldu (Hot Collection Header - High Elevation Y = 11.2)
    // 2. Alt Soğuk Yağ Dağıtım Manifoldu (Cold Distribution Header - Mid Elevation Y = 4.2)
    // One length per boiler place; the west end flanges move to the last boiler in use
    whruXCoords.forEach((x, i) => {
      const x1 = i < 4 ? whruXCoords[i + 1] : 14;
      addStraightSpool([x, 11.2, -12], [x1, 11.2, -12], 0.70, pipeMat('oil_sup'), places3D[i]);
      addStraightSpool([x, 4.2, -24], [x1, 4.2, -24], 0.70, pipeMat('oil_mixed'), places3D[i]);
    });
    headerEnds3D = new THREE.Group();
    plant3DGroup.add(headerEnds3D);
    [[11.2, -12], [4.2, -24]].forEach(([y, z]) => {
      addFlangePair([0, y, z], new THREE.Vector3(-1, 0, 0), 0.70, headerEnds3D);
      addFlangePair([14, y, z], new THREE.Vector3(1, 0, 0), 0.70);
    });

    // B. Kazan Bağlantı Branşmanları (WHRU Boilers 1..5 Risers & Drops)
    whruXCoords.forEach((x, idx) => {
      const riserGroup = new THREE.Group();

      // Kazan Çıkışından Üst Sıcak Manifolda Ortogonal Düşüş Hattı (Hot Drop)
      const hotDropWaypoints = [
        new THREE.Vector3(x + 3.8, 10.0, -18),  // Boiler outlet nozzle
        new THREE.Vector3(x + 3.8, 11.2, -18),  // Vertical spool up to rack level
        new THREE.Vector3(x + 3.8, 11.2, -12),  // Horizontal cross spool along Z to manifold
        new THREE.Vector3(x, 11.2, -12)          // Tie-in tee to Hot Collection Header
      ];
      buildOrthogonalRun(hotDropWaypoints, 0.32, pipeMat('oil_sup'), riserGroup);

      // Alt Manifolddan Kazan Girişine Ortogonal Besleme Hattı (Cold Riser)
      const coldRiserWaypoints = [
        new THREE.Vector3(x, 4.2, -24),          // Tie-in tee on Cold Distribution Header
        new THREE.Vector3(x + 3.8, 4.2, -24),  // Horizontal spool along X
        new THREE.Vector3(x + 3.8, 4.2, -18),  // Horizontal spool along Z to boiler
        new THREE.Vector3(x + 3.8, 2.5, -18)   // Vertical drop into boiler inlet nozzle
      ];
      buildOrthogonalRun(coldRiserWaypoints, 0.32, pipeMat('oil_mixed'), riserGroup);

      riserGroup.userData = { boilerIndex: idx + 1 };
      plant3DGroup.add(riserGroup);
      boilerRisers3D.push(riserGroup);
    });

    // C. Kızgın Yağ İletim Hattı (Hot Manifold -> 3-Yollu Vana V-101 -> Superheater SH)
    // Kuzey (z = -21.0) koridorundan yaklaşarak Siklopentan buhar hattından (z = -6.0) tamamen ayrışır
    const hotToShWaypoints = [
      new THREE.Vector3(14.0, 11.2, -12.0),  // Hot Collection Header east flange
      new THREE.Vector3(16.5, 11.2, -12.0),  // Continue east along Hot Header axis
      new THREE.Vector3(16.5, 7.8, -12.0),   // Vertical drop through V-101 3-way valve at (16.5, 9.5, -12.0)
      new THREE.Vector3(16.5, 7.8, -21.0),   // Turn north along -Z to dedicated oil approach corridor
      new THREE.Vector3(24.5, 7.8, -21.0),   // Run east behind SH West Channel Head
      new THREE.Vector3(24.5, 7.8, -18.0),   // Turn south to SH centerline above shNozIn
      new THREE.Vector3(24.5, 6.5, -18.0)    // Coaxial vertical drop into SH top nozzle (shNozIn)
    ];
    buildOrthogonalRun(hotToShWaypoints, 0.42, pipeMat('oil_sh_in'));

    // 3-Yollu By-pass Vana Gövdesi (V-101)
    const valveBody = new THREE.Mesh(new THREE.SphereGeometry(0.85, 24, 18), valveMat.clone());
    valveBody.position.set(16.5, 9.5, -12.0);
    valveBody.userData = { id: "node_valve", name: "Oransal 3-Yollu By-Pass Vanası (V-101)", type: "valve" };
    plant3DGroup.add(valveBody);
    interactiveObjects.push(valveBody);
    const valveActuator = new THREE.Mesh(new THREE.CylinderGeometry(0.5, 0.5, 1.0, 16), stainlessMat);
    valveActuator.position.set(17.5, 9.5, -12.0);
    valveActuator.rotation.z = Math.PI / 2;
    plant3DGroup.add(valveActuator);

    // 3-Yollu By-pass Hattı (V-101 3. Port -> Kızgın Yağ Pompası P-101 Emiş / Upstream Hattı)
    const v101BypassWaypoints = [
      new THREE.Vector3(16.5, 9.5, -12.0),   // V-101 3rd port (south bypass port)
      new THREE.Vector3(16.5, 9.5, -2.0),    // Run south along +Z to P-101 suction plane (z = -2.0)
      new THREE.Vector3(16.5, 1.8, -2.0),    // Vertical drop to P-101 suction centerline elevation (y = 1.8)
      new THREE.Vector3(28.0, 1.8, -2.0)     // Tie into P-101 suction return line UPSTREAM of P-101
    ];
    buildOrthogonalRun(v101BypassWaypoints, 0.38, pipeMat('bypass'));

    // D. Kızgın Yağ: Superheater (SH) Çıkışı -> Evaporatör (PH) Girişi (Seri Bağlantı)
    // Güney (z = -13.5) koridorundan giderek kuzeydeki (z = -21.5) Siklopentan buhar köprüsünden ayrışır
    const shToPhWaypoints = [
      new THREE.Vector3(28.0, 1.5, -18.0),   // SH bottom shell outlet nozzle flange (shNozOut)
      new THREE.Vector3(28.0, 0.4, -18.0),   // Coaxial vertical drop to sleeper level
      new THREE.Vector3(28.0, 0.4, -13.5),   // Offset south along Z to sleeper corridor (clears PH saddles)
      new THREE.Vector3(41.5, 0.4, -13.5),   // Run east along sleeper corridor
      new THREE.Vector3(41.5, 8.6, -13.5),   // Vertical riser to overhead tier on south side
      new THREE.Vector3(41.5, 8.6, -18.0),   // Turn north to PH centerline
      new THREE.Vector3(41.5, 7.4, -18.0)    // Coaxial vertical drop into PH top oil inlet nozzle (phNozOilIn)
    ];
    buildOrthogonalRun(shToPhWaypoints, 0.40, pipeMat('oil_mid'));

    // E. Kızgın Yağ: Evaporatör (PH) Çıkışı -> Sirkülasyon Pompası (P-101 Emiş / Upstream)
    const phToPumpWaypoints = [
      new THREE.Vector3(48.0, 1.5, -18.0),   // PH bottom shell outlet nozzle (phNozOilOut)
      new THREE.Vector3(48.0, 0.4, -18.0),   // Coaxial vertical drop to sleeper level
      new THREE.Vector3(48.0, 0.4, -6.5),    // Run south along Z on sleeper (clears P-101 plinth)
      new THREE.Vector3(28.0, 0.4, -6.5),    // Run west past P-101 pump to suction mixer alignment
      new THREE.Vector3(28.0, 1.8, -6.5),    // Vertical rise to P-101 suction centerline (y = 1.8)
      new THREE.Vector3(28.0, 1.8, -2.0),    // Turn south to P-101 suction axis (Mixer Tee with V-101 bypass!)
      new THREE.Vector3(31.8, 1.8, -2.0)     // Coaxial axial entry into P-101 suction nozzle (pumpSuctionNoz)
    ];
    buildOrthogonalRun(phToPumpWaypoints, 0.42, pipeMat('oil_ret'));

    // F. Kızgın Yağ: Pompa Basma (Discharge / Downstream) -> Alt Dağıtım Manifoldu (Cold Header)
    const pumpToManifoldWaypoints = [
      new THREE.Vector3(33.0, 2.6, -2.0),    // P-101 top discharge nozzle (pumpDischargeNoz)
      new THREE.Vector3(33.0, 4.2, -2.0),    // Coaxial vertical riser to mid rack level
      new THREE.Vector3(33.0, 4.2, -24.0),   // Cross north along Z to Cold Manifold alignment
      new THREE.Vector3(14.0, 4.2, -24.0)    // Coaxial entry into Cold Distribution Header
    ];
    buildOrthogonalRun(pumpToManifoldWaypoints, 0.42, pipeMat('oil_mixed'));

    // G. Kondenser ve Soğutma Moduna Göre Ayrışan Borulama Grupları
    accPipingGroup = new THREE.Group();
    waterPipingGroup = new THREE.Group();

    // G1. ACC: İki Alt Kondensat Kolektörünü (z=37.8 ve z=26.2) Birleştiren Batı Manifoldu -> P-102 Emiş
    // ACC kolonları (x=-22, -8, +6) ve çapraz rüzgar gergileri ile hiçbir çakışma olmadan batı ucundan (x=-24.6) iner
    addFlangePair([-24.6, 5.3, 26.2], new THREE.Vector3(1, 0, 0), 0.35, accPipingGroup);
    const condToPumpWaypoints = [
      new THREE.Vector3(-24.6, 5.3, 37.8),   // ACC rear bottom condensate header west nozzle (z = 32 + 5.8)
      new THREE.Vector3(-24.6, 5.3, 24.0),   // Collects front header at z = 26.2 and exits north of ACC deck
      new THREE.Vector3(-24.6, 1.5, 24.0),   // Vertical downcomer in open air to sleeper elevation (y = 1.5)
      new THREE.Vector3(-15.8, 1.5, 24.0),   // East sleeper run north of ACC pedestals to P-102 suction axis
      new THREE.Vector3(-15.8, 1.5, 13.5)    // Coaxial north entry into P-102 suction nozzle (cpSuctionNoz)
    ];
    buildOrthogonalRun(condToPumpWaypoints, 0.30, pipeMat('cp_cond'), accPipingGroup);

    // G2. Su Soğutmalı: Yüzey Kondenseri Hotwell -> Besleme Pompası (P-102) [Kule Etrafından Bypass]
    const waterCondToPumpWaypoints = [
      new THREE.Vector3(14.0, 1.5, 31.2),    // Surface condenser C-101 hotwell side nozzle (hotwellNoz)
      new THREE.Vector3(14.0, 1.5, 24.0),    // Coaxial north run clearing Cooling Tower CT-101 basin (z=26..38)
      new THREE.Vector3(-15.8, 1.5, 24.0),   // West sleeper run north of Cooling Tower
      new THREE.Vector3(-15.8, 1.5, 13.5)    // Coaxial north run into P-102 suction nozzle (cpSuctionNoz)
    ];
    buildOrthogonalRun(waterCondToPumpWaypoints, 0.30, pipeMat('cp_cond'), waterPipingGroup);

    // H. Siklopentan ORC Hattı 2: Besleme Pompası (P-102) -> Evaporatör/Ön Isıtıcı (PH)
    const pumpToPhWaypoints = [
      new THREE.Vector3(-15.8, 2.3, 12.0),   // P-102 top discharge nozzle (cpDischargeNoz)
      new THREE.Vector3(-15.8, 3.5, 12.0),   // Coaxial vertical riser to liquid rack elevation
      new THREE.Vector3(36.5, 3.5, 12.0),    // East pipe rack transfer run across plant
      new THREE.Vector3(36.5, 3.5, -18.0),   // North cross run to PH centerline
      new THREE.Vector3(38.5, 3.5, -18.0)    // Coaxial east run into PH front channel nozzle (phNozLiqIn)
    ];
    buildOrthogonalRun(pumpToPhWaypoints, 0.30, pipeMat('cp_liq'));

    // I. Siklopentan ORC Hattı 3: Evaporatör (PH) -> Superheater (SH) [Doymuş Buhar Girişi]
    // Kuzey (z = -21.5) koridorundan giderek Kızgın Yağ ara bağlantı hattından (z = -13.5) tamamen ayrışır
    const phToShVaporWaypoints = [
      new THREE.Vector3(45.0, 7.8, -18.0),   // PH top vapor dome flange (phDomeFlange)
      new THREE.Vector3(45.0, 9.8, -18.0),   // Coaxial vertical riser above PH dome
      new THREE.Vector3(45.0, 9.8, -21.5),   // Offset north to dedicated vapor corridor (z = -21.5)
      new THREE.Vector3(33.8, 9.8, -21.5),   // West overhead bridge behind PH and SH
      new THREE.Vector3(33.8, 3.6, -21.5),   // Vertical drop to SH centerline elevation (y = 3.6)
      new THREE.Vector3(33.8, 3.6, -18.0),   // Turn south to SH East Channel Head axis
      new THREE.Vector3(32.2, 3.6, -18.0)    // Coaxial west entry into SH East Channel nozzle (shVapIn)
    ];
    buildOrthogonalRun(phToShVaporWaypoints, 0.38, pipeMat('cp_vap'));

    // J. Siklopentan ORC Hattı 4: Superheater (SH) -> Türbin HP Girişi (GENLEŞME LUPU / U-TURN İLE)
    // Kuzeyden (z = 26.0 -> 32.0, y = 7.2) türbin HP salyangozuna yaklaşarak z = 32.0'deki egzoz hattından tamamen ayrışır
    const shToTurbWaypoints = [
      new THREE.Vector3(20.5, 5.6, -18.0),   // SH West Channel Head top vapor nozzle (shVapOut)
      new THREE.Vector3(20.5, 11.8, -18.0),  // Coaxial vertical riser to high pipe rack level
      new THREE.Vector3(20.5, 11.8, -6.0),   // Run south along +Z clearing SH and hot oil lines completely
      new THREE.Vector3(26.0, 11.8, -6.0),   // Turn east onto main north-south pipe rack (x = 26.0)
      new THREE.Vector3(26.0, 11.8, 2.0),    // Straight run on high rack along Z
      // --- U-TURN THERMAL EXPANSION LOOP (GENLEŞME LUPU) ---
      new THREE.Vector3(29.5, 11.8, 2.0),    // Turn +X (Loop arm 1)
      new THREE.Vector3(29.5, 11.8, 6.0),    // Turn +Z (Loop bridge)
      new THREE.Vector3(26.0, 11.8, 6.0),    // Turn -X (Loop arm 2)
      // ----------------------------------------------------
      new THREE.Vector3(26.0, 11.8, 26.0),   // Continue south along rack to north side of turbine skid (z = 26.0)
      new THREE.Vector3(34.5, 11.8, 26.0),   // Turn east to turbine HP inlet scroll plane (x = 34.5)
      new THREE.Vector3(34.5, 7.2, 26.0),    // Drop to turbine inlet approach elevation (y = 7.2)
      new THREE.Vector3(34.5, 7.2, 32.0),    // Run south through Trip & Throttle Valve (z = 29.0) to HP nozzle axis
      new THREE.Vector3(34.5, 5.6, 32.0)     // Coaxial vertical drop into Turbine HP Inlet Nozzle (turbInletNoz)
    ];
    buildOrthogonalRun(shToTurbWaypoints, 0.38, pipeMat('cp_sup'));

    // Türbin Acil Stop / Trip & Throttle Vanası (Giriş yaklaşım hattı üzerinde)
    const tripValve = new THREE.Mesh(new THREE.BoxGeometry(1.1, 1.1, 1.2), valveMat);
    tripValve.position.set(34.5, 7.2, 29.0);
    plant3DGroup.add(tripValve);
    const tripActuator = new THREE.Mesh(new THREE.CylinderGeometry(0.45, 0.45, 0.9, 16), stainlessMat);
    tripActuator.position.set(34.5, 8.15, 29.0);
    plant3DGroup.add(tripActuator);

    // K1. ACC: Türbin LP Egzoz Difüzörü (x=32.5) -> Hava Soğutmalı Kondenser A-Frame Doğu Tepe Başlığı (x=7.0)
    const turbToAccWaypoints = [
      new THREE.Vector3(32.5, 6.2, 32.0),    // Turbine LP exhaust diffuser top nozzle (turbExhaustNoz)
      new THREE.Vector3(32.5, 12.0, 32.0),   // Coaxial vertical riser to overhead steam manifold elevation
      new THREE.Vector3(7.0, 12.0, 32.0)     // Coaxial entry into ACC east apex steam header nozzle (accSteamInNoz)
    ];
    // Düz soğutucu: buhar hattı ünitenin üstünden geçmez, kuzey yanındaki ana kolektöre iner
    const turbToFlatAccWaypoints = [
      new THREE.Vector3(32.5, 6.2, 32.0),    // Turbine LP exhaust diffuser top nozzle (turbExhaustNoz)
      new THREE.Vector3(32.5, 9.0, 32.0),    // Vertical riser, below the HP steam line
      new THREE.Vector3(10.0, 9.0, 32.0),    // West run, stops short of the cooler's east side
      new THREE.Vector3(10.0, 9.0, 24.3),    // North, clear of the bundle
      new THREE.Vector3(10.0, 6.7, 24.3)     // Drop to the vapour manifold
    ];
    [[turbToAccWaypoints, "aframe"], [turbToFlatAccWaypoints, "flat"]].forEach(([waypoints, look]) => {
      const duct = new THREE.Group();
      duct.position.copy(accGroup.position).negate(); // waypoints are in plant coordinates
      accLooks3D[look].add(duct);
      buildOrthogonalRun(waypoints, 0.65, pipeMat('cp_exh'), duct);
    });

    // K2. Su Soğutmalı: Türbin LP Egzoz Difüzörü (x=32.5) -> Yüzey Kondenseri C-101 Buhar Giriş Kubbesi (x=14.0)
    const turbToWaterCondWaypoints = [
      new THREE.Vector3(32.5, 6.2, 32.0),    // Turbine LP exhaust diffuser top nozzle (turbExhaustNoz)
      new THREE.Vector3(32.5, 8.2, 32.0),    // Coaxial vertical riser to overhead exhaust bridge
      new THREE.Vector3(14.0, 8.2, 32.0),    // West overhead run to Surface Condenser C-101 dome axis
      new THREE.Vector3(14.0, 4.4, 32.0)     // Coaxial vertical drop into C-101 top steam dome (sDomeFlange)
    ];
    buildOrthogonalRun(turbToWaterCondWaypoints, 0.65, pipeMat('cp_exh'), waterPipingGroup);

    plant3DGroup.add(accPipingGroup);
    plant3DGroup.add(waterPipingGroup);

    // Optional HE-9302 recuperator orthogonal tie-in runs (toggled together with recupGroup)
    recupPipingGroup = new THREE.Group();
    [
      [new THREE.Vector3(15.8, 2.3, 18.13), new THREE.Vector3(15.8, 3.5, 18.13), new THREE.Vector3(15.8, 3.5, 12.0)],
      [new THREE.Vector3(20.2, 2.3, 18.13), new THREE.Vector3(20.2, 3.5, 18.13), new THREE.Vector3(20.2, 3.5, 12.0)]
    ].forEach(pts => buildOrthogonalRun(pts, 0.24, pipeMat('cp_liq'), recupPipingGroup));
    [
      [new THREE.Vector3(20.2, 4.21, 20.0), new THREE.Vector3(20.2, 9.0, 20.0), new THREE.Vector3(20.2, 9.0, 32.0)],
      [new THREE.Vector3(15.8, 4.21, 20.0), new THREE.Vector3(15.8, 9.0, 20.0), new THREE.Vector3(15.8, 9.0, 32.0)]
    ].forEach(pts => buildOrthogonalRun(pts, 0.34, pipeMat('cp_exh'), recupPipingGroup));
    recupPipingGroup.visible = Boolean(recupGroup && recupGroup.visible);
    plant3DGroup.add(recupPipingGroup);

    const initCondPipe = (typeof initialData !== "undefined" && initialData && (initialData.condenser_type || (initialData.condenser && initialData.condenser.type))) ||
                         (window.latestCalcResult && window.latestCalcResult.condenser && window.latestCalcResult.condenser.type) || "air";
    const isAirInitPipe = (initCondPipe === "air" || initCondPipe === "acc" || initCondPipe === "hava" || initCondPipe === "air_cooled");
    accPipingGroup.visible = isAirInitPipe;
    waterPipingGroup.visible = !isAirInitPipe;
  }

  /* -------------------------------------------------------------------------
   * 5. Animated 3D Flow Rings (Ortogonal Hatları İzleyen Akışkan)
   * ------------------------------------------------------------------------- */
  function buildParticleFlowStreams() {
    // Rings around the pipes that move with the fluid. Path points are [x, y, z, pipe radius from here on]; radius 0 = inside equipment
    const red = 0xef4444, yellow = 0xeab308, violet = 0xc084fc, cyan = 0x06b6d4;
    [
      // Yağ
      { fluid: "oil", flow: "oil_total", color: red, path: [["west", 11.2, -12, 0.7], [14, 11.2, -12, 0.42], [16.5, 11.2, -12], [16.5, 9.5, -12]] },
      { fluid: "oil", flow: "oil_active", color: red, path: [
        [16.5, 9.5, -12, 0.42], [16.5, 7.8, -12], [16.5, 7.8, -21], [24.5, 7.8, -21], [24.5, 7.8, -18],
        [24.5, 6.5, -18, 0], [28, 1.5, -18, 0.4], [28, 0.4, -18], [28, 0.4, -13.5], [41.5, 0.4, -13.5], [41.5, 8.6, -13.5], [41.5, 8.6, -18], [41.5, 7.4, -18]] },
      { fluid: "oil", flow: "oil_active", color: yellow, path: [
        [48, 1.5, -18, 0.42], [48, 0.4, -18], [48, 0.4, -6.5], [28, 0.4, -6.5], [28, 1.8, -6.5], [28, 1.8, -2]] },
      { fluid: "oil", flow: "oil_total", color: yellow, path: [
        [28, 1.8, -2, 0.42], [31.8, 1.8, -2, 0],
        [33, 2.6, -2, 0.42], [33, 4.2, -2], [33, 4.2, -24], [14, 4.2, -24, 0.7], ["west", 4.2, -24]] },
      { fluid: "oil", flow: "bypass", color: 0xf59e0b, path: [[16.5, 9.5, -12, 0.38], [16.5, 9.5, -2], [16.5, 1.8, -2], [28, 1.8, -2]] },
      // Buhar
      { fluid: "vapour", flow: "cp", color: 0x9333ea, path: [
        [45, 7.8, -18, 0.38], [45, 9.8, -18], [45, 9.8, -21.5], [33.8, 9.8, -21.5], [33.8, 3.6, -21.5], [33.8, 3.6, -18], [32.2, 3.6, -18]] },
      { fluid: "vapour", flow: "cp", color: violet, path: [
        [20.5, 5.6, -18, 0.38], [20.5, 11.8, -18], [20.5, 11.8, -6], [26, 11.8, -6], [26, 11.8, 2], [29.5, 11.8, 2], [29.5, 11.8, 6], [26, 11.8, 6],
        [26, 11.8, 26], [34.5, 11.8, 26], [34.5, 7.2, 26], [34.5, 7.2, 32], [34.5, 5.6, 32]] },
      { fluid: "vapour", flow: "cp", color: violet, mode: "air", look: "flat", path: [
        [32.5, 6.2, 32, 0.65], [32.5, 9, 32], [10, 9, 32], [10, 9, 24.3], [10, 6.7, 24.3, 0.7], [-18, 6.7, 24.3]] },
      { fluid: "vapour", flow: "cp", color: violet, mode: "air", look: "aframe", path: [[32.5, 6.2, 32, 0.65], [32.5, 12, 32], [7, 12, 32, 0.85], [-22, 12, 32]] },
      { fluid: "vapour", flow: "cp", color: violet, mode: "water", path: [[32.5, 6.2, 32, 0.65], [32.5, 8.2, 32], [14, 8.2, 32], [14, 4.4, 32]] },
      // Sıvı
      { fluid: "liquid", flow: "cp", color: cyan, mode: "air", look: "flat", path: [
        [2, 6.4, 38.3, 0.35], [-24.6, 6.4, 38.3], [-24.6, 6.4, 37.8], [-24.6, 5.3, 37.8, 0.3], [-24.6, 5.3, 24], [-24.6, 1.5, 24], [-15.8, 1.5, 24], [-15.8, 1.5, 13.5]] },
      { fluid: "liquid", flow: "cp", color: cyan, mode: "air", look: "aframe", path: [
        [-24.6, 5.3, 37.8, 0.3], [-24.6, 5.3, 24], [-24.6, 1.5, 24], [-15.8, 1.5, 24], [-15.8, 1.5, 13.5]] },
      { fluid: "liquid", flow: "cp", color: cyan, mode: "water", path: [[14, 1.5, 31.2, 0.3], [14, 1.5, 24], [-15.8, 1.5, 24], [-15.8, 1.5, 13.5]] },
      { fluid: "liquid", flow: "cp", color: cyan, path: [[-15.8, 2.3, 12, 0.3], [-15.8, 3.5, 12], [36.5, 3.5, 12], [36.5, 3.5, -18], [38.5, 3.5, -18]] },
      // Soğutma suyu: kuleden kondensere ve geri
      { fluid: "coolant", flow: "coolant_water", color: 0x7dd3fc, mode: "water", path: [[-8.8, 1.9, 32.8, 0.35], [10.1, 1.9, 32.8]] },
      { fluid: "coolant", flow: "coolant_water", color: 0x7dd3fc, mode: "water", path: [[10.1, 2.9, 31.2, 0.35], [8, 2.9, 31.2], [8, 7, 31.2], [-8.8, 7, 31.2]] }
    ].forEach(cfg => {
      const mesh = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.72, 1, 1.3, 18), new THREE.MeshBasicMaterial({ color: cfg.color, toneMapped: false }), 60);
      mesh.frustumCulled = false;
      plant3DGroup.add(mesh);
      const stream = { ...cfg, mesh, offset: 0, rate: 1 };
      flowStreams3D.push(stream);
      layFlowStream(stream);
    });
  }

  // "west" in a path is the west end of the oil headers, which depends on the number of units
  function layFlowStream(st) {
    const up = new THREE.Vector3(0, 1, 0), segs = [], at = p => new THREE.Vector3(p[0] === "west" ? whruXCoords[firstPlace()] + 5 : p[0], p[1], p[2]);
    let radius = 0, length = 0;
    st.path.slice(0, -1).forEach((p, i) => {
      if (p.length > 3) radius = p[3];
      const from = at(p), dir = at(st.path[i + 1]).sub(from), len = dir.length();
      dir.normalize();
      const wide = radius && Math.max(0.5, radius * 1.4);
      segs.push({ from, dir, len, turn: new THREE.Quaternion().setFromUnitVectors(up, dir), scale: new THREE.Vector3(wide, radius ? 1 : 0, wide) });
      length += len;
    });
    st.segs = segs;
    st.count = st.mesh.count = Math.min(60, Math.max(2, Math.round(length / 5)));
    st.spacing = length / st.count;
    st.offset = 0;
    placeFlowRings(st);
  }

  // Rings are alike, so moving each one by less than a spacing looks like endless flow
  let _ringMat = null;
  let _ringAt = null;
  function placeFlowRings(st) {
    if (!_ringMat) { _ringMat = new THREE.Matrix4(); _ringAt = new THREE.Vector3(); }
    let k = 0, start = 0;
    for (let i = 0; i < st.count; i++) {
      const d = st.offset + i * st.spacing;
      while (k < st.segs.length - 1 && d > start + st.segs[k].len) start += st.segs[k++].len;
      const seg = st.segs[k];
      st.mesh.setMatrixAt(i, _ringMat.compose(_ringAt.copy(seg.from).addScaledVector(seg.dir, d - start), seg.turn, seg.scale));
    }
    st.mesh.instanceMatrix.needsUpdate = true;
  }

  /* -------------------------------------------------------------------------
   * 6. Render Loop & Animation Frame
   * ------------------------------------------------------------------------- */
  let animFrameId = null;
  let is3DActive = false;
  let lastFrameTs3D = 0;

  function animate3D(ts) {
    if (!is3DActive) {
      animFrameId = null;
      return;
    }
    animFrameId = requestAnimationFrame(animate3D);
    const dt = lastFrameTs3D && ts ? Math.min(0.05, (ts - lastFrameTs3D) / 1000) : 1 / 60;
    lastFrameTs3D = ts || 0;
    const step = dt * 60;

    if (!reduceMotion3D) advance3D(step);
    place3DLabels();

    if (controls3D) controls3D.update();
    if (renderer3D && scene3D && camera3D) {
      renderer3D.render(scene3D, camera3D);
    }
  }

  // Fans, turbine and fluid particles move at speeds taken from the solved plant
  function advance3D(step = 1) {
    if (turbineRotor) turbineRotor.rotation.x += 0.09 * turbineRate3D * step;

    if (accGroup && accGroup.visible) {
      accFanRotors.forEach(r => {
        r.rotation.y += 0.045 * fanRate3D * step;
      });
    }

    // Cooling Tower Induced-Draft Top Fan Rotation
    if (waterCondenserGroup && waterCondenserGroup.visible && towerFanRotor) {
      towerFanRotor.rotation.y += 0.040 * fanRate3D * step;
    }

    // Cooling Tower Rising Vapor / Mist Particles Drift
    if (waterCondenserGroup && waterCondenserGroup.visible && coolingTowerMist) {
      const mistPos = coolingTowerMist.geometry.attributes.position.array;
      for (let m = 0; m < mistPos.length / 3; m++) {
        mistPos[m * 3 + 1] += 0.035 * step;
        if (mistPos[m * 3 + 1] > 19.0) {
          mistPos[m * 3 + 1] = 11.4;
        }
      }
      coolingTowerMist.geometry.attributes.position.needsUpdate = true;
    }

    walkers3D.forEach(w => {
      w.at += 0.022 * step; // about 1.3 m/s
      placeWalker(w);
    });

    // Flow rings along the pipes, cooling air through the fans
    flowStreams3D.forEach(st => {
      if (!st.mesh.visible) return;
      st.offset = (st.offset + 0.12 * st.rate * step) % st.spacing;
      placeFlowRings(st);
    });
    if (accGroup && accGroup.visible) {
      airArrows3D.forEach(a => {
        if (!a.mesh.visible || !a.mesh.parent.visible) return;
        a.progress = (a.progress + 0.012 * fanRate3D * step) % 1;
        placeAirArrows(a);
      });
    }
  }

  function start3DAnimation() {
    is3DActive = true;
    lastFrameTs3D = 0;
    if (!animFrameId) {
      animFrameId = requestAnimationFrame(animate3D);
    }
  }

  function stop3DAnimation() {
    is3DActive = false;
    lastFrameTs3D = 0;
    if (animFrameId) {
      cancelAnimationFrame(animFrameId);
      animFrameId = null;
    }
  }

  /* -------------------------------------------------------------------------
   * 7. Interactive Raycasting & Telemetry HUD Overlay
   * ------------------------------------------------------------------------- */
  function isObjectVisibleInHierarchy(obj) {
    let curr = obj;
    while (curr) {
      if (curr.visible === false) return false;
      curr = curr.parent;
    }
    return true;
  }

  function on3DMouseMove(event) {
    const rect = renderer3D.domElement.getBoundingClientRect();
    mouse3D.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
    mouse3D.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;

    raycaster3D.setFromCamera(mouse3D, camera3D);
    const visibleTargets = interactiveObjects.concat(pipeMeshes3D).filter(isObjectVisibleInHierarchy);
    const intersects = raycaster3D.intersectObjects(visibleTargets, false);

    if (intersects.length > 0) {
      renderer3D.domElement.style.cursor = "pointer";
      const hit = intersects[0].object;
      showFlowTip(hit.material.userData.line, event.clientX, event.clientY);
      if (hoveredObject !== hit) {
        if (hoveredObject && hoveredObject.material && hoveredObject.material.emissive) {
          hoveredObject.material.emissive.setHex(0x000000);
        }
        hoveredObject = hit;
        if (hoveredObject.material && hoveredObject.material.emissive) {
          hoveredObject.material.emissive.setHex(0x1e3a8a);
        }
      }
    } else {
      renderer3D.domElement.style.cursor = "grab";
      showFlowTip(null);
      if (hoveredObject && hoveredObject.material && hoveredObject.material.emissive) {
        hoveredObject.material.emissive.setHex(0x000000);
      }
      hoveredObject = null;
    }
  }

  function on3DMouseClick(event) {
    if (Math.hypot(event.clientX - pointerDown3D[0], event.clientY - pointerDown3D[1]) > 4) return; // end of a camera drag
    const rect = renderer3D.domElement.getBoundingClientRect();
    mouse3D.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
    mouse3D.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;

    raycaster3D.setFromCamera(mouse3D, camera3D);
    const visibleTargets = interactiveObjects.concat(pipeMeshes3D).filter(isObjectVisibleInHierarchy);
    const intersects = raycaster3D.intersectObjects(visibleTargets, false);

    if (intersects.length > 0) {
      const obj = intersects[0].object;
      const line = obj.material.userData.line;
      if (line) {
        window.focusFluid(FLOW_LINES[line].fluid);
        if (OIL_LINE_PANEL[line] && typeof selectEquipment === "function") selectEquipment(OIL_LINE_PANEL[line]);
        showFlowTip(line, event.clientX, event.clientY);
        return;
      }
      const data = obj.userData || {};
      window.selected3DObject = obj;
      show3DTelemetryHUD(data);

      if (typeof selectNode === "function" && data.id) {
        selectNode(data.id);
      }
    }
  }

  window.sync3DSelectedEquipment = function(eqId) {
    if (!is3DInitialized || !interactiveObjects.length) return;
    const canon = String(eqId || "").replace(/^node_/, "");
    if (typeof PIPE_OILS !== "undefined" && PIPE_OILS[canon]) {
      window.selected3DObject = { userData: { type: "oil_line", id: canon, name: "Kızgın Yağ Hattı" } };
      show3DTelemetryHUD(window.selected3DObject.userData);
      return;
    }
    const match = interactiveObjects.find(obj => {
      if (!isObjectVisibleInHierarchy(obj) || !obj.userData) return false;
      const uid = String(obj.userData.id || "").replace(/^node_/, "");
      if (uid === canon) return true;
      if (canon === "boiler" && uid === "boiler_1") return true;
      if (canon === "superheater" && uid === "sh") return true;
      if (canon === "preheater" && uid === "ph") return true;
      return false;
    });
    if (match) {
      window.selected3DObject = match;
      show3DTelemetryHUD(match.userData);
    }
  };

  function show3DTelemetryHUD(data) {
    const hud = document.getElementById("hud_3d_card");
    const title = document.getElementById("hud_3d_title");
    const content = document.getElementById("hud_3d_content");
    if (!hud || !title || !content) return;

    title.innerText = data.name || "Ekipman Telemetrisi";

    let html = "";
    const res = window.latestCalcResult || {};

    if (data.type === "oil_line") {
      html = oilLineTable(data.id);
    } else if (data.type === "boiler") {
      const bIdx = data.boilerIndex || 1;
      const bData = (res.boilers && res.boilers[bIdx - 1]) ? res.boilers[bIdx - 1] : null;
      const qVal = (bData && Number.isFinite(bData.Q_kW)) ? bData.Q_kW.toFixed(1) : "–";
      const tOut = (bData && Number.isFinite(bData.T_oil_out_C)) ? uT(bData.T_oil_out_C, 1) : "–";
      const mOil = (bData && Number.isFinite(bData.m_oil_kg_s)) ? uM(bData.m_oil_kg_s, 2) : "–";
      const tFgOut = (bData && Number.isFinite(bData.T_flue_out_C)) ? uT(bData.T_flue_out_C, 1) : "–";
      const dpB = (bData && Number.isFinite(bData.dp_bar)) ? uP(bData.dp_bar, 2) : "–";
      html = `
        <div><b>Isıl Kapasite:</b> <span style="color:#ef4444;font-weight:700;">${qVal} kW</span></div>
        <div><b>Kızgın Yağ Çıkışı:</b> ${tOut} (ΔP: ${dpB})</div>
        <div><b>Baca Gazı Çıkışı:</b> ${tFgOut}</div>
        <div><b>Yağ Kütlesel Debisi:</b> ${mOil}</div>
        <div><b>Borulama:</b> Ortogonal Riser & Flanşlı Çıkış</div>
        <div><b>Temel:</b> Pahlanmış Betonarme Kaide</div>
      `;
    } else if (data.type === "gas_turbine") {
      const gas = ((typeof state !== "undefined" && state.boilers) ? state.boilers[data.boilerIndex - 1] : null) || {};
      const b = (res.boilers || [])[data.boilerIndex - 1] || {};
      html = `
        <div><b>Egzoz Gazı Debisi:</b> <span style="color:#ef4444;font-weight:700;">${Number.isFinite(gas.m_flue) ? uM(gas.m_flue, 1) : "–"}</span></div>
        <div><b>Egzoz Sıcaklığı:</b> ${Number.isFinite(gas.T_flue_in) ? uT(gas.T_flue_in, 0) : "–"}</div>
        <div><b>Bağlı Kazan:</b> WHRU-${data.boilerIndex}</div>
        <div><b>Kazanda Alınan Isı:</b> ${Number.isFinite(b.Q_kW) ? b.Q_kW.toFixed(0) : "–"} kW</div>
        <div>Egzoz değerleri WHRU-${data.boilerIndex} panelinden girilir.</div>
      `;
    } else if (data.type === "grid") {
      const net = (res.orc || {}).W_net_kW, gross = (res.turbine || {}).W_el_kW;
      const own = (res.pump_oil || {}).W_kW + (res.pump_cp || {}).W_kW + (res.condenser || {}).W_parasitic_kW;
      html = `
        <div><b>Şebekeye Verilen Net Güç:</b> <span style="color:#22c55e;font-weight:700;">${Number.isFinite(net) ? net.toFixed(0) : "–"} kW</span></div>
        <div><b>Jeneratör Çıkışı:</b> ${Number.isFinite(gross) ? gross.toFixed(0) : "–"} kW</div>
        <div><b>İç Tüketim:</b> ${Number.isFinite(own) ? own.toFixed(0) : "–"} kW (pompalar ve fan)</div>
        <div>Trafo ve hat kaybı hesaba dahil değildir.</div>
      `;
    } else if (data.type === "sh") {
      const shData = res.superheater || {};
      const qSH = shData.Q_kW !== undefined ? shData.Q_kW.toFixed(1) : "–";
      const tOilIn = shData.T_oil_in !== undefined ? uT(shData.T_oil_in, 1) : "–";
      const tOilOut = shData.T_oil_out !== undefined ? uT(shData.T_oil_out, 1) : "–";
      const dtOilSh = (Number.isFinite(shData.T_oil_in) && Number.isFinite(shData.T_oil_out))
        ? ` (ΔT = ${uDT(Math.max(0, shData.T_oil_in - shData.T_oil_out), 1)})`
        : "";
      const tCpOut = shData.T_cp_out !== undefined ? uT(shData.T_cp_out, 1) : "–";
      const fluidName = String((res.orc && res.orc.fluid) ? res.orc.fluid : "Siklopentan").replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
      html = `
        <div><b>Isıl Görev:</b> <span style="color:#ef4444;font-weight:700;">${qSH} kW</span></div>
        <div><b>Kızgın Yağ:</b> ${tOilIn} → ${tOilOut}${dtOilSh}</div>
        <div><b>${fluidName} Buhar Çıkış:</b> ${tCpOut}</div>
        <div><b>Bağlantı:</b> Termal Genleşme Lupu (U-Turn) ile Türbine</div>
        <div><b>Mesnet:</b> İkiz Çelik Semer & Beton Pabuç</div>
      `;
    } else if (data.type === "ph") {
      const phData = res.boiler || {};
      const qPH = phData.Q_kW !== undefined ? phData.Q_kW.toFixed(1) : "–";
      const qSplit = (Number.isFinite(phData.Q_evap_kW) && Number.isFinite(phData.Q_pre_kW))
        ? ` (Evap: ${phData.Q_evap_kW.toFixed(0)} + Ön Is.: ${phData.Q_pre_kW.toFixed(0)})`
        : "";
      const tOilIn = Number.isFinite(phData.T_oil_in) ? uT(phData.T_oil_in, 1) : "–";
      const tOilEvap = Number.isFinite(phData.T_oil_evap_out) ? uT(phData.T_oil_evap_out, 1) : "–";
      const tOilOut = Number.isFinite(phData.T_oil_out) ? uT(phData.T_oil_out, 1) : "–";
      const dtOilPh = (Number.isFinite(phData.T_oil_in) && Number.isFinite(phData.T_oil_out))
        ? ` (ΔT = ${uDT(Math.max(0, phData.T_oil_in - phData.T_oil_out), 1)})`
        : "";
      const oilCascade = Number.isFinite(phData.T_oil_in) && Number.isFinite(phData.T_oil_evap_out)
        ? `${tOilIn} → ${tOilEvap} → ${tOilOut}${dtOilPh}`
        : `${tOilOut}`;
      const tSat = phData.T_sat !== undefined ? uT(phData.T_sat, 1) : "–";
      html = `
        <div><b>Buharlaşma + Ön Isıtma:</b> <span style="color:#f59e0b;font-weight:700;">${qPH} kW</span>${qSplit}</div>
        <div><b>Kızgın Yağ:</b> ${oilCascade}</div>
        <div><b>Doyma Sıcaklığı (T_sat):</b> ${tSat}</div>
        <div><b>TEMA Tipi:</b> Genişletilmiş Kubbeli Kettle Reboiler</div>
        <div><b>Mesnet:</b> İkiz Çelik Semer & Beton Pabuç</div>
      `;
    } else if (data.type === "turbine") {
      const turbData = res.turbine || {};
      const orcData = res.orc || {};
      const wNet = orcData.W_net_kW !== undefined ? orcData.W_net_kW.toFixed(1) : "–";
      const wEl = turbData.W_el_kW !== undefined ? turbData.W_el_kW.toFixed(1) : "–";
      const etaIs = turbData.eta_is !== undefined ? (turbData.eta_is * 100).toFixed(1) : "–";
      const dhIs = turbData.dh_is_kJ !== undefined ? turbData.dh_is_kJ.toFixed(1) : "–";
      const pr = turbData.pr !== undefined ? turbData.pr.toFixed(2) : "–";
      html = `
        <div><b>Net Elektrik Gücü:</b> <span style="color:#22c55e;font-weight:700;">${wNet} kW_e</span></div>
        <div><b>Türbin Brüt Üretim:</b> ${wEl} kW</div>
        <div><b>İzantropik Entalpi (Δh_is):</b> ${dhIs} kJ/kg (Basınç Oranı: ${pr})</div>
        <div><b>İzantropik Verim:</b> %${etaIs}</div>
        <div><b>Montaj:</b> Ortak Yapısal Çelik Şasi & Ağır Beton Kaide</div>
      `;
    } else if (data.type === "condenser") {
      const condData = res.condenser || {};
      const qCond = condData.Q_kW !== undefined ? condData.Q_kW.toFixed(1) : "–";
      const isAir = condData.type ? (condData.type === "air" || condData.type === "acc" || condData.type === "hava") : (accGroup && accGroup.visible);
      if (isAir) {
        const pwrPar = condData.W_parasitic_kW !== undefined ? condData.W_parasitic_kW.toFixed(1) : "–";
        const tAirIn = condData.T_coolant_in_C !== undefined ? uT(condData.T_coolant_in_C, 1) : "–";
        const tAirOut = Number.isFinite(condData.T_coolant_out_C) ? uT(condData.T_coolant_out_C, 1) : "–";
        const mAir = condData.m_cw_kg_s !== undefined ? uM(condData.m_cw_kg_s, 1) : "–";
        html = `
          <div><b>Isıl Kapasite:</b> <span style="color:#38bdf8;font-weight:700;">${qCond} kW</span></div>
          <div><b>Kondenser Tipi:</b> Hava Soğutmalı, ${accLook === "flat" ? "düz eşanjör, fan altta" : "A tipi"}</div>
          <div><b>Fan Güç Tüketimi:</b> ${pwrPar} kW (Parazitik)</div>
          <div><b>Hava:</b> ${tAirIn} → ${tAirOut}, ${mAir}</div>
        `;
      } else {
        const mCw = condData.m_cw_kg_s !== undefined ? uM(condData.m_cw_kg_s, 1) : "–";
        const tCwIn = condData.T_coolant_in_C !== undefined ? uT(condData.T_coolant_in_C, 1) : "–";
        const pwrPar = condData.W_parasitic_kW !== undefined ? condData.W_parasitic_kW.toFixed(1) : "–";
        html = `
          <div><b>Isıl Kapasite:</b> <span style="color:#38bdf8;font-weight:700;">${qCond} kW</span></div>
          <div><b>Kondenser Tipi:</b> TEMA Gövde-Boru Yüzey Kondenseri (C-101)</div>
          <div><b>Soğutma Kulesi:</b> Mekanik Çekmeli Sulu Soğutma Kulesi (CT-101)</div>
          <div><b>Sirkülasyon Suyu (CW):</b> ${mCw} (Giriş: ${tCwIn})</div>
          <div><b>Kule Fanı:</b> 1 Adet Üst Emişli Aksiyel Fan (Induced Draft)</div>
          <div><b>Toplam Parazitik Güç:</b> ${pwrPar} kW (Kule Fanı + Pompa)</div>
          <div><b>Kule Yapısı:</b> Betonarme Soğuk Su Havuzu & Dolgu Panjurları</div>
        `;
      }
    } else if (data.type === "pump") {
      const pumpData = res.pump_oil || {};
      const wP = pumpData.W_kW !== undefined ? pumpData.W_kW.toFixed(1) : "–";
      const dpP = pumpData.dp_bar !== undefined ? uP(pumpData.dp_bar, 2) : "–";
      const mOil = pumpData.m_oil !== undefined ? uM(pumpData.m_oil, 1) : "–";
      html = `
        <div><b>Pompa Güç Tüketimi:</b> <span style="color:#ef4444;font-weight:700;">${wP} kW</span></div>
        <div><b>Toplam Döngü Basınç Kaybı (ΔP):</b> ${dpP}</div>
        <div><b>Yağ Sirkülasyon Debisi:</b> ${mOil}</div>
        <div><b>Pompa Tipi:</b> Manyetik Kaplinli Santrifüj Kızgın Yağ Pompası</div>
      `;
    } else if (data.type === "cp_pump") {
      const cpPumpData = res.pump_cp || {};
      const wCp = cpPumpData.W_kW !== undefined ? cpPumpData.W_kW.toFixed(1) : "–";
      const dpCp = cpPumpData.dp_bar !== undefined ? uP(cpPumpData.dp_bar, 1) : "–";
      const mCp = cpPumpData.m_cp !== undefined ? uM(cpPumpData.m_cp, 2) : "–";
      html = `
        <div><b>Besleme Pompa Gücü:</b> <span style="color:#0284c7;font-weight:700;">${wCp} kW</span></div>
        <div><b>Basınç Farkı (ΔP):</b> ${dpCp}</div>
        <div><b>Siklopentan Debisi:</b> ${mCp}</div>
        <div><b>Pompa Tipi:</b> Çok Kademeli Santrifüj ORC Besleme Pompası (API 610)</div>
      `;
    } else if (data.type === "recuperator") {
      const rc = res.recuperator || {};
      const qRec = Number.isFinite(rc.Q_kW) ? rc.Q_kW.toFixed(1) : "–";
      const tHi = Number.isFinite(rc.T_hot_in) ? uT(rc.T_hot_in, 1) : "–";
      const tHo = Number.isFinite(rc.T_hot_out) ? uT(rc.T_hot_out, 1) : "–";
      const tCi = Number.isFinite(rc.T_cold_in) ? uT(rc.T_cold_in, 1) : "–";
      const tCo = Number.isFinite(rc.T_cold_out) ? uT(rc.T_cold_out, 1) : "–";
      const eff = Number.isFinite(rc.eff) ? (rc.eff * 100).toFixed(0) : "–";
      html = `
        <div><b>Geri Kazanılan Isı:</b> <span style="color:#14b8a6;font-weight:700;">${qRec} kW</span></div>
        <div><b>Türbin Egzoz (Sıcak):</b> ${tHi} → ${tHo}</div>
        <div><b>Besleme Sıvısı (Soğuk):</b> ${tCi} → ${tCo}</div>
        <div><b>Etkinlik (ε_recup):</b> %${eff}</div>
        <div><b>Etiket:</b> HE-9302 Gövde-Boru Reküperatör</div>
      `;
    } else if (data.type === "valve") {
      const vData = res.valve || {};
      const bPct = vData.bypass_pct !== undefined ? vData.bypass_pct.toFixed(0) : "–";
      const mByp = vData.m_bypass_kg_s !== undefined ? uM(vData.m_bypass_kg_s, 1) : "–";
      const mAct = vData.m_active_kg_s !== undefined ? uM(vData.m_active_kg_s, 1) : "–";
      html = `
        <div><b>By-Pass Açıklığı:</b> <span style="color:#d97706;font-weight:700;">%${bPct}</span></div>
        <div><b>By-Pass Yağ Debisi:</b> ${mByp}</div>
        <div><b>ORC Eşanjörlerine Giden:</b> ${mAct}</div>
        <div><b>Bağlantı:</b> 3. Port ➔ P-101 Pompa Emiş (Upstream) Hattı</div>
      `;
    } else {
      html = `<div><b>Durum:</b> Aktif İşletmede</div><div><b>Hattı:</b> Kapalı Devre Sirkülasyon</div>`;
    }

    content.innerHTML = html;
    hud.style.display = "block";
  }

  /* -------------------------------------------------------------------------
   * 8. Synchronization with 2D P&ID & Thermodynamic Solver
   * ------------------------------------------------------------------------- */
  window.sync3DBoilerCount = function(count) {
    const bCount = Math.max(1, Math.min(5, parseInt(count) || 2));
    window.currentBoilerCount = bCount;

    const moved = bCount !== unitCount3D || !siteGroup;
    unitCount3D = bCount;
    const lbl3D = document.getElementById("lbl_3d_whru_count");
    if (lbl3D) lbl3D.textContent = `🏭 WHRU: ${bCount} Kazan`;
    if (!siteMats) return; // the 3D view is not drawn yet

    const first = firstPlace();
    boilers3D.forEach((bGrp, idx) => {
      bGrp.visible = idx < bCount;
      if (bGrp.visible) bGrp.position.x = whruXCoords[first + idx];
    });
    [places3D, plinths3D, boilerRisers3D].forEach(list => list.forEach((obj, place) => { obj.visible = place >= first; }));
    gasTurbines3D.concat(hallShells3D).forEach(m => {
      m.userData.boilerIndex = m.userData.place - first + 1;
      m.userData.name = `Turbo Kompresör Ünitesi ${m.userData.boilerIndex}`;
    });
    if (moved) {
      headerEnds3D.position.x = whruXCoords[first];
      buildSiteGround();
      layWalkerRounds();
      flowStreams3D.filter(st => st.path.some(p => p[0] === "west")).forEach(layFlowStream);
      aimSun();
      if (renderer3D) renderer3D.shadowMap.needsUpdate = true;
      if (cameraPreset3D === "iso") window.set3DCameraPreset("iso");
    }

  };

  // Shadows cover the site as it is now, no more: the shadow map has a fixed number of points
  function aimSun() {
    const sun = themeLights.sunLight, west = siteX(-70), half = (61 - west) / 2 + 12, cam = sun.shadow.camera;
    sun.target.position.set((61 + west) / 2, 0, -9);
    sun.position.set(55, 85, 50).add(sun.target.position);
    cam.left = -half; cam.right = half; cam.top = 70; cam.bottom = -70;
    cam.updateProjectionMatrix();
  }

  window.change3DBoilerCount = function(delta) {
    if (typeof window.changeBoilerCount === "function") {
      window.changeBoilerCount(delta);
      return;
    }
    const nextCount = Math.max(1, Math.min(5, (window.currentBoilerCount || 2) + delta));
    window.sync3DBoilerCount(nextCount);
  };

  window.updatePlant3D = function(calcResult) {
    if (!calcResult) return;
    window.latestCalcResult = calcResult;
    const bCount = (calcResult.boilers && calcResult.boilers.length)
      ? calcResult.boilers.length
      : ((typeof calcResult.n_boilers === "number") ? calcResult.n_boilers : (window.currentBoilerCount || 2));
    window.currentBoilerCount = bCount;
    window.sync3DBoilerCount(bCount);
    refreshFlowView();
    if (!is3DInitialized) return;

    // Dynamic Condenser Specialization (ACC vs Water-Cooled Cooling Tower; Default: ACC / "air")
    const condType = (calcResult.condenser && calcResult.condenser.type) || calcResult.condenser_type || "air";
    const isAir = (condType === "air" || condType === "acc" || condType === "hava" || condType === "air_cooled");

    const showRecup = Boolean(calcResult.recuperator && calcResult.recuperator.enabled);
    const recupVisChanged = Boolean(recupGroup && recupGroup.visible !== showRecup);
    if (recupGroup) recupGroup.visible = showRecup;
    if (recupPipingGroup) recupPipingGroup.visible = showRecup;
    const visChanged = recupVisChanged || (accGroup && accGroup.visible !== isAir) || (waterCondenserGroup && waterCondenserGroup.visible !== !isAir);
    if (accGroup) accGroup.visible = isAir;
    if (waterCondenserGroup) waterCondenserGroup.visible = !isAir;
    if (accPipingGroup) accPipingGroup.visible = isAir;
    if (waterPipingGroup) waterPipingGroup.visible = !isAir;
    if (visChanged && renderer3D) renderer3D.shadowMap.needsUpdate = true;
    refreshFlowView();

    // Pipe colour follows temperature, ring speed follows mass flow, rotor speed follows power
    const lines = calcResult.lines || {}, valve = calcResult.valve || {};
    const T = TEMP_SCALE_3D;
    Object.entries(lineMats3D).forEach(([line, mat]) => {
      if (!Number.isFinite(lines[line])) return;
      const x = Math.max(0, Math.min(1, (lines[line] - T.min) / (T.max - T.min)));
      if (line === "bypass" && !(valve.m_bypass_kg_s > 0.01)) mat.color.setHex(0x94a3b8);
      else mat.color.setHex(T.cold).lerp(new THREE.Color(T.hot), x);
    });
    const wFan = (calcResult.condenser || {}).W_parasitic_kW, wTurb = (calcResult.turbine || {}).W_el_kW;
    if (Number.isFinite(wFan)) fanRate3D = Math.min(2, Math.cbrt(Math.max(0, wFan) / FULL_SPEED_3D.fan_kW)); // fan power grows with speed cubed
    if (Number.isFinite(wTurb)) turbineRate3D = Math.min(3, Math.max(0, wTurb) / FULL_SPEED_3D.turbine_kW);

    // Legend shows the live stream temperatures
    ["min", "max"].forEach(end => {
      const el = document.getElementById("leg3d_" + end);
      if (el) el.textContent = uT(TEMP_SCALE_3D[end], 0);
    });
    const sh = calcResult.superheater || {}, evap = calcResult.boiler || {}, cond = calcResult.condenser || {};
    const tOilRetLegend = (calcResult.operating_point && Number.isFinite(calcResult.operating_point.T_oil_return_C))
      ? calcResult.operating_point.T_oil_return_C
      : evap.T_oil_out;
    [["oil_hot", "Sıcak yağ", sh.T_oil_in], ["oil_ret", "Dönüş yağı", tOilRetLegend], ["cp_vap", "Kızgın buhar", sh.T_cp_out],
     ["cp_liq", "ORC sıvısı", (calcResult.pump_cp || {}).T_liq_C], ["coolant", isAir ? "Soğutma havası" : "Soğutma suyu", cond.T_coolant_in_C]
    ].forEach(([key, name, t]) => {
      const el = document.getElementById("leg3d_" + key);
      if (el) el.textContent = Number.isFinite(t) ? `${name} (${uT(t, 0)})` : name;
    });

    const btn3DAir = document.getElementById("btn_3d_cond_air");
    const btn3DWater = document.getElementById("btn_3d_cond_water");
    if (btn3DAir) btn3DAir.style.borderColor = isAir ? "#38bdf8" : "rgba(71, 85, 105, 0.8)";
    if (btn3DWater) btn3DWater.style.borderColor = !isAir ? "#38bdf8" : "rgba(71, 85, 105, 0.8)";

    const activeHudObj = hoveredObject && hoveredObject.userData.type ? hoveredObject : window.selected3DObject;
    if (activeHudObj && activeHudObj.userData) {
      show3DTelemetryHUD(activeHudObj.userData);
    }
  };

  // Before/after labels over the equipment that the last edit changed
  window.showPlantChange3D = function(change) {
    const layer = document.getElementById("labels_3d");
    if (!is3DInitialized || !layer) return;
    layer.replaceChildren();
    changeLabels3D = [];
    scene3D.updateMatrixWorld(true); // the first frame may not be drawn yet
    const byEquipment = {};
    ((change && change.items) || []).forEach(c => { (byEquipment[c.id3d] = byEquipment[c.id3d] || []).push(c); });
    Object.entries(byEquipment).forEach(([id, items]) => {
      const mesh = interactiveObjects.find(o => o.userData && o.userData.id === id && isObjectVisibleInHierarchy(o));
      if (!mesh) return;
      const box = new THREE.Box3().setFromObject(mesh);
      const top = box.getCenter(new THREE.Vector3());
      top.y = box.max.y + 1.5;
      const el = document.createElement("div");
      el.style.cssText = "position:absolute; left:0; top:0; padding:3px 8px; border-radius:6px; background:#1e3a8a; border:1px solid #ffffff; color:#ffffff; font-size:11px; font-weight:600; line-height:1.35; white-space:nowrap;";
      items.forEach(c => {
        const row = document.createElement("div");
        row.textContent = `${c.name} ${c.to} ${c.unit}  ${c.delta}`;
        row.title = `önce ${c.from} ${c.unit}`;
        el.appendChild(row);
      });
      layer.appendChild(el);
      if (change.settled && !reduceMotion3D && el.animate) {
        el.animate([{ boxShadow: "0 0 0 0 rgba(37,99,235,0.9)" }, { boxShadow: "0 0 0 14px rgba(37,99,235,0)" }], { duration: 900, delay: items[0].delay });
      }
      changeLabels3D.push({ el, top });
    });
    place3DLabels();
  };

  // Keep each label over its equipment; labels that would cover another one move up
  function place3DLabels() {
    if (!changeLabels3D.length || !renderer3D || !camera3D) return;
    const w = renderer3D.domElement.clientWidth, h = renderer3D.domElement.clientHeight;
    camera3D.updateMatrixWorld();
    const placed = [];
    changeLabels3D.map(l => ({ l, v: l.top.clone().project(camera3D) })).sort((a, b) => a.v.y - b.v.y).forEach(({ l, v }) => {
      const inView = v.z < 1 && Math.abs(v.x) < 1 && Math.abs(v.y) < 1;
      l.el.style.visibility = inView ? "visible" : "hidden";
      if (!inView) return;
      const bw = l.el.offsetWidth, bh = l.el.offsetHeight;
      const x = Math.max(4, Math.min(w - bw - 4, (v.x + 1) / 2 * w - bw / 2));
      let y = (1 - v.y) / 2 * h - bh;
      placed.sort((a, b) => b.y - a.y).forEach(p => {
        if (x < p.x + p.bw + 4 && p.x < x + bw + 4 && y < p.y + p.bh + 3 && p.y < y + bh + 3) y = p.y - bh - 3;
      });
      placed.push({ x, y, bw, bh });
      l.el.style.transform = `translate(${x}px, ${y}px)`;
    });
  }

  window.set3DCondenserType = function(type) {
    if (typeof window.setCondenserType === "function") {
      window.setCondenserType(type);
      return;
    }
    const prev = window.latestCalcResult || {};
    const next = Object.assign({}, prev, {
      condenser_type: type,
      condenser: Object.assign({}, prev.condenser || {}, { type: type })
    });
    window.updatePlant3D(next);
  };

  /* -------------------------------------------------------------------------
   * 9. Camera Presets & Navigation
   * ------------------------------------------------------------------------- */
  window.set3DCameraPreset = function(preset) {
    if (!camera3D || !controls3D) return;
    cameraPreset3D = preset;
    if (preset === "iso") {
      // Step back on narrow panels so the turbine and the boilers both stay in frame
      const west = siteX(-70), mid = (61 + west) / 2, k = Math.max(1, 1.75 / camera3D.aspect) * Math.max(1.2, (68 - west) / 110);
      camera3D.position.set(mid + 26 * k, 6 + 50 * k, 4 + 78 * k); // from the corner, so the halls show between the boilers
      controls3D.target.set(mid + 3, 2, 3);
    } else if (preset === "top") {
      const mid = (61 + siteX(-70)) / 2;
      camera3D.position.set(mid, 175, -11);
      controls3D.target.set(mid, 0, -13);
    } else if (preset === "front") {
      camera3D.position.set(0, 15, 100);
      controls3D.target.set(0, 10, 0);
    } else if (preset === "turbine") {
      camera3D.position.set(38, 16, 52);
      controls3D.target.set(38, 4, 32);
    } else if (preset === "condenser") {
      camera3D.position.set(-6, 20, 60);
      controls3D.target.set(-6, 6, 32);
    } else if (preset === "units") {
      camera3D.position.set(38, 19, -27);
      controls3D.target.set(2, 3, -42);
    } else if (preset === "grid") {
      camera3D.position.set(70, 22, -14);
      controls3D.target.set(42, 4, -46);
    }
    controls3D.update();
  };

  window.reset3DCamera = function() {
    window.set3DCameraPreset("iso");
  };

  // Light / dark scene theme (equipment colours stay; ground, sky and light rig change for contrast)
  const THEMES_3D = {
    light: { sky: 0xe8f0fe, amb: 1.15, hemi: 0.95, sun: 1.45, fill: [0.85, 0.65],
             css: "linear-gradient(180deg, #dbeafe 0%, #eff6ff 55%, #e2e8f0 100%)", label: "🌙 Koyu Tema" },
    dark:  { sky: 0x0b1220, amb: 0.55, hemi: 0.45, sun: 1.25, fill: [0.45, 0.35],
             css: "linear-gradient(180deg, #020617 0%, #0b1220 55%, #111827 100%)", label: "☀️ Açık Tema" },
  };
  window.set3DTheme = function(mode) {
    const t = THEMES_3D[mode] || THEMES_3D.light;
    window.current3DTheme = THEMES_3D[mode] ? mode : "light";
    const box = document.getElementById("container_3d");
    if (box) box.style.background = t.css;
    const btn = document.getElementById("btn_3d_theme");
    if (btn) btn.textContent = t.label;
    if (!scene3D) return;
    scene3D.background = new THREE.Color(t.sky);
    if (scene3D.fog) scene3D.fog.color.setHex(t.sky);
    themeGrounds.forEach(([mat, light, dark]) => mat.color.setHex(window.current3DTheme === "dark" ? dark : light));
    const L = themeLights;
    if (L.ambientLight) L.ambientLight.intensity = t.amb;
    if (L.hemiLight) L.hemiLight.intensity = t.hemi;
    if (L.sunLight) L.sunLight.intensity = t.sun;
    if (L.blueFillLight) L.blueFillLight.intensity = t.fill[0];
    if (L.frontFillLight) L.frontFillLight.intensity = t.fill[1];
  };
  window.toggle3DTheme = function() {
    window.set3DTheme(window.current3DTheme === "dark" ? "light" : "dark");
  };

  function on3DWindowResize() {
    const container = document.getElementById("canvas_3d_mount");
    if (!container || !renderer3D || !camera3D) return;
    const width = container.clientWidth || 800;
    const height = container.clientHeight || 600;
    camera3D.aspect = width / height;
    camera3D.updateProjectionMatrix();
    renderer3D.setSize(width, height);
  }

  // View Switcher (2D P&ID <-> 3D Digital Twin)
  window.switchViewMode = function(mode) {
    const svgEl = document.getElementById("schematic_svg");
    const scroll2D = document.querySelector(".schematic-scroll");
    const container3D = document.getElementById("container_3d");
    const btn2D = document.getElementById("btn_view_2d");
    const btn3D = document.getElementById("btn_view_3d");
    const zoomCtrl = document.getElementById("svg_zoom_controls");
    const hud3D = document.getElementById("hud_3d_card");

    if (typeof showFlowTip === "function") showFlowTip(null);

    if (mode === "3d") {
      if (scroll2D) scroll2D.style.display = "none";
      if (svgEl) svgEl.style.display = "none";
      if (zoomCtrl) zoomCtrl.style.display = "none";
      if (container3D) container3D.style.display = "block";
      if (btn2D) { btn2D.classList.remove("active"); btn2D.setAttribute("aria-pressed", "false"); }
      if (btn3D) { btn3D.classList.add("active"); btn3D.setAttribute("aria-pressed", "true"); }
      init3DPlant();
      if (is3DInitialized) start3DAnimation();
      on3DWindowResize();
      setTimeout(function() {
        on3DWindowResize();
      }, 50);
      if (window.latestCalcResult) {
        window.updatePlant3D(window.latestCalcResult);
      } else if (typeof window.recalculate === "function") {
        window.recalculate();
      }
      if (is3DInitialized && typeof requestAnimationFrame === "function") requestAnimationFrame(place3DLabels);
    } else {
      stop3DAnimation();
      if (hoveredObject && hoveredObject.material && hoveredObject.material.emissive) {
        hoveredObject.material.emissive.setHex(0x000000);
      }
      hoveredObject = null;
      if (hud3D) hud3D.style.display = "none";
      if (window.selected3DObject && window.selected3DObject.material && window.selected3DObject.material.emissive) {
        window.selected3DObject.material.emissive.setHex(0x000000);
      }
      window.selected3DObject = null;
      if (container3D) container3D.style.display = "none";
      if (scroll2D) scroll2D.style.display = "";
      if (svgEl) svgEl.style.display = "block";
      if (zoomCtrl) zoomCtrl.style.display = "inline-flex";
      if (btn2D) { btn2D.classList.add("active"); btn2D.setAttribute("aria-pressed", "true"); }
      if (btn3D) { btn3D.classList.remove("active"); btn3D.setAttribute("aria-pressed", "false"); }
      if (typeof window.applySchematicViewBox === "function") window.applySchematicViewBox();
      refreshFlowView();
      if (typeof window.recalculate === "function") window.recalculate();
    }
  };

  initFlowView2D();
  if (window.currentBoilerCount) {
    window.sync3DBoilerCount(window.currentBoilerCount);
  }
  if (window.latestCalcResult && typeof window.updatePlant3D === "function") {
    window.updatePlant3D(window.latestCalcResult);
  }
"""


def get_standalone_3d_plant_html(initial_data: dict[str, Any] | None = None) -> str:
    """Return self-contained HTML page rendering the 3D plant digital twin."""
    init_json = json.dumps(initial_data or {}, ensure_ascii=False).replace("</", "<\\/")
    container_html = get_orc_3d_plant_container_html()
    plant_js = get_orc_3d_plant_js()

    return f"""<!DOCTYPE html>
<html lang="tr">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>ORC & WHRU Endüstriyel Tesis 3D Dijital İkizi</title>
  <style>
    body {{ margin: 0; padding: 12px; background: #0f172a; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
    .btn-3d-cam {{
      padding: 5px 9px;
      font-size: 11.5px;
      font-weight: 700;
      color: #e2e8f0;
      background: rgba(30, 41, 59, 0.9);
      border: 1px solid rgba(71, 85, 105, 0.8);
      border-radius: 6px;
      cursor: pointer;
      transition: all 0.15s ease;
    }}
    .btn-3d-cam:hover {{
      background: #0284c7;
      color: #ffffff;
      border-color: #38bdf8;
    }}
  </style>
  <script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>
  <script src="https://cdn.jsdelivr.net/npm/three@0.128.0/examples/js/controls/OrbitControls.js"></script>
</head>
<body>
  {container_html}
  <script>
    const initialData = {init_json};
    const uT = (v, d = 1) => Number.isFinite(v) ? `${{Number(v).toFixed(d)}} °C` : "–";
    const uDT = (v, d = 1) => Number.isFinite(v) ? `${{Number(v).toFixed(d)}} K` : "–";
    const uP = (v, d = 2) => Number.isFinite(v) ? `${{Number(v).toFixed(d)}} bar` : "–";
    const uM = (v, d = 1) => Number.isFinite(v) ? `${{Number(v).toFixed(d)}} kg/s` : "–";
    const state = {{ boilers: [] }};
    const oilLineTable = (id) => `<div><b>Hat:</b> ${{id || "–"}}</div>`;
    {plant_js}
    document.addEventListener("DOMContentLoaded", function() {{
      const c = document.getElementById("container_3d");
      if (c) c.style.display = "block";
      init3DPlant();
    }});
  </script>
</body>
</html>"""
