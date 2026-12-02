"""Mobile adapters for desktop calculators without a command-line interface.

No numerical formula or acceptance gate is replaced here. Requests use SI units;
results retain the original core's assumptions and unknown terms. Imports are lazy
so catalog discovery needs neither Qt nor all numerical dependencies.
"""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import tempfile


TOOL_DEFAULTS = {
    "X01": {"operating": {"rms_current_a": 2, "turn_on_current_a": 2, "turn_off_current_a": 4,
        "drain_voltage_v": 48, "frequency_hz": 100000, "role": "main", "dead_time_on_s": 5e-8,
        "dead_time_off_s": 5e-8}, "devices": [{"name": "Synthetic example; replace from datasheet",
        "rds_on_ohm": .02, "gate_voltage_v": 10, "gate_charge_c": 3e-8, "coss_f": 1e-10,
        "eoss_j": None, "qgs_c": 8e-9, "qg_threshold_c": 3e-9, "qgd_c": 1e-8,
        "gate_resistance_ohm": 4, "miller_voltage_v": 4, "threshold_voltage_v": 2,
        "body_diode_drop_v": .8, "temperature_c": 100, "source": "Synthetic demonstration; not a selected part"}]},
    "X02": {"control": "CMC", "delta_current_a": 2.5, "delta_voltage_v": .15,
        "crossover_hz": 10000, "phase_margin_deg": 60, "esr_ohm": .05, "inductance_h": None},
    "X03": {"branches": [{"capacitance_f": 1e-4, "esr_ohm": .01, "esl_h": 2e-9, "name": "C1"},
        {"capacitance_f": 1e-4, "esr_ohm": .02, "esl_h": 4e-9, "name": "C2"},
        {"capacitance_f": 1e-5, "esr_ohm": .03, "esl_h": 6e-9, "name": "C3"}],
        "total_rms_a": 3, "frequency_hz": 100000},
    "X04": {"input_power_w": 100, "minimum_voltage_v": 85, "ripple_fraction": .2, "line_frequency_hz": 47},
    "X05": {"leakage_inductance_h": 2e-6, "peak_primary_current_a": 3, "frequency_hz": 100000,
        "reflected_voltage_v": 100, "clamp_ratio": 1.5, "ripple_fraction": .05},
    "X06": {"ringing_frequency_hz": 3e7, "loaded_frequency_hz": 1.5e7, "added_capacitance_f": 3e-10,
        "switching_frequency_hz": 100000, "voltage_swing_v": 48},
    "X07": {"operation": "design", "reference_v": 2.5, "target_v": 12, "known_resistance_ohm": 10000,
        "known_arm": "low", "series": "E96", "parallel": False, "resistor_tolerance": .01, "reference_tolerance": .01},
    "X08": {"minimum_output_v": 5, "maximum_output_v": 12, "reference_v": 1.25,
        "maximum_adjust_v": 3.3, "top_resistance_ohm": 100000},
    "X09": {"minimum_output_v": 5, "maximum_output_v": 12, "reference_v": 1.25,
        "bits": 4, "top_resistance_ohm": 100000},
    "X10": {"value": 1000, "category": "flux_density", "from_unit": "G", "to_unit": "mT"},
    "X12": {"configuration": "pi", "inductance_h": 4.7e-6, "inductor_dcr_ohm": .001,
        "inductor_srf_hz": 1.6e7, "filter_capacitance_f": 1e-5, "filter_esr_ohm": .005,
        "filter_esl_h": 4e-9, "converter_capacitance_f": 4.7e-6, "converter_esr_ohm": .005,
        "converter_esl_h": 4e-9, "damping_capacitance_f": 68e-6, "damping_resistance_ohm": .5,
        "damping_esr_ohm": .025, "damping_esl_h": 7e-9, "input_voltage_v": 12, "input_current_a": 1,
        "minimum_frequency_hz": 10, "maximum_frequency_hz": 1e8, "points": 401,
        "damping_frequency_hz": None, "noise_frequency_hz": 5e5, "ripple_amplitude_v": .015, "limit_dbuv": 65},
    "G04": {"start_voltage_v": 400, "end_voltage_v": 300, "input_power_w": 100, "hold_time_s": .02},
}
TOOL_NAMES = {"X01": "FET 损耗与器件比较", "X02": "负载阶跃电容", "X03": "并联电容电流分配",
    "X04": "AC/DC 整流母线电容", "X05": "Flyback RCD 吸收", "X06": "RC 吸收",
    "X07": "输出分压与标准阻值", "X08": "模拟调压网络", "X09": "GPIO 档位调压",
    "X10": "物理单位转换", "X12": "差模 LC / π 滤波器", "G04": "恒功率保持时间"}
DATABASE_FILES = {
    "engineering_catalog": "engineering_data/catalog.json",
    "csc_magnetics": "engineering_data/csc_magnetic_catalog.json",
    "magnetic_supplements": "engineering_data/magnetic_supplemental_records.json",
    "brand_taxonomy": "engineering_data/brand_taxonomy.json",
    "llc_devices": "llc_design/data/devices.json",
    "llc_cores": "llc_design/data/cores.json",
    "llc_materials": "llc_design/data/materials.json",
    "magnetic_catalog": "llc_design/data/magnetic_catalog.json",
    "transformer_presets": "llc_design/data/transformer_core_presets.json",
    "tdk_presets": "llc_design/data/tdk_transformer_presets.json",
    "tdk_loss_points": "llc_design/data/tdk_loss_points.json",
    "pfc_mosfets": "pfc_design/data/mosfets.json",
    "pfc_diodes": "pfc_design/data/diodes.json",
    "pfc_cores": "pfc_design/data/cores.json",
    "steinmetz_coefficients": "pfc_design/data/steinmetz_coefficients.json",
}


