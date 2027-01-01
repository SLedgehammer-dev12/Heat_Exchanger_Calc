"""Mekanik tasarım kontrol modülü (Faz C).

ASME Section VIII Division 1 (basınçlı kap) ve API 661 (hava soğutmalı
eşanjör - ACHE) endüstriyel tasarım ön kontrollerini sağlar.

Tüm değerler SI birimindedir (m, Pa, W/m·K, °C).
"""

import math

from config import (
    API661_FACE_VELOCITY_LIMIT,
    API661_TIP_SPEED_LIMIT,
    ASME_DEFAULT_CORROSION_ALLOWANCE,
    ASME_DEFAULT_DESIGN_STRESS,
    ASME_DEFAULT_JOINT_EFFICIENCY,
    ASME_HYDROSTATIC_TEST_FACTOR,
    MAX_UNSUPPORTED_SPAN_FACTOR,
    TEMA_RHO_V2_LIMIT_EROSIVE,
    TEMA_RHO_V2_LIMIT_STANDARD,
    TUBE_MATERIAL_MECHANICAL,
)


def _tube_material_props(material_name: str | None) -> tuple[float, float]:
    """Return (E_Pa, rho_kg_m3) for a tube material label, defaulting to carbon steel."""
    if material_name:
        clean = str(material_name).split("(")[0].strip()
        if str(material_name) in TUBE_MATERIAL_MECHANICAL:
            return TUBE_MATERIAL_MECHANICAL[str(material_name)]
        for key, props in sorted(TUBE_MATERIAL_MECHANICAL.items(), key=lambda kv: len(kv[0]), reverse=True):
            if key == clean or key.startswith(clean) or str(material_name).startswith(key):
                return props
    return (200e9, 7850.0)


class MechanicalDesignError(ValueError):
    """Mekanik tasarım hesabında geçersiz girdi."""


def asme_wall_thickness(
    P: float,
    R: float,
    S: float,
    E: float = ASME_DEFAULT_JOINT_EFFICIENCY,
    CA: float = 0.0,
    use_outer_radius: bool = False,
) -> float:
    """ASME Sec VIII Div.1 UG-27 minimum et kalınlığı [m].

    İç yarıçap ile (UG-27(c)(1), korozyonlu durumdaki R_corroded = R + CA):
      t_min = P·(R + CA) / (S·E − 0.6·P) + CA
    Dış yarıçap (use_outer_radius=True) ile (UG-27(c)(1)):
      t_min = P·R_o / (S·E + 0.4·P) + CA

    *P*: tasarım (iç) basıncı [Pa], *R*: iç veya dış yarıçap [m],
    *S*: izin verilen gerilme [Pa], *E*: kaynak/kaynaşma verimi,
    *CA*: korozyon payı [m].
    """
    if P <= 0 or R <= 0 or S <= 0 or E <= 0:
        raise MechanicalDesignError("ASME girdileri pozitif olmalıdır (P, R, S, E).")
    if E > 1.0:
        raise MechanicalDesignError("Kaynak/ek verimi (E) 1.0 değerini aşamaz.")
    if P > 0.385 * S * E:
        raise MechanicalDesignError(
            f"Basınç (P={P * 1e-5:.1f} bar) ASME UG-27 ince cidar sınırını (0.385·S·E = {0.385 * S * E * 1e-5:.1f} bar) aşıyor; "
            "Ek 1 kalın cidar formülleri zorunludur."
        )
    r_calc = R if use_outer_radius else (R + CA)
    denom = S * E + 0.4 * P if use_outer_radius else S * E - 0.6 * P
    if denom <= 0:
        raise MechanicalDesignError("ASME: payda ≤ 0; tasarım basıncı izin verilen gerilmeyi aşıyor.")
    if CA < 0:
        raise MechanicalDesignError("Korozyon payı (CA) negatif olamaz.")
    return P * r_calc / denom + CA


