"""ORC (Organic Rankine Cycle) and Thermal Oil Closed-Loop Thermodynamic System Model.

Models:
1. Flue Gas Waste Heat Recovery Boiler (WHRU / Kazan)
2. Thermal Oil Circulation Pump
3. Proportional 3-Way By-Pass Valve & Bypass Line
4. Thermal Oil - Cyclopentane Superheater (Aşırı Kızdırıcı)
5. Thermal Oil - Cyclopentane Preheater & Evaporator (Ön Isıtıcı & Evaporatör) - in SERIES
6. Cyclopentane Thermodynamic State & Net ORC Power Calculation
"""

from __future__ import annotations

import math
from typing import Any

from exceptions import InvalidInputError
from fluids_db import get_fluid_data, materialize_fluid_data

CONDENSER_MIN_APPROACH_K = 3.0
THERMINOL66_MAX_BULK_C = 345.0  # Eastman üst sınırı, yığın sıcaklığı
_T66_DATA = get_fluid_data("Therminol 66")


def therminol66_cp(temp_c: float) -> float:
    """Specific heat of Therminol 66 [J/kg.K] as function of T [°C] (Eastman table)."""
    t = max(0.0, min(360.0, temp_c))
    return float(materialize_fluid_data(_T66_DATA, t)["cp"])


def therminol66_density(temp_c: float) -> float:
    """Density of Therminol 66 [kg/m³] as function of T [°C] (Eastman table)."""
    t = max(0.0, min(360.0, temp_c))
    return float(materialize_fluid_data(_T66_DATA, t)["density"])


def therminol66_viscosity(temp_c: float) -> float:
    """Dynamic viscosity of Therminol 66 [Pa·s] as function of T [°C] (Eastman table)."""
    t = max(0.0, min(360.0, temp_c))
    return float(materialize_fluid_data(_T66_DATA, t)["mu"])


def therminol66_vapor_pressure(temp_c: float) -> float:
    """Vapor pressure of Therminol 66 [Pa] as function of T [°C] (Eastman-fitted Antoine)."""
    t = max(0.0, min(360.0, temp_c))
    # Eastman datasheet fit: ~0.017 bar @ 200 °C, ~0.305 bar @ 300 °C, ~1.01 bar @ 359 °C
    log10_p_bar = 4.190 - (2235.0 / (t + 175.0))
    p_bar = 10.0 ** max(-6.0, min(1.0, log10_p_bar))
    return max(10.0, p_bar * 1e5)


def calc_pipe_darcy(
    di_mm: float,
    length_m: float,
    mass_flow_kg_s: float,
    rho: float,
    mu: float = 0.002,
    roughness_mm: float = 0.045,
) -> dict[str, float]:
    """Calculate Darcy-Weisbach pipe pressure drop with smooth transition zone."""
    d_m = max(0.01, di_mm / 1000.0)
    l_m = max(0.1, length_m)
    rough_m = max(1e-6, roughness_mm / 1000.0)
    area = (math.pi * d_m * d_m) / 4.0
    v = (mass_flow_kg_s / rho) / area if mass_flow_kg_s > 0 and area > 0 and rho > 0 else 0.0
    re = (rho * v * d_m) / mu if v > 0 and mu > 0 else 0.0

    f = 0.02
    if re > 0:
        if re < 2300:
            f = 64.0 / re
        elif re < 4000:
            f_lam_trans = 64.0 / 2300.0
            term1 = (rough_m / d_m) / 3.7
            term2 = 5.74 / (4000.0**0.9)
            f_turb_trans = 0.25 / ((math.log10(term1 + term2)) ** 2)
            weight = (re - 2300.0) / (4000.0 - 2300.0)
            f = (1.0 - weight) * f_lam_trans + weight * f_turb_trans
        else:
            term1 = (rough_m / d_m) / 3.7
            term2 = 5.74 / (re**0.9)
            f = 0.25 / ((math.log10(term1 + term2)) ** 2)
            f = max(0.008, min(0.08, f))
    f = max(0.008, f)
    dp_pa = f * (l_m / d_m) * (rho * v * v / 2.0)
    dp_bar = dp_pa / 1e5
    return {"v": v, "re": re, "f": f, "dp_bar": dp_bar, "dp_pa": dp_pa}


def cyclopentane_tsat(p_bar: float) -> float:
    """Saturation temperature of Cyclopentane [°C] at pressure P [bar].

    Calibrated via CoolProp Helmholtz EOS with NIST Antoine fallback.
    """
    p = max(0.2, min(40.0, p_bar))
    try:
        import CoolProp.CoolProp as CP

        return float(CP.PropsSI("T", "P", p * 1e5, "Q", 0, "Cyclopentane") - 273.15)
    except Exception:
        p_mmhg = p * 750.06168
        log_p = math.log10(p_mmhg)
        denom = 6.88676 - log_p
        if denom <= 0.05:
            return 238.6  # Near critical temperature
        return (1121.1 / denom) - 230.56


def cyclopentane_hfg(t_sat_c: float) -> float:
    """Latent heat of vaporization of Cyclopentane [J/kg] at T_sat [°C]."""
    t = max(20.0, min(235.0, t_sat_c))
    try:
        import CoolProp.CoolProp as CP

        t_k = t + 273.15
        h_l = CP.PropsSI("H", "T", t_k, "Q", 0, "Cyclopentane")
        h_v = CP.PropsSI("H", "T", t_k, "Q", 1, "Cyclopentane")
        return max(50000.0, float(h_v - h_l))
    except Exception:
        t_crit = 238.6
        delta_t = max(1.0, t_crit - t)
        return 395000.0 * (delta_t / (t_crit - 49.25)) ** 0.38


def cyclopentane_properties(
    p_evap_bar: float,
    t_sup_c: float | None = None,
    t_in_c: float = 45.0,
    p_cond_bar: float = 1.5,
) -> dict[str, Any]:
    """Calculate real-fluid Helmholtz thermodynamic properties for Cyclopentane.

    Returns saturation temperatures, enthalpy changes (preheater, evaporator latent heat,
    superheat), and isentropic turbine expansion enthalpy drop.
    """
    p_evap = max(1.0, min(38.0, p_evap_bar))
    p_cond = max(0.5, min(p_evap - 0.2, p_cond_bar))
    p_evap_pa = p_evap * 1e5
    p_cond_pa = p_cond * 1e5

    try:
        import CoolProp.CoolProp as CP

        t_sat = float(CP.PropsSI("T", "P", p_evap_pa, "Q", 0, "Cyclopentane") - 273.15)
        h_l = float(CP.PropsSI("H", "P", p_evap_pa, "Q", 0, "Cyclopentane"))
        h_v = float(CP.PropsSI("H", "P", p_evap_pa, "Q", 1, "Cyclopentane"))
        h_fg = max(50000.0, h_v - h_l)
        h_in = float(CP.PropsSI("H", "P", p_evap_pa, "T", t_in_c + 273.15, "Cyclopentane"))
        rho_l_cond = float(CP.PropsSI("D", "P", p_cond_pa, "Q", 0, "Cyclopentane"))

        t_sup = max(t_sat, float(t_sup_c if t_sup_c is not None else t_sat + 15.0))
        if t_sup <= t_sat + 0.1:
            h_sup = h_v
            s_sup = float(CP.PropsSI("S", "P", p_evap_pa, "Q", 1, "Cyclopentane"))
        else:
            h_sup = float(CP.PropsSI("H", "P", p_evap_pa, "T", t_sup + 273.15, "Cyclopentane"))
            s_sup = float(CP.PropsSI("S", "P", p_evap_pa, "T", t_sup + 273.15, "Cyclopentane"))

        # Isentropic turbine expansion to condenser pressure (Cyclopentane is a dry fluid,
        # expanding into superheated vapor region without droplets)
        h_turb_is = float(CP.PropsSI("H", "P", p_cond_pa, "S", s_sup, "Cyclopentane"))
        dh_is = max(0.0, h_sup - h_turb_is)
        cp_v = (
            max(1400.0, (h_sup - h_v) / (t_sup - t_sat))
            if t_sup > t_sat + 0.5
            else float(CP.PropsSI("C", "P", p_evap_pa, "Q", 1, "Cyclopentane"))
        )

        return {
            "T_sat_C": t_sat,
            "h_l": h_l,
            "h_v": h_v,
            "h_fg": h_fg,
            "h_in": h_in,
            "h_sup": h_sup,
            "dh_is": dh_is,
            "rho_l_cond": rho_l_cond,
            "cp_v": cp_v,
            "engine": "CoolProp Helmholtz EOS",
        }
    except Exception:
        # Calibrated NIST Antoine & Watson fallback
        t_sat = cyclopentane_tsat(p_evap)
        h_fg = cyclopentane_hfg(t_sat)
        cp_l = 2250.0  # J/kg.K
        cp_v = 1680.0  # J/kg.K
        h_l = cp_l * max(0.0, t_sat - t_in_c)
        h_in = 0.0
        h_v = h_l + h_fg
        t_sup = max(t_sat, float(t_sup_c if t_sup_c is not None else t_sat + 15.0))
        h_sup = h_v + cp_v * max(0.0, t_sup - t_sat)
        pr = max(1.1, p_evap / p_cond)
        gamma = 1.08
        dh_is = max(0.0, cp_v * (t_sup + 273.15) * (1.0 - (1.0 / pr) ** ((gamma - 1.0) / gamma)))
        return {
            "T_sat_C": t_sat,
            "h_l": h_l,
            "h_v": h_v,
            "h_fg": h_fg,
            "h_in": h_in,
            "h_sup": h_sup,
            "dh_is": dh_is,
            "rho_l_cond": 705.0,
            "cp_v": cp_v,
            "engine": "NIST Antoine / Watson Fallback",
        }


