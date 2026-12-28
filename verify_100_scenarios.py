#!/usr/bin/env python3
"""Comprehensive 100+ Scenario Dynamic Verification & First Law Energy Balance Validation.

Validates:
1. Flue gas mass flow rate (m_flue) sensitivity (dQ/dm_flue > 0, physical limits)
2. Thermal oil split (split_oil) sensitivity (hydraulic pressure drop, mixed header T)
3. First Law Energy Balance: Q_boiler >= Q_ORC (strictly enforced across all runs)
4. Condenser selection: Air-Cooled (ACC) vs. Water-Cooled (parasitic loads, flow rates)
5. 1 to 5 parallel WHRU trains and bypass ratios (0% to 100%)
"""

import math
import sys

import numpy as np

from orc_system_model import solve_orc_system


def run_scenario_matrix():
    print("=" * 80)
    print("🚀 RUNNING 100+ DYNAMIC THERMODYNAMIC SCENARIOS FOR ORC & WHRU NETWORK")
    print("=" * 80)

    scenarios = []
    scenario_id = 0

    # Matrix 1: Flue Gas Mass Flow Rate Sweep (m_flue from 8 to 40 kg/s) across 1, 2, 3 boilers
    for n_b in [1, 2, 3]:
        for m_flue in [8.0, 12.0, 16.0, 20.0, 25.0, 30.0, 35.0, 40.0]:
            scenario_id += 1
            scenarios.append(
                {
                    "id": scenario_id,
                    "category": "Flue Gas Sensitivity",
                    "params": {
                        "n_boilers": n_b,
                        "m_flue_1": m_flue,
                        "condenser_type": "water",
                        "bypass_ratio": 0.0,
                    },
                }
            )

    # Matrix 2: Thermal Oil Split Sweep (split from 0.05 to 0.95) across dual WHRU
    for split in [0.05, 0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 0.95]:
        scenario_id += 1
        scenarios.append(
            {
                "id": scenario_id,
                "category": "Oil Split Hydraulic Sensitivity",
                "params": {
                    "n_boilers": 2,
                    "split_oil_whru": split,
                    "condenser_type": "water",
                    "bypass_ratio": 0.0,
                },
            }
        )

    # Matrix 3: Bypass Ratio Sweep (0% to 100%)
    for bp in [0.0, 0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 1.0]:
        scenario_id += 1
        scenarios.append(
            {
                "id": scenario_id,
                "category": "Bypass Valve Regulation",
                "params": {
                    "n_boilers": 2,
                    "bypass_ratio": bp,
                    "condenser_type": "water",
                },
            }
        )

    # Matrix 4: Condenser Type Comparison (Water vs Air-Cooled ACC) across ambient temperatures
    for c_type in ["water", "air"]:
        for t_amb in [15.0, 20.0, 25.0, 30.0, 35.0, 40.0, 45.0]:
            scenario_id += 1
            p = {
                "n_boilers": 2,
                "condenser_type": c_type,
                "bypass_ratio": 0.0,
            }
            if c_type == "air":
                p["T_air_in"] = t_amb
                p["P_cond_bar"] = 2.0
            else:
                p["T_cw_in"] = min(35.0, t_amb)
                p["P_cond_bar"] = 1.5
            scenarios.append({"id": scenario_id, "category": f"Condenser {c_type.upper()}", "params": p})

    # Matrix 5: Multi-Boiler Scalability (1, 2, 3, 4, 5 boilers) with asymmetric loads
    for n_b in [1, 2, 3, 4, 5]:
        for flue_t in [420.0, 460.0, 500.0, 540.0]:
            scenario_id += 1
            params: dict = {
                "n_boilers": n_b,
                "condenser_type": "water" if n_b % 2 == 0 else "air",
            }
            for i in range(1, n_b + 1):
                params[f"m_flue_{i}"] = 16.0 + (i - 1) * 2.0
                params[f"T_flue_in_{i}"] = flue_t
                params[f"UA_boiler_{i}_kW_K"] = 32.0
                params[f"split_oil_{i}"] = 1.0 / n_b
            scenarios.append(
                {
                    "id": scenario_id,
                    "category": f"{n_b}-Boiler Train",
                    "params": params,
                }
            )

    # Matrix 6: Cyclopentane Cycle Pressure Variations (P_evap from 10 to 24 bar)
    for p_evap in [10.0, 12.0, 14.0, 16.0, 18.0, 20.0, 22.0, 24.0]:
        for m_cp in [8.0, 11.5, 15.0]:
            scenario_id += 1
            scenarios.append(
                {
                    "id": scenario_id,
                    "category": "ORC Cycle Parameters",
                    "params": {
                        "n_boilers": 2,
                        "P_evap_bar": p_evap,
                        "m_cp": m_cp,
                        "m_cp_kg_s": m_cp,
                        "condenser_type": "water",
                    },
                }
            )

    total_scenarios = len(scenarios)
    print(f"Total Scenarios Generated: {total_scenarios} (Target >= 100: PASS)")

    results = []
    first_law_violations = 0
    second_law_violations = 0
    m_flue_sensitivity_failures = 0
    hydraulic_failures = 0

    prev_q_by_nb = {}

    for s in scenarios:
        res = solve_orc_system(s["params"])
        s_id = s["id"]
        cat = s["category"]

        q_boiler = res["boiler"]["Q_kW"]
        q_orc = res["orc"]["Q_total_kW"]
        w_net = res["orc"]["W_net_kW"]
        w_turb = res["orc"]["W_turb_kW"]
        cond = res["condenser"]
        bypass = s["params"].get("bypass_ratio", 0.0)

        # 1. First Law Verification: Q_boiler >= Q_ORC
        # Kararlı halde baypas edilen yağ ısısını döngüde tutar: Q_ORC = Q_boiler - Q_pipe_loss (%0.1 yakınsama payı)
        q_expected = q_boiler - res["superheater"]["Q_pipe_loss_kW"] if bypass < 0.99 else 0.0
        q_sum_zones = res["superheater"]["Q_kW"] + res["evaporator"]["Q_kW"] + res["preheater"]["Q_kW"]
        all_finite = all(
            math.isfinite(float(v))
            for v in (
                q_boiler,
                q_orc,
                w_net,
                w_turb,
                cond["Q_kW"],
                res["superheater"]["T_oil_in_C"],
                res["superheater"]["T_oil_out_C"],
                res["evaporator"]["T_oil_out_C"],
                res["preheater"]["T_oil_out_C"],
                res["orc"]["delta_T_pinch_C"],
            )
        )
        first_law_ok = (
            all_finite
            and bool(res["orc"].get("converged", False))
            and abs(q_orc - q_expected) <= 0.001 * max(q_boiler, 1.0) + 0.02
            and abs(q_orc - q_sum_zones) <= 0.2
            and res["superheater"]["T_oil_in_C"] >= res["superheater"]["T_oil_out_C"] - 0.1
            and res["superheater"]["T_oil_out_C"] >= res["evaporator"]["T_oil_out_C"] - 0.1
            and res["evaporator"]["T_oil_out_C"] >= res["preheater"]["T_oil_out_C"] - 0.1
            and (res["orc"]["m_cp_actual_kg_s"] <= 0.01 or res["orc"]["delta_T_pinch_C"] >= -0.1)
        )

        if not first_law_ok:
            first_law_violations += 1
            print(
                f"❌ FIRST LAW / CONVERGENCE VIOLATION in #{s_id}: Q_boiler={q_boiler:.2f} kW, Q_ORC={q_orc:.2f} kW, "
                f"sum_zones={q_sum_zones:.2f} kW, conv={res['orc'].get('converged')}, finite={all_finite}, Bypass={bypass:.2f}"
            )

        # 1b. Second Law & Full-Bypass Guard
        eta_carnot_pct = float(res["orc"]["eta_carnot"]) * 100.0
        cycle_eff_pct = float(res["orc"].get("cycle_eff_pct", 0.0))
        carnot_w_cap = q_orc * float(res["orc"]["eta_carnot"]) + 0.1
        full_bypass_bad = bypass >= 0.999 and q_orc > 1e-3
        if not all_finite or cycle_eff_pct > eta_carnot_pct + 0.1 or w_turb > carnot_w_cap or full_bypass_bad:
            second_law_violations += 1
            print(
                f"❌ SECOND LAW / BYPASS VIOLATION in #{s_id}: eff={cycle_eff_pct:.2f}% > carnot={eta_carnot_pct:.2f}%, "
                f"W_turb={w_turb:.2f} > cap={carnot_w_cap:.2f}, Q_ORC={q_orc:.3f}"
            )

        # 2. Check m_flue monotonic increase
        if cat == "Flue Gas Sensitivity":
            nb = s["params"]["n_boilers"]
            if nb in prev_q_by_nb and q_boiler <= prev_q_by_nb[nb]:
                m_flue_sensitivity_failures += 1
                print(f"❌ NON-MONOTONIC Q_flue in #{s_id}: prev={prev_q_by_nb[nb]:.2f}, current={q_boiler:.2f}")
            prev_q_by_nb[nb] = q_boiler

        # 3. Check hydraulic split
        if cat == "Oil Split Hydraulic Sensitivity":
            split = s["params"]["split_oil_whru"]
            dp1 = res["boiler_1"]["dp_bar"]
            dp2 = res["boiler_2"]["dp_bar"]
            if split > 0.5 and dp1 < dp2 or split < 0.5 and dp1 > dp2:
                hydraulic_failures += 1

        # 4. Check Condenser parasitics
        c_type = cond["type"]
        if c_type == "air":
            assert "ACC" in cond["type_label"]
            assert cond["W_parasitic_kW"] > 0
            assert "m_air_kg_s" in cond
        else:
            assert "Su" in cond["type_label"]
            assert cond["W_parasitic_kW"] >= 0
            assert "m_cw_kg_s" in cond

        results.append(
            {
                "id": s_id,
                "category": cat,
                "n_boilers": res["boiler"]["n_boilers"],
                "Q_boiler_kW": q_boiler,
                "Q_orc_kW": q_orc,
                "W_net_kW": w_net,
                "W_turb_kW": w_turb,
                "cond_type": c_type,
                "cond_w_parasitic_kW": cond["W_parasitic_kW"],
                "first_law_ok": first_law_ok,
            }
        )

    # Summary Statistics
    q_boilers = [r["Q_boiler_kW"] for r in results]
    q_orcs = [r["Q_orc_kW"] for r in results]
    w_nets = [r["W_net_kW"] for r in results]

    print("\n" + "=" * 80)
    print("📊 100+ SCENARIO VALIDATION REPORT & METRICS")
    print("=" * 80)
    print(f"Total Scenarios Evaluated       : {len(results)}")
    print(
        f"First Law Violations (Q_orc != Q_b): {first_law_violations} (0 REQUIRED -> {'✅ PASS' if first_law_violations == 0 else '❌ FAIL'})"
    )
    print(
        f"Second Law / Bypass Violations   : {second_law_violations} (0 REQUIRED -> {'✅ PASS' if second_law_violations == 0 else '❌ FAIL'})"
    )
    print(
        f"Flue Gas Sensitivity Anomalies   : {m_flue_sensitivity_failures} (0 REQUIRED -> {'✅ PASS' if m_flue_sensitivity_failures == 0 else '❌ FAIL'})"
    )
    print(
        f"Hydraulic Split Anomalies        : {hydraulic_failures} (0 REQUIRED -> {'✅ PASS' if hydraulic_failures == 0 else '❌ FAIL'})"
    )
    print("-" * 80)
    print(
        f"Q_boiler Range (min / mean / max): {np.min(q_boilers):.1f} / {np.mean(q_boilers):.1f} / {np.max(q_boilers):.1f} kW"
    )
    print(f"Q_ORC Range    (min / mean / max): {np.min(q_orcs):.1f} / {np.mean(q_orcs):.1f} / {np.max(q_orcs):.1f} kW")
    print(f"W_net Range    (min / mean / max): {np.min(w_nets):.1f} / {np.mean(w_nets):.1f} / {np.max(w_nets):.1f} kW")
    print("=" * 80)

    # Spot checks of Air vs Water Condenser
    acc_samples = [r for r in results if r["cond_type"] == "air" and r["category"].startswith("Condenser")]
    water_samples = [r for r in results if r["cond_type"] == "water" and r["category"].startswith("Condenser")]

    print("\n🔬 CONDENSER PARASITIC COMPARISON (WATER vs. ACC):")
    print(
        f"{'Condition':<25} | {'Water W_pump (kW)':<18} | {'ACC W_fan (kW)':<18} | {'Parasitic Ratio (ACC/Water)':<20}"
    )
    print("-" * 85)
    for w_s, a_s in zip(water_samples[:5], acc_samples[:5], strict=False):
        ratio = a_s["cond_w_parasitic_kW"] / max(0.01, w_s["cond_w_parasitic_kW"])
        print(
            f"Case {w_s['id']} vs {a_s['id']:<18} | {w_s['cond_w_parasitic_kW']:<18.2f} | {a_s['cond_w_parasitic_kW']:<18.2f} | {ratio:<20.2f}x"
        )

    all_passed = (
        first_law_violations == 0
        and second_law_violations == 0
        and m_flue_sensitivity_failures == 0
        and hydraulic_failures == 0
    )
    return all_passed


if __name__ == "__main__":
    success = run_scenario_matrix()
    sys.exit(0 if success else 1)