# Static catalog snapshots, checked against the kernel defaults by regression.
# Keep catalog startup independent from NumPy/SciPy/Qt imports.
CATALOG_DEFAULTS = json.loads(r'''
{
  "ThreePhaseConfig": {
    "line_line_rms_v": 400.0,
    "grid_hz": 50.0,
    "nominal_hz": 50.0,
    "bus_voltage_v": 700.0,
    "output_power_w": 10000.0,
    "inductance_h": 0.0006,
    "resistance_ohm": 0.08,
    "bus_capacitance_f": 0.0022,
    "control_hz": 20000.0,
    "voltage_loop_hz": 2000.0,
    "current_kp": 3.77,
    "current_ki": 503.0,
    "voltage_kp": 0.5,
    "voltage_ki": 20.0,
    "current_controller": null,
    "voltage_controller": null,
    "current_sense": {
      "gain": 1.0,
      "pole_hz": 0.0,
      "delay_ticks": 0,
      "adc_v_per_unit": 0.0,
      "adc_bias_v": 0.0,
      "adc_reference_v": 3.3
    },
    "voltage_sense": {
      "gain": 1.0,
      "pole_hz": 0.0,
      "delay_ticks": 0,
      "adc_v_per_unit": 0.0,
      "adc_bias_v": 0.0,
      "adc_reference_v": 3.3
    },
    "voltage_delay_ticks": 0,
    "load_model": "constant_power",
    "analysis_min_hz": 0.05,
    "analysis_max_hz": 20000.0,
    "analysis_points": 1200,
    "current_limit_a": 60.0,
    "iq_reference_a": 0.0,
    "current_slew_a_per_s": 2000.0,
    "modulation_limit": 0.98,
    "pwm_delay_ticks": 1,
    "pll_kind": "SRF",
    "pll_bandwidth_hz": 20.0,
    "pll_damping": 0.707,
    "pll_min_hz": 40.0,
    "pll_max_hz": 70.0,
    "pll_initial_deg": -30.0,
    "pll_lock_error": 0.02,
    "pll_lock_time_s": 0.01,
    "duration_s": 0.3,
    "integration_substeps": 4,
    "load_ramp_s": 0.05,
    "disturbance_time_s": 0.15,
    "grid_after_hz": 50.0,
    "phase_step_deg": 0.0,
    "load_step_ratio": 1.0
  },
  "PLLConfig": {
    "sample_hz": 20000,
    "nominal_hz": 50,
    "bandwidth_hz": 20,
    "damping": 0.707,
    "minimum_hz": 40,
    "maximum_hz": 70,
    "nominal_peak_v": 326.598632371,
    "initial_angle_deg": -30,
    "lock_error": 0.02,
    "lock_time_s": 0.01,
    "sogi_k": 1.4142135623730951
  },
  "PLLScenario": {
    "duration_s": 0.5,
    "disturbance_s": 0.2,
    "after_hz": 52,
    "phase_step_deg": 20,
    "negative_sequence": 0.15,
    "fifth_harmonic": 0.05,
    "seventh_harmonic": 0.03,
    "sag_ratio": 0.8
  },
  "LossParameters": {
    "rds_on_ohm": 0,
    "switch_energy_j": 0,
    "energy_reference_v": 400,
    "energy_reference_a": 20,
    "vienna_switch_kind": "back_to_back",
    "bridge_diode_vf_v": 0,
    "bridge_diode_resistance_ohm": 0,
    "diode_vf_v": 0,
    "diode_resistance_ohm": 0,
    "capacitor_esr_ohm": 0,
    "hf_ac_resistance_ratio": 1,
    "turns": 0,
    "ae_mm2": 0,
    "ve_mm3": 0,
    "material_key": "TDK_PC40_2002",
    "core_temperature_c": 100
  },
  "DABConfig": {
    "va_v": 400.0,
    "vb_cases_v": [
      300.0,
      350.0,
      400.0,
      450.0,
      500.0
    ],
    "load_ratios": [
      0.1,
      0.3,
      0.5,
      0.75,
      1.0
    ],
    "turns_ratio": 1.0,
    "switching_hz": 80000.0,
    "inductance_h": 3e-05,
    "primary_capacitance_f": 4.7e-06,
    "output_capacitance_f": 0.001,
    "series_resistance_ohm": 0.02,
    "low_power_w": 5000.0,
    "rated_power_w": 7000.0,
    "derate_end_v": 350.0,
    "rated_start_v": 400.0,
    "p_limit": 0.995,
    "wave_samples": 16384,
    "tbclk_hz": 100000000.0
  },
  "TPSConstraints": {
    "power_tolerance_fraction": 0.005,
    "peak_current_limit_a": 100.0,
    "min_active_pu": 0.02,
    "min_commutation_current_a": null
  },
  "LLCDesignSpec": {
    "vbus_nom_v": 400.0,
    "vbus_min_normal_v": 360.0,
    "vbus_max_v": 420.0,
    "vbus_hold_end_v": 300.0,
    "vout_v": 53.0,
    "pout_w": 3000.0,
    "efficiency_assumption": 0.96,
    "primary_topology": "FULL_BRIDGE",
    "secondary_topology": "FULL_BRIDGE_SR",
    "magnetics_mode": "SEPARATE",
    "integrated_inductance_source": "INDUCTANCE_MATRIX",
    "integrated_characterized_primary_turns": null,
    "integrated_characterized_secondary_turns": null,
    "integrated_characterized_core": "",
    "integrated_minimum_insulation_m": 0.0002,
    "integrated_geometry_tolerance": 0.35,
    "integrated_interwinding_gap_m": 0.0002,
    "integrated_interlayer_gap_m": 5e-05,
    "integrated_lp_h": null,
    "integrated_ls_h": null,
    "integrated_mutual_h": null,
    "integrated_lshort_h": null,
    "integrated_measurement_frequency_hz": 100000.0,
    "integrated_measurement_note": "",
    "integrated_target_lr_h": null,
    "integrated_target_tolerance": 0.1,
    "parameter_mode": "AUTO_DESIGN",
    "resonant_frequency_hz": 100000.0,
    "minimum_frequency_hz": 60000.0,
    "maximum_frequency_hz": 180000.0,
    "ln_ratio": 5.0,
    "q_full_load": 0.35,
    "primary_turns": 30,
    "secondary_turns": 4,
    "user_lr_h": null,
    "user_cr_f": null,
    "user_lm_h": null,
    "rectifier_equivalent_drop_v": 0.4,
    "bus_capacitance_f": 0.0018,
    "requested_hold_time_s": 0.02,
    "output_capacitance_f": 0.0015,
    "output_cap_esr_ohm": 0.0015,
    "output_ripple_limit_vpp": 0.5,
    "resonant_cap_esr_ohm": 0.004,
    "resonant_cap_voltage_rating_v": 1000.0,
    "resonant_cap_rms_current_rating_a": 30.0,
    "primary_device": "REF_650V_SIC_45M",
    "primary_parallel_devices": 1,
    "primary_deadtime_s": 2e-07,
    "primary_zvs_margin_required": 1.2,
    "primary_turnoff_current_factor": 1.2,
    "sr_device": "REF_100V_SI_1P8M",
    "sr_parallel_devices_per_position": 2,
    "sr_deadtime_s": 1e-07,
    "sr_turnoff_advance_s": 3e-08,
    "sr_coss_dissipation_factor": 0.35,
    "sr_turnon_delay_s": 6e-08,
    "sr_driver_propagation_s": 3e-08,
    "sr_turnoff_propagation_s": 3e-08,
    "sr_blanking_s": 4e-08,
    "sr_timing_guard_s": 2e-08,
    "sr_reverse_current_limit_a": 0.5,
    "ambient_temperature_c": 45.0,
    "primary_junction_temperature_c": 100.0,
    "sr_junction_temperature_c": 100.0,
    "winding_temperature_c": 100.0,
    "transformer_rth_k_per_w": 5.0,
    "resonant_inductor_rth_k_per_w": 6.0,
    "magnetic_thermal_max_iterations": 12,
    "magnetic_thermal_tolerance_c": 0.25,
    "magnetic_waveform_samples": 2048,
    "magnetic_hotspot_limit_c": 130.0,
    "magnetic_candidate_full_evaluation_limit": 32,
    "litz_strand_copper_diameter_m": 0.0001,
    "litz_strand_outer_diameter_m": 0.000112,
    "litz_packing_factor": 0.55,
    "litz_current_density_target_a_per_mm2": 5.0,
    "litz_current_density_max_a_per_mm2": 6.0,
    "transformer_winding_layout": "P/2-S-P/2",
    "transformer_winding_type": "litz",
    "transformer_core_families": [
      "PQ",
      "EE",
      "EC",
      "EER",
      "ETD"
    ],
    "resonant_inductor_core_families": [
      "PQ",
      "EE",
      "EC",
      "EER",
      "ETD"
    ],
    "transformer_max_fill_factor": 0.6,
    "transformer_max_b_t": 0.2,
    "transformer_max_gap_mm": 4.0,
    "transformer_insulation_area_mm2": 28.0,
    "resonant_inductor_max_layers": 2,
    "resonant_inductor_max_fill_factor": 0.55,
    "resonant_inductor_max_b_t": 0.22,
    "resonant_inductor_max_gap_mm": 3.0,
    "litz_max_harmonic": 15,
    "litz_transposition_quality": 0.9,
    "litz_sub_bundle_coupling_factor": 0.12,
    "winding_termination_resistance_fraction": 0.03,
    "litz_proximity_correction": 1.0,
    "transformer_proximity_severity": 1.0,
    "inductor_proximity_severity": 1.0,
    "include_gap_fringing_loss": true,
    "gap_to_winding_distance_mm": 3.0,
    "gap_fringing_calibration": 1.0,
    "minimum_inductive_angle_deg": 3.0,
    "primary_voltage_derating": 0.8,
    "sr_voltage_overshoot_factor": 1.35,
    "sr_voltage_derating": 0.8,
    "capacitor_voltage_derating": 0.8,
    "minimum_modeled_load_fraction": 0.1
  },
  "FerriteCoreInput": {
    "preset_key": "TDK_PQ35_35_B65881A_N87",
    "manufacturer": "TDK Electronics",
    "part_number": "B65881A0000R087",
    "shape": "PQ35/35",
    "material_key": "TDK_N87_REF",
    "material_grade": "N87",
    "ae_mm2": 171.0,
    "amin_mm2": 161.0,
    "le_mm": 79.7,
    "ve_mm3": 13650.0,
    "sigma_l_over_a_per_mm": 0.465,
    "al_nh": 4500.0,
    "mu_e": 1670.0,
    "winding_area_mm2": 158.0,
    "mean_turn_length_mm": 76.0,
    "usable_winding_width_mm": 24.6,
    "ar_uohm": 16.5,
    "core_mass_g": 74.0,
    "thermal_resistance_k_per_w": 5.0,
    "datasheet_loss_ref_w": 8.75,
    "datasheet_loss_ref_frequency_hz": 100000.0,
    "datasheet_loss_ref_b_t": 0.2,
    "datasheet_loss_ref_temperature_c": 100.0,
    "source": "TDK PQ35/35 B65881A + B65882B, October 2022",
    "source_notes": []
  },
  "TransformerSynthesisSettings": {
    "nominal_tank_gain": 1.0,
    "max_flux_density_t": 0.18,
    "strand_copper_diameter_mm": 0.1,
    "strand_outer_diameter_mm": 0.112,
    "strand_count_step": 50,
    "current_density_target_a_per_mm2": 6.0,
    "current_density_max_a_per_mm2": 8.0,
    "packing_factor": 0.55,
    "max_fill_factor": 0.6,
    "insulation_area_mm2": 28.0,
    "winding_layout": "P/2-S-P/2",
    "max_secondary_turns_search": 40,
    "max_primary_turns_search": 500,
    "turn_ratio_tolerance": 0.04,
    "workpoint_scope": "all",
    "auto_select_core": false,
    "area_product_material_key": "TDK_N87_REF",
    "area_product_margin": 1.15,
    "area_product_delta_t_rise_c": 55.0
  }
}
''')