def solve_orc_system(params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Solve the combined Flue Gas - Thermal Oil Loop - Cyclopentane ORC network.

    Parameters:
        m_flue (float): Flue gas mass flow rate [kg/s] (default 18.0)
        T_flue_in (float): Flue gas inlet temperature [°C] (default 480.0)
        m_oil (float): Total thermal oil circulation flow [kg/s] (default 32.0)
        bypass_ratio (float): Bypass valve opening ratio [0.0 - 1.0] (default 0.0)
        P_evap_bar (float): Cyclopentane evaporation pressure [bar] (default 14.0)
        m_cp (float): Cyclopentane mass flow rate [kg/s] (default 11.5)
        T_cp_in (float): Cyclopentane liquid return from feed pump [°C] (default 45.0)
        UA_boiler_kW_K (float): Flue gas boiler UA [kW/K] (default 35.0)
        UA_sh_kW_K (float): Superheater UA [kW/K] (default 15.0)
        UA_ph_kW_K (float): Preheater & Evaporator UA [kW/K] (default 45.0)
        pump_efficiency (float): Thermal oil pump isentropic/mech efficiency (default 0.75)
        turbine_efficiency (float): Cyclopentane ORC turbine isentropic efficiency (default 0.82)
        enable_dual_whru (bool): Enable twin parallel WHRU waste heat recovery boilers (default False)
        m_flue_1, m_flue_2 (float): Individual flue gas flows for Boiler 1 & 2 [kg/s]
        T_flue_in_1, T_flue_in_2 (float): Inlet flue gas temperatures for Boiler 1 & 2 [°C]
        UA_boiler_1_kW_K, UA_boiler_2_kW_K (float): UA conductances for Boiler 1 & 2 [kW/K]
        split_oil_whru (float): Fraction of thermal oil routed to WHRU-1 [0.0 - 1.0] (default 0.50)
    """
    p = {
        "m_flue": 18.0,
        "T_flue_in": 480.0,
        "m_oil": 32.0,
        "bypass_ratio": 0.0,
        "P_evap_bar": 14.0,
        "m_cp": 11.5,
        "T_cp_in": 45.0,
        "UA_boiler_kW_K": 35.0,
        "UA_sh_kW_K": 15.0,
        "UA_ph_kW_K": 45.0,
        "pump_efficiency": 0.75,
        "turbine_efficiency": 0.82,
        "enable_dual_whru": False,
        "split_oil_whru": 0.50,
        "enable_recuperator": False,
        "recuperator_eff": 0.61,
    }
    if params:
        p.update(params)

    clamped_inputs: list[dict[str, Any]] = []

    def _in(name: str, value: Any, lo: float, hi: float = float("inf")) -> float:
        """Read a user input; clamp to the model's validity range but REPORT it (no silent change)."""
        v = float(value)
        if not math.isfinite(v):
            raise InvalidInputError(f"{name} sonlu bir sayı olmalıdır (girilen: {value}).")
        used = max(lo, min(hi, v))
        if used != v:
            clamped_inputs.append({"param": name, "requested": v, "used": used, "valid_range": [lo, hi]})
        return used

    m_flue = _in("m_flue", p["m_flue"], 0.1)
    t_flue_in = _in("T_flue_in", p["T_flue_in"], 100.0)
    m_oil = _in("m_oil", p["m_oil"], 0.5)
    bypass = _in("bypass_ratio", p["bypass_ratio"], 0.0, 1.0)
    p_evap = _in("P_evap_bar", p["P_evap_bar"], 1.0, 35.0)
    m_cp = _in("m_cp", p.get("m_cp_kg_s", p.get("m_cp", 11.5)), 0.1)
    t_cp_in = _in("T_cp_in", p["T_cp_in"], 10.0, 90.0)
    ua_sh = _in("UA_sh_kW_K", p["UA_sh_kW_K"], 1.0) * 1000.0
    eta_pump = _in("pump_efficiency", p["pump_efficiency"], 0.2, 0.95)
    eta_turb = _in("turbine_efficiency", p["turbine_efficiency"], 0.4, 0.95)

    # Scalable WHRU Boiler Train (1 to 5 boilers)
    if "n_boilers" in p:
        n_boilers = max(1, min(5, int(p["n_boilers"])))
    elif p.get("enable_dual_whru", False):
        n_boilers = 2
    else:
        n_boilers = 1
    enable_dual_whru = bool(n_boilers > 1)

    raw_splits = []
    boilers_cfg: list[dict[str, Any]] = []
    for i in range(1, n_boilers + 1):
        m_fi = max(0.0, float(p.get(f"m_flue_{i}", m_flue)))
        t_fi_in = max(50.0, float(p.get(f"T_flue_in_{i}", t_flue_in)))
        ua_bi = max(0.0, float(p.get(f"UA_boiler_{i}_kW_K", p["UA_boiler_kW_K"]))) * 1000.0

        if n_boilers == 2 and "split_oil_whru" in p:
            sp = float(p["split_oil_whru"]) if i == 1 else (1.0 - float(p["split_oil_whru"]))
        else:
            sp = float(p.get(f"split_oil_{i}", 1.0 / n_boilers))
        sp = max(0.0, min(1.0, sp))
        raw_splits.append(sp)
        boilers_cfg.append({"m_f": m_fi, "t_f_in": t_fi_in, "ua_b": ua_bi})

    sum_splits = sum(raw_splits)
    norm_splits = [s / sum_splits for s in raw_splits] if sum_splits > 1e-6 else [1.0 / n_boilers] * n_boilers
    for i in range(n_boilers):
        boilers_cfg[i]["split"] = norm_splits[i]
        boilers_cfg[i]["m_oil"] = m_oil * norm_splits[i]

    # Flue gas property
    cp_flue = 1100.0  # J/kg.K

    # Cyclopentane saturation properties via real-fluid EOS / NIST fallback
    cp_props = cyclopentane_properties(p_evap, t_sup_c=None, t_in_c=t_cp_in)
    t_sat = cp_props["T_sat_C"]
    h_fg = cp_props["h_fg"]
    h_l = cp_props["h_l"]
    h_in = cp_props["h_in"]
    cp_cp_vap = float(cp_props.get("cp_v", 1680.0))
    cp_cp_liq = max(1800.0, (h_l - h_in) / max(1.0, t_sat - t_cp_in))

    # Conductance split for Evaporator (latent pool boiling) & Preheater (sensible liquid)
    # Default is derived from dynamic thermodynamic enthalpy split instead of fixed 65/35
    q_pre_dem_init = max(1.0, m_cp * max(0.0, h_l - h_in))
    q_evap_dem_init = max(1.0, m_cp * h_fg)
    f_evap_calc = q_evap_dem_init / (q_pre_dem_init + q_evap_dem_init)
    ua_ph_total_kw = float(p["UA_ph_kW_K"])
    ua_evap = float(p.get("UA_evap_kW_K", ua_ph_total_kw * f_evap_calc)) * 1000.0
    ua_pre = float(p.get("UA_pre_kW_K", ua_ph_total_kw * (1.0 - f_evap_calc))) * 1000.0

    # Active oil flow through Superheater, Evaporator and Preheater in series
    m_oil_active = m_oil * (1.0 - bypass)
    m_oil_bypass = m_oil * bypass

    # Superheater hot oil inlet temperature override or pipeline heat loss
    t_oil_sh_in_manual = p.get("T_oil_sh_in_C") or p.get("sh_t_oil_in")
    delta_t_pipe_loss_param = float(p.get("delta_T_pipe_loss_C", p.get("sh_pipe_loss_c", 0.0)))

    # Condenser pressure and optional internal recuperator (HE-9302) parameters resolved before the loop
    raw_p_cond = float(p.get("P_cond_bar", 1.5))
    p_cond_bar = max(0.5, min(p_evap - 0.2, raw_p_cond))
    condenser_warning = (
        f"Kondenser basıncı ({raw_p_cond:.2f} bar) buharlaşma basıncından ({p_evap:.2f} bar) küçük olmalıdır. {p_cond_bar:.2f} bar değerine sınırlandırıldı."
        if raw_p_cond >= p_evap
        else None
    )
    t_cond_sat_c = cyclopentane_tsat(p_cond_bar)
    turb_eta_is = float(p.get("turb_eta_is", eta_turb))
    t_cp_pump_out = t_cp_in
    enable_recuperator = bool(p.get("enable_recuperator", False))
    recup_eff = max(0.0, min(0.90, float(p.get("recuperator_eff", 0.61))))

    def _cp_liq_h(t_c: float) -> float:
        """Liquid enthalpy [J/kg] at (P_evap, t_c) via CoolProp, falling back to mean cp_cp_liq."""
        try:
            import CoolProp.CoolProp as CP

            t_safe = min(t_sat - 0.1, t_c)
            return float(CP.PropsSI("H", "P", p_evap * 1e5, "T", t_safe + 273.15, "Cyclopentane"))
        except Exception:
            return h_in + cp_cp_liq * (t_c - t_cp_in)

    def _calc_recuperator(
        t_sup_c: float,
        m_flow: float,
        cp_vap_fb: float,
        w_mech_kw: float | None = None,
    ) -> tuple[float, float, float, float]:
        """Returns (T_hot_in_C, T_hot_out_C, T_cold_out_C, Q_recup_kW) respecting boiling & dew-point caps."""
        if not enable_recuperator or m_flow <= 0.05:
            return t_cond_sat_c, t_cond_sat_c, t_cp_pump_out, 0.0
        cp_exh_lp = cp_vap_fb
        cp_rec_l = cp_cp_liq
        try:
            import CoolProp.CoolProp as CP

            pe_pa, pc_pa = p_evap * 1e5, p_cond_bar * 1e5
            if t_sup_c <= t_sat + 0.1:
                h1 = CP.PropsSI("H", "P", pe_pa, "Q", 1, "Cyclopentane")
                s1 = CP.PropsSI("S", "P", pe_pa, "Q", 1, "Cyclopentane")
            else:
                h1 = CP.PropsSI("H", "P", pe_pa, "T", t_sup_c + 273.15, "Cyclopentane")
                s1 = CP.PropsSI("S", "P", pe_pa, "T", t_sup_c + 273.15, "Cyclopentane")
            h2s = CP.PropsSI("H", "P", pc_pa, "S", s1, "Cyclopentane")
            dh_actual_j = (w_mech_kw * 1000.0 / m_flow) if w_mech_kw is not None else turb_eta_is * max(0.0, h1 - h2s)
            h2 = max(h2s, h1 - dh_actual_j)
            t_hot_in = float(CP.PropsSI("T", "P", pc_pa, "H", h2, "Cyclopentane") - 273.15)
            h_v_cond = float(CP.PropsSI("H", "P", pc_pa, "Q", 1, "Cyclopentane"))
            if t_hot_in > t_cond_sat_c + 1.0:
                cp_exh_lp = max(500.0, (h2 - h_v_cond) / (t_hot_in - t_cond_sat_c))
            else:
                cp_exh_lp = max(500.0, float(CP.PropsSI("C", "P", pc_pa, "H", h2, "Cyclopentane")))
            t_cold_mid = min(t_sat - 2.0, t_cp_pump_out + 45.0)
            if t_cold_mid > t_cp_pump_out + 1.0:
                h_mid = float(CP.PropsSI("H", "P", pe_pa, "T", t_cold_mid + 273.15, "Cyclopentane"))
                cp_rec_l = max(1200.0, (h_mid - h_in) / (t_cold_mid - t_cp_pump_out))
        except Exception:
            if w_mech_kw is not None:
                dh_actual_j = w_mech_kw * 1000.0 / max(1e-6, m_flow)
            else:
                dh_is_fb = cyclopentane_properties(p_evap, t_sup_c=t_sup_c, t_in_c=t_cp_in, p_cond_bar=p_cond_bar)[
                    "dh_is"
                ]
                dh_actual_j = turb_eta_is * dh_is_fb
            t_hot_in = max(t_cond_sat_c, t_sup_c - dh_actual_j / max(500.0, cp_vap_fb))

        if t_hot_in > t_cp_pump_out + 2.0 and t_sat > t_cp_pump_out + 3.0:
            c_min_r = min(cp_exh_lp, cp_rec_l)
            dh_rec_j = min(
                recup_eff * c_min_r * (t_hot_in - t_cp_pump_out),
                cp_rec_l * (t_sat - 2.0 - t_cp_pump_out),
                cp_exh_lp * max(0.0, t_hot_in - (t_cond_sat_c + 1.0)),
            )
            q_rec_kw = m_flow * dh_rec_j / 1000.0
            t_cold_out = t_cp_pump_out + dh_rec_j / cp_rec_l
            t_hot_out = max(t_cond_sat_c + 1.0, t_hot_in - dh_rec_j / cp_exh_lp)
            return t_hot_in, t_hot_out, t_cold_out, q_rec_kw
        return t_hot_in, t_hot_in, t_cp_pump_out, 0.0

    # Iterative closed loop solver for T_oil_supply and T_oil_return
    t_oil_supply = min(290.0, max(t_cp_in + 20.0, t_flue_in - 5.0))
    if t_oil_supply >= t_flue_in:
        t_oil_supply = max(t_cp_in + 15.0, t_flue_in - 2.0)
    t_oil_ret_mixed = min(190.0, max(t_cp_in + 5.0, t_oil_supply - 30.0))
    if t_oil_ret_mixed >= t_oil_supply:
        t_oil_ret_mixed = max(t_cp_in, t_oil_supply - 10.0)
    t_oil_sh_in = t_oil_supply
    delta_t_loss = 0.0
    q_pipe_loss = 0.0

    def _calc_hx(c_hot: float, c_cold: float, ua: float, t_h_in: float, t_c_in: float) -> tuple[float, float, float]:
        if c_hot <= 1e-4 or c_cold <= 1e-4 or ua <= 1e-4 or abs(t_h_in - t_c_in) < 1e-9:
            return 0.0, t_h_in, t_c_in
        c_min = min(c_hot, c_cold)
        c_max = max(c_hot, c_cold)
        cr = c_min / c_max if c_max > 0 else 1.0
        ntu = ua / c_min if c_min > 0 else 1.0
        if abs(cr - 1.0) < 1e-4:
            eps = ntu / (1.0 + ntu)
        else:
            exp_term = math.exp(-ntu * (1.0 - cr))
            denom = 1.0 - cr * exp_term
            eps = (1.0 - exp_term) / denom if abs(denom) > 1e-6 else (ntu / (1.0 + ntu))
        eps = max(0.0, min(0.98, eps))
        q = eps * c_min * (t_h_in - t_c_in)
        t_h_out = t_h_in - q / c_hot
        t_c_out = t_c_in + q / c_cold
        return q, t_h_out, t_c_out

    def _solve_orc_exchangers(
        m_vap: float,
        t_oil_sh_in: float,
        c_oil_sh: float,
        c_oil_evap: float,
        c_oil_pre: float,
        cp_vap_eff: float,
        t_cp_liq_in: float | None = None,
    ) -> tuple[bool, dict[str, float]]:
        """Kızdırıcı → evaporatör → ön ısıtıcı; `served` verilen buhar debisi tam ısıtılabiliyorsa True."""
        # 3. Superheater (Series stage 1)
        c_cp_vap_flow = m_vap * cp_vap_eff
        c_min_sh = min(c_oil_sh, c_cp_vap_flow)
        c_max_sh = max(c_oil_sh, c_cp_vap_flow)
        cr_sh = c_min_sh / c_max_sh if c_max_sh > 0 else 1.0
        ntu_sh = ua_sh / c_min_sh
        eps_sh = (
            (1.0 - math.exp(-ntu_sh * (1.0 - cr_sh))) / (1.0 - cr_sh * math.exp(-ntu_sh * (1.0 - cr_sh)))
            if cr_sh < 1.0
            else ntu_sh / (1.0 + ntu_sh)
        )
        eps_sh = max(0.0, min(0.88, eps_sh))

        q_sh_max = c_min_sh * max(0.0, t_oil_sh_in - t_sat)
        q_sh = max(0.0, eps_sh * q_sh_max)
        t_cp_sup = t_sat + q_sh / c_cp_vap_flow
        t_oil_sh_out = t_oil_sh_in - q_sh / c_oil_sh

        # 4. Evaporator (Series stage 2a - Pool Boiling)
        q_evap_dem = m_vap * h_fg
        ntu_evap = ua_evap / c_oil_evap
        eps_evap = max(0.0, min(0.95, 1.0 - math.exp(-ntu_evap)))
        q_evap_max = c_oil_evap * max(0.0, t_oil_sh_out - t_sat)
        q_evap = min(q_evap_dem, eps_evap * q_evap_max)
        t_oil_evap_out = t_oil_sh_out - q_evap / c_oil_evap

        # 5. Pinch Point Evaluation (Between Evaporator Exit Oil and Tsat)
        delta_t_pinch = t_oil_evap_out - t_sat

        # 6. Liquid Preheater (Series stage 2b - Sensible Liquid Counterflow)
        t_pre_in = t_cp_in if t_cp_liq_in is None else t_cp_liq_in
        q_pre_dem = (
            m_vap * max(0.0, h_l - _cp_liq_h(t_pre_in)) if t_pre_in > t_cp_in + 1e-6 else m_vap * max(0.0, h_l - h_in)
        )
        c_cp_l = m_vap * cp_cp_liq
        c_min_pre = min(c_oil_pre, c_cp_l)
        c_max_pre = max(c_oil_pre, c_cp_l)
        cr_pre = c_min_pre / c_max_pre if c_max_pre > 0 else 1.0
        ntu_pre = ua_pre / c_min_pre
        eps_pre = (
            (1.0 - math.exp(-ntu_pre * (1.0 - cr_pre))) / (1.0 - cr_pre * math.exp(-ntu_pre * (1.0 - cr_pre)))
            if cr_pre < 1.0
            else ntu_pre / (1.0 + ntu_pre)
        )
        eps_pre = max(0.0, min(0.92, eps_pre))

        q_pre_max = c_min_pre * max(0.0, t_oil_evap_out - t_pre_in)
        q_pre = min(q_pre_dem, eps_pre * q_pre_max)
        t_oil_ph_out = t_oil_evap_out - q_pre / c_oil_pre

        served = q_evap >= q_evap_dem - 1e-6 and q_pre >= q_pre_dem - 1e-6
        return served, {
            "q_sh": q_sh,
            "q_evap": q_evap,
            "q_pre": q_pre,
            "t_cp_sup": t_cp_sup,
            "t_oil_sh_out": t_oil_sh_out,
            "t_oil_evap_out": t_oil_evap_out,
            "t_oil_ph_out": t_oil_ph_out,
            "delta_t_pinch": delta_t_pinch,
        }

    # Exact cumulative enthalpy integral of therminol66_cp(T) so zone cp averages satisfy exact First-Law additivity
    # (prevents Simpson-rule kink mismatch across T_sup > 360 C clamp and wide bypass mixing ranges).
    _h_step = 10.0
    _h_grid_n = 36  # 0..360 C
    _h_cp_nodes = [therminol66_cp(i * _h_step) for i in range(_h_grid_n + 1)]
    _h_cum = [0.0] * (_h_grid_n + 1)
    for _i in range(1, _h_grid_n + 1):
        _h_cum[_i] = _h_cum[_i - 1] + 0.5 * (_h_cp_nodes[_i - 1] + _h_cp_nodes[_i]) * _h_step

    def _oil_h(t: float) -> float:
        if t <= 0.0:
            return _h_cp_nodes[0] * t
        if t >= _h_grid_n * _h_step:
            return _h_cum[-1] + _h_cp_nodes[-1] * (t - _h_grid_n * _h_step)
        idx = int(t // _h_step)
        dt = t - idx * _h_step
        cp0 = _h_cp_nodes[idx]
        cp1 = _h_cp_nodes[idx + 1]
        cp_t = cp0 + (cp1 - cp0) * (dt / _h_step)
        return _h_cum[idx] + 0.5 * (cp0 + cp_t) * dt

    def _oil_cp_mean(t1: float, t2: float) -> float:
        if abs(t2 - t1) < 1e-6:
            return therminol66_cp(0.5 * (t1 + t2))
        return (_oil_h(t2) - _oil_h(t1)) / (t2 - t1)

    t_mid_init = 0.5 * (t_oil_supply + t_oil_ret_mixed)
    t_oil_sh_out_prev = t_mid_init
    t_oil_evap_out_prev = t_mid_init
    t_oil_ph_out_prev = t_oil_ret_mixed
    t_cp_sup_prev = t_sat + 20.0
    t_cp_liq_in = t_cp_pump_out
    cp_cp_vap_eff = cp_cp_vap
    relax = 0.5
    last_drift = 0.0
    for _ in range(400):
        cp_oil_avg = _oil_cp_mean(t_oil_supply, t_oil_ret_mixed)

        # 1. Multi-WHRU Boiler Train (1 to 5 units in parallel)
        q_boiler = 0.0
        sum_m_t_oil = 0.0
        sum_m_t_flue = 0.0
        tot_m_flue = 0.0

        for b in boilers_cfg:
            c_f = b["m_f"] * cp_flue
            c_o = b["m_oil"] * cp_oil_avg
            q_i, t_f_out, t_o_out = _calc_hx(c_f, c_o, b["ua_b"], b["t_f_in"], t_oil_ret_mixed)
            b["q"] = q_i
            b["t_f_out"] = t_f_out
            b["t_o_out"] = t_o_out
            q_boiler += q_i
            sum_m_t_oil += b["m_oil"] * t_o_out
            sum_m_t_flue += b["m_f"] * t_f_out
            tot_m_flue += b["m_f"]

        new_t_oil_supply = (sum_m_t_oil / m_oil) if m_oil > 0 else t_oil_ret_mixed
        t_flue_out = (sum_m_t_flue / tot_m_flue) if tot_m_flue > 0 else boilers_cfg[0]["t_f_in"]

        # 2. Bypass and Process Lines (3-Zone Thermal Modeling)
        if m_oil_active < 0.05:
            # Full bypass (100% bypass)
            t_oil_sh_in = new_t_oil_supply
            t_oil_sh_out = new_t_oil_supply
            t_oil_evap_out = new_t_oil_supply
            t_oil_ph_out = new_t_oil_supply
            q_sh = 0.0
            q_evap = 0.0
            q_pre = 0.0
            t_cp_sup = t_sat
            delta_t_pinch = new_t_oil_supply - t_sat
            q_orc_total = 0.0
            new_t_oil_ret_mixed = new_t_oil_supply
            q_pipe_loss = 0.0
            delta_t_loss = 0.0
            new_t_cp_liq_in = t_cp_pump_out
        else:
            # Calculate actual Superheater oil inlet temperature (accounting for pipe distance heat loss or manual override)
            if t_oil_sh_in_manual is not None:
                t_oil_sh_in = min(new_t_oil_supply, float(t_oil_sh_in_manual))
                delta_t_loss = max(0.0, new_t_oil_supply - t_oil_sh_in)
            else:
                delta_t_loss = max(0.0, delta_t_pipe_loss_param)
                t_oil_sh_in = max(0.0, new_t_oil_supply - delta_t_loss)

            q_pipe_loss = m_oil_active * _oil_cp_mean(new_t_oil_supply, t_oil_sh_in) * delta_t_loss  # Watts

            # Zone-specific oil heat capacities and real vapor cp at actual superheat temperature
            c_oil_sh = m_oil_active * _oil_cp_mean(t_oil_sh_in, t_oil_sh_out_prev)
            c_oil_evap = m_oil_active * _oil_cp_mean(t_oil_sh_out_prev, t_oil_evap_out_prev)
            c_oil_pre = m_oil_active * _oil_cp_mean(t_oil_evap_out_prev, t_oil_ph_out_prev)
            if t_cp_sup_prev > t_sat + 1.0:
                try:
                    cp_v_live = float(
                        cyclopentane_properties(p_evap, t_sup_c=t_cp_sup_prev, t_in_c=t_cp_in).get("cp_v", cp_cp_vap)
                    )
                    if cp_v_live > 500.0:
                        cp_cp_vap_eff = cp_v_live
                except Exception:
                    cp_cp_vap_eff = cp_cp_vap
            else:
                cp_cp_vap_eff = cp_cp_vap

            # 3-6. Working-fluid flow: the largest flow (<= design m_cp) the oil can fully preheat and evaporate.
            # Every ORC component uses this single flow, so exchanger duty and turbine flow cannot disagree.
            m_vap = m_cp
            served, orc_hx = _solve_orc_exchangers(
                m_vap, t_oil_sh_in, c_oil_sh, c_oil_evap, c_oil_pre, cp_cp_vap_eff, t_cp_liq_in
            )
            if not served:
                lo, hi = 0.0, m_cp
                for _bisect in range(40):
                    mid = 0.5 * (lo + hi)
                    if _solve_orc_exchangers(
                        mid, t_oil_sh_in, c_oil_sh, c_oil_evap, c_oil_pre, cp_cp_vap_eff, t_cp_liq_in
                    )[0]:
                        lo = mid
                    else:
                        hi = mid
                m_vap = max(lo, 1e-9)
                _, orc_hx = _solve_orc_exchangers(
                    m_vap, t_oil_sh_in, c_oil_sh, c_oil_evap, c_oil_pre, cp_cp_vap_eff, t_cp_liq_in
                )
            q_sh, q_evap, q_pre = orc_hx["q_sh"], orc_hx["q_evap"], orc_hx["q_pre"]
            t_cp_sup = orc_hx["t_cp_sup"]
            t_oil_sh_out = orc_hx["t_oil_sh_out"]
            t_oil_evap_out = orc_hx["t_oil_evap_out"]
            t_oil_ph_out = orc_hx["t_oil_ph_out"]
            t_oil_sh_out_prev = t_oil_sh_out
            t_oil_evap_out_prev = t_oil_evap_out
            t_oil_ph_out_prev = t_oil_ph_out
            t_cp_sup_prev = t_cp_sup
            delta_t_pinch = orc_hx["delta_t_pinch"]
            q_orc_total = q_sh + q_evap + q_pre

            if enable_recuperator:
                _, _, new_t_cp_liq_in, _ = _calc_recuperator(t_cp_sup, m_vap, cp_cp_vap_eff, w_mech_kw=None)
            else:
                new_t_cp_liq_in = t_cp_pump_out

            # 7. Mixer: enthalpy-consistent combination of bypass oil (T_oil_supply) and active return oil (T_oil_ph_out)
            h_mix = bypass * (new_t_oil_supply - t_oil_ph_out) * _oil_cp_mean(new_t_oil_supply, t_oil_ph_out)
            new_t_oil_ret_mixed = (1.0 - bypass) * t_oil_ph_out + bypass * new_t_oil_supply
            for _mix in range(4):
                cp_m = _oil_cp_mean(new_t_oil_ret_mixed, t_oil_ph_out)
                if cp_m > 0:
                    new_t_oil_ret_mixed = t_oil_ph_out + h_mix / cp_m

        diff = max(
            abs(new_t_oil_supply - t_oil_supply),
            abs(new_t_oil_ret_mixed - t_oil_ret_mixed),
            abs(new_t_cp_liq_in - t_cp_liq_in),
        )
        if diff < 0.005:
            t_oil_supply = new_t_oil_supply
            t_oil_ret_mixed = new_t_oil_ret_mixed
            t_cp_liq_in = new_t_cp_liq_in
            converged = True
            break
        drift = new_t_oil_ret_mixed - t_oil_ret_mixed
        relax = max(0.05, relax * 0.5) if drift * last_drift < 0 else min(0.85, relax * 1.1)
        last_drift = drift
        t_oil_supply += relax * (new_t_oil_supply - t_oil_supply)
        t_oil_ret_mixed += relax * (new_t_oil_ret_mixed - t_oil_ret_mixed)
        t_cp_liq_in += relax * (new_t_cp_liq_in - t_cp_liq_in)
    else:
        converged = False

    # First Law check: In closed steady loop without external heat source,
    # Q_orc cannot exceed Q_boiler - Q_pipe_loss. Bypassed oil keeps its heat and returns it to the boiler inlet,
    # so the bypass ratio must not be subtracted again here.
    q_max_avail_orc = max(0.0, q_boiler - q_pipe_loss)
    if q_orc_total > q_max_avail_orc:
        scale_orc = q_max_avail_orc / max(1.0, q_orc_total)
        q_sh *= scale_orc
        q_evap *= scale_orc
        q_pre *= scale_orc
        m_vap *= scale_orc
        q_orc_total = q_sh + q_evap + q_pre
        # Recompute oil stream temperatures consistent with scaled heat duties (Energy Conservation)
        if m_oil_active > 0:
            c_oil_act = m_oil_active * cp_oil_avg
            t_oil_sh_out = t_oil_sh_in - (q_sh / max(1e-4, c_oil_act))
            t_oil_evap_out = t_oil_sh_out - (q_evap / max(1e-4, c_oil_act))
            t_oil_ph_out = t_oil_evap_out - (q_pre / max(1e-4, c_oil_act))
            t_oil_ret_mixed = (1.0 - bypass) * t_oil_ph_out + bypass * t_oil_supply
            delta_t_pinch = t_oil_evap_out - t_sat
        t_cp_sup = t_sat + (q_sh / max(1e-4, m_vap * cp_cp_vap_eff)) if (m_vap > 1e-6 and cp_cp_vap_eff > 0) else t_sat

    # Hydraulic and Electrical Calculations (suction density for pump volumetric flow)
    rho_oil = therminol66_density((t_oil_supply + t_oil_ret_mixed) / 2.0)
    rho_oil_cold = therminol66_density(t_oil_ret_mixed)
    mu_oil_cold = therminol66_viscosity(t_oil_ret_mixed)
    eta_motor = max(0.5, min(1.0, float(p.get("eta_motor", 0.92))))

    # Parallel Boiler Branch Hydraulic Friction & Balancing
    dp_branches = []
    for b in boilers_cfg:
        dp_i = 0.35 * ((b["m_oil"] / 16.0) ** 1.85) if b["m_oil"] > 0 else 0.0
        b["dp_bar"] = dp_i
        dp_branches.append(dp_i)
    dp_parallel = max(dp_branches) if dp_branches else 0.0
    dp_balance_diff = (max(dp_branches) - min(dp_branches)) if len(dp_branches) > 1 else 0.0

    # Pipe friction using Darcy-Weisbach: common lines (55%) + parallel active/bypass branch (45%)
    pipe_di_mm = float(p.get("pipe_di_mm", 154.0))
    pipe_length_m = float(p.get("pipe_length_m", 80.0))
    mu_oil = therminol66_viscosity((t_oil_supply + t_oil_ret_mixed) / 2.0)
    common_len = 0.55 * pipe_length_m
    branch_len = 0.45 * pipe_length_m
    pipe_common = calc_pipe_darcy(pipe_di_mm, common_len, m_oil, rho_oil_cold, mu_oil_cold)
    pipe_active = calc_pipe_darcy(pipe_di_mm, branch_len, m_oil_active, rho_oil, mu_oil)
    pipe_bypass = (
        calc_pipe_darcy(102.3, max(10.0, 0.33 * branch_len), m_oil_bypass, rho_oil, mu_oil)
        if bypass > 0.01
        else {"dp_bar": 0.0}
    )
    m_hx_ref = max(32.0, float(p.get("m_oil_design", m_oil)))
    dp_hx_bar = 0.45 * ((m_oil_active / m_hx_ref) ** 1.85) if m_oil_active > 0 else 0.0
    dp_branch_bar = max(
        pipe_active["dp_bar"] + dp_hx_bar,
        pipe_bypass["dp_bar"] if bypass > 0.01 else 0.0,
    )
    dp_pipe_bar = pipe_common["dp_bar"] + max(pipe_active["dp_bar"], pipe_bypass["dp_bar"] if bypass > 0.01 else 0.0)
    dp_oil_bar = pipe_common["dp_bar"] + dp_branch_bar + dp_parallel
    dp_oil_pa = dp_oil_bar * 1e5
    vol_flow_m3_s = m_oil / rho_oil_cold
    w_pump_shaft_kw = (vol_flow_m3_s * dp_oil_pa) / eta_pump / 1000.0
    w_pump_kw = w_pump_shaft_kw / eta_motor

    # ORC Real Helmholtz Turbine Expansion & Power
    props_exp = cyclopentane_properties(p_evap, t_sup_c=t_cp_sup, t_in_c=t_cp_pump_out, p_cond_bar=p_cond_bar)
    dh_is = props_exp["dh_is"]
    rho_l_cond = props_exp["rho_l_cond"]

    # Working fluid total external specific heat required from preheater inlet (T_cp_liq_in) to superheated turbine inlet (J/kg)
    dh_pre_liq = (
        max(0.0, h_l - _cp_liq_h(t_cp_liq_in))
        if t_cp_liq_in > t_cp_in + 1e-6
        else cp_cp_liq * max(0.0, t_sat - t_cp_in)
    )
    dh_cycle_req = dh_pre_liq + h_fg + cp_cp_vap_eff * max(0.0, t_cp_sup - t_sat)
    # First Law Enforced: Actual vapor mass flow rate to turbine cannot exceed heat absorbed by ORC fluid
    m_cp_actual = min(m_cp, q_orc_total / dh_cycle_req) if (dh_cycle_req > 0 and q_orc_total > 10.0) else 0.0

    # Turbine mechanical/electrical power
    turb_eta_gen = float(p.get("turb_eta_gen", 0.96))
    w_turb_mech_kw = (m_cp_actual * dh_is * turb_eta_is) / 1000.0 if q_orc_total > 10.0 else 0.0
    w_turb_kw = w_turb_mech_kw * turb_eta_gen

    # Second Law Enforced: Carnot ceiling (eta_carnot * Q_orc)
    t_c_sat_k = cyclopentane_tsat(p_cond_bar) + 273.15
    t_h_sup_k = t_cp_sup + 273.15
    eta_carnot = max(0.0, 1.0 - (t_c_sat_k / t_h_sup_k)) if t_h_sup_k > 0 else 0.0
    w_turb_carnot_max = (q_orc_total / 1000.0) * (eta_carnot * 0.85)
    w_turb_kw = min(w_turb_kw, w_turb_carnot_max)
    # Keep the shaft work consistent with the (possibly Carnot-capped) electrical output for the 1st-law balance.
    if turb_eta_gen > 0:
        w_turb_mech_kw = min(w_turb_mech_kw, w_turb_kw / turb_eta_gen)

    # Cyclopentane liquid feed pump consumption (includes ORC HX/piping ΔP allowance and motor efficiency)
    dp_orc_hx_bar = max(0.0, float(p.get("dp_orc_hx_bar", 0.5))) if q_orc_total > 10.0 else 0.0
    dp_cp_bar = max(0.0, (p_evap - p_cond_bar) + dp_orc_hx_bar) if q_orc_total > 10.0 else 0.0
    dp_cp_pa = dp_cp_bar * 1e5
    eta_fp = max(0.2, min(0.95, float(p.get("eta_feed_pump", 0.70))))
    w_cp_pump_shaft_kw = ((m_cp_actual * dp_cp_pa) / (rho_l_cond * eta_fp) / 1000.0) if q_orc_total > 10.0 else 0.0
    w_cp_pump_kw = w_cp_pump_shaft_kw / eta_motor

    # Condenser Selection: Air-Cooled Condenser (ACC) vs Water-Cooled Condenser
    condenser_type = str(p.get("condenser_type", "water")).lower().strip()
    is_acc = condenser_type in ("air", "acc", "air_cooled", "hava", "hava_sogutmali")

    subcooling_k = max(0.0, t_cond_sat_c - t_cp_pump_out)

    # Final recuperator reporting consistent with converged flow & shaft work
    if enable_recuperator and q_orc_total > 10.0:
        t_exh_hot_in, t_exh_hot_out, t_recup_cold_out, q_recup_kw = _calc_recuperator(
            t_cp_sup, m_cp_actual, cp_cp_vap_eff, w_mech_kw=w_turb_mech_kw
        )
    else:
        t_exh_hot_in, t_exh_hot_out, t_recup_cold_out, q_recup_kw = (
            t_cond_sat_c,
            t_cond_sat_c,
            t_cp_pump_out,
            0.0,
        )

    # 1st law on the cycle fluid: Q_in + W_pump(shaft) = Q_cond + W_turbine(shaft); motor loss goes to ambient air.
    q_cond_kw = max(0.0, (q_orc_total / 1000.0) + w_cp_pump_shaft_kw - w_turb_mech_kw)

    # İkinci yasa: soğutucu, yoğuşma sıcaklığına en az 3 K yaklaşabilir; besleme sıvısı da soğutucudan soğuk olamaz
    t_coolant_in = float(p.get("T_air_in", 30.0)) if is_acc else float(p.get("T_cw_in", 25.0))
    dt_coolant_max = t_cond_sat_c - CONDENSER_MIN_APPROACH_K - t_coolant_in
    condenser_infeasible = bool(dt_coolant_max < 1.0 or t_cp_in <= t_coolant_in)
    if condenser_infeasible:
        condenser_warning = (
            f"Kondenser bu koşulda çalışamaz: yoğuşma {t_cond_sat_c:.1f} °C, besleme sıvısı {t_cp_in:.1f} °C, "
            f"soğutucu girişi {t_coolant_in:.1f} °C. Kondenser basıncını yükseltin veya soğutucuyu soğutun."
        )

    if is_acc:
        condenser_type = "air"
        t_air_in = t_coolant_in
        dt_air = max(1.0, min(dt_coolant_max, max(8.0, min(18.0, (t_cond_sat_c - t_air_in) * 0.50))))
        t_air_out = t_air_in + dt_air
        cp_air = 1006.0
        rho_air = 1.15
        m_air_kg_s = (q_cond_kw * 1000.0) / (cp_air * dt_air) if q_cond_kw > 0 else 0.0
        v_air_m3_s = m_air_kg_s / rho_air
        dp_fan_pa = float(p.get("dp_acc_fan_pa", 160.0))
        eta_fan = max(0.1, min(1.0, float(p.get("eta_acc_fan", 0.65))))
        eta_drive = max(0.5, min(1.0, float(p.get("eta_acc_drive", 0.95))))
        w_fan_shaft_kw = (v_air_m3_s * dp_fan_pa / (eta_fan * eta_drive)) / 1000.0 if q_cond_kw > 0 else 0.0
        w_fan_kw = w_fan_shaft_kw / eta_motor if q_cond_kw > 0 else 0.0
        w_cond_parasitic_kw = w_fan_kw
        w_cond_shaft_kw = w_fan_shaft_kw
        fan_count = max(2, int(math.ceil(q_cond_kw / 550.0))) if q_cond_kw > 0 else 2
        m_cw_kg_s = 0.0
        w_cw_pump_kw = 0.0
        t_cw_in = 25.0
        t_cw_out = 25.0
    else:
        condenser_type = "water"
        t_cw_in = t_coolant_in
        dt_cw = max(1.0, min(dt_coolant_max, float(p.get("dT_cw", 8.0))))
        t_cw_out = t_cw_in + dt_cw
        m_cw_kg_s = (q_cond_kw * 1000.0) / (4184.0 * dt_cw) if q_cond_kw > 0 else 0.0
        w_cw_shaft_kw = ((m_cw_kg_s / 1000.0) * 1.8e5 / 0.75) / 1000.0 if q_cond_kw > 0 else 0.0
        w_cw_pump_kw = w_cw_shaft_kw / eta_motor if q_cond_kw > 0 else 0.0
        w_cond_parasitic_kw = w_cw_pump_kw
        w_cond_shaft_kw = w_cw_shaft_kw
        w_fan_kw = 0.0
        fan_count = 0
        t_air_in = 30.0
        t_air_out = 30.0
        m_air_kg_s = 0.0
        v_air_m3_s = 0.0

    # Thermal Oil Circulation Pump NPSH (Darcy suction-line friction head, scaled by rated design flow)
    p_tank_bar = float(p.get("P_oil_tank_bar", 2.0))
    p_sat_oil_pa = therminol66_vapor_pressure(t_oil_ret_mixed)
    dp_suction_oil_pa = calc_pipe_darcy(pipe_di_mm, 15.0, m_oil, rho_oil_cold, mu_oil_cold)["dp_bar"] * 1e5
    h_f_oil_m = dp_suction_oil_pa / max(1.0, rho_oil_cold * 9.81)
    npsh_a_oil = max(0.0, ((p_tank_bar * 1e5 - p_sat_oil_pa) / (rho_oil_cold * 9.81)) + 1.5 - h_f_oil_m)
    m_oil_des = max(32.0, m_oil)
    npsh_r_oil = 1.8 + 1.2 * ((m_oil / m_oil_des) ** 2)
    npsh_margin_oil = npsh_a_oil - npsh_r_oil
    oil_cavitation_warning = bool(npsh_margin_oil < 0.5)

    # Cyclopentane Feed Pump NPSH (suction auto-sized for v <= 1.2 m/s, floor DN100; NPSH_r scaled by design flow)
    z_hw_m = float(p.get("z_hw", 1.5))
    m_cp_des = max(11.5, m_cp)
    cp_suct_di_mm = max(102.3, math.sqrt((4.0 * (m_cp_des / max(1.0, rho_l_cond))) / (math.pi * 1.2)) * 1000.0)
    dp_suction_cp_pa = calc_pipe_darcy(cp_suct_di_mm, 5.0, m_cp_actual, rho_l_cond, 0.00035)["dp_bar"] * 1e5
    h_f_cp_m = dp_suction_cp_pa / max(1.0, rho_l_cond * 9.81)
    p_sat_cp_bar = max(0.2, min(5.0, 10 ** (6.88676 - 1121.1 / (t_cp_in + 230.56)) / 750.06168))
    p_suction_cp_pa = p_cond_bar * 1e5
    p_sat_cp_pa = p_sat_cp_bar * 1e5
    npsh_a_cp = max(0.0, ((p_suction_cp_pa - p_sat_cp_pa) / (rho_l_cond * 9.81)) + z_hw_m - h_f_cp_m)
    npsh_a_cp_sat = max(0.0, z_hw_m - h_f_cp_m)
    npsh_r_cp = 1.6 + 1.0 * ((m_cp_actual / m_cp_des) ** 2)
    npsh_margin_cp = npsh_a_cp - npsh_r_cp
    cp_cavitation_warning = bool(npsh_margin_cp < 0.5)
    subcooling_npsh_dependent = bool(npsh_a_cp_sat < npsh_r_cp)

    # Net power may be negative: report it (and block) instead of hiding a parasitic-dominated plant at 0 kW.
    w_net_kw = w_turb_kw - w_pump_kw - w_cp_pump_kw - w_cond_parasitic_kw
    net_power_blocked = bool(w_net_kw <= 0.0 or condenser_infeasible)
    thermo_fallback = props_exp["engine"] != "CoolProp Helmholtz EOS"
    eta_orc_gross = (w_turb_kw / (q_orc_total / 1000.0)) if q_orc_total > 10_000.0 else 0.0
    eta_orc_thermal = ((w_turb_kw - w_cp_pump_kw) / (q_orc_total / 1000.0)) if q_orc_total > 10_000.0 else 0.0
    overall_eff_pct = (w_net_kw / (q_boiler / 1000.0) * 100.0) if q_boiler > 10_000.0 else 0.0
    pinch_warning = bool(delta_t_pinch < 5.0)

    boilers_res: list[dict[str, Any]] = []
    for idx, b in enumerate(boilers_cfg):
        boilers_res.append(
            {
                "index": idx + 1,
                "name": f"WHRU-{idx + 1}",
                "Q_kW": round(b["q"] / 1000.0, 2),
                "T_flue_in_C": round(b["t_f_in"], 1),
                "T_flue_out_C": round(b["t_f_out"], 1),
                "T_oil_in_C": round(t_oil_ret_mixed, 1),
                "T_oil_out_C": round(b["t_o_out"], 1),
                "m_flue_kg_s": round(b["m_f"], 2),
                "m_oil_kg_s": round(b["m_oil"], 2),
                "split_oil_pct": round((b["m_oil"] / m_oil) * 100.0, 1) if m_oil > 0 else 0.0,
                "dp_bar": round(b["dp_bar"], 2),
                "active": True,
            }
        )

    b1_dict = boilers_res[0]
    b2_dict = (
        boilers_res[1]
        if n_boilers >= 2
        else {
            "index": 2,
            "name": "WHRU-2",
            "Q_kW": 0.0,
            "T_flue_in_C": round(t_flue_in, 1),
            "T_flue_out_C": round(t_flue_in, 1),
            "T_oil_in_C": round(t_oil_ret_mixed, 1),
            "T_oil_out_C": round(t_oil_ret_mixed, 1),
            "m_flue_kg_s": 0.0,
            "m_oil_kg_s": 0.0,
            "split_oil_pct": 0.0,
            "active": False,
            "dp_bar": 0.0,
        }
    )

    return {
        "params": p,
        "clamped_inputs": clamped_inputs,
        "net_power_blocked": net_power_blocked,
        "thermo_fallback": thermo_fallback,
        "thermo_fallback_warning": (
            "CoolProp yok: ideal-gaz/Antoine-Watson yedeği kullanıldı; türbin gücü %18-35 hatalı olabilir."
            if thermo_fallback
            else None
        ),
        "boiler": {
            "Q_kW": round(q_boiler / 1000.0, 2),
            "T_flue_in_C": round(
                t_flue_in
                if n_boilers == 1
                else (sum(b["m_f"] * b["t_f_in"] for b in boilers_cfg) / tot_m_flue if tot_m_flue > 0 else t_flue_in),
                1,
            ),
            "T_flue_out_C": round(t_flue_out, 1),
            "T_oil_in_C": round(t_oil_ret_mixed, 1),
            "T_oil_out_C": round(t_oil_supply, 1),
            "m_flue_kg_s": round(m_flue if n_boilers == 1 else tot_m_flue, 2),
            "m_oil_kg_s": round(m_oil, 2),
            "n_boilers": n_boilers,
            "dual_whru": enable_dual_whru,
            "oil_temp_warning": bool(max(b["t_o_out"] for b in boilers_cfg if b["m_oil"] > 0) > THERMINOL66_MAX_BULK_C),
            "acid_dew_point_warning": bool(min(b["t_f_out"] for b in boilers_cfg) < 135.0),
            "dp_parallel_bar": round(dp_parallel, 2),
            "dp_balance_diff_bar": round(dp_balance_diff, 2),
        },
        "boilers": boilers_res,
        "boiler_1": b1_dict,
        "boiler_2": b2_dict,
        "bypass_valve": {
            "opening_pct": round(bypass * 100.0, 1),
            "m_bypass_kg_s": round(m_oil_bypass, 2),
            "m_active_kg_s": round(m_oil_active, 2),
            "T_bypass_oil_C": round(t_oil_supply, 1),
        },
        "superheater": {
            "Q_kW": round(q_sh / 1000.0, 2),
            "T_oil_in_C": round(t_oil_sh_in, 1),
            "T_oil_manifold_out_C": round(t_oil_supply, 1),
            "delta_T_pipe_loss_C": round(delta_t_loss, 1),
            "Q_pipe_loss_kW": round(q_pipe_loss / 1000.0, 2),
            "T_oil_out_C": round(t_oil_sh_out, 1),
            "T_cp_in_C": round(t_sat, 1),
            "T_cp_out_C": round(t_cp_sup, 1),
            "phase": "Buhar Aşırı Kızdırma (Superheating)",
        },
        "evaporator": {
            "Q_kW": round(q_evap / 1000.0, 2),
            "T_oil_in_C": round(t_oil_sh_out, 1),
            "T_oil_out_C": round(t_oil_evap_out, 1),
            "T_cp_sat_C": round(t_sat, 1),
            "delta_T_pinch_C": round(delta_t_pinch, 1),
            "pinch_warning": pinch_warning,
            "phase": "Doymuş Kaynama (Pool Boiling)",
        },
        "preheater": {
            "Q_kW": round(q_pre / 1000.0, 2),
            "Q_sensible_kW": round(q_pre / 1000.0, 2),
            "Q_latent_kW": round(q_evap / 1000.0, 2),
            "T_oil_in_C": round(t_oil_evap_out, 1),
            "T_oil_out_C": round(t_oil_ph_out, 1),
            "T_cp_in_C": round(t_cp_liq_in, 1),
            "T_cp_sat_C": round(t_sat, 1),
            "phase": "Sıvı Ön Isıtma (Sensible Liquid Heating)",
        },
        "recuperator": {
            "enabled": enable_recuperator,
            "eff": round(recup_eff, 3),
            "Q_kW": round(q_recup_kw, 2),
            "T_hot_in_C": round(t_exh_hot_in, 1),
            "T_hot_out_C": round(t_exh_hot_out, 1),
            "T_cold_in_C": round(t_cp_in, 1),
            "T_cold_out_C": round(t_recup_cold_out, 1),
        },
        "condenser": {
            "type": condenser_type,
            "type_label": "Hava Soğutmalı Kondenser (ACC)"
            if condenser_type == "air"
            else "Su Soğutmalı Kondenser (Gövde-Boru)",
            "warning": condenser_warning,
            "infeasible": condenser_infeasible,
            "Q_kW": round(q_cond_kw, 2),
            "P_cond_bar": round(p_cond_bar, 2),
            "T_sat_C": round(t_cond_sat_c, 1),
            "T_liquid_out_C": round(t_cp_in, 1),
            "subcooling_K": round(subcooling_k, 1),
            "coolant_name": "Çevre Havası (Ambient Air)" if condenser_type == "air" else "Soğutma Suyu (Cooling Water)",
            "T_coolant_in_C": round(t_air_in if condenser_type == "air" else t_cw_in, 1),
            "T_coolant_out_C": round(t_air_out if condenser_type == "air" else t_cw_out, 1),
            "m_coolant_kg_s": round(m_air_kg_s if condenser_type == "air" else m_cw_kg_s, 2),
            "m_air_kg_s": round(m_air_kg_s, 2) if condenser_type == "air" else 0.0,
            "m_cw_kg_s": round(m_cw_kg_s, 2) if condenser_type == "water" else 0.0,
            "m_cw_m3_h": round(m_cw_kg_s * 3.6, 1) if condenser_type == "water" else 0.0,
            "V_air_m3_s": round(v_air_m3_s, 1) if condenser_type == "air" else 0.0,
            "fan_count": fan_count,
            "W_parasitic_kW": round(w_cond_parasitic_kw, 2),
            "W_shaft_kW": round(w_cond_shaft_kw, 2),
            "W_fan_kW": round(w_fan_kw, 2),
            "W_cw_pump_kW": round(w_cw_pump_kw, 2),
            "phase": "Yoğuşma (Kanatçıklı Boru ACC)"
            if condenser_type == "air"
            else "Yoğuşma (Su Soğutmalı Gövde-Boru)",
        },
        "pump": {
            "W_el_kW": round(w_pump_kw, 2),
            "W_shaft_kW": round(w_pump_shaft_kw, 2),
            "dp_bar": round(dp_oil_bar, 2),
            "dp_pipe_bar": round(dp_pipe_bar, 3),
            "m_oil_kg_s": round(m_oil, 2),
            "T_oil_C": round(t_oil_ret_mixed, 1),
            "NPSH_a_m": round(npsh_a_oil, 2),
            "NPSH_r_m": round(npsh_r_oil, 2),
            "NPSH_margin_m": round(npsh_margin_oil, 2),
            "cavitation_warning": oil_cavitation_warning,
        },
        "feed_pump": {
            "W_el_kW": round(w_cp_pump_kw, 2),
            "W_shaft_kW": round(w_cp_pump_shaft_kw, 2),
            "dp_bar": round(dp_cp_bar, 2),
            "m_cp_kg_s": round(m_cp_actual, 2),
            "T_fluid_C": round(t_cp_in, 1),
            "NPSH_a_m": round(npsh_a_cp, 2),
            "NPSH_a_sat_m": round(npsh_a_cp_sat, 2),
            "NPSH_r_m": round(npsh_r_cp, 2),
            "NPSH_margin_m": round(npsh_margin_cp, 2),
            "cavitation_warning": cp_cavitation_warning,
            "subcooling_npsh_dependent": subcooling_npsh_dependent,
        },
        "orc": {
            "P_evap_bar": round(p_evap, 1),
            "P_cond_bar": round(p_cond_bar, 1),
            "T_sat_C": round(t_sat, 1),
            "T_sup_C": round(t_cp_sup, 1),
            "m_cp_kg_s": round(m_cp, 2),
            "m_cp_actual_kg_s": round(m_cp_actual, 2),
            "flow_limited": bool(m_cp_actual < 0.995 * m_cp),
            "Q_total_kW": round(q_orc_total / 1000.0, 2),
            "Q_cond_kW": round(q_cond_kw, 2),
            "subcooling_K": round(subcooling_k, 1),
            "W_turb_kW": round(w_turb_kw, 2),
            "W_turb_mech_kW": round(w_turb_mech_kw, 2),
            "eta_carnot": round(eta_carnot, 3),
            "W_feed_pump_kW": round(w_cp_pump_kw, 2),
            "W_net_kW": round(w_net_kw, 2),
            "cycle_eff_pct": round(eta_orc_thermal * 100.0, 2),
            "cycle_eff_gross_pct": round(eta_orc_gross * 100.0, 2),
            "plant_eff_pct": round(overall_eff_pct, 2),
            "delta_T_pinch_C": round(delta_t_pinch, 1),
            "pinch_warning": pinch_warning,
            "cp_cavitation_warning": cp_cavitation_warning,
            "dh_is_kJ_kg": round(dh_is / 1000.0, 2),
            "thermo_engine": props_exp["engine"],
            "converged": converged,
            "convergence_diff": round(diff, 4),
            "convergence_warning": None
            if converged
            else f"Termal yağ kapalı döngü çözücüsü 400 iterasyonda tam yakınsamadı (kalan fark = {diff:.3f} K).",
        },
    }