def tema_tubesheet_thickness(
    P: float,
    D_shell: float,
    S: float,
    pitch: float,
    D_o: float,
    CA: float = 0.0,
    F: float = 1.0,
    tema_class: str = "R",
) -> float:
    """TEMA RCB-7.13 tüp aynası (tubesheet) minimum kalınlığı [m].

    Bükülme formülü: T = (F * G / 3) * sqrt(P / (eta * S)) + CA
    Ligament verimi: eta = (pitch - D_o) / pitch
    TEMA RCB-7.134 mutlak minimum ayna kalınlığı:
      Sınıf R için 19.05 mm (3/4 in) (Do <= 1 inç) veya 25.4 mm (Do > 1 inç)
      Sınıf C/B için 15.88 mm (5/8 in) (Do <= 1 inç) veya 19.05 mm (Do > 1 inç)
    """
    if P <= 0 or D_shell <= 0 or S <= 0 or pitch <= 0 or D_o <= 0:
        raise MechanicalDesignError("Tüp aynası girdileri pozitif olmalıdır.")
    if pitch <= D_o:
        raise MechanicalDesignError("Hatve (pitch) boru dış çapından büyük olmalıdır.")
    if CA < 0:
        raise MechanicalDesignError("Korozyon payı (CA) negatif olamaz.")
    eta = max(0.1, (pitch - D_o) / pitch)
    # Gasket mean diameter yaklaşımı (sabit ayna için yaklaşık D_shell)
    G = D_shell + 2.0 * CA
    t_bending = (F * G / 3.0) * (P / (eta * S)) ** 0.5 + CA
    t_shear = (0.31 * G / eta) * (P / S) + CA
    is_r = str(tema_class).upper().startswith("R")
    if is_r:
        t_min_tema = max(0.01905, D_o + CA)
    else:
        t_base = 0.75 * D_o if D_o <= 0.0254 else (0.0222 if D_o <= 0.0318 else (0.0254 if D_o <= 0.0381 else 0.0318))
        t_min_tema = max(0.01905, t_base + CA)
    return max(t_bending, t_shear, t_min_tema)


def asme_formed_head_thickness(
    P: float,
    D: float,
    S: float,
    E: float = ASME_DEFAULT_JOINT_EFFICIENCY,
    CA: float = 0.0,
    head_type: str = "2:1_ellipsoidal",
) -> float:
    """ASME Sec VIII Div 1 UG-32 bombeli kafa et kalınlığı [m].

    - 2:1 Ellipsoidal (UG-32(d)): t = P * D / (2 * S * E - 0.2 * P) + CA
    - Torispherical (UG-32(e)): t = 0.885 * P * D / (S * E - 0.1 * P) + CA
    """
    if P <= 0 or D <= 0 or S <= 0 or E <= 0:
        raise MechanicalDesignError("ASME UG-32 kafa girdileri pozitif olmalıdır.")
    if E > 1.0:
        raise MechanicalDesignError("Kaynak/ek verimi (E) 1.0 değerini aşamaz.")
    if CA < 0:
        raise MechanicalDesignError("Korozyon payı (CA) negatif olamaz.")
    if P > 0.385 * S * E:
        raise MechanicalDesignError(
            f"Basınç (P={P * 1e-5:.1f} bar) ASME UG-32 ince cidar sınırını (0.385·S·E = {0.385 * S * E * 1e-5:.1f} bar) aşıyor."
        )
    d_corroded = D + 2.0 * CA
    if head_type.lower() in ("torispherical", "asme_fd", "flanged_dished"):
        denom = S * E - 0.1 * P
        if denom <= 0:
            raise MechanicalDesignError("ASME UG-32: Basınç izin verilen gerilmeye göre çok yüksek (S*E <= 0.1*P).")
        return (0.885 * P * d_corroded) / denom + CA
    else:
        denom = 2.0 * S * E - 0.2 * P
        if denom <= 0:
            raise MechanicalDesignError("ASME UG-32: Basınç izin verilen gerilmeye göre çok yüksek (2*S*E <= 0.2*P).")
        return (P * d_corroded) / denom + CA


def asme_flat_cover_thickness(
    P: float,
    d: float,
    S: float,
    E: float = ASME_DEFAULT_JOINT_EFFICIENCY,
    CA: float = 0.0,
    C: float = 0.3,
    bolt_load_n: float = 0.0,
    gasket_arm_m: float = 0.0,
) -> float:
    """ASME UG-34 düz kanal kapağı (flat head / channel cover) et kalınlığı [m].

    t = d_c * sqrt(C * P / (S * E) + 1.9 * W * h_G / (S * E * d_c^3)) + CA
    """
    if P <= 0 or d <= 0 or S <= 0 or E <= 0:
        raise MechanicalDesignError("Düz kapak girdileri pozitif olmalıdır.")
    if E > 1.0:
        raise MechanicalDesignError("Kaynak/ek verimi (E) 1.0 değerini aşamaz.")
    if CA < 0:
        raise MechanicalDesignError("Korozyon payı (CA) negatif olamaz.")
    d_c = d + 2.0 * CA
    bolt_term = (1.9 * bolt_load_n * gasket_arm_m / (S * E * d_c**3)) if (bolt_load_n > 0 and gasket_arm_m > 0) else 0.0
    return d_c * ((C * P) / (S * E) + bolt_term) ** 0.5 + CA


def tema_min_shell_thickness(D_shell: float, tema_class: str = "R") -> float:
    """TEMA Tablo R-3.13 / CB-3.13 karbon çelik gövde mutlak minimum et kalınlığı [m]."""
    d_mm = D_shell * 1000.0
    is_r = tema_class.upper().startswith("R")
    if d_mm <= 203.0:
        return 0.00711  # Sch 40 (6-8 in)
    elif d_mm <= 254.0:
        return 0.00780  # Sch 30 (10 in)
    elif d_mm <= 305.0:
        return 0.00838  # Sch 30 (12 in)
    elif d_mm <= 737.0:
        return 0.0095 if is_r else 0.0079
    elif d_mm <= 965.0:
        return 0.0111 if is_r else 0.0095
    elif d_mm <= 1524.0:
        return 0.0127 if is_r else 0.0111
    else:
        return 0.0127