def _example(action, title, **params):
    defaults = {}
    if action.startswith("three_phase."):
        defaults["config"] = "ThreePhaseConfig"
        if action == "three_phase.performance":
            defaults["losses"] = "LossParameters"
    elif action == "pll.compare":
        defaults = {"config": "PLLConfig", "scenario": "PLLScenario"}
    elif action in ("dab.optimize", "dab.metrics"):
        defaults["config"] = "DABConfig"
        if action == "dab.optimize":
            defaults["limits"] = "TPSConstraints"
    elif action in ("magnetics.recommend_core", "magnetics.transformer"):
        defaults["spec"] = "LLCDesignSpec"
        if action == "magnetics.transformer":
            defaults.update(core="FerriteCoreInput", settings="TransformerSynthesisSettings")
    for field, kind in defaults.items():
        params[field] = {**deepcopy(CATALOG_DEFAULTS[kind]), **params.get(field, {})}
    return {"id": action, "title": title, "request": {"action": action, **params}}


def _schema(defaults):
    """Lightweight editable JSON schema; numerical validation stays in the core."""
    if isinstance(defaults, dict):
        return {"type": "object", "properties": {k: _schema(v) for k, v in defaults.items()}, "default": defaults}
    if isinstance(defaults, list):
        return {"type": "array", "items": _schema(defaults[0]) if defaults else {}, "default": defaults}
    if defaults is None:
        return {"type": ["number", "null"], "default": None}
    return {"type": "boolean" if isinstance(defaults, bool) else "number" if isinstance(defaults, (int, float)) else "string", "default": defaults}


def _response_plots(frequency, response, label="Response"):
    import numpy as np
    return [{"title": label + " · 幅频", "x": frequency, "x_scale": "log", "x_label": "Hz",
             "traces": [{"name": label, "y": 20 * np.log10(np.maximum(np.abs(response), 1e-300)), "unit": "dB"}]},
            {"title": label + " · 相频", "x": frequency, "x_scale": "log", "x_label": "Hz",
             "traces": [{"name": label, "y": np.unwrap(np.angle(response)) * 180 / np.pi, "unit": "°"}]}]


