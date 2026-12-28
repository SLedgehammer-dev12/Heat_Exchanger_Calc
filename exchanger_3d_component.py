"""Interactive 3D model of the designed heat exchanger (Three.js / WebGL).

The scene is built from the calculation inputs:
- Shell & tube / double pipe: tube layout shared with the 2D tubesheet view, segmental
  baffles at the real count and cut, pass partitions, nozzles placed by pass count
- Finned tube: crossflow tube bank with header boxes and annular fins
- Cutaway / X-ray / solid modes, exploded view, dimensions, animated flow, click to inspect
- Falls back to the 2D tubesheet drawing when WebGL or the CDN is unavailable
"""

from __future__ import annotations

import json
import math
from typing import Any

from tubesheet_component import PASS_COLORS, generate_tubesheet_svg, tube_layout


def _bank_layout(n_tubes: int, pitch: float, angle: str) -> list[tuple[float, float, int]]:
    """Rectangular tube bank; row count follows the engine's sqrt(N) assumption."""
    rows = max(1, int(math.sqrt(n_tubes)))
    cols = math.ceil(n_tubes / rows)
    staggered = angle != "90"
    row_pitch = pitch * (math.sqrt(3.0) / 2.0 if staggered else 1.0)
    tubes = []
    for k in range(n_tubes):
        row, col = divmod(k, cols)
        shift = (0.25 if row % 2 else -0.25) if staggered else 0.0
        tubes.append(((col - (cols - 1) / 2.0 + shift) * pitch, (row - (rows - 1) / 2.0) * row_pitch, 1))
    return tubes


def get_exchanger_3d_html(geom_data: dict[str, Any] | None = None) -> str:
    """Return self-contained HTML/CSS/JS for the interactive 3D Heat Exchanger Teardown."""
    data = geom_data or {}
    d_o = float(data.get("D_o_mm", 25.4))
    d_i = float(data.get("D_i_mm", 21.1))
    length_mm = float(data.get("L_m", 3.0)) * 1000.0
    n_tubes = max(1, int(data.get("N_tubes", 80)))
    d_shell = float(data.get("D_shell_mm", 350.0))
    baffle_sp = float(data.get("baffle_spacing_mm", 150.0))
    baffle_cut = float(data.get("baffle_cut", 0.25))
    pitch = float(data.get("pitch_mm") or d_o * 1.25)
    angle = str(data.get("tube_layout_angle", "30"))
    kind = str(data.get("exchanger_type", "shell_and_tube"))
    passes = max(1, int(data.get("tube_passes", 1))) if kind == "shell_and_tube" and n_tubes > 1 else 1

    error, fallback, capacity = "", "", n_tubes
    tubes: list[tuple[float, float, int]] = []
    lanes: dict[str, Any] = {"horizontal": False, "vertical": []}
    if not 0 < d_i < d_o or length_mm <= 0:
        error = "Boru ölçüleri geçersiz: iç çap dış çaptan küçük, uzunluk sıfırdan büyük olmalıdır."
    elif kind != "finned_tube" and d_shell <= d_o:
        error = "Gövde iç çapı boru dış çapından büyük olmalıdır."
    elif n_tubes == 1:
        tubes = [(0.0, 0.0, 1)]
    elif pitch <= d_o:
        error = "Boru hatvesi (pitch) boru dış çapından büyük olmalıdır."
    elif kind == "finned_tube":
        tubes = _bank_layout(n_tubes, pitch, angle)
    else:
        layout = tube_layout(d_shell, d_o, pitch, angle, n_tubes, passes)
        tubes, capacity = layout["tubes"], layout["capacity"]
        lanes = {"horizontal": layout["horizontal_lane"], "vertical": layout["vertical_lanes"]}
        fallback = generate_tubesheet_svg(d_shell, d_o, d_i, pitch, angle, n_tubes, passes, baffle_cut=baffle_cut)
        if not tubes:
            error = "Bu hatve ve geçiş sayısıyla gövdeye boru yerleşmiyor. Gövde çapını büyütün."

    # Same baffle count as the Bell-Delaware / Kern routines in heat_exchanger.py
    n_baffles = max(1, int(length_mm / max(baffle_sp, 1e-6) - 1)) if kind == "shell_and_tube" else 0

    geom = {
        "kind": kind,
        "Do": d_o,
        "Di": d_i,
        "L": length_mm,
        "N_tubes": n_tubes,
        "capacity": capacity,
        "D_shell": d_shell,
        "pitch": pitch,
        "baffle_spacing": baffle_sp,
        "baffle_cut": baffle_cut,
        "n_baffles": n_baffles,
        "passes": passes,
        "angle": angle,
        "material": str(data.get("tube_material", "Karbon Çelik (k=45)")),
        "hot_is_tube": bool(data.get("hot_is_tube", False)),
        "is_finned": bool(data.get("is_finned", False)) and kind == "finned_tube",
        "fin_h": float(data.get("fin_h_mm") or 0.0),
        "fin_density": float(data.get("fin_density") or 0.0),
        # SVG y points down, the 3D scene's y points up
        "tubes": [[round(x, 2), round(-y, 2), p] for x, y, p in tubes],
        "lanes": lanes,
        "passColors": [c[0] for c in PASS_COLORS],
        "error": error,
    }
    geom_json = json.dumps(geom, ensure_ascii=False).replace("</", "<\\/")
    return _TEMPLATE.replace("__FALLBACK__", fallback).replace("__GEOM__", geom_json)


