"""Tubesheet 2D procedural SVG generator for Shell-and-Tube Heat Exchangers.

Renders TEMA tube layout patterns (30° triangular, 45° rotated square,
60° rotated triangular, 90° square pitch) with multi-pass partition lanes.
``tube_layout`` is shared with the 3D model so both views show the same bundle.

NOTE: This generator provides geometric tube bundle layout visualization.
Mechanical tubesheet thickness sizing must be conducted using ASME Sec VIII Div 1
Part UHX or TEMA Section 5 RCB-7 standards via dedicated mechanical modules.
"""

from __future__ import annotations

import math
from typing import Any

# (outer, stroke) colour per tube pass; passes beyond the 8th repeat.
PASS_COLORS = [
    ("#38bdf8", "#0284c7"),
    ("#34d399", "#059669"),
    ("#fbbf24", "#d97706"),
    ("#c084fc", "#7c3aed"),
    ("#fb7185", "#be123c"),
    ("#a3e635", "#4d7c0f"),
    ("#94a3b8", "#334155"),
    ("#fdba74", "#9a3412"),
]


def _equal_area_cuts(n_cols: int) -> list[float]:
    """x/R positions of the vertical lanes splitting a disc into n_cols equal areas."""
    cuts = []
    for k in range(1, n_cols):
        lo, hi = -1.0, 1.0
        for _ in range(40):
            mid = (lo + hi) / 2.0
            area = 0.5 + (mid * math.sqrt(1.0 - mid * mid) + math.asin(mid)) / math.pi
            lo, hi = (mid, hi) if area < k / n_cols else (lo, mid)
        cuts.append((lo + hi) / 2.0)
    return cuts


def tube_layout(
    D_shell_mm: float,
    D_o_mm: float,
    pitch_mm: float,
    layout_angle: str = "30",
    N_tubes: int = 100,
    tube_passes: int = 2,
) -> dict[str, Any]:
    """Place tubes inside the shell; coordinates are in mm with y pointing down (SVG).

    Returns ``tubes`` as (x, y, pass_no), the number that fits (``capacity``), the outer tube
    limit radius and the partition lanes. Tubes are shared evenly between the passes.
    """
    r_shell = D_shell_mm / 2.0
    r_tube_o = D_o_mm / 2.0
    # TEMA Outer Tube Limit (OTL) clearance matches heat_exchanger._bundle_diameter (12 mm + 0.005*D_s)
    r_otl = max(r_tube_o, r_shell - (6.0 + 0.0025 * D_shell_mm))

    try:
        angle = int(float(str(layout_angle).replace("°", "").strip()))
    except (ValueError, TypeError):
        angle = 30

    # Even pass counts use two halves split into equal-area columns; odd counts use columns only.
    passes = max(1, int(tube_passes))
    halves = 2 if passes % 2 == 0 else 1
    n_cols = passes // halves
    cuts = [c * r_otl for c in _equal_area_cuts(n_cols)]
    clear_lane = max(22.2 if D_shell_mm > 610.0 else 19.0, 0.75 * D_o_mm)
    half_lane = (D_o_mm + clear_lane) / 2.0

    # shortcut: grid is capped at 200 pitches per side, raise it if N_tubes may exceed ~100 000
    span = min(200, int(math.ceil((r_shell * 2.0) / pitch_mm)) + 3)
    by_pass: list[list[tuple[float, float, float]]] = [[] for _ in range(passes)]
    for j in range(-span, span + 1):
        for i in range(-span, span + 1):
            if angle == 30:
                # 30° Triangular: rows spaced by p * sqrt(3)/2, staggered by p/2
                y = j * pitch_mm * (math.sqrt(3.0) / 2.0)
                x = i * pitch_mm + (0.5 * pitch_mm if (j % 2 != 0) else 0.0)
            elif angle == 60:
                # 60° Rotated Triangular: columns spaced by p * sqrt(3)/2, staggered by p/2
                x = i * pitch_mm * (math.sqrt(3.0) / 2.0)
                y = j * pitch_mm + (0.5 * pitch_mm if (i % 2 != 0) else 0.0)
            elif angle == 45:
                # 45° Rotated Square
                x = (i - j) * pitch_mm / math.sqrt(2.0)
                y = (i + j) * pitch_mm / math.sqrt(2.0)
            else:
                # 90° Square Pitch
                x = i * pitch_mm
                y = j * pitch_mm

            r_dist = math.hypot(x, y)
            if r_dist + r_tube_o > r_otl:
                continue
            if halves == 2 and abs(y) < half_lane:
                continue
            if any(abs(x - c) < half_lane for c in cuts):
                continue
            col = sum(x > c for c in cuts)
            # Serpentine numbering keeps consecutive passes next to each other
            pass_idx = col if (halves == 1 or y > 0) else passes - 1 - col
            by_pass[pass_idx].append((r_dist, x, y))

    # Tubes nearest the bundle centre first, the same share for every pass
    target = max(1, int(N_tubes))
    for group in by_pass:
        group.sort()
    tubes: list[tuple[float, float, int]] = []
    depth = 0
    while len(tubes) < target and any(depth < len(g) for g in by_pass):
        for p, group in enumerate(by_pass, start=1):
            if depth < len(group) and len(tubes) < target:
                tubes.append((group[depth][1], group[depth][2], p))
        depth += 1

    return {
        "tubes": tubes,
        "capacity": sum(len(g) for g in by_pass),
        "r_otl": r_otl,
        "angle": angle,
        "passes": passes,
        "horizontal_lane": halves == 2,
        "vertical_lanes": cuts,
        "lane_width": half_lane * 2.0,
        "clear_lane": clear_lane,
    }