def toolbox_catalog():
    examples = [{"id": "toolbox." + key, "title": key + " · " + TOOL_NAMES[key],
                 "request": {"action": "toolbox.calculate", "tool": key, "inputs": deepcopy(value)},
                 "schema": _schema(value)} for key, value in TOOL_DEFAULTS.items()]
    return [
        {"id": "toolbox", "title": "工程计算器", "description": "原桌面 X01–X10、X12 和 G04 全部计算器；SI 单位，未知损耗保持未知。",
         "actions": ["toolbox.calculate", "toolbox.defaults", "toolbox.units"], "examples": examples},
        {"id": "fra", "title": "FRA 频响与环路设计", "description": "导入 Bode100/SIMPLIS/CSV，分析、去嵌、自动设计和拟合；示例是合成模型，不代表实测。",
         "actions": ["fra.import", "fra.analyze", "fra.deembed", "fra.auto_design", "fra.fit", *sorted(FRA_WORKFLOW_ACTIONS)],
         "examples": [
             _example("fra.analyze", "合成三极点环路", synthetic_example=True),
             _example("fra.auto_design", "合成等效对象 PI 自动设计", synthetic_example=True,
                      options={"controller_kind": "pi", "sample_rate_hz": 40000, "target_crossover_hz": 1000,
                               "target_phase_margin_deg": 60, "min_gain_margin_db": 6}),
             _example("fra.fit", "合成三极点对象拟合", synthetic_example=True,
                      options={"max_poles": 3, "fit_delay": False, "max_nfev": 120}),
             _example("fra.import", "导入 CSV 文本", source_format="generic", text="frequency_hz,magnitude_db,phase_deg\n10,20,-60\n100,0,-120\n1000,-20,-170\n"),
             _example("fra.deembed", "去嵌合成单位控制器", synthetic_example=True,
                      controller={"b": [1], "a": [1], "sample_rate_hz": 40000}), *_fra_workflow_examples()]},
        {"id": "three_phase", "title": "三相两电平 dq / PLL", "description": "复用六开关模型、实际采样 PLL、dq 控制环路和候选扫描。模型结果不表示实机验证。",
         "actions": ["three_phase.simulate", "three_phase.loops", "three_phase.candidate", "three_phase.scan", "three_phase.performance", "pll.compare"],
         "examples": [
             _example("three_phase.simulate", "400 V / 700 V，10 kW 三相模型", config={}),
             _example("three_phase.loops", "三相 dq 双环频响", config={}),
             _example("three_phase.candidate", "电流环设计候选（未应用）", config={}, loop="current", fc_hz=1000, pm_deg=60),
             _example("three_phase.scan", "三相保留工作点扫描", config={}, retained=[{"line_line_rms_v": 380}, {"line_line_rms_v": 420}]),
             _example("pll.compare", "SRF / DDSRF / DSOGI 对比", config={}, scenario={}),
             _example("three_phase.performance", "三相器件应力与损耗（缺项保持未知）", config={}, losses={}, resolution={})]},
        {"id": "dab_optimization", "title": "DAB TPS 约束优化", "description": "理想 L 模型精确段积分与 PWM 格点复验；换流电流约束不等于 ZVS 证明。",
         "actions": ["dab.optimize", "dab.metrics"], "examples": [
             _example("dab.optimize", "400 V / 400 V，3 kW TPS 优化", config={}, vb_v=400, target_w=3000, limits={}, grid_points=5),
             _example("dab.metrics", "TPS 相移精确应力", config={}, vb_v=400, phases=[0, .15, .15])]},
        {"id": "magnetics", "title": "磁件与绕组", "description": "原有磁芯面积积、变压器合成、Litz/集肤计算；资料条件和模型限制随结果保留。",
         "actions": ["magnetics.area_product", "magnetics.recommend_core", "magnetics.transformer", "magnetics.litz", "magnetics.skin_depth", "magnetics.impedance_fit", "magnetics.core_loss"],
         "examples": [
             _example("magnetics.area_product", "100 kHz 磁芯面积积筛选", inputs={"sum_va": 2700, "frequency_hz": 100000,
                 "kv": 4, "steinmetz_k": 3, "alpha": 1.43, "beta": 2.72, "b_sat_cap_t": .2,
                 "temperature_c": 100, "delta_t_rise_c": 55}),
             _example("magnetics.recommend_core", "LLC 面积积磁芯推荐", spec={}, options={}),
             _example("magnetics.transformer", "TDK PQ35/35 变压器合成", spec={}, core={}, settings={"workpoint_scope": "nominal"}),
             _example("magnetics.litz", "Litz 股线选型", inputs={"current_rms_a": 5, "strand_copper_diameter_m": .0001, "strand_outer_diameter_m": .00012, "packing_factor": .7, "current_density_a_per_mm2": 4}),
             _example("magnetics.skin_depth", "铜导体集肤深度", frequency_hz=100000, temperature_c=100),
             _example("magnetics.impedance_fit", "合成磁件阻抗拟合", synthetic_example=True),
             _example("magnetics.core_loss", "N87 正弦磁通损耗密度", material_key="TDK_N87_REF", frequency_hz=100000, b_peak_t=.1, temperature_c=100)]},
        {"id": "quasi_pr", "title": "并联多谐振准 PR 控制器", "description": "1/3/5/7/9/11 次谐波，独立并联谐振支路、浮点系数、离散波特图与 C99 输出。手机未进行 C 编译验证。",
         "actions": ["control.quasi_pr"], "examples": [
             _example("control.quasi_pr", "40 kHz / 50 Hz，1/3/5 次谐波", config={"sample_rate_hz": 40000,
                 "grid_frequency_hz": 50, "kp": .1, "branches": [
                 {"harmonic": 1, "kr": 10, "bandwidth_hz": 1},
                 {"harmonic": 3, "kr": 5, "bandwidth_hz": 1},
                 {"harmonic": 5, "kr": 3, "bandwidth_hz": 1}],
                 "output_min": -1, "output_max": 1, "freeze_on_saturation": False},
                 export_prefix="exports/multi-pr")]},
        {"id": "databases", "title": "本地器件与材料库", "description": "安装包内公开材料、磁芯、MOSFET 和二极管数据。保持原始来源，不能视作生产选型背书。",
         "actions": ["database.list", "database.read"], "examples": [
             _example("database.read", "公开 LLC 器件库", name="llc_devices"),
             _example("database.list", "全部离线资料库")]},
    ]


def _toolbox(tool, values):
    from power_stage_design import toolbox as t
    v = dict(values)
    if tool == "X01":
        op = t.FETOperatingPoint(**v["operating"])
        devices = [t.FETParameters(**d) for d in v["devices"]]
        if not devices:
            raise ValueError("至少提供一个器件参数记录")
        result = t.fet_losses(op, devices[0]) if len(devices) == 1 else t.compare_fets(op, devices)
    elif tool == "X03":
        v["branches"] = [t.CapacitorBranch(**b) for b in v["branches"]]
        result = t.capacitor_current_sharing(**v)
    elif tool == "X07":
        operation = v.pop("operation", "design")
        if operation not in ("design", "evaluate"):
            raise ValueError("operation must be design or evaluate")
        result = (t.design_divider if operation == "design" else t.divider_output)(**v)
    elif tool == "X12":
        if v.get("configuration") == "lc":
            for key in ("filter_capacitance_f", "filter_esr_ohm", "filter_esl_h"):
                v[key] = None
        result = t.differential_filter(t.FilterInputs(**v))
    else:
        functions = {"X02": t.load_step_capacitance, "X04": t.acdc_bulk_capacitor, "X05": t.rcd_snubber,
            "X06": t.rc_snubber, "X08": t.analog_scaling, "X09": t.digital_scaling,
            "X10": t.convert_units, "G04": t.hold_up_capacitance}
        if tool not in functions:
            raise ValueError("未知计算器: " + str(tool))
        result = functions[tool](**v)
    return result.to_dict()