def external_pressure_thickness(
    P_ext: float, D_i: float, L: float, S: float, CA: float = 0.0, E: float = 2.0e11
) -> float:
    """Dış basınç (vakum) altındaki silindirik gövdenin en küçük et kalınlığı [m], UG-28 ön kontrolü.

    UG-28 malzeme grafiği yerine onun elastik kısmını veren Windenburg-Trilling denklemi (3 kat güvenlik) kullanılır.
    Grafiğin akma kısmı B ≤ 0.75·S sınırıyla temsil edilir. *L*: rijitleştirici halkalar arası desteksiz boy [m].
    """
    if P_ext <= 0 or D_i <= 0 or L <= 0 or S <= 0:
        raise MechanicalDesignError("Dış basınç girdileri pozitif olmalıdır.")
    if CA < 0:
        raise MechanicalDesignError("Korozyon payı (CA) negatif olamaz.")

    def allowable(t: float) -> float:
        d_o = D_i + 2.0 * (t + CA)
        ratio = t / d_o
        length = L / d_o - 0.45 * ratio**0.5
        short = 2.42 * E / (1.0 - 0.3**2) ** 0.75 * ratio**2.5 / length if length > 0 else float("inf")
        elastic = max(short, 2.0 * E / (1.0 - 0.3**2) * ratio**3) / 3.0
        return min(elastic, 4.0 * (0.75 * S) * ratio / 3.0)

    lo, hi = 0.0, D_i / 2.0
    if allowable(hi) < P_ext:
        raise MechanicalDesignError("Dış basınç bu gövde için çok yüksek.")
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        lo, hi = (lo, mid) if allowable(mid) >= P_ext else (mid, hi)
    return hi + CA


def hydrostatic_test_pressure(
    MAWP: float,
    S_test: float = 1.0,
    S_design: float = 1.0,
    factor: float = ASME_HYDROSTATIC_TEST_FACTOR,
) -> float:
    """ASME UG-99(b) hidrostatik test basıncı [Pa] = factor × MAWP × (S_test / S_design)."""
    if MAWP <= 0 or S_test <= 0 or S_design <= 0:
        raise MechanicalDesignError("MAWP ve gerilme değerleri pozitif olmalıdır.")
    if factor <= 1.0:
        raise MechanicalDesignError("Hidrostatik test faktörü 1.0'dan büyük olmalıdır.")
    stress_ratio = max(1.0, S_test / S_design)
    return factor * MAWP * stress_ratio


def api661_face_velocity_check(v_face: float) -> tuple[bool, float]:
    """API 661 maksimum hava yüzey hızı kontrolü [m/s] (limit 3.5 m/s)."""
    if v_face < 0:
        raise MechanicalDesignError("Yüzey hızı (v_face) negatif olamaz.")
    return v_face <= API661_FACE_VELOCITY_LIMIT, API661_FACE_VELOCITY_LIMIT


def api661_tip_speed_check(v_tip: float) -> tuple[bool, float]:
    """API 661 fan kanat ucu hızı kontrolü [m/s] (limit 60 m/s)."""
    if v_tip < 0:
        raise MechanicalDesignError("Kanat ucu hızı (v_tip) negatif olamaz.")
    return v_tip <= API661_TIP_SPEED_LIMIT, API661_TIP_SPEED_LIMIT


def api661_fan_coverage_check(
    fan_diameter: float,
    num_fans: int,
    bundle_width: float,
    bundle_length: float,
) -> tuple[bool, float, float]:
    """API 661 Madde 7.2.8.2 fan yüzey kaplama oranı kontrolü (Afan/Aface ≥ 0.40)."""
    if fan_diameter <= 0 or num_fans <= 0 or bundle_width <= 0 or bundle_length <= 0:
        raise MechanicalDesignError("Fan ve demet boyutları pozitif olmalıdır.")
    a_fans = num_fans * (math.pi * fan_diameter**2 / 4.0)
    a_face = bundle_width * bundle_length
    coverage = a_fans / max(1e-6, a_face)
    return coverage >= 0.40, coverage, 0.40


def api661_noise_level(
    tip_speed: float,
    fan_power_kw: float,
    distance_m: float = 1.0,
    num_fans: int = 1,
) -> tuple[float, float]:
    """API 661 / GPSA tahmini ses seviyesi (PWL ve SPL [dBA]).

    Not: *fan_power_kw* tek fan başına mil fren gücüdür (BHP per fan).
    GPSA Ch. 10 SI sabiti: 56 + 30·log10(0.19685) + 10·log10(1.34102) ≈ 36.1.
    """
    if tip_speed <= 0 or fan_power_kw <= 0:
        return 0.0, 0.0
    n_fans = max(1, int(num_fans))
    pwl = (
        36.1
        + 10.0 * math.log10(max(0.1, fan_power_kw))
        + 30.0 * math.log10(max(1.0, tip_speed))
        + 10.0 * math.log10(n_fans)
    )
    dist = max(0.5, distance_m)
    spl = pwl - 10.0 * math.log10(max(1.0, 2.0 * math.pi * dist**2))
    return pwl, spl