def generate_tubesheet_svg(
    D_shell_mm: float,
    D_o_mm: float,
    D_i_mm: float,
    pitch_mm: float,
    layout_angle: str = "30",
    N_tubes: int = 100,
    tube_passes: int = 2,
    shell_passes: int = 1,
    baffle_cut: float | None = None,
) -> str:
    """Generate a clean, high-contrast 2D SVG cross-section of the tubesheet tube bundle.

    Args:
        D_shell_mm: Shell inside diameter in mm.
        D_o_mm: Tube outside diameter in mm.
        D_i_mm: Tube inside diameter in mm.
        pitch_mm: Tube pitch in mm.
        layout_angle: "30", "45", "60", or "90".
        N_tubes: Target number of tubes.
        tube_passes: Number of tube passes (1, 2, 4, etc.).
        shell_passes: Number of shell passes.
        baffle_cut: Baffle cut as a fraction of the shell ID; draws the cut edges when given.

    Returns:
        A standalone SVG string.
    """
    if D_shell_mm <= D_o_mm or D_o_mm <= 0 or pitch_mm <= D_o_mm:
        return (
            '<svg viewBox="0 0 520 100" xmlns="http://www.w3.org/2000/svg">'
            '<rect width="520" height="100" fill="#fee2e2" rx="8"/>'
            '<text x="260" y="55" text-anchor="middle" fill="#991b1b" font-family="sans-serif" font-size="14">'
            "Geometri verisi eksik veya geçersiz (Pitch &gt; Do ve D_shell &gt; Do olmalıdır)."
            "</text></svg>"
        )

    r_shell = D_shell_mm / 2.0
    r_tube_o = D_o_mm / 2.0
    r_tube_i = max(0.5, (D_i_mm / 2.0) if D_i_mm < D_o_mm else (r_tube_o * 0.8))
    layout = tube_layout(D_shell_mm, D_o_mm, pitch_mm, layout_angle, N_tubes, tube_passes)
    tubes, r_otl, passes = layout["tubes"], layout["r_otl"], layout["passes"]
    target, n_drawn = max(1, int(N_tubes)), len(tubes)

    # u is 1/100 of the shell radius, so text and strokes look the same for every shell size
    u = r_shell / 100.0
    per_row = min(4, passes)
    legend_rows = max(1, math.ceil(passes / per_row))
    extra_h = max(0, legend_rows - 2) * 9 * u
    half_w, top, height = 172 * u, -122 * u, 292 * u + extra_h
    font = 'font-family="-apple-system, Segoe UI, sans-serif"'

    def text(x: float, y: float, size: float, body: str, fill: str = "#1e293b", extra: str = "") -> str:
        return f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size * u:.2f}" fill="{fill}" {font} {extra}>{body}</text>'

    mid = 'text-anchor="middle"'
    svg_parts: list[str] = [
        f'<svg viewBox="{-half_w:.2f} {top:.2f} {2 * half_w:.2f} {height:.2f}" role="img" '
        f'aria-label="Boru aynası yerleşimi, {n_drawn} boru, {passes} geçiş" '
        'xmlns="http://www.w3.org/2000/svg" style="width:100%; max-height:560px; display:block; margin:auto;">',
        # Own background keeps the labels readable on dark themes
        f'<rect x="{-half_w:.2f}" y="{top:.2f}" width="{2 * half_w:.2f}" height="{height:.2f}" fill="#ffffff" rx="{4 * u:.2f}"/>',
        f'<circle cx="0" cy="0" r="{104 * u:.2f}" fill="#475569"/>',
        f'<circle cx="0" cy="0" r="{r_shell:.2f}" fill="#f8fafc" stroke="#0f3a5d" stroke-width="{u:.2f}"/>',
        f'<circle cx="0" cy="0" r="{r_otl:.2f}" fill="none" stroke="#94a3b8" stroke-dasharray="{2 * u:.2f}" stroke-width="{0.6 * u:.2f}"/>',
    ]

    # Pass partition plates
    plate_t = min(12.7, max(6.0, layout["clear_lane"] * 0.55))
    plate = 'fill="#94a3b8" stroke="#475569"'
    if layout["horizontal_lane"]:
        svg_parts.append(
            f'<rect x="{-r_shell:.2f}" y="{-plate_t / 2:.2f}" width="{2 * r_shell:.2f}" height="{plate_t:.2f}" '
            f'{plate} stroke-width="{0.4 * u:.2f}"/>'
        )
    for c in layout["vertical_lanes"]:
        h = math.sqrt(max(0.0, r_shell**2 - c**2))
        svg_parts.append(
            f'<rect x="{c - plate_t / 2:.2f}" y="{-h:.2f}" width="{plate_t:.2f}" height="{2 * h:.2f}" '
            f'{plate} stroke-width="{0.4 * u:.2f}"/>'
        )

    # Batch tubes by pass into two <path> elements per pass (compact SVG for large bundles)
    r_mid = (r_tube_o + r_tube_i) / 2.0
    t_wall = max(0.2, r_tube_o - r_tube_i)
    for p_no in range(1, passes + 1):
        pass_tubes = [(x, y) for x, y, tp in tubes if tp == p_no]
        if not pass_tubes:
            continue
        fill_c, stroke_c = PASS_COLORS[(p_no - 1) % len(PASS_COLORS)]
        d_mid = " ".join(
            f"M {x - r_mid:.2f} {y:.2f} a {r_mid:.2f} {r_mid:.2f} 0 1 0 {2 * r_mid:.2f} 0 a {r_mid:.2f} {r_mid:.2f} 0 1 0 {-2 * r_mid:.2f} 0"
            for x, y in pass_tubes
        )
        d_out = " ".join(
            f"M {x - r_tube_o:.2f} {y:.2f} a {r_tube_o:.2f} {r_tube_o:.2f} 0 1 0 {2 * r_tube_o:.2f} 0 a {r_tube_o:.2f} {r_tube_o:.2f} 0 1 0 {-2 * r_tube_o:.2f} 0"
            for x, y in pass_tubes
        )
        svg_parts.append(
            f'<path d="{d_mid}" fill="#ffffff" stroke="{fill_c}" stroke-width="{t_wall:.2f}"/>'
            f'<path d="{d_out}" fill="none" stroke="{stroke_c}" stroke-width="{0.4 * u:.2f}"/>'
        )
        # Subtle pass-number centroid marker for colorblind accessibility
        if passes > 1:
            cx_p = sum(x for x, _ in pass_tubes) / len(pass_tubes)
            cy_p = sum(y for _, y in pass_tubes) / len(pass_tubes)
            svg_parts.append(
                f'<circle cx="{cx_p:.2f}" cy="{cy_p:.2f}" r="{5.5 * u:.2f}" fill="rgba(255,255,255,0.88)" stroke="{stroke_c}" stroke-width="{0.5 * u:.2f}"/>'
                + text(cx_p, cy_p + 2.3 * u, 6.2, str(p_no), "#0f172a", f'{mid} font-weight="800"')
            )

    # Baffle cut edges: baffles alternate, so both edges are shown
    if baffle_cut and 0.0 < baffle_cut < 0.5:
        yc = r_shell * (1.0 - 2.0 * baffle_cut)
        xc = math.sqrt(r_shell**2 - yc**2)
        for sign in (-1, 1):
            svg_parts.append(
                f'<line x1="{-xc:.2f}" y1="{sign * yc:.2f}" x2="{xc:.2f}" y2="{sign * yc:.2f}" stroke="#dc2626" '
                f'stroke-width="{0.9 * u:.2f}" stroke-dasharray="{5 * u:.2f},{2.5 * u:.2f}"/>'
            )
        svg_parts.append(text(107 * u, -yc + 2 * u, 7, f"Şaşırtma %{baffle_cut * 100:.0f}", "#b91c1c"))

    # Shell ID dimension line
    y_dim = 112 * u
    svg_parts.append(
        f'<path d="M {-r_shell:.2f} {y_dim - 4 * u:.2f} V {y_dim + 4 * u:.2f} M {r_shell:.2f} {y_dim - 4 * u:.2f} V {y_dim + 4 * u:.2f} '
        f'M {-r_shell:.2f} {y_dim:.2f} H {r_shell:.2f}" stroke="#475569" stroke-width="{0.6 * u:.2f}" fill="none"/>'
    )
    svg_parts.append(text(0, y_dim + 9 * u, 7.5, f"Gövde iç çapı {D_shell_mm:.1f} mm", "#334155", mid))

    # Tubes per pass (no 8-pass truncation; wraps cleanly up to 16 passes)
    counts = [sum(1 for t in tubes if t[2] == p) for p in range(1, passes + 1)]
    for idx, count in enumerate(counts):
        cx = (idx % per_row - (per_row - 1) / 2.0) * 76 * u
        cy = (131 + 9 * (idx // per_row)) * u
        fill_c, stroke_c = PASS_COLORS[idx % len(PASS_COLORS)]
        svg_parts.append(
            f'<circle cx="{cx - 27 * u:.2f}" cy="{cy - 2.4 * u:.2f}" r="{3.2 * u:.2f}" fill="{fill_c}" stroke="{stroke_c}" stroke-width="{0.5 * u:.2f}"/>'
            + text(cx - 27 * u, cy - 0.9 * u, 4.4, str(idx + 1), "#0f172a", f'{mid} font-weight="700"')
        )
        svg_parts.append(text(cx - 22 * u, cy, 7, f"{idx + 1}. geçiş: {count}", "#334155"))

    p_ratio = pitch_mm / D_o_mm
    ratio_warn = " ⚠️ P/Do&lt;1.25" if p_ratio < 1.249 else ""
    title = (
        f"TEMA {layout['angle']}° Açılı Ayna — {n_drawn}/{target} Boru | P={pitch_mm:.1f} mm "
        f"(P/Do={p_ratio:.2f}{ratio_warn}) | {passes} Geçiş"
    )
    svg_parts.append(text(0, 151 * u + extra_h, 7.8, title, "#0f172a", f'{mid} font-weight="700"'))
    if n_drawn < target:
        note, color = f"⚠️ {target} boru bu gövdeye sığmıyor: en fazla {layout['capacity']} boru yerleşiyor.", "#b91c1c"
    else:
        note, color = f"Bu yerleşimde gövdeye en fazla {layout['capacity']} boru sığar.", "#475569"
    svg_parts.append(text(0, 159.5 * u + extra_h, 7, note, color, f'{mid} font-weight="600"'))
    svg_parts.append(
        text(
            0,
            166.5 * u + extra_h,
            4.6,
            "Geometrik yerleşimdir; ayna kalınlığı ASME Part UHX / TEMA RCB-7 ile doğrulanmalıdır.",
            "#64748b",
            mid,
        )
    )
    svg_parts.append("</svg>")

    return "\n".join(svg_parts)