def _local_path(path):
    candidate = Path(path)
    root = Path.cwd().resolve()
    if candidate.is_absolute():
        raise ValueError("请输入 mobilefs 内的相对路径")
    resolved = (root / candidate).resolve()
    if not resolved.is_relative_to(root):
        raise ValueError("文件路径超出手机工作区")
    return resolved


def _fra_measurement(payload):
    import numpy as np
    from power_control_tools.fra.models import FRAMeasurement, FRASourceFormat
    from power_control_tools.fra.importers import load_fra_file
    if "path" in payload:
        return load_fra_file(_local_path(payload["path"]), payload.get("source_format", "generic"))
    if "text" in payload:
        # File importers stay authoritative, including Bode100 phase convention.
        suffix = ".csv" if payload.get("source_format", "generic") != "simplis" else ".txt"
        with tempfile.NamedTemporaryFile(mode="w", suffix=suffix, encoding="utf-8", dir=Path.cwd(), delete=False) as stream:
            stream.write(payload["text"])
            temporary = Path(stream.name)
        try:
            from dataclasses import replace
            import hashlib
            measurement = load_fra_file(temporary, payload.get("source_format", "generic"))
            source = "inline-sha256:" + hashlib.sha256(payload["text"].encode("utf-8")).hexdigest()
            return replace(measurement, source_path=source)
        finally:
            temporary.unlink(missing_ok=True)
    if payload.get("synthetic_example") is True:
        f = np.geomspace(10, 18000, 300)
        s = 2j * np.pi * f
        h = 2 / ((1 + s / (2 * np.pi * 300)) * (1 + s / (2 * np.pi * 5000)) * (1 + s / (2 * np.pi * 10000)))
        return FRAMeasurement(f, 20 * np.log10(np.abs(h)), np.angle(h, deg=True), FRASourceFormat.GENERIC,
                              metadata={"source": "Synthetic three-pole model; NOT measured data"})
    raw = payload.get("measurement", payload)
    return FRAMeasurement(raw["frequency_hz"], raw["magnitude_db"], raw["phase_deg"],
                          FRASourceFormat(raw.get("source_format", "generic")),
                          default_phase_offset_deg=raw.get("default_phase_offset_deg", 0))


def _fra(action, payload):
    from power_control_tools.fra.analysis import analyze_loop_response, deembed_controller, digital_frequency_response
    from power_control_tools.fra.auto_design import auto_design_controller
    from power_control_tools.fra.fitting import fit_rational_frequency_response
    measurement = _fra_measurement(payload)
    f = measurement.frequency_hz
    h = measurement.complex_response(payload.get("phase_offset_deg"))
    options = payload.get("options", {})
    if action == "fra.import":
        return {"measurement": measurement, "phase_deg": measurement.normalized_phase_deg(),
                "notice": "相位偏移沿用原导入器；请核对注入/等效对象约定。", "plots": _response_plots(f, h, "FRA") }
    if action == "fra.analyze":
        return {"measurement": measurement, "stability": analyze_loop_response(f, h, **options), "plots": _response_plots(f, h, "FRA") }
    if action == "fra.auto_design":
        return {"measurement": measurement, "design": auto_design_controller(f, h, **options),
                "notice": "候选尚未应用；输入必须是正确去嵌的等效对象。", "plots": _response_plots(f, h, "Equivalent Plant") }
    if action == "fra.fit":
        return {"measurement": measurement, "fit": fit_rational_frequency_response(f, h, **options),
                "notice": "拟合不能代替原始 FRA 数据的裕量判断。", "plots": _response_plots(f, h, "Original FRA") }
    if action == "fra.deembed":
        from power_control_tools.models import DigitalTransferFunction
        controller = DigitalTransferFunction(**payload["controller"])
        return {"measurement": measurement, "deembedded": deembed_controller(h, digital_frequency_response(controller, f), **options)}
    raise ValueError("未知 FRA 动作")


FRA_WORKFLOW_ACTIONS = {"fra.tuning_map", "fra.tuning_save", "fra.tuning_load", "fra.loop_session", "fra.loop_save", "fra.loop_load", "fra.research_export"}


def _fra_workflow_examples():
    tuning = {"synthetic_example": True,
              "controller": {"kp": 1, "ti_s": .001, "sample_period_s": .000025, "method": "tustin", "input_unit": "V", "output_unit": "duty"},
              "operating_point": {"vin_v": 12, "load_w": 15, "mode": "CCM", "label": "Synthetic example"},
              "measurement_type": "signed_loop_gain", "injection_convention": "negative_feedback_L",
              "phase_offset_deg": 0, "excluded_indices": [], "quality_flags": []}
    loop = {"synthetic_example": True, "measurement_kind": "plant", "phase_offset_deg": 0,
            "controller": {"b": [1.0125, -.9875], "a": [1, -1], "sample_rate_hz": 40000, "name": "Exact PI", "source": "Synthetic example"}}
    return [
        _example("fra.tuning_map", "PI 局部整定图（合成扫描）", scan=deepcopy(tuning), targets={"crossover_hz": 1000, "phase_margin_deg": 50, "gain_margin_db": 6}),
        _example("fra.tuning_save", "保存 PI 扫描会话", scan=deepcopy(tuning), path="projects/fra-pi.json"),
        _example("fra.tuning_load", "重开 PI 会话（先运行保存算例）", path="projects/fra-pi.json"),
        _example("fra.loop_session", "精确 H(z) + 合成等效对象", **deepcopy(loop)),
        _example("fra.loop_save", "保存精确 FRA 环路会话", **deepcopy(loop), path="projects/fra-loop.json"),
        _example("fra.loop_load", "重开精确 FRA 会话（先运行保存算例）", path="projects/fra-loop.json"),
        _example("fra.research_export", "FRA Python / MATLAB 研究导出", **deepcopy(loop), export_prefix="exports/fra-research"),
    ]


def _identity(document, payload):
    import hashlib
    text = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    identity = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if "source_identity" in payload and payload["source_identity"] != identity:
        raise ValueError("Stale FRA source_identity: inputs or measurement changed; recompute before save/export")
    return identity