def api661_fan_power_check(
    v_air_m3_s: float,
    dp_static_pa: float,
    fan_efficiency: float = 0.65,
    drive_efficiency: float = 0.95,
    num_fans: int = 1,
    fan_diameter: float = 0.0,
    rho_air: float = 1.15,
    t_design_c: float = 30.0,
    t_ambient_min_c: float | None = None,
) -> dict[str, float]:
    """API 661 / GPSA hava soğutmalı eşanjör fan aerodinamik güç ve motor seçim hesabı.

    API 661 Madde 7.2.3 uyarınca motor anma gücü mil fren gücünün (BHP) en az %110'u olmalıdır.
    *t_ambient_min_c* verilirse soğuk ortam hava yoğunluğu artışı için BHP de kontrol edilir.
    """
    if v_air_m3_s <= 0 or dp_static_pa <= 0 or fan_efficiency <= 0 or drive_efficiency <= 0:
        raise MechanicalDesignError("API 661 fan aerodinamik girdileri pozitif olmalıdır.")
    n_fans = max(1, int(num_fans))
    dp_dyn = 0.0
    if fan_diameter > 0 and rho_air > 0:
        a_fans = n_fans * (math.pi * fan_diameter**2 / 4.0)
        dp_dyn = 0.5 * rho_air * (v_air_m3_s / max(1e-6, a_fans)) ** 2
    p_air_w = v_air_m3_s * (dp_static_pa + dp_dyn)
    bhp_w = p_air_w / (fan_efficiency * drive_efficiency)
    bhp_kw = bhp_w / 1000.0
    per_fan_bhp_kw = bhp_kw / n_fans
    cold_ambient_bhp_kw = bhp_kw
    if t_ambient_min_c is not None and t_ambient_min_c < t_design_c:
        cold_ambient_bhp_kw = bhp_kw * (t_design_c + 273.15) / max(1.0, t_ambient_min_c + 273.15)
    motor_kw = max(bhp_kw * 1.10, cold_ambient_bhp_kw)
    return {
        "air_power_kw": p_air_w / 1000.0,
        "fan_brake_power_kw": bhp_kw,
        "per_fan_brake_power_kw": per_fan_bhp_kw,
        "cold_ambient_bhp_kw": cold_ambient_bhp_kw,
        "fan_electrical_power_kw": bhp_kw / 0.92,
        "recommended_motor_kw": motor_kw,
    }


def tema_fiv_analysis(
    D_o: float,
    t_wall: float,
    L_b: float,
    pitch: float,
    v_cross: float,
    rho_shell: float,
    rho_tube: float = 1000.0,
    rho_metal: float = 7850.0,
    E_modulus: float = 2.0e11,
    c_sonic: float | None = None,
    D_shell: float | None = None,
    delta_0: float | None = None,
) -> dict:
    """TEMA Bölüm 5 Akış Kaynaklı Titreşim (FIV) analizi."""
    if D_o <= 0 or t_wall <= 0 or L_b <= 0 or pitch <= D_o or rho_shell <= 0:
        raise MechanicalDesignError("TEMA FIV girdileri pozitif ve tutarlı olmalıdır.")
    D_i = max(1e-4, D_o - 2.0 * t_wall)
    I_tube = (math.pi / 64.0) * (D_o**4 - D_i**4)
    m_tube = rho_metal * (math.pi / 4.0) * (D_o**2 - D_i**2)
    m_fluid_in = rho_tube * (math.pi / 4.0) * (D_i**2)
    p_ratio = pitch / D_o
    # Pettigrew/Chen confinement ratio for hydrodynamic added mass
    d_e_ratio = (0.96 + 0.50 * p_ratio) * p_ratio
    c_m = min(5.0, max(1.0, (d_e_ratio**2 + 1.0) / max(1e-4, d_e_ratio**2 - 1.0)))
    m_hydro = c_m * rho_shell * (math.pi / 4.0) * (D_o**2)
    m_e = m_tube + m_fluid_in + m_hydro

    c_n = 1.57  # Basit mesnetli açıklık
    fn = (c_n / (L_b**2)) * math.sqrt(max(1e-6, E_modulus * I_tube / max(1e-6, m_e)))
    # Pitch-ratio-dependent bundle Strouhal number (Fitz-Hugh/Chen approx: ~0.45 at P/Do=1.25 -> 0.22 at >=2.0)
    st = max(0.22, min(0.50, 0.22 + 0.23 * max(0.0, (2.0 - p_ratio) / 0.75)))
    fv = (st * max(0.0, v_cross)) / D_o if D_o > 0 else 0.0

    freq_ratio = fv / max(1e-6, fn)
    vortex_resonance_risk = freq_ratio >= 0.8

    beta = 3.0
    damping = float(delta_0) if delta_0 is not None else (0.02 if rho_shell < 100.0 else 0.05)
    v_crit = beta * fn * D_o * math.sqrt(max(1e-6, m_e * damping / max(1e-6, rho_shell * D_o**2)))
    instability_ratio = v_cross / max(1e-6, v_crit)
    fluidelastic_risk = instability_ratio >= 1.0

    acoustic_risk = False
    fa = None
    if c_sonic and D_shell and D_shell > 0 and c_sonic > 0:
        fa = c_sonic / (2.0 * D_shell)
        if 0.8 <= (fv / max(1e-6, fa)) <= 1.2:
            acoustic_risk = True

    return {
        "f_n": fn,
        "f_v": fv,
        "freq_ratio": freq_ratio,
        "vortex_resonance_risk": vortex_resonance_risk,
        "v_crit": v_crit,
        "instability_ratio": instability_ratio,
        "fluidelastic_risk": fluidelastic_risk,
        "f_a": fa,
        "acoustic_risk": acoustic_risk,
        "m_e": m_e,
    }