_TEMPLATE = """<!DOCTYPE html>
<html lang="tr">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Isı Değiştirici 3D Teardown & Kesit Modeli</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
    body { background: #e9eef5; color: #0f172a; overflow: hidden; width: 100vw; height: 100vh; display: flex; flex-direction: column; }
    .toolbar { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; background: #ffffff; border-bottom: 1px solid #cbd5e1; padding: 8px 12px; }
    .toolbar h1 { font-size: 14px; font-weight: 700; color: #0f3a5d; margin-right: auto; }
    .sep { width: 1px; height: 20px; background: #cbd5e1; margin: 0 4px; }
    button { background: #f8fafc; border: 1px solid #cbd5e1; color: #1e293b; border-radius: 6px; padding: 6px 10px; font-size: 12px; font-weight: 600; cursor: pointer; }
    button:hover { border-color: #0284c7; }
    button:focus-visible, input:focus-visible { outline: 2px solid #0284c7; outline-offset: 2px; }
    button[aria-pressed="true"] { background: #0f3a5d; border-color: #0f3a5d; color: #ffffff; }
    .stage { flex: 1; min-height: 0; display: flex; }
    #view { position: relative; flex: 1; min-width: 0; min-height: 0; }
    #canvas3d { position: absolute; inset: 0; width: 100%; height: 100%; display: block; cursor: grab; }
    #canvas3d:active { cursor: grabbing; }
    .panel { width: 264px; background: #ffffff; border-left: 1px solid #cbd5e1; padding: 14px; overflow-y: auto; font-size: 12px; }
    .panel h2 { font-size: 13.5px; color: #0f3a5d; margin-bottom: 4px; }
    .panel p { color: #475569; line-height: 1.45; margin-bottom: 10px; }
    .panel dl { display: grid; grid-template-columns: 1fr auto; gap: 5px 10px; border-top: 1px solid #e2e8f0; padding-top: 10px; }
    .panel dt { color: #475569; }
    .panel dd { font-weight: 700; text-align: right; }
    .warn, .note { border-radius: 6px; padding: 8px; margin-top: 10px; line-height: 1.4; }
    .warn { background: #fef2f2; border: 1px solid #fca5a5; color: #991b1b; }
    .note { background: #f1f5f9; color: #334155; }
    .legend { position: absolute; left: 12px; top: 10px; background: rgba(255,255,255,.92); border: 1px solid #cbd5e1; border-radius: 6px; padding: 7px 10px; font-size: 11.5px; line-height: 1.65; pointer-events: none; }
    .dot { display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 6px; vertical-align: -1px; }
    .explode { position: absolute; left: 50%; bottom: 10px; transform: translateX(-50%); width: min(440px, 88%); background: rgba(255,255,255,.94); border: 1px solid #cbd5e1; border-radius: 6px; padding: 7px 14px; font-size: 12px; font-weight: 600; display: flex; gap: 12px; align-items: center; }
    .explode input { flex: 1; accent-color: #0f3a5d; }
    #fallback { display: none; position: absolute; inset: 0; padding: 20px; overflow: auto; text-align: center; background: #ffffff; }
    #fallback_msg { margin-bottom: 12px; color: #991b1b; font-weight: 600; font-size: 14px; }
    @media (max-width: 720px) { .stage { flex-direction: column; } .panel { width: 100%; max-height: 36%; border-left: 0; border-top: 1px solid #cbd5e1; } .legend { display: none; } }
  </style>
  <script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>
  <script src="https://cdn.jsdelivr.net/npm/three@0.128.0/examples/js/controls/OrbitControls.js"></script>
</head>
<body>
  <div class="toolbar">
    <h1 id="title"></h1>
    <button data-mode="cutaway">Kesit</button>
    <button data-mode="xray">Saydam</button>
    <button data-mode="solid">Tam gövde</button>
    <span class="sep"></span>
    <button data-view="iso">İzometrik</button>
    <button data-view="side">Yan</button>
    <button data-view="front">Ayna</button>
    <span class="sep"></span>
    <button id="btn_flow" aria-pressed="true">Akış</button>
    <button id="btn_dims" aria-pressed="true">Ölçüler</button>
  </div>
  <div class="stage">
    <div id="view">
      <canvas id="canvas3d" aria-label="Eşanjörün 3 boyutlu modeli"></canvas>
      <div class="legend" id="legend"></div>
      <label class="explode" id="explode_bar">Ayrıştır <input type="range" id="rng_explode" min="0" max="100" value="0"> <span id="lbl_explode">%0</span></label>
      <div id="fallback"><p id="fallback_msg"></p>__FALLBACK__</div>
    </div>
    <aside class="panel" aria-live="polite">
      <h2 id="part_title"></h2>
      <p id="part_desc"></p>
      <dl id="specs"></dl>
      <div id="notes"></div>
    </aside>
  </div>

  <script>
    const G = __GEOM__;
    const $ = id => document.getElementById(id);
    const HOT = 0xdc2626, COLD = 0x2563eb;
    const tubeColor = G.hot_is_tube ? HOT : COLD, shellColor = G.hot_is_tube ? COLD : HOT;
    const isBank = G.kind === 'finned_tube';
    const fmt = (v, d = 1) => v.toLocaleString('tr-TR', { maximumFractionDigits: d });

    // Scale: the cross-section is 1.5 units; very long units are shortened along the axis only
    const maxAbs = i => G.tubes.reduce((m, t) => Math.max(m, Math.abs(t[i])), 0);
    const finR = G.Do / 2 + (G.is_finned ? G.fin_h : 0);
    const halfW = isBank ? maxAbs(0) + finR + 5 : G.D_shell / 2;
    const halfH = isBank ? maxAbs(1) + finR + 5 : G.D_shell / 2;
    const S = 0.75 / Math.max(halfW, halfH);
    const trueLen = G.L * S, LEN = Math.max(0.8, Math.min(trueLen, 7));
    const R = G.D_shell / 2 * S, W = halfW * S, H = halfH * S;

    const PARTS = {
      shell: ['Gövde', 'Gövde tarafı akışkanını taşıyan silindir. Çıkış nozulunun yönü şaşırtma sayısından gelir.'],
      tubes: ['Boru demeti', isBank ? 'Dış akışkanın dik geçtiği boru sıraları.' : 'Borular 2D ayna kesitiyle aynı yerleşimdedir. Çok geçişte renkler geçişleri gösterir.'],
      baffles: ['Şaşırtma levhaları', 'Gövde akışını borulara çapraz yönlendirir ve boruları destekler. Sayı ve kesim oranı hesap girdilerinden gelir.'],
      tubesheet: ['Boru aynası', 'Boruların bağlandığı kalın plaka. Kalınlığı burada temsilidir; ASME UHX / TEMA RCB-7 ile hesaplanır.'],
      front: isBank ? ['Kolektör kutusu', 'Boru tarafı akışkanını borulara dağıtan ve toplayan kutu.'] : ['Ön kanal', 'Boru tarafı akışkanının giriş kanalı. Bölme plakaları akışı geçişlere ayırır.'],
      rear: isBank ? ['Kolektör kutusu', 'Boru tarafı akışkanını borulara dağıtan ve toplayan kutu.'] : ['Arka kapak', 'Boru tarafı akışkanının döndüğü veya çıktığı kapak.'],
      frame: ['Demet çerçevesi', 'Dış akışkan demetin içinden borulara dik geçer.'],
    };
    PARTS.tubesheetR = PARTS.tubesheet;

    let scene, camera, renderer, controls, dimGroup, mode = 'cutaway', endView = false;
    let flowOn = !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const groups = {}, flows = [], cutMats = [];

    function showPart(key) { $('part_title').textContent = PARTS[key][0]; $('part_desc').textContent = PARTS[key][1]; }

    function fillPanel() {
      const names = { shell_and_tube: 'Gövde-boru eşanjör', double_pipe: 'Çift borulu eşanjör', finned_tube: 'Kanatçıklı boru demeti' };
      $('title').textContent = names[G.kind] || names.shell_and_tube;
      const rows = [['Boru dış / iç çapı', `${fmt(G.Do, 2)} / ${fmt(G.Di, 2)} mm`], ['Boru boyu', `${fmt(G.L / 1000, 2)} m`], ['Boru sayısı', fmt(G.N_tubes, 0)], ['Boru hatvesi', `${fmt(G.pitch, 2)} mm`]];
      if (!isBank) rows.push(['Gövde iç çapı', `${fmt(G.D_shell)} mm`]);
      if (G.kind === 'shell_and_tube') rows.push(['Yerleşim açısı', `${G.angle}°`], ['Boru geçişi', G.passes], ['Şaşırtma aralığı', `${fmt(G.baffle_spacing)} mm`], ['Şaşırtma sayısı', G.n_baffles], ['Şaşırtma kesimi', `%${fmt(G.baffle_cut * 100)}`]);
      if (G.is_finned) rows.push(['Kanatçık yüksekliği', `${fmt(G.fin_h)} mm`], ['Kanatçık sıklığı', `${fmt(G.fin_density, 0)} /m`]);
      rows.push(['Boru malzemesi', G.material]);
      rows.forEach(([k, v]) => { const dt = document.createElement('dt'), dd = document.createElement('dd'); dt.textContent = k; dd.textContent = v; $('specs').append(dt, dd); });

      const note = (cls, text) => { const d = document.createElement('div'); d.className = cls; d.textContent = text; $('notes').append(d); };
      if (!G.error && G.tubes.length < G.N_tubes) note('warn', `${fmt(G.N_tubes, 0)} boru bu gövdeye sığmıyor. En fazla ${fmt(G.capacity, 0)} boru yerleşiyor.`);
      if (G.is_finned && 2 * finR > G.pitch) note('warn', `Kanatçık çapı (${fmt(2 * finR)} mm) hatveden (${fmt(G.pitch)} mm) büyük; komşu kanatçıklar çakışıyor.`);
      if (trueLen > LEN * 1.01) note('note', `Çizimde boy ${fmt(trueLen / LEN)} kat kısaltıldı. Kesit ölçüleri kendi arasında gerçek orandadır.`);
      if (isBank) note('note', 'Sıra sayısı girdi olmadığı için hesap motorundaki gibi √N kabul edildi.');
      if (G.is_finned) note('note', 'Kanatçıklar görünürlük için seyreltilerek çizildi.');

      const css = c => '#' + c.toString(16).padStart(6, '0');
      const items = [[css(tubeColor), `Boru içi: ${G.hot_is_tube ? 'sıcak' : 'soğuk'} akışkan`], [css(shellColor), `${isBank ? 'Boru dışı' : 'Gövde tarafı'}: ${G.hot_is_tube ? 'soğuk' : 'sıcak'} akışkan`]];
      if (G.passes > 1) for (let p = 1; p <= G.passes; p++) items.push([G.passColors[(p - 1) % G.passColors.length], `${p}. geçiş boruları`]);
      items.forEach(([c, t]) => { const row = document.createElement('div'), dot = document.createElement('span'); dot.className = 'dot'; dot.style.background = c; row.append(dot, t); $('legend').append(row); });
    }

    function fail(msg) { $('fallback').style.display = 'block'; $('fallback_msg').textContent = msg; $('explode_bar').style.display = $('legend').style.display = 'none'; }

    // ---- Helpers
    const srgb = c => new THREE.Color(c).convertSRGBToLinear();
    const metal = (color, extra = {}) => new THREE.MeshStandardMaterial(Object.assign({ color: srgb(color), roughness: 0.55, metalness: 0.15 }, extra));
    const cuttable = color => { const m = metal(color, { side: THREE.DoubleSide }); cutMats.push(m); return m; };
    const xCyl = (r, len, seg = 56, open = false) => new THREE.CylinderGeometry(r, r, len, seg, 1, open).rotateZ(Math.PI / 2);
    const V = (x, y, z) => new THREE.Vector3(x, y, z);
    function group(key) {
      if (!groups[key]) { groups[key] = new THREE.Group(); groups[key].userData.part = key; scene.add(groups[key]); }
      return groups[key];
    }
    function add(key, geo, mat, x = 0, y = 0, z = 0) { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); group(key).add(m); }
    function ring(key, mat, x, rIn, rOut, t) {
      const s = new THREE.Shape().absarc(0, 0, rOut, 0, Math.PI * 2, false);
      s.holes.push(new THREE.Path().absarc(0, 0, rIn, 0, Math.PI * 2, true));
      add(key, new THREE.ExtrudeGeometry(s, { depth: t, bevelEnabled: false, curveSegments: 40 }).rotateY(Math.PI / 2), mat, x - t / 2);
    }
    function nozzle(key, mat, x, dir, base, z = 0) {
      const r = Math.min(0.17, LEN * 0.05);
      add(key, new THREE.CylinderGeometry(r, r, 0.3, 28, 1, true), mat, x, dir * (base + 0.12), z);
      add(key, new THREE.CylinderGeometry(r * 1.5, r * 1.5, 0.05, 28), mat, x, dir * (base + 0.28), z);
    }
    function instanced(key, geo, mat, items, place) {
      const im = new THREE.InstancedMesh(geo, mat, items.length), m = new THREE.Matrix4();
      items.forEach((it, i) => { m.identity(); place(m, it); im.setMatrixAt(i, m); });
      im.frustumCulled = false; group(key).add(im); return im;
    }
    function buildTubes(over) {
      const ro = G.Do / 2 * S, ri = G.Di / 2 * S, L2 = LEN / 2 + over;
      const profile = [[ri, -L2], [ro, -L2], [ro, L2], [ri, L2], [ri, -L2]].map(p => new THREE.Vector2(...p));
      const geo = new THREE.LatheGeometry(profile, G.tubes.length > 1500 ? 8 : 16).rotateZ(Math.PI / 2);
      const im = instanced('tubes', geo, metal(0xffffff, { side: THREE.DoubleSide }), G.tubes, (m, t) => m.setPosition(0, t[1] * S, -t[0] * S));
      G.tubes.forEach((t, i) => im.setColorAt(i, srgb(G.passes > 1 ? G.passColors[(t[2] - 1) % 8] : 0xb87333)));
    }
    function addFlow(points, count, color, size, onTop) {
      const path = new THREE.CurvePath();
      for (let i = 1; i < points.length; i++) path.add(new THREE.LineCurve3(points[i - 1], points[i]));
      const geo = new THREE.BufferGeometry();
      geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(count * 3), 3));
      const obj = new THREE.Points(geo, new THREE.PointsMaterial({ color: srgb(color), size, depthTest: !onTop, transparent: true }));
      obj.frustumCulled = false; obj.renderOrder = onTop ? 5 : 0; scene.add(obj);
      flows.push({ obj, pts: path.getSpacedPoints(300), count, phase: Math.random() });
    }

    // ---- Shell & tube / double pipe
    function buildShell() {
      const wall = 0.03, tsT = 0.08, headL = 0.5, xF = -LEN / 2, xR = LEN / 2, nb = G.n_baffles;
      const shellMat = cuttable(0x8fa3b8), headMat = cuttable(0x2f6f9f), plateMat = metal(0xb6c2cf), partMat = metal(0x64748b);

      add('shell', xCyl(R + wall, LEN, 72, true), shellMat);
      add('shell', xCyl(R, LEN, 72, true), shellMat);
      ring('shell', shellMat, xF + 0.025, R, R + 0.12, 0.05);
      ring('shell', shellMat, xR - 0.025, R, R + 0.12, 0.05);
      const nx = LEN / 2 - Math.min(0.32, LEN * 0.12);
      // Each baffle flips the flow, so an even count leaves on the opposite side of the inlet
      const outDir = nb && nb % 2 === 0 ? -1 : 1;
      nozzle('shell', shellMat, -nx, 1, R + wall);
      nozzle('shell', shellMat, nx, outDir, R + wall);

      add('tubesheet', xCyl(R + 0.12, tsT), plateMat, xF - tsT / 2);
      add('tubesheetR', xCyl(R + 0.12, tsT), plateMat, xR + tsT / 2);
      buildTubes(tsT + 0.015);

      const step = LEN / (nb + 1);
      if (nb) {
        const yc = R * (1 - 2 * Math.min(0.49, Math.max(0, G.baffle_cut))), Rb = R * 0.985, a = Math.asin(Math.min(1, yc / Rb));
        // Disc below the cut line y = yc
        const s = new THREE.Shape(); s.absarc(0, 0, Rb, Math.PI - a, 2 * Math.PI + a, false); s.closePath();
        const t = Math.min(0.03, step * 0.25);
        const geo = new THREE.ExtrudeGeometry(s, { depth: t, bevelEnabled: false, curveSegments: 40 }).rotateY(Math.PI / 2);
        // The inlet is on top, so the first baffle is open at the bottom
        instanced('baffles', geo, metal(0xd9a441, { side: THREE.DoubleSide }), [...Array(nb).keys()], (m, i) => { if (i % 2 === 0) m.makeRotationX(Math.PI); m.setPosition(xF + step * (i + 1) - t / 2, 0, 0); });
      }
      // Up/down through every baffle compartment
      const path = [V(-nx, R + 0.4, 0)];
      if (nb) for (let i = 0; i <= nb; i++) { const x = i === 0 ? -nx : i === nb ? nx : xF + step * (i + 0.5), d = i % 2 === 0 ? 1 : -1; path.push(V(x, d * 0.75 * R, 0), V(x, -d * 0.75 * R, 0)); }
      else path.push(V(-nx, 0.85 * R, 0), V(nx, 0.85 * R, 0));
      path.push(V(nx, outDir * (R + 0.4), 0));
      [-0.45, 0, 0.45].forEach(z => addFlow(path.map(p => V(p.x, p.y, z * R)), Math.min(220, 30 + nb * 8), shellColor, 0.06, true));

      // Channel and rear cover; with an even pass count both tube nozzles sit on the channel
      const xc = xF - tsT - headL / 2, even = G.passes % 2 === 0, rearL = even ? 0.12 : 0.4;
      add('front', xCyl(R + wall, headL, 72, true), headMat, xc);
      ring('front', headMat, xF - tsT - 0.025, R, R + 0.12, 0.05);
      add('front', xCyl(R + 0.12, 0.06), headMat, xc - headL / 2 - 0.03);
      if (G.lanes.horizontal) add('front', new THREE.BoxGeometry(headL, 0.03, 2 * R), partMat, xc);
      G.lanes.vertical.forEach(c => add('front', new THREE.BoxGeometry(headL, 2 * Math.sqrt(R * R - (c * S) ** 2), 0.03), partMat, xc, 0, -c * S));
      add('rear', xCyl(R + wall, rearL, 72, true), headMat, xR + tsT + rearL / 2);
      if (G.passes >= 4) {
        add('rear', new THREE.BoxGeometry(rearL, 0.03, 2 * R), partMat, xR + tsT + rearL / 2);
      }
      add('rear', new THREE.SphereGeometry(R + wall, 56, 24, 0, Math.PI).rotateY(Math.PI / 2).scale(0.5, 1, 1), headMat, xR + tsT + rearL);
      ring('rear', headMat, xR + tsT + 0.025, R, R + 0.12, 0.05);
      const nzOff = (G.lanes.vertical && G.lanes.vertical.length) ? 0.35 * R : 0;
      nozzle('front', headMat, xc, -1, R + wall, -nzOff);
      if (even) nozzle('front', headMat, xc, 1, R + wall, nzOff); else nozzle('rear', headMat, xR + tsT + rearL / 2, 1, R + wall);

      const pick = Math.ceil(G.tubes.length / 36);
      G.tubes.filter((_, i) => i % pick === 0).forEach(t => { const d = t[2] % 2 ? 1 : -1, e = LEN / 2 + 0.25; addFlow([V(-d * e, t[1] * S, -t[0] * S), V(d * e, t[1] * S, -t[0] * S)], 8, tubeColor, 0.035, true); });

      dimension(V(xF, -R, 0), V(xR, -R, 0), V(0, -0.62, 0), `L = ${fmt(G.L / 1000, 2)} m`);
      dimension(V(xR, -R, 0), V(xR, R, 0), V(1.25, 0, 0), `Ø ${fmt(G.D_shell)} mm`);
      if (nb > 1) { const k = Math.floor(nb / 2); dimension(V(xF + step * k, R, 0), V(xF + step * (k + 1), R, 0), V(0, 0.42, 0), `B = ${fmt(G.baffle_spacing)} mm`); }
    }

    // ---- Finned tube bank in crossflow (outer fluid rises through the bank)
    function buildBank() {
      const box = metal(0x2f6f9f), frame = cuttable(0x8fa3b8), hb = 0.28;
      buildTubes(0.02);
      if (G.is_finned && G.fin_h > 0) {
        const perTube = Math.max(6, Math.min(70, Math.floor(24000 / G.tubes.length), Math.round(G.fin_density * G.L / 1000)));
        const items = []; G.tubes.forEach(t => { for (let i = 0; i < perTube; i++) items.push([t, ((i + 0.5) / perTube - 0.5) * LEN]); });
        instanced('tubes', xCyl(finR * S, Math.min(0.012, LEN / perTube * 0.35), 18), metal(0xc3ccd6), items, (m, it) => m.setPosition(it[1], it[0][1] * S, -it[0][0] * S));
      }
      [-1, 1].forEach(d => {
        const key = d < 0 ? 'front' : 'rear', x = d * (LEN / 2 + hb / 2);
        add(key, new THREE.BoxGeometry(hb, 2 * H, 2 * W), box, x); nozzle(key, box, x, d, H);
        add('frame', new THREE.BoxGeometry(LEN, 2 * H, 0.03), frame, 0, 0, d * (W + 0.02));
      });
      for (let i = 0; i < 9; i++) for (let k = -1; k <= 1; k++) { const x = ((i + 0.5) / 9 - 0.5) * LEN * 0.94; addFlow([V(x, -H - 0.6, k * W * 0.65), V(x, H + 0.6, k * W * 0.65)], 9, shellColor, 0.06, false); }
      dimension(V(-LEN / 2, -H, W), V(LEN / 2, -H, W), V(0, -0.4, 0), `L = ${fmt(G.L / 1000, 2)} m`);
      dimension(V(LEN / 2 + hb, -H, -W), V(LEN / 2 + hb, -H, W), V(0.35, 0, 0), `${fmt(2 * halfW, 0)} mm`);
    }

    function dimension(a, b, off, text) {
      const p = a.clone().add(off), q = b.clone().add(off);
      dimGroup.add(new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints([a, p, b, q, p, q]), new THREE.LineBasicMaterial({ color: srgb(0x334155) })));
      const c = document.createElement('canvas'), x = c.getContext('2d'); c.width = 384; c.height = 72;
      x.font = '600 40px -apple-system, Segoe UI, sans-serif'; const w = x.measureText(text).width + 28;
      x.fillStyle = '#ffffff'; x.fillRect((384 - w) / 2, 4, w, 64); x.fillStyle = '#0f172a'; x.textAlign = 'center'; x.textBaseline = 'middle'; x.fillText(text, 192, 38);
      const map = new THREE.CanvasTexture(c); map.encoding = THREE.sRGBEncoding;
      const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map, depthTest: false })), k = Math.max(1, LEN / 5);
      sp.scale.set(1.28 * k, 0.24 * k, 1); sp.renderOrder = 10; sp.position.copy(p).lerp(q, 0.5); dimGroup.add(sp);
    }

    let rafId = null;
    // ---- Controls
    function setCutawayMode(next) {
      mode = next;
      document.querySelectorAll('[data-mode]').forEach(b => b.setAttribute('aria-pressed', b.dataset.mode === mode));
      const plane = new THREE.Plane(V(0, 0, -1), 0), xray = mode === 'xray';
      cutMats.forEach(m => { m.clippingPlanes = mode === 'cutaway' ? [plane] : []; m.transparent = xray; m.opacity = xray ? 0.2 : 1; m.depthWrite = !xray; m.needsUpdate = true; });
      requestRender();
    }
    function setView(view) {
      const front = view === 'front', d = { iso: V(-0.55, 0.42, 1), side: V(0, 0.02, 1), front: V(-1, 0.02, 0.02) }[view].normalize();
      const e = +$('rng_explode').value / 100, half = front ? 1.2 : LEN / 2 + 1.3 + 1.5 * e, vh = Math.tan(camera.fov * Math.PI / 360);
      const dist = Math.max(half / (vh * camera.aspect), (front ? 1.2 : 1.7 + e) / vh) + (front ? LEN / 2 : 0);
      controls.target.set(0, front ? 0 : 0.6 * e, 0); camera.position.copy(d.multiplyScalar(dist)); controls.update();
      // Seen along the axis, the channel would hide the tubesheet
      groups.front.visible = isBank || !front;
      endView = front; onExplodeChange();
    }
    function onExplodeChange() {
      const v = +$('rng_explode').value, e = v / 100; $('lbl_explode').textContent = '%' + v;
      const move = (k, x, y = 0) => { if (groups[k]) groups[k].position.set(x, y, 0); };
      move('front', -1.5 * e); move('tubesheet', -0.7 * e); move('rear', 1.5 * e); move('tubesheetR', 0.7 * e);
      move('shell', 0, 2.1 * e); move('frame', 0, 2.1 * e);
      flows.forEach(f => { f.obj.visible = flowOn && !v && !endView; });
      dimGroup.visible = $('btn_dims').getAttribute('aria-pressed') === 'true' && !v && !endView;
      requestRender();
    }

    function toggleFlow() { flowOn = !flowOn; $('btn_flow').setAttribute('aria-pressed', flowOn); onExplodeChange(); }

    function init() {
      fillPanel(); showPart('tubes');
      if (G.error) return fail(G.error);
      if (typeof THREE === 'undefined' || !THREE.OrbitControls) return fail('3D kütüphanesi yüklenemedi, internet bağlantısını kontrol edin.' + (isBank ? '' : ' Aşağıda 2D ayna kesiti gösteriliyor.'));
      const canvas = $('canvas3d');
      try { renderer = new THREE.WebGLRenderer({ canvas, antialias: true }); } catch (e) { return fail('Tarayıcıda WebGL başlatılamadı.'); }
      renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
      renderer.outputEncoding = THREE.sRGBEncoding; renderer.localClippingEnabled = true;
      scene = new THREE.Scene(); scene.background = srgb(0xe9eef5);
      camera = new THREE.PerspectiveCamera(36, 1, 0.05, 200);
      controls = new THREE.OrbitControls(camera, canvas); controls.enableDamping = true; controls.minDistance = 1; controls.maxDistance = 60;
      scene.add(new THREE.HemisphereLight(0xffffff, 0x8796a8, 0.8));
      const key = new THREE.DirectionalLight(0xffffff, 0.8); key.position.set(-4, 7, 8); scene.add(key);
      const fill = new THREE.DirectionalLight(0xffffff, 0.3); fill.position.set(6, -2, -5); scene.add(fill);
      dimGroup = new THREE.Group(); scene.add(dimGroup);
      if (isBank) buildBank(); else buildShell();

      const resize = () => { const w = $('view').clientWidth, h = $('view').clientHeight; if (!w || !h) return; renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix(); requestRender(); };
      resize(); setView('iso'); setCutawayMode('cutaway');
      new ResizeObserver(resize).observe($('view'));

      document.querySelectorAll('[data-mode]').forEach(b => { b.onclick = () => setCutawayMode(b.dataset.mode); });
      document.querySelectorAll('[data-view]').forEach(b => { b.onclick = () => setView(b.dataset.view); });
      $('rng_explode').oninput = onExplodeChange;
      $('btn_flow').setAttribute('aria-pressed', flowOn);
      $('btn_flow').onclick = toggleFlow;
      $('btn_dims').onclick = () => { $('btn_dims').setAttribute('aria-pressed', $('btn_dims').getAttribute('aria-pressed') !== 'true'); onExplodeChange(); };
      onExplodeChange();

      // Click (not drag) selects a part
      const ray = new THREE.Raycaster(); let down = [0, 0];
      canvas.addEventListener('pointerdown', e => { down = [e.clientX, e.clientY]; });
      canvas.addEventListener('pointerup', e => {
        if (Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4) return;
        const r = canvas.getBoundingClientRect();
        ray.setFromCamera(new THREE.Vector2((e.clientX - r.left) / r.width * 2 - 1, 1 - (e.clientY - r.top) / r.height * 2), camera);
        // Skip the half that the cutaway removes
        const hit = ray.intersectObjects(Object.values(groups).filter(g => g.visible), true).find(h => !(mode === 'cutaway' && cutMats.includes(h.object.material) && h.point.z > 0));
        if (hit) showPart(hit.object.parent.userData.part);
      });
      controls.addEventListener('change', requestRender);
      canvas.addEventListener('webglcontextlost', e => { e.preventDefault(); stopLoop(); }, false);
      canvas.addEventListener('webglcontextrestored', () => requestRender(), false);
      document.addEventListener('visibilitychange', () => { if (document.hidden) stopLoop(); else requestRender(); });
      window.addEventListener('pagehide', () => { stopLoop(); if (renderer) { renderer.dispose(); renderer = null; } });
      requestRender();
    }

    function stopLoop() {
      if (rafId) { cancelAnimationFrame(rafId); rafId = null; }
    }
    function requestRender() {
      if (document.hidden || !renderer) return;
      if (!rafId) rafId = requestAnimationFrame(animate);
    }

    function animate(t) {
      rafId = null;
      if (document.hidden || !renderer) return;
      let hasFlow = false;
      flows.forEach(f => {
        if (!f.obj.visible) return;
        hasFlow = true;
        const pos = f.obj.geometry.attributes.position;
        for (let i = 0; i < f.count; i++) { const p = f.pts[Math.floor(((t * 0.00005 + f.phase + i / f.count) % 1) * (f.pts.length - 1))]; pos.setXYZ(i, p.x, p.y, p.z); }
        pos.needsUpdate = true;
      });
      const moved = controls.update();
      renderer.render(scene, camera);
      if (hasFlow || moved) rafId = requestAnimationFrame(animate);
    }
    window.onload = init;
  </script>
</body>
</html>
"""
