from __future__ import annotations

import logging
import warnings
from typing import Any

import matplotlib.patches as patches
import numpy as np
import scipy.optimize as opt
from matplotlib.figure import Figure

logger = logging.getLogger(__name__)

ht: Any = None
try:
    import ht

    HT_AVAILABLE = True
except ImportError:
    HT_AVAILABLE = False

from correlations import _bowman_lmtd_factor
from plot_theme import PALETTE, SCHEMATIC_SIZE, TEMP_PROFILE_SIZE, apply_theme
from standards import API661_FIN_TYPES

apply_theme()
from exceptions import (
    ConvergenceError,
    FluidPropertyError,
    InvalidExchangerTypeError,
    InvalidFlowTypeError,
    InvalidGeometryError,
    InvalidInputError,
    MissingDependencyError,
    TemperatureCrossError,
)
from helpers import _append_unique, _append_warning, _is_finite, _require_positive

try:
    import CoolProp.CoolProp as CP

    COOLPROP_AVAILABLE = True
except ImportError:
    COOLPROP_AVAILABLE = False

try:
    from thermo import Chemical

    THERMO_AVAILABLE = True
except ImportError:
    THERMO_AVAILABLE = False

try:
    import fluids
    import fluids.core as fluids_core

    FLUIDS_AVAILABLE = True
except ImportError:
    FLUIDS_AVAILABLE = False

try:
    from iapws import IAPWS97

    IAPWS_AVAILABLE = True
except ImportError:
    IAPWS_AVAILABLE = False

import contextlib

from config import (
    BRIGGS_YOUNG_RE_RANGE,
    ENERGY_BALANCE_WARNING_FRACTION,
    EXCHANGER_ALLOWED_FLOWS,
    EXCHANGER_F_METHOD,
    EXCHANGER_TYPE_DOUBLE,
    EXCHANGER_TYPE_FINNED,
    EXCHANGER_TYPE_SHELL,
    EXCHANGER_TYPES,
    FAN_EFFICIENCY,
    GNIELINSKI_PR_RANGE,
    LAMINAR_ENTRANCE_MODEL,
    LOCAL_LOSS_VELOCITY_HEADS_PER_PASS,
    MAX_UNSUPPORTED_SPAN_FACTOR,
    PUMP_EFFICIENCY,
    SHELL_NOZZLE_COUNT,
    SHELL_NOZZLE_VELOCITY_HEADS,
    SIEDER_TATE_CORRECTION,
    SIEDER_TATE_ITERATIONS,
    SUPPORTED_FLOW_TYPES,
    TEMA_RHO_V2_LIMIT,
    TEMA_RHO_V2_LIMIT_EROSIVE,
    TUBE_WALL_ROUGHNESS,
    USE_BELL_DELAWARE,
)

SUPPORTED_FLOW_TYPES = SUPPORTED_FLOW_TYPES
SUPPORTED_EXCHANGER_TYPES = set(EXCHANGER_TYPES.keys())
ENERGY_BALANCE_WARNING_FRACTION = ENERGY_BALANCE_WARNING_FRACTION
CHEDL_NAME_MAP = {
    "Air": "air",
    "CO2": "CO2",
    "INCOMP::T66": None,
    "INCOMP::TVP1": None,
    "INCOMP::DowJ": None,
    "INCOMP::DowQ": None,
    "INCOMP::PNF": None,
    "INCOMP::S800": None,
}


def _properties_from_chedl(
    name: str, calc_temp_c: float, pressure: float
) -> tuple[float, float, float | None, float | None]:
    if not THERMO_AVAILABLE:
        raise MissingDependencyError("thermo kütüphanesi bulunamadı.")
    T_K = calc_temp_c + 273.15
    chedl_name = CHEDL_NAME_MAP.get(name, name)
    if chedl_name is None:
        raise FluidPropertyError(f"'{name}' ChEDL/thermo tarafında desteklenmiyor.")
    if chedl_name == "air":
        from thermo import Mixture

        mix = Mixture(
            IDs=["nitrogen", "oxygen", "argon", "carbon dioxide"],
            zs=[0.78084, 0.20946, 0.00934, 0.00036],
            T=T_K,
            P=pressure,
        )
        return mix.Cp, mix.rho, mix.mu, mix.k
    chem = Chemical(chedl_name, T=T_K, P=pressure)
    return chem.Cp, chem.rho, chem.mu, chem.k


def _properties_from_iapws(calc_temp_c: float, pressure: float) -> tuple[float, float, float | None, float | None]:
    if not IAPWS_AVAILABLE:
        raise MissingDependencyError("iapws kütüphanesi bulunamadı. pip install iapws")
    T_K = calc_temp_c + 273.15
    P_MPa = pressure / 1e6
    steam = IAPWS97(T=T_K, P=P_MPa)
    cp = steam.cp  # kJ/kgK -> J/kgK (iapws returns in kJ)
    cp *= 1000.0
    rho = 1.0 / steam.v
    # IAPWS-IF97 does not provide mu/k natively; use IAPWS supplementary release if available
    mu = None
    k = None
    try:
        transp = IAPWS97(T=T_K, P=P_MPa)
        mu = getattr(transp, "mu", None)
        k = getattr(transp, "k", None)
    except Exception:
        mu = None
        k = None
    # Fallback: use CoolProp for transport properties if IAPWS transport unavailable
    if mu is None and COOLPROP_AVAILABLE:
        with contextlib.suppress(Exception):
            mu = CP.PropsSI("V", "T", T_K, "P", pressure, "Water")
    if k is None and COOLPROP_AVAILABLE:
        with contextlib.suppress(Exception):
            k = CP.PropsSI("L", "T", T_K, "P", pressure, "Water")
    return cp, rho, mu, k


def _fin_efficiency(
    fin_type: str,
    h_o: float,
    k_fin: float,
    fin_thickness: float,
    fin_height: float,
    D_o: float,
    pitch: float | None = None,
    pitch_parallel: float | None = None,
    staggered: bool = False,
) -> float:
    """Fin efficiency for annular, rectangular or continuous plate fins.

    Annular: Kern-Kraus (ht) -> Bessel-fallback via scipy.
    Rectangular:  tanh(m*L)/(m*L) formula.
    Plate (Schmidt 1949): equivalent annular radius for continuous plate fin on
        round tube, then the same annular efficiency treatment.
    """
    if fin_type == "plate" and pitch is not None and pitch_parallel is not None:
        r_o = D_o / 2.0
        # Schmidt: X_M kısa, X_L uzun kenar (β ≥ 1); şaşırtmalı dizilişte hücre altıgendir
        if staggered:
            x_m, x_l = sorted((pitch / 2.0, np.hypot(pitch / 2.0, pitch_parallel) / 2.0))
            coefficient, offset = 1.27, 0.3
        else:
            x_m, x_l = sorted((pitch / 2.0, pitch_parallel / 2.0))
            coefficient, offset = 1.28, 0.2
        beta = x_l / x_m
        if x_m > 0 and beta > offset:
            r_eq = coefficient * x_m * np.sqrt(beta - offset)
            fin_height = max(r_eq - r_o, 1e-9)
            fin_type = "annular"
    if fin_type == "annular":
        try:
            return ht.fin_efficiency_Kern_Kraus(
                Do=D_o, D_fin=D_o + 2.0 * fin_height, t_fin=fin_thickness, k_fin=k_fin, h=h_o
            )
        except Exception as exc:
            warnings.warn(f"Annular fin Kern-Kraus failed; trying Bessel fallback: {exc}", RuntimeWarning, stacklevel=2)
        try:
            from scipy.special import i0, i1, k0, k1

            r_o = D_o / 2.0
            r_fin = r_o + fin_height
            if r_fin <= r_o:
                return 1.0
            m_fin = np.sqrt(2.0 * h_o / (k_fin * fin_thickness))
            if m_fin <= 0:
                return 1.0
            mr_o = m_fin * r_o
            mr_fin = m_fin * r_fin
            C1 = i1(mr_fin) * k1(mr_o) - k1(mr_fin) * i1(mr_o)
            C2 = i0(mr_o) * k1(mr_fin) + k0(mr_o) * i1(mr_fin)
            if C2 <= 0:
                return 0.5
            eta = (2.0 * r_o / m_fin) * C1 / ((r_fin**2 - r_o**2) * C2)
            return max(0.05, min(1.0, float(eta)))
        except Exception as exc2:
            warnings.warn(
                f"Bessel annular fin fallback failed: {exc2}; using rectangular approx.", RuntimeWarning, stacklevel=2
            )
    m_fin = np.sqrt(2 * h_o / (k_fin * fin_thickness))
    if m_fin * fin_height < 1e-9:
        return 1.0
    return np.tanh(m_fin * fin_height) / (m_fin * fin_height)


def _bundle_diameter(D_shell: float) -> float:
    """Sabit aynalı demetin dış teğet çapı D_otl [m]; gövde-demet çapsal boşluğu 12 mm + 0.005·D_s."""
    return D_shell - (0.012 + 0.005 * D_shell)


def _bell_crossflow_area(D_shell: float, D_o: float, pitch: float, baffle_spacing: float, layout: str = "30") -> float:
    """Gövde ekseninde en dar çapraz akış alanı S_m [m²] (Taborek)."""
    D_otl = _bundle_diameter(D_shell)
    pitch_eff = pitch * {"45": 0.707, "60": 0.866}.get(str(layout).replace("°", "").strip(), 1.0)
    gap = D_shell - D_otl + max(0.0, D_otl - D_o) / pitch_eff * (pitch - D_o)
    return baffle_spacing * gap


def _bell_ideal_nu(Re_cross: float, Pr: float, layout_angle: str = "30") -> float:
    """Layout-aware ideal tube-bank Nusselt number with smooth Re=800..1200 transition."""
    re = max(1.0, float(Re_cross))
    pr_term = max(1e-6, float(Pr)) ** 0.36
    is_inline = str(layout_angle).replace("°", "").strip() == "90"

    def _low(r: float) -> float:
        return (0.9 * (r**0.4) if r < 100.0 else 0.52 * (r**0.5)) * pr_term

    def _high(r: float) -> float:
        if r >= 200000.0:
            return 0.021 * (r**0.84) * pr_term
        # Zukauskas staggered (with (S_T/S_L)^0.2 ≈ 1.03 for 30° triangular) vs inline
        if is_inline:
            return 0.27 * (r**0.63) * pr_term
        st_sl = {"30": 1.155, "60": 2.0, "45": 1.414}.get(str(layout_angle).replace("°", "").strip(), 1.155)
        return 0.35 * (st_sl**0.2) * (r**0.60) * pr_term

    if re <= 800.0:
        return _low(re)
    if re >= 1200.0:
        return _high(re)
    w = (re - 800.0) / 400.0
    return (1.0 - w) * _low(re) + w * _high(re)


def _bell_delaware_shell_dp(
    m_out: float,
    rho: float,
    mu: float,
    D_shell: float,
    D_o: float,
    pitch: float,
    L: float,
    baffle_spacing: float,
    baffle_cut: float,
    layout_angle: str,
    j_factors: dict[str, float],
    tube_count: int = 0,
    shell_passes: int = 1,
) -> float:
    """Bell-Delaware shell-side pressure drop (crossflow + window + end zones, turbulent & laminar)."""
    n_passes = max(1, int(shell_passes))
    bc = max(0.05, min(0.45, float(baffle_cut)))
    S_m = _bell_crossflow_area(D_shell, D_o, pitch, baffle_spacing, layout_angle) / n_passes
    G_c = m_out / max(S_m, 1e-6)
    Re_c = max(1.0, G_c * D_o / max(mu, 1e-12))
    is_inline = str(layout_angle).replace("°", "").strip() == "90"
    p_ratio = pitch / max(D_o, 1e-6)

    def _f_turb(re: float) -> float:
        if is_inline:
            return (0.044 + 0.08 * p_ratio / max(0.1, (p_ratio - 1.0) ** (0.43 + 1.13 / p_ratio))) * (re**-0.15)
        return (0.25 + 0.118 / max(0.1, (p_ratio - 1.0) ** 1.08)) * (re**-0.16)

    f_lam = (35.0 if is_inline else 45.0) / Re_c
    if Re_c < 100.0:
        f_i = f_lam
    elif Re_c > 300.0:
        f_i = _f_turb(Re_c)
    else:
        w = (Re_c - 100.0) / 200.0
        f_i = (1.0 - w) * f_lam + w * _f_turb(Re_c)
    f_i = max(0.05, min(50.0, f_i))

    row_pitch = pitch * {"30": 0.866, "45": 0.707, "60": 0.5}.get(str(layout_angle).replace("°", "").strip(), 1.0)
    N_c = max(1, int(D_shell * (1.0 - 2.0 * bc) / max(row_pitch, 1e-6)))
    N_cw = max(1, int(0.8 * D_shell * bc / max(row_pitch, 1e-6)))
    N_b = max(1, int(L / max(baffle_spacing, 1e-6) - 1))

    dp_bi = 2.0 * f_i * N_c * (G_c**2) / max(rho, 1e-6)
    theta_ds = 2.0 * np.arccos(1.0 - 2.0 * bc)
    S_wg = (D_shell**2 / 8.0) * (theta_ds - np.sin(theta_ds))
    if tube_count > 0:
        D_ctl = max(_bundle_diameter(D_shell) - D_o, 1e-6)
        theta_ctl = 2.0 * np.arccos(min(1.0, D_shell / D_ctl * (1.0 - 2.0 * bc)))
        F_w = (theta_ctl - np.sin(theta_ctl)) / (2.0 * np.pi)
        S_wt = F_w * tube_count * (np.pi * D_o**2 / 4.0)
    else:
        F_w = 0.0
        S_wt = 0.0
    S_w = max(1e-6, (S_wg - S_wt) / n_passes)
    G_w = m_out / np.sqrt(max(S_m * S_w, 1e-12))

    dp_wi_turb = (2.0 + 0.6 * N_cw) * (G_w**2) / (2.0 * max(rho, 1e-6))
    perim_w = (
        np.pi * D_o * max(1, tube_count) * (F_w if tube_count > 0 else 0.0) + D_shell * theta_ds / 2.0
    ) / n_passes
    D_w = max(1e-3, 4.0 * S_w / max(1e-4, perim_w))
    dp_wi_lam = 26.0 * mu * G_w / max(rho, 1e-6) * (
        N_cw / max(pitch - D_o, 1e-4) + baffle_spacing / max(D_w**2, 1e-6)
    ) + (G_w**2) / max(rho, 1e-6)
    if Re_c < 100.0:
        dp_wi = dp_wi_lam
    elif Re_c > 300.0:
        dp_wi = dp_wi_turb
    else:
        w = (Re_c - 100.0) / 200.0
        dp_wi = (1.0 - w) * dp_wi_lam + w * dp_wi_turb

    # Analytical Bell-Delaware hydraulic bypass & leakage factors (R_b, R_l)
    F_bp = float(j_factors.get("F_bp", 0.0))
    r_lm = float(j_factors.get("r_lm", 0.0))
    r_s = float(j_factors.get("r_s", 0.0))
    r_ss = float(j_factors.get("r_ss", 0.0))
    if "F_bp" in j_factors:
        c_bp = 3.7 if Re_c >= 100.0 else 4.5
        R_b = (
            max(0.2, min(1.0, float(np.exp(-c_bp * F_bp * (1.0 - (2.0 * r_ss) ** (1.0 / 3.0)))))) if r_ss < 0.5 else 1.0
        )
    else:
        R_b = max(0.2, min(1.0, j_factors.get("J_b", 1.0) ** 1.5))
    if "r_lm" in j_factors and r_lm > 0.0:
        p_rl = -0.15 * (1.0 + r_s) + 0.8
        R_l = max(0.2, min(1.0, float(np.exp(-1.33 * (1.0 + r_s) * (r_lm**p_rl)))))
    elif "r_lm" in j_factors:
        R_l = 1.0
    else:
        R_l = max(0.2, min(1.0, j_factors.get("J_l", 1.0)))

    dp_single_pass = ((N_b - 1) * dp_bi * R_b + N_b * dp_wi) * R_l + 2.0 * dp_bi * (1.0 + N_cw / max(1, N_c)) * R_b
    return float(n_passes * dp_single_pass)


def _bell_delaware_shell_h(
    Nu_ideal: float,
    k_shell: float,
    D_o: float,
    D_shell: float,
    baffle_cut: float,
    tube_count: int,
    L: float,
    baffle_spacing: float,
    Re_shell: float = 5000.0,
    pitch: float | None = None,
    layout: str = "30",
    shell_passes: int = 1,
) -> tuple[float, dict[str, float]]:
    """Bell-Delaware gövde tarafı film katsayısı: h_o = h_id · J_c · J_l · J_b · J_s · J_r.

    Geometri alanları Taborek bağıntılarıyla, J katsayıları ht kütüphanesindeki Bell eğrileriyle bulunur.
    Boşluklar TEMA ortalamalarıdır; gerçek imalat boşlukları girilmez.
    """
    n_sp = max(1, int(shell_passes))
    h_id = Nu_ideal * k_shell / max(D_o, 1e-9)
    bc = max(0.05, min(0.45, baffle_cut))
    pitch = pitch or 1.25 * D_o
    D_otl = _bundle_diameter(D_shell)
    D_ctl = max(D_otl - D_o, 1e-6)

    # Penceredeki boru kesri F_w ve kesme uçları arasındaki kesir F_c
    theta_ctl = 2.0 * np.arccos(min(1.0, D_shell / D_ctl * (1.0 - 2.0 * bc)))
    F_w = (theta_ctl - np.sin(theta_ctl)) / (2.0 * np.pi)
    J_c = 0.55 + 0.72 * (1.0 - 2.0 * F_w)

    N_b = max(1, int(L / max(baffle_spacing, 1e-9) - 1))
    J_s = float(ht.unequal_baffle_spacing_Bell(baffles=N_b, baffle_spacing=baffle_spacing))

    S_m = _bell_crossflow_area(D_shell, D_o, pitch, baffle_spacing, layout) / n_sp
    row_pitch = pitch * {"30": 0.866, "45": 0.707, "60": 0.5}.get(str(layout).replace("°", "").strip(), 1.0)
    N_c = max(1, int(D_shell * (1.0 - 2.0 * bc) / row_pitch))
    bypass = min(0.7, (baffle_spacing * (D_shell - D_otl) / n_sp) / S_m)
    J_b = float(ht.bundle_bypassing_Bell(bypass_area_fraction=bypass, seal_strips=0, crossflow_rows=N_c))

    # Sızıntı alanları: gövde-şaşırtma (çapsal 3.1 mm + 0.004·D_s) ve boru-delik (çapsal 0.8 mm)
    theta_ds = 2.0 * np.arccos(1.0 - 2.0 * bc)
    S_sb = (np.pi * D_shell * (0.0031 + 0.004 * D_shell) / 2.0 * (1.0 - theta_ds / (2.0 * np.pi))) / n_sp
    S_tb = (np.pi / 4.0 * ((D_o + 0.0008) ** 2 - D_o**2) * tube_count * (1.0 - F_w)) / n_sp
    J_l = float(ht.baffle_leakage_Bell(Ssb=S_sb, Stb=S_tb, Sm=S_m))

    J_r = 1.0
    if Re_shell < 100:
        J_r = float(ht.laminar_correction_Bell(Re=max(1.0, Re_shell), total_row_passes=N_c * (N_b + 1)))

    r_lm = (S_sb + S_tb) / max(S_m, 1e-9)
    r_s = S_sb / max(S_sb + S_tb, 1e-9)
    h_o = h_id * J_c * J_l * J_b * J_s * J_r
    return float(h_o), {
        "J_c": J_c,
        "J_l": J_l,
        "J_b": J_b,
        "J_s": J_s,
        "J_r": J_r,
        "F_bp": bypass,
        "r_lm": r_lm,
        "r_s": r_s,
        "r_ss": 0.0,
    }


