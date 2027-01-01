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
          <span style="display: flex; align-items: center; gap: 5px;">Boru rengi: <span id="leg3d_min">20 °C</span> <span style="width: 70px; height: 8px; border-radius: 4px; background: linear-gradient(90deg, #497be5, #d84b4c);"></span> <span id="leg3d_max">350 °C</span></span>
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
    renderer3D.outputEncoding = THREE.sRGBEncoding;
    renderer3D.toneMapping = THREE.ACESFilmicToneMapping;
    renderer3D.toneMappingExposure = 0.95;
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
    const shadowSize = Math.min(4096, renderer3D.capabilities.maxTextureSize); // drawn only when the plant changes
    sunLight.shadow.mapSize.set(shadowSize, shadowSize);
    sunLight.shadow.normalBias = 0.04;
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
    mats3D = null;
    pipeJacket3D = null;
    skies3D = {};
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

    toLinearColors(plant3DGroup);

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
    window.set3DTheme(window.current3DTheme);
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
    const plinthMat = plantMats().concrete;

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
    [-1, 5].forEach(dx => {
      const shPad = new THREE.Mesh(new THREE.BoxGeometry(1.4, 0.9, 5.2), plinthMat);
      shPad.position.set(24 + dx, 0.45, -18);
      shPad.receiveShadow = true;
      shPad.castShadow = true;
      plant3DGroup.add(shPad);
    });

    // E-102 Evaporator / Ön Isıtıcı İkiz Kaideleri
    [-2, 5.6].forEach(dx => {
      const phPad = new THREE.Mesh(new THREE.BoxGeometry(1.6, 0.9, 6.0), plinthMat);
      phPad.position.set(44 + dx, 0.45, -18);
      phPad.receiveShadow = true;
      phPad.castShadow = true;
      plant3DGroup.add(phPad);
    });

    // Pompa ve Motor Ortak Titreşim Kaideleri
    [[5.8, 0.42, 2.8, 34.45, -2], [2.6, 0.37, 4.8, -15.8, 11.9]].forEach(([w, h, d, x, z]) => {
      const pumpPad = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), plinthMat);
      pumpPad.position.set(x, h / 2, z);
      pumpPad.castShadow = pumpPad.receiveShadow = true;
      plant3DGroup.add(pumpPad);
    });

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
    }), 0xc9c7bf, 0x7c828a, 0.92);
    themeGrounds.push([slabMat, 0xa9a8a2, 0x50555c]); // its sides form the kerb

    const land = surface(groundTexture("#8b9a5e", ["92, 112, 52", "160, 150, 98", "70, 92, 44"], 44, 14), 0xb3b894, 0x46553f, 1);

    const asphalt = surface(groundTexture("#5b5d60", ["40, 41, 44", "120, 121, 122"], 46, 6), 0xb4b6ba, 0x7a7f88, 0.95);
    const gravel = surface(groundTexture("#8d8b86", ["70, 68, 64", "170, 168, 160"], 90, 4), 0xe2e2dc, 0x8a9098, 1);
    const paint = (light, dark) => surface(null, light, dark, 0.8);
    siteMats = { concrete, land, asphalt, gravel, white: paint(0xe4e4de, 0xaab0b6), yellow: paint(0xd9a200, 0xa07a08), green: paint(0x4a8a63, 0x2f5a44), cover: paint(0x6f7478, 0x59616b) };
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
        const c = new THREE.Color(color).convertSRGBToLinear(), n = (geo.index || geo.attributes.position).count;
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
    const M = plantMats();
    const rackXPositions = [-87.5, -72.5, -65.5, -50.5, -43.5, -28.5, -21.5, -6.5, 0.5, 13.5]; // either side of each boiler, clear of its platforms
    const UTILITIES = [[-10.0, 0.11, M.stainless], [-10.4, 0.08, M.paint], [-10.8, 0.08, M.guard]]; // air, nitrogen, fire water: z, radius
    // Cable ladder: side rails, rungs and the cables lying in it, along x or z
    const tray = (kit, axis, from, to, at, y, w) => {
      const len = to - from, mid = (from + to) / 2, on = (l, h, d, mat, a, dy, b) => axis === "x" ? kit.box(l, h, d, mat, a, y + dy, at + b) : kit.box(d, h, l, mat, at + b, y + dy, a);
      [-w / 2, w / 2].forEach(b => on(len, 0.14, 0.03, M.steel, mid, 0.07, b));
      for (let a = from + 0.3; a < to; a += 0.6) on(0.05, 0.03, w, M.steel, a, 0.02, 0);
      [-0.3, -0.18, -0.07, 0.06, 0.17, 0.29].forEach((b, i) => kit.rod(0.04 + 0.012 * (i % 3), len, M.cable, axis === "x" ? mid : at + b * w, y + 0.08, axis === "x" ? at + b * w : mid, axis));
    };

    // Rack 1, in front of the boilers: hot oil header on the top tier, cable ladder and utilities below; cold header on posts behind
    places3D = whruXCoords.map((x, i) => {
      const place = new THREE.Group(), kit = partKit();
      const x0 = rackXPositions[2 * i], x1 = rackXPositions[2 * i + 1], next = i < 4 ? rackXPositions[2 * i + 2] : x1;
      [x0, x1].forEach(rx => {
        [-13.1, -9.6].forEach(z => kit.column(rx, z, 10.45, 0.4, 0.38, [1, 0, 0]));
        [9.95, 6.6].forEach(y => kit.beam([rx, y, -13.1], [rx, y, -9.6], 0.4, 0.3, M.steel));
        [[-13.1, 1], [-9.6, -1]].forEach(([z, s]) => strut(kit, [rx, 8.7, z], [rx, 9.8, z + s * 1.1], 0.06, M.steel)); // knee braces
        kit.shoe(rx, 11.2, -12, 0.5, "x", 10.15);
        UTILITIES.forEach(([z, r]) => kit.rod(r + 0.03, 0.08, M.steel, rx, 6.8 + r, z, "x"));
        kit.post(rx, 4.2, -24, 0.5, "x");
      });
      [-13.1, -9.6].forEach(z => {
        [9.95, 6.6].forEach(y => kit.beam([x0, y, z], [next, y, z], 0.4, 0.26, M.steel));
        if (next > x1) kit.cross([x1, 0.6, z], [next, 6.4, z], [next, 0.6, z], [x1, 6.4, z]);
      });
      [x - 3.6, x, x + 3.6].forEach(rx => { // the header is carried between the frames too
        [9.95, 6.6].forEach(y => kit.beam([rx, y, -13.0], [rx, y, -9.7], 0.3, 0.22, M.steel));
        kit.shoe(rx, 11.2, -12, 0.5, "x", 10.1);
      });
      kit.post(x + 3, 4.2, -24, 0.5, "x");
      tray(kit, "x", x0, next, -12.1, 6.8, 1.0);
      UTILITIES.forEach(([z, r, mat]) => kit.rod(r, next - x0, mat, (x0 + next) / 2, 6.8 + r, z, "x"));
      kit.grate(next - x0, 0.9, (x0 + next) / 2, 10.2, -10.2); // inspection walkway beside the header
      kit.rail([[x0, -9.72], [next, -9.72]], 10.2);
      place.add(kit.bake());
      plant3DGroup.add(place);
      return place;
    });

    // Rack 2, north-south over the road: vapour line with its expansion loop on top, cable ladder below
    const k = partKit(), frames = [0, 10, 16, 21, 25.2];
    frames.forEach(z => {
      [24, 28].forEach(x => k.column(x, z, 11.1, 0.4, 0.38));
      k.beam([23.8, 11.1, z], [28.2, 11.1, z], 0.4, 0.3, M.steel);
      k.beam([24, 8.5, z], [28, 8.5, z], 0.36, 0.28, M.steel);
      [[24, 1], [28, -1]].forEach(([x, s]) => strut(k, [x, 9.8, z], [x + s * 1.1, 10.95, z], 0.06, M.steel));
      k.shoe(26, 11.8, z, 0.3, "z", 11.3);
    });
    [24, 28].forEach(x => {
      [11.1, 8.5].forEach(y => k.beam([x, y, 0], [x, y, 25.2], 0.4, 0.26, M.steel));
      for (let z = 0; z < 10; z += 2.5) { // trussed over the road
        strut(k, [x, 8.65, z], [x, 10.9, z + 1.25], 0.055, M.steel);
        strut(k, [x, 10.9, z + 1.25], [x, 8.65, z + 2.5], 0.055, M.steel);
      }
      k.cross([x, 0.6, 16], [x, 8.3, 21], [x, 0.6, 21], [x, 8.3, 16]);
    });
    [2, 6].forEach(z => { // brackets under the loop
      k.beam([24, 11.1, z], [30.1, 11.1, z], 0.4, 0.28, M.steel);
      k.shoe(28.0, 11.8, z, 0.3, "x", 11.3);
      strut(k, [28.1, 9.4, z], [29.9, 10.9, z], 0.07, M.steel);
    });
    tray(k, "z", 0, 25.2, 24.9, 8.7, 1.0);
    [[27.2, 0.11, M.stainless], [26.8, 0.08, M.paint]].forEach(([x, r, mat]) => k.rod(r, 25.2, mat, x, 8.7 + r, 12.6, "z"));

    // Single supports of the lines between the racks
    k.post(20.5, 11.8, -9.5, 0.3, "z");
    k.post(23, 11.8, -6, 0.3, "x");
    k.post(31, 11.8, 26, 0.3, "x");
    k.post(16.5, 9.5, -5.6, 0.28, "z");
    [-9, -14.5].forEach(z => k.post(33, 6, z, 0.34, "z"));
    [20, 29].forEach(x => k.post(x, 4.2, -24, 0.34, "x"));
    [-11, -4, 3, 10, 17, 22.4, 31, 37.5, 44].forEach(x => k.post(x, 6, 11.8, 0.2, "x"));
    [10.6, 0.6, -4.8].forEach(z => k.post(48, 6, z, 0.2, "z"));
    k.post(39.5, 9.8, -21.5, 0.32, "x");
    k.post(20.3, 1.8, -2, 0.28, "x");
    [30.5, 33.8].forEach(x => k.sleeper(x, 0.45, -13.5, 0.33, "x"));
    [31.5, 35.5].forEach(x => k.sleeper(x, 0.45, -6.5, 0.34, "x"));
    [-15.5, -9.5].forEach(z => k.sleeper(38.5, 0.45, z, 0.34, "z"));
    [-15.5, -11].forEach(z => k.sleeper(48, 0.45, z, 0.2, "z"));
    plant3DGroup.add(k.bake());
  }

  // Horizontal bundle, forced draft: 3 bays with 2 fans each, tubes along z.
  // shortcut: bay, fan and row counts are typical values, set them from the plant's layout drawing when it is available
  function buildFlatAirCooler(data, gantryMat, yellowMat, steelMat, stainlessMat, motorMat) {
    const g = new THREE.Group();
    const M = plantMats(), plateMat = new THREE.MeshStandardMaterial({ color: 0xb9c0c5, metalness: 0.55, roughness: 0.50, side: THREE.DoubleSide }), galvMat = M.steel;
    const ringMat = new THREE.MeshStandardMaterial({ color: 0xd99a1c, metalness: 0.10, roughness: 0.45, side: THREE.DoubleSide });
    const bladeMat = new THREE.MeshStandardMaterial({ color: 0xd9dcd8, metalness: 0, roughness: 0.45, side: THREE.DoubleSide });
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
    p.fillStyle = "#dfe3e6";
    p.fillRect(0, 0, 64, 8);
    p.fillStyle = "#8a9299";
    for (let i = 0; i < 64; i += 8) p.fillRect(i, 0, 4, 8);
    const fins = new THREE.CanvasTexture(c);
    fins.wrapS = fins.wrapT = THREE.RepeatWrapping;
    fins.rotation = Math.PI / 2;
    fins.repeat.set(14, 1);
    fins.anisotropy = 8;
    const finMat = new THREE.MeshStandardMaterial({ map: fins, metalness: 0.65, roughness: 0.45 });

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
        [-4.6, -2.8, -0.9, 0.9, 2.8, 4.6].forEach(z => box(0.1, 3.4, 0.12, galvMat, bx + e * 4.86, 7.6, z));
        box(0.14, 1.5, 11.6, galvMat, bx + e * 4.7, 8.8, 0);
        box(9.4, 1.6, 0.7, steelMat, bx, 8.85, e * 6.0); // header box
      });
      // Fans, fan rings and motors below the bundle
      [-2.8, 2.8].forEach(z => {
        add(bellGeo, ringMat, bx, 4.6, z);
        box(9.6, 0.16, 0.3, gantryMat, bx, 4.25, z);
        rod(0.13, 1.5, M.machined, bx, 4.4, z);
        rod(0.95, 0.12, M.dark, bx, 3.85, z);             // large pulley of the belt drive
        box(3.0, 0.3, 1.0, ringMat, bx + 0.95, 3.85, z);  // belt guard
        box(0.16, 1.1, 0.16, gantryMat, bx - 0.4, 3.9, z);
        rod(0.4, 1.0, motorMat, bx + 2.1, 3.15, z);
        rod(0.44, 0.1, motorMat, bx + 2.1, 3.65, z);
        rod(0.42, 0.14, M.dark, bx + 2.1, 2.62, z);
        box(0.35, 0.3, 0.3, M.paintDark, bx + 2.6, 3.2, z);
        const rotor = new THREE.Group();
        rotor.position.set(bx, 5.25, z);
        rotor.add(new THREE.Mesh(new THREE.CylinderGeometry(0.38, 0.38, 0.35, 20), galvMat));
        const blades = new THREE.InstancedMesh(bladeGeo, bladeMat, 6);
        for (let i = 0; i < 6; i++) blades.setMatrixAt(i, new THREE.Matrix4().makeRotationY(i * Math.PI / 3));
        rotor.add(blades);
        g.add(rotor);
        accFanRotors.push(rotor);
        // Wire guard under the fan ring
        const mesh = new THREE.RingGeometry(0.5, 2.9, 40).rotateX(-Math.PI / 2), mp = mesh.attributes.position, mu = mesh.attributes.uv;
        for (let i = 0; i < mu.count; i++) mu.setXY(i, mp.getX(i) * 2.5, mp.getZ(i) * 2.5);
        add(mesh, M.wire, bx, 4.62, z).castShadow = false;
      });
    });
    many(new THREE.BoxGeometry(0.12, 1.4, 0.12), gantryMat, bays.flatMap(x => ends.flatMap(e => [[x + e * 4.75, 4.9, -2.8], [x + e * 4.75, 4.9, 2.8]])));
    many(new THREE.BoxGeometry(0.12, 2.2, 0.1), galvMat, bays.flatMap(x => [-4, -2, 0, 2, 4].flatMap(d => ends.map(e => [x + d, 6.95, e * 5.68]))));
    many(new THREE.BoxGeometry(9.3, 0.12, 0.09), galvMat, bays.flatMap(x => [-4.2, -1.4, 1.4, 4.2].map(z => [x, 9.66, z]))); // tube keepers

    // Bundle: staggered rows of finned tubes nearly touching each other, header plugs opposite the tubes
    const row = [...Array(33).keys()], plugs = [...Array(24).keys()];
    many(new THREE.CylinderGeometry(0.135, 0.135, 11.2, 12, 1, true), finMat,
         bays.flatMap(x => [0, 1, 2].flatMap(k => row.map(i => [x - 4.42 + i * 0.274 + (k % 2) * 0.13, 8.98 + k * 0.24, 0]))), "z");
    many(new THREE.BoxGeometry(9.3, 0.7, 11.2), M.dark, bays.map(x => [x, 8.45, 0])); // the lower rows are never seen one by one
    many(new THREE.CylinderGeometry(0.075, 0.09, 0.12, 6), M.machined,
         bays.flatMap(x => ends.flatMap(e => plugs.flatMap(i => [0, 1, 2, 3].map(k => [x - 4.31 + i * 0.375 + (k % 2) * 0.1, 8.3 + k * 0.36, e * 6.4])))), "z");
    // Header stiffening edges, lifting lugs and nameplates
    many(new THREE.BoxGeometry(9.5, 0.09, 0.8), steelMat, bays.flatMap(x => ends.flatMap(e => [[x, 8.07, e * 6], [x, 9.65, e * 6]])));
    many(new THREE.TorusGeometry(0.13, 0.035, 6, 14), galvMat, bays.flatMap(x => ends.flatMap(e => [-3.6, 3.6].map(d => [x + d, 9.8, e * 6]))));
    many(new THREE.BoxGeometry(0.8, 0.4, 0.04), M.machined, bays.map(x => [x + 3.8, 6.9, 5.7]));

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
    // Vapour manifold on brackets; the condensate manifold is laid with the other pipes
    rod(0.7, 29.2, pipeMat("cp_exh"), 4.6, 6.7, -7.7, "x");
    [-10, 19.2].forEach(x => ball(0.7, "cp_exh", x, 6.7, -7.7));
    many(new THREE.BoxGeometry(0.3, 0.3, 2.6), gantryMat, [-5, 5, 15].map(x => [x, 5.85, -7.3]));

    many(new THREE.BoxGeometry(0.28, 0.24, 1.0), gantryMat, [-14, -5, 5].map(x => [x, 6.0, 6.2])); // brackets under the condensate manifold

    // Header walkway, handrail and ladder
    const posts = [...Array(13).keys()].map(i => -15 + i * 2.5);
    const deck = partKit();
    deck.grate(31, 1.5, 0, 7.45, 7.6);
    deck.rail([[-15.5, 6.9], [-15.5, 8.3], [15.3, 8.3]], 7.45);
    g.add(deck.bake());
    posts.forEach(x => brace(V(x, 5.8, 6.2), V(x, 7.35, 8.2)));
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
      const mesh = new THREE.InstancedMesh(new THREE.ConeGeometry(0.2, 0.9, 12), new THREE.MeshBasicMaterial({ color, toneMapped: false, transparent: true, opacity: 0.6, depthWrite: false }), spots.length);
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

  // Pipe elbows are drawn, and followed by the flow rings, with this radius
  function bendRadius3D(pipeRadius, lenPrev, lenNext) {
    return Math.min(1.3, pipeRadius * 3, 0.42 * lenPrev, 0.42 * lenNext);
  }

  // One material per pipe run, coloured by the run's temperature in updatePlant3D
  let pipeJacket3D = null;
  function pipeMat(line) {
    if (!lineMats3D[line]) {
      pipeJacket3D = pipeJacket3D || jacketTexture(1, 1);
      lineMats3D[line] = new THREE.MeshStandardMaterial({ color: 0xc9ced2, map: pipeJacket3D, bumpMap: pipeJacket3D, bumpScale: 0.02, metalness: 0.45, roughness: 0.42 });
      lineMats3D[line].userData.line = line;
    }
    return lineMats3D[line];
  }

  // Shared finishes of the plant. Metals mirror the sky (scene3D.environment), so they need no extra lights
  let mats3D = null;
  function canvasTexture(w, h, draw, ru, rv) {
    const c = document.createElement("canvas");
    c.width = w; c.height = h;
    draw(c.getContext("2d"), w, h);
    const tex = new THREE.CanvasTexture(c);
    tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
    tex.repeat.set(ru || 1, rv || 1);
    tex.anisotropy = 8;
    return tex;
  }

  // Aluminium insulation jacket: one sheet per tile, lapped and riveted at its edges, a little dull and uneven
  function jacketTexture(ru, rv) {
    return canvasTexture(256, 256, (p, w, h) => {
      p.fillStyle = "#e3e6e8";
      p.fillRect(0, 0, w, h);
      for (let i = 0; i < 340; i++) {
        p.fillStyle = `rgba(${Math.random() < 0.5 ? "120,128,134" : "255,255,255"}, ${0.03 + 0.07 * Math.random()})`;
        p.fillRect(0, Math.random() * h, w, 0.6 + 2 * Math.random());
      }
      const soil = p.createLinearGradient(0, 0, 0, h);
      soil.addColorStop(0, "rgba(92, 88, 80, 0.20)");
      soil.addColorStop(0.25, "rgba(92, 88, 80, 0)");
      p.fillStyle = soil;
      p.fillRect(0, 0, w, h);
      p.fillStyle = "#6d757b"; p.fillRect(0, 0, w, 5); p.fillRect(0, 0, 4, h);
      p.fillStyle = "#ffffff"; p.fillRect(0, 5, w, 3); p.fillRect(4, 0, 2, h);
      p.fillStyle = "#7d858b";
      for (let i = 16; i < w; i += 32) { p.fillRect(i, 14, 4, 4); p.fillRect(12, i, 4, 4); }
    }, ru, rv);
  }
  function jacketMat(ru, rv) {
    const map = jacketTexture(ru, rv);
    return new THREE.MeshStandardMaterial({ map, bumpMap: map, bumpScale: 0.025, metalness: 0.75, roughness: 0.42 });
  }

  function plantMats() {
    if (mats3D) return mats3D;
    const std = (color, metalness, roughness, more) => new THREE.MeshStandardMaterial({ color, metalness, roughness, ...more });
    // Bearing bars and cross rods with the gaps cut out; tile = 0.5 m
    const grid = canvasTexture(128, 128, (p, w, h) => {
      p.clearRect(0, 0, w, h);
      p.fillStyle = "#aeb5ba";
      for (let i = 0; i < w; i += 16) p.fillRect(i, 0, 7, h);
      for (let i = 0; i < h; i += 64) p.fillRect(0, i, w, 9);
    });
    const wire = canvasTexture(64, 64, (p, w, h) => {
      p.clearRect(0, 0, w, h);
      p.fillStyle = "#d0d4d8";
      for (let i = 0; i < w; i += 16) { p.fillRect(i, 0, 4, h); p.fillRect(0, i, w, 4); }
    });
    const cast = canvasTexture(256, 256, (p, w, h) => {
      p.fillStyle = "#c9c7c0";
      p.fillRect(0, 0, w, h);
      for (let i = 0; i < 2600; i++) {
        p.fillStyle = `rgba(${Math.random() < 0.6 ? "104,100,92" : "244,242,236"}, ${0.05 + 0.14 * Math.random()})`;
        p.fillRect(Math.random() * w, Math.random() * h, 1 + 3 * Math.random(), 1 + 2 * Math.random());
      }
      for (let i = 0; i < 26; i++) {
        p.fillStyle = `rgba(90, 84, 74, ${0.04 + 0.05 * Math.random()})`;
        p.fillRect(Math.random() * w, 0, 2 + 10 * Math.random(), h * (0.3 + 0.7 * Math.random()));
      }
    });
    const stackPaint = canvasTexture(256, 256, (p, w, h) => { // rain and soot run down from the mouth
      p.fillStyle = "#d9dbda";
      p.fillRect(0, 0, w, h);
      for (let i = 0; i < 90; i++) {
        const x = Math.random() * w, len = h * (0.2 + 0.7 * Math.random()), g = p.createLinearGradient(0, 0, 0, len);
        g.addColorStop(0, `rgba(82, 74, 64, ${0.10 + 0.16 * Math.random()})`);
        g.addColorStop(1, "rgba(82, 74, 64, 0)");
        p.fillStyle = g;
        p.fillRect(x, 0, 1 + 6 * Math.random(), len);
      }
    });
    mats3D = {
      clad: jacketMat(1, 1),
      cladPlain: std(0xc9ced2, 0.75, 0.42),
      band: std(0xb4babf, 0.85, 0.35),
      steel: std(0x7c878f, 0.55, 0.52),        // galvanised sections
      paint: std(0x6f8796, 0.20, 0.42),        // equipment enamel
      paintDark: std(0x3d4a54, 0.25, 0.45),
      motor: std(0x1f5a8c, 0.20, 0.40),
      stainless: std(0xd3d7da, 0.90, 0.28),
      machined: std(0xb9bec2, 0.95, 0.22),
      bolt: std(0x4b5258, 0.80, 0.40),
      dark: std(0x33383d, 0.45, 0.55),
      rubber: std(0x15171a, 0.0, 0.85),
      rail: std(0xe0a100, 0.10, 0.45),
      guard: std(0xd8650f, 0.10, 0.50),
      red: std(0xb3261e, 0.10, 0.45),
      white: std(0xe6e8e9, 0.05, 0.45),
      cable: std(0x202327, 0.0, 0.70),
      stack: std(0xffffff, 0.25, 0.55, { map: stackPaint }),
      stackRed: std(0xb8443a, 0.15, 0.60, { map: stackPaint }),
      concrete: std(0xd9d7d0, 0.0, 0.92, { map: cast }),
      grating: std(0xffffff, 0.60, 0.50, { map: grid, alphaTest: 0.4, side: THREE.DoubleSide }),
      wire: std(0xffffff, 0.60, 0.45, { map: wire, alphaTest: 0.2, side: THREE.DoubleSide })
    };
    return mats3D;
  }

  // Collects many small parts and draws them as one mesh per material
  function partKit() {
    const turn = { x: [0, 0, Math.PI / 2], y: [0, 0, 0], z: [Math.PI / 2, 0, 0] }, byMat = new Map();
    const M = plantMats(), V = p => new THREE.Vector3(...p);
    let frame = null;
    const kit = {
      add(geo, mat, x, y, z, axis) {
        const g = geo.index ? geo.toNonIndexed() : geo.clone();
        g.applyMatrix4(new THREE.Matrix4().makeRotationFromEuler(new THREE.Euler(...turn[axis || "y"])).setPosition(x, y, z));
        if (frame) g.applyMatrix4(frame);
        if (!byMat.has(mat)) byMat.set(mat, []);
        byMat.get(mat).push(g);
      },
      // Everything that draw() adds is placed at x, y, z with its local x axis along `axis` and its local y axis along `up`
      place(x, y, z, axis, up, draw) {
        const X = V(axis), Y = V(up), outer = frame;
        frame = new THREE.Matrix4().makeBasis(X, Y, X.clone().cross(Y)).setPosition(x, y, z);
        if (outer) frame.premultiply(outer);
        draw(kit);
        frame = outer;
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
      // H section from a to b; depth h is vertical, or along `side` for a column
      beam(a, b, h, w, mat, side) {
        const A = V(a), Y = V(b).sub(A), len = Y.length(), t = Math.max(0.03, h * 0.08);
        Y.normalize();
        const Z = V(side || (Math.abs(Y.y) > 0.99 ? [0, 0, 1] : [0, 1, 0]));
        const X = Y.clone().cross(Z).normalize();
        const at = new THREE.Matrix4().makeBasis(X, Y, X.clone().cross(Y)).setPosition(A.addScaledVector(Y, len / 2));
        [[w, t, h / 2 - t / 2], [w, t, t / 2 - h / 2], [t, h - 2 * t, 0]].forEach(([bw, bd, z]) => {
          kit.add(new THREE.BoxGeometry(bw, len, bd).translate(0, 0, z).applyMatrix4(at), mat, 0, 0, 0);
        });
      },
      // Column on its footing, base plate and anchor bolts
      column(x, z, y1, h, w, side) {
        kit.box(h + 0.7, 0.35, h + 0.7, M.concrete, x, 0.17, z);
        kit.box(h + 0.3, 0.05, h + 0.3, M.steel, x, 0.375, z);
        [-1, 1].forEach(i => [-1, 1].forEach(j => kit.rod(0.03, 0.16, M.bolt, x + i * (h / 2 + 0.08), 0.46, z + j * (h / 2 + 0.08))));
        kit.beam([x, 0.4, z], [x, y1, z], h, w, M.steel, side);
      },
      // Flat bars or angles crossing between two bays
      cross(a, b, c, d) { strut(kit, a, b, 0.05, M.steel); strut(kit, c, d, 0.05, M.steel); },
      // Bolted flange pair around a pipe of radius r
      flange(r, x, y, z, axis, mat) {
        const o = r + 0.17, d = axis === "x" ? [1, 0, 0] : axis === "z" ? [0, 0, 1] : [0, 1, 0];
        [-0.075, 0.075].forEach(k => kit.rod(o, 0.11, mat || M.stainless, x + k * d[0], y + k * d[1], z + k * d[2], axis));
        kit.bolts(o - 0.07, r > 0.45 ? 16 : 10, M.bolt, x, y, z, axis, 0.028, 0.36);
      },
      // Valve on a pipe of radius r: hand wheel ("gate") or diaphragm drive ("control")
      valve(kind, r, x, y, z, axis, up, body) {
        const paint = body || M.paint, half = 1.5 * r + 0.18;
        kit.place(x, y, z, axis === "x" ? [1, 0, 0] : axis === "z" ? [0, 0, 1] : [0, 1, 0], up, () => {
          [-1, 1].forEach(e => {
            kit.flange(r, e * half, 0, 0, "x", paint);
            kit.add(new THREE.CylinderGeometry(r * 1.05, r * 1.3, half - 0.1, 18).rotateZ(-e * Math.PI / 2), paint, e * half / 2, 0, 0);
          });
          kit.add(new THREE.SphereGeometry(r * 1.45, 20, 14), paint, 0, 0, 0);
          kit.rod(r * 0.8, r * 1.5, paint, 0, r * 1.5, 0);
          kit.rod(r * 1.2, 0.14, paint, 0, r * 2.25, 0);
          kit.bolts(r * 1.05, 8, M.bolt, 0, r * 2.25, 0, "y", 0.025, 0.28);
          const top = r * 2.25 + (kind === "control" ? 0.75 : 0.95);
          [-1, 1].forEach(e => kit.box(0.07, top - r * 2.25, 0.12, paint, e * r * 0.55, (top + r * 2.25) / 2, 0));
          kit.rod(0.045, top - r, M.machined, 0, (top + r) / 2 + 0.1, 0);
          if (kind === "control") {
            const d = Math.max(0.42, r * 1.5);
            kit.add(new THREE.LatheGeometry([[0, 0], [d * 0.55, 0.02], [d, 0.17], [d, 0.23], [d * 0.6, 0.42], [0, 0.46]].map(q => new THREE.Vector2(...q)), 24), M.red, 0, top, 0);
            kit.bolts(d * 0.93, 14, M.bolt, 0, top + 0.2, 0, "y", 0.02, 0.14);
            kit.box(0.26, 0.34, 0.2, M.white, r * 0.55 + 0.2, top - 0.35, 0);
          } else {
            const w = Math.max(0.3, r * 1.05);
            kit.add(new THREE.TorusGeometry(w, 0.035, 8, 24).rotateX(Math.PI / 2), M.red, 0, top, 0);
            [0, 1, 2].forEach(i => kit.add(new THREE.BoxGeometry(2 * w, 0.03, 0.05).rotateY(i * Math.PI / 3), M.red, 0, top, 0));
            kit.rod(0.035, 0.45, M.machined, 0, top + 0.2, 0);
          }
        });
      },
      // Pressure gauge on a short stem; the dial looks along +z (or -z)
      gauge(x, y, z, back) {
        const s = back ? -1 : 1;
        kit.rod(0.025, 0.4, M.stainless, x, y + 0.2, z);
        kit.rod(0.14, 0.09, M.dark, x, y + 0.5, z, "z");
        kit.add(new THREE.CircleGeometry(0.12, 20).rotateY(back ? Math.PI : 0), M.white, x, y + 0.5, z + s * 0.05);
        kit.add(new THREE.BoxGeometry(0.015, 0.1, 0.01).translate(0, 0.04, 0).rotateZ(0.7), M.red, x, y + 0.5, z + s * 0.055);
      },
      grate(w, d, x, y, z) {
        const g = new THREE.PlaneGeometry(w, d).rotateX(-Math.PI / 2), uv = g.attributes.uv;
        for (let i = 0; i < uv.count; i++) uv.setXY(i, uv.getX(i) * w * 2, uv.getY(i) * d * 2);
        kit.add(g, M.grating, x, y, z);
        [-1, 1].forEach(e => { kit.box(w, 0.2, 0.06, M.steel, x, y - 0.09, z + e * d / 2); kit.box(0.06, 0.2, d, M.steel, x + e * w / 2, y - 0.09, z); });
      },
      // Handrail with knee rail and toe plate along points [x, z] at floor level y
      rail(points, y) {
        points.slice(1).forEach((b, i) => {
          const a = points[i], len = Math.hypot(b[0] - a[0], b[1] - a[1]), n = Math.max(1, Math.round(len / 1.5));
          [0.55, 1.1].forEach(h => strut(kit, [a[0], y + h, a[1]], [b[0], y + h, b[1]], 0.028, M.rail));
          strut(kit, [a[0], y + 0.07, a[1]], [b[0], y + 0.07, b[1]], 0.05, M.rail);
          for (let k = 0; k <= n; k++) kit.rod(0.028, 1.1, M.rail, a[0] + (b[0] - a[0]) * k / n, y + 0.55, a[1] + (b[1] - a[1]) * k / n);
        });
      },
      // Pipe shoe between the steel (y0) and a pipe of radius r at height y
      shoe(x, y, z, r, axis, y0) {
        const h = y - r * 0.8 - y0, along = axis === "x";
        kit.box(along ? 0.6 : 0.06, h, along ? 0.06 : 0.6, M.steel, x, y0 + h / 2, z);
        kit.box(along ? 0.6 : 0.3, 0.04, along ? 0.3 : 0.6, M.steel, x, y0 + 0.02, z);
        [-0.2, 0.2].forEach(d => kit.rod(r + 0.025, 0.07, M.steel, x + (along ? d : 0), y, z + (along ? 0 : d), axis));
      },
      // T support under one pipe; the pipe runs along `axis`
      post(x, y, z, r, axis) {
        const top = y - r - 0.16, half = r + 0.4;
        kit.column(x, z, top - 0.2, 0.28, 0.26);
        kit.beam(axis === "x" ? [x, top - 0.1, z - half] : [x - half, top - 0.1, z], axis === "x" ? [x, top - 0.1, z + half] : [x + half, top - 0.1, z], 0.2, 0.2, M.steel);
        kit.shoe(x, y, z, r, axis, top);
      },
      // Concrete sleeper under a pipe near the ground
      sleeper(x, y, z, r, axis) {
        const top = Math.max(0.06, y - r - 0.03);
        kit.box(axis === "x" ? 0.35 : 1.5, top, axis === "x" ? 1.5 : 0.35, M.concrete, x, top / 2, z);
        kit.rod(r + 0.03, 0.12, M.steel, x, y, z, axis);
      },
      // Caged ladder on the west side of a round body
      ladder(x, z, y0, y1) {
        const steel = M.rail;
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
    const M = plantMats(), clad = M.cladPlain, steel = M.steel, dark = std(0x1e293b, 0.05, 0.85), blue = M.motor;
    const bright = std(0xf1f5f9, 0.35, 0.28), hot = std(0x8a7f76, 0.40, 0.45), gasYellow = std(0xeab308, 0.20, 0.45), green = std(0x15803d, 0.25, 0.45), floor = std(0x8b929a, 0.05, 0.85);
    const u = partKit(), HALL = { x: 7.5, z0: -54, z1: -34, eave: 9.6, ridge: 11.6 };

    // Exhaust duct: turbine collector, hall wall, diverter with bypass stack, boiler
    u.box(2.9, 2.9, 1.6, clad, 0, 6.4, -21.9);
    u.box(2.4, 2.4, 6.6, clad, 0, 6.4, -25.9);
    u.box(2.6, 2.6, 0.75, dark, 0, 6.4, -23.4); // fabric expansion joint
    [-22.75, -25.2, -27.2, -29.1, -32.4, -36, -39.5].forEach(z => u.box(2.75, 2.75, 0.14, steel, 0, 6.4, z));
    u.box(3.0, 3.0, 3.0, clad, 0, 6.4, -30.7);
    u.box(0.6, 1.0, 0.6, blue, 1.8, 6.4, -30.7); // diverter drive
    // Bypass stack: transition, silencer section, welded courses, open mouth
    u.add(new THREE.CylinderGeometry(1.15, 1.5, 0.9, 40), clad, 0, 8.35, -30.7);
    u.rod(1.12, 2.4, M.stack, 0, 9.9, -30.7);
    u.rod(1.5, 4.0, clad, 0, 13.0, -30.7);
    [11.0, 15.0].forEach((y, i) => u.add(new THREE.CylinderGeometry(i ? 1.12 : 1.5, i ? 1.5 : 1.12, 0.4, 40), clad, 0, y + (i ? 0.2 : -0.2), -30.7));
    u.add(new THREE.CylinderGeometry(1.1, 1.12, 4.4, 40, 1, true), M.stack, 0, 17.4, -30.7);
    [8.85, 11.2, 13.0, 14.8, 17.4, 19.5].forEach(y => u.rod(y > 11 && y < 15 ? 1.54 : 1.18, 0.1, steel, 0, y, -30.7));
    u.rod(1.0, 0.05, M.rubber, 0, 19.35, -30.7);
    u.ladder(-1.95, -30.7, 7.9, 15.2);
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
    const M = plantMats();
    const steelShellMat = M.paint, stainlessMat = M.stainless, motorBlueMat = M.motor, darkExhaustMat = M.dark;
    const paintMat = M.paint, gratingMat = M.grating, railMat = M.rail, jointMat = M.rubber, guardMat = M.guard, plainCladMat = M.cladPlain;
    // Insulation jacket, one material per vessel so that hovering tints only that vessel
    const cladding = (around, along) => jacketMat(around, along);
    const ellipsoidHead = (r, depth) => new THREE.SphereGeometry(r, 36, 14, 0, Math.PI * 2, 0, Math.PI / 2).scale(1, depth / r, 1);
    const lathe = (profile, n) => new THREE.LatheGeometry(profile.map(([r, d]) => new THREE.Vector2(r, d)), n || 40);

    // A. WHRU Atık Isı Kazanları (1..5 Dynamic WHRU Boilers)
    // One set of details, shared by all boilers: skirt, gas inlet hood, coil header box, stack, platforms, ladders, manways
    const bk = partKit();
    bk.rod(4.35, 0.1, M.steel, 0, 0.86, 0);
    bk.rod(4.2, 0.08, M.steel, 0, 1.28, 0);
    bk.rod(3.68, 0.75, M.paintDark, 0, 1.15, 0);
    for (let i = 0; i < 24; i++) bk.add(new THREE.BoxGeometry(0.62, 0.36, 0.05).translate(3.95, 0, 0).rotateY(i * Math.PI / 12 + 0.065), M.steel, 0, 1.08, 0);
    bk.bolts(4.05, 24, M.bolt, 0, 1.3, 0, "y", 0.07, 0.3);
    [2.6, 4.3, 7.6, 9.6, 11.4].forEach(y => bk.rod(3.64, 0.09, M.band, 0, y, 0));
    // Gas inlet: framed square opening around the exhaust duct
    bk.box(3.5, 3.5, 1.1, plainCladMat, 0, 6.4, -3.3);
    [-1, 1].forEach(e => { bk.box(0.12, 3.7, 0.2, M.steel, e * 1.76, 6.4, -3.85); bk.box(3.64, 0.12, 0.2, M.steel, 0, 6.4 + e * 1.76, -3.85); });
    [-1.1, 0, 1.1].forEach(d => { bk.box(3.6, 0.09, 1.0, M.steel, 0, 6.4 + d, -3.35); bk.box(0.09, 3.6, 1.0, M.steel, d, 6.4, -3.35); });
    // Coil header box: the oil headers and tube bends sit here, outside the gas
    bk.box(1.1, 9.2, 2.7, plainCladMat, 3.55, 6.25, 0);
    [-1, 1].forEach(e => bk.box(0.14, 9.3, 0.14, M.steel, 4.1, 6.25, e * 1.32));
    for (let y = 1.7; y < 11; y += 1.52) bk.box(1.14, 0.1, 2.76, M.steel, 3.56, y, 0);
    [2.4, 3.9, 5.4, 6.9, 8.6, 10.3].forEach(y => [-0.65, 0.65].forEach(z => bk.box(0.05, 0.12, 0.3, M.dark, 4.13, y, z)));
    [10.0, 2.5].forEach(y => { bk.rod(0.3, 0.5, stainlessMat, 4.2, y, 0, "x"); bk.flange(0.26, 4.42, y, 0, "x"); });
    [3.2, 9.2].forEach(y => { bk.rod(0.05, 0.45, stainlessMat, 4.3, y, 0.9, "x"); bk.box(0.16, 0.2, 0.16, M.paint, 4.55, y, 0.9); }); // thermocouple heads
    // Stack: cone, expansion joint, welded courses, helical strakes against wind vibration, warning bands
    bk.add(new THREE.CylinderGeometry(1.45, 3.62, 2.0, 40), plainCladMat, 0, 12.8, 0);
    [0.25, 1.0, 1.7].forEach(h => bk.rod(3.62 - 1.085 * h + 0.03, 0.08, M.band, 0, 11.8 + h, 0));
    bk.rod(1.6, 0.12, M.steel, 0, 13.86, 0);
    bk.bolts(1.53, 20, M.bolt, 0, 13.95, 0, "y", 0.04, 0.3);
    [14.05, 14.2, 14.35, 14.5].forEach(y => bk.add(new THREE.TorusGeometry(1.4, 0.1, 8, 40).rotateX(Math.PI / 2), M.rubber, 0, y, 0));
    bk.rod(1.6, 0.12, M.steel, 0, 14.68, 0);
    bk.add(new THREE.CylinderGeometry(1.36, 1.4, 9.2, 40, 1, true), M.stack, 0, 19.3, 0);
    [[24.55, M.stackRed], [25.85, M.stack], [27.15, M.stackRed]].forEach(([y, mat]) => bk.add(new THREE.CylinderGeometry(1.35, 1.35, 1.3, 40, 1, true), mat, 0, y, 0));
    [17.0, 19.4, 21.8, 23.9, 27.75].forEach(y => bk.rod(1.44, 0.1, M.steel, 0, y, 0));
    [0, 1, 2].forEach(s => {
      for (let i = 0; i < 26; i++) {
        const a = s * 2 * Math.PI / 3 + i * 0.16;
        bk.add(new THREE.BoxGeometry(0.2, 0.26, 0.04).rotateX(0.75).translate(1.46, 0, 0).rotateY(a), M.stack, 0, 20.0 + i * 0.145, 0);
      }
    });
    bk.add(new THREE.RingGeometry(1.15, 1.42, 40).rotateX(-Math.PI / 2), M.dark, 0, 27.82, 0);
    bk.rod(1.2, 0.05, M.rubber, 0, 27.3, 0); // dark mouth
    [0.6, 2.7, 4.8].forEach(a => bk.rod(0.02, 1.5, M.machined, 1.4 * Math.cos(a), 28.3, 1.4 * Math.sin(a)));
    // Platforms: around the casing and at the stack sampling ports
    [[3.62, 4.85, 8.4], [1.42, 2.55, 16.4]].forEach(([r0, r1, y]) => {
      const floor = new THREE.RingGeometry(r0, r1, 48).rotateX(-Math.PI / 2), p = floor.attributes.position, uv = floor.attributes.uv;
      for (let i = 0; i < uv.count; i++) uv.setXY(i, p.getX(i) * 2, p.getZ(i) * 2);
      bk.add(floor, M.grating, 0, y, 0);
      bk.add(new THREE.CylinderGeometry(r1, r1, 0.2, 48, 1, true), M.steel, 0, y - 0.08, 0);
      [0.09, 0.6, 1.1].forEach(h => bk.add(new THREE.TorusGeometry(r1, h < 0.1 ? 0.05 : 0.03, 6, 48).rotateX(Math.PI / 2), M.rail, 0, y + h, 0));
      const n = r1 > 3 ? 20 : 10;
      for (let i = 0; i < n; i++) {
        const a = (i + 0.5) * 2 * Math.PI / n, c = Math.cos(a), s = Math.sin(a);
        bk.rod(0.03, 1.1, M.rail, r1 * c, y + 0.55, r1 * s);
        if (i % 2) continue;
        bk.add(new THREE.BoxGeometry(r1 - r0, 0.18, 0.09).translate((r0 + r1) / 2, 0, 0).rotateY(-a), M.steel, 0, y - 0.11, 0);
        strut(bk, [r1 * 0.98 * c, y - 0.15, r1 * 0.98 * s], [r0 * c, y - 1.15, r0 * s], 0.05, M.steel);
      }
    });
    [[0, 1], [1, 0]].forEach(([x, z]) => { bk.rod(0.13, 0.7, stainlessMat, x * 1.6, 17.5, z * 1.6, x ? "x" : "z"); bk.rod(0.24, 0.08, stainlessMat, x * 1.95, 17.5, z * 1.95, x ? "x" : "z"); });
    bk.ladder(-5.05, 0, 0.8, 9.6);
    bk.ladder(-3.85, 0.9, 8.4, 11.9);
    bk.ladder(-1.75, 0, 13.0, 17.6);
    bk.ladder(-1.75, 0.0, 17.6, 26.6);
    // Bolted manways with davit arms, at the lower casing and above the platform
    [[5.0, -0.75], [9.7, -0.75], [5.0, 0.8]].forEach(([y, a]) => {
      const put = (geo, d, mat, dx, dy) => bk.add(geo.translate(dx || 0, dy || 0, d).rotateY(a), mat, 0, y, 0);
      const disc = (r, len) => new THREE.CylinderGeometry(r, r, len, 28).rotateX(Math.PI / 2);
      put(disc(0.56, 0.6), 3.7, plainCladMat);
      put(disc(0.76, 0.1), 3.98, M.steel);
      put(disc(0.76, 0.1), 4.1, M.paint);
      for (let i = 0; i < 16; i++) put(disc(0.035, 0.34), 4.04, M.bolt, 0.67 * Math.cos(i * Math.PI / 8), 0.67 * Math.sin(i * Math.PI / 8));
      put(new THREE.TorusGeometry(0.16, 0.025, 6, 14), 4.2, M.steel, 0, 0.1);
      put(new THREE.BoxGeometry(0.06, 1.0, 0.06), 4.04, M.steel, 0.88, 0.2);
      put(new THREE.BoxGeometry(0.9, 0.06, 0.06), 4.12, M.steel, 0.45, 0.72);
    });
    const boilerDetail = bk.bake();

    whruXCoords.forEach((x, idx) => {
      const boilerGrp = new THREE.Group();
      boilerGrp.position.set(x, 0, -18);

      // Ana Dikey Kazan Gövdesi
      const body = new THREE.Mesh(new THREE.CylinderGeometry(3.6, 3.6, 10.4, 56), cladding(14, 7));
      body.position.y = 6.6;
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

    // Saddle support of a horizontal vessel: web, ribs, base plate, wear plate, anchor bolts
    const saddle = (kit, x, r, axisY, width) => {
      const h = axisY - 0.6 * r - 0.9;
      kit.box(0.08, h, width, M.steel, x, 0.9 + h / 2, 0);
      [-0.46, -0.23, 0, 0.23, 0.46].forEach(k => kit.box(0.7, h * (0.72 + 0.6 * Math.abs(k)), 0.06, M.steel, x, 0.9 + h * (0.36 + 0.3 * Math.abs(k)), k * width));
      kit.box(1.0, 0.07, width + 0.3, M.steel, x, 0.935, 0);
      [-0.35, 0.35].forEach(dx => [-1, 1].forEach(e => kit.rod(0.05, 0.24, M.bolt, x + dx, 1.06, e * (width / 2 + 0.04))));
      kit.add(new THREE.CylinderGeometry(r + 0.05, r + 0.05, 0.9, 32, 1, true, -Math.PI / 3, 2 * Math.PI / 3).rotateY(-Math.PI / 2), M.steel, x, axisY, 0, "x");
    };
    // Pair of body flanges with stud bolts and the tubesheet edge between them
    const girthFlange = (kit, x, y, r) => {
      kit.rod(r, 0.2, M.paint, x - 0.17, y, 0, "x");
      kit.rod(r, 0.2, M.paint, x + 0.17, y, 0, "x");
      kit.rod(r - 0.03, 0.12, M.machined, x, y, 0, "x");
      kit.bolts(r - 0.12, 36, M.bolt, x, y, 0, "x", 0.05, 0.72);
    };
    // Spring relief valve on a vessel top: inlet, body, bonnet, side outlet with a vent pipe
    const reliefValve = (kit, x, y) => {
      kit.rod(0.11, 0.5, stainlessMat, x, y, 0);
      kit.flange(0.1, x, y + 0.25, 0, "y");
      kit.add(new THREE.SphereGeometry(0.22, 16, 12), M.red, x, y + 0.52, 0);
      kit.rod(0.11, 0.62, M.red, x, y + 0.95, 0);
      kit.rod(0.13, 0.12, M.red, x, y + 1.3, 0);
      kit.rod(0.13, 0.5, stainlessMat, x, y + 0.52, 0.35, "z");
      kit.add(new THREE.SphereGeometry(0.13, 12, 8), stainlessMat, x, y + 0.52, 0.6);
      kit.rod(0.13, 1.7, stainlessMat, x, y + 1.37, 0.6);
    };
    // Insulated nozzle with its flange, along `axis`
    const nozzle = (kit, r, len, x, y, z, axis, fx, fy, fz) => {
      kit.rod(r + 0.05, len, plainCladMat, x, y, z, axis);
      kit.flange(r, fx, fy, fz, axis);
    };
    const nameplate = (kit, x, y, z) => { kit.box(0.7, 0.42, 0.05, M.machined, x, y, z); kit.box(0.6, 0.05, 0.06, M.dark, x, y + 0.1, z); kit.box(0.6, 0.03, 0.06, M.dark, x, y - 0.02, z); kit.box(0.6, 0.03, 0.06, M.dark, x, y - 0.1, z); };
    const liftingLug = (kit, x, y) => { kit.box(0.5, 0.34, 0.07, M.steel, x, y, 0); kit.add(new THREE.TorusGeometry(0.13, 0.04, 6, 14), M.steel, x, y + 0.2, 0); };

    // B. Siklopentan Aşırı Kızdırıcı (Superheater - SH)
    const shGrp = new THREE.Group();
    shGrp.position.set(26, 0, -18);

    const shBody = new THREE.Mesh(new THREE.CylinderGeometry(2.4, 2.4, 9.3, 48), cladding(9, 8));
    shBody.rotation.z = Math.PI / 2;
    shBody.position.y = 3.6;
    shBody.castShadow = shBody.receiveShadow = true;
    shGrp.add(shBody);

    const shKit = partKit();
    [-4.8, 4.8].forEach(x => girthFlange(shKit, x, 3.6, 2.72));
    [-2.0, 0.4, 3.4].forEach(x => shKit.rod(2.43, 0.07, M.band, x, 3.6, 0, "x"));
    // West: channel with bolted flat cover and its davit; east: bonnet
    shKit.rod(2.32, 1.2, paintMat, -5.65, 3.6, 0, "x");
    [-6.2, -6.45].forEach(x => shKit.rod(2.7, 0.2, paintMat, x, 3.6, 0, "x"));
    shKit.bolts(2.56, 36, M.bolt, -6.33, 3.6, 0, "x", 0.05, 0.6);
    shKit.rod(1.9, 0.06, paintMat, -6.57, 3.6, 0, "x");
    [-0.6, 0.6].forEach(z => shKit.add(new THREE.TorusGeometry(0.16, 0.03, 6, 14).rotateY(Math.PI / 2), M.steel, -6.62, 5.2, z));
    shKit.rod(0.09, 3.6, M.steel, -5.9, 5.0, -2.7);
    strut(shKit, [-5.9, 6.75, -2.7], [-6.5, 6.75, -0.1], 0.08, M.steel);
    shKit.rod(0.03, 0.6, M.bolt, -6.5, 6.45, -0.1);
    shKit.rod(2.32, 0.3, paintMat, 5.1, 3.6, 0, "x");
    shKit.add(ellipsoidHead(2.32, 1.0).rotateZ(-Math.PI / 2), paintMat, 5.25, 3.6, 0);
    [-3, 3].forEach(x => saddle(shKit, x, 2.4, 3.6, 4.2));
    reliefValve(shKit, 1.6, 6.1);
    [-2.7, 3.2].forEach(x => liftingLug(shKit, x, 6.12));
    nameplate(shKit, 0.4, 3.9, 2.44);
    shKit.box(0.1, 0.5, 0.5, M.steel, 0.4, 3.9, 2.36);
    [[-0.4, 6.1], [2.6, 6.1]].forEach(([x, y]) => shKit.gauge(x, y - 0.12, 0));
    [-5.5, -1.0].forEach(x => shKit.valve("gate", 0.07, x, 1.05, x < -3 ? 0 : 0.0, "y", [0, 0, 1])); // drains

    // Flanşlı Nozullar
    const shNozIn = [-1.5, 6.1, 0];    // Gövde üstü kızgın yağ girişi
    const shNozOut = [2.0, 1.4, 0];    // Gövde altı kızgın yağ çıkışı
    const shVapIn = [6.1, 3.6, 0];     // Doğu ayna buhar girişi
    const shVapOut = [-5.5, 6.1, 0];   // Batı ayna kızgın buhar çıkışı
    nozzle(shKit, 0.34, 0.7, ...shNozIn, "y", -1.5, 6.55, 0);
    shKit.rod(0.38, 0.7, plainCladMat, ...shNozOut);
    nozzle(shKit, 0.32, 0.5, ...shVapIn, "x", 6.35, 3.6, 0);
    nozzle(shKit, 0.32, 0.7, ...shVapOut, "y", -5.5, 6.55, 0);
    shGrp.add(shKit.bake());

    shGrp.userData = { id: "node_sh", name: "Siklopentan Aşırı Kızdırıcı (SH)", type: "sh" };
    plant3DGroup.add(shGrp);
    interactiveObjects.push(shBody);
    shBody.userData = shGrp.userData;

    // C. Ön Isıtıcı / Evaporatör (PH / Kettle Evaporator)
    const phGrp = new THREE.Group();
    phGrp.position.set(45, 0, -18);

    const phBody = new THREE.Mesh(new THREE.CylinderGeometry(2.8, 2.8, 9.9, 48), cladding(11, 8));
    phBody.rotation.z = Math.PI / 2;
    phBody.position.set(0.55, 3.9, 0);
    phBody.castShadow = phBody.receiveShadow = true;
    phGrp.add(phBody);

    const phKit = partKit();
    // Kettle shape: the bundle enters through a smaller channel, the shell widens over an eccentric cone (flat bottom line)
    const cone = new THREE.CylinderGeometry(1.7, 2.8, 1.2, 40, 1, true), cp = cone.attributes.position;
    for (let i = 0; i < cp.count; i++) if (cp.getY(i) > 0) cp.setX(i, cp.getX(i) - 1.1);
    phKit.add(cone, plainCladMat, -5.0, 3.9, 0, "x");
    girthFlange(phKit, -5.8, 2.8, 2.02);
    phKit.rod(1.66, 1.3, paintMat, -6.55, 2.8, 0, "x");
    [-7.15, -7.35].forEach(x => phKit.rod(2.0, 0.16, paintMat, x, 2.8, 0, "x"));
    phKit.bolts(1.88, 28, M.bolt, -7.25, 2.8, 0, "x", 0.045, 0.52);
    phKit.add(ellipsoidHead(2.8, 1.4).rotateZ(-Math.PI / 2), plainCladMat, 5.5, 3.9, 0);
    [-4.3, -2.2, 1.9, 5.5].forEach(x => phKit.rod(2.83, 0.07, M.band, x, 3.9, 0, "x"));
    [-3.0, 4.6].forEach(x => saddle(phKit, x, 2.8, 3.9, 5.0));
    [2.6, 3.6].forEach(x => reliefValve(phKit, x, 6.85));
    [-2.0, 4.8].forEach(x => liftingLug(phKit, x, 6.8));
    nameplate(phKit, -1.4, 4.0, 2.86);
    // Level gauge and level transmitter on the south side, manway in the east head
    [[0.6, 0.09], [1.2, 0.13]].forEach(([x, r]) => {
      phKit.rod(r, 2.7, stainlessMat, x, 4.2, 3.35);
      [3.1, 5.2].forEach(y => { phKit.rod(0.05, 0.9, stainlessMat, x, y, 2.95, "z"); phKit.box(0.16, 0.16, 0.16, M.paint, x, y, 3.05); });
    });
    phKit.box(0.12, 1.9, 0.05, M.white, 0.6, 4.2, 3.46);
    phKit.box(0.05, 1.8, 0.02, M.red, 0.6, 4.2, 3.5);
    phKit.rod(0.19, 0.32, M.motor, 1.2, 5.75, 3.35);
    phKit.rod(0.6, 0.8, plainCladMat, 6.9, 3.9, 0, "x");
    [7.25, 7.4].forEach(x => phKit.rod(0.84, 0.1, M.paint, x, 3.9, 0, "x"));
    phKit.bolts(0.75, 20, M.bolt, 7.33, 3.9, 0, "x", 0.035, 0.36);
    // Service platform along the south side with its ladder and brackets
    phKit.grate(5.6, 1.0, 3.4, 5.5, 3.5);
    phKit.rail([[0.6, 3.05], [0.6, 4.0], [6.2, 4.0]], 5.5);
    [1.6, 3.4, 5.2].forEach(x => { phKit.box(0.1, 0.16, 1.7, M.steel, x, 5.34, 3.1); strut(phKit, [x, 5.3, 3.95], [x, 3.9, 2.85], 0.06, M.steel); });
    [6.35, 6.85].forEach(x => phKit.rod(0.035, 6.4, M.rail, x, 3.4, 3.5));
    for (let y = 0.6; y < 5.6; y += 0.32) phKit.rod(0.02, 0.5, M.rail, 6.6, y, 3.5, "x");

    // Buhar kubbesi ve nozullar
    const phDome = [0, 7.0, 0], phDomeFlange = [0, 7.65, 0];
    // Kettle: the oil runs in the tubes, in and out through the channel; the cyclopentane boils in the shell
    const phNozOilIn = [-6.5, 4.6, 0], phNozOilOut = [-6.5, 1.15, 0], phNozLiqIn = [3.0, 1.2, 0];
    phKit.rod(1.3, 1.2, plainCladMat, ...phDome);
    phKit.rod(1.55, 0.14, M.paint, ...phDomeFlange);
    phKit.rod(1.55, 0.14, M.paint, 0, 7.82, 0);
    phKit.bolts(1.44, 24, M.bolt, 0, 7.73, 0, "y", 0.04, 0.46);
    phKit.flange(0.32, 0, 8.05, 0, "y");
    phKit.rod(0.37, 0.4, plainCladMat, 0, 7.98, 0);
    nozzle(phKit, 0.33, 0.7, ...phNozOilIn, "y", -6.5, 5.0, 0);
    phKit.rod(0.38, 0.4, plainCladMat, ...phNozOilOut);
    phKit.rod(0.25, 0.5, plainCladMat, ...phNozLiqIn);
    phGrp.add(phKit.bake());

    phGrp.userData = { id: "node_ph", name: "Siklopentan Evaporatör & Ön Isıtıcı (PH)", type: "ph" };
    plant3DGroup.add(phGrp);
    interactiveObjects.push(phBody);
    phBody.userData = phGrp.userData;

    // D. ORC Türbini & Jeneratör Seti (Turbo-Expander & Generator Skid)
    const turbGrp = new THREE.Group();
    turbGrp.position.set(38, 0, 32);

    // Inlet volute: a scroll that narrows around the wheel. Takes the mouse and carries the label for the whole set
    const scroll = new THREE.BufferGeometry(), sp = [], su = [], si = [], N = 72, R = 18;
    for (let i = 0; i <= N; i++) {
      const t = i / N, a = Math.PI / 2 - t * 2 * Math.PI, tube = 0.72 - 0.42 * t, ring = 1.05 + tube;
      for (let j = 0; j <= R; j++) {
        const b = 2 * Math.PI * j / R, d = ring + tube * Math.cos(b);
        sp.push(tube * Math.sin(b), d * Math.sin(a), d * Math.cos(a));
        su.push(4 * t, j / R);
        if (i < N && j < R) { const q = i * (R + 1) + j; si.push(q, q + R + 1, q + 1, q + 1, q + R + 1, q + R + 2); }
      }
    }
    scroll.setAttribute("position", new THREE.Float32BufferAttribute(sp, 3));
    scroll.setAttribute("uv", new THREE.Float32BufferAttribute(su, 2));
    scroll.setIndex(si);
    scroll.computeVertexNormals();
    const turbCasing = new THREE.Mesh(scroll, new THREE.MeshStandardMaterial({ color: 0x8f9a86, metalness: 0.35, roughness: 0.5, side: THREE.DoubleSide }));
    turbCasing.position.set(-3.5, 4.4, 0);
    turbCasing.castShadow = turbCasing.receiveShadow = true;
    turbGrp.add(turbCasing);

    const tk = partKit(), casingMat = turbCasing.material.clone();
    // Skid frame with cross members
    [-3.95, 3.95].forEach(z => tk.beam([-7.5, 1.7, z], [7.5, 1.7, z], 0.6, 0.4, M.paintDark));
    [-7.2, -4.8, -2.0, 0.6, 5.2, 7.2].forEach(x => tk.beam([x, 1.7, -3.9], [x, 1.7, 3.9], 0.55, 0.35, M.paintDark));
    tk.box(14.6, 0.05, 7.6, M.steel, 0, 2.02, 0);
    [-6, -2, 2, 6].forEach(x => [-4.2, 4.2].forEach(z => tk.rod(0.06, 0.3, M.bolt, x, 1.55, z)));
    // Casing, turned profile along the shaft: bearing end, wheel casing, exhaust hood
    const turbExhaustHood = lathe([[0, 2.0], [0.62, 2.0], [0.7, 2.45], [1.25, 2.6], [1.35, 3.0], [1.35, 4.1], [1.6, 4.35], [1.6, 4.55], [1.75, 4.9], [1.95, 5.3], [1.95, 6.3], [1.8, 6.7], [1.2, 7.0], [0, 7.1]], 48);
    tk.add(turbExhaustHood, casingMat, 0, 4.4, 0, "x");
    [[-4.45, 1.85], [-2.75, 1.5]].forEach(([x, r]) => { tk.rod(r, 0.16, casingMat, x, 4.4, 0, "x"); tk.bolts(r - 0.1, 24, M.bolt, x, 4.4, 0, "x", 0.045, 0.36); });
    [-5.0, -5.6, -6.2].forEach(x => tk.rod(1.98, 0.07, casingMat, x, 4.4, 0, "x")); // stiffening ribs of the hood
    tk.box(2.2, 0.2, 4.2, casingMat, -5.7, 4.4, 0); // horizontal split flange
    [-2.0, 2.0].forEach(z => [-6.6, -6.2, -5.8, -5.4, -5.0].forEach(x => tk.rod(0.06, 0.44, M.bolt, x, 4.4, z)));
    [[-6.1, 0.9], [-3.0, 0.7]].forEach(([x, w]) => { tk.box(w, 0.12, 3.0, M.paintDark, x, 2.12, 0); [-1.2, 1.2].forEach(z => tk.box(w * 0.8, 1.3, 0.14, M.paintDark, x, 2.7, z)); tk.box(0.14, 1.3, 2.4, M.paintDark, x, 2.7, 0); });
    // HP inlet nozzle (world 34.5, 5.6, 32) and LP exhaust nozzle (world 32.5, 6.2, 32)
    const turbInletNoz = [-3.5, 6.75, 0], turbExhaustNoz = [-5.5, 6.45, 0];
    tk.add(new THREE.CylinderGeometry(0.34, 0.55, 0.7, 24), casingMat, ...turbInletNoz);
    tk.flange(0.32, -3.5, 7.1, 0, "y");
    tk.add(new THREE.CylinderGeometry(0.62, 0.95, 0.6, 28), casingMat, ...turbExhaustNoz);
    tk.flange(0.6, -5.5, 6.8, 0, "y");
    // Shaft, bearing pedestals with oil pipes and vibration probes
    tk.rod(0.2, 2.4, M.machined, -1.1, 4.4, 0, "x");
    [-1.95, -0.5].forEach(x => {
      tk.rod(0.55, 0.42, casingMat, x, 4.4, 0, "x");
      tk.box(0.42, 2.2, 1.05, casingMat, x, 3.2, 0);
      tk.box(0.44, 0.1, 1.35, casingMat, x, 4.4, 0);
      tk.rod(0.04, 0.4, M.machined, x, 5.1, 0);
      tk.rod(0.045, 1.4, stainlessMat, x, 3.0, 0.62);
    });
    // Generator: ribbed frame, end shields, feet, top cooler, terminal box, exciter
    tk.rod(1.85, 5.4, motorBlueMat, 2.8, 4.4, 0, "x");
    [0.15, 5.45].forEach(x => { tk.rod(2.05, 0.22, motorBlueMat, x, 4.4, 0, "x"); tk.bolts(1.95, 20, M.bolt, x, 4.4, 0, "x", 0.04, 0.32); });
    tk.add(lathe([[0, 0], [0.7, 0], [1.6, 0.35], [1.95, 0.5]], 40).rotateX(Math.PI), motorBlueMat, 0.55, 4.4, 0, "x");
    for (let i = 0; i < 44; i++) { // cooling ribs along the frame, left out under the cooler
      const a = i * 2 * Math.PI / 44;
      if (Math.sin(a) > 0.62) continue;
      tk.add(new THREE.BoxGeometry(4.7, 0.22, 0.05).translate(0, 1.93, 0).rotateX(Math.PI / 2 - a), motorBlueMat, 2.8, 4.4, 0);
    }
    [-1.55, 1.55].forEach(z => { tk.box(4.8, 0.14, 0.8, motorBlueMat, 2.8, 2.14, z); [0.9, 2.8, 4.7].forEach(x => tk.box(0.14, 1.3, 0.7, motorBlueMat, x, 2.8, z * 0.95)); });
    tk.box(4.4, 1.5, 2.7, motorBlueMat, 2.8, 6.75, 0);
    tk.box(4.55, 0.1, 2.85, M.paintDark, 2.8, 7.54, 0);
    [-1.37, 1.37].forEach(z => { tk.box(3.9, 1.0, 0.02, M.rubber, 2.8, 6.8, z); for (let y = 6.35; y < 7.3; y += 0.13) tk.box(3.9, 0.03, 0.1, motorBlueMat, 2.8, y, z); });
    [1.2, 4.4].forEach(x => tk.add(new THREE.TorusGeometry(0.15, 0.035, 6, 14), M.steel, x, 7.72, 0));
    tk.box(1.7, 1.4, 0.8, M.paintDark, 3.4, 4.6, 2.35);
    [2.65, 4.15].forEach(x => [4.0, 5.2].forEach(y => tk.rod(0.03, 0.06, M.bolt, x, y, 2.77, "z")));
    [2.9, 3.4, 3.9].forEach(x => tk.rod(0.09, 1.9, M.cable, x, 3.0, 2.35));
    tk.rod(0.85, 1.0, casingMat, 6.1, 4.4, 0, "x");
    tk.rod(0.7, 0.2, M.paintDark, 6.7, 4.4, 0, "x");
    // Lube oil unit beside the turbine: tank, twin filter, pump, cooler, supply and drain pipes
    tk.box(2.8, 1.0, 1.2, paintMat, -1.2, 2.56, 3.1);
    tk.box(2.9, 0.06, 1.3, paintMat, -1.2, 3.08, 3.1);
    [-2.2, -1.65].forEach(x => { tk.rod(0.2, 0.75, stainlessMat, x, 3.5, 3.1); tk.rod(0.24, 0.07, stainlessMat, x, 3.9, 3.1); });
    tk.gauge(-1.92, 3.75, 3.35);
    tk.rod(0.2, 0.6, motorBlueMat, -0.75, 3.55, 3.1); tk.rod(0.22, 0.08, M.dark, -0.75, 3.88, 3.1);
    tk.rod(0.24, 1.5, stainlessMat, 1.2, 2.45, 3.4, "x");
    [0.8, 1.6].forEach(x => tk.box(0.12, 0.3, 0.4, M.paintDark, x, 2.2, 3.4));
    [[-1.95, 3.6], [-0.5, 3.4]].forEach(([x, y]) => { tk.rod(0.045, y - 2.3, stainlessMat, x, (y + 2.3) / 2, 1.7); tk.rod(0.045, 1.1, stainlessMat, x, 2.3, 1.15, "z"); tk.rod(0.045, 0.8, stainlessMat, x, y, 2.1, "z"); });
    // Local control panel at the corner of the skid
    tk.box(0.9, 1.9, 0.5, M.white, -6.7, 3.0, 3.3);
    tk.box(0.55, 0.36, 0.04, M.rubber, -6.7, 3.5, 3.56);
    [-0.2, 0, 0.2].forEach((d, i) => tk.rod(0.04, 0.05, [M.red, M.rail, M.motor][i], -6.7 + d, 3.12, 3.57, "z"));
    turbGrp.add(tk.bake());

    // Coupling between turbine and generator: the visible turning part under a wire guard
    turbineRotor = new THREE.Group();
    turbineRotor.position.set(-1.22, 4.4, 0);
    const ck = partKit();
    [-0.24, 0.24].forEach(x => ck.rod(0.62, 0.12, M.machined, x, 0, 0, "x"));
    ck.rod(0.4, 0.36, M.machined, 0, 0, 0, "x");
    ck.bolts(0.5, 8, M.guard, 0, 0, 0, "x", 0.06, 0.66);
    turbineRotor.add(ck.bake());
    turbGrp.add(turbineRotor);
    const guard = new THREE.CylinderGeometry(0.85, 0.85, 0.95, 28, 1, true), guv = guard.attributes.uv;
    for (let i = 0; i < guv.count; i++) guv.setXY(i, guv.getX(i) * 16, guv.getY(i) * 3);
    const guardMesh = new THREE.Mesh(guard, M.wire);
    guardMesh.rotation.z = Math.PI / 2;
    guardMesh.position.set(-1.22, 4.4, 0);
    turbGrp.add(guardMesh);

    turbGrp.userData = { id: "node_turbine", name: "ORC Türbini & Jeneratör (Expander)", type: "turbine" };
    plant3DGroup.add(turbGrp);
    interactiveObjects.push(turbCasing);
    turbCasing.userData = turbGrp.userData;

    // E1. Hava Soğutmalı Kondenser (A-Frame ACC & Gantry Taşıyıcı Konstrüksiyon)
    accGroup = new THREE.Group();
    accGroup.position.set(-8, 0, 32);
    const aFrameGroup = new THREE.Group();

    const gantryMat = M.steel, safetyYellowMat = M.rail;
    const finFace = canvasTexture(64, 64, (p, w, h) => {
      p.fillStyle = "#d5dade";
      p.fillRect(0, 0, w, h);
      p.fillStyle = "#7f888f";
      for (let i = 0; i < w; i += 16) p.fillRect(i, 0, 5, h);
      p.fillStyle = "rgba(60, 68, 74, 0.35)";
      for (let i = 0; i < h; i += 4) p.fillRect(0, i, w, 2);
    }, 26, 8);
    const bundleMat = new THREE.MeshStandardMaterial({ map: finFace, metalness: 0.6, roughness: 0.45 });

    // 6 Vertical Structural Columns on Concrete Pedestals
    [-14, 0, 14].forEach(cx => {
      [-5.8, 5.8].forEach(cz => {
        // Concrete Pedestal under Column Base
        const ped = new THREE.Mesh(new THREE.BoxGeometry(1.5, 0.6, 1.5), M.concrete);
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
      brace1.rotation.x = Math.PI / 2 - 0.36;
      brace1.position.set(cx, 2.8, 0);
      aFrameGroup.add(brace1);
      const brace2 = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.08, 12.5, 8), gantryMat);
      brace2.rotation.x = 0.36 - Math.PI / 2;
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
        braceX1.rotation.z = Math.PI / 2 - 0.29;
        braceX1.position.set(bx, 2.8, cz);
        aFrameGroup.add(braceX1);
        const braceX2 = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.08, 14.5, 8), gantryMat);
        braceX2.rotation.z = 0.29 - Math.PI / 2;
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

    // Vertical Access Ladder with Safety Cage; frame and stiffeners of the sloped bundles
    const aKit = partKit();
    [-1, 1].forEach(e => [-15, -10, -5, 0, 5, 10, 15].forEach(x => strut(aKit, [x, 5.0, e * 6.15], [x, 12.0, e * 0.85], 0.09, M.steel)));
    aFrameGroup.add(aKit.bake());
    // East end, because the condensate line runs down the west end
    const deckLadder = partKit();
    deckLadder.ladder(-16.3, 4.5, 0.1, 6.2);
    const deckLadderGroup = deckLadder.bake();
    deckLadderGroup.rotation.y = Math.PI;
    aFrameGroup.add(deckLadderGroup);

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
    const sPlinth = new THREE.Mesh(new THREE.BoxGeometry(9.0, 0.6, 5.0), M.concrete);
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
    const basin = new THREE.Mesh(new THREE.BoxGeometry(16.0, 1.2, 12.0), M.concrete);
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

    // Centrifugal pump set along x (API 610 end suction): drip-rim base, scroll casing, bearing housing, coupling guard, finned motor.
    // Suction flange looks west, discharge flange looks up at x = -1.0 s
    const pumpSet = (axisY, s, rs, rd, base) => { // base = top of the concrete
      const k = partKit(), X = d => -1.0 * s + d * s;
      [-1, 1].forEach(e => { k.beam([X(-1.05), base + 0.14, e * 0.9 * s], [X(3.95), base + 0.14, e * 0.9 * s], 0.28, 0.16, M.paintDark); k.box(0.12, 0.28, 1.9 * s, M.paintDark, X(e > 0 ? 3.95 : -1.05), base + 0.14, 0); });
      k.box(5.0 * s, 0.04, 1.8 * s, M.paintDark, X(1.45), base + 0.26, 0);
      [-0.8, 0.6, 2.2, 3.7].forEach(d => [-1, 1].forEach(e => k.rod(0.045, 0.3, M.bolt, X(d), base + 0.14, e * 1.03 * s)));
      const floor = base + 0.28;
      // Casing cover, feet at the centre line, seal chamber, bearing housing with oil level bottle
      k.rod(1.0 * s, 0.14 * s, M.paint, X(0.42), axisY, 0, "x");
      k.bolts(0.9 * s, 16, M.bolt, X(0.42), axisY, 0, "x", 0.04 * s, 0.34 * s);
      [-1, 1].forEach(e => { k.box(0.5 * s, axisY - floor, 0.12 * s, M.paint, X(0), (axisY + floor) / 2, e * 0.92 * s); k.box(0.5 * s, 0.1 * s, 0.34 * s, M.paint, X(0), axisY, e * 0.88 * s); });
      k.add(lathe([[0.62 * s, 0], [0.4 * s, 0.25 * s], [0.4 * s, 0.75 * s], [0.46 * s, 0.8 * s], [0.46 * s, 0.95 * s], [0.12 * s, 1.0 * s]], 28).rotateX(Math.PI), M.paint, X(0.5), axisY, 0, "x");
      k.box(0.25 * s, axisY - floor, 0.5 * s, M.paint, X(1.15), (axisY + floor) / 2, 0);
      k.rod(0.07 * s, 0.22 * s, M.white, X(1.05), axisY - 0.1 * s, 0.5 * s);
      [-1, 1].forEach(e => strut(k, [X(0.5), axisY + 0.65 * s, e * 0.2 * s], [X(0.85), axisY + 0.3 * s, e * 0.38 * s], 0.025, stainlessMat)); // seal flush
      k.rod(0.09 * s, 0.7 * s, M.machined, X(1.6), axisY, 0, "x");
      // Coupling guard: half-round sheet over the shaft
      k.add(new THREE.CylinderGeometry(0.36 * s, 0.36 * s, 0.66 * s, 24, 1, false), M.guard, X(1.72), axisY, 0, "x");
      k.box(0.6 * s, axisY - floor, 0.72 * s, M.guard, X(1.72), (axisY + floor) / 2, 0);
      // Motor: finned frame, end shields, fan cowl with grille, terminal box, lifting eye, feet
      k.rod(0.7 * s, 1.5 * s, motorBlueMat, X(2.85), axisY, 0, "x");
      for (let i = 0; i < 40; i++) k.add(new THREE.BoxGeometry(1.36 * s, 0.025 * s, 0.16 * s).translate(0, 0, 0.76 * s).rotateX(i * Math.PI / 20), motorBlueMat, X(2.85), axisY, 0);
      [2.08, 3.6].forEach(d => { k.rod(0.8 * s, 0.09 * s, motorBlueMat, X(d), axisY, 0, "x"); k.bolts(0.72 * s, 8, M.bolt, X(d), axisY, 0, "x", 0.03 * s, 0.14 * s); });
      k.rod(0.82 * s, 0.34 * s, motorBlueMat, X(3.82), axisY, 0, "x");
      k.rod(0.66 * s, 0.02, M.rubber, X(4.0), axisY, 0, "x");
      [0.2, 0.36, 0.52, 0.66].forEach(r => k.add(new THREE.TorusGeometry(r * s, 0.018 * s, 5, 28).rotateY(Math.PI / 2), motorBlueMat, X(4.01), axisY, 0));
      k.box(0.62 * s, 0.4 * s, 0.5 * s, M.paintDark, X(2.7), axisY + 0.98 * s, 0);
      k.rod(0.05 * s, 0.5 * s, M.cable, X(2.7), axisY + 0.95 * s, 0.45 * s, "z");
      k.add(new THREE.TorusGeometry(0.11 * s, 0.03 * s, 6, 14), M.steel, X(3.3), axisY + 0.98 * s, 0);
      [2.35, 3.35].forEach(d => [-1, 1].forEach(e => k.box(0.28 * s, axisY - floor - 0.35 * s, 0.2 * s, motorBlueMat, X(d), (axisY + floor - 0.35 * s) / 2, e * 0.52 * s)));
      // Nozzle necks and pressure gauges
      k.add(new THREE.CylinderGeometry(rs, rs * 1.25, 0.5 * s, 24).rotateZ(Math.PI / 2), M.paint, X(-0.45), axisY, 0);
      k.rod(rd * 1.1, 0.5 * s, M.paint, X(0), axisY + 0.85 * s, 0);
      k.gauge(X(0.42), axisY + 0.95 * s, 0.25 * s);
      return k;
    };
    // Scroll casing, thicker towards the discharge; takes the mouse
    const pumpScroll = (s, mat) => {
      const pts = [];
      for (let i = 0; i <= 48; i++) { const t = i / 48, a = Math.PI / 2 + t * 2 * Math.PI, r = s * (0.7 + 0.24 * t); pts.push(new THREE.Vector2(r * Math.cos(a), r * Math.sin(a))); }
      const geo = new THREE.ExtrudeGeometry(new THREE.Shape(pts), { depth: 0.42 * s, bevelEnabled: true, bevelThickness: 0.14 * s, bevelSize: 0.12 * s, bevelSegments: 4, curveSegments: 1 });
      const mesh = new THREE.Mesh(geo.translate(0, 0, -0.21 * s).rotateY(Math.PI / 2), mat);
      mesh.castShadow = mesh.receiveShadow = true;
      return mesh;
    };

    // F. Kızgın Yağ Sirkülasyon Pompası (P-101 - API 610 End-Suction Centrifugal)
    const pumpGrp = new THREE.Group();
    pumpGrp.position.set(34, 0, -2);

    const pumpVolute = pumpScroll(1, paintMat.clone());
    pumpVolute.position.set(-1.0, 1.8, 0);
    pumpGrp.add(pumpVolute);
    pumpGrp.add(pumpSet(1.8, 1, 0.34, 0.34, 0.42).bake());

    pumpGrp.userData = { id: "node_pump", name: "Kızgın Yağ Sirkülasyon Pompası", type: "pump" };
    plant3DGroup.add(pumpGrp);
    interactiveObjects.push(pumpVolute);
    pumpVolute.userData = pumpGrp.userData;

    // G. Siklopentan Besleme Pompası (CP-Pump - API 610)
    const cpPumpGrp = new THREE.Group();
    cpPumpGrp.position.set(-15.8, 0, 12.14);
    cpPumpGrp.rotation.y = Math.PI / 2; // suction faces south, towards the condenser

    const cpVolute = pumpScroll(0.8, paintMat.clone());
    cpVolute.position.set(-0.8, 1.5, 0);
    cpPumpGrp.add(cpVolute);
    cpPumpGrp.add(pumpSet(1.5, 0.8, 0.24, 0.2, 0.37).bake());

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
    const M = plantMats(), kits = new Map();
    // All parts of one group are drawn as one mesh per material
    const kitOf = parentGrp => {
      const grp = parentGrp || plant3DGroup;
      if (!kits.has(grp)) kits.set(grp, partKit());
      return kits.get(grp);
    };

    // --- PIPING ELEMENT HELPERS ---

    // 1. Düz Boru Parçası (Straight Pipe Spool), jacket sheets about 1 m long
    function addStraightSpool(p1, p2, radius, mat, parentGrp) {
      const v1 = (p1 instanceof THREE.Vector3) ? p1 : new THREE.Vector3(p1[0], p1[1], p1[2]);
      const v2 = (p2 instanceof THREE.Vector3) ? p2 : new THREE.Vector3(p2[0], p2[1], p2[2]);
      const dist = v1.distanceTo(v2);
      if (dist < 0.05) return;
      const geo = new THREE.CylinderGeometry(radius, radius, dist, 24, 1, true), uv = geo.attributes.uv, sheets = Math.max(1, Math.round(dist));
      for (let i = 0; i < uv.count; i++) uv.setY(i, uv.getY(i) * sheets);
      const dir = v2.clone().sub(v1).normalize();
      geo.applyMatrix4(new THREE.Matrix4().makeRotationFromQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir)));
      kitOf(parentGrp).add(geo, mat, (v1.x + v2.x) / 2, (v1.y + v2.y) / 2, (v1.z + v2.z) / 2);
    }

    // 2. Standart 90° Dirsek (90° Butt-Weld Elbow — C1 Tangent-Continuous): a true arc, jacketed in segments
    function addElbow90(center, dirIn, dirOut, bendRadius, pipeRadius, mat, parentGrp) {
      const geo = new THREE.TorusGeometry(bendRadius, pipeRadius, 20, 12, Math.PI / 2), uv = geo.attributes.uv;
      const gores = Math.max(3, Math.round(bendRadius * Math.PI / 2 / 0.32));
      for (let i = 0; i < uv.count; i++) uv.setXY(i, uv.getY(i), uv.getX(i) * gores);
      const X = dirOut.clone().negate(), Y = dirIn.clone();
      const at = center.clone().addScaledVector(dirIn, -bendRadius).addScaledVector(dirOut, bendRadius);
      geo.applyMatrix4(new THREE.Matrix4().makeBasis(X, Y, X.clone().cross(Y)));
      kitOf(parentGrp).add(geo, mat, at.x, at.y, at.z);
    }

    // 3. Flanş Çifti (Flange Pair)
    function addFlangePair(position, axisDir, pipeRadius, parentGrp) {
      const p = (position instanceof THREE.Vector3) ? position : new THREE.Vector3(...position);
      kitOf(parentGrp).flange(pipeRadius, p.x, p.y, p.z, Math.abs(axisDir.x) > 0.9 ? "x" : Math.abs(axisDir.z) > 0.9 ? "z" : "y");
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

      const cornerRadii = new Array(pts.length).fill(0);
      for (let k = 1; k < pts.length - 1; k++) {
        cornerRadii[k] = bendRadius3D(pipeRadius, pts[k].distanceTo(pts[k - 1]), pts[k + 1].distanceTo(pts[k]));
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
    // One length per boiler place; the west end caps move to the last boiler in use
    whruXCoords.forEach((x, i) => {
      const x1 = i < 4 ? whruXCoords[i + 1] - 7.9 : 14;
      addStraightSpool([x - 7.9, 11.2, -12], [x1, 11.2, -12], 0.50, pipeMat('oil_sup'), places3D[i]);
      addStraightSpool([x - 7.9, 4.2, -24], [x1, 4.2, -24], 0.50, pipeMat('oil_mixed'), places3D[i]);
    });
    headerEnds3D = new THREE.Group();
    plant3DGroup.add(headerEnds3D);
    [[11.2, -12], [4.2, -24]].forEach(([y, z]) => {
      addFlangePair([-7.9, y, z], new THREE.Vector3(-1, 0, 0), 0.50, headerEnds3D);
      addFlangePair([14, y, z], new THREE.Vector3(1, 0, 0), 0.50);
    });

    // B. Kazan Bağlantı Branşmanları (WHRU Boilers 1..5 Risers & Drops), each with its isolation valve
    whruXCoords.forEach((x, idx) => {
      const riserGroup = new THREE.Group();

      // Kazan Çıkışından Üst Sıcak Manifolda Ortogonal Hat (Hot Outlet)
      const hotDropWaypoints = [
        new THREE.Vector3(x + 4.5, 10.0, -18),  // Boiler outlet nozzle
        new THREE.Vector3(x + 5.0, 10.0, -18),
        new THREE.Vector3(x + 5.0, 11.2, -18),  // Up to rack level
        new THREE.Vector3(x + 5.0, 11.2, -12.5) // Tie-in tee on the Hot Collection Header
      ];
      buildOrthogonalRun(hotDropWaypoints, 0.24, pipeMat('oil_sup'), riserGroup);

      // Alt Manifolddan Kazan Girişine Ortogonal Besleme Hattı (Cold Riser)
      const coldRiserWaypoints = [
        new THREE.Vector3(x + 5.0, 4.2, -23.5), // Tie-in tee on Cold Distribution Header
        new THREE.Vector3(x + 5.0, 4.2, -18),   // Horizontal spool along Z to boiler
        new THREE.Vector3(x + 5.0, 2.5, -18),   // Vertical drop to the inlet nozzle
        new THREE.Vector3(x + 4.5, 2.5, -18)
      ];
      buildOrthogonalRun(coldRiserWaypoints, 0.24, pipeMat('oil_mixed'), riserGroup);
      const rk = kitOf(riserGroup);
      rk.valve("control", 0.24, x + 5.0, 11.2, -15.2, "z", [0, 1, 0]);
      rk.valve("control", 0.24, x + 5.0, 4.2, -20.6, "z", [0, 1, 0]);
      rk.gauge(x + 5.0, 4.4, -22.4);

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
      new THREE.Vector3(24.5, 6.65, -18.0)   // Coaxial vertical drop into SH top nozzle (shNozIn)
    ];
    buildOrthogonalRun(hotToShWaypoints, 0.34, pipeMat('oil_sh_in'));

    // 3-Yollu By-pass Vana Gövdesi (V-101): the body takes the mouse; three flanged ports and a diaphragm drive
    const valveBody = new THREE.Mesh(new THREE.SphereGeometry(0.62, 28, 20), M.motor.clone());
    valveBody.position.set(16.5, 9.5, -12.0);
    valveBody.castShadow = true;
    valveBody.userData = { id: "node_valve", name: "Oransal 3-Yollu By-Pass Vanası (V-101)", type: "valve" };
    plant3DGroup.add(valveBody);
    interactiveObjects.push(valveBody);
    const vk = kitOf();
    [-1, 1].forEach(e => { vk.rod(0.42, 0.7, M.motor, 16.5, 9.5 + e * 0.45, -12); vk.flange(0.34, 16.5, 9.5 + e * 0.88, -12, "y"); });
    vk.rod(0.38, 0.7, M.motor, 16.5, 9.5, -11.55, "z");
    vk.flange(0.28, 16.5, 9.5, -11.1, "z");
    vk.rod(0.34, 0.9, M.motor, 17.1, 9.5, -12, "x");
    [-0.24, 0.24].forEach(d => vk.box(0.7, 0.08, 0.1, M.motor, 17.8, 9.5 + d, -12));
    vk.rod(0.045, 0.8, M.machined, 17.8, 9.5, -12, "x");
    vk.add(new THREE.LatheGeometry([[0, 0], [0.35, 0.02], [0.62, 0.18], [0.62, 0.25], [0.35, 0.46], [0, 0.5]].map(q => new THREE.Vector2(...q)), 28).rotateZ(-Math.PI / 2), M.red, 18.1, 9.5, -12);
    vk.box(0.34, 0.24, 0.3, M.white, 17.8, 9.95, -12);

    // 3-Yollu By-pass Hattı (V-101 3. Port -> Kızgın Yağ Pompası P-101 Emiş / Upstream Hattı)
    const v101BypassWaypoints = [
      new THREE.Vector3(16.5, 9.5, -11.0),   // V-101 3rd port (south bypass port)
      new THREE.Vector3(16.5, 9.5, -2.0),    // Run south along +Z to P-101 suction plane (z = -2.0)
      new THREE.Vector3(16.5, 1.8, -2.0),    // Vertical drop to P-101 suction centerline elevation (y = 1.8)
      new THREE.Vector3(28.0, 1.8, -2.0)     // Tie into P-101 suction return line UPSTREAM of P-101
    ];
    buildOrthogonalRun(v101BypassWaypoints, 0.28, pipeMat('bypass'));

    // D. Kızgın Yağ: Superheater (SH) Çıkışı -> Evaporatör (PH) Girişi (Seri Bağlantı)
    // Güney (z = -13.5) koridorundan giderek kuzeydeki (z = -21.5) Siklopentan buhar köprüsünden ayrışır
    const shToPhWaypoints = [
      new THREE.Vector3(28.0, 1.5, -18.0),   // SH bottom shell outlet nozzle flange (shNozOut)
      new THREE.Vector3(28.0, 0.45, -18.0),  // Coaxial vertical drop to sleeper level
      new THREE.Vector3(28.0, 0.45, -13.5),  // Offset south along Z to sleeper corridor (clears PH saddles)
      new THREE.Vector3(36.0, 0.45, -13.5),  // Run east along sleeper corridor
      new THREE.Vector3(36.0, 6.3, -13.5),   // Vertical riser on the south side
      new THREE.Vector3(38.5, 6.3, -13.5),   // East to the channel, above its own return line
      new THREE.Vector3(38.5, 6.3, -18.0),   // Turn north to PH centerline
      new THREE.Vector3(38.5, 5.1, -18.0)    // Coaxial vertical drop into the channel top nozzle (phNozOilIn)
    ];
    buildOrthogonalRun(shToPhWaypoints, 0.33, pipeMat('oil_mid'));

    // E. Kızgın Yağ: Evaporatör (PH) Çıkışı -> Sirkülasyon Pompası (P-101 Emiş / Upstream)
    const phToPumpWaypoints = [
      new THREE.Vector3(38.5, 1.5, -18.0),   // PH channel bottom outlet nozzle (phNozOilOut)
      new THREE.Vector3(38.5, 0.45, -18.0),  // Coaxial vertical drop to sleeper level
      new THREE.Vector3(38.5, 0.45, -6.5),   // Run south along Z on sleeper (clears P-101 plinth)
      new THREE.Vector3(28.0, 0.45, -6.5),   // Run west past P-101 pump to suction mixer alignment
      new THREE.Vector3(28.0, 1.8, -6.5),    // Vertical rise to P-101 suction centerline (y = 1.8)
      new THREE.Vector3(28.0, 1.8, -2.0),    // Turn south to P-101 suction axis (Mixer Tee with V-101 bypass!)
      new THREE.Vector3(31.8, 1.8, -2.0)     // Coaxial axial entry into P-101 suction nozzle (pumpSuctionNoz)
    ];
    buildOrthogonalRun(phToPumpWaypoints, 0.34, pipeMat('oil_ret'));

    // F. Kızgın Yağ: Pompa Basma (Discharge / Downstream) -> Alt Dağıtım Manifoldu (Cold Header)
    const pumpToManifoldWaypoints = [
      new THREE.Vector3(33.0, 3.0, -2.0),    // P-101 top discharge nozzle (pumpDischargeNoz)
      new THREE.Vector3(33.0, 6.0, -2.0),    // Coaxial vertical riser, above the vapour line into the SH
      new THREE.Vector3(33.0, 6.0, -24.0),   // Cross north along Z to Cold Manifold alignment
      new THREE.Vector3(33.0, 4.2, -24.0),   // Down to the manifold level
      new THREE.Vector3(14.0, 4.2, -24.0)    // Coaxial entry into Cold Distribution Header
    ];
    buildOrthogonalRun(pumpToManifoldWaypoints, 0.34, pipeMat('oil_mixed'));

    // G. Kondenser ve Soğutma Moduna Göre Ayrışan Borulama Grupları
    accPipingGroup = new THREE.Group();
    waterPipingGroup = new THREE.Group();

    // G1. ACC: İki Alt Kondensat Kolektörünü (z=37.8 ve z=26.2) Birleştiren Batı Manifoldu -> P-102 Emiş
    // ACC kolonları (x=-22, -8, +6) ve çapraz rüzgar gergileri ile hiçbir çakışma olmadan batı ucundan (x=-24.6) iner
    addFlangePair([-24.6, 5.3, 26.2], new THREE.Vector3(0, 0, 1), 0.24, accPipingGroup);
    const condToPumpWaypoints = [
      new THREE.Vector3(-24.6, 5.3, 37.8),   // ACC rear bottom condensate header west nozzle (z = 32 + 5.8)
      new THREE.Vector3(-24.6, 5.3, 24.0),   // Collects front header at z = 26.2 and exits north of ACC deck
      new THREE.Vector3(-24.6, 1.5, 24.0),   // Vertical downcomer in open air to sleeper elevation (y = 1.5)
      new THREE.Vector3(-15.8, 1.5, 24.0),   // East sleeper run north of ACC pedestals to P-102 suction axis
      new THREE.Vector3(-15.8, 1.5, 13.5)    // Coaxial north entry into P-102 suction nozzle (cpSuctionNoz)
    ];
    buildOrthogonalRun(condToPumpWaypoints, 0.24, pipeMat('cp_cond'), accPipingGroup);
    const ak = kitOf(accPipingGroup);
    [36, 28].forEach(z => ak.post(-24.6, 5.3, z, 0.24, "z"));
    ak.post(-21, 1.5, 24, 0.24, "x");

    // G2. Su Soğutmalı: Yüzey Kondenseri Hotwell -> Besleme Pompası (P-102) [Kule Etrafından Bypass]
    const waterCondToPumpWaypoints = [
      new THREE.Vector3(14.0, 1.5, 31.2),    // Surface condenser C-101 hotwell side nozzle (hotwellNoz)
      new THREE.Vector3(14.0, 1.5, 24.0),    // Coaxial north run clearing Cooling Tower CT-101 basin (z=26..38)
      new THREE.Vector3(-15.8, 1.5, 24.0),   // West sleeper run north of Cooling Tower
      new THREE.Vector3(-15.8, 1.5, 13.5)    // Coaxial north run into P-102 suction nozzle (cpSuctionNoz)
    ];
    buildOrthogonalRun(waterCondToPumpWaypoints, 0.24, pipeMat('cp_cond'), waterPipingGroup);
    const wk = kitOf(waterPipingGroup);
    [8, 1, -6, -12].forEach(x => wk.post(x, 1.5, 24, 0.24, "x"));

    // H. Siklopentan ORC Hattı 2: Besleme Pompası (P-102) -> Evaporatör/Ön Isıtıcı (PH)
    const pumpToPhWaypoints = [
      new THREE.Vector3(-15.8, 2.45, 12.94), // P-102 top discharge nozzle (cpDischargeNoz)
      new THREE.Vector3(-15.8, 6.0, 12.94),  // Coaxial vertical riser to liquid line elevation
      new THREE.Vector3(-15.8, 6.0, 11.8),   // Over to the line of supports
      new THREE.Vector3(48.0, 6.0, 11.8),    // East transfer run across plant
      new THREE.Vector3(48.0, 6.0, -9.0),    // North run, 5.8 m clear over the road
      new THREE.Vector3(48.0, 0.45, -9.0),   // Down to sleeper level
      new THREE.Vector3(48.0, 0.45, -18.0),  // North under the service platform
      new THREE.Vector3(48.0, 1.5, -18.0)    // Coaxial rise into the PH shell bottom nozzle (phNozLiqIn)
    ];
    buildOrthogonalRun(pumpToPhWaypoints, 0.20, pipeMat('cp_liq'));

    // I. Siklopentan ORC Hattı 3: Evaporatör (PH) -> Superheater (SH) [Doymuş Buhar Girişi]
    // Kuzey (z = -21.5) koridorundan giderek Kızgın Yağ ara bağlantı hattından (z = -13.5) tamamen ayrışır
    const phToShVaporWaypoints = [
      new THREE.Vector3(45.0, 8.1, -18.0),   // PH top vapor dome flange (phDomeFlange)
      new THREE.Vector3(45.0, 9.8, -18.0),   // Coaxial vertical riser above PH dome
      new THREE.Vector3(45.0, 9.8, -21.5),   // Offset north to dedicated vapor corridor (z = -21.5)
      new THREE.Vector3(34.8, 9.8, -21.5),   // West overhead bridge behind PH and SH
      new THREE.Vector3(34.8, 3.6, -21.5),   // Vertical drop to SH centerline elevation (y = 3.6)
      new THREE.Vector3(34.8, 3.6, -18.0),   // Turn south to SH East Channel Head axis
      new THREE.Vector3(32.45, 3.6, -18.0)   // Coaxial west entry into SH East Channel nozzle (shVapIn)
    ];
    buildOrthogonalRun(phToShVaporWaypoints, 0.32, pipeMat('cp_vap'));

    // J. Siklopentan ORC Hattı 4: Superheater (SH) -> Türbin HP Girişi (GENLEŞME LUPU / U-TURN İLE)
    // Kuzeyden (z = 26.0 -> 32.0, y = 8.4) türbin HP salyangozuna yaklaşarak z = 32.0'deki egzoz hattından tamamen ayrışır
    const shToTurbWaypoints = [
      new THREE.Vector3(20.5, 6.65, -18.0),  // SH West Channel Head top vapor nozzle (shVapOut)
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
      new THREE.Vector3(34.5, 8.4, 26.0),    // Drop to turbine inlet approach elevation (y = 8.4)
      new THREE.Vector3(34.5, 8.4, 32.0),    // Run south through Trip & Throttle Valve (z = 29.0) to HP nozzle axis
      new THREE.Vector3(34.5, 7.2, 32.0)     // Coaxial vertical drop into Turbine HP Inlet Nozzle (turbInletNoz)
    ];
    buildOrthogonalRun(shToTurbWaypoints, 0.30, pipeMat('cp_sup'));

    // Türbin Acil Stop / Trip & Throttle Vanası, isolation valves and gauges on the straight runs
    const pk = kitOf();
    pk.valve("control", 0.30, 34.5, 8.4, 28.7, "z", [0, 1, 0]);
    pk.valve("control", 0.30, 20.5, 9.4, -18, "y", [0, 0, 1]);
    pk.valve("gate", 0.28, 22.6, 1.8, -2, "x", [0, 1, 0]);
    pk.valve("control", 0.34, 33, 4.05, -2, "y", [0, 0, 1]);
    pk.valve("gate", 0.34, 30, 1.8, -2, "x", [0, 1, 0]);
    pk.valve("control", 0.20, 48, 0.45, -13.2, "z", [0, 1, 0]);
    pk.valve("control", 0.20, -15.8, 3.7, 12.94, "y", [1, 0, 0]);
    pk.valve("gate", 0.24, -15.8, 1.5, 16.6, "z", [0, 1, 0]);
    pk.gauge(-15.8, 1.72, 15.2);
    addStraightSpool([27.4, 1.8, -2], [29.1, 1.8, -2], 0.34, pipeMat('oil_ret')); // body of the mixing tee
    pk.gauge(31.2, 2.1, -2);
    pk.gauge(34.5, 8.7, 30.6);
    [21].forEach(z => pk.sleeper(-15.8, 1.5, z, 0.24, "z"));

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
      new THREE.Vector3(10.0, 7.55, 24.3)    // Drop to the vapour manifold
    ];
    // Metal bellows on the riser takes the thermal movement off the turbine flange
    const bellows = (kit, x, y, z) => {
      [-0.32, -0.16, 0, 0.16, 0.32].forEach(d => kit.add(new THREE.TorusGeometry(0.62, 0.075, 8, 32).rotateX(Math.PI / 2), M.stainless, x, y + d, z));
      [-0.5, 0.5].forEach(d => kit.rod(0.82, 0.07, M.stainless, x, y + d, z));
      for (let i = 0; i < 4; i++) kit.rod(0.03, 1.2, M.bolt, x + 0.76 * Math.cos(i * Math.PI / 2 + 0.78), y, z + 0.76 * Math.sin(i * Math.PI / 2 + 0.78));
    };
    const flatCondWaypoints = [
      new THREE.Vector3(2.5, 6.4, 38.3),     // East end of the condensate manifold of the flat cooler
      new THREE.Vector3(-24.6, 6.4, 38.3),   // West, past the last bay
      new THREE.Vector3(-24.6, 5.3, 38.3),   // Down to the collecting line
      new THREE.Vector3(-24.6, 5.3, 37.8)
    ];
    [[turbToAccWaypoints, "aframe", 12, [12.5, 20.5, 27.5]], [turbToFlatAccWaypoints, "flat", 9, [14, 21, 27.5]]].forEach(([waypoints, look, y, posts]) => {
      const duct = new THREE.Group();
      duct.position.copy(accGroup.position).negate(); // waypoints are in plant coordinates
      accLooks3D[look].add(duct);
      buildOrthogonalRun(waypoints, 0.60, pipeMat('cp_exh'), duct);
      if (look === "flat") buildOrthogonalRun(flatCondWaypoints, 0.26, pipeMat('cp_cond'), duct);
      posts.forEach(x => kitOf(duct).post(x, y, 32, 0.60, "x"));
      bellows(kitOf(duct), 32.5, 7.55, 32);
    });

    // K2. Su Soğutmalı: Türbin LP Egzoz Difüzörü (x=32.5) -> Yüzey Kondenseri C-101 Buhar Giriş Kubbesi (x=14.0)
    const turbToWaterCondWaypoints = [
      new THREE.Vector3(32.5, 6.2, 32.0),    // Turbine LP exhaust diffuser top nozzle (turbExhaustNoz)
      new THREE.Vector3(32.5, 9.0, 32.0),    // Coaxial vertical riser to overhead exhaust bridge
      new THREE.Vector3(14.0, 9.0, 32.0),    // West overhead run to Surface Condenser C-101 dome axis
      new THREE.Vector3(14.0, 4.4, 32.0)     // Coaxial vertical drop into C-101 top steam dome (sDomeFlange)
    ];
    buildOrthogonalRun(turbToWaterCondWaypoints, 0.60, pipeMat('cp_exh'), waterPipingGroup);
    [20.5, 27.5].forEach(x => wk.post(x, 9, 32, 0.60, "x"));
    bellows(wk, 32.5, 7.55, 32);

    // Soğutma suyu: kule havuzundaki dikey pompa -> C-101 -> kule dağıtım kolektörü
    const cwSupplyPipe = [
      new THREE.Vector3(-6.0, 1.9, 32.8),    // Discharge head of the vertical pump
      new THREE.Vector3(10.1, 1.9, 32.8)     // C-101 lower channel nozzle (cwInNoz)
    ];
    const cwReturnPipe = [
      new THREE.Vector3(10.1, 2.9, 31.2),    // C-101 upper channel nozzle (cwOutNoz)
      new THREE.Vector3(8.0, 2.9, 31.2),
      new THREE.Vector3(8.0, 7.0, 31.2),
      new THREE.Vector3(-8.8, 7.0, 31.2)     // Tower distribution header
    ];
    buildOrthogonalRun(cwSupplyPipe, 0.35, pipeMat('coolant'), waterPipingGroup);
    buildOrthogonalRun(cwReturnPipe, 0.35, pipeMat('coolant_out'), waterPipingGroup);
    [-1.5, 5].forEach(x => wk.post(x, 1.9, 32.8, 0.35, "x"));
    [-4.5, 2.5].forEach(x => wk.post(x, 7, 31.2, 0.35, "x"));
    // Vertical wet-pit pump on the sump beside the basin
    wk.box(2.4, 1.2, 2.6, M.concrete, -6.9, 0.6, 32.8);
    wk.rod(0.85, 0.1, M.paint, -6.9, 1.25, 32.8);
    wk.bolts(0.75, 12, M.bolt, -6.9, 1.3, 32.8, "y", 0.04, 0.2);
    wk.rod(0.5, 1.3, M.paint, -6.9, 1.9, 32.8);
    wk.rod(0.38, 0.7, M.paint, -6.4, 1.9, 32.8, "x");
    wk.rod(0.62, 0.1, M.paint, -6.9, 2.58, 32.8);
    wk.rod(0.55, 1.5, M.motor, -6.9, 3.4, 32.8);
    for (let i = 0; i < 28; i++) wk.add(new THREE.BoxGeometry(0.12, 1.3, 0.025).translate(0.6, 0, 0).rotateY(i * Math.PI / 14), M.motor, -6.9, 3.4, 32.8);
    wk.rod(0.64, 0.25, M.motor, -6.9, 4.25, 32.8);
    wk.box(0.4, 0.45, 0.35, M.paintDark, -6.9, 3.4, 33.5);

    kits.forEach((kit, grp) => grp.add(kit.bake()));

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
      { fluid: "oil", flow: "oil_total", color: red, path: [["west", 11.2, -12, 0.5], [14, 11.2, -12, 0.34], [16.5, 11.2, -12], [16.5, 9.5, -12]] },
      { fluid: "oil", flow: "oil_active", color: red, path: [
        [16.5, 9.5, -12, 0.34], [16.5, 7.8, -12], [16.5, 7.8, -21], [24.5, 7.8, -21], [24.5, 7.8, -18],
        [24.5, 6.65, -18, 0], [28, 1.5, -18, 0.33], [28, 0.45, -18], [28, 0.45, -13.5], [36, 0.45, -13.5], [36, 6.3, -13.5], [38.5, 6.3, -13.5], [38.5, 6.3, -18], [38.5, 5.1, -18]] },
      { fluid: "oil", flow: "oil_active", color: yellow, path: [
        [38.5, 1.5, -18, 0.34], [38.5, 0.45, -18], [38.5, 0.45, -6.5], [28, 0.45, -6.5], [28, 1.8, -6.5], [28, 1.8, -2]] },
      { fluid: "oil", flow: "oil_total", color: yellow, path: [
        [28, 1.8, -2, 0.34], [31.8, 1.8, -2, 0],
        [33, 3, -2, 0.34], [33, 6, -2], [33, 6, -24], [33, 4.2, -24], [14, 4.2, -24, 0.5], ["west", 4.2, -24]] },
      { fluid: "oil", flow: "bypass", color: 0xf59e0b, path: [[16.5, 9.5, -11, 0.28], [16.5, 9.5, -2], [16.5, 1.8, -2], [28, 1.8, -2]] },
      // Buhar
      { fluid: "vapour", flow: "cp", color: 0x9333ea, path: [
        [45, 8.1, -18, 0.32], [45, 9.8, -18], [45, 9.8, -21.5], [34.8, 9.8, -21.5], [34.8, 3.6, -21.5], [34.8, 3.6, -18], [32.45, 3.6, -18]] },
      { fluid: "vapour", flow: "cp", color: violet, path: [
        [20.5, 6.65, -18, 0.3], [20.5, 11.8, -18], [20.5, 11.8, -6], [26, 11.8, -6], [26, 11.8, 2], [29.5, 11.8, 2], [29.5, 11.8, 6], [26, 11.8, 6],
        [26, 11.8, 26], [34.5, 11.8, 26], [34.5, 8.4, 26], [34.5, 8.4, 32], [34.5, 7.2, 32]] },
      { fluid: "vapour", flow: "cp", color: violet, mode: "air", look: "flat", path: [
        [32.5, 6.2, 32, 0.6], [32.5, 9, 32], [10, 9, 32], [10, 9, 24.3], [10, 6.7, 24.3, 0.7], [-18, 6.7, 24.3]] },
      { fluid: "vapour", flow: "cp", color: violet, mode: "air", look: "aframe", path: [[32.5, 6.2, 32, 0.6], [32.5, 12, 32], [7, 12, 32, 0.85], [-22, 12, 32]] },
      { fluid: "vapour", flow: "cp", color: violet, mode: "water", path: [[32.5, 6.2, 32, 0.6], [32.5, 9, 32], [14, 9, 32], [14, 4.4, 32]] },
      // Sıvı
      { fluid: "liquid", flow: "cp", color: cyan, mode: "air", look: "flat", path: [
        [2, 6.4, 38.3, 0.26], [-24.6, 6.4, 38.3], [-24.6, 5.3, 38.3], [-24.6, 5.3, 37.8, 0.24], [-24.6, 5.3, 24], [-24.6, 1.5, 24], [-15.8, 1.5, 24], [-15.8, 1.5, 13.5]] },
      { fluid: "liquid", flow: "cp", color: cyan, mode: "air", look: "aframe", path: [
        [-24.6, 5.3, 37.8, 0.24], [-24.6, 5.3, 24], [-24.6, 1.5, 24], [-15.8, 1.5, 24], [-15.8, 1.5, 13.5]] },
      { fluid: "liquid", flow: "cp", color: cyan, mode: "water", path: [[14, 1.5, 31.2, 0.24], [14, 1.5, 24], [-15.8, 1.5, 24], [-15.8, 1.5, 13.5]] },
      { fluid: "liquid", flow: "cp", color: cyan, path: [[-15.8, 2.45, 12.94, 0.2], [-15.8, 6, 12.94], [-15.8, 6, 11.8], [48, 6, 11.8], [48, 6, -9], [48, 0.45, -9], [48, 0.45, -18], [48, 1.5, -18]] },
      // Soğutma suyu: kuleden kondensere ve geri
      { fluid: "coolant", flow: "coolant_water", color: 0x7dd3fc, mode: "water", path: [[-6, 1.9, 32.8, 0.35], [10.1, 1.9, 32.8]] },
      { fluid: "coolant", flow: "coolant_water", color: 0x7dd3fc, mode: "water", path: [[10.1, 2.9, 31.2, 0.35], [8, 2.9, 31.2], [8, 7, 31.2], [-8.8, 7, 31.2]] }
    ].forEach(cfg => {
      const mesh = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.86, 1, 0.75, 20), new THREE.MeshBasicMaterial({ color: cfg.color, toneMapped: false }), 60);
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
    // Corners become short chords of the elbow, so the rings stay on the pipe
    const pts = [];
    st.path.forEach((p, i) => {
      if (p.length > 3) radius = p[3];
      const c = at(p), prev = st.path[i - 1], next = st.path[i + 1];
      const a = prev && at(prev).sub(c), b = next && at(next).sub(c);
      if (!a || !b || !radius || Math.abs(a.clone().normalize().dot(b.clone().normalize())) > 0.01) return pts.push([c, radius]);
      const bend = bendRadius3D(radius, a.length(), b.length()), A = a.normalize(), B = b.normalize();
      for (let k = 0; k <= 6; k++) {
        const t = k / 6 * Math.PI / 2;
        pts.push([c.clone().addScaledVector(A, bend * (1 - Math.sin(t))).addScaledVector(B, bend * (1 - Math.cos(t))), radius]);
      }
    });
    pts.slice(0, -1).forEach(([from, r], i) => {
      radius = r;
      const dir = pts[i + 1][0].clone().sub(from), len = dir.length();
      if (len < 1e-4) return;
      dir.normalize();
      const wide = radius && radius * 1.16 + 0.04;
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
      if (line === "bypass" && !(valve.m_bypass_kg_s > 0.01)) mat.color.setHex(0xc9ced2);
      else mat.color.setHex(T.cold).lerp(new THREE.Color(T.hot), x).lerp(new THREE.Color(0xc9ced2), 0.22);
      mat.color.convertSRGBToLinear();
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
    light: { sky: 0xcfdfec, amb: 0.05, hemi: 0.22, sun: 1.15, fill: [0.10, 0.06], env: 0.75, cloud: "255, 255, 255", glow: 1,
             skyBands: [[0, "#3f78b8"], [0.3, "#6fa3d6"], [0.44, "#a9cbe8"], [0.5, "#cfdfec"], [0.515, "#b9bdb2"], [1, "#8c8c84"]],
             css: "linear-gradient(180deg, #dbeafe 0%, #eff6ff 55%, #e2e8f0 100%)", label: "🌙 Koyu Tema" },
    dark:  { sky: 0x0b1220, amb: 0.14, hemi: 0.20, sun: 0.62, fill: [0.16, 0.10], env: 1.3, cloud: "70, 88, 120", glow: 0.25,
             skyBands: [[0, "#060a14"], [0.35, "#0e1a30"], [0.5, "#1b2a44"], [0.515, "#11161d"], [1, "#0a0d12"]],
             css: "linear-gradient(180deg, #020617 0%, #0b1220 55%, #111827 100%)", label: "☀️ Açık Tema" },
  };
  // Sky with clouds: seen behind the plant and mirrored by the metal surfaces
  let skies3D = {};
  function skyOf(mode) {
    if (skies3D[mode]) return skies3D[mode];
    const t = THEMES_3D[mode];
    const map = canvasTexture(2048, 1024, (p, w, h) => {
      const g = p.createLinearGradient(0, 0, 0, h);
      t.skyBands.forEach(([at, color]) => g.addColorStop(at, color));
      p.fillStyle = g;
      p.fillRect(0, 0, w, h);
      const blob = (x, y, r, color, a) => [-w, 0, w].forEach(dx => { // repeated over the edge, so the sky closes without a seam
        p.save();
        p.translate(x + dx, y);
        p.scale(1, 0.32);
        const q = p.createRadialGradient(0, 0, 0, 0, 0, r);
        q.addColorStop(0, `rgba(${color}, ${a})`);
        q.addColorStop(1, `rgba(${color}, 0)`);
        p.fillStyle = q;
        p.fillRect(-r, -r, 2 * r, 2 * r);
        p.restore();
      });
      for (let i = 0; i < 34; i++) {
        const cx = Math.random() * w, cy = h * (0.18 + 0.27 * Math.random()), size = 40 + 130 * (0.47 * h - cy) / (0.3 * h);
        for (let k = 0; k < 16; k++) blob(cx + (Math.random() - 0.5) * size * 3.2, cy + (Math.random() - 0.5) * size * 0.45, size * (0.35 + 0.6 * Math.random()), t.cloud, 0.08 + 0.2 * Math.random());
      }
      // Sun glow in the direction of the sun light
      const sx = (Math.atan2(50, 55) / (2 * Math.PI) + 0.5) * w, sy = (0.5 - Math.asin(85 / 113) / Math.PI) * h, s = p.createRadialGradient(sx, sy, 0, sx, sy, 190);
      s.addColorStop(0, `rgba(255, 250, 232, ${t.glow})`);
      s.addColorStop(0.1, `rgba(255, 246, 220, ${0.6 * t.glow})`);
      s.addColorStop(1, "rgba(255, 244, 214, 0)");
      p.fillStyle = s;
      p.fillRect(sx - 190, sy - 190, 380, 380);
    });
    map.mapping = THREE.EquirectangularReflectionMapping;
    map.encoding = THREE.sRGBEncoding;
    const pmrem = new THREE.PMREMGenerator(renderer3D);
    skies3D[mode] = { map, light: pmrem.fromEquirectangular(map).texture };
    pmrem.dispose();
    return skies3D[mode];
  }

  // The renderer works in linear light; colours in this file are written as they look on screen
  function toLinearColors(root) {
    const done = new Set();
    root.traverse(o => {
      [].concat(o.material || []).forEach(m => {
        if (done.has(m)) return;
        done.add(m);
        if (m.color) m.color.convertSRGBToLinear();
        if (m.map) m.map.encoding = THREE.sRGBEncoding;
      });
    });
  }

  window.set3DTheme = function(mode) {
    const t = THEMES_3D[mode] || THEMES_3D.light;
    window.current3DTheme = THEMES_3D[mode] ? mode : "light";
    const box = document.getElementById("container_3d");
    if (box) box.style.background = t.css;
    const btn = document.getElementById("btn_3d_theme");
    if (btn) btn.textContent = t.label;
    if (!scene3D) return;
    const sky = skyOf(window.current3DTheme);
    scene3D.background = sky.map;
    scene3D.environment = sky.light;
    scene3D.traverse(o => [].concat(o.material || []).forEach(m => { if ("envMapIntensity" in m) m.envMapIntensity = t.env; }));
    if (scene3D.fog) scene3D.fog.color.setHex(t.sky).convertSRGBToLinear();
    themeGrounds.forEach(([mat, light, dark]) => mat.color.setHex(window.current3DTheme === "dark" ? dark : light).convertSRGBToLinear());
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