def _scan_from_request(payload):
    import numpy as np
    from power_control_tools.fra.tuning_session import PIParameters, OperatingPoint, Scan
    from power_control_tools.fra.analysis import digital_frequency_response
    from power_control_tools.fra.models import FRAMeasurement, FRASourceFormat
    controller = PIParameters(**payload["controller"])
    measurement = _fra_measurement(payload)
    if payload.get("synthetic_example") is True:
        # A tuning scan is the complete loop, not the bare example plant.
        response = measurement.complex_response() * digital_frequency_response(controller.digital(), measurement.frequency_hz)
        measurement = FRAMeasurement(measurement.frequency_hz, 20*np.log10(np.abs(response)),
            np.unwrap(np.angle(response))*180/np.pi, FRASourceFormat.GENERIC,
            metadata={"source": "Synthetic plant times exact baseline PI; NOT measured data"})
    if len(measurement.frequency_hz) > 20000:
        raise ValueError("FRA scans are limited to 20000 frequency samples")
    return Scan(name=payload.get("name", "Synthetic scan" if payload.get("synthetic_example") else "Imported scan"),
        measurement=measurement, controller=controller, operating_point=OperatingPoint(**payload["operating_point"]),
        measurement_type=payload.get("measurement_type", "unknown"), injection_convention=payload.get("injection_convention", "unknown"),
        phase_offset_deg=payload.get("phase_offset_deg", measurement.default_phase_offset_deg),
        excluded_indices=payload.get("excluded_indices", []), quality_flags=payload.get("quality_flags", []))


def _tuning_session(payload, action):
    from power_control_tools.fra.tuning_session import Session, Targets
    if action == "fra.tuning_load":
        session = Session.from_json(_local_path(payload["path"]).read_text(encoding="utf-8"))
    elif "session" in payload:
        session = Session.from_json(json.dumps(payload["session"], allow_nan=False))
    else:
        raw_scans = payload.get("scans", [payload["scan"]] if "scan" in payload else [])
        if not 1 <= len(raw_scans) <= 50:
            raise ValueError("Provide 1..50 FRA scan records")
        session = Session(targets=Targets(**payload.get("targets", {})))
        for scan in raw_scans:
            session.add(_scan_from_request(scan))
        if "current_index" in payload:
            session.current_index = payload["current_index"]
        # Round-trip through the original schema rejects malformed selection/coefficient records.
        session = Session.from_json(session.to_json())
    if not session.scans or len(session.scans) > 50 or any(len(s.measurement.frequency_hz) > 20000 for s in session.scans):
        raise ValueError("Require 1..50 scans with at most 20000 points each")
    return session


def _tuning_result(session, identity):
    from power_control_tools.fra.tuning_session import metrics, suggestions
    current = session.current
    mismatch = session.mismatch()
    blocked = current.prediction_blocker()
    if mismatch and mismatch["status"] == "mismatch":
        blocked = "Repeat scan disagrees with the preceding prediction; review setup before selecting another candidate"
    predictions = [] if blocked else suggestions(current, session.targets)
    rows = [{"name": s.name, "kp": s.controller.kp, "ti_s": s.controller.ti_s,
             "kind": "synthetic" if "Synthetic" in str(s.measurement.metadata.get("source", "")) else "imported_scan",
             "metrics": metrics(s, targets=session.targets)} for s in session.group()]
    candidates = [{"controller": p.controller, "metrics": p.result, "score": p.score, "reason": p.reason,
                   "source_identity": identity, "status": "PREDICTION_ONLY_NOT_APPLIED"} for p in predictions]
    plots = _response_plots(current.measurement.frequency_hz, current.response(), "Current scan")
    if predictions:
        mask = current.usable_mask()
        plots += _response_plots(current.measurement.frequency_hz[mask], predictions[0].response[mask], "Local hypothesis")
    return {"source_identity": identity, "session": json.loads(session.to_json()), "map_points": rows,
            "candidates": candidates, "prediction_blocker": blocked, "mismatch": mismatch,
            "plots": plots, "warnings": ["Local FRD hypotheses only; unknown GM remains unknown. No parameter is applied to hardware.",
                "Sparse scan points are not an interpolated safe operating region; a fresh scan is required to test a candidate."]}


def _exact_session(payload, action):
    from power_control_tools.fra.loop_session import FRALoopSession, read_loop_session
    from power_control_tools.fra.models import FRAMeasurementKind
    from power_control_tools.models import DigitalTransferFunction
    if action == "fra.loop_load":
        return read_loop_session(_local_path(payload["path"]))
    if "session" in payload:
        return FRALoopSession.from_document(payload["session"])
    controller = DigitalTransferFunction(**payload["controller"]).normalized()
    old = DigitalTransferFunction(**payload["old_controller"]).normalized() if payload.get("old_controller") else None
    measurement_payload = dict(payload.get("measurement_source", payload))
    if action == "fra.loop_save" and "measurement_source" not in payload:
        measurement_payload.pop("path", None)  # path is the output session destination here
    measurement = _fra_measurement(measurement_payload)
    session = FRALoopSession(controller=controller, old_controller=old, measurement=measurement,
        measurement_kind=FRAMeasurementKind(payload.get("measurement_kind", "plant")),
        phase_offset_deg=payload.get("phase_offset_deg", measurement.default_phase_offset_deg), plant_source="measured",
        step_enabled=payload.get("step_enabled", False), step_max_order=payload.get("step_max_order", 3),
        step_samples=payload.get("step_samples", 1500), export_prefix=payload.get("controller_prefix", "FRA_CTRL"))
    return FRALoopSession.from_document(session.to_document())


def _exact_result(session, identity):
    import numpy as np
    from power_control_tools.fra.analysis import analyze_loop_response, deembed_controller, digital_frequency_response
    from power_control_tools.fra.models import FRAMeasurementKind
    linked = None
    fitted_plant = None
    if session.plant_source == "identified":
        from power_control_tools.fra.loop_link import link_plant_model_with_controller
        linked = link_plant_model_with_controller(session.identified_plant, session.controller,
            f_min_hz=session.identified_band_hz[0], f_max_hz=session.identified_band_hz[1],
            fit_confidence=session.identified_confidence, include_step=session.step_enabled, step_samples=session.step_samples)
        f, plant, control, loop = linked.frequency_hz, linked.plant_response, linked.controller_response, linked.loop_response
        limit, metrics = linked.analysis_limit_hz, linked.metrics
    else:
        f = session.measurement.frequency_hz
        response = session.measurement.complex_response(session.phase_offset_deg)
        limit = .49 * session.controller.sample_rate_hz
        if session.measurement_kind == FRAMeasurementKind.COMPLETE_LOOP:
            limit = min(limit, .49 * session.old_controller.sample_rate_hz)
            plant = deembed_controller(response, digital_frequency_response(session.old_controller, f)).equivalent_plant
        else:
            plant = response
        usable = f <= limit
        if np.count_nonzero(usable) < 2:
            raise ValueError("At least two FRA samples below the exact controllers' 0.49 Fs limit are required")
        f, plant = f[usable], plant[usable]
        control = digital_frequency_response(session.controller, f)
        loop = plant * control
        metrics = analyze_loop_response(f, loop)
        if session.step_enabled:
            if len(f) < 8:
                raise ValueError("Model-derived step needs at least eight usable plant samples")
            from power_control_tools.fra.fitting import fit_rational_frequency_response
            from power_control_tools.fra.loop_link import link_plant_model_with_controller
            fitted_plant = fit_rational_frequency_response(f, plant, max_poles=session.step_max_order,
                focus_hz=metrics.main_crossover_hz, fit_delay=True, fit_target="Current plant")
            linked = link_plant_model_with_controller(fitted_plant.model, session.controller,
                f_min_hz=float(f[0]), f_max_hz=float(f[-1]), points=min(max(len(f), 200), 1000),
                fit_confidence=fitted_plant.metrics.confidence, step_samples=session.step_samples)
    return {"source_identity": identity, "session": session.to_document(), "metrics": metrics,
            "frequency_hz": f, "plant_response": plant, "controller_response": control, "loop_response": loop,
            "analysis_limit_hz": limit, "linked_model": linked, "fitted_plant": fitted_plant,
            "plots": _response_plots(f, loop, "Exact FRA loop"),
            "warnings": ["Recomputed from exact session inputs. Saved margins are never trusted.",
                         "Finite-band FRA and identified-model predictions do not establish hardware validation."],
            "step_status": linked.step_status if linked else "DISABLED: step_enabled is false"}