class Fluid:
    def __init__(
        self,
        name: str = "Generic",
        cp: float | None = None,
        density: float | None = None,
        mu: float | None = None,
        k_cond: float | None = None,
        is_coolprop: bool = False,
        is_iapws: bool = False,
        calc_temp_c: float | None = None,
        pressure: float = 101325,
        h_fg: float | None = None,
        single_phase: bool = True,
        property_data: dict | None = None,
    ):
        self.name = name
        self.is_coolprop = is_coolprop
        self.is_iapws = is_iapws
        self.pressure = pressure
        self.calc_temp_c = calc_temp_c
        self.mu = mu
        self.k_cond = k_cond
        self.t_crit = None
        self.t_sat_at_p = None
        self.single_phase = single_phase
        self.h_fg = h_fg  # gizli (latent) ısı [J/kg] — iki-faz çözücü için
        self._property_data = property_data

        if is_iapws:
            if calc_temp_c is None:
                raise FluidPropertyError(
                    "IAPWS kullanıldığında referans sıcaklık (calc_temp_c) °C cinsinden girilmelidir."
                )
            self.cp, self.density, self.mu, self.k_cond = _properties_from_iapws(calc_temp_c, pressure)
            self.property_source = "IAPWS-IF97"
            self.t_crit = 373.946
            if IAPWS_AVAILABLE and pressure < 22.064e6:
                try:
                    self.t_sat_at_p = IAPWS97(P=pressure / 1e6, x=0).T - 273.15
                except Exception:
                    self.t_sat_at_p = None
            else:
                self.t_sat_at_p = None

        elif is_coolprop:
            if calc_temp_c is None:
                raise FluidPropertyError(
                    "CoolProp kullanıldığında referans sıcaklık (calc_temp_c) °C cinsinden girilmelidir."
                )
            if not COOLPROP_AVAILABLE:
                self.cp, self.density, self.mu, self.k_cond = _properties_from_chedl(name, calc_temp_c, pressure)
                self.is_coolprop = False
                self.property_source = "ChEDL/thermo"
            else:
                T_K = calc_temp_c + 273.15
                try:
                    self.cp = CP.PropsSI("C", "T", T_K, "P", pressure, name)
                    self.density = CP.PropsSI("D", "T", T_K, "P", pressure, name)
                    # Try fetching viscosity and conductivity
                    try:
                        self.mu = CP.PropsSI("V", "T", T_K, "P", pressure, name)
                        self.k_cond = CP.PropsSI("L", "T", T_K, "P", pressure, name)
                    except ValueError:
                        self.mu = None
                        self.k_cond = None
                    # Phase-change detection for pure fluids
                    try:
                        self.t_crit = CP.PropsSI("Tcrit", "", 0, "", 0, name) - 273.15
                    except (ValueError, Exception):
                        self.t_crit = None
                    try:
                        self.t_sat_at_p = CP.PropsSI("T", "P", pressure, "Q", 0, name) - 273.15
                    except (ValueError, Exception):
                        self.t_sat_at_p = None
                except ValueError:
                    try:
                        incomp_name = name if name.startswith("INCOMP::") else f"INCOMP::{name}"
                        self.cp = CP.PropsSI("C", "T", T_K, "P", pressure, incomp_name)
                        self.density = CP.PropsSI("D", "T", T_K, "P", pressure, incomp_name)
                        try:
                            self.mu = CP.PropsSI("V", "T", T_K, "P", pressure, incomp_name)
                            self.k_cond = CP.PropsSI("L", "T", T_K, "P", pressure, incomp_name)
                        except ValueError:
                            self.mu = None
                            self.k_cond = None
                        self.t_crit = None
                        self.t_sat_at_p = None
                    except ValueError as e:
                        try:
                            self.cp, self.density, self.mu, self.k_cond = _properties_from_chedl(
                                name, calc_temp_c, pressure
                            )
                            self.is_coolprop = False
                            self.property_source = "ChEDL/thermo"
                        except Exception as chedl_exc:
                            raise FluidPropertyError(
                                f"'{name}' CoolProp içerisinde bulunamadı. Hata: {e}. ChEDL/thermo fallback hatası: {chedl_exc}"
                            ) from chedl_exc
        else:
            if cp is None:
                raise FluidPropertyError("Manuel kullanımda cp değeri zorunludur.")
            self.cp = cp
            self.density = density  # type: ignore[assignment]

        self.cp = _require_positive(f"{self.name} cp", self.cp)
        if self.density is not None:
            self.density = _require_positive(f"{self.name} yoğunluk", self.density)
        if self.mu is not None:
            self.mu = _require_positive(f"{self.name} viskozite", self.mu)
        if self.k_cond is not None:
            self.k_cond = _require_positive(f"{self.name} ısıl iletkenlik", self.k_cond)

    def viscosity_at(self, T_c: float) -> float | None:
        """Çeper sıcaklığında viskoziteyi yeniden değerlendirir.

        Sieder-Tate düzeltmesi için kullanılır. Sadece sıcaklık bağımlı kaynağı
        (CoolProp / IAPWS) olan akışkanlarda anlamlıdır; manuel akışkanda μ(T)
        bağımlılığı olmadığından None döner (düzeltme uygulanmaz).
        """
        andrade_a = getattr(self, "mu_andrade_a", None)
        andrade_b = getattr(self, "mu_andrade_b", None)
        if andrade_a is not None and andrade_b is not None:
            t_k = max(1.0, T_c + 273.15)
            return float(np.exp(andrade_a + andrade_b / t_k))
        if self._property_data is not None:
            try:
                from fluids_db import materialize_fluid_data

                val = materialize_fluid_data(self._property_data, T_c).get("mu")
                if val is not None and val > 0:
                    return float(val)
            except Exception:
                pass
        try:
            if self.is_iapws and IAPWS_AVAILABLE:
                mu_val = getattr(IAPWS97(T=T_c + 273.15, P=self.pressure / 1e6), "mu", None)
                if mu_val is not None:
                    return float(mu_val)
                if COOLPROP_AVAILABLE:
                    with contextlib.suppress(Exception):
                        return float(CP.PropsSI("V", "T", T_c + 273.15, "P", self.pressure, "Water"))
            p_fallback = max(101325.0, float(self.pressure or 101325.0))
            cp_name = self.name if self.is_coolprop else (self._property_data or {}).get("coolprop_name")
            if cp_name and COOLPROP_AVAILABLE:
                T_K = T_c + 273.15
                try:
                    return CP.PropsSI("V", "T", T_K, "P", p_fallback, cp_name)
                except Exception:
                    try:
                        incomp_name = cp_name if cp_name.startswith("INCOMP::") else f"INCOMP::{cp_name}"
                        return CP.PropsSI("V", "T", T_K, "P", p_fallback, incomp_name)
                    except Exception:
                        pass
        except Exception:
            return None
        return None

    def cp_at(self, T_c: float) -> float:
        """Sıcaklık T_c [°C] için yerel özgül ısıyı (cp [J/kg.K]) döndürür."""
        if self._property_data is not None:
            try:
                from fluids_db import materialize_fluid_data

                val = materialize_fluid_data(self._property_data, T_c).get("cp")
                if val is not None and val > 0:
                    return float(val)
            except Exception:
                pass
        try:
            if self.is_iapws and IAPWS_AVAILABLE:
                return float(IAPWS97(T=T_c + 273.15, P=self.pressure / 1e6).cp * 1e3)
            p_fallback = max(101325.0, float(self.pressure or 101325.0))
            cp_name = self.name if self.is_coolprop else (self._property_data or {}).get("coolprop_name")
            if cp_name and COOLPROP_AVAILABLE:
                T_K = T_c + 273.15
                try:
                    return float(CP.PropsSI("C", "T", T_K, "P", p_fallback, cp_name))
                except Exception:
                    try:
                        incomp_name = cp_name if cp_name.startswith("INCOMP::") else f"INCOMP::{cp_name}"
                        return float(CP.PropsSI("C", "T", T_K, "P", p_fallback, incomp_name))
                    except Exception:
                        pass
        except Exception:
            pass
        return float(self.cp)


# Yalnızca doyma özellikleri bilinmeyen (elle girilen) akışkanda kullanılır
BOILING_H_REPRESENTATIVE = 3000.0  # W/m²K


def _saturated_properties(fluid: Fluid, T_c: float | None) -> dict[str, float] | None:
    """Saf akışkanın T_c sıcaklığındaki doyma özellikleri; bulunamazsa None."""
    if T_c is None or not COOLPROP_AVAILABLE or not (fluid.is_iapws or fluid.is_coolprop) or "::" in fluid.name:
        return None
    name = "Water" if fluid.is_iapws else fluid.name
    try:
        T_K = T_c + 273.15
        props = {
            key: float(CP.PropsSI(out, "T", T_K, "Q", quality, name))
            for key, out, quality in (
                ("rho_l", "D", 0),
                ("mu_l", "V", 0),
                ("k_l", "L", 0),
                ("cp_l", "C", 0),
                ("rho_v", "D", 1),
                ("p_sat", "P", 0),
                ("sigma", "I", 0),
            )
        }
        props["p_crit"] = float(CP.PropsSI("Pcrit", name))
        props["mw"] = float(CP.PropsSI("M", name)) * 1000.0
        return props
    except ValueError:
        return None


def _flow_boiling_h(flux: float, m_tube: float, D_i: float, sat: dict[str, float]) -> float:
    """Boru içi akışlı kaynama (Liu-Winterton, x = 0.5): h(ΔT_e)·ΔT_e = akı koşulu ikiye bölmeyle çözülür."""

    def h_at(excess: float) -> float:
        return ht.boiling_flow.Liu_Winterton(
            m=m_tube,
            x=0.5,
            D=D_i,
            rhol=sat["rho_l"],
            rhog=sat["rho_v"],
            mul=sat["mu_l"],
            kl=sat["k_l"],
            Cpl=sat["cp_l"],
            MW=sat["mw"],
            P=sat["p_sat"],
            Pc=sat["p_crit"],
            Te=excess,
        )

    lo, hi = 1e-4, 500.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        lo, hi = (lo, mid) if h_at(mid) * mid > flux else (mid, hi)
    return float(h_at(hi))