def mechanical_design_report(geom: dict) -> list[dict]:
    """Geometri/hesap girdilerinden mekanik tasarım rapor satırlarını üretir.

    Her satır: {"label", "value", "status", "ok"} biçimindedir.
    Tasarım basıncı/temperature girilmediyse boş liste döner.
    """
    design_pressure = float(geom.get("design_pressure", 0.0) or 0.0)  # Pa (gauge)
    rows: list[dict] = []

    design_stress = float(geom.get("design_stress", 0.0) or 0.0)
    if design_stress <= 0:
        design_stress = ASME_DEFAULT_DESIGN_STRESS
    joint_eff = float(geom.get("joint_efficiency", 0.0) or 0.0)
    if joint_eff <= 0:
        joint_eff = ASME_DEFAULT_JOINT_EFFICIENCY
    raw_ca = geom.get("corrosion_allowance")
    ca = ASME_DEFAULT_CORROSION_ALLOWANCE if raw_ca is None else float(raw_ca)
    if ca < 0:
        ca = ASME_DEFAULT_CORROSION_ALLOWANCE

    R_shell = float(geom.get("D_shell", 0.0) or 0.0) / 2.0
    D_o = float(geom.get("D_o", 0.0) or 0.0)
    pitch = float(geom.get("pitch", 0.0) or 0.0)
    if pitch <= 0 and D_o > 0:
        pitch = D_o * 1.25  # TEMA default pitch assumption

    if design_pressure > 0 and R_shell > 0:
        try:
            t_shell = asme_wall_thickness(design_pressure, R_shell, design_stress, joint_eff, ca)
            test_stress = float(geom.get("test_stress", 0.0) or 0.0)
            p_hydro = hydrostatic_test_pressure(design_pressure, test_stress or design_stress, design_stress)
            t_tema_shell = tema_min_shell_thickness(R_shell * 2.0, geom.get("tema_class", "R"))
            rows.append(
                {
                    "label": "Gövde min. et kalınlığı (ASME UG-27)",
                    "value": f"{t_shell * 1000:.2f} mm",
                    "status": "ok",
                    "ok": True,
                }
            )
            rows.append(
                {
                    "label": "TEMA min. gövde et kalınlığı (Tablo RCB-3.13)",
                    "value": f"{t_tema_shell * 1000:.2f} mm",
                    "status": "ok",
                    "ok": True,
                }
            )
            rows.append(
                {
                    "label": "Hidrostatik test basıncı (1.3×MAWP×S_test/S)",
                    "value": f"{p_hydro / 1e6:.2f} MPa"
                    + ("" if test_stress else " (test gerilmesi girilmedi, oran 1 alındı)"),
                    "status": "ok",
                    "ok": True,
                }
            )

            shell_length = float(geom.get("L", 0.0) or 0.0)
            if shell_length > 0:
                e_shell, _ = _tube_material_props(geom.get("shell_material"))
                t_vacuum = external_pressure_thickness(
                    101325.0, R_shell * 2.0, shell_length, design_stress, ca, E=e_shell
                )
                t_net_vac = max(1e-6, t_vacuum - ca)
                strain_a = 1.5 * 101325.0 * (R_shell * 2.0 + 2.0 * t_vacuum) / max(1.0, e_shell * t_net_vac)
                vac_status = (
                    "UYARI: inelastik burkulma bölgesi (ASME Sec II Part D Subpart 3 doğrulaması önerilir)"
                    if strain_a > 0.0005
                    else "ok"
                )
                rows.append(
                    {
                        "label": "Tam vakum için gövde min. et kalınlığı (UG-28 ön kontrol)",
                        "value": f"{t_vacuum * 1000:.2f} mm (halkasız, L={shell_length:.2f} m)",
                        "status": vac_status,
                        "ok": True,
                    }
                )

            if D_o > 0 and pitch > D_o:
                t_ts = tema_tubesheet_thickness(
                    design_pressure,
                    R_shell * 2.0,
                    design_stress,
                    pitch,
                    D_o,
                    ca,
                    tema_class=geom.get("tema_class", "R"),
                )
                rows.append(
                    {
                        "label": "Tüp aynası min. kalınlığı (TEMA RCB-7)",
                        "value": f"{t_ts * 1000:.2f} mm",
                        "status": "ok",
                        "ok": True,
                    }
                )

            t_ellip = asme_formed_head_thickness(
                design_pressure, R_shell * 2.0, design_stress, joint_eff, ca, head_type="2:1_ellipsoidal"
            )
            head_thin = (t_ellip - ca) / max(1e-6, R_shell * 2.0) < 0.002
            rows.append(
                {
                    "label": "2:1 Elipsoidal kafa min. kalınlığı (ASME UG-32(d))",
                    "value": f"{t_ellip * 1000:.2f} mm",
                    "status": "UYARI: ince kafa (t/D < 0.002), Ek 1-4(f) burkulma kontrolü önerilir"
                    if head_thin
                    else "ok",
                    "ok": True,
                }
            )

            t_cover = asme_flat_cover_thickness(design_pressure, R_shell * 2.0, design_stress, joint_eff, ca)
            rows.append(
                {
                    "label": "Kanal kapağı min. kalınlığı (ASME UG-34, cıvata momenti hariç alt sınır)",
                    "value": f"{t_cover * 1000:.2f} mm",
                    "status": "ok",
                    "ok": True,
                }
            )
        except MechanicalDesignError as exc:
            rows.append({"label": "Gövde et kalınlığı", "value": "—", "status": f"HATA: {exc}", "ok": False})

    if design_pressure > 0 and D_o > 0:
        R_tube_o = D_o / 2.0
        try:
            # TEMA RCB-1.511: Borularda korozyon payı aranmaz (CA = 0.0). Boru dış çapına göre ASME formülü.
            t_tube = asme_wall_thickness(
                design_pressure, R_tube_o, design_stress, joint_eff, CA=0.0, use_outer_radius=True
            )
            D_i_val = float(geom.get("D_i", 0.0) or 0.0)
            span_val = 2.0 * float(geom.get("baffle_spacing", 0.0) or 0.0) or float(geom.get("L", 0.0) or 0.0)
            t_tube_ext = 0.0
            tube_ext_err: str | None = None
            if span_val > 0 and D_i_val > 0:
                try:
                    e_mat, _ = _tube_material_props(geom.get("tube_material"))
                    t_tube_ext = external_pressure_thickness(
                        design_pressure, D_i_val, span_val, design_stress, CA=0.0, E=e_mat
                    )
                except MechanicalDesignError as exc:
                    tube_ext_err = str(exc)
            t_req = max(t_tube, t_tube_ext)
            t_actual = (D_o - D_i_val) / 2.0 if D_i_val > 0 else None
            tube_ok = tube_ext_err is None and (t_actual is None or t_actual >= t_req)
            if tube_ext_err is not None:
                tube_status = f"YETERSİZ: boru dış basınç (UG-28) burkulma sınırı aşıldı ({tube_ext_err})"
            elif tube_ok:
                tube_status = "ok"
            else:
                tube_status = "YETERSİZ: boru et kalınlığı tasarım basıncını karşılamıyor"
            rows.append(
                {
                    "label": "Boru min. et kalınlığı (ASME UG-27/UG-28, CA=0)",
                    "value": f"{t_req * 1000:.2f} mm"
                    + (f" (mevcut {t_actual * 1000:.2f} mm)" if t_actual is not None else ""),
                    "status": tube_status,
                    "ok": tube_ok,
                }
            )
        except MechanicalDesignError as exc:
            rows.append({"label": "Boru et kalınlığı", "value": "—", "status": f"HATA: {exc}", "ok": False})

    # TEMA FIV akış kaynaklı titreşim kontrolü
    v_cross = float(geom.get("v_cross", 0.0) or 0.0)
    L_b = float(geom.get("baffle_spacing", 0.0) or 0.0)
    t_wall = float(geom.get("t_wall", 0.0) or ((D_o - float(geom.get("D_i", 0.0) or 0.0)) / 2.0 if D_o > 0 else 0.0))
    rho_shell = float(geom.get("rho_shell", 0.0) or 0.0)
    if v_cross > 0 and L_b > 0 and t_wall > 0 and D_o > 0 and rho_shell > 0 and pitch > D_o:
        try:
            c_sonic = float(geom.get("c_sonic", 0.0) or 0.0)
            d_shell_val = R_shell * 2.0
            e_mat, rho_mat = _tube_material_props(geom.get("tube_material"))
            fiv = tema_fiv_analysis(
                D_o=D_o,
                t_wall=t_wall,
                L_b=2.0 * L_b,  # pencere boruları her iki şaşırtmadan yalnızca birinde mesnetlidir
                pitch=pitch,
                v_cross=v_cross,
                rho_shell=rho_shell,
                rho_tube=float(geom.get("rho_tube", 1000.0) or 1000.0),
                rho_metal=rho_mat,
                E_modulus=e_mat,
                c_sonic=c_sonic if c_sonic > 0 else None,
                D_shell=d_shell_val if d_shell_val > 0 else None,
            )
            fn = fiv["f_n"]
            fv = fiv["f_v"]
            vcrit = fiv["v_crit"]
            v_ok = not fiv["vortex_resonance_risk"]
            fei_ok = not fiv["fluidelastic_risk"]
            freq_ratio = fv / fn if fn > 0 else 0.0
            if v_ok:
                v_status = "OK"
            elif freq_ratio <= 1.2:
                v_status = "UYARI: Rezonans Riski (0.8 ≤ fv/fn ≤ 1.2)"
            else:
                v_status = f"UYARI: Kısmi Yük Rezonans Riski (fv/fn = {freq_ratio:.2f} > 1.2)"
            rows.append(
                {
                    "label": "TEMA Doğal Frekans (fn, 2B açıklık) / Girdap Frekansı (fv)",
                    "value": f"{fn:.1f} Hz / {fv:.1f} Hz",
                    "status": v_status,
                    "ok": v_ok,
                }
            )
            rows.append(
                {
                    "label": "TEMA Akışkan-Elastik Kararsızlık (v/vcrit < 1)",
                    "value": f"{v_cross:.2f} m/s (vcrit={vcrit:.2f} m/s)",
                    "status": "OK" if fei_ok else "AŞIM: Dinamik Kararsızlık Riski!",
                    "ok": fei_ok,
                }
            )
            if fiv.get("f_a") is not None:
                fa = fiv["f_a"]
                ac_ok = not fiv["acoustic_risk"]
                rows.append(
                    {
                        "label": "TEMA Akustik Rezonans (fa) / Girdap Frekansı (fv)",
                        "value": f"{fa:.1f} Hz / {fv:.1f} Hz",
                        "status": "OK" if ac_ok else "UYARI: Akustik Rezonans Riski (0.8 < fv/fa < 1.2)",
                        "ok": ac_ok,
                    }
                )
        except Exception as exc:
            rows.append({"label": "TEMA Titreşim Analizi", "value": "—", "status": f"HATA: {exc}", "ok": False})

    # TEMA maksimum desteklenmeyen boru açıklığı (çelik ≤ 60·Do, demir dışı ≤ 52·Do)
    if L_b > 0 and D_o > 0:
        span_ratio = (2.0 * L_b) / D_o
        is_nonferrous = any(
            k in str(geom.get("tube_material", "") or "").lower()
            for k in ("alüminyum", "aluminyum", "bakır", "bakir", "titanyum", "pirinç", "pirinc")
        )
        max_span = 52.0 if is_nonferrous else MAX_UNSUPPORTED_SPAN_FACTOR
        span_ok = span_ratio <= max_span
        rows.append(
            {
                "label": "TEMA Desteklenmeyen Boru Açıklığı (2·Lb/Do)",
                "value": f"{span_ratio:.1f} (limit ≤ {max_span:.0f})",
                "status": "OK" if span_ok else f"AŞIM: Desteklenmeyen açıklık sınırı aşıldı ({span_ratio:.1f})",
                "ok": span_ok,
            }
        )

    # TEMA RCB-4.62 giriş nozulu çarpma kontrolü (ρ·v²)
    v_nozzle = float(geom.get("v_nozzle", 0.0) or 0.0)
    if rho_shell > 0 and v_nozzle > 0:
        rho_v2 = rho_shell * (v_nozzle**2)
        is_erosive = bool(geom.get("is_two_phase") or geom.get("is_erosive"))
        rho_v2_lim = TEMA_RHO_V2_LIMIT_EROSIVE if is_erosive else TEMA_RHO_V2_LIMIT_STANDARD
        imp_ok = rho_v2 <= rho_v2_lim
        rows.append(
            {
                "label": "TEMA RCB-4.62 Giriş Nozulu Çarpma (ρ·v²)",
                "value": f"{rho_v2:.0f} kg/(m·s²) (limit ≤ {rho_v2_lim:.0f})",
                "status": "OK" if imp_ok else "UYARI: Çarpma plakası (impingement plate) gerekli",
                "ok": imp_ok,
            }
        )

    # API 661 ACHE — fan / hava soğutmalı kontrolleri
    v_face = float(geom.get("api_face_velocity", 0.0) or 0.0)
    v_tip = float(geom.get("api_tip_speed", 0.0) or 0.0)
    rho_shell_val = float(geom.get("rho_shell", 0.0) or 0.0)
    t_shell_in = geom.get("T_shell_in", geom.get("T_hot_in"))
    is_ache_service = bool(geom.get("is_ache", False)) or (
        float(t_shell_in) <= 120.0 if t_shell_in is not None else (rho_shell_val <= 0.0 or rho_shell_val >= 0.8)
    )
    if v_face > 0 and is_ache_service:
        ok, lim = api661_face_velocity_check(v_face)
        rows.append(
            {
                "label": f"API 661 hava yüzey hızı (≤ {lim} m/s)",
                "value": f"{v_face:.2f} m/s",
                "status": "OK" if ok else f"AŞIM: {v_face:.2f} > {lim} m/s",
                "ok": ok,
            }
        )
    if v_tip > 0:
        ok, lim = api661_tip_speed_check(v_tip)
        rows.append(
            {
                "label": f"API 661 fan kanat ucu hızı (≤ {lim} m/s)",
                "value": f"{v_tip:.2f} m/s",
                "status": "OK" if ok else f"AŞIM: {v_tip:.2f} > {lim} m/s",
                "ok": ok,
            }
        )
    d_fan = float(geom.get("fan_diameter", 0.0) or 0.0)
    n_fans = int(geom.get("num_fans", 0) or 0)
    w_bundle = float(geom.get("bundle_width", 0.0) or 0.0)
    l_bundle = float(geom.get("bundle_length", 0.0) or 0.0)
    if d_fan > 0 and n_fans > 0 and w_bundle > 0 and l_bundle > 0:
        try:
            cov_ok, cov_val, cov_lim = api661_fan_coverage_check(d_fan, n_fans, w_bundle, l_bundle)
            rows.append(
                {
                    "label": f"API 661 Fan Kaplama Oranı (Afan/Aface ≥ {cov_lim:.0%})",
                    "value": f"{cov_val:.1%}",
                    "status": "OK" if cov_ok else f"YETERSİZ: {cov_val:.1%} < {cov_lim:.0%}",
                    "ok": cov_ok,
                }
            )
        except Exception as exc:
            rows.append({"label": "API 661 Fan Kaplama", "value": "—", "status": f"HATA: {exc}", "ok": False})

    # Run fan power check before noise so missing fan_power_kw falls back to per-fan BHP (no double-counting)
    v_air_m3_s = float(geom.get("v_air_m3_s", 0.0) or 0.0)
    dp_fan_pa = float(geom.get("dp_acc_fan_pa", geom.get("dp_static_pa", 0.0)) or 0.0)
    fan_res: dict[str, float] | None = None
    if v_air_m3_s > 0 and dp_fan_pa > 0:
        try:
            fan_res = api661_fan_power_check(
                v_air_m3_s=v_air_m3_s,
                dp_static_pa=dp_fan_pa,
                fan_efficiency=float(geom.get("eta_fan", 0.65) or 0.65),
                num_fans=max(1, n_fans),
                fan_diameter=d_fan,
                rho_air=float(geom.get("rho_shell", 1.15) or 1.15),
                t_design_c=float(geom.get("t_design_c", 30.0) or 30.0),
                t_ambient_min_c=geom.get("t_ambient_min_c"),
            )
            rows.append(
                {
                    "label": "API 661 Fan Mil Gücü (BHP) / Önerilen Motor",
                    "value": f"{fan_res['fan_brake_power_kw']:.1f} kW (Motor ≥ {fan_res['recommended_motor_kw']:.1f} kW)",
                    "status": "OK (API 661 %110 Motor Emniyeti Dahil)",
                    "ok": True,
                }
            )
        except Exception as exc:
            rows.append({"label": "API 661 Fan Gücü", "value": "—", "status": f"HATA: {exc}", "ok": False})

    p_fan_kw = float(geom.get("fan_power_kw", 0.0) or 0.0)
    if p_fan_kw <= 0 and fan_res is not None:
        p_fan_kw = fan_res["per_fan_brake_power_kw"]
    if v_tip > 0 and p_fan_kw > 0:
        try:
            pwl, spl = api661_noise_level(
                v_tip,
                p_fan_kw,
                float(geom.get("noise_distance_m", 1.0) or 1.0),
                num_fans=max(1, n_fans),
            )
            rows.append(
                {
                    "label": "API 661 / GPSA Tahmini Gürültü (SPL @ 1m)",
                    "value": f"{spl:.1f} dB(A) (PWL={pwl:.1f})",
                    "status": "OK" if spl <= 85.0 else f"YÜKSEK: {spl:.1f} > 85 dB(A)",
                    "ok": spl <= 85.0,
                }
            )
        except Exception as exc:
            rows.append({"label": "API 661 Gürültü", "value": "—", "status": f"HATA: {exc}", "ok": False})
    return rows