def _export_fra_research(session, analysis, payload):
    import numpy as np
    from power_control_tools.research_export import ResearchLoop, _model, _bundle, export_research_script
    f, plant, control, loop = (analysis[k] for k in ("frequency_hz", "plant_response", "controller_response", "loop_response"))
    if np.any(np.abs(1 + loop) < 1e-12):
        raise ValueError("Research export cannot form finite closed-loop/sensitivity responses near 1+L=0")
    models = [_model("G", "FRA equivalent plant: samples only", plant, source="Exact session FRA on valid analysis band"),
              _model("C", "Exact causal discrete controller", control, domain="discrete",
                     numerator=session.controller.b, denominator=session.controller.a,
                     sample_time_s=1/session.controller.sample_rate_hz, source=session.controller.source),
              _model("L", "Open loop G*C", loop), _model("F", "Forward path G*C", loop),
              _model("H", "Unity measurement path (already included in FRA plant)", np.ones_like(loop)),
              _model("T", "Closed loop L/(1+L)", loop/(1+loop)), _model("S", "Sensitivity 1/(1+L)", 1/(1+loop))]
    bundle = _bundle("FRA exact-input research export", f, models,
        [ResearchLoop("FRA", "G", "C", "L", "T", "S", "F", "H")],
        {"source_identity": analysis["source_identity"], "session": session.to_document(),
         "native_verification": "NOT_RUN: Python/MATLAB research scripts do not verify a compiled controller"},
        ("Original FRA samples remain authoritative; no plant rational fit or hardware validation is implied.",))
    prefix = _local_path(payload.get("export_prefix", "exports/fra-research"))
    prefix.parent.mkdir(parents=True, exist_ok=True)
    paths = []
    for suffix, language in ((".py", "python"), (".m", "matlab")):
        path = export_research_script(bundle, prefix.with_suffix(suffix), language)
        paths.append(str(path.relative_to(Path.cwd())))
    path = prefix.with_suffix(".session.json")
    path.write_text(json.dumps(session.to_document(), ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    paths.append(str(path.relative_to(Path.cwd())))
    return paths


def _fra_workflow(action, payload):
    if action.startswith("fra.tuning"):
        session = _tuning_session(payload, action)
        identity = _identity(json.loads(session.to_json()), payload)
        result = _tuning_result(session, identity)
        if action == "fra.tuning_save":
            from power_control_tools.fra.tuning_session import export_scan_csv
            path = _local_path(payload["path"])
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(session.to_json(), encoding="utf-8")
            path.with_suffix(".csv").write_text(export_scan_csv(session.current), encoding="utf-8")
            result["path"] = str(path.relative_to(Path.cwd()))
        return result
    session = _exact_session(payload, action)
    identity = _identity(session.to_document(), payload)
    result = _exact_result(session, identity)
    if action == "fra.loop_save":
        from power_control_tools.fra.loop_session import write_loop_session
        path = _local_path(payload["path"])
        write_loop_session(session, path)
        result["path"] = str(path.relative_to(Path.cwd()))
    if action == "fra.research_export":
        result["exported"] = _export_fra_research(session, result, payload)
    return result


def toolbox_dispatch(action, payload):
    """Return core results; the outer bridge serializes numpy and dataclasses."""
    if action == "toolbox.defaults":
        return deepcopy(TOOL_DEFAULTS[payload["tool"]]) if "tool" in payload else deepcopy(TOOL_DEFAULTS)
    if action == "toolbox.units":
        from power_stage_design.toolbox import UNIT_CATEGORIES
        return UNIT_CATEGORIES
    if action == "toolbox.calculate":
        tool = payload["tool"]
        return _toolbox(tool, payload.get("inputs", deepcopy(TOOL_DEFAULTS.get(tool, {}))))
    if action in FRA_WORKFLOW_ACTIONS:
        return _fra_workflow(action, payload)
    if action.startswith("fra."):
        return _fra(action, payload)
    if action == "database.list":
        return {"databases": DATABASE_FILES, "evidence": "Bundled public reference records; see each record's source and conditions"}
    if action == "database.read":
        relative = DATABASE_FILES[payload["name"]]
        root = next((p for p in Path(__file__).resolve().parents if (p / "power_stage_design").is_dir()), None)
        if root is None:
            raise FileNotFoundError("Bundled repository data root not found")
        # Support both source checkout and the flattened /app mobile bundle.
        return {"name": payload["name"], "source_file": relative, "data": json.loads((root / relative).read_text(encoding="utf-8"))}
    if action == "pll.compare":
        from pfc_design.three_phase.pll import PLLConfig, PLLScenario, compare_plls
        result = compare_plls(PLLConfig(**payload.get("config", {})), PLLScenario(**payload.get("scenario", {})))
        # Full numerical data are preserved. Plot decimation changes display only.
        result["plots"] = [{"title": "PLL 频率跟踪", "x": result["time_s"][::10], "x_label": "s",
            "traces": [{"name": kind, "y": values["frequency_hz"][::10], "unit": "Hz"}
                       for kind, values in result["results"].items()]}]
        return result
    if action.startswith("three_phase."):
        from pfc_design.three_phase.workspace import config_from_dict, design_candidate, scan_operating_points
        config = config_from_dict(payload.get("config", {}))
        if action in ("three_phase.simulate", "three_phase.performance"):
            from pfc_design.three_phase.model import simulate_three_phase
            result = simulate_three_phase(config)
            if action == "three_phase.performance":
                from pfc_design.three_phase.performance import LossParameters, evaluate_two_level
                return {"simulation": result, "performance": evaluate_two_level(
                    result, LossParameters(**payload.get("losses", {})), **payload.get("resolution", {}))}
            return {"simulation": result, "plots": [
                {"title": "三相电流", "x": result.time_s[::10], "x_label": "s", "traces": [
                    {"name": phase, "y": result.signals["current_" + phase][::10], "unit": "A"} for phase in "abc"]},
                {"title": "直流母线", "x": result.time_s[::10], "x_label": "s", "traces": [
                    {"name": "Vbus", "y": result.signals["vbus_v"][::10], "unit": "V"}]}]}
        if action == "three_phase.loops":
            from pfc_design.three_phase.control import build_three_phase_loops
            return build_three_phase_loops(config)
        if action == "three_phase.candidate":
            return design_candidate(config, payload["loop"], payload["fc_hz"], payload["pm_deg"],
                                    [config_from_dict(x) for x in payload.get("retained", [])])
        if action == "three_phase.scan":
            return scan_operating_points(config, [config_from_dict(x) for x in payload.get("retained", [])])
    if action in ("dab.optimize", "dab.metrics"):
        from dab_design.core import DABConfig
        from dab_design.optimization import TPSConstraints, optimize_tps, exact_tps_metrics
        config = DABConfig(**payload.get("config", {}))
        config.validate()
        if action == "dab.metrics":
            return exact_tps_metrics(config, payload["vb_v"], payload["phases"])
        return optimize_tps(config, payload["vb_v"], payload["target_w"], TPSConstraints(**payload.get("limits", {})),
                            grid_points=payload.get("grid_points", 9), initial_seeds=payload.get("initial_seeds"))
    if action == "control.quasi_pr":
        import numpy as np
        from power_control_tools.quasi_pr import (QuasiPRConfig, ResonantBranch, branch_coefficients,
            bode_frequencies, frequency_response, validate_float32, QuasiPRRuntime)
        from power_control_tools.quasi_pr_codegen import coefficient_json, render_quasi_pr_c99
        values = dict(payload.get("config", {}))
        if "branches" in values:
            values["branches"] = tuple(ResonantBranch(**b) for b in values["branches"])
        config = QuasiPRConfig(**values)
        config.validate()
        validate_float32(config)
        f = np.asarray(payload["frequency_hz"], dtype=float) if "frequency_hz" in payload else bode_frequencies(config)
        response, branches = frequency_response(config, f, quantized=True)
        result = {"config": config, "coefficients": json.loads(coefficient_json(config)),
                  "frequency_hz": f, "frequency_response": response, "branch_responses": branches,
                  "plots": _response_plots(f, response, "Parallel quasi-PR float32"),
                  "native_verification": "NOT_RUN: generated C99 is not host/MCU-compiled in the mobile runtime",
                  "assumptions": ["Unsaturated small-signal Bode; nonlinear clipping/freeze requires closed-loop validation",
                                  "Parallel branch implementation; common Kp is added once"]}
        if "error_samples" in payload:
            inputs = np.asarray(payload["error_samples"], dtype=float)
            if inputs.ndim != 1 or inputs.size > 100000 or not np.isfinite(inputs).all():
                raise ValueError("error_samples must be a finite 1-D array with at most 100000 samples")
            runtime = QuasiPRRuntime(config, float32=True)
            output = np.asarray([runtime.step(v) for v in inputs])
            result["sampled_output"] = output
        if "export_prefix" in payload:
            prefix = _local_path(payload["export_prefix"])
            prefix.parent.mkdir(parents=True, exist_ok=True)
            header = render_quasi_pr_c99(config)
            prefix.with_suffix(".h").write_text("/* Mobile generation: host/MCU C compilation NOT_RUN. */\n" + header, encoding="utf-8")
            prefix.with_suffix(".json").write_text(coefficient_json(config), encoding="utf-8")
            result["exported"] = [str(prefix.with_suffix(ext).relative_to(Path.cwd())) for ext in (".h", ".json")]
        return result
    if action.startswith("magnetics."):
        if action == "magnetics.impedance_fit":
            import numpy as np
            from llc_design.magnetics.impedance_fit import ChokeModel, fit_choke_impedance, load_impedance_csv
            if payload.get("synthetic_example") is True:
                frequency = np.geomspace(100, 2e6, 100)
                impedance = ChokeModel(.12, 100e-6, 5000, 100e-12).impedance(frequency)
            elif "path" in payload:
                frequency, impedance = load_impedance_csv(_local_path(payload["path"]))
            else:
                frequency = np.asarray(payload["frequency_hz"])
                impedance = np.asarray(payload["impedance_real_ohm"]) + 1j * np.asarray(payload["impedance_imag_ohm"])
            return {"fit": fit_choke_impedance(frequency, impedance),
                    "source": "Synthetic example; NOT measured" if payload.get("synthetic_example") else "User-supplied impedance data",
                    "frequency_hz": frequency, "impedance_ohm": impedance}
        if action == "magnetics.core_loss":
            from llc_design.magnetics.material import MaterialDatabase
            material = MaterialDatabase().get(payload["material_key"])
            frequency, flux = payload["frequency_hz"], payload["b_peak_t"]
            return {"material": material,
                    "loss_density_w_m3": material.steinmetz_density_w_m3(frequency, flux, payload.get("temperature_c", 100)),
                    "warnings": material.range_warnings(frequency, flux),
                    "notice": "Sinusoidal Steinmetz estimate; bundled coefficients are reference fits, not measured device loss"}
        if action == "magnetics.area_product":
            from llc_design.magnetics.area_product import area_product_sizing
            return area_product_sizing(**payload["inputs"])
        if action == "magnetics.skin_depth":
            from llc_design.magnetics.litz import skin_depth_m
            return {"skin_depth_m": skin_depth_m(payload["frequency_hz"], payload.get("temperature_c", 20))}
        if action == "magnetics.litz":
            from llc_design.magnetics.litz import select_litz_wire
            return select_litz_wire(**payload["inputs"])
        from dataclasses import fields
        from enum import Enum
        from llc_design.core.spec import LLCDesignSpec
        raw_spec = dict(payload.get("spec", {}))
        default_spec = LLCDesignSpec()
        for field in fields(default_spec):
            value = getattr(default_spec, field.name)
            if isinstance(value, Enum) and field.name in raw_spec:
                raw_spec[field.name] = type(value)(raw_spec[field.name])
        spec = LLCDesignSpec(**raw_spec)
        spec.validate()
        if action == "magnetics.recommend_core":
            from llc_design.magnetics.area_product import recommend_core_by_area_product
            return recommend_core_by_area_product(spec, **payload.get("options", {}))
        if action == "magnetics.transformer":
            from llc_design.magnetics.transformer_designer import FerriteCoreInput, TransformerSynthesisSettings, synthesize_transformer
            return synthesize_transformer(spec, FerriteCoreInput(**payload.get("core", {})),
                                          TransformerSynthesisSettings(**payload.get("settings", {})))
    raise ValueError("Unknown toolbox action: " + action)