class FinTubeHeatExchanger:
    def __init__(
        self,
        hot_fluid: Fluid,
        cold_fluid: Fluid,
        U: float,
        A: float,
        flow_type: str = "cross_unmixed",
        exchanger_type: str = "finned_tube",
    ):
        self.hot_fluid = hot_fluid
        self.cold_fluid = cold_fluid
        self.U = _require_positive("U", U)
        self.A = _require_positive("A", A)
        if flow_type not in SUPPORTED_FLOW_TYPES:
            raise InvalidFlowTypeError(f"Desteklenmeyen akış tipi: {flow_type}")
        self.flow_type = flow_type
        if exchanger_type not in SUPPORTED_EXCHANGER_TYPES:
            raise InvalidExchangerTypeError(f"Desteklenmeyen eşanjör tipi: {exchanger_type}")
        self.exchanger_type = exchanger_type
        self.shell_passes: int = 1
        # Boru geçişi varsayılanı yalnızca gövde-boruda 2'dir; diğer tiplerde girilmedikçe tek geçiş
        self.tube_passes: int = 2 if exchanger_type == EXCHANGER_TYPE_SHELL else 1
        self.baffle_cut: float = 0.25
        self.hot_is_tube: bool = False
        # Ayarlanabilir hidrolik verimler (Faz F1) — UI'dan değiştirilebilir
        self.pump_efficiency: float = PUMP_EFFICIENCY
        self.fan_efficiency: float = FAN_EFFICIENCY
        allowed_flows = EXCHANGER_ALLOWED_FLOWS.get(exchanger_type)
        if allowed_flows and flow_type not in allowed_flows:
            raise InvalidFlowTypeError(
                f"'{EXCHANGER_TYPES.get(exchanger_type, exchanger_type)}' için "
                f"izin verilmeyen akış tipi: '{flow_type}'. "
                f"İzin verilen: {', '.join(sorted(allowed_flows))}"
            )

    def _calc_lmtd_F(
        self,
        T_hot_in: float,
        T_cold_in: float,
        T_hot_out: float,
        T_cold_out: float,
        C_h: float,
        C_c: float,
        warnings: list[str] | None = None,
        strict: bool = False,
    ) -> float:
        E = "crossflow" if "cross" in self.flow_type else EXCHANGER_F_METHOD.get(self.exchanger_type, "bowman")
        if E == "unity":
            return 1.0
        elif E == "bowman":
            # Bowman F: N = seri gövde geçiş sayısı. Gövde başına 1 boru geçişi (ör. 1-1 veya 2-2 F-shell) saf counterflow => F=1.
            if self.tube_passes <= max(1, int(getattr(self, "shell_passes", 1))):
                return 1.0
            return _bowman_lmtd_factor(
                T_hot_in,
                T_cold_in,
                T_hot_out,
                T_cold_out,
                C_h,
                C_c,
                N_shell_passes=getattr(self, "shell_passes", 1),
                hot_is_tube=getattr(self, "hot_is_tube", False),
                warnings=warnings,
                strict=strict,
            )
        elif E == "crossflow":
            return self._calc_crossflow_F(T_hot_in, T_cold_in, T_hot_out, T_cold_out, C_h, C_c, warnings, strict=strict)
        return 1.0

    def _calc_crossflow_F(
        self,
        T_hot_in: float,
        T_cold_in: float,
        T_hot_out: float,
        T_cold_out: float,
        C_h: float,
        C_c: float,
        warnings: list[str] | None = None,
        strict: bool = False,
    ) -> float:
        """Cross-flow F-factor derived from ε-NTU relationship: F = NTU_counter / NTU_actual.

        Falls back to F=1.0 for non-cross flow types.
        """
        if "cross" not in self.flow_type:
            return 1.0
        C_min = min(C_h, C_c)
        C_max = max(C_h, C_c)
        Cr = C_min / C_max if C_max > 0 else 0.0
        Q_actual = C_h * (T_hot_in - T_hot_out)
        if Q_actual <= 0 or C_min <= 0:
            return 1.0
        epsilon = Q_actual / (C_min * (T_hot_in - T_cold_in))
        epsilon = max(1e-12, min(0.9999, epsilon))
        if Cr < 1e-12:
            NTU_actual = -np.log(1.0 - epsilon)
        elif self.flow_type == "cross_unmixed":
            if epsilon < 1e-5:
                NTU_actual = epsilon / max(1e-12, 1.0 - 0.5 * (1.0 + Cr) * epsilon)
            else:

                def _f_eps(ntu):
                    return 1.0 - np.exp((1.0 / Cr) * (ntu**0.22) * (np.exp(-Cr * ntu**0.78) - 1.0)) - epsilon

                try:
                    NTU_actual = opt.brentq(_f_eps, 1e-12, 1e4)
                except (ValueError, RuntimeError):
                    NTU_actual = epsilon / max(1e-12, 1.0 - 0.5 * (1.0 + Cr) * epsilon)
        elif self.flow_type == "cross_mixed_unmixed":
            # Mixed olan akışkan boru dışı (cross/shell) akışkandır; boru içi unmixed'dir.
            hot_is_tube = getattr(self, "hot_is_tube", False)
            c_mixed = C_c if hot_is_tube else C_h
            c_unmixed = C_h if hot_is_tube else C_c
            # Kapalı form ters çözüm. arg <= 0: ε bu düzenin NTU→∞ sınırını aşıyor, görev imkansız.
            if c_mixed >= c_unmixed:
                arg = 1.0 + np.log(max(1e-300, 1.0 - Cr * epsilon)) / Cr
                NTU_actual = -np.log(arg) if arg > 0 else np.inf
            else:
                arg = 1.0 + Cr * np.log(1.0 - epsilon)
                NTU_actual = -np.log(arg) / Cr if arg > 0 else np.inf
        else:
            NTU_actual = -np.log(1.0 - epsilon) / Cr if Cr > 0 else -np.log(1.0 - epsilon)

        NTU_counter = NTU_actual if Cr < 1e-12 else self._counterflow_ntu(epsilon, Cr)

        if not _is_finite(NTU_actual):
            if warnings is not None:
                _append_unique(
                    warnings,
                    "Çapraz akış sıcaklık çakışması: ölçülen verim (ε) bu akış düzeninin asimptotik sınırını aşıyor.",
                )
            if strict:
                raise TemperatureCrossError(
                    "Çapraz akış sıcaklık çakışması: bu ısıl görev fiziksel olarak imkansızdır."
                )
            return 0.0
        F = NTU_counter / max(NTU_actual, 1e-12)
        F = max(0.0, min(1.0, F))
        if F < 0.5 and warnings is not None:
            _append_unique(warnings, f"Çapraz akış F-faktörü = {F:.3f} < 0.5 — geometri uygun değil.")
        return float(F)

    def _is_multipass_shell(self) -> bool:
        return (
            self.exchanger_type == "shell_and_tube"
            and self.flow_type == "counter"
            and self.tube_passes > max(1, int(getattr(self, "shell_passes", 1)))
        )

    def _multipass_effectiveness(self, NTU: float, Cr: float) -> float:
        """TEMA E gövde, N seri gövde / 2N boru geçişi için kesin ε-NTU bağıntısı (Kays & London)."""
        n = max(1, int(self.shell_passes))
        root = np.sqrt(1.0 + Cr * Cr)
        e1 = 2.0 / (1.0 + Cr + root / np.tanh(min(NTU / n * root, 200.0) / 2.0))
        if n == 1:
            return float(e1)
        if abs(Cr - 1.0) < 1e-5:
            return float(n * e1 / (1.0 + (n - 1) * e1))
        ratio = ((1.0 - e1 * Cr) / (1.0 - e1)) ** n
        return float((ratio - 1.0) / (ratio - Cr))

    @staticmethod
    def _counterflow_ntu(epsilon: float, Cr: float) -> float:
        """Verilen ε için saf ters akış NTU değeri."""
        if abs(Cr - 1.0) < 1e-9:
            return epsilon / (1.0 - epsilon)
        return float(np.log((1.0 - Cr * epsilon) / (1.0 - epsilon)) / (1.0 - Cr))

    def _capacity_rates(self, m_hot: float, m_cold: float, T_hot_in: float, T_cold_in: float) -> tuple[float, float]:
        m_hot = _require_positive("Sıcak akışkan debisi", m_hot)
        m_cold = _require_positive("Soğuk akışkan debisi", m_cold)
        _require_positive("Sıcak akışkan cp", self.hot_fluid.cp)
        _require_positive("Soğuk akışkan cp", self.cold_fluid.cp)
        _require_positive("U", self.U)
        _require_positive("A", self.A)
        if not _is_finite(T_hot_in) or not _is_finite(T_cold_in):
            raise InvalidInputError("Giriş sıcaklıkları sonlu olmalıdır.")
        if T_hot_in <= T_cold_in:
            raise InvalidInputError("Sıcak akışkan giriş sıcaklığı soğuk akışkan giriş sıcaklığından büyük olmalıdır.")
        C_h = m_hot * self.hot_fluid.cp
        C_c = m_cold * self.cold_fluid.cp
        return C_h, C_c

    def _check_phase_change(
        self, T_hot_in: float, T_cold_in: float, T_hot_out: float | None = None, T_cold_out: float | None = None
    ) -> list[str]:
        """Check whether phase change is occurring and return appropriate warnings."""
        phase_warnings = []
        for fluid, T_in, T_out, label in [
            (self.hot_fluid, T_hot_in, T_hot_out, "Sıcak akışkan"),
            (self.cold_fluid, T_cold_in, T_cold_out, "Soğuk akışkan"),
        ]:
            if not (fluid.is_coolprop or fluid.is_iapws):
                continue
            if fluid.t_crit is not None and fluid.t_crit > 0 and max(T_in, T_out or T_in) > fluid.t_crit:
                phase_warnings.append(
                    f"{label} ({fluid.name}): T_max = {max(T_in, T_out or T_in):.1f} °C > T_crit = {fluid.t_crit:.1f} °C. "
                    "Kritik üstü bölgede akışkan özellikleri hızla değişir; ε-NTU tek-faz varsayımı geçersiz olabilir."
                )
            if fluid.t_sat_at_p is not None and T_out is not None:
                t_min = min(T_in, T_out)
                t_max = max(T_in, T_out)
                if t_min < fluid.t_sat_at_p < t_max:
                    phase_warnings.append(
                        f"{label} ({fluid.name}): Sıcaklık aralığı ({t_min:.1f}–{t_max:.1f} °C) "
                        f"doyma sıcaklığını ({fluid.t_sat_at_p:.1f} °C) kesiyor. "
                        "İki-fazlı akış olabilir; ε-NTU/LMTD tek-faz varsayımı güvenilir değildir. "
                        "Segment-wise veya iki-faz korelasyonları kullanın."
                    )
        return phase_warnings

    def _map_ht_flow_type(self, C_h: float, C_c: float) -> str:
        """Kendi flow_type değişkenimizi ht kütüphanesinin subtype formatına çevirir."""
        if self.flow_type == "parallel":
            return "parallel"
        if self.flow_type == "counter":
            return "counterflow"
        if self.flow_type == "cross_unmixed":
            return "crossflow"
        if self.flow_type == "cross_mixed_unmixed":
            hot_is_tube = getattr(self, "hot_is_tube", False)
            c_mixed = C_c if hot_is_tube else C_h
            c_unmixed = C_h if hot_is_tube else C_c
            return "crossflow, mixed Cmax" if c_mixed >= c_unmixed else "crossflow, mixed Cmin"
        return "counterflow"

    def _terminal_temperature_differences(
        self, T_hot_in: float, T_cold_in: float, T_hot_out: float, T_cold_out: float
    ) -> tuple[float, float]:
        """Akis tipine gore LMTD terminal sicaklik farklarini dondur."""
        if self.flow_type == "parallel":
            return T_hot_in - T_cold_in, T_hot_out - T_cold_out
        return T_hot_in - T_cold_out, T_hot_out - T_cold_in

    def solve_ntu(self, m_hot: float, m_cold: float, T_hot_in: float, T_cold_in: float, source: str = "custom"):
        """Epsilon-NTU metodunu kullanarak çıkış sıcaklıklarını hesaplar."""
        C_h, C_c = self._capacity_rates(m_hot, m_cold, T_hot_in, T_cold_in)
        C_min = min(C_h, C_c)
        C_max = max(C_h, C_c)
        C_r = C_min / C_max if C_max > 0 else 0.0
        NTU = (self.U * self.A) / C_min if C_min > 0 else 0.0

        epsilon = 0.0

        if NTU <= 0.0:
            epsilon = 0.0
        elif C_r < 1e-7:
            # Cr -> 0 fiziksel limiti (faz değişimi veya çok büyük debi farkı): tüm akış tipleri için eps = 1 - exp(-NTU)
            epsilon = 1.0 - np.exp(-min(NTU, 100.0))
        elif source == "custom":
            if self.flow_type == "parallel":
                epsilon = (1.0 - np.exp(-min(NTU * (1.0 + C_r), 100.0))) / (1.0 + C_r)
            elif self._is_multipass_shell():
                epsilon = self._multipass_effectiveness(NTU, C_r)
            elif self.flow_type == "counter":
                if abs(C_r - 1.0) < 1e-5:
                    epsilon = NTU / (1.0 + NTU)
                else:
                    exp_val = np.exp(-np.clip(NTU * (1.0 - C_r), -100.0, 100.0))
                    denom = 1.0 - C_r * exp_val
                    epsilon = NTU / (1.0 + NTU) if abs(denom) < 1e-12 else (1.0 - exp_val) / denom
            elif self.flow_type == "cross_unmixed":
                inner_exp = np.exp(-np.clip(C_r * (NTU**0.78), 0.0, 100.0)) - 1.0
                outer_arg = (1.0 / C_r) * (NTU**0.22) * inner_exp
                epsilon = 1.0 - np.exp(np.clip(outer_arg, -100.0, 0.0))
            elif self.flow_type == "cross_mixed_unmixed":
                hot_is_tube = getattr(self, "hot_is_tube", False)
                c_mixed = C_c if hot_is_tube else C_h
                c_unmixed = C_h if hot_is_tube else C_c
                if c_mixed >= c_unmixed:
                    inner = 1.0 - np.exp(-min(NTU, 100.0))
                    epsilon = (1.0 / C_r) * (1.0 - np.exp(-np.clip(C_r * inner, 0.0, 100.0)))
                else:
                    inner = 1.0 - np.exp(-np.clip(C_r * NTU, 0.0, 100.0))
                    epsilon = 1.0 - np.exp(-np.clip((1.0 / C_r) * inner, 0.0, 100.0))

        elif source == "ht":
            try:
                ht_subtype = self._map_ht_flow_type(C_h, C_c)
                n_shell = None
                if self._is_multipass_shell():
                    ht_subtype, n_shell = "S&T", max(1, int(self.shell_passes))
                epsilon = float(ht.hx.effectiveness_from_NTU(NTU=NTU, Cr=C_r, subtype=ht_subtype, n_shell_tube=n_shell))
            except Exception as exc:
                fallback = self.solve_ntu(m_hot, m_cold, T_hot_in, T_cold_in, source="custom")
                fallback["Source"] = "ht-fallback-custom"
                fallback["status"] = "fallback"
                _append_warning(fallback, f"HT kütüphanesi hatası; kendi NTU bağıntımıza düşüldü: {exc}")
                return fallback
        else:
            raise InvalidInputError(f"Desteklenmeyen NTU kaynağı: {source}")

        if not _is_finite(epsilon):
            epsilon = 1.0 - np.exp(-min(max(NTU, 0.0), 100.0))
        epsilon = min(max(float(epsilon), 0.0), 1.0)

        q_max = C_min * (T_hot_in - T_cold_in)
        q = epsilon * q_max
        T_hot_out = T_hot_in - (q / C_h)
        T_cold_out = T_cold_in + (q / C_c)

        result = {
            "Method": "Epsilon-NTU",
            "Source": source,
            "Q [W]": q,
            "epsilon": epsilon,
            "T_hot_in [C]": T_hot_in,
            "T_cold_in [C]": T_cold_in,
            "T_hot_out [C]": T_hot_out,
            "T_cold_out [C]": T_cold_out,
            "NTU": NTU,
            "C_r": C_r,
            "status": "ok",
            "warnings": [],
        }
        if self.flow_type == "cross_unmixed" and source == "custom":
            _append_warning(
                result,
                "Çapraz akış/unmixed NTU bağıntısı yaklaşık korelasyondur; kritik tasarımda ht/tam çözüm ile karşılaştırın.",
            )

        phase_warnings = self._check_phase_change(T_hot_in, T_cold_in, T_hot_out, T_cold_out)
        for pw in phase_warnings:
            _append_warning(result, pw)

        return result

    def solve_pychemengg_ntu(self, m_hot: float, m_cold: float, T_hot_in: float, T_cold_in: float):
        """PyChemEngg kuruluysa bağımsız Effectiveness-NTU doğrulaması yapar."""
        try:
            from pychemengg.heattransfer import heatexchangers as pce_hx
        except ImportError as exc:
            raise MissingDependencyError(
                "PyChemEngg kurulu değil. Opsiyonel doğrulama için `pip install pychemengg` çalıştırılabilir."
            ) from exc

        C_h, C_c = self._capacity_rates(m_hot, m_cold, T_hot_in, T_cold_in)
        C_min = min(C_h, C_c)
        C_max = max(C_h, C_c)
        C_r = C_min / C_max
        NTU = (self.U * self.A) / C_min
        solver = pce_hx.EffNTU(Cmin=C_min, Cmax=C_max, NTU=NTU, effectiveness="?")
        warnings = []

        if self.flow_type == "parallel":
            epsilon = solver.doublepipe_parallelflow()
        elif self.flow_type == "counter":
            if self._is_multipass_shell():
                epsilon = self._multipass_effectiveness(NTU, C_r)
                warnings.append("PyChemEngg çok geçişli gövde-boruyu karşılamıyor; kendi 1-2N bağıntımız kullanıldı.")
            else:
                epsilon = solver.doublepipe_counterflow()
        elif self.flow_type == "cross_unmixed":
            epsilon = solver.crossflow_bothfluids_unmixed()
            warnings.append("PyChemEngg çapraz akış both-unmixed bağıntısı da yaklaşık NTU korelasyonudur.")
        elif self.flow_type == "cross_mixed_unmixed":
            epsilon = solver.crossflow_Cmin_unmixed()
            warnings.append("PyChemEngg doğrulamasında cross_mixed_unmixed için Cmin-unmixed varsayımı kullanıldı.")
        else:
            raise InvalidInputError(f"PyChemEngg doğrulaması bu akış tipi için desteklenmiyor: {self.flow_type}")

        if epsilon is None or not _is_finite(epsilon) or epsilon < 0:
            epsilon = min(max(1.0 - np.exp(-min(max(NTU, 0.0), 100.0)), 0.0), 1.0)
            warnings.append("PyChemEngg nümerik limit aşıldı; analitik limit değeri kullanıldı.")
        else:
            epsilon = min(max(float(epsilon), 0.0), 1.0)

        q_max = C_min * (T_hot_in - T_cold_in)
        q = epsilon * q_max
        return {
            "Method": "Epsilon-NTU",
            "Source": "PyChemEngg",
            "Q [W]": q,
            "epsilon": epsilon,
            "T_hot_in [C]": T_hot_in,
            "T_cold_in [C]": T_cold_in,
            "T_hot_out [C]": T_hot_in - (q / C_h),
            "T_cold_out [C]": T_cold_in + (q / C_c),
            "NTU": NTU,
            "C_r": C_r,
            "status": "warning" if warnings else "ok",
            "warnings": warnings,
        }

    def solve_lmtd(self, m_hot: float, m_cold: float, T_hot_in: float, T_cold_in: float, source: str = "ht"):
        """LMTD metodunu iterasyon (root finding) ile kullanarak çıkış sıcaklıklarını hesaplar."""
        C_h, C_c = self._capacity_rates(m_hot, m_cold, T_hot_in, T_cold_in)

        def lmtd_residual(Q):
            if Q <= 0:
                return 1e6
            T_h_o = T_hot_in - Q / C_h
            T_c_o = T_cold_in + Q / C_c

            # Fiziksel olmayan sıcaklıkları engelle
            if T_h_o < T_cold_in or T_c_o > T_hot_in:
                return 1e6

            dt1, dt2 = self._terminal_temperature_differences(T_hot_in, T_cold_in, T_h_o, T_c_o)
            if dt1 <= 0 or dt2 <= 0:
                min_dt = min(dt1, dt2)
                return 1e4 + 1e3 * (abs(min_dt) ** 1.5)

            try:
                if abs(dt1 - dt2) < 1e-06:
                    LMTD = dt1
                elif source == "ht" and HT_AVAILABLE:
                    LMTD = float(
                        ht.LMTD(
                            Thi=T_hot_in,
                            Tho=T_h_o,
                            Tci=T_cold_in,
                            Tco=T_c_o,
                            counterflow=(self.flow_type != "parallel"),
                        )
                    )
                else:
                    LMTD = (dt1 - dt2) / np.log(dt1 / dt2)
            except (ValueError, ZeroDivisionError):
                return 1e6

            if (
                source == "ht"
                and HT_AVAILABLE
                and self._is_multipass_shell()
                and abs(C_h - C_c) / max(C_h, C_c, 1e-12) > 1e-6
            ):
                try:
                    F = float(
                        ht.hx.F_LMTD_Fakheri(
                            Thi=T_hot_in,
                            Tho=T_h_o,
                            Tci=T_cold_in,
                            Tco=T_c_o,
                            shells=max(1, int(self.shell_passes)),
                        )
                    )
                    if not _is_finite(F) or F <= 0.0:
                        return 1e6
                    F = min(1.0, F)
                except (ValueError, ZeroDivisionError):
                    return 1e6
            else:
                F = self._calc_lmtd_F(T_hot_in, T_cold_in, T_h_o, T_c_o, C_h, C_c)

            Q_lmtd = self.U * self.A * LMTD * F
            return Q - Q_lmtd

        Q_max = min(C_h, C_c) * (T_hot_in - T_cold_in)
        C_min = min(C_h, C_c)
        C_max = max(C_h, C_c)
        Cr_val = C_min / C_max if C_max > 0 else 0.0
        eps_cap = 0.9999
        if self.flow_type == "parallel":
            eps_cap = min(eps_cap, (1.0 / (1.0 + Cr_val)) * 0.9999)
        elif self._is_multipass_shell():
            eps_cap = min(eps_cap, self._multipass_effectiveness(1e4, Cr_val) * 0.9999)
        warnings = []
        status = "ok"
        try:
            q_top = Q_max * eps_cap
            # Çok büyük U·A: kök üst sınır bölgesinde, üst sınır sonuçtur
            q_found = q_top if lmtd_residual(q_top) < 0 else opt.brentq(lmtd_residual, min(1.0, q_top * 1e-9), q_top)
        except ValueError as exc:
            q_found = 0.0
            status = "failed"
            warnings.append(f"LMTD kök bulma başarısız oldu: {exc}. Sonuç geçersiz kabul edilmelidir.")

        T_hot_out = T_hot_in - (q_found / C_h)
        T_cold_out = T_cold_in + (q_found / C_c)
        if q_found > 0:
            self._calc_lmtd_F(T_hot_in, T_cold_in, T_hot_out, T_cold_out, C_h, C_c, warnings=warnings)
        C_min = min(C_h, C_c)
        C_max = max(C_h, C_c)
        q_max = C_min * (T_hot_in - T_cold_in)
        epsilon = q_found / q_max if q_max > 0 else 0.0
        NTU = (self.U * self.A) / C_min if C_min > 0 else 0.0

        phase_warnings_lmtd = self._check_phase_change(T_hot_in, T_cold_in, T_hot_out, T_cold_out)
        for pw in phase_warnings_lmtd:
            _append_unique(warnings, pw)

        return {
            "Method": "LMTD Iteration",
            "Source": source,
            "Q [W]": q_found,
            "T_hot_in [C]": T_hot_in,
            "T_cold_in [C]": T_cold_in,
            "T_hot_out [C]": T_hot_out,
            "T_cold_out [C]": T_cold_out,
            "epsilon": epsilon,
            "NTU": NTU,
            "C_r": C_min / C_max if C_max > 0 else 0.0,
            "status": "warning" if status == "ok" and warnings else status,
            "warnings": warnings,
        }

    def solve_custom_lmtd(self, m_hot: float, m_cold: float, T_hot_in: float, T_cold_in: float):
        """
        Kendi (Custom) LMTD Çözücümüz.
        Epsilon-NTU yerine, çıkış sıcaklığını tahmin ederek Q_lmtd = Q_gerçek olana kadar
        Brent metodu ile LMTD iterasyonu yapar.
        """
        C_h, C_c = self._capacity_rates(m_hot, m_cold, T_hot_in, T_cold_in)
        C_min = min(C_h, C_c)
        C_max = max(C_h, C_c)

        Q_max = C_min * (T_hot_in - T_cold_in)

        Cr_val = C_min / C_max if C_max > 0 else 0.0
        if self.flow_type == "parallel":
            max_eps = C_min / (C_h + C_c)
        elif self._is_multipass_shell():
            max_eps = min(0.999, self._multipass_effectiveness(1e4, Cr_val))
        else:
            max_eps = 0.999
        warnings: list[str] = []

        def objective(eps):
            Q = eps * Q_max
            T_h_out = T_hot_in - Q / C_h
            T_c_out = T_cold_in + Q / C_c

            dt1, dt2 = self._terminal_temperature_differences(T_hot_in, T_cold_in, T_h_out, T_c_out)

            if dt1 <= 0 or dt2 <= 0:
                return 1e9  # Fizik dışı sıcaklık çakışması

            LMTD = dt1 if abs(dt1 - dt2) < 1e-06 else (dt1 - dt2) / np.log(dt1 / dt2)

            F = self._calc_lmtd_F(T_hot_in, T_cold_in, T_h_out, T_c_out, C_h, C_c)

            Q_lmtd = self.U * self.A * LMTD * F
            return Q - Q_lmtd

        try:
            # Kök bulma
            eps_found = opt.brentq(objective, 1e-5, max_eps - 1e-5)
            Q_found = eps_found * Q_max
            T_h_out = T_hot_in - Q_found / C_h
            T_c_out = T_cold_in + Q_found / C_c
            self._calc_lmtd_F(T_hot_in, T_cold_in, T_h_out, T_c_out, C_h, C_c, warnings=warnings)

            phase_warnings_clmtd = self._check_phase_change(T_hot_in, T_cold_in, T_h_out, T_c_out)
            for pw in phase_warnings_clmtd:
                _append_unique(warnings, pw)

            return {
                "Method": "LMTD Iteration",
                "Source": "custom",
                "Q [W]": Q_found,
                "T_hot_in [C]": T_hot_in,
                "T_cold_in [C]": T_cold_in,
                "T_hot_out [C]": T_h_out,
                "T_cold_out [C]": T_c_out,
                "epsilon": eps_found,
                "NTU": (self.U * self.A) / C_min if C_min > 0 else 0.0,
                "C_r": C_min / C_max if C_max > 0 else 0.0,
                "status": "warning" if warnings else "ok",
                "warnings": warnings,
            }
        except Exception as exc:
            # İterasyon çakarsa NTU'ya düş (yedek güvenlik)
            result = self.solve_ntu(m_hot, m_cold, T_hot_in, T_cold_in, source="custom")
            result["Method"] = "LMTD Iteration"
            result["Source"] = "custom-fallback-NTU"
            result["status"] = "fallback"
            result.setdefault("warnings", []).append(f"Custom LMTD çözücü yakınsamadı; NTU sonucuna düşüldü: {exc}")
            return result

    def set_phase_change(self, mode: str, h_fg: float, T_hot: float, T_cold: float) -> None:
        """Faz değiştiren tarafı işaretler ("condenser" veya "evaporator"); U hesabından önce çağrılmalıdır."""
        fluid = self.hot_fluid if mode == "condenser" else self.cold_fluid
        fluid.h_fg = h_fg
        fluid.single_phase = False
        for side, temperature in ((self.hot_fluid, T_hot), (self.cold_fluid, T_cold)):
            if side.calc_temp_c is None:
                side.calc_temp_c = temperature

    def solve_condenser(
        self,
        m_hot: float,
        m_cold: float,
        T_sat: float,
        T_cold_in: float,
        h_fg: float | None = None,
        glide: float = 0.0,
    ):
        """Yoğuşturucu (kondenser): sıcak akışkan T_sat'de (veya glide aralığında) yoğuşur (Cr=0).

        ε = 1 - exp(-NTU), NTU = U·A / C_cold. Gizli ısı kapasitesi ile sınırlanır.
        Zeotropik karışımlarda glide > 0 olduğunda sıcaklık kayması hesaba katılır.
        """
        h_fg = h_fg or self.hot_fluid.h_fg
        if h_fg is None or h_fg <= 0:
            raise InvalidInputError("Kondenser çözümü için gizli ısı (h_fg) gereklidir.")
        m_hot = _require_positive("Sıcak akışkan debisi", m_hot)
        m_cold = _require_positive("Soğuk akışkan debisi", m_cold)
        if T_sat + glide / 2.0 <= T_cold_in:
            raise InvalidInputError("Kondenser için doyma sıcaklığı soğuk giriş sıcaklığından büyük olmalıdır.")
        C_cold = _require_positive("Soğuk akışkan cp", self.cold_fluid.cp) * m_cold
        Q_max = m_hot * h_fg
        if glide > 0:
            C_hot_eff = Q_max / glide
            C_min = min(C_hot_eff, C_cold)
            C_max = max(C_hot_eff, C_cold)
            Cr = C_min / C_max
            NTU = (self.U * self.A) / C_min
            if self.flow_type == "parallel":
                epsilon = (1.0 - np.exp(-NTU * (1.0 + Cr))) / (1.0 + Cr)
            elif abs(1.0 - Cr) > 1e-4:
                epsilon = (1.0 - np.exp(-NTU * (1.0 - Cr))) / (1.0 - Cr * np.exp(-NTU * (1.0 - Cr)))
            else:
                epsilon = NTU / (1.0 + NTU)
            dt_drive = T_sat + glide / 2.0 - T_cold_in
            Q = min(epsilon * C_min * dt_drive, Q_max)
            epsilon = Q / (C_min * dt_drive) if (C_min * dt_drive) > 0 else 0.0
            T_cold_out = T_cold_in + Q / C_cold
            T_hot_in_actual = T_sat + glide / 2.0
            T_hot_out_actual = max(T_sat - glide / 2.0, T_sat + glide / 2.0 - Q / C_hot_eff)
            return {
                "Method": "Kondenser (Zeotropik Glide)",
                "Source": "custom",
                "Q [W]": Q,
                "epsilon": epsilon,
                "T_hot_in [C]": T_hot_in_actual,
                "T_cold_in [C]": T_cold_in,
                "T_hot_out [C]": T_hot_out_actual,
                "T_cold_out [C]": T_cold_out,
                "NTU": NTU,
                "C_r": Cr,
                "Q_max [W]": Q_max,
                "status": "warning" if Q_max <= Q else "ok",
                "warnings": [f"Zeotropik sıcaklık kayması (glide={glide:.1f}°C) dikkate alındı."]
                + (["Gizli ısı kapasitesi sınırına ulaşıldı."] if Q_max <= Q else []),
            }

        NTU = (self.U * self.A) / C_cold
        dt_drive = T_sat - T_cold_in
        epsilon = 1.0 - np.exp(-NTU)
        Q = min(epsilon * C_cold * dt_drive, Q_max)
        epsilon = Q / (C_cold * dt_drive) if (C_cold * dt_drive) > 0 else 0.0
        T_cold_out = T_cold_in + Q / C_cold
        return {
            "Method": "Kondenser (Cr=0)",
            "Source": "custom",
            "Q [W]": Q,
            "epsilon": epsilon,
            "T_hot_in [C]": T_sat,
            "T_cold_in [C]": T_cold_in,
            "T_hot_out [C]": T_sat,
            "T_cold_out [C]": T_cold_out,
            "NTU": NTU,
            "C_r": 0.0,
            "Q_max [W]": Q_max,
            "status": "warning" if Q_max <= Q else "ok",
            "warnings": (["Gizli ısı kapasitesi karşılandı; tam yoğuşma gerçekleşti."] if Q_max <= Q else []),
        }

    def solve_multizone_condenser(
        self,
        m_hot: float,
        m_cold: float,
        T_hot_in: float,
        T_sat: float,
        T_cold_in: float,
        h_fg: float | None = None,
        T_subcool: float | None = None,
        U_desup: float | None = None,
        U_cond: float | None = None,
        U_sub: float | None = None,
        cp_vap: float | None = None,
        cp_liq: float | None = None,
    ) -> dict:
        """3 Bölgeli (kızgınlık alma + yoğuşma + aşırı soğutma) kondenser çözücüsü."""
        h_fg = h_fg or self.hot_fluid.h_fg
        if h_fg is None or h_fg <= 0:
            raise InvalidInputError("Kondenser için h_fg gereklidir.")

        def _zone_cp(fluid: Fluid, T_avg_c: float, phase: str) -> float:
            """Evaluate vapor/liquid cp at P_sat(T_sat) for pure CoolProp/IAPWS fluids."""
            if COOLPROP_AVAILABLE and (fluid.is_coolprop or fluid.is_iapws) and "::" not in fluid.name:
                name = "Water" if fluid.is_iapws else fluid.name
                try:
                    p_sat = float(CP.PropsSI("P", "T", T_sat + 273.15, "Q", 0, name))
                    if phase == "vap":
                        if T_avg_c <= T_sat + 0.5:
                            return float(CP.PropsSI("C", "T", T_sat + 273.15, "Q", 1, name))
                        return float(CP.PropsSI("C", "T", T_avg_c + 273.15, "P", p_sat, name))
                    if T_avg_c >= T_sat - 0.5:
                        return float(CP.PropsSI("C", "T", T_sat + 273.15, "Q", 0, name))
                    return float(CP.PropsSI("C", "T", T_avg_c + 273.15, "P", p_sat, name))
                except Exception:
                    pass
            return fluid.cp_at(T_avg_c)

        T_sub_target = T_subcool if T_subcool is not None else T_sat
        cp_v = float(cp_vap) if cp_vap and cp_vap > 0 else _zone_cp(self.hot_fluid, (T_hot_in + T_sat) / 2.0, "vap")
        cp_l = float(cp_liq) if cp_liq and cp_liq > 0 else _zone_cp(self.hot_fluid, (T_sat + T_sub_target) / 2.0, "liq")
        cp_hot = _require_positive("Sıcak akışkan cp", cp_v)
        cp_liq_eff = _require_positive("Sıcak sıvı cp", cp_l)
        cp_cold = _require_positive("Soğuk akışkan cp", self.cold_fluid.cp)
        m_hot = _require_positive("Sıcak akışkan debisi", m_hot)
        m_cold = _require_positive("Soğuk akışkan debisi", m_cold)
        C_c = m_cold * cp_cold
        u_cond = float(U_cond) if U_cond and U_cond > 0 else self.U
        warnings = ["3-bölge (kızgınlık alma + yoğuşma + aşırı soğutma) ayrık çözüldü."]
        estimated_zones = []
        if U_desup and U_desup > 0:
            u_desup = float(U_desup)
        else:
            desup_ratio = 0.25 if u_cond > 600.0 else 0.50
            u_desup = desup_ratio * u_cond
            estimated_zones.append(f"U_desup={u_desup:.0f} ({desup_ratio:.0%}·U_cond)")
        if U_sub and U_sub > 0:
            u_sub = float(U_sub)
        else:
            sub_ratio = 0.60 if u_cond > 600.0 else 0.80
            u_sub = sub_ratio * u_cond
            estimated_zones.append(f"U_sub={u_sub:.0f} ({sub_ratio:.0%}·U_cond)")
        if estimated_zones:
            warnings.append(
                f"Bölgesel U girilmediği için tahmini katsayı kullanıldı: {', '.join(estimated_zones)} W/m²K."
            )

        Q_desup = max(0.0, m_hot * cp_hot * (T_hot_in - T_sat)) if T_hot_in > T_sat else 0.0
        Q_cond = max(0.0, m_hot * h_fg)
        Q_sub = max(0.0, m_hot * cp_liq_eff * (T_sat - T_sub_target)) if T_sub_target < T_sat else 0.0

        Q_total_demand = Q_desup + Q_cond + Q_sub
        if T_sat <= T_cold_in:
            warnings.append("Termodinamik sınır: T_sat <= T_cold_in olduğundan yoğuşma gerçekleşemez.")
            return {
                "Method": "Çok Bölgeli Kondenser (3-Zone)",
                "Source": "custom-multizone",
                "Q [W]": 0.0,
                "Q_desuperheat [W]": 0.0,
                "Q_condensing [W]": 0.0,
                "Q_subcooling [W]": 0.0,
                "T_hot_in [C]": T_hot_in,
                "T_sat [C]": T_sat,
                "T_hot_out [C]": T_hot_in,
                "T_cold_in [C]": T_cold_in,
                "T_cold_out [C]": T_cold_in,
                "status": "warning",
                "warnings": warnings,
            }

        def required_area(q_total: float) -> float:
            """q_total için ters akışta üç bölgenin toplam alanı; sıcaklık farkı kapanırsa sonsuz."""
            area = 0.0
            t_cold = T_cold_in + q_total / C_c
            q_left = q_total
            t_hot = max(T_hot_in, T_sat)
            for q_zone, t_hot_end, u_zone in (
                (Q_desup, T_sat, u_desup),
                (Q_cond, T_sat, u_cond),
                (Q_sub, min(T_sub_target, T_sat), u_sub),
            ):
                q = min(q_left, q_zone)
                if q <= 0:
                    continue
                t_hot_next = t_hot + (t_hot_end - t_hot) * q / q_zone
                t_cold_next = t_cold - q / C_c
                dt_1, dt_2 = t_hot - t_cold, t_hot_next - t_cold_next
                if min(dt_1, dt_2) <= 1e-9:
                    return float("inf")
                lmtd = dt_1 if abs(dt_1 - dt_2) < 1e-9 else (dt_1 - dt_2) / np.log(dt_1 / dt_2)
                area += q / (u_zone * lmtd)
                t_hot, t_cold, q_left = t_hot_next, t_cold_next, q_left - q
            return area

        # Bölgeler aynı yüzeyi paylaşır: toplam alanı mevcut alana eşit olan ısı yükü aranır
        Q_actual = Q_total_demand
        if required_area(Q_total_demand) > self.A:
            lo, hi = 0.0, Q_total_demand
            for _ in range(80):
                mid = 0.5 * (lo + hi)
                lo, hi = (mid, hi) if required_area(mid) <= self.A else (lo, mid)
            Q_actual = lo

        T_cold_out = T_cold_in + Q_actual / C_c

        # Sequential physical phase allocation: desuperheating -> condensation -> subcooling
        if Q_actual <= Q_desup:
            q_desup_act = Q_actual
            q_cond_act = 0.0
            q_sub_act = 0.0
            T_hot_out = T_hot_in - (q_desup_act / max(1e-6, m_hot * cp_hot))
            warnings.append(
                "Kondenser yüzey alanı yetersiz: akışkan yalnızca kızgınlığını atabildi (yoğuşma başlamadı)."
            )
        elif Q_actual <= Q_desup + Q_cond:
            q_desup_act = Q_desup
            q_cond_act = Q_actual - Q_desup
            q_sub_act = 0.0
            T_hot_out = T_sat
            if q_cond_act < Q_cond:
                warnings.append("Kondenser yüzey alanı yetersiz: akışkan kısmen yoğuştu (iki fazlı çıkış).")
        else:
            q_desup_act = Q_desup
            q_cond_act = Q_cond
            q_sub_act = min(Q_sub, Q_actual - Q_desup - Q_cond)
            T_hot_out = T_sat - (q_sub_act / max(1e-6, m_hot * cp_liq_eff))

        return {
            "Method": "Çok Bölgeli Kondenser (3-Zone)",
            "Source": "custom-multizone",
            "Q [W]": Q_actual,
            "Q_desuperheat [W]": q_desup_act,
            "Q_condensing [W]": q_cond_act,
            "Q_subcooling [W]": q_sub_act,
            "T_hot_in [C]": T_hot_in,
            "T_sat [C]": T_sat,
            "T_hot_out [C]": T_hot_out,
            "T_cold_in [C]": T_cold_in,
            "T_cold_out [C]": T_cold_out,
            "status": "ok",
            "warnings": warnings,
        }

    def solve_evaporator(
        self,
        m_hot: float,
        m_cold: float,
        T_hot_in: float,
        T_sat: float,
        h_fg: float | None = None,
        glide: float = 0.0,
    ):
        """Buharlaştırıcı (evaporatör): soğuk akışkan T_sat'de buharlaşır (C_c → ∞, Cr=0)."""
        h_fg = h_fg or self.cold_fluid.h_fg
        if h_fg is None or h_fg <= 0:
            raise InvalidInputError("Evaporatör çözümü için gizli ısı (h_fg) gereklidir.")
        m_hot = _require_positive("Sıcak akışkan debisi", m_hot)
        m_cold = _require_positive("Soğuk akışkan debisi", m_cold)
        if T_hot_in <= T_sat - glide / 2.0:
            raise InvalidInputError("Evaporatör için sıcak giriş sıcaklığı doyma sıcaklığından büyük olmalıdır.")
        C_hot = _require_positive("Sıcak akışkan cp", self.hot_fluid.cp) * m_hot
        Q_max = m_cold * h_fg
        if glide > 0:
            C_cold_eff = Q_max / glide
            C_min = min(C_cold_eff, C_hot)
            C_max = max(C_cold_eff, C_hot)
            Cr = C_min / C_max
            NTU = (self.U * self.A) / C_min
            if self.flow_type == "parallel":
                epsilon = (1.0 - np.exp(-NTU * (1.0 + Cr))) / (1.0 + Cr)
            elif abs(1.0 - Cr) > 1e-4:
                epsilon = (1.0 - np.exp(-NTU * (1.0 - Cr))) / (1.0 - Cr * np.exp(-NTU * (1.0 - Cr)))
            else:
                epsilon = NTU / (1.0 + NTU)
            dt_drive = T_hot_in - (T_sat - glide / 2.0)
            Q = min(epsilon * C_min * dt_drive, Q_max)
            epsilon = Q / (C_min * dt_drive) if (C_min * dt_drive) > 0 else 0.0
            T_hot_out = T_hot_in - Q / C_hot
            T_cold_in_actual = T_sat - glide / 2.0
            T_cold_out_actual = min(T_sat + glide / 2.0, T_sat - glide / 2.0 + Q / C_cold_eff)
            return {
                "Method": "Evaporatör (Zeotropik Glide)",
                "Source": "custom",
                "Q [W]": Q,
                "epsilon": epsilon,
                "T_hot_in [C]": T_hot_in,
                "T_cold_in [C]": T_cold_in_actual,
                "T_hot_out [C]": T_hot_out,
                "T_cold_out [C]": T_cold_out_actual,
                "NTU": NTU,
                "C_r": Cr,
                "Q_max [W]": Q_max,
                "status": "warning" if Q_max <= Q else "ok",
                "warnings": [f"Zeotropik sıcaklık kayması (glide={glide:.1f}°C) dikkate alındı."]
                + (["Gizli ısı kapasitesi karşılandı; tam buharlaşma gerçekleşti."] if Q_max <= Q else []),
            }

        NTU = (self.U * self.A) / C_hot
        dt_drive = T_hot_in - T_sat
        epsilon = 1.0 - np.exp(-NTU)
        Q = min(epsilon * C_hot * dt_drive, Q_max)
        epsilon = Q / (C_hot * dt_drive) if (C_hot * dt_drive) > 0 else 0.0
        T_hot_out = T_hot_in - Q / C_hot
        return {
            "Method": "Evaporatör (Cr=0)",
            "Source": "custom",
            "Q [W]": Q,
            "epsilon": epsilon,
            "T_hot_in [C]": T_hot_in,
            "T_cold_in [C]": T_sat,
            "T_hot_out [C]": T_hot_out,
            "T_cold_out [C]": T_sat,
            "NTU": NTU,
            "C_r": 0.0,
            "Q_max [W]": Q_max,
            "status": "warning" if Q_max <= Q else "ok",
            "warnings": (["Gizli ısı kapasitesi karşılandı; tam buharlaşma gerçekleşti."] if Q_max <= Q else []),
        }

    def solve_segmented(self, m_hot: float, m_cold: float, T_hot_in: float, T_cold_in: float, n_segments: int = 10):
        """1D Sayısal Dilimli (Discretized Finite-Volume) ε-NTU Çözücüsü.

        Eşanjör yüzeyini n_segments eşit dilime (ΔA = A / n) böler.
        Her dilimde yerel ΔNTU ve yerel Cr üzerinden segment etkinliği ε_i
        ve aktarılan ısı ΔQ_i hesaplanarak adım adım entegre edilir.
        Ters akışta (counterflow) iteratif shoot/bisection integrasyonu uygulanır.
        """
        if T_hot_in <= T_cold_in:
            raise InvalidInputError("Segmentli çözücü için T_hot_in, T_cold_in değerinden büyük olmalıdır.")

        C_h, C_c = self._capacity_rates(m_hot, m_cold, T_hot_in, T_cold_in)
        C_min = min(C_h, C_c)
        C_max = max(C_h, C_c)
        Cr = C_min / C_max if C_max > 0 else 1.0

        n_segments = max(2, int(n_segments))
        dA = self.A / n_segments
        res_ref = self.solve_ntu(m_hot, m_cold, T_hot_in, T_cold_in, source="custom")
        if self.flow_type != "parallel" and (self.flow_type != "counter" or self._is_multipass_shell()):
            # Segmentler ters akış olarak yürür; çok geçiş ve çapraz akış F = NTU_ters / NTU ile alana yansıtılır
            ntu_total = (self.U * self.A) / C_min if C_min > 0 else 0.0
            eps_total = res_ref["epsilon"]
            if ntu_total > 0 and eps_total < 0.995:
                f_scale = min(1.0, self._counterflow_ntu(eps_total, Cr) / ntu_total)
            else:
                f_scale = self._calc_lmtd_F(
                    T_hot_in, T_cold_in, res_ref["T_hot_out [C]"], res_ref["T_cold_out [C]"], C_h, C_c
                )
            dA *= max(0.1, min(1.0, f_scale))

        warnings: list[str] = []
        phase_warns = self._check_phase_change(T_hot_in, T_cold_in)
        for pw in phase_warns:
            _append_unique(warnings, pw)

        def _local_u(th: float, tc: float) -> float:
            factor_h = 1.0
            factor_c = 1.0
            if (
                (self.hot_fluid.density or 0.0) >= 100.0
                and hasattr(self.hot_fluid, "viscosity_at")
                and self.hot_fluid.mu
            ):
                mu_local_h = self.hot_fluid.viscosity_at(th)
                if mu_local_h and mu_local_h > 0:
                    factor_h = (self.hot_fluid.mu / mu_local_h) ** 0.14
            if (
                (self.cold_fluid.density or 0.0) >= 100.0
                and hasattr(self.cold_fluid, "viscosity_at")
                and self.cold_fluid.mu
            ):
                mu_local_c = self.cold_fluid.viscosity_at(tc)
                if mu_local_c and mu_local_c > 0:
                    factor_c = (self.cold_fluid.mu / mu_local_c) ** 0.14
            corr = min(2.0, max(0.5, (factor_h * factor_c) ** 0.5))
            return float(self.U * corr)

        if self.flow_type == "parallel":
            # Paralel akış: İki akışkan da segment 0'dan başlar
            T_h = T_hot_in
            T_c = T_cold_in
            T_h_list = [T_h]
            T_c_list = [T_c]
            Q_total = 0.0
            for _ in range(n_segments):
                cp_h_local = self.hot_fluid.cp_at(T_h) if hasattr(self.hot_fluid, "cp_at") else self.hot_fluid.cp
                cp_c_local = self.cold_fluid.cp_at(T_c) if hasattr(self.cold_fluid, "cp_at") else self.cold_fluid.cp
                c_h_i = m_hot * cp_h_local
                c_c_i = m_cold * cp_c_local
                c_min_i = min(c_h_i, c_c_i)
                c_max_i = max(c_h_i, c_c_i)
                cr_i = c_min_i / c_max_i if c_max_i > 0 else 1.0
                u_local = _local_u(T_h, T_c)
                dntu_i = (u_local * dA) / c_min_i if c_min_i > 0 else 0.0
                eps_i = self._segment_effectiveness(dntu_i, cr_i)
                dQ = eps_i * c_min_i * max(0.0, T_h - T_c)
                Q_total += dQ
                T_h -= dQ / c_h_i
                T_c += dQ / c_c_i
                T_h_list.append(T_h)
                T_c_list.append(T_c)
            t_ho = T_h
            t_co = T_c
        else:
            # Ters akış / F-ölçekli çapraz akış: yüksek NTU'da üstel ıraksamayı önleyen sönümlü eşzamanlı iterasyon
            t_ho_init = res_ref["T_hot_out [C]"]
            t_co_init = res_ref["T_cold_out [C]"]
            T_h_arr = [T_hot_in + (t_ho_init - T_hot_in) * (i / n_segments) for i in range(n_segments + 1)]
            T_c_arr = [t_co_init + (T_cold_in - t_co_init) * (i / n_segments) for i in range(n_segments + 1)]
            t_lo_b = T_cold_in - 1e-6
            t_hi_b = T_hot_in + 1e-6
            q_seg = [0.0] * n_segments
            try:
                for _ in range(120):
                    T_h_new = [T_hot_in] * (n_segments + 1)
                    T_c_new = [T_cold_in] * (n_segments + 1)
                    for i in range(n_segments):
                        th_m = min(t_hi_b, max(t_lo_b, 0.5 * (T_h_arr[i] + T_h_arr[i + 1])))
                        tc_m = min(t_hi_b, max(t_lo_b, 0.5 * (T_c_arr[i] + T_c_arr[i + 1])))
                        cp_h_i = self.hot_fluid.cp_at(th_m) if hasattr(self.hot_fluid, "cp_at") else self.hot_fluid.cp
                        cp_c_i = (
                            self.cold_fluid.cp_at(tc_m) if hasattr(self.cold_fluid, "cp_at") else self.cold_fluid.cp
                        )
                        c_h_i = max(1e-12, m_hot * cp_h_i)
                        c_c_i = max(1e-12, m_cold * cp_c_i)
                        c_min_i = min(c_h_i, c_c_i)
                        c_max_i = max(c_h_i, c_c_i)
                        cr_i = c_min_i / c_max_i if c_max_i > 0 else 1.0
                        u_local = _local_u(th_m, tc_m)
                        dntu_i = (u_local * dA) / c_min_i
                        eps_i = self._segment_effectiveness(dntu_i, cr_i)
                        # Bilinen sınır girişleri: sıcak T_h_new[i], soğuk T_c_arr[i+1]
                        dQ_i = eps_i * c_min_i * max(0.0, T_h_new[i] - T_c_arr[i + 1])
                        q_seg[i] = dQ_i
                        T_h_new[i + 1] = min(t_hi_b, max(t_lo_b, T_h_new[i] - dQ_i / c_h_i))
                    for i in range(n_segments - 1, -1, -1):
                        tc_m = min(t_hi_b, max(t_lo_b, 0.5 * (T_c_arr[i] + T_c_arr[i + 1])))
                        cp_c_i = (
                            self.cold_fluid.cp_at(tc_m) if hasattr(self.cold_fluid, "cp_at") else self.cold_fluid.cp
                        )
                        c_c_i = max(1e-12, m_cold * cp_c_i)
                        T_c_new[i] = min(t_hi_b, max(t_lo_b, T_c_new[i + 1] + q_seg[i] / c_c_i))
                    max_diff = max(
                        max(abs(a - b) for a, b in zip(T_h_new, T_h_arr, strict=True)),
                        max(abs(a - b) for a, b in zip(T_c_new, T_c_arr, strict=True)),
                    )
                    T_h_arr = [0.5 * old + 0.5 * new for old, new in zip(T_h_arr, T_h_new, strict=True)]
                    T_c_arr = [0.5 * old + 0.5 * new for old, new in zip(T_c_arr, T_c_new, strict=True)]
                    if max_diff < 1e-3:
                        break
                else:
                    warnings.append("Segmentli sayısal çözücü 120 iterasyonda tam yakınsamadı.")
                T_h_list = T_h_arr
                T_c_list = T_c_arr
                Q_total = float(sum(q_seg))
                t_ho = T_h_list[-1]
                t_co = T_c_list[0]
            except Exception:
                t_ho = t_ho_init
                t_co = t_co_init
                Q_total = res_ref["Q [W]"]
                T_h_list = [T_hot_in + (t_ho - T_hot_in) * (i / n_segments) for i in range(n_segments + 1)]
                T_c_list = [t_co + (T_cold_in - t_co) * (i / n_segments) for i in range(n_segments + 1)]
                warnings.append("Segmentli sayısal çözücü kök bulamadı; standart NTU profiline düşüldü.")

        dT_local_profile = [round(th - tc, 2) for th, tc in zip(T_h_list, T_c_list, strict=True)]
        min_dT_local = float(min(dT_local_profile)) if dT_local_profile else 0.0
        if min_dT_local < 0.0:
            warnings.append(
                f"Eşanjör içinde yerel sıcaklık çakışması (temperature cross) tespit edildi (Min ΔT = {min_dT_local:.1f} °C)."
            )

        q_max = C_min * (T_hot_in - T_cold_in)
        epsilon_total = Q_total / q_max if q_max > 0 else 0.0
        NTU_total = (self.U * self.A) / C_min

        T_h_mid = float(np.mean(T_h_list))
        T_c_mid = float(np.mean(T_c_list))

        return {
            "Method": "Epsilon-NTU (Segmented)",
            "Source": f"custom-{n_segments}seg",
            "Q [W]": float(Q_total),
            "epsilon": float(epsilon_total),
            "T_hot_in [C]": T_hot_in,
            "T_cold_in [C]": T_cold_in,
            "T_hot_out [C]": float(t_ho),
            "T_cold_out [C]": float(t_co),
            "NTU": float(NTU_total),
            "C_r": Cr,
            "n_segments": n_segments,
            "T_h_mid [C]": round(T_h_mid, 1),
            "T_c_mid [C]": round(T_c_mid, 1),
            "T_h_profile": [round(t, 2) for t in T_h_list],
            "T_c_profile": [round(t, 2) for t in T_c_list],
            "min_dT_local [C]": round(min_dT_local, 2),
            "dT_local_profile": dT_local_profile,
            "status": "warning" if warnings else "ok",
            "warnings": warnings,
        }

    def _segment_effectiveness(self, NTU: float, Cr: float) -> float:
        """ε for a single segment based on flow type."""
        if NTU <= 0.0:
            return 0.0
        if Cr < 1e-6:
            return float(min(1.0, max(0.0, 1.0 - np.exp(-min(NTU, 100.0)))))
        if self.flow_type == "parallel":
            e = (1.0 - np.exp(-min(NTU * (1.0 + Cr), 100.0))) / (1.0 + Cr)
        elif abs(Cr - 1.0) < 1e-5:
            e = NTU / (1.0 + NTU)
        else:
            exp_val = np.exp(-np.clip(NTU * (1.0 - Cr), -100.0, 100.0))
            denom = 1.0 - Cr * exp_val
            e = NTU / (1.0 + NTU) if abs(denom) < 1e-12 else (1.0 - exp_val) / denom
        if not _is_finite(e):
            e = 1.0 - np.exp(-min(max(NTU, 0.0), 100.0))
        return max(0.0, min(1.0, float(e)))

    def calculate_actual_performance(
        self, m_hot: float, m_cold: float, T_hot_in: float, T_cold_in: float, T_hot_out: float, T_cold_out: float
    ):
        """Kullanıcı çıkış sıcaklıklarını verdiğinde gerçek Q'yu hesaplar."""
        C_h, C_c = self._capacity_rates(m_hot, m_cold, T_hot_in, T_cold_in)
        C_min = min(C_h, C_c)
        warnings = []

        Q_hot_side = C_h * (T_hot_in - T_hot_out)
        Q_cold_side = C_c * (T_cold_out - T_cold_in)
        balance_ref = max(abs(Q_hot_side), abs(Q_cold_side), 1e-12)
        balance_error_fraction = abs(Q_hot_side - Q_cold_side) / balance_ref

        # Gerçek Q (ortalama alarak veya enerji kaybı hesabı yaparak)
        Q_avg = (Q_hot_side + Q_cold_side) / 2.0

        Q_max = C_min * (T_hot_in - T_cold_in)

        epsilon_actual = Q_avg / Q_max if Q_max > 0 else 0
        if Q_hot_side < 0 or Q_cold_side < 0:
            warnings.append(
                "Ölçülen çıkış sıcaklıkları negatif ısı transferi üretiyor; performans sonucu fiziksel değildir."
            )
        if balance_error_fraction > ENERGY_BALANCE_WARNING_FRACTION:
            warnings.append(
                f"Enerji dengesi sapmasi %{balance_error_fraction * 100:.2f}; "
                f"sicak ve soguk taraf Q farki %{ENERGY_BALANCE_WARNING_FRACTION * 100:.1f} esigini asiyor."
            )
        if epsilon_actual < 0 or epsilon_actual > 1:
            warnings.append(
                "Gerçekleşen effectiveness 0-1 aralığı dışında; çıkış sıcaklıkları veya debiler tutarsız olabilir."
            )

        # LMTD ile Gerçek U Gereksinimi
        infeasible = False
        dt1, dt2 = self._terminal_temperature_differences(T_hot_in, T_cold_in, T_hot_out, T_cold_out)

        try:
            if dt1 <= 0 or dt2 <= 0:
                raise InvalidInputError("Invalid terminal temperature difference")
            LMTD = dt1 if abs(dt1 - dt2) < 1e-06 else (dt1 - dt2) / np.log(dt1 / dt2)

            F = self._calc_lmtd_F(T_hot_in, T_cold_in, T_hot_out, T_cold_out, C_h, C_c, warnings=warnings, strict=True)

            U_required = Q_avg / (self.A * LMTD * F) if (self.A * LMTD * F) > 0 else 0
        except TemperatureCrossError as exc:
            LMTD, U_required, F, infeasible = 0, 0, 0.0, True
            warnings.append(str(exc))
        except Exception as exc:
            LMTD = 0
            U_required = 0
            F = 1.0
            warnings.append(f"LMTD/U_required hesaplanamadı: {exc}")

        return {
            "Q_hot [W]": Q_hot_side,
            "Q_cold [W]": Q_cold_side,
            "Q_avg [W]": Q_avg,
            "energy_balance_error_fraction": balance_error_fraction,
            "epsilon_actual": epsilon_actual,
            "U_required": U_required,
            "LMTD": LMTD,
            "F": F,
            "status": "infeasible" if infeasible else ("warning" if warnings else "ok"),
            "temperature_cross": infeasible,
            "warnings": warnings,
        }

    def _nusselt_internal(
        self,
        Re: float,
        Pr: float,
        n_factor: float,
        laminar_nu: float,
        side_name: str,
        warnings: list[str],
        gz: float | None = None,
    ) -> float:
        Re = _require_positive(f"{side_name} Reynolds", Re)
        Pr = _require_positive(f"{side_name} Prandtl", Pr)
        if Re <= 2300:
            if LAMINAR_ENTRANCE_MODEL and gz is not None and gz > 0:
                nu_lam = laminar_nu + 0.0668 * gz / (1.0 + 0.04 * gz ** (2.0 / 3.0))
                warnings.append(
                    f"{side_name}: laminer akista termal giriş bölgesi (Hausen/Graetz) uygulandı: "
                    f"Gz={gz:.1f}, Nu={nu_lam:.2f}."
                )
                return nu_lam
            warnings.append(
                f"{side_name}: laminer akista Nu={laminar_nu:.2f} sabit sinir kosulu varsayimiyla kullanildi."
            )
            return laminar_nu

        def _calc_gnielinski(re_val: float, pr_val: float) -> float:
            fd = (0.79 * np.log(re_val) - 1.64) ** -2
            if HT_AVAILABLE and ht is not None and hasattr(ht, "conv_internal"):
                try:
                    return float(ht.conv_internal.turbulent_Gnielinski(Re=re_val, Pr=pr_val, fd=fd))
                except Exception:
                    pass
            return ((fd / 8.0) * (re_val - 1000.0) * pr_val) / (
                1.0 + 12.7 * np.sqrt(fd / 8.0) * (pr_val ** (2.0 / 3.0) - 1.0)
            )

        if Re < 3000:
            warnings.append(
                f"{side_name}: Re={Re:.0f} geçiş bölgesinde (2300-3000); laminer-türbülans lineer interpolasyon kullanıldı."
            )
            nu_lam = laminar_nu
            if LAMINAR_ENTRANCE_MODEL and gz is not None and gz > 0:
                nu_lam = laminar_nu + 0.0668 * gz / (1.0 + 0.04 * gz ** (2.0 / 3.0))
            nu_3000 = _calc_gnielinski(3000.0, Pr)
            gamma = (Re - 2300.0) / 700.0
            return (1.0 - gamma) * nu_lam + gamma * nu_3000

        if Pr < GNIELINSKI_PR_RANGE[0] or Pr > GNIELINSKI_PR_RANGE[1]:
            warnings.append(f"{side_name}: Pr={Pr:.3g} Gnielinski tipik geçerlilik aralığı dışında.")
        if Re < 10000:
            warnings.append(
                f"{side_name}: Re={Re:.0f} geçiş/düşük türbülans bölgesinde; Gnielinski korelasyonu kullanıldı."
            )
        try:
            return _calc_gnielinski(Re, Pr)
        except Exception as exc:
            warnings.append(f"{side_name}: Gnielinski uygulanamadi; Dittus-Boelter yedegi kullanildi: {exc}")
            return 0.023 * (Re**0.8) * (Pr**n_factor)

    def calculate_geometric_U(self, geom, m_hot: float, m_cold: float, hot_is_tube: bool = False):
        """
        Geometrik ölçülere göre Toplam Isı Transfer Katsayısını (U) hesaplar.
        Tüm akış tiplerini destekler.

        *geom* may be a dict or a :class:`GeometryInput` instance.
        """
        from model_types import GeometryInput

        if isinstance(geom, GeometryInput):
            geom = geom.to_dict()
        D_o = geom["D_o"]
        D_i = geom["D_i"]
        L = geom["L"]
        # Matris boru yerleşimi desteği (N_T x N_L)
        N_T_in = geom.get("N_transverse") or geom.get("N_T")
        N_L_in = geom.get("N_rows") or geom.get("N_L") or geom.get("N_longitudinal")
        if N_T_in and N_L_in and float(N_T_in) > 0 and float(N_L_in) > 0:
            N = int(float(N_T_in) * float(N_L_in))
        else:
            N = geom.get("N_tubes", 1)
        k_wall = geom["k_wall"]
        R_f_i = float(geom.get("R_f_i", 0.0) or 0.0)
        R_f_o = float(geom.get("R_f_o", 0.0) or 0.0)
        self.shell_passes = int(geom.get("shell_passes", self.shell_passes) or 1)
        if self.exchanger_type != EXCHANGER_TYPE_DOUBLE:  # çift borulu eşanjörde çok geçiş tanımsız
            self.tube_passes = int(geom.get("tube_passes", self.tube_passes) or self.tube_passes)
        self.baffle_cut = float(geom.get("baffle_cut", self.baffle_cut) or 0.25)
        self.hot_is_tube = bool(hot_is_tube)
        v_out = 0.0
        warnings: list[str] = []
        if R_f_i < 0 or R_f_o < 0:
            raise InvalidInputError("Fouling dirençleri negatif olamaz.")

        D_o = _require_positive("Dış çap", D_o)
        D_i = _require_positive("İç çap", D_i)
        L = _require_positive("Boru uzunluğu", L)
        N = int(_require_positive("Boru sayısı", N))
        k_wall = _require_positive("Duvar ısıl iletkenliği", k_wall)
        if D_i >= D_o:
            raise InvalidGeometryError("Dış çap iç çaptan büyük olmalıdır.")
        _require_positive("Sıcak akışkan debisi", m_hot)
        _require_positive("Soğuk akışkan debisi", m_cold)

        # İç Akışkan ve Dış Akışkan Seçimi
        fluid_in = self.hot_fluid if hot_is_tube else self.cold_fluid
        fluid_out = self.cold_fluid if hot_is_tube else self.hot_fluid
        m_in = m_hot if hot_is_tube else m_cold
        m_out = m_cold if hot_is_tube else m_hot

        if fluid_in.mu is None or fluid_in.k_cond is None:
            raise FluidPropertyError(
                f"İç akışkan ({fluid_in.name}) için Viskozite ve Isıl İletkenlik değeri gereklidir!"
            )
        if fluid_out.mu is None or fluid_out.k_cond is None:
            raise FluidPropertyError(
                f"Dış akışkan ({fluid_out.name}) için Viskozite ve Isıl İletkenlik değeri gereklidir!"
            )

        if not fluid_in.density:
            raise FluidPropertyError(
                f"İç akışkan ({fluid_in.name}) için Yoğunluk değeri hesaplanamıyor. Manuel akışkansa yoğunluğu girmelisiniz."
            )
        if not fluid_out.density:
            raise FluidPropertyError(
                f"Dış akışkan ({fluid_out.name}) için Yoğunluk değeri hesaplanamıyor. Manuel akışkansa yoğunluğu girmelisiniz."
            )

        # --- İÇ TAŞINIM (h_i) ---
        # Çok geçişli eşanjörde geçiş başına boru sayısı (N / tube_passes)
        n_passes = max(1, self.tube_passes)
        n_tubes_per_pass = max(1.0, float(N) / float(n_passes))
        A_c_i = n_tubes_per_pass * (np.pi * D_i**2) / 4.0
        v_in = m_in / (fluid_in.density * A_c_i)
        if FLUIDS_AVAILABLE:
            Re_i = fluids_core.Reynolds(V=v_in, D=D_i, rho=fluid_in.density, mu=fluid_in.mu)
            Pr_i = fluids_core.Prandtl(Cp=fluid_in.cp, mu=fluid_in.mu, k=fluid_in.k_cond)
        else:
            Re_i = (fluid_in.density * v_in * D_i) / fluid_in.mu
            Pr_i = (fluid_in.cp * fluid_in.mu) / fluid_in.k_cond

        n_factor = 0.3 if hot_is_tube else 0.4
        gz_i = Re_i * Pr_i * (D_i / L)
        Nu_i = self._nusselt_internal(Re_i, Pr_i, n_factor, 3.66, "İç taraf", warnings, gz=gz_i)
        h_i = (Nu_i * fluid_in.k_cond) / D_i

        # İki-fazlı mod (kondenser/evaporatör): iç tarafta faz değişimi kontrolü
        is_two_phase_in = bool(geom.get("is_two_phase_tube", False)) or (fluid_in.h_fg and not fluid_in.single_phase)
        boiling_sat = None
        sat_in = _saturated_properties(fluid_in, fluid_in.calc_temp_c) if is_two_phase_in else None
        h_tp_in = float(geom.get("h_two_phase_tube", 0.0) or geom.get("h_tp_tube", 0.0) or 0.0)
        if is_two_phase_in:
            if h_tp_in > 0:
                h_i = h_tp_in
                warnings.append(
                    f"İç taraf iki-fazlı mod: h_i = {h_i:.0f} W/m²K (kullanıcı tanımlı taşınım katsayısı) uygulandı."
                )
            elif not hot_is_tube:
                h_i = BOILING_H_REPRESENTATIVE  # doyma özellikleri varsa aşağıda ısı akısıyla güncellenir
                boiling_sat = sat_in
                if sat_in is None:
                    warnings.append(f"Boru içi kaynama: h_i = {h_i:.0f} W/m²K temsili değeri uygulandı.")
            else:
                h_calc = None
                if HT_AVAILABLE and sat_in:
                    try:
                        h_calc = ht.condensation.Shah(
                            m=m_in / max(1.0, float(N) / float(n_passes)),
                            x=0.5,
                            D=D_i,
                            rhol=sat_in["rho_l"],
                            mul=sat_in["mu_l"],
                            kl=sat_in["k_l"],
                            Cpl=sat_in["cp_l"],
                            P=sat_in["p_sat"],
                            Pc=sat_in["p_crit"],
                        )
                    except Exception as exc:
                        warnings.append(f"Shah yoğuşma bağıntısı uygulanamadı: {exc}")
                if h_calc and h_calc > 0:
                    h_i = float(h_calc)
                    warnings.append(f"İç taraf iki-fazlı mod: Shah korelasyonu ile h_i = {h_i:.0f} W/m²K hesaplandı.")
                else:
                    h_i = 4500.0
                    warnings.append(
                        f"İç taraf iki-fazlı mod: h_i = {h_i:.0f} W/m²K temsili değeri uygulandı "
                        "(akışkanın doyma özellikleri bilinmiyor)."
                    )

        # --- DUVAR İLETİM DİRENCİ (R_wall) ---
        R_wall = np.log(D_o / D_i) / (2 * np.pi * k_wall * L * N)

        # --- DIŞ TAŞINIM (h_o) ---
        if self.exchanger_type == EXCHANGER_TYPE_FINNED:
            pitch = geom.get("pitch", D_o * 2.0)
            pitch = _require_positive("Transverse pitch", pitch)
            if pitch <= D_o:
                raise InvalidGeometryError("Transverse pitch dış çaptan büyük olmalıdır.")
            n_transverse = float(N_T_in) if N_T_in and float(N_T_in) > 0 else max(1.0, np.sqrt(N))
            W_estimate = n_transverse * pitch
            # Kanat tıkanma etkisi (fin blockage) hesaba katılır
            if geom.get("is_finned", False):
                h_b_val = float(geom.get("fin_height", 0.0) or 0.0)
                t_f_val = float(geom.get("fin_thickness", 0.0) or 0.0)
                n_f_val = float(geom.get("fin_density", 0.0) or 0.0)
                fin_blockage = n_transverse * (2.0 * h_b_val * t_f_val * n_f_val)
                A_min = L * max(1e-6, W_estimate - n_transverse * D_o - fin_blockage)
            else:
                A_min = (W_estimate - n_transverse * D_o) * L
            A_min = max(A_min, 1e-6)
            v_out = m_out / (fluid_out.density * A_min)
            if FLUIDS_AVAILABLE:
                Re_o = fluids_core.Reynolds(V=v_out, D=D_o, rho=fluid_out.density, mu=fluid_out.mu)
                Pr_o = fluids_core.Prandtl(Cp=fluid_out.cp, mu=fluid_out.mu, k=fluid_out.k_cond)
            else:
                Re_o = (fluid_out.density * v_out * D_o) / fluid_out.mu
                Pr_o = (fluid_out.cp * fluid_out.mu) / fluid_out.k_cond

            if geom.get("is_finned", False):
                fin_density = _require_positive("Kanatçık yoğunluğu", geom["fin_density"])
                fin_thickness = _require_positive("Kanatçık kalınlığı", geom["fin_thickness"])
                h_b = _require_positive("Kanatçık yüksekliği", geom["fin_height"])
                k_fin = _require_positive("Kanatçık ısıl iletkenliği", geom["k_fin"])
                fin_type = geom.get("fin_type", "annular")
                s = (1.0 / fin_density) - fin_thickness
                if s <= 0:
                    raise InvalidGeometryError(
                        "Kanatçık aralığı pozitif olmalıdır; fin_density ve fin_thickness değerlerini kontrol edin."
                    )
                fin_clearance = pitch - (D_o + 2.0 * h_b)
                if fin_clearance <= 0:
                    _append_unique(
                        warnings,
                        f"Geometri uyarısı: Kanat uçları çakışıyor (Do + 2·h_f = {(D_o + 2.0 * h_b) * 1000:.1f} mm "
                        f">= hatve {pitch * 1000:.1f} mm).",
                    )
                elif fin_clearance < 0.0032:
                    _append_unique(
                        warnings,
                        f"API 661 kanat ucu boşluğu uyarısı: {fin_clearance * 1000:.1f} mm < 3.2 mm minimum.",
                    )
                if not (BRIGGS_YOUNG_RE_RANGE[0] <= Re_o <= BRIGGS_YOUNG_RE_RANGE[1]):
                    warnings.append(
                        f"Kanatçık dış taşınım: Briggs-Young korelasyonu Re = {Re_o:.0f} için geçerlilik aralığı dışında (1100 ≤ Re ≤ 18000)."
                    )
                try:
                    Nu_o = (
                        0.134
                        * (Re_o**0.681)
                        * (Pr_o**0.33)
                        * ((s / h_b) ** 0.2)
                        * ((s / geom["fin_thickness"]) ** 0.1134)
                    )
                    h_o = (Nu_o * fluid_out.k_cond) / D_o
                    eta_fin = _fin_efficiency(
                        fin_type,
                        h_o,
                        k_fin,
                        fin_thickness,
                        h_b,
                        D_o,
                        pitch=pitch,
                        pitch_parallel=geom.get("pitch_parallel", pitch),
                    )
                except Exception as exc:
                    warnings.append(f"Kanatçık korelasyonu uygulanamadı; Grimison tube-bank fallback: {exc}")
                    eta_fin = 1.0
                    try:
                        Nu_o = ht.conv_tube_bank.Nu_Grimison_tube_bank(
                            Re=Re_o,
                            Pr=Pr_o,
                            Do=D_o,
                            tube_rows=max(1, int(np.sqrt(N))),
                            pitch_parallel=geom.get("pitch_parallel", pitch),
                            pitch_normal=pitch,
                        )
                    except Exception:
                        Nu_o = 0.33 * (Re_o**0.6) * (Pr_o**0.33)
                    h_o = (Nu_o * fluid_out.k_cond) / D_o
            else:
                eta_fin = 1.0
                tube_rows = max(1, int(np.sqrt(N)))
                pitch_parallel = geom.get("pitch_parallel", pitch)
                try:
                    Nu_o = ht.conv_tube_bank.Nu_Grimison_tube_bank(
                        Re=Re_o,
                        Pr=Pr_o,
                        Do=D_o,
                        tube_rows=tube_rows,
                        pitch_parallel=pitch_parallel,
                        pitch_normal=pitch,
                    )
                    if Nu_o <= 0:
                        raise ConvergenceError("Grimison sıfır/negatif Nu döndürdü")
                except Exception:
                    warnings.append(
                        f"Dış taşınım: Grimison tube-bank uygulanamadı; "
                        f"Zukauskas-style fallback kullanıldı (Re={Re_o:.0f})."
                    )
                    arrangement = geom.get("tube_arrangement", "staggered")
                    row_corr = ht.conv_tube_bank.Zukauskas_tube_row_correction(
                        tube_rows=tube_rows, staggered=(arrangement == "staggered"), Re=Re_o
                    )
                    Nu_o = _bell_ideal_nu(Re_o, Pr_o, "30" if arrangement == "staggered" else "90") * row_corr
                h_o = (Nu_o * fluid_out.k_cond) / D_o
        elif self.exchanger_type == EXCHANGER_TYPE_SHELL:
            # Gövde-Boru TEMA — annulus yaklaşımı (P5'te Kern metodu ile değiştirilecek)
            # Kern Metodu (gövde-boru TEMA)
            D_shell = geom.get("D_shell", D_o * 1.5)
            D_shell = _require_positive("Gövde iç çapı", D_shell)
            if D_shell <= D_o:
                raise InvalidGeometryError("Gövde iç çapı boru dış çapından büyük olmalıdır.")
            pitch = geom.get("pitch", D_o * 1.25)
            if pitch <= D_o:
                pitch = D_o * 1.25
            elif pitch < 1.25 * D_o:
                _append_unique(
                    warnings,
                    f"TEMA RCB-2.4: Hatve oranı P/Do={pitch / D_o:.2f} < 1.25 önerilen minimum değerin altında.",
                )
            baffle_spacing = geom.get("baffle_spacing", L * 0.2)
            baffle_spacing = _require_positive("Deflektör aralığı", baffle_spacing)
            layout_angle = geom.get("tube_layout_angle", "30")
            try:
                from tubesheet_component import tube_layout

                cap = tube_layout(
                    D_shell * 1000.0,
                    D_o * 1000.0,
                    pitch * 1000.0,
                    str(layout_angle),
                    int(N),
                    int(geom.get("tube_passes", self.tube_passes) or 1),
                )["capacity"]
                if cap < N:
                    _append_unique(
                        warnings,
                        f"Geometri uyarısı: {int(N)} boru Ø{D_shell * 1000:.0f} mm gövdeye sığmıyor "
                        f"(kapasite: {cap} boru).",
                    )
            except Exception:
                pass
            n_sp = max(1, int(self.shell_passes))
            C_prime = pitch - D_o  # clearance
            A_shell = (D_shell * baffle_spacing * C_prime / pitch) / n_sp
            A_shell = max(A_shell, 1e-6)
            G_s = m_out / A_shell  # shell-side mass velocity
            if layout_angle in ("30", "60"):
                D_e = (2.0 * np.sqrt(3.0) * pitch**2 - np.pi * D_o**2) / (np.pi * D_o)
            else:
                D_e = (4.0 * pitch**2 - np.pi * D_o**2) / (np.pi * D_o)
            D_e = max(D_e, 1e-6)
            if FLUIDS_AVAILABLE:
                Re_o = fluids_core.Reynolds(V=G_s / fluid_out.density, D=D_e, rho=fluid_out.density, mu=fluid_out.mu)
                Pr_o = fluids_core.Prandtl(Cp=fluid_out.cp, mu=fluid_out.mu, k=fluid_out.k_cond)
            else:
                Re_o = (G_s * D_e) / fluid_out.mu
                Pr_o = (fluid_out.cp * fluid_out.mu) / fluid_out.k_cond
            # Kern heat transfer correlation
            Nu_o = 0.36 * Re_o**0.55 * Pr_o ** (1.0 / 3.0) if Re_o > 2000 else 0.5 * Re_o**0.5 * Pr_o ** (1.0 / 3.0)
            # Faz F3: opsiyonel Bell-Delaware (rigorous rating)
            bd_j_factors = None
            if USE_BELL_DELAWARE and geom.get("h_o_method", "bell_delaware") != "kern":
                try:
                    # Layout-aware ideal tube-bank crossflow Nusselt number with smooth Re=800..1200 transition
                    S_m = _bell_crossflow_area(D_shell, D_o, pitch, baffle_spacing, layout_angle) / n_sp
                    Re_cross = (m_out / S_m) * D_o / fluid_out.mu
                    Nu_id = _bell_ideal_nu(Re_cross, Pr_o, layout_angle)

                    h_o_bd, j_factors = _bell_delaware_shell_h(
                        Nu_id,
                        fluid_out.k_cond,
                        D_o,
                        D_shell,
                        self.baffle_cut,
                        int(N),
                        L,
                        baffle_spacing,
                        Re_shell=Re_cross,
                        pitch=pitch,
                        layout=layout_angle,
                        shell_passes=n_sp,
                    )
                    h_o = h_o_bd
                    bd_j_factors = j_factors
                    warnings.append(
                        "Gövde-boru Bell-Delaware (rigorous): h_id="
                        f"{Nu_id * fluid_out.k_cond / D_o:.2f} W/m²K, "
                        f"J_c={j_factors['J_c']:.3f}, J_l={j_factors['J_l']:.3f}, "
                        f"J_b={j_factors['J_b']:.3f}, J_s={j_factors['J_s']:.2f}, J_r={j_factors['J_r']:.2f}"
                    )
                except Exception as exc:
                    warnings.append(f"Bell-Delaware uygulanamadı; Kern sonucu kullanıldı: {exc}")
                    h_o = (Nu_o * fluid_out.k_cond) / D_e
            else:
                h_o = (Nu_o * fluid_out.k_cond) / D_e
            eta_fin = 1.0
            warnings.append(
                f"Gövde-boru Kern referans: Re_s={Re_o:.0f}, Nu_s={Nu_o:.2f}, D_e={D_e:.4f}m"
                if bd_j_factors is not None
                else f"Gövde-boru Kern metodu: Re_s={Re_o:.0f}, Nu_s={Nu_o:.2f}, D_e={D_e:.4f}m"
            )
            if self.baffle_cut < 0.15 or self.baffle_cut > 0.45:
                _append_unique(
                    warnings,
                    f"Deflektör kesim oranı (baffle cut) = {self.baffle_cut:.2f} TEMA önerilen aralığı (%15–%45) dışında. "
                    "Kern metodu bu etkiyi doğrudan modellemez; Bell-Delaware yöntemi ile doğrulama önerilir.",
                )
        else:
            # Çift Borulu — annulus tarafı
            D_shell = geom.get("D_shell", D_o * 1.5)
            D_shell = _require_positive("Gövde iç çapı", D_shell)
            if D_shell <= D_o:
                raise InvalidGeometryError("Gövde iç çapı boru dış çapından büyük olmalıdır.")
            D_h_annulus = D_shell - D_o
            A_c_o = (np.pi * (D_shell**2 - D_o**2)) / 4.0
            A_c_o = max(A_c_o, 1e-6)
            v_out = m_out / (fluid_out.density * A_c_o)
            if FLUIDS_AVAILABLE:
                Re_o = fluids_core.Reynolds(V=v_out, D=D_h_annulus, rho=fluid_out.density, mu=fluid_out.mu)
                Pr_o = fluids_core.Prandtl(Cp=fluid_out.cp, mu=fluid_out.mu, k=fluid_out.k_cond)
            else:
                Re_o = (fluid_out.density * v_out * D_h_annulus) / fluid_out.mu
                Pr_o = (fluid_out.cp * fluid_out.mu) / fluid_out.k_cond

            n_factor_out = 0.4 if hot_is_tube else 0.3
            r_star = D_o / D_shell

            nu_lam_ann = 4.86 if (r_star <= 0 or r_star >= 1) else (3.66 + 1.2 * (r_star**-0.8))
            Nu_o = self._nusselt_internal(
                Re_o,
                Pr_o,
                n_factor_out,
                nu_lam_ann,
                "Dış taraf annulus",
                warnings,
            )
            h_o = (Nu_o * fluid_out.k_cond) / D_h_annulus
            eta_fin = 1.0

        # İki-fazlı mod: dış tarafta faz değişimi kontrolü (yoğuşma veya gövde tarafı kaynama)
        is_condensing_shell = (
            not hot_is_tube and getattr(self.hot_fluid, "h_fg", None) and not self.hot_fluid.single_phase
        )
        is_boiling_shell = hot_is_tube and getattr(self.cold_fluid, "h_fg", None) and not self.cold_fluid.single_phase
        is_two_phase_out = bool(geom.get("is_two_phase_shell", False)) or is_condensing_shell or is_boiling_shell
        h_tp_out = float(geom.get("h_two_phase_shell", 0.0) or geom.get("h_tp_shell", 0.0) or 0.0)
        if is_two_phase_out:
            if h_tp_out > 0:
                h_o = h_tp_out
                warnings.append(
                    f"Dış taraf iki-fazlı mod: h_o = {h_o:.0f} W/m²K (kullanıcı tanımlı taşınım katsayısı) uygulandı."
                )
            elif is_boiling_shell:
                h_o = BOILING_H_REPRESENTATIVE
                boiling_sat = _saturated_properties(fluid_out, fluid_out.calc_temp_c)
                if boiling_sat is None:
                    warnings.append(f"Gövde tarafı havuz kaynaması: h_o = {h_o:.0f} W/m²K temsili değeri uygulandı.")
            else:
                h_calc = None
                h_fg_val = getattr(fluid_out, "h_fg", None)
                sat_out = _saturated_properties(fluid_out, fluid_out.calc_temp_c)
                if sat_out is None and fluid_out.density > 200.0:  # elle girilen özellikler sıvı fazınkiyse kullanılır
                    sat_out = {
                        "rho_l": fluid_out.density,
                        "mu_l": fluid_out.mu,
                        "k_l": fluid_out.k_cond,
                        "rho_v": max(1.0, fluid_out.density * 0.01),
                    }
                if h_fg_val and sat_out:
                    try:
                        delta_t_sat = max(
                            1.0,
                            abs(float(fluid_out.calc_temp_c or 50.0) - float(fluid_in.calc_temp_c or 20.0)) / 2.0,
                        )
                        n_rows = max(1.0, np.sqrt(N))
                        rho_l, rho_v = sat_out["rho_l"], sat_out["rho_v"]
                        num = 9.81 * rho_l * (rho_l - rho_v) * (sat_out["k_l"] ** 3) * h_fg_val
                        den = sat_out["mu_l"] * (n_rows ** (2.0 / 3.0)) * D_o * delta_t_sat
                        if den > 0 and num > 0:
                            h_calc = 0.729 * ((num / den) ** 0.25)
                    except Exception:
                        pass
                if h_calc and h_calc > 0:
                    h_o = float(h_calc)
                    warnings.append(
                        f"Dış taraf iki-fazlı mod: Nusselt demet yoğuşması ile h_o = {h_o:.0f} W/m²K hesaplandı."
                    )
                else:
                    h_o = 3500.0
                    warnings.append(
                        f"Dış taraf iki-fazlı mod: h_o = {h_o:.0f} W/m²K temsili değeri uygulandı "
                        "(akışkanın sıvı faz özellikleri bilinmiyor)."
                    )

        A_i = np.pi * D_i * L * N
        A_o = np.pi * D_o * L * N

        if self.exchanger_type == EXCHANGER_TYPE_FINNED and geom.get("is_finned", False):
            fin_h = geom["fin_height"]
            fin_t = geom["fin_thickness"]
            fin_dens = geom["fin_density"]
            fin_type = geom.get("fin_type", "annular")
            N_fins_per_tube = fin_dens * L
            if fin_type == "plate" and geom.get("pitch") and geom.get("pitch_parallel"):
                p_t = geom["pitch"]
                p_l = geom["pitch_parallel"]
                A_fin_cell = max(0.0, 2.0 * (p_t * p_l - (np.pi * D_o**2) / 4.0))
                A_fin_total = N * N_fins_per_tube * A_fin_cell
            else:
                # Dairesel kanat (annular fin): 2 yüzey + uç alanı
                D_fin = D_o + 2.0 * fin_h
                A_fin_single = 2.0 * np.pi * fin_h * (D_o + fin_h) + np.pi * D_fin * fin_t
                A_fin_total = N * N_fins_per_tube * A_fin_single

            fraction_bare = max(0.0, 1.0 - fin_dens * fin_t)
            A_bare_total = A_o * fraction_bare
            A_total_out = A_bare_total + A_fin_total
        else:
            A_total_out = A_o
            A_bare_total = A_o
            A_fin_total = 0.0

        R_contact_total = 0.0
        if self.exchanger_type == EXCHANGER_TYPE_FINNED and geom.get("is_finned", False):
            fin_style = (
                geom.get("ache_fin_type")
                or geom.get("fin_style")
                or geom.get("fin_attachment")
                or geom.get("api661_fin_type")
            )
            matched_key = None
            if fin_style:
                fin_style_str = str(fin_style).strip()
                if fin_style_str in API661_FIN_TYPES:
                    matched_key = fin_style_str
                else:
                    for k in API661_FIN_TYPES:
                        if (
                            fin_style_str.lower() in k.lower()
                            or k.lower().startswith(fin_style_str.lower())
                            or fin_style_str.lower().split()[0] == k.lower().split()[0]
                        ):
                            matched_key = k
                            break
            if matched_key:
                fin_info = API661_FIN_TYPES[matched_key]
                limit_t = fin_info["max_temp_c"]
                r_c = fin_info["contact_resistance"]
                R_contact_total = r_c / max(A_o, 1e-12)  # temas, kanat yüzeyinde değil boru dış yüzeyindedir

                T_eval = fluid_in.calc_temp_c if hot_is_tube else fluid_out.calc_temp_c
                t_hot_in_geom = geom.get("T_hot_in")
                if t_hot_in_geom is not None:
                    T_eval = max(T_eval, float(t_hot_in_geom)) if T_eval is not None else float(t_hot_in_geom)
                if T_eval is not None and T_eval > limit_t:
                    _append_unique(
                        warnings,
                        f"API 661 Uyarısı: '{matched_key}' kanat için izin verilen sürekli çalışma sıcaklığı "
                        f"{limit_t:.0f} °C'dir. Proses sıcaklığı ({T_eval:.1f} °C) sınırı aşıyor; "
                        "mekanik gevşeme ve ısıl temas kaybı riski!",
                    )

        def outer_efficiency(h_film: float) -> tuple[float, float]:
            """(kanat verimi, yüzey verimi): son film katsayısıyla, η_o·A = A_çıplak + η_f·A_kanat."""
            if A_fin_total <= 0.0:
                return 1.0, 1.0
            eta = _fin_efficiency(
                geom.get("fin_type", "annular"),
                h_film,
                geom["k_fin"],
                geom["fin_thickness"],
                geom["fin_height"],
                D_o,
                pitch=pitch,
                pitch_parallel=geom.get("pitch_parallel", pitch),
                staggered=geom.get("tube_arrangement", "staggered") == "staggered",
            )
            return eta, max(0.01, min(1.0, float((A_bare_total + eta * A_fin_total) / A_total_out)))

        def overall_ua(h_in: float, h_out: float) -> float:
            _, eta = outer_efficiency(h_out)
            # Dış kirlenme de kanat üzerindedir, bu yüzden yüzey verimiyle birlikte alınır
            r_out = (1.0 / h_out + max(0.0, R_f_o)) / (A_total_out * eta) + R_contact_total
            return 1.0 / (1.0 / (h_in * A_i) + max(0.0, R_f_i) / A_i + R_wall + r_out)

        # 1) Kaynama katsayısı ısı akısına, akı da U'ya bağlıdır: Sieder-Tate'ten ÖNCE yakınsatılır
        dt_boiling = (geom.get("T_hot_in") or self.hot_fluid.calc_temp_c or 0.0) - (self.cold_fluid.calc_temp_c or 0.0)
        h_fg_cold = self.cold_fluid.h_fg
        boiling_ctx: tuple[dict[str, float], float] | None = (
            (boiling_sat, h_fg_cold)
            if (boiling_sat is not None and h_fg_cold is not None and h_fg_cold > 0 and dt_boiling > 0 and HT_AVAILABLE)
            else None
        )

        def _converge_boiling(
            h_in_cur: float, h_out_cur: float, sat: dict[str, float], h_fg_val: float
        ) -> tuple[float, float, float]:
            inside = not hot_is_tube
            C_hot = m_hot * self.hot_fluid.cp
            flux_local = 0.0
            for _ in range(100):
                ua = overall_ua(h_in_cur, h_out_cur)
                duty = min(C_hot * (1.0 - np.exp(-ua / C_hot)) * dt_boiling, m_cold * h_fg_val)
                flux_local = duty / (A_i if inside else A_total_out)
                if inside:
                    h_new = _flow_boiling_h(flux_local, m_in / n_tubes_per_pass, D_i, sat)
                else:
                    h_new = ht.boiling_nucleic.Cooper(P=sat["p_sat"], Pc=sat["p_crit"], MW=sat["mw"], q=flux_local)
                h_old = h_in_cur if inside else h_out_cur
                h_mix = 0.5 * (h_old + h_new)
                h_in_cur, h_out_cur = (h_mix, h_out_cur) if inside else (h_in_cur, h_mix)
                if abs(h_new - h_old) < 1e-4 * h_old:
                    break
            return h_in_cur, h_out_cur, flux_local

        flux = 0.0
        if boiling_ctx is not None:
            b_sat, b_hfg = boiling_ctx
            h_i, h_o, flux = _converge_boiling(h_i, h_o, b_sat, b_hfg)

        # 2) Sieder-Tate çeper viskozite düzeltmesi (tüm dirençler dahil ayrı T_w_in / T_w_out)
        if SIEDER_TATE_CORRECTION:
            T_in_ref = fluid_in.calc_temp_c
            T_out_ref = fluid_out.calc_temp_c
            if T_in_ref is not None and T_out_ref is not None:
                corr_in = 1.0
                corr_out = 1.0
                T_w_in = (T_in_ref + T_out_ref) / 2.0
                T_w_out = T_w_in
                h_i_base = h_i
                h_o_base = h_o
                in_is_liquid = (fluid_in.density or 0.0) >= 100.0
                out_is_liquid = (fluid_out.density or 0.0) >= 100.0
                for _ in range(max(1, int(SIEDER_TATE_ITERATIONS))):
                    _, eta_o_est = outer_efficiency(h_o)
                    r_conv_in = 1.0 / max(h_i * A_i, 1e-12)
                    r_f_in_t = max(0.0, R_f_i) / max(A_i, 1e-12)
                    r_f_out_t = max(0.0, R_f_o) / max(A_total_out * eta_o_est, 1e-12)
                    r_conv_out = 1.0 / max(h_o * eta_o_est * A_total_out, 1e-12)
                    r_tot = r_conv_in + r_f_in_t + R_wall + R_contact_total + r_f_out_t + r_conv_out
                    q_est = (T_in_ref - T_out_ref) / max(r_tot, 1e-12)
                    T_w_in = T_in_ref - q_est * (r_conv_in + r_f_in_t)
                    T_w_out = T_out_ref + q_est * (r_conv_out + r_f_out_t)
                    mu_w_in = fluid_in.viscosity_at(T_w_in) if (in_is_liquid and not is_two_phase_in) else None
                    mu_w_out = fluid_out.viscosity_at(T_w_out) if (out_is_liquid and not is_two_phase_out) else None
                    corr_in_new = min(2.0, max(0.5, (fluid_in.mu / mu_w_in) ** 0.14)) if mu_w_in else 1.0
                    corr_out_new = min(2.0, max(0.5, (fluid_out.mu / mu_w_out) ** 0.14)) if mu_w_out else 1.0
                    corr_in = 0.5 * corr_in + 0.5 * corr_in_new
                    corr_out = 0.5 * corr_out + 0.5 * corr_out_new
                    h_i = h_i_base * corr_in
                    h_o = h_o_base * corr_out
                if abs(corr_in - 1.0) > 0.01 or abs(corr_out - 1.0) > 0.01:
                    _append_unique(
                        warnings,
                        f"Sieder-Tate çeper viskozite düzeltmesi uygulandı: "
                        f"h_i ×{corr_in:.3f}, h_o ×{corr_out:.3f} (T_w={0.5 * (T_w_in + T_w_out):.1f} °C).",
                    )
            # Tek fazlı taraf güncellendiyse kaynama akısını bir dış geçişle yeniden yakınsat
            if boiling_ctx is not None:
                b_sat, b_hfg = boiling_ctx
                h_i, h_o, flux = _converge_boiling(h_i, h_o, b_sat, b_hfg)

        if boiling_ctx is not None:
            b_sat, b_hfg = boiling_ctx
            inside = not hot_is_tube
            if inside:
                warnings.append(
                    f"Boru içi kaynama: Liu-Winterton ile h_i = {h_i:.0f} W/m²K (akı {flux / 1000:.1f} kW/m²)."
                )
            else:
                warnings.append(
                    f"Gövde tarafı havuz kaynaması: Cooper ile h_o = {h_o:.0f} W/m²K (akı {flux / 1000:.1f} kW/m²)."
                )
                critical = ht.boiling_nucleic.Zuber(
                    sigma=b_sat["sigma"],
                    Hvap=b_hfg,
                    rhol=b_sat["rho_l"],
                    rhog=b_sat["rho_v"],
                )
                if flux > critical:
                    warnings.append(
                        f"Isı akısı kritik değeri aşıyor ({flux / 1000:.0f} > {critical / 1000:.0f} kW/m²): film kaynaması "
                        "oluşabilir, h_o gerçekte çok daha düşük olur."
                    )

        eta_fin, eta_o = outer_efficiency(h_o)
        U_A_total = overall_ua(h_i, h_o)

        self.U = U_A_total / A_total_out
        self.A = A_total_out

        # --- BASINÇ DÜŞÜŞÜ (ΔP) ---
        delta_p_tube = 0.0
        delta_p_shell = 0.0

        try:
            # Tube-side pressure drop (akış boyu L * tube_passes)
            if FLUIDS_AVAILABLE:
                f_i = fluids.friction_factor(Re=Re_i, eD=TUBE_WALL_ROUGHNESS / D_i)
            else:
                if Re_i < 2000:
                    f_i = 64.0 / max(Re_i, 1)
                elif Re_i >= 3000:
                    f_i = (0.79 * np.log(Re_i) - 1.64) ** -2
                else:
                    w = (Re_i - 2000.0) / 1000.0
                    f_lam = 64.0 / 2000.0
                    f_turb = (0.79 * np.log(3000.0) - 1.64) ** -2
                    f_i = (1.0 - w) * f_lam + w * f_turb
            L_flow_tube = L * max(1, self.tube_passes)
            delta_p_tube = f_i * (L_flow_tube / D_i) * (fluid_in.density * v_in**2 / 2.0)
            if Re_i < 2300:
                delta_p_tube *= 1.1  # approximate laminar correction for developing flow
            # Giriş/çıkış/nozul lokal kayıpları (tek geçişte K=1.5, çok geçişte dönüş kafaları dahil)
            k_heads = LOCAL_LOSS_VELOCITY_HEADS_PER_PASS * self.tube_passes if self.tube_passes > 1 else 1.5
            delta_p_local = k_heads * (fluid_in.density * v_in**2 / 2.0)
            delta_p_tube += delta_p_local
        except Exception as exc:
            warnings.append(f"Boru içi basınç düşüşü hesaplanamadı: {exc}")

        try:
            if self.exchanger_type == EXCHANGER_TYPE_FINNED:
                rows_in = geom.get("N_rows") or geom.get("N_L") or geom.get("N_longitudinal")
                N_tube_rows = max(1, int(rows_in or np.sqrt(N)))
                v_max = v_out  # already based on minimum free area
                if geom.get("is_finned", False):
                    s = (1.0 / geom["fin_density"]) - geom["fin_thickness"]
                    f_briggs = 37.86 * (max(Re_o, 1100) ** -0.316) * (geom.get("pitch", D_o * 2.0) / D_o) ** -0.927
                    delta_p_shell = f_briggs * N_tube_rows * fluid_out.density * v_max**2 / 2.0
                else:
                    # Çıplak demet: Jakob (1938) sürtünme bağıntısı, ΔP = 4·f·N·ρv²/2
                    st_d = max(geom.get("pitch", D_o * 2.0) / D_o, 1.05)
                    sl_d = max(geom.get("pitch_parallel", geom.get("pitch", D_o * 2.0)) / D_o, 1.05)
                    if geom.get("tube_arrangement", "staggered") == "inline":
                        f_jakob = 0.044 + 0.08 * sl_d / (st_d - 1.0) ** (0.43 + 1.13 / sl_d)
                    else:
                        f_jakob = 0.25 + 0.1175 / (st_d - 1.0) ** 1.08
                    f_jakob *= max(Re_o, 1000.0) ** (-0.15 if geom.get("tube_arrangement") == "inline" else -0.16)
                    delta_p_shell = 4.0 * f_jakob * N_tube_rows * fluid_out.density * v_max**2 / 2.0
            elif self.exchanger_type == EXCHANGER_TYPE_SHELL:
                if bd_j_factors is not None:
                    delta_p_shell = _bell_delaware_shell_dp(
                        m_out=m_out,
                        rho=fluid_out.density,
                        mu=fluid_out.mu,
                        D_shell=D_shell,
                        D_o=D_o,
                        pitch=pitch,
                        L=L,
                        baffle_spacing=baffle_spacing,
                        baffle_cut=float(geom.get("baffle_cut", 0.25) or 0.25),
                        layout_angle=str(layout_angle),
                        j_factors=bd_j_factors,
                        tube_count=int(N),
                        shell_passes=int(self.shell_passes),
                    )
                else:
                    N_b = max(1, int(L / baffle_spacing - 1))
                    f_kern = np.exp(0.576 - 0.19 * np.log(max(Re_o, 1.0)))
                    delta_p_shell = (
                        max(1, int(self.shell_passes))
                        * f_kern
                        * G_s**2
                        * D_shell
                        * (N_b + 1)
                        / (2.0 * fluid_out.density * max(D_e, 1e-6))
                    )
                # Faz B2: gövde giriş/çıkış nozul basınç düşüşü
                # ΔP_nozzle = N_noz · K · ρ·v_noz²/2 (K = SHELL_NOZZLE_VELOCITY_HEADS)
                D_noz = float(geom.get("nozzle_diameter", 0.0) or 0.0)
                if D_noz <= 0:
                    D_noz = 0.25 * D_shell  # nozul çapı girilmediyse TEMA tahmini
                    _append_unique(
                        warnings, f"Gövde nozul çapı girilmedi; D_noz = {D_noz * 1000:.0f} mm (0.25·D_s) varsayıldı."
                    )
                A_noz = np.pi * D_noz**2 / 4.0
                A_noz = max(A_noz, 1e-6)
                v_noz = m_out / (fluid_out.density * A_noz)
                delta_p_nozzle = SHELL_NOZZLE_COUNT * SHELL_NOZZLE_VELOCITY_HEADS * (fluid_out.density * v_noz**2 / 2.0)
                delta_p_shell += delta_p_nozzle
                warnings.append(f"Gövde nozul ΔP: v_noz={v_noz:.2f} m/s, ΔP_nozzle={delta_p_nozzle:.0f} Pa eklendi.")
                # Faz 2.3: TEMA RCB-4.61/4.62 Giriş nozulu momentum akısı (ρv²) ve çarpma plakası kontrolü
                rho_v2_noz = fluid_out.density * v_noz**2
                is_two_phase_imp = bool(is_two_phase_out) or not getattr(fluid_out, "single_phase", True)
                if is_two_phase_imp:
                    _append_unique(
                        warnings,
                        f"TEMA RCB-4.61: İki-fazlı/aşındırıcı servis (ρv² = {rho_v2_noz:.0f} kg/(m·s²), limit {TEMA_RHO_V2_LIMIT_EROSIVE:.0f}). "
                        "Giriş nozuluna impingement plate (çarptırma plakası) zorunludur.",
                    )
                elif fluid_out.density < 100.0:
                    _append_unique(
                        warnings,
                        f"TEMA RCB-4.61: Gaz/buhar akışında çarpma plakası (impingement plate) önerilir (ρv² = {rho_v2_noz:.0f} kg/(m·s²)).",
                    )
                elif rho_v2_noz > TEMA_RHO_V2_LIMIT:
                    _append_unique(
                        warnings,
                        f"TEMA RCB-4.61: Giriş nozulu ρv² = {rho_v2_noz:.0f} kg/(m·s²) > {TEMA_RHO_V2_LIMIT:.0f} limiti. "
                        "Giriş nozuluna impingement plate (çarptırma plakası) zorunludur.",
                    )
                if rho_v2_noz > 5953.0:
                    _append_unique(
                        warnings,
                        f"TEMA RCB-4.62: Giriş nozulu ρv² = {rho_v2_noz:.0f} kg/(m·s²) > 5953 mutlak üst sınırı aşıldı.",
                    )
                min_baffle = max(0.2 * D_shell, 0.0508)
                if baffle_spacing < min_baffle or baffle_spacing > 1.0 * D_shell:
                    _append_unique(
                        warnings,
                        f"TEMA RCB-4.51 şaşırtma aralığı uyarısı: B={baffle_spacing * 1000:.0f} mm "
                        f"({min_baffle * 1000:.0f} - {1.0 * D_shell * 1000:.0f} mm aralığında olmalıdır).",
                    )
                tube_mat_str = str(geom.get("tube_material", "") or "").lower()
                is_nonferrous = any(
                    k in tube_mat_str
                    for k in ("alüminyum", "aluminyum", "bakır", "bakir", "titanyum", "pirinç", "pirinc")
                )
                max_span = (52.0 if is_nonferrous else MAX_UNSUPPORTED_SPAN_FACTOR) * D_o
                span = 2.0 * baffle_spacing  # pencere borularında mesnetsiz açıklık
                if span > max_span:
                    _append_unique(
                        warnings,
                        f"TEMA desteklenmeyen boru boyu: 2 × baffle aralığı = {span * 1000:.0f} mm > "
                        f"{max_span * 1000:.0f} mm (limit). Titreşim riski — baffle aralığını düşürün.",
                    )
            elif self.exchanger_type == EXCHANGER_TYPE_DOUBLE:
                D_h_ann = geom.get("D_shell", D_o * 1.5) - D_o
                D_h_ann = max(D_h_ann, 1e-6)
                v_out = (m_out / fluid_out.density) / (np.pi * (D_shell**2 - D_o**2) / 4.0)
                r_s = D_o / max(D_shell, 1e-9)
                if 0.01 < r_s < 0.99:
                    f_re_lam = 64.0 / (((1.0 + r_s**2) / (1.0 - r_s) ** 2) + (1.0 + r_s) / ((1.0 - r_s) * np.log(r_s)))
                else:
                    f_re_lam = 96.0 if r_s >= 0.99 else 64.0
                re_safe = max(Re_o, 1.0)
                f_lam = f_re_lam / re_safe
                if re_safe <= 2300.0:
                    f_ann = f_lam
                else:
                    f_turb = (
                        fluids.friction_factor(Re=max(re_safe, 4000.0), eD=TUBE_WALL_ROUGHNESS / D_h_ann)
                        if FLUIDS_AVAILABLE
                        else (0.79 * np.log(max(re_safe, 4000.0)) - 1.64) ** -2
                    )
                    if re_safe >= 4000.0:
                        f_ann = f_turb
                    else:
                        w = (re_safe - 2300.0) / 1700.0
                        f_ann = (1.0 - w) * f_lam + w * f_turb
                delta_p_shell = f_ann * (L / D_h_ann) * (fluid_out.density * v_out**2 / 2.0)
        except Exception as exc:
            warnings.append(f"Dış taraf basınç düşüşü hesaplanamadı: {exc}")

        # --- POMPA / FAN GÜCÜ (Faz 2.1) ---
        pump_power_tube = 0.0
        pump_power_shell = 0.0
        try:
            vol_flow_tube = m_in / fluid_in.density
            eta_tube = self.fan_efficiency if fluid_in.density < 100.0 else self.pump_efficiency
            pump_power_tube = vol_flow_tube * delta_p_tube / eta_tube
        except Exception as exc:
            warnings.append(f"Boru tarafı pompa gücü hesaplanamadı: {exc}")
        try:
            vol_flow_shell = m_out / fluid_out.density
            eta_shell = self.fan_efficiency if fluid_out.density < 100.0 else self.pump_efficiency
            pump_power_shell = vol_flow_shell * delta_p_shell / eta_shell
        except Exception as exc:
            warnings.append(f"Gövde/kanat tarafı fan gücü hesaplanamadı: {exc}")

        pump_power_tube_el = pump_power_tube / ((0.95 * 0.92) if fluid_in.density < 100.0 else 0.92)
        pump_power_shell_el = pump_power_shell / ((0.95 * 0.92) if fluid_out.density < 100.0 else 0.92)

        v_cross_flow = (
            (G_s / fluid_out.density)
            if (self.exchanger_type == EXCHANGER_TYPE_SHELL and "G_s" in locals() and fluid_out.density > 0)
            else v_out
        )

        # API 661 Air-cooled parameters
        v_face = (
            float(m_out / (fluid_out.density * max(1e-6, W_estimate * L)))
            if (self.exchanger_type == EXCHANGER_TYPE_FINNED and "W_estimate" in locals() and fluid_out.density > 0)
            else float(geom.get("api_face_velocity", 0.0) or 0.0)
        )
        bundle_width = (
            float(W_estimate)
            if (self.exchanger_type == EXCHANGER_TYPE_FINNED and "W_estimate" in locals())
            else float(geom.get("bundle_width", 0.0) or 0.0)
        )
        bundle_length = float(L)
        geom["api_face_velocity"] = v_face
        geom["bundle_width"] = bundle_width
        geom["bundle_length"] = bundle_length
        if self.exchanger_type == EXCHANGER_TYPE_FINNED:
            geom["v_air_m3_s"] = vol_flow_shell
            geom["dp_static_pa"] = delta_p_shell

        provenance = {
            "standards": [
                "ASME BPVC Section VIII Div 1",
                "TEMA Standards 10th Edition" if self.exchanger_type == EXCHANGER_TYPE_SHELL else "API 661 / ISO 13706",
            ],
            "correlations": {
                "tube_htc": "Gnielinski (Re >= 2300) / Hausen (Laminar)",
                "shell_htc": "Bell-Delaware analytical"
                if self.exchanger_type == EXCHANGER_TYPE_SHELL
                else "Briggs-Young / ESDU",
                "pressure_drop": "Darcy-Weisbach (Moody f)"
                if self.exchanger_type == EXCHANGER_TYPE_SHELL
                else "Robinson-Briggs",
            },
            "validity": {
                "Re_tube": round(Re_i, 1),
                "Re_shell": round(Re_o, 1),
                "is_turbulent_tube": bool(Re_i >= 4000),
                "is_turbulent_shell": bool(Re_o >= 1000),
            },
        }

        return {
            "U": self.U,
            "A_total": self.A,
            "A_bare_total": A_bare_total,
            "A_fin_total": A_fin_total,
            "h_i": h_i,
            "h_o": h_o,
            "Re_i": Re_i,
            "Re_o": Re_o,
            "R_wall": R_wall,
            "R_f_i": R_f_i,
            "R_f_o": R_f_o,
            "R_f_i_total": R_f_i / A_i,
            "R_f_o_total": R_f_o / (A_total_out * eta_o),
            "eta_fin": eta_fin,
            "eta_o": eta_o,
            "delta_p_tube": delta_p_tube,
            "delta_p_shell": delta_p_shell,
            "pump_power_tube": pump_power_tube,
            "pump_power_shell": pump_power_shell,
            "pump_power_tube_el": pump_power_tube_el,
            "pump_power_shell_el": pump_power_shell_el,
            "v_cross": v_cross_flow,
            "v_tube": v_in,
            "rho_shell": fluid_out.density,
            "rho_tube": fluid_in.density,
            "shell_passes": self.shell_passes,
            "tube_passes": self.tube_passes,
            "baffle_cut": self.baffle_cut,
            "api_face_velocity": v_face,
            "bundle_width": bundle_width,
            "bundle_length": bundle_length,
            "provenance": provenance,
            "status": "warning" if warnings else "ok",
            "warnings": warnings,
        }

    def run_solvers(self, m_hot: float, m_cold: float, T_hot_in: float, T_cold_in: float) -> list[dict]:
        """Dört çözücüyü de çalıştırıp bağımsız doğrulama (cross-check) listesi döndürür.

        [custom ε-NTU, custom LMTD, ht ε-NTU, ht LMTD]. UI'lardaki tekrarı ortadan kaldırır.
        """
        results = [
            self.solve_ntu(m_hot, m_cold, T_hot_in, T_cold_in, source="custom"),
            self.solve_custom_lmtd(m_hot, m_cold, T_hot_in, T_cold_in),
            self.solve_ntu(m_hot, m_cold, T_hot_in, T_cold_in, source="ht"),
            self.solve_lmtd(m_hot, m_cold, T_hot_in, T_cold_in, source="ht"),
        ]
        for result in results:
            dt1, dt2 = self._terminal_temperature_differences(
                T_hot_in, T_cold_in, result["T_hot_out [C]"], result["T_cold_out [C]"]
            )
            # Q=0 veya sıfır uç farkında LMTD/F tanımsızdır; alan yazılmaz, arayüz "—" gösterir
            if result["Q [W]"] > 0 and dt1 > 0 and dt2 > 0:
                lmtd = dt1 if abs(dt1 - dt2) < 1e-06 else (dt1 - dt2) / np.log(dt1 / dt2)
                result["LMTD"] = float(lmtd)
                # F = Q / (U·A·LMTD): çözücünün kendi bağıntısıyla tutarlı kalır
                result["F"] = float(result["Q [W]"] / (self.U * self.A * lmtd))
        return results

    def solve_with_refinement(
        self,
        m_hot: float,
        m_cold: float,
        T_hot_in: float,
        T_cold_in: float,
        rebuild,
        max_iterations: int = 8,
        tol: float = 0.25,
    ):
        """Dört çözücüyü koşturup ortalama (midpoint) sıcaklıkta özellik iyileştirmesi yapar (Faz E1).

        *rebuild(T_hot_mid, T_cold_mid, m_hot, m_cold)*, belirtilen ortalama
        sıcaklıklarda eşanjörü ve U/A'yı yeniden kuran bir geri çağrı olmalı ve
        (m_hot, m_cold, hx) üçlüsünü döndürmelidir. Bu, masaüstü ve web
        arayüzlerindeki tekrarlanan ortalama sıcaklık döngüsünü ortadan kaldırır.

        Döndürür: (m_hot, m_cold, self, crosscheck_results)
        """
        results = list(self.run_solvers(m_hot, m_cold, T_hot_in, T_cold_in))
        t_h_mid_prev = (T_hot_in + results[0]["T_hot_out [C]"]) / 2.0
        t_c_mid_prev = (T_cold_in + results[0]["T_cold_out [C]"]) / 2.0
        converged = False
        dh_err = 0.0
        dc_err = 0.0
        for it in range(max_iterations):
            m_hot, m_cold, hx = rebuild(t_h_mid_prev, t_c_mid_prev, m_hot, m_cold)
            self.hot_fluid = hx.hot_fluid
            self.cold_fluid = hx.cold_fluid
            self.U = hx.U
            self.A = hx.A
            self.pump_efficiency = getattr(hx, "pump_efficiency", self.pump_efficiency)
            self.fan_efficiency = getattr(hx, "fan_efficiency", self.fan_efficiency)
            self.tube_passes = getattr(hx, "tube_passes", self.tube_passes)
            self.shell_passes = getattr(hx, "shell_passes", self.shell_passes)
            self.baffle_cut = getattr(hx, "baffle_cut", self.baffle_cut)
            self.hot_is_tube = getattr(hx, "hot_is_tube", self.hot_is_tube)
            results = list(hx.run_solvers(m_hot, m_cold, T_hot_in, T_cold_in))
            t_ho = results[0]["T_hot_out [C]"]
            t_co = results[0]["T_cold_out [C]"]
            t_h_mid = (T_hot_in + t_ho) / 2.0
            t_c_mid = (T_cold_in + t_co) / 2.0
            dh_err = abs(t_h_mid - t_h_mid_prev)
            dc_err = abs(t_c_mid - t_c_mid_prev)
            if dh_err < tol and dc_err < tol:
                converged = True
                break
            if it == 0:
                t_h_mid_prev = t_h_mid
                t_c_mid_prev = t_c_mid
            else:
                t_h_mid_prev = 0.5 * t_h_mid_prev + 0.5 * t_h_mid
                t_c_mid_prev = 0.5 * t_c_mid_prev + 0.5 * t_c_mid
        if not converged:
            results[0].setdefault("warnings", [])
            _append_unique(
                results[0]["warnings"],
                f"Ortalama sıcaklık iyileştirme döngüsü {max_iterations} iterasyonda tam yakınsamadı "
                f"(son ΔT_mid: sıcak {dh_err:.2f} °C, soğuk {dc_err:.2f} °C).",
            )
        return m_hot, m_cold, self, results

    def cross_check(self, m_hot: float, m_cold: float, T_hot_in: float, T_cold_in: float):
        """Dört farklı kombinasyonu hesaplar ve birbirleriyle kıyaslar."""
        res_ntu_custom, res_custom_lmtd, res_ntu_ht, res_lmtd_ht = self.run_solvers(m_hot, m_cold, T_hot_in, T_cold_in)

        print(f"| {'Method':<20} | {'Source':<10} | {'Q [W]':<15} | {'T_h_out [C]':<15} | {'T_c_out [C]':<15} |")
        print("-" * 86)

        results = [res_ntu_custom, res_ntu_ht, res_lmtd_ht]
        for r in results:
            print(
                f"| {r['Method']:<20} | {r['Source']:<10} | {r['Q [W]']:<15.2f} | {r['T_hot_out [C]']:<15.2f} | {r['T_cold_out [C]']:<15.2f} |"
            )

        print("-" * 86)
        q_ntu = res_ntu_custom["Q [W]"]
        q_lmtd = res_lmtd_ht["Q [W]"]
        diff_pct = abs(q_ntu - q_lmtd) / q_ntu * 100 if q_ntu > 0 else 0
        print(f"--> Epsilon-NTU ve LMTD Metotları Arası Fark: %{diff_pct:.4f}")

        q_ht = res_ntu_ht["Q [W]"]
        diff_ht_pct = abs(q_ntu - q_ht) / q_ntu * 100 if q_ntu > 0 else 0
        print(f"--> Custom Kod ve 'ht' Kütüphanesi Arası Fark: %{diff_ht_pct:.4f}")

    def plot_temperature_profile(self, result: dict, fig: Any = None) -> Any:
        if fig is None:
            fig = Figure(figsize=TEMP_PROFILE_SIZE)
        else:
            fig.clear()
        ax = fig.add_subplot(111)
        Th_in = result.get("T_hot_in [C]")
        Tc_in = result.get("T_cold_in [C]")
        if Th_in is None or Tc_in is None:
            raise InvalidInputError("Temperature profile requires inlet temperatures in the result.")
        Th_out = result["T_hot_out [C]"]
        Tc_out = result["T_cold_out [C]"]
        x = np.linspace(0.0, 1.0, 50)
        Th = Th_in + (Th_out - Th_in) * x
        if self.flow_type == "counter":
            Tc = Tc_out + (Tc_in - Tc_out) * x
            cold_label = "Cold fluid, opposite direction"
        elif self.flow_type == "parallel":
            Tc = Tc_in + (Tc_out - Tc_in) * x
            cold_label = "Cold fluid"
        else:
            Tc = Tc_in + (Tc_out - Tc_in) * (1.0 - np.exp(-3.0 * x)) / (1.0 - np.exp(-3.0))
            cold_label = "Cold fluid, representative crossflow"
        ax.plot(x, Th, color=PALETTE["hot_in"], lw=3, label="Hot fluid", zorder=3)
        ax.plot(x, Tc, color=PALETTE["cold_in"], lw=3, label=cold_label, zorder=3)
        ax.fill_between(x, Tc, Th, color=PALETTE["fill_between"], alpha=0.1, zorder=1)
        ax.set_xlabel("Normalized heat transfer length")
        ax.set_ylabel("Temperature [°C]")
        ax.set_title("Temperature Profile")
        for _val, label, color, pos in [
            (Th_in, f"Hot in {Th_in:.1f} °C", PALETTE["hot_in"], (0.02, Th_in)),
            (Th_out, f"Hot out {Th_out:.1f} °C", PALETTE["hot_out"], (0.98, Th_out)),
            (Tc_in, f"Cold in {Tc_in:.1f} °C", PALETTE["cold_in"], (0.02, Tc_in)),
            (Tc_out, f"Cold out {Tc_out:.1f} °C", PALETTE["cold_out"], (0.98, Tc_out)),
        ]:
            ax.annotate(
                label,
                xy=pos,
                xytext=(pos[0], pos[1] + (Th_in - Tc_in) * 0.06),
                fontsize=9,
                color=color,
                fontweight="semibold",
                ha="left" if pos[0] < 0.5 else "right",
                va="bottom",
                arrowprops=dict(arrowstyle="->", color=color, lw=1.2),
            )
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=2, frameon=True)
        fig.tight_layout()
        return fig

    def plot_enhanced_schematic(self, result: dict | None = None, fig: Any = None) -> Any:
        if fig is None:
            fig = Figure(figsize=SCHEMATIC_SIZE)
        else:
            fig.clear()
        ax = fig.add_subplot(111)
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 5)
        ax.axis("off")

        ax.add_patch(
            patches.Shadow(
                patches.FancyBboxPatch(
                    (2.05, 1.05),
                    6,
                    3,
                    boxstyle="round,pad=0.1",
                    linewidth=1.8,
                    edgecolor=PALETTE["body_edge"],
                    facecolor=PALETTE["body_fill"],
                ),
                0.08,
                -0.08,
            )
        )
        body = patches.FancyBboxPatch(
            (2, 1),
            6,
            3,
            boxstyle="round,pad=0.1",
            linewidth=2,
            edgecolor=PALETTE["body_edge"],
            facecolor=PALETTE["body_fill"],
        )
        ax.add_patch(body)

        tube_rows = 5
        tubes_per_row = 9
        for row in range(tube_rows):
            y = 1.4 + row * 3.2 / (tube_rows - 1)
            offset = 0.22 if row % 2 else 0.0
            for col in range(tubes_per_row):
                x = 2.45 + offset + col * 5.5 / (tubes_per_row - 1)
                ax.add_patch(
                    patches.Circle(
                        (x, y),
                        0.075,
                        facecolor=PALETTE["tube_fill"],
                        edgecolor=PALETTE["tube_edge"],
                        lw=0.6,
                        zorder=2,
                    )
                )

        def temp_label(key, prefix):
            if not result or result.get(key) is None:
                return prefix
            return f"{prefix}\n{result[key]:.1f} °C"

        flow_type_display = self.flow_type.replace("_", " ").title()
        ax.text(
            5,
            4.55,
            flow_type_display,
            ha="center",
            va="center",
            fontsize=14,
            fontweight="bold",
            color=PALETTE["text_dark"],
        )
        ax.text(
            5,
            4.55 - 0.25,
            self._exchanger_name(),
            ha="center",
            va="center",
            fontsize=10,
            fontweight="normal",
            color=PALETTE["text_muted"],
        )

        def arrow(x, y, dx, dy, color, label, ox=0.0, oy=0.3):
            ax.annotate(
                "",
                xy=(x + dx, y + dy),
                xytext=(x, y),
                arrowprops=dict(arrowstyle="-|>", lw=3.5, color=color),
            )
            ax.text(
                x + dx / 2 + ox,
                y + dy / 2 + oy,
                label,
                color=color,
                fontweight="bold",
                ha="center",
                va="center",
                fontsize=10,
                bbox=dict(boxstyle="round,pad=0.15", facecolor="white", edgecolor=color, lw=0.8),
            )

        if self.flow_type == "parallel":
            arrow(1, 4, 1.5, 0, PALETTE["hot_in"], temp_label("T_hot_in [C]", f"Hot In\n{self.hot_fluid.name}"))
            arrow(7.5, 4, 1.5, 0, PALETTE["hot_out"], temp_label("T_hot_out [C]", "Hot Out"))
            arrow(1, 2, 1.5, 0, PALETTE["cold_in"], temp_label("T_cold_in [C]", f"Cold In\n{self.cold_fluid.name}"))
            arrow(7.5, 2, 1.5, 0, PALETTE["cold_out"], temp_label("T_cold_out [C]", "Cold Out"))
        elif self.flow_type == "counter":
            arrow(1, 4, 1.5, 0, PALETTE["hot_in"], temp_label("T_hot_in [C]", f"Hot In\n{self.hot_fluid.name}"))
            arrow(7.5, 4, 1.5, 0, PALETTE["hot_out"], temp_label("T_hot_out [C]", "Hot Out"))
            arrow(9, 2, -1.5, 0, PALETTE["cold_in"], temp_label("T_cold_in [C]", f"Cold In\n{self.cold_fluid.name}"))
            arrow(2.5, 2, -1.5, 0, PALETTE["cold_out"], temp_label("T_cold_out [C]", "Cold Out"))
        else:
            arrow(1, 3, 1.5, 0, PALETTE["cold_in"], temp_label("T_cold_in [C]", f"Cold In\n{self.cold_fluid.name}"))
            arrow(7.5, 3, 1.5, 0, PALETTE["cold_out"], temp_label("T_cold_out [C]", "Cold Out"))
            arrow(
                5,
                4.85,
                0,
                -1.0,
                PALETTE["hot_in"],
                temp_label("T_hot_in [C]", f"Hot In\n{self.hot_fluid.name}"),
                ox=1.1,
                oy=-0.05,
            )
            arrow(5, 1.15, 0, -1.0, PALETTE["hot_out"], temp_label("T_hot_out [C]", "Hot Out"), ox=1.0, oy=-0.05)

        fig.tight_layout()
        return fig

    def _exchanger_name(self) -> str:
        from config import EXCHANGER_TYPES

        return EXCHANGER_TYPES.get(self.exchanger_type, self.exchanger_type)
