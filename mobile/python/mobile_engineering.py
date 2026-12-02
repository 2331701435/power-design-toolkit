"""Offline structured adapters for the existing engineering kernels.

This module launches no server, shell, compiler, or native simulator. It returns
kernel dataclasses/arrays unchanged; mobile_bridge owns JSON serialization.
Requests use SI units. ``__type__`` selects only a declared dataclass union
member, never an import path. File operations are confined to the bridge's
trusted ``_path_root`` (normally /mobilefs).
"""
from __future__ import annotations

from dataclasses import MISSING, fields, is_dataclass, replace
from enum import Enum
import math
from pathlib import Path
import types
from typing import Any, Union, get_args, get_origin, get_type_hints

MAX_SAMPLES = 100_000



def _convert(hint, value, previous=MISSING):
    import numpy as np
    from numpy.typing import NDArray
    origin, args = get_origin(hint), get_args(hint)
    if origin in (Union, types.UnionType):
        if value is None and type(None) in args:
            return None
        candidates = [a for a in args if a is not type(None)]
        tag = value.get("__type__") if isinstance(value, dict) else None
        if tag:
            candidates = [a for a in candidates if getattr(a, "__name__", None) == tag]
        elif previous is not MISSING and previous is not None:
            candidates.sort(key=lambda a: a is not type(previous))
        for candidate in candidates:
            try:
                return _convert(candidate, value, previous)
            except (TypeError, ValueError):
                continue
        raise ValueError(f"Value does not match declared type {hint}")
    if isinstance(hint, type) and issubclass(hint, Enum):
        return hint(value)
    if is_dataclass(hint):
        return _construct(hint, value, previous if isinstance(previous, hint) else None)
    if origin is tuple:
        if not isinstance(value, (tuple, list)):
            raise ValueError("Expected an array")
        if args[-1:] == (Ellipsis,):
            return tuple(_convert(args[0], x) for x in value)
        if args and len(value) != len(args):
            raise ValueError("Wrong tuple length")
        return tuple(_convert(a, x) for a, x in zip(args, value)) if args else tuple(value)
    if origin is list:
        return [_convert(args[0], x) for x in value]
    if origin is np.ndarray or origin is NDArray or hint is np.ndarray or isinstance(previous, np.ndarray):
        result = np.asarray(value, dtype=float)
        if not np.all(np.isfinite(result)):
            raise ValueError("Array values must be finite")
        return result
    if hint is float:
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("Expected a finite number")
        return float(value)
    if hint in (int, bool, str):
        if type(value) is not hint:
            raise ValueError(f"Expected {hint.__name__}")
        return value
    if value is None:
        return None
    if hint is Any:
        return value
    raise ValueError(f"Unsupported structured field type: {hint}")


def _construct(cls, values, base=None):
    if not isinstance(values, dict):
        raise ValueError(f"{cls.__name__} must be an object")
    values = dict(values)
    if values.pop("__type__", cls.__name__) != cls.__name__:
        raise ValueError(f"Expected {cls.__name__}")
    model_fields = {f.name: f for f in fields(cls)}
    unknown = set(values) - model_fields.keys()
    if unknown:
        raise ValueError(f"Unknown {cls.__name__} fields: {sorted(unknown)}")
    hints = get_type_hints(cls)
    kwargs = {}
    for name, field in model_fields.items():
        previous = getattr(base, name) if base is not None else field.default
        if previous is MISSING and field.default_factory is not MISSING:
            previous = field.default_factory()
        if name in values:
            kwargs[name] = _convert(hints[name], values[name], previous)
        elif previous is not MISSING:
            kwargs[name] = previous
    return cls(**kwargs)


def _finite_array(values, name="samples"):
    import numpy as np
    result = np.asarray(values, dtype=float)
    if result.ndim != 1 or not 1 <= result.size <= MAX_SAMPLES or not np.all(np.isfinite(result)):
        raise ValueError(f"{name} must be a finite 1D array of 1..{MAX_SAMPLES} values")
    return result


def _path(payload, default, base_path=None):
    root = Path(base_path if base_path is not None else payload.get("_path_root", "/mobilefs")).resolve()
    name = Path(payload.get("filename", default))
    if name.is_absolute() or ".." in name.parts:
        raise ValueError("Session filename must stay within the mobile workspace")
    destination = (root / name).resolve()
    if not destination.is_relative_to(root) or destination == root:
        raise ValueError("Session path escapes the mobile workspace")
    destination.parent.mkdir(parents=True, exist_ok=True)
    return destination


def _lab_config(kind, payload):
    if kind == "vienna":
        from pfc_design.vienna.config import illustrative_vienna_config
        from pfc_design.vienna.workspace import validate_config
        base = illustrative_vienna_config()
    else:
        from pfc_design.control.config import illustrative_ttpl_config
        base = illustrative_ttpl_config()
        validate_config = lambda cfg: cfg.validate()
    config = _construct(type(base), payload.get("config", {}), base)
    validate_config(config)
    if config.frequency_points > 20_000 or config.switching_samples_per_cycle > 20_000:
        raise ValueError("Requested frequency/switching grid exceeds mobile limits")
    steps = config.waveform_line_cycles / config.power_stage.line_frequency_hz * config.waveform_integration_rate_hz
    if steps > 2_000_000:
        raise ValueError("Waveform request exceeds 2,000,000 integration steps")
    return config


def _lab_analysis(kind, config):
    if kind == "vienna":
        from pfc_design.vienna.analysis import build_vienna_control_lab_analysis
        return build_vienna_control_lab_analysis(config)
    from pfc_design.control.analysis import build_pfc_control_lab_analysis
    return build_pfc_control_lab_analysis(config)


def _lab(kind, operation, payload, base_path):
    config = _lab_config(kind, payload)
    if operation == "analysis":
        return _lab_analysis(kind, config)
    if operation == "waveforms":
        angle = payload.get("line_angle_deg", 30.0)
        if kind == "vienna":
            from pfc_design.vienna.waveforms import simulate_vienna_line_cycle, build_vienna_switching_waveforms
            line = simulate_vienna_line_cycle(config)
            switching = build_vienna_switching_waveforms(config, line, line_angle_deg=angle)
        else:
            from pfc_design.control.waveforms import simulate_pfc_line_cycle, build_pfc_switching_waveforms
            line = simulate_pfc_line_cycle(config)
            switching = build_pfc_switching_waveforms(config, line_cycle=line, line_angle_deg=angle)
        return {"line_cycle": line, "switching": switching,
                "scope": "Existing averaged line-cycle model and local switching reconstruction; no native SPICE or measured evidence"}
    if kind == "ttpl" and operation == "tune_current":
        from pfc_design.control.autotune import tune_pfc_current_loop
        allowed = {"desired_phase_margin_deg", "minimum_phase_margin_deg", "minimum_gain_margin_db", "maximum_crossover_hz"}
        options = payload.get("targets", {})
        if set(options) - allowed:
            raise ValueError("Unknown TTPL tuning target")
        return tune_pfc_current_loop(config, **options)
    if kind == "vienna" and operation == "exact_controller":
        from pfc_design.vienna.workspace import import_exact_2p2z
        changed = import_exact_2p2z(config, payload.get("loop", "current"),
                                   payload["numerator"], payload["denominator"], payload["sample_time_s"])
        return {"config": changed, "analysis": _lab_analysis(kind, changed)}
    if operation == "session":
        mode = payload.get("mode", "roundtrip")
        if mode not in ("roundtrip", "load", "replay"):
            raise ValueError("Session mode must be roundtrip, load, or replay")
        if kind == "vienna":
            from pfc_design.vienna.workspace import write_session, read_session, decode_config, validate_config
            if mode == "replay":
                restored = validate_config(decode_config(payload["encoded_config"]))
                return {"config": restored, "analysis": _lab_analysis(kind, restored)}
            path = _path(payload, "engineering/vienna-session.json", base_path)
            if mode == "roundtrip":
                write_session(path, config, payload.get("workspace", {}))
            restored, workspace = read_session(path)
            return {"filename": str(path), "config": restored, "workspace": workspace,
                    "analysis": _lab_analysis(kind, restored), "recomputed": True}
        from llc_design.control.design_session import make_session, write_session, read_session, replay_ttpl, validate_session
        if mode == "replay":
            document = validate_session(payload["document"])
        else:
            path = _path(payload, "engineering/ttpl-session.json", base_path)
            if mode == "roundtrip":
                write_session(make_session("ttpl", config), path)
            document = read_session(path)
        if document["workspace"] != "ttpl":
            raise ValueError("Expected a TTPL session")
        return {"document": document, "analysis": replay_ttpl(document["inputs"]), "recomputed": True}
    raise ValueError(f"Unsupported engineering action: {kind}.{operation}")


def _dab(operation, payload):
    from dab_design.core import DABConfig
    from dab_design.control import DABVoltageControlConfig, build_dab_voltage_loop, simulate_dab_voltage_loop
    from dab_design.workspace import controller_from_payload, scan_workpoints, synthesize_candidate
    stage = _construct(DABConfig, payload.get("stage", {}))
    control = _construct(DABVoltageControlConfig, payload.get("control", {}))
    controller = controller_from_payload(payload.get("controller"))
    voltage, power = payload.get("voltage_v", 400.0), payload.get("power_w", 3000.0)
    if operation == "voltage_loop":
        loop, model = build_dab_voltage_loop(stage, voltage, power, control, controller)
        return {"loop": loop, "summary": loop.summary(), "model": model}
    if operation == "voltage_simulate":
        return simulate_dab_voltage_loop(stage, voltage, power, control, controller)
    if operation == "voltage_scan":
        points = payload.get("points", [{"voltage_v": 400.0, "power_w": 3000.0}])
        if not isinstance(points, list) or not 1 <= len(points) <= 200:
            raise ValueError("DAB scan requires 1..200 workpoints")
        return scan_workpoints(stage, control, controller, points)
    if operation == "voltage_candidate":
        return synthesize_candidate(stage, control, voltage, power,
                                    payload.get("crossover_hz", 50.0), payload.get("phase_margin_deg", 60.0),
                                    source="mobile explicit design request", min_gm_db=payload.get("minimum_gain_margin_db", 6.0))
    raise ValueError(f"Unsupported DAB engineering action: {operation}")


def _llc_analysis(payload):
    import numpy as np
    from llc_design.core.spec import LLCDesignSpec
    from llc_design.control.analysis import build_small_signal_analysis
    from llc_design.control.linearize import ControlInputKind
    from llc_design.control.digital_loop import (PIControllerConfig, PIFControllerConfig, TwoP2ZControllerConfig,
        DigitalTransferFunction, AnalogSenseConfig, ADCSamplingConfig, CommandTimingConfig,
        FrequencyModulatorLUT, build_digital_loop_analysis)
    spec = _construct(LLCDesignSpec, payload.get("spec", {}))
    small_options = dict(payload.get("small_signal", {}))
    allowed = {"vbus_v", "load_fraction", "sample_time_s", "control_input_kind", "timer_clock_hz",
               "input_delay_samples", "series_resistance_ohm", "trim_frequency_to_output"}
    if set(small_options) - allowed:
        raise ValueError("Unknown small-signal parameter")
    if "control_input_kind" in small_options:
        small_options["control_input_kind"] = ControlInputKind(small_options["control_input_kind"])
    small = build_small_signal_analysis(spec, **small_options)
    controllers = {c.__name__: c for c in (PIControllerConfig, PIFControllerConfig, TwoP2ZControllerConfig)}
    options = {}
    if "controller_transfer" in payload:
        options["controller_transfer_function"] = _construct(DigitalTransferFunction, payload["controller_transfer"])
    else:
        data = payload.get("controller", {})
        kind = data.get("__type__", "PIControllerConfig")
        if kind not in controllers:
            raise ValueError("Unsupported LLC controller type")
        options["controller_config"] = _construct(controllers[kind], data)
    for key, cls in (("analog_sense", AnalogSenseConfig), ("adc_sampling", ADCSamplingConfig),
                     ("command_timing", CommandTimingConfig), ("fm_lut", FrequencyModulatorLUT)):
        if key in payload:
            options[key] = _construct(cls, payload[key])
    if "command_pu" in payload:
        options["command_pu"] = payload["command_pu"]
    grid = payload.get("frequency_grid", {"start_hz": 1.0, "stop_hz": 10000.0, "points": 120})
    if set(grid) != {"start_hz", "stop_hz", "points"} or type(grid["points"]) is not int or not 2 <= grid["points"] <= 20_000:
        raise ValueError("Frequency grid requires start_hz, stop_hz and 2..20000 integer points")
    if not 0 < grid["start_hz"] < grid["stop_hz"] or not math.isfinite(grid["stop_hz"]):
        raise ValueError("Frequency grid must be positive, finite and increasing")
    options["frequencies_hz"] = np.geomspace(grid["start_hz"], grid["stop_hz"], grid["points"])
    return build_digital_loop_analysis(small, **options)


def _llc(operation, payload, base_path):
    if operation == "analysis":
        return _llc_analysis(payload)
    if operation != "session":
        raise ValueError(f"Unsupported LLC engineering action: {operation}")
    from llc_design.control.design_session import (make_session, llc_inputs, write_session,
        read_session, replay_llc, validate_session)
    mode = payload.get("mode", "roundtrip")
    if mode == "replay":
        document = validate_session(payload["document"])
    elif mode in ("roundtrip", "load"):
        path = _path(payload, "engineering/llc-session.json", base_path)
        if mode == "roundtrip":
            write_session(make_session("llc", llc_inputs(_llc_analysis(payload))), path)
        document = read_session(path)
    else:
        raise ValueError("Session mode must be roundtrip, load, or replay")
    if document["workspace"] != "llc":
        raise ValueError("Expected an LLC session")
    return {"document": document, "analysis": replay_llc(document["inputs"]), "recomputed": True}


def _runtime(operation, payload):
    from power_sim.digital_control import (SamplerConfig, SamplerRuntime, ControllerLimitConfig,
        DigitalTransferRuntime, LLCFMConfig, LLCFMRuntime, LLCFMLUTConfig, LLCFMLUTRuntime)
    from power_control_tools.models import DigitalTransferFunction
    values = _finite_array(payload.get("values", [0.0, 0.1, 0.2, -0.1, 0.0]))
    if operation == "sampler":
        config = _construct(SamplerConfig, payload.get("config", {"sample_rate_hz": 50000.0}))
        if config.adc_bits is not None and not 1 <= config.adc_bits <= 32:
            raise ValueError("ADC resolution must be 1..32 bits")
        if not 0 <= config.delay_samples <= MAX_SAMPLES:
            raise ValueError("Sampler delay exceeds mobile sample limit")
        runtime = SamplerRuntime(config)
        runtime.reset(payload.get("initial_value", 0.0))
        return {"config": config, "input": values, "output": [runtime.sample(v) for v in values]}
    if operation == "transfer":
        transfer = _construct(DigitalTransferFunction, payload.get("transfer", {
            "b": [0.1, 0.05], "a": [1.0, -0.8], "sample_rate_hz": 50000.0}))
        for name in ("b", "a"):
            coeff = _finite_array(getattr(transfer, name), name)
            if len(coeff) > 129:
                raise ValueError("Controller order exceeds 128")
        if not math.isfinite(transfer.sample_rate_hz) or transfer.sample_rate_hz <= 0:
            raise ValueError("Controller sample rate must be finite and positive")
        limits = _construct(ControllerLimitConfig, payload.get("limits", {"minimum": -1.0, "maximum": 1.0}))
        runtime = DigitalTransferRuntime(transfer, limits)
        return {"transfer": transfer, "limits": limits, "steps": [runtime.step(v) for v in values]}
    if operation in ("fm", "fm_lut"):
        if operation == "fm":
            config = _construct(LLCFMConfig, payload.get("config", {}))
            runtime = LLCFMRuntime(config)
        else:
            config = _construct(LLCFMLUTConfig, payload.get("config", {
                "pcmd": [0, .5, 1], "values": [240, 600, 857], "command_bias_pu": .5}))
            runtime = LLCFMLUTRuntime(config)
        return {"config": config, "steps": [runtime.map(v) for v in values]}
    if operation == "closed_loop":
        from power_sim.closed_loop import (FirstOrderLLCPlant, ClosedLoopScenario,
            ClosedLoopTiming, StepProfile, run_closed_loop)
        plant_options = payload.get("plant", {})
        allowed = {"nominal_output_v", "nominal_frequency_hz", "frequency_gain_v_per_hz", "time_constant_s",
                   "nominal_bus_v", "line_gain_v_per_v", "load_droop_v_per_pu"}
        if set(plant_options) - allowed or any(type(v) not in (int, float) or not math.isfinite(v) for v in plant_options.values()):
            raise ValueError("Invalid surrogate plant parameters")
        if plant_options.get("time_constant_s", .0008) <= 0:
            raise ValueError("Surrogate time constant must be positive")
        plant = FirstOrderLLCPlant(**plant_options)
        controller = _construct(DigitalTransferFunction, payload.get("controller", {
            "b": [.01, -.009], "a": [1, -1], "sample_rate_hz": 50000.0}))
        sampler = _construct(SamplerConfig, payload.get("sampler", {"sample_rate_hz": 50000.0}))
        timing = _construct(ClosedLoopTiming, payload.get("timing", {"duration_s": .01}))
        if timing.duration_s * sampler.sample_rate_hz > MAX_SAMPLES:
            raise ValueError("Closed-loop request exceeds mobile sample limit")
        result = run_closed_loop(plant, controller=controller,
            controller_limits=_construct(ControllerLimitConfig, payload.get("limits", {"minimum": -1.0, "maximum": 1.0})),
            sampler=sampler, modulator=_construct(LLCFMConfig, payload.get("modulator", {})), timing=timing,
            scenario=_construct(ClosedLoopScenario, payload.get("scenario", {
                "reference_v": {"initial": 53.0, "step_time_s": .004, "final": 54.0}})))
        return {"scope": "FirstOrderLLCPlant scheduler surrogate only; not an LLC switching model, SPICE result, or measured waveform", "result": result}
    raise ValueError(f"Unsupported digital runtime action: {operation}")




_GUIDED_SCHEMA = "power-design-toolkit/mobile-guided-v1"


def _editable(value):
    """Portable model inputs, used for saved definitions and explicit Apply."""
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value):
        return {"__type__": type(value).__name__, **{f.name: _editable(getattr(value, f.name)) for f in fields(value)}}
    if isinstance(value, dict):
        return {k: _editable(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_editable(v) for v in value]
    if hasattr(value, "tolist"):
        return value.tolist()
    return value


def _guided_ttpl_config(definition, expert):
    # Same model-field mapping as the desktop system_modeling adapter, without Qt.
    from pfc_design.control.config import ADCTimingConfig, DigitalFilterConfig, PFCFirmwareAlgorithmConfig
    base = _lab_config("ttpl", expert)
    stage = definition.ttpl_stage
    stage_config = replace(base.power_stage, vin_rms_v=stage.vin_nom_rms_v,
        line_frequency_hz=stage.line_frequency_hz, bus_voltage_v=stage.bus_voltage_v,
        output_power_w=stage.output_power_w, switching_frequency_hz=stage.switching_frequency_hz,
        boost_inductance_h=stage.boost_inductance_h, equivalent_series_resistance_ohm=stage.inductor_dcr_ohm,
        bus_capacitance_f=stage.bus_capacitance_f, bus_cap_esr_ohm=stage.bus_cap_esr_ohm, efficiency=stage.efficiency,
        duty_min=definition.modulator.duty_min, duty_max=definition.modulator.duty_max,
        minimum_effective_pulse_s=definition.modulator.minimum_pulse_s, deadtime_s=definition.modulator.deadtime_s)
    sensors = {sensor.name: sensor for sensor in definition.sensors}
    current, vac, vbus = (sensors[key] for key in ("PFC inductor current", "AC input voltage", "PFC bus voltage"))
    def sense(default, sensor):
        adc = definition.adc
        timing = ADCTimingConfig(sample_rate_hz=sensor.sample_rate_hz, adc_clock_hz=adc.clock_hz,
            acquisition_time_s=adc.acquisition_time_s, conversion_cycles=adc.conversion_cycles,
            soc_count=adc.soc_count, soc_spacing_s=adc.soc_spacing_s,
            recursive_previous_weight=adc.recursive_previous_weight, computation_delay_s=0., pwm_update_delay_s=0.,
            include_zero_order_hold=default.timing.include_zero_order_hold,
            digital_filter=DigitalFilterConfig(sensor.digital_filter_alpha))
        return replace(default, front_end_gain_v_per_unit=sensor.front_end_gain_v_per_unit,
            amplifier_gain=sensor.amplifier_gain, amplifier_bandwidth_hz=sensor.amplifier_bandwidth_hz,
            source_resistance_ohm=sensor.source_resistance_ohm, shunt_capacitance_f=sensor.source_capacitance_f,
            output_resistance_ohm=sensor.adc_series_resistance_ohm, adc_capacitance_f=sensor.adc_shunt_capacitance_f,
            adc_vref_v=adc.vref_v, adc_bits=adc.bits, timing=timing)
    firmware = replace(base.firmware, current_loop_rate_hz=current.sample_rate_hz,
        amc_rate_hz=min(base.firmware.amc_rate_hz, current.sample_rate_hz), voltage_loop_rate_hz=vbus.sample_rate_hz,
        current_computation_delay_s=definition.timing.computation_delay_s,
        current_pwm_update_delay_s=definition.timing.pwm_update_delay_s,
        voltage_computation_delay_s=definition.timing.computation_delay_s,
        include_command_zero_order_hold=definition.timing.include_zero_order_hold)
    config = replace(base, power_stage=stage_config, firmware=firmware,
        current_controller=replace(base.current_controller, sample_time_s=1/current.sample_rate_hz),
        voltage_controller=replace(base.voltage_controller, sample_time_s=1/vbus.sample_rate_hz),
        current_sense=sense(base.current_sense, current), vac_sense=sense(base.vac_sense, vac),
        vbus_sense=sense(base.vbus_sense, vbus))
    config.validate()
    return config


def _guided_llc_request(definition, expert):
    from llc_design.core.spec import LLCDesignSpec
    from llc_design.control.digital_loop import (AnalogSenseConfig, ADCSamplingConfig, CommandTimingConfig,
        FrequencyModulatorLUT, PWMCountMode, PIControllerConfig)
    base = _construct(LLCDesignSpec, expert.get("spec", {}))
    stage, sensor, adc = definition.llc_stage, definition.sensors[0], definition.adc
    spec = base.clone(vbus_min_normal_v=stage.vbus_min_v, vbus_nom_v=stage.vbus_nom_v,
        vbus_max_v=stage.vbus_max_v, vbus_hold_end_v=min(base.vbus_hold_end_v, stage.vbus_min_v),
        vout_v=stage.vout_v, pout_w=stage.pout_w, resonant_frequency_hz=stage.resonant_frequency_hz,
        minimum_frequency_hz=stage.minimum_frequency_hz, maximum_frequency_hz=stage.maximum_frequency_hz,
        ln_ratio=stage.ln_ratio, q_full_load=stage.q_full_load, primary_turns=stage.primary_turns,
        secondary_turns=stage.secondary_turns, primary_deadtime_s=definition.modulator.deadtime_s)
    if sensor.digital_filter_alpha != 1.:
        raise ValueError("LLC guided alpha filter is not modeled; use ADC recursive_previous_weight explicitly")
    gain = sensor.front_end_gain_v_per_unit
    if not 0 < gain < 1:
        raise ValueError("LLC voltage-divider gain must lie strictly between 0 and 1")
    upper, lower = sensor.divider_upper_ohm, sensor.divider_lower_ohm
    if upper > 0 and lower > 0:
        if not math.isclose(lower/(upper+lower), gain, rel_tol=1e-9):
            raise ValueError("LLC explicit divider and front-end gain disagree")
        capacitance = sensor.source_capacitance_f
    elif upper != 0 or lower != 0:
        raise ValueError("Provide both LLC divider resistances")
    elif sensor.source_resistance_ohm > 0:
        upper = sensor.source_resistance_ohm/gain
        lower = sensor.source_resistance_ohm/(1-gain)
        capacitance = sensor.source_capacitance_f
    else:
        # Only a gain is specified; the ideal source has no RC pole. The chosen
        # normalized divider resistance does not add physical parasitic evidence.
        upper, lower, capacitance = (1-gain)/gain, 1., 0.
    analog = AnalogSenseConfig(rup_ohm=upper, rlow_ohm=lower, divider_capacitance_f=capacitance,
        opamp_gain=sensor.amplifier_gain, opamp_bandwidth_hz=sensor.amplifier_bandwidth_hz,
        adc_series_resistance_ohm=sensor.adc_series_resistance_ohm,
        adc_shunt_capacitance_f=sensor.adc_shunt_capacitance_f)
    sampling = ADCSamplingConfig(control_sample_time_s=1/sensor.sample_rate_hz, adc_clock_hz=adc.clock_hz,
        acquisition_time_s=adc.acquisition_time_s, conversion_cycles=adc.conversion_cycles,
        soc_count=adc.soc_count, recursive_previous_weight=adc.recursive_previous_weight,
        soc_sample_offsets_s=tuple(.5*adc.acquisition_time_s+i*adc.soc_spacing_s for i in range(adc.soc_count)))
    timing = CommandTimingConfig(definition.timing.computation_delay_s, definition.timing.pwm_update_delay_s,
                                definition.timing.include_zero_order_hold)
    lut = _construct(FrequencyModulatorLUT, expert["fm_lut"]) if "fm_lut" in expert else FrequencyModulatorLUT.firmware_default()
    lut = replace(lut, timer_clock_hz=definition.modulator.timer_clock_hz,
                  count_mode=PWMCountMode(definition.modulator.count_mode))
    request = {**expert, "spec": _editable(spec), "analog_sense": _editable(analog),
        "adc_sampling": _editable(sampling), "command_timing": _editable(timing), "fm_lut": _editable(lut),
        "small_signal": {**expert.get("small_signal", {}), "sample_time_s": 1/sensor.sample_rate_hz}}
    if "controller_transfer" in request:
        transfer = dict(request["controller_transfer"])
        if not math.isclose(transfer["sample_time_s"], 1/sensor.sample_rate_hz, rel_tol=1e-12):
            raise ValueError("Exact LLC controller sample time must match the guided sensor rate")
    else:
        request["controller"] = {**request.get("controller", _editable(PIControllerConfig())),
                                 "sample_time_s": 1/sensor.sample_rate_hz}
    return request


def _guided_source(payload):
    from power_control_tools.system_definition import ControlSystemDefinition, PlantSource, SystemTopology
    from llc_design.control.candidate_evidence import exact_signature
    from llc_design.control.design_session import llc_inputs
    definition = _construct(ControlSystemDefinition, payload["definition"])
    definition.validate()
    if definition.schema_version != "1.0" or definition.adc.soc_count > 256:
        raise ValueError("Unsupported guided schema or excessive ADC SOC count")
    if definition.plant_source is not PlantSource.ANALYTICAL:
        raise ValueError("Guided expert analysis currently requires analytical plant_source; imported FRA uses the FRA workspace")
    expert = payload.get("expert", {})
    if not isinstance(expert, dict):
        raise ValueError("Expert input must be an object")
    kind = "llc" if definition.topology is SystemTopology.LLC else "ttpl"
    if kind == "llc":
        result = _llc_analysis(_guided_llc_request(definition, expert))
        inputs = llc_inputs(result)
    else:
        config = _guided_ttpl_config(definition, expert)
        result = _lab_analysis("ttpl", config)
        inputs = config
    # Input identity, not numerical-output bits: portable across CPython/WASM.
    identity = exact_signature(_GUIDED_SCHEMA, definition, expert)
    return kind, definition, result, inputs, identity


def _guided_target(payload, definition, kind):
    from llc_design.control.solution_map import SolutionMapConstraints
    intent = definition.controller
    base = {"loop": "voltage" if kind == "llc" else "current",
            "crossover_hz": intent.target_crossover_hz or (1000. if kind == "llc" else 1000.),
            "phase_margin_deg": intent.target_phase_margin_deg or 60.,
            "constraints": {"minimum_gain_margin_db": intent.minimum_gain_margin_db if intent.minimum_gain_margin_db is not None else 6.,
                "maximum_sensitivity": intent.maximum_sensitivity if intent.maximum_sensitivity is not None else 2.,
                "maximum_switching_loop_gain_db": intent.maximum_switching_loop_gain_db}}
    target = {**base, **payload.get("target", {})}
    if set(target) != set(base) or target["loop"] not in (("voltage",) if kind == "llc" else ("current", "voltage")):
        raise ValueError("Invalid guided candidate target/loop")
    constraints = _construct(SolutionMapConstraints, target["constraints"])
    constraints.validate()
    target["constraints"] = {f.name: getattr(constraints, f.name) for f in fields(constraints)}
    return target, constraints


def _guided_candidate(kind, analysis, definition, payload, identity):
    import numpy as np
    from llc_design.control.smart_control import FixedLoopCorner, evaluate_common_solution_point
    from llc_design.control.candidate_evidence import exact_signature
    target, constraints = _guided_target(payload, definition, kind)
    loop = target["loop"]
    if kind == "llc":
        f, response = analysis.frequencies_hz, analysis.nominal_open_loop
        ctrl_response = analysis.responses["controller"]
        sample_rate, switching = 1/analysis.controller.sample_time_s, analysis.small_signal.operating_point.switching_frequency_hz
    else:
        model = getattr(analysis, loop+"_loop")
        f, response = model.frequencies_hz, model.responses["open_"+loop]
        ctrl_response = model.responses["controller_ci" if loop == "current" else "controller_cv"]
        sample_rate, switching = 1/model.controller.sample_time_s, analysis.config.power_stage.switching_frequency_hz
    if np.any(np.abs(ctrl_response) < 1e-30):
        raise ValueError("Cannot remove a zero baseline controller from a candidate source")
    corner = FixedLoopCorner("nominal", f, response/ctrl_response, sample_rate, switching,
                             "Fresh guided expert model; nominal point only")
    point = evaluate_common_solution_point([corner], target_crossover_hz=target["crossover_hz"],
        target_phase_margin_deg=target["phase_margin_deg"], constraints=constraints)
    token = {"schema": _GUIDED_SCHEMA+"/candidate", "source_identity": identity, "target": target,
             "candidate_id": exact_signature(identity, target)}
    return point, corner, constraints, token


def _guided(operation, payload, base_path):
    from llc_design.control.design_session import (make_session, llc_inputs, strict_json_loads,
        encode_model)
    from llc_design.control.candidate_evidence import (exact_signature, build_candidate_evidence,
        llc_model_signature, ttpl_model_signature)
    from llc_design.control.digital_loop import PIControllerConfig, build_digital_loop_analysis
    if operation == "session":
        import json
        import tempfile
        mode = payload.get("mode", "roundtrip")
        if mode not in ("roundtrip", "load"):
            raise ValueError("Guided session mode must be roundtrip or load")
        path = _path(payload, "engineering/guided-session.json", base_path)
        if mode == "roundtrip":
            _, definition, _, _, identity = _guided_source(payload)
            document = {"schema": _GUIDED_SCHEMA, "definition": _editable(definition),
                        "expert": payload.get("expert", {}), "source_identity": identity}
            text = json.dumps(document, ensure_ascii=False, allow_nan=False)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
                stream.write(text)
                temporary = Path(stream.name)
            temporary.replace(path)
        if path.stat().st_size > 8*1024*1024:
            raise ValueError("Guided session exceeds 8 MiB")
        document = strict_json_loads(path.read_text())
        if set(document) != {"schema", "definition", "expert", "source_identity"} or document["schema"] != _GUIDED_SCHEMA:
            raise ValueError("Invalid guided session schema")
        result = _guided("analyze", document, base_path)
        if result["source_identity"] != document["source_identity"]:
            raise ValueError("Saved guided source identity mismatch")
        return {**result, "filename": str(path), "recomputed": True, "applied": False}
    kind, definition, analysis, inputs, identity = _guided_source(payload)
    if operation == "analyze":
        shown = _present(kind, "analysis", analysis, payload)
        return {**shown, "definition": _editable(definition), "source_identity": identity,
                "expert_document": make_session(kind, inputs), "applied": False}
    if operation not in ("candidate", "apply"):
        raise ValueError("Unsupported guided operation")
    if operation == "apply":
        token = payload.get("candidate")
        if not isinstance(token, dict) or set(token) != {"schema", "source_identity", "target", "candidate_id"}:
            raise ValueError("Apply requires a candidate token from a prior candidate action")
        if token["schema"] != _GUIDED_SCHEMA+"/candidate" or token["source_identity"] != identity:
            raise ValueError("Stale candidate: guided/expert input source identity changed")
        if "target" in payload and _guided_target(payload, definition, kind)[0] != token["target"]:
            raise ValueError("Candidate target changed; generate a fresh candidate before Apply")
        if token["candidate_id"] != exact_signature(identity, token["target"]):
            raise ValueError("Candidate identity/target mismatch")
        payload = {**payload, "target": token["target"]}
    point, corner, constraints, token = _guided_candidate(kind, analysis, definition, payload, identity)
    if operation == "candidate":
        return {"candidate": token, "assessment": point, "status": point.status.name,
                "requires_conditional_acceptance": point.status.name == "CONDITIONAL",
                "eligible_for_apply": point.status.name in ("FEASIBLE", "CONDITIONAL"),
                "applied": False, "source_identity": identity,
                "summary": {"warnings": [point.message, "Candidate is not applied. Apply must be an explicit separate action."]}}
    if point.status.name not in ("FEASIBLE", "CONDITIONAL"):
        raise ValueError("Candidate is not adoptable after fresh assessment: "+point.status.name+" "+point.message)
    accepted = payload.get("accept_conditional", False)
    if type(accepted) is not bool or (point.status.name == "CONDITIONAL" and not accepted):
        raise ValueError("CONDITIONAL candidate requires explicit accept_conditional=true")
    loop = token["target"]["loop"]
    old = analysis.controller_config if kind == "llc" else getattr(analysis.config, loop+"_controller")
    controller = PIControllerConfig(kp=point.kp, ti_s=point.ti_s, sample_time_s=1/corner.sample_rate_hz,
        output_min=getattr(old, "output_min", -1.), output_max=getattr(old, "output_max", 1.))
    model_identity = llc_model_signature(analysis) if kind == "llc" else ttpl_model_signature(analysis.config, loop, corner.frequencies_hz)
    evidence = build_candidate_evidence(point=point, corners=[corner], constraints=constraints, controller=controller,
        loop_key=loop, model_signature=model_identity, compatibility_key=identity,
        conditional_approved=accepted, source_models={"nominal": encode_model(inputs)})
    if kind == "llc":
        applied = build_digital_loop_analysis(analysis.small_signal, controller_config=controller,
            controller_source="Explicit mobile guided candidate Apply", candidate_evidence=evidence,
            fm_lut=analysis.fm_lut, command_pu=analysis.fm_operating_point.command_pu,
            analog_sense=analysis.analog_sense, adc_sampling=analysis.adc_sampling,
            command_timing=analysis.command_timing, frequencies_hz=analysis.frequencies_hz)
        applied_inputs, saved_evidence = llc_inputs(applied), evidence
    else:
        config = replace(analysis.config, **{loop+"_controller": controller})
        applied = _lab_analysis("ttpl", config)
        applied.candidate_evidence.update({loop: evidence})
        applied_inputs, saved_evidence = config, {loop: evidence}
    next_expert = dict(payload.get("expert", {}))
    if kind == "llc":
        next_expert.pop("controller_transfer", None)
        next_expert["controller"] = _editable(controller)
    else:
        next_expert["config"] = _editable(applied.config)
    next_request = {"action": "engineering.guided.analyze", "definition": _editable(definition), "expert": next_expert}
    return {**_present(kind, "analysis", applied, payload), "applied": True, "source_identity": identity,
            "next_request": next_request, "applied_source_identity": exact_signature(_GUIDED_SCHEMA, definition, next_expert),
            "candidate": token, "candidate_evidence": evidence,
            "expert_document": make_session(kind, applied_inputs, candidate_evidence=saved_evidence)}


def _plot(title, x, traces, *, x_label="时间 (s)", x_scale="linear"):
    return {"title": title, "x": x, "x_label": x_label, "x_scale": x_scale,
            "traces": [{"name": name, "y": values, "unit": unit} for name, values, unit in traces]}


def _bode_plots(frequency, response, title):
    import numpy as np
    return [
        _plot(title + " · 幅频", frequency,
              [(title, 20 * np.log10(np.maximum(np.abs(response), 1e-300)), "dB")], x_label="频率 (Hz)", x_scale="log"),
        _plot(title + " · 相频", frequency,
              [(title, np.unwrap(np.angle(response)) * 180 / np.pi, "°")], x_label="频率 (Hz)", x_scale="log"),
    ]


def _loop_presentation(module, analysis):
    if module == "llc":
        margins = analysis.margins_nominal_delay
        return (_bode_plots(analysis.frequencies_hz, analysis.nominal_open_loop, "LLC 开环"),
                {"metrics": {"phase_margin_deg": margins.phase_margin_deg,
                             "gain_margin_db": margins.gain_margin_db}, "warnings": analysis.warnings})
    plots, metrics = [], {}
    for name in (("current", "voltage", "balance") if module == "vienna" else ("current", "voltage")):
        loop = getattr(analysis, name + "_loop")
        # Each loop has its own valid frequency grid; never extend a slower loop.
        plots.extend(_bode_plots(loop.frequencies_hz, loop.responses["open_" + name], module.upper() + " " + name))
        metrics[name + "_phase_margin_deg"] = loop.margins.phase_margin_deg
        metrics[name + "_gain_margin_db"] = loop.margins.gain_margin_db
    return plots, {"metrics": metrics, "warnings": analysis.warnings}


def _waveform_plots(module, line, switching):
    if module == "vienna":
        groups = [(line, "三相电流", ("ia", "ib", "ic")),
                  (line, "三相电压", ("va", "vb", "vc")),
                  (line, "直流母线与分压", ("vdc", "vdc_plus", "vdc_minus")),
                  (line, "中点电压差", ("vdc_delta",)),
                  (switching, "三相开关电流", ("current_a", "current_b", "current_c")),
                  (switching, "三相门极", ("gate_a", "gate_b", "gate_c")),
                  (switching, "三相电感电压", ("inductor_voltage_a", "inductor_voltage_b", "inductor_voltage_c"))]
    else:
        groups = [(line, "输入电流与参考", ("i_input_signed", "i_ref", "i_measured_signed")),
                  (line, "直流母线电压", ("vbus", "vbus_measured")),
                  (line, "输入电压", ("vac", "vac_measured")),
                  (switching, "开关电流", ("inductor_current", "high_side_current", "low_side_current")),
                  (switching, "开关节点与电感电压", ("switch_node_voltage", "inductor_voltage")),
                  (switching, "高低侧门极", ("hf_high_gate", "hf_low_gate"))]
    return [_plot(title, wave.time_s, [(key, wave.signals[key], wave.units[key]) for key in keys])
            for wave, title, keys in groups]


def _present(module, operation, result, payload):
    """Add plotting views without replacing or reinterpreting numerical evidence."""
    import numpy as np
    if module in ("llc", "ttpl", "vienna"):
        if operation == "analysis":
            plots, summary = _loop_presentation(module, result)
            return {"analysis": result, "summary": summary, "plots": plots}
        if isinstance(result, dict) and "analysis" in result:
            plots, summary = _loop_presentation(module, result["analysis"])
            return {**result, "summary": summary, "plots": plots}
        if operation == "waveforms":
            line, switching = result["line_cycle"], result["switching"]
            return {**result, "summary": {"metrics": line.metrics, "warnings": [result["scope"], *line.warnings]},
                    "plots": _waveform_plots(module, line, switching)}
    if module == "dab":
        if operation == "voltage_loop":
            loop = result["loop"]
            return {**result, "plots": _bode_plots(loop.frequency_hz, loop.open_response, "DAB 电压开环")}
        if operation == "voltage_simulate":
            time, signals, metrics, loop = result
            return {"time_s": time, "signals": signals, "metrics": metrics, "loop": loop,
                    "summary": {"metrics": metrics, "warnings": ["Averaged bus energy with periodic steady-state power; no switching transient or measured evidence"]},
                    "plots": [
                        _plot("DAB 电压与参考", time, [(key, signals[key], "V") for key in ("vout_v", "vref_v", "measured_v")]),
                        _plot("DAB 功率", time, [(key, signals[key], "W") for key in ("pcmd_w", "pout_w", "pload_w")]),
                        _plot("DAB 移相指令", time, [(key, signals[key], "pu half-period") for key in ("d1", "d2", "d3")]) ]}
    if module == "runtime":
        if operation == "sampler":
            cfg = result["config"]
            time = cfg.sample_phase_s + np.arange(len(result["output"])) / cfg.sample_rate_hz
            return {**result, "plots": [_plot("ADC 采样与延迟", time, [
                ("输入", result["input"], "engineering units"), ("输出", result["output"], "engineering units")])]}
        if operation == "transfer":
            time = np.arange(len(result["steps"])) / result["transfer"].sample_rate_hz
            return {**result, "plots": [_plot("精确 H(z) 执行", time, [
                ("限幅前", [step.raw_output for step in result["steps"]], "controller units"),
                ("限幅后", [step.output for step in result["steps"]], "controller units")])]}
        if operation in ("fm", "fm_lut"):
            steps = result["steps"]
            index = np.arange(len(steps))
            plots = [_plot("调频与计数器量化", index, [
                ("频率指令", [step.frequency_command_hz for step in steps], "Hz"),
                ("实际频率", [step.actual_frequency_hz for step in steps], "Hz")], x_label="输入样本序号")]
            if all(step.tbprd is not None for step in steps):
                plots.append(_plot("PWM 周期计数", index, [("TBPRD", [step.tbprd for step in steps], "ticks")], x_label="输入样本序号"))
            return {**result, "plots": plots}
        if operation == "closed_loop":
            simulation = result["result"]
            time = simulation.array("time_s")
            return {**result, "summary": {"metrics": simulation.diagnostics, "warnings": [result["scope"]]}, "plots": [
                _plot("调度器替代模型 · 电压", time, [(key, simulation.array(key), "V")
                    for key in ("reference_v", "plant_output_v", "feedback_v")]),
                _plot("调度器替代模型 · 频率", time, [(key, simulation.array(key), "Hz")
                    for key in ("frequency_command_hz", "frequency_actual_hz", "frequency_applied_hz")])]}
    return result


def dispatch_engineering(action: str, payload: dict, base_path=None):
    if not isinstance(payload, dict):
        raise ValueError("Engineering request must be an object")
    if action == "engineering.guided.review":
        from power_control_tools.system_definition import ControlSystemDefinition
        definition = _construct(ControlSystemDefinition, payload["definition"])
        definition.validate()
        return {"manifest": definition.as_manifest(), "checks": definition.engineering_checklist(),
                "scope": "Existing guided system-definition validation; numerical loop calculation uses the LLC/TTPL actions"}
    if action.startswith("engineering.guided."):
        return _guided(action.rsplit(".", 1)[1], payload, base_path)
    parts = action.split(".")
    if len(parts) != 3 or parts[0] != "engineering":
        raise ValueError(f"Unknown engineering action: {action}")
    _, module, operation = parts
    if module == "dab":
        return _present(module, operation, _dab(operation, payload), payload)
    if module in ("vienna", "ttpl"):
        return _present(module, operation, _lab(module, operation, payload, base_path), payload)
    if module == "llc":
        return _present(module, operation, _llc(operation, payload, base_path), payload)
    if module == "runtime":
        return _present(module, operation, _runtime(operation, payload), payload)
    raise ValueError(f"Unknown engineering action: {action}; native ngspice/gcc execution is unavailable")



# Frozen editable examples, validated against the source kernels by CPython tests.
# Keep catalog discovery independent of scientific-package initialization.
_CATALOG = [{'id': 'engineering-dab',
  'title': 'DAB 电压控制',
  'description': '周期稳态功率映射与母线能量模型；保留模型限制及无效工作点原因。',
  'actions': ['engineering.dab.voltage_loop',
              'engineering.dab.voltage_simulate',
              'engineering.dab.voltage_scan',
              'engineering.dab.voltage_candidate'],
  'examples': [{'id': 'engineering.dab.voltage_loop',
                'title': '电压环分析',
                'request': {'action': 'engineering.dab.voltage_loop',
                            'stage': {'__type__': 'DABConfig',
                                      'va_v': 400.0,
                                      'vb_cases_v': [400.0],
                                      'load_ratios': [0.5],
                                      'turns_ratio': 1.0,
                                      'switching_hz': 80000.0,
                                      'inductance_h': 3e-05,
                                      'primary_capacitance_f': 4.7e-06,
                                      'output_capacitance_f': 0.001,
                                      'series_resistance_ohm': 0.02,
                                      'low_power_w': 5000.0,
                                      'rated_power_w': 7000.0,
                                      'derate_end_v': 350.0,
                                      'rated_start_v': 400.0,
                                      'p_limit': 0.995,
                                      'wave_samples': 512,
                                      'tbclk_hz': 100000000.0},
                            'control': {'__type__': 'DABVoltageControlConfig',
                                        'sample_hz': 5000,
                                        'kp_w_per_v': 100,
                                        'ti_s': 0.02,
                                        'delay_ticks': 1,
                                        'duration_s': 0.04,
                                        'disturbance_time_s': 0.015,
                                        'load_step_ratio': 1.2,
                                        'reference_step_v': 5,
                                        'load_model': 'resistance',
                                        'include_cp': False,
                                        'actuator': 'tps_power',
                                        'sensing': {'__type__': 'DABSenseConfig',
                                                    'calibration_gain': 1.0,
                                                    'lowpass_hz': 0.0,
                                                    'delay_ticks': 0,
                                                    'divider_gain': 0.006,
                                                    'adc_reference_v': 3.3,
                                                    'adc_bits': 12},
                                        'frequency_min_hz': 0.05,
                                        'frequency_max_hz': 20000.0},
                            'voltage_v': 400.0,
                            'power_w': 3000.0}},
               {'id': 'engineering.dab.voltage_simulate',
                'title': '电压环时域',
                'request': {'action': 'engineering.dab.voltage_simulate',
                            'stage': {'__type__': 'DABConfig',
                                      'va_v': 400.0,
                                      'vb_cases_v': [400.0],
                                      'load_ratios': [0.5],
                                      'turns_ratio': 1.0,
                                      'switching_hz': 80000.0,
                                      'inductance_h': 3e-05,
                                      'primary_capacitance_f': 4.7e-06,
                                      'output_capacitance_f': 0.001,
                                      'series_resistance_ohm': 0.02,
                                      'low_power_w': 5000.0,
                                      'rated_power_w': 7000.0,
                                      'derate_end_v': 350.0,
                                      'rated_start_v': 400.0,
                                      'p_limit': 0.995,
                                      'wave_samples': 512,
                                      'tbclk_hz': 100000000.0},
                            'control': {'__type__': 'DABVoltageControlConfig',
                                        'sample_hz': 5000,
                                        'kp_w_per_v': 100,
                                        'ti_s': 0.02,
                                        'delay_ticks': 1,
                                        'duration_s': 0.04,
                                        'disturbance_time_s': 0.015,
                                        'load_step_ratio': 1.2,
                                        'reference_step_v': 5,
                                        'load_model': 'resistance',
                                        'include_cp': False,
                                        'actuator': 'tps_power',
                                        'sensing': {'__type__': 'DABSenseConfig',
                                                    'calibration_gain': 1.0,
                                                    'lowpass_hz': 0.0,
                                                    'delay_ticks': 0,
                                                    'divider_gain': 0.006,
                                                    'adc_reference_v': 3.3,
                                                    'adc_bits': 12},
                                        'frequency_min_hz': 0.05,
                                        'frequency_max_hz': 20000.0},
                            'voltage_v': 400.0,
                            'power_w': 3000.0}},
               {'id': 'engineering.dab.voltage_scan',
                'title': '电压功率扫描',
                'request': {'action': 'engineering.dab.voltage_scan',
                            'stage': {'__type__': 'DABConfig',
                                      'va_v': 400.0,
                                      'vb_cases_v': [400.0],
                                      'load_ratios': [0.5],
                                      'turns_ratio': 1.0,
                                      'switching_hz': 80000.0,
                                      'inductance_h': 3e-05,
                                      'primary_capacitance_f': 4.7e-06,
                                      'output_capacitance_f': 0.001,
                                      'series_resistance_ohm': 0.02,
                                      'low_power_w': 5000.0,
                                      'rated_power_w': 7000.0,
                                      'derate_end_v': 350.0,
                                      'rated_start_v': 400.0,
                                      'p_limit': 0.995,
                                      'wave_samples': 512,
                                      'tbclk_hz': 100000000.0},
                            'control': {'__type__': 'DABVoltageControlConfig',
                                        'sample_hz': 5000,
                                        'kp_w_per_v': 100,
                                        'ti_s': 0.02,
                                        'delay_ticks': 1,
                                        'duration_s': 0.04,
                                        'disturbance_time_s': 0.015,
                                        'load_step_ratio': 1.2,
                                        'reference_step_v': 5,
                                        'load_model': 'resistance',
                                        'include_cp': False,
                                        'actuator': 'tps_power',
                                        'sensing': {'__type__': 'DABSenseConfig',
                                                    'calibration_gain': 1.0,
                                                    'lowpass_hz': 0.0,
                                                    'delay_ticks': 0,
                                                    'divider_gain': 0.006,
                                                    'adc_reference_v': 3.3,
                                                    'adc_bits': 12},
                                        'frequency_min_hz': 0.05,
                                        'frequency_max_hz': 20000.0},
                            'voltage_v': 400.0,
                            'power_w': 3000.0,
                            'points': [{'voltage_v': 350.0, 'power_w': 2000.0},
                                       {'voltage_v': 400.0, 'power_w': 3000.0}]}},
               {'id': 'engineering.dab.voltage_candidate',
                'title': 'PI 候选计算',
                'request': {'action': 'engineering.dab.voltage_candidate',
                            'stage': {'__type__': 'DABConfig',
                                      'va_v': 400.0,
                                      'vb_cases_v': [400.0],
                                      'load_ratios': [0.5],
                                      'turns_ratio': 1.0,
                                      'switching_hz': 80000.0,
                                      'inductance_h': 3e-05,
                                      'primary_capacitance_f': 4.7e-06,
                                      'output_capacitance_f': 0.001,
                                      'series_resistance_ohm': 0.02,
                                      'low_power_w': 5000.0,
                                      'rated_power_w': 7000.0,
                                      'derate_end_v': 350.0,
                                      'rated_start_v': 400.0,
                                      'p_limit': 0.995,
                                      'wave_samples': 512,
                                      'tbclk_hz': 100000000.0},
                            'control': {'__type__': 'DABVoltageControlConfig',
                                        'sample_hz': 5000,
                                        'kp_w_per_v': 100,
                                        'ti_s': 0.02,
                                        'delay_ticks': 1,
                                        'duration_s': 0.04,
                                        'disturbance_time_s': 0.015,
                                        'load_step_ratio': 1.2,
                                        'reference_step_v': 5,
                                        'load_model': 'resistance',
                                        'include_cp': False,
                                        'actuator': 'tps_power',
                                        'sensing': {'__type__': 'DABSenseConfig',
                                                    'calibration_gain': 1.0,
                                                    'lowpass_hz': 0.0,
                                                    'delay_ticks': 0,
                                                    'divider_gain': 0.006,
                                                    'adc_reference_v': 3.3,
                                                    'adc_bits': 12},
                                        'frequency_min_hz': 0.05,
                                        'frequency_max_hz': 20000.0},
                            'voltage_v': 400.0,
                            'power_w': 3000.0,
                            'crossover_hz': 50.0,
                            'phase_margin_deg': 60.0,
                            'minimum_gain_margin_db': 6.0}}]},
 {'id': 'engineering-ttpl',
  'title': 'TTPL 双环控制',
  'description': '复用桌面数值与会话内核；候选与裕度不等于硬件稳定性证明。',
  'actions': ['engineering.ttpl.analysis',
              'engineering.ttpl.waveforms',
              'engineering.ttpl.session',
              'engineering.ttpl.tune_current'],
  'examples': [{'id': 'engineering.ttpl.analysis',
                'title': '环路分析',
                'request': {'action': 'engineering.ttpl.analysis',
                            'config': {'__type__': 'PFCControlLabConfig',
                                       'power_stage': {'__type__': 'PFCPowerStageConfig',
                                                       'vin_rms_v': 230.0,
                                                       'line_frequency_hz': 50.0,
                                                       'bus_voltage_v': 400.0,
                                                       'output_power_w': 3300.0,
                                                       'switching_frequency_hz': 50000.0,
                                                       'boost_inductance_h': 0.00022,
                                                       'equivalent_series_resistance_ohm': 0.055,
                                                       'bus_capacitance_f': 0.00132,
                                                       'bus_cap_esr_ohm': 0.035,
                                                       'efficiency': 0.97,
                                                       'load_model': 'constant_power',
                                                       'line_angle_deg': 60.0,
                                                       'duty_min': 0.01,
                                                       'duty_max': 0.98,
                                                       'minimum_effective_pulse_s': 0.0,
                                                       'deadtime_s': 1e-07},
                                       'firmware': {'__type__': 'PFCFirmwareAlgorithmConfig',
                                                    'current_loop_rate_hz': 50000.0,
                                                    'amc_rate_hz': 25000.0,
                                                    'voltage_loop_rate_hz': 10000.0,
                                                    'vac_rms_lpf_alpha': 0.006283,
                                                    'vac_rms_feedforward_gain': 0.01,
                                                    'gcmd_max_a_per_v': 0.18,
                                                    'indu_comp_gain': 0.085,
                                                    'indu_comp_min': 0.7,
                                                    'indu_comp_max': 1.0,
                                                    'vff_bypass': False,
                                                    'current_computation_delay_s': 1e-06,
                                                    'current_pwm_update_delay_s': 1e-05,
                                                    'amc_update_delay_s': 2e-05,
                                                    'voltage_computation_delay_s': 4e-06,
                                                    'include_command_zero_order_hold': True},
                                       'current_controller': {'__type__': 'PIControllerConfig',
                                                              'kp': 0.01,
                                                              'ti_s': 7.5e-05,
                                                              'sample_time_s': 2e-05,
                                                              'output_min': -2.0,
                                                              'output_max': 0.98},
                                       'voltage_controller': {'__type__': 'PIControllerConfig',
                                                              'kp': 0.1,
                                                              'ti_s': 0.002,
                                                              'sample_time_s': 0.0001,
                                                              'output_min': -1.0,
                                                              'output_max': 40.0},
                                       'current_sense': {'__type__': 'ExternalSenseConfig',
                                                         'name': 'PFC inductor current',
                                                         'front_end_gain_v_per_unit': 0.03,
                                                         'amplifier_gain': 1.0,
                                                         'amplifier_bandwidth_hz': 2000000.0,
                                                         'source_resistance_ohm': 0.0,
                                                         'shunt_capacitance_f': 0.0,
                                                         'output_resistance_ohm': 220.0,
                                                         'adc_capacitance_f': 2e-09,
                                                         'second_resistance_ohm': 0.0,
                                                         'second_capacitance_f': 0.0,
                                                         'normalize_to_engineering_units': True,
                                                         'adc_vref_v': 3.3,
                                                         'adc_bits': 12,
                                                         'timing': {'__type__': 'ADCTimingConfig',
                                                                    'sample_rate_hz': 50000.0,
                                                                    'adc_clock_hz': 60000000.0,
                                                                    'acquisition_time_s': 3e-07,
                                                                    'conversion_cycles': 13.0,
                                                                    'soc_count': 1,
                                                                    'soc_spacing_s': 0.0,
                                                                    'recursive_previous_weight': 0.0,
                                                                    'computation_delay_s': 0.0,
                                                                    'pwm_update_delay_s': 0.0,
                                                                    'include_zero_order_hold': True,
                                                                    'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                       'alpha': 1.0}}},
                                       'vac_sense': {'__type__': 'ExternalSenseConfig',
                                                     'name': 'AC input voltage',
                                                     'front_end_gain_v_per_unit': 0.006666666666666667,
                                                     'amplifier_gain': 1.0,
                                                     'amplifier_bandwidth_hz': 1000000.0,
                                                     'source_resistance_ohm': 2000.0,
                                                     'shunt_capacitance_f': 1e-09,
                                                     'output_resistance_ohm': 220.0,
                                                     'adc_capacitance_f': 2e-09,
                                                     'second_resistance_ohm': 0.0,
                                                     'second_capacitance_f': 0.0,
                                                     'normalize_to_engineering_units': True,
                                                     'adc_vref_v': 3.3,
                                                     'adc_bits': 12,
                                                     'timing': {'__type__': 'ADCTimingConfig',
                                                                'sample_rate_hz': 50000.0,
                                                                'adc_clock_hz': 60000000.0,
                                                                'acquisition_time_s': 3e-07,
                                                                'conversion_cycles': 13.0,
                                                                'soc_count': 1,
                                                                'soc_spacing_s': 0.0,
                                                                'recursive_previous_weight': 0.0,
                                                                'computation_delay_s': 0.0,
                                                                'pwm_update_delay_s': 0.0,
                                                                'include_zero_order_hold': True,
                                                                'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                   'alpha': 1.0}}},
                                       'vbus_sense': {'__type__': 'ExternalSenseConfig',
                                                      'name': 'PFC bus voltage',
                                                      'front_end_gain_v_per_unit': 0.006384676775738229,
                                                      'amplifier_gain': 1.0,
                                                      'amplifier_bandwidth_hz': 1000000.0,
                                                      'source_resistance_ohm': 1589.7845171588187,
                                                      'shunt_capacitance_f': 1e-09,
                                                      'output_resistance_ohm': 220.0,
                                                      'adc_capacitance_f': 2e-09,
                                                      'second_resistance_ohm': 0.0,
                                                      'second_capacitance_f': 0.0,
                                                      'normalize_to_engineering_units': True,
                                                      'adc_vref_v': 3.3,
                                                      'adc_bits': 12,
                                                      'timing': {'__type__': 'ADCTimingConfig',
                                                                 'sample_rate_hz': 10000.0,
                                                                 'adc_clock_hz': 60000000.0,
                                                                 'acquisition_time_s': 3e-07,
                                                                 'conversion_cycles': 13.0,
                                                                 'soc_count': 1,
                                                                 'soc_spacing_s': 0.0,
                                                                 'recursive_previous_weight': 0.0,
                                                                 'computation_delay_s': 0.0,
                                                                 'pwm_update_delay_s': 0.0,
                                                                 'include_zero_order_hold': True,
                                                                 'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                    'alpha': 1.0}}},
                                       'frequency_start_hz': 0.5,
                                       'frequency_stop_hz': 20000.0,
                                       'frequency_points': 120,
                                       'waveform_line_cycles': 3,
                                       'switching_cycles': 1,
                                       'switching_samples_per_cycle': 100,
                                       'waveform_integration_rate_hz': 200000.0}}},
               {'id': 'engineering.ttpl.waveforms',
                'title': '工频与开关波形',
                'request': {'action': 'engineering.ttpl.waveforms',
                            'config': {'__type__': 'PFCControlLabConfig',
                                       'power_stage': {'__type__': 'PFCPowerStageConfig',
                                                       'vin_rms_v': 230.0,
                                                       'line_frequency_hz': 50.0,
                                                       'bus_voltage_v': 400.0,
                                                       'output_power_w': 3300.0,
                                                       'switching_frequency_hz': 50000.0,
                                                       'boost_inductance_h': 0.00022,
                                                       'equivalent_series_resistance_ohm': 0.055,
                                                       'bus_capacitance_f': 0.00132,
                                                       'bus_cap_esr_ohm': 0.035,
                                                       'efficiency': 0.97,
                                                       'load_model': 'constant_power',
                                                       'line_angle_deg': 60.0,
                                                       'duty_min': 0.01,
                                                       'duty_max': 0.98,
                                                       'minimum_effective_pulse_s': 0.0,
                                                       'deadtime_s': 1e-07},
                                       'firmware': {'__type__': 'PFCFirmwareAlgorithmConfig',
                                                    'current_loop_rate_hz': 50000.0,
                                                    'amc_rate_hz': 25000.0,
                                                    'voltage_loop_rate_hz': 10000.0,
                                                    'vac_rms_lpf_alpha': 0.006283,
                                                    'vac_rms_feedforward_gain': 0.01,
                                                    'gcmd_max_a_per_v': 0.18,
                                                    'indu_comp_gain': 0.085,
                                                    'indu_comp_min': 0.7,
                                                    'indu_comp_max': 1.0,
                                                    'vff_bypass': False,
                                                    'current_computation_delay_s': 1e-06,
                                                    'current_pwm_update_delay_s': 1e-05,
                                                    'amc_update_delay_s': 2e-05,
                                                    'voltage_computation_delay_s': 4e-06,
                                                    'include_command_zero_order_hold': True},
                                       'current_controller': {'__type__': 'PIControllerConfig',
                                                              'kp': 0.01,
                                                              'ti_s': 7.5e-05,
                                                              'sample_time_s': 2e-05,
                                                              'output_min': -2.0,
                                                              'output_max': 0.98},
                                       'voltage_controller': {'__type__': 'PIControllerConfig',
                                                              'kp': 0.1,
                                                              'ti_s': 0.002,
                                                              'sample_time_s': 0.0001,
                                                              'output_min': -1.0,
                                                              'output_max': 40.0},
                                       'current_sense': {'__type__': 'ExternalSenseConfig',
                                                         'name': 'PFC inductor current',
                                                         'front_end_gain_v_per_unit': 0.03,
                                                         'amplifier_gain': 1.0,
                                                         'amplifier_bandwidth_hz': 2000000.0,
                                                         'source_resistance_ohm': 0.0,
                                                         'shunt_capacitance_f': 0.0,
                                                         'output_resistance_ohm': 220.0,
                                                         'adc_capacitance_f': 2e-09,
                                                         'second_resistance_ohm': 0.0,
                                                         'second_capacitance_f': 0.0,
                                                         'normalize_to_engineering_units': True,
                                                         'adc_vref_v': 3.3,
                                                         'adc_bits': 12,
                                                         'timing': {'__type__': 'ADCTimingConfig',
                                                                    'sample_rate_hz': 50000.0,
                                                                    'adc_clock_hz': 60000000.0,
                                                                    'acquisition_time_s': 3e-07,
                                                                    'conversion_cycles': 13.0,
                                                                    'soc_count': 1,
                                                                    'soc_spacing_s': 0.0,
                                                                    'recursive_previous_weight': 0.0,
                                                                    'computation_delay_s': 0.0,
                                                                    'pwm_update_delay_s': 0.0,
                                                                    'include_zero_order_hold': True,
                                                                    'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                       'alpha': 1.0}}},
                                       'vac_sense': {'__type__': 'ExternalSenseConfig',
                                                     'name': 'AC input voltage',
                                                     'front_end_gain_v_per_unit': 0.006666666666666667,
                                                     'amplifier_gain': 1.0,
                                                     'amplifier_bandwidth_hz': 1000000.0,
                                                     'source_resistance_ohm': 2000.0,
                                                     'shunt_capacitance_f': 1e-09,
                                                     'output_resistance_ohm': 220.0,
                                                     'adc_capacitance_f': 2e-09,
                                                     'second_resistance_ohm': 0.0,
                                                     'second_capacitance_f': 0.0,
                                                     'normalize_to_engineering_units': True,
                                                     'adc_vref_v': 3.3,
                                                     'adc_bits': 12,
                                                     'timing': {'__type__': 'ADCTimingConfig',
                                                                'sample_rate_hz': 50000.0,
                                                                'adc_clock_hz': 60000000.0,
                                                                'acquisition_time_s': 3e-07,
                                                                'conversion_cycles': 13.0,
                                                                'soc_count': 1,
                                                                'soc_spacing_s': 0.0,
                                                                'recursive_previous_weight': 0.0,
                                                                'computation_delay_s': 0.0,
                                                                'pwm_update_delay_s': 0.0,
                                                                'include_zero_order_hold': True,
                                                                'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                   'alpha': 1.0}}},
                                       'vbus_sense': {'__type__': 'ExternalSenseConfig',
                                                      'name': 'PFC bus voltage',
                                                      'front_end_gain_v_per_unit': 0.006384676775738229,
                                                      'amplifier_gain': 1.0,
                                                      'amplifier_bandwidth_hz': 1000000.0,
                                                      'source_resistance_ohm': 1589.7845171588187,
                                                      'shunt_capacitance_f': 1e-09,
                                                      'output_resistance_ohm': 220.0,
                                                      'adc_capacitance_f': 2e-09,
                                                      'second_resistance_ohm': 0.0,
                                                      'second_capacitance_f': 0.0,
                                                      'normalize_to_engineering_units': True,
                                                      'adc_vref_v': 3.3,
                                                      'adc_bits': 12,
                                                      'timing': {'__type__': 'ADCTimingConfig',
                                                                 'sample_rate_hz': 10000.0,
                                                                 'adc_clock_hz': 60000000.0,
                                                                 'acquisition_time_s': 3e-07,
                                                                 'conversion_cycles': 13.0,
                                                                 'soc_count': 1,
                                                                 'soc_spacing_s': 0.0,
                                                                 'recursive_previous_weight': 0.0,
                                                                 'computation_delay_s': 0.0,
                                                                 'pwm_update_delay_s': 0.0,
                                                                 'include_zero_order_hold': True,
                                                                 'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                    'alpha': 1.0}}},
                                       'frequency_start_hz': 0.5,
                                       'frequency_stop_hz': 20000.0,
                                       'frequency_points': 120,
                                       'waveform_line_cycles': 3,
                                       'switching_cycles': 1,
                                       'switching_samples_per_cycle': 100,
                                       'waveform_integration_rate_hz': 200000.0},
                            'line_angle_deg': 30.0}},
               {'id': 'engineering.ttpl.session',
                'title': '保存重开并重算',
                'request': {'action': 'engineering.ttpl.session',
                            'config': {'__type__': 'PFCControlLabConfig',
                                       'power_stage': {'__type__': 'PFCPowerStageConfig',
                                                       'vin_rms_v': 230.0,
                                                       'line_frequency_hz': 50.0,
                                                       'bus_voltage_v': 400.0,
                                                       'output_power_w': 3300.0,
                                                       'switching_frequency_hz': 50000.0,
                                                       'boost_inductance_h': 0.00022,
                                                       'equivalent_series_resistance_ohm': 0.055,
                                                       'bus_capacitance_f': 0.00132,
                                                       'bus_cap_esr_ohm': 0.035,
                                                       'efficiency': 0.97,
                                                       'load_model': 'constant_power',
                                                       'line_angle_deg': 60.0,
                                                       'duty_min': 0.01,
                                                       'duty_max': 0.98,
                                                       'minimum_effective_pulse_s': 0.0,
                                                       'deadtime_s': 1e-07},
                                       'firmware': {'__type__': 'PFCFirmwareAlgorithmConfig',
                                                    'current_loop_rate_hz': 50000.0,
                                                    'amc_rate_hz': 25000.0,
                                                    'voltage_loop_rate_hz': 10000.0,
                                                    'vac_rms_lpf_alpha': 0.006283,
                                                    'vac_rms_feedforward_gain': 0.01,
                                                    'gcmd_max_a_per_v': 0.18,
                                                    'indu_comp_gain': 0.085,
                                                    'indu_comp_min': 0.7,
                                                    'indu_comp_max': 1.0,
                                                    'vff_bypass': False,
                                                    'current_computation_delay_s': 1e-06,
                                                    'current_pwm_update_delay_s': 1e-05,
                                                    'amc_update_delay_s': 2e-05,
                                                    'voltage_computation_delay_s': 4e-06,
                                                    'include_command_zero_order_hold': True},
                                       'current_controller': {'__type__': 'PIControllerConfig',
                                                              'kp': 0.01,
                                                              'ti_s': 7.5e-05,
                                                              'sample_time_s': 2e-05,
                                                              'output_min': -2.0,
                                                              'output_max': 0.98},
                                       'voltage_controller': {'__type__': 'PIControllerConfig',
                                                              'kp': 0.1,
                                                              'ti_s': 0.002,
                                                              'sample_time_s': 0.0001,
                                                              'output_min': -1.0,
                                                              'output_max': 40.0},
                                       'current_sense': {'__type__': 'ExternalSenseConfig',
                                                         'name': 'PFC inductor current',
                                                         'front_end_gain_v_per_unit': 0.03,
                                                         'amplifier_gain': 1.0,
                                                         'amplifier_bandwidth_hz': 2000000.0,
                                                         'source_resistance_ohm': 0.0,
                                                         'shunt_capacitance_f': 0.0,
                                                         'output_resistance_ohm': 220.0,
                                                         'adc_capacitance_f': 2e-09,
                                                         'second_resistance_ohm': 0.0,
                                                         'second_capacitance_f': 0.0,
                                                         'normalize_to_engineering_units': True,
                                                         'adc_vref_v': 3.3,
                                                         'adc_bits': 12,
                                                         'timing': {'__type__': 'ADCTimingConfig',
                                                                    'sample_rate_hz': 50000.0,
                                                                    'adc_clock_hz': 60000000.0,
                                                                    'acquisition_time_s': 3e-07,
                                                                    'conversion_cycles': 13.0,
                                                                    'soc_count': 1,
                                                                    'soc_spacing_s': 0.0,
                                                                    'recursive_previous_weight': 0.0,
                                                                    'computation_delay_s': 0.0,
                                                                    'pwm_update_delay_s': 0.0,
                                                                    'include_zero_order_hold': True,
                                                                    'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                       'alpha': 1.0}}},
                                       'vac_sense': {'__type__': 'ExternalSenseConfig',
                                                     'name': 'AC input voltage',
                                                     'front_end_gain_v_per_unit': 0.006666666666666667,
                                                     'amplifier_gain': 1.0,
                                                     'amplifier_bandwidth_hz': 1000000.0,
                                                     'source_resistance_ohm': 2000.0,
                                                     'shunt_capacitance_f': 1e-09,
                                                     'output_resistance_ohm': 220.0,
                                                     'adc_capacitance_f': 2e-09,
                                                     'second_resistance_ohm': 0.0,
                                                     'second_capacitance_f': 0.0,
                                                     'normalize_to_engineering_units': True,
                                                     'adc_vref_v': 3.3,
                                                     'adc_bits': 12,
                                                     'timing': {'__type__': 'ADCTimingConfig',
                                                                'sample_rate_hz': 50000.0,
                                                                'adc_clock_hz': 60000000.0,
                                                                'acquisition_time_s': 3e-07,
                                                                'conversion_cycles': 13.0,
                                                                'soc_count': 1,
                                                                'soc_spacing_s': 0.0,
                                                                'recursive_previous_weight': 0.0,
                                                                'computation_delay_s': 0.0,
                                                                'pwm_update_delay_s': 0.0,
                                                                'include_zero_order_hold': True,
                                                                'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                   'alpha': 1.0}}},
                                       'vbus_sense': {'__type__': 'ExternalSenseConfig',
                                                      'name': 'PFC bus voltage',
                                                      'front_end_gain_v_per_unit': 0.006384676775738229,
                                                      'amplifier_gain': 1.0,
                                                      'amplifier_bandwidth_hz': 1000000.0,
                                                      'source_resistance_ohm': 1589.7845171588187,
                                                      'shunt_capacitance_f': 1e-09,
                                                      'output_resistance_ohm': 220.0,
                                                      'adc_capacitance_f': 2e-09,
                                                      'second_resistance_ohm': 0.0,
                                                      'second_capacitance_f': 0.0,
                                                      'normalize_to_engineering_units': True,
                                                      'adc_vref_v': 3.3,
                                                      'adc_bits': 12,
                                                      'timing': {'__type__': 'ADCTimingConfig',
                                                                 'sample_rate_hz': 10000.0,
                                                                 'adc_clock_hz': 60000000.0,
                                                                 'acquisition_time_s': 3e-07,
                                                                 'conversion_cycles': 13.0,
                                                                 'soc_count': 1,
                                                                 'soc_spacing_s': 0.0,
                                                                 'recursive_previous_weight': 0.0,
                                                                 'computation_delay_s': 0.0,
                                                                 'pwm_update_delay_s': 0.0,
                                                                 'include_zero_order_hold': True,
                                                                 'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                    'alpha': 1.0}}},
                                       'frequency_start_hz': 0.5,
                                       'frequency_stop_hz': 20000.0,
                                       'frequency_points': 120,
                                       'waveform_line_cycles': 3,
                                       'switching_cycles': 1,
                                       'switching_samples_per_cycle': 100,
                                       'waveform_integration_rate_hz': 200000.0},
                            'mode': 'roundtrip',
                            'filename': 'engineering/ttpl-session.json'}},
               {'id': 'engineering.ttpl.tune_current',
                'title': '电流环自动整定',
                'request': {'action': 'engineering.ttpl.tune_current',
                            'config': {'__type__': 'PFCControlLabConfig',
                                       'power_stage': {'__type__': 'PFCPowerStageConfig',
                                                       'vin_rms_v': 230.0,
                                                       'line_frequency_hz': 50.0,
                                                       'bus_voltage_v': 400.0,
                                                       'output_power_w': 3300.0,
                                                       'switching_frequency_hz': 50000.0,
                                                       'boost_inductance_h': 0.00022,
                                                       'equivalent_series_resistance_ohm': 0.055,
                                                       'bus_capacitance_f': 0.00132,
                                                       'bus_cap_esr_ohm': 0.035,
                                                       'efficiency': 0.97,
                                                       'load_model': 'constant_power',
                                                       'line_angle_deg': 60.0,
                                                       'duty_min': 0.01,
                                                       'duty_max': 0.98,
                                                       'minimum_effective_pulse_s': 0.0,
                                                       'deadtime_s': 1e-07},
                                       'firmware': {'__type__': 'PFCFirmwareAlgorithmConfig',
                                                    'current_loop_rate_hz': 50000.0,
                                                    'amc_rate_hz': 25000.0,
                                                    'voltage_loop_rate_hz': 10000.0,
                                                    'vac_rms_lpf_alpha': 0.006283,
                                                    'vac_rms_feedforward_gain': 0.01,
                                                    'gcmd_max_a_per_v': 0.18,
                                                    'indu_comp_gain': 0.085,
                                                    'indu_comp_min': 0.7,
                                                    'indu_comp_max': 1.0,
                                                    'vff_bypass': False,
                                                    'current_computation_delay_s': 1e-06,
                                                    'current_pwm_update_delay_s': 1e-05,
                                                    'amc_update_delay_s': 2e-05,
                                                    'voltage_computation_delay_s': 4e-06,
                                                    'include_command_zero_order_hold': True},
                                       'current_controller': {'__type__': 'PIControllerConfig',
                                                              'kp': 0.01,
                                                              'ti_s': 7.5e-05,
                                                              'sample_time_s': 2e-05,
                                                              'output_min': -2.0,
                                                              'output_max': 0.98},
                                       'voltage_controller': {'__type__': 'PIControllerConfig',
                                                              'kp': 0.1,
                                                              'ti_s': 0.002,
                                                              'sample_time_s': 0.0001,
                                                              'output_min': -1.0,
                                                              'output_max': 40.0},
                                       'current_sense': {'__type__': 'ExternalSenseConfig',
                                                         'name': 'PFC inductor current',
                                                         'front_end_gain_v_per_unit': 0.03,
                                                         'amplifier_gain': 1.0,
                                                         'amplifier_bandwidth_hz': 2000000.0,
                                                         'source_resistance_ohm': 0.0,
                                                         'shunt_capacitance_f': 0.0,
                                                         'output_resistance_ohm': 220.0,
                                                         'adc_capacitance_f': 2e-09,
                                                         'second_resistance_ohm': 0.0,
                                                         'second_capacitance_f': 0.0,
                                                         'normalize_to_engineering_units': True,
                                                         'adc_vref_v': 3.3,
                                                         'adc_bits': 12,
                                                         'timing': {'__type__': 'ADCTimingConfig',
                                                                    'sample_rate_hz': 50000.0,
                                                                    'adc_clock_hz': 60000000.0,
                                                                    'acquisition_time_s': 3e-07,
                                                                    'conversion_cycles': 13.0,
                                                                    'soc_count': 1,
                                                                    'soc_spacing_s': 0.0,
                                                                    'recursive_previous_weight': 0.0,
                                                                    'computation_delay_s': 0.0,
                                                                    'pwm_update_delay_s': 0.0,
                                                                    'include_zero_order_hold': True,
                                                                    'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                       'alpha': 1.0}}},
                                       'vac_sense': {'__type__': 'ExternalSenseConfig',
                                                     'name': 'AC input voltage',
                                                     'front_end_gain_v_per_unit': 0.006666666666666667,
                                                     'amplifier_gain': 1.0,
                                                     'amplifier_bandwidth_hz': 1000000.0,
                                                     'source_resistance_ohm': 2000.0,
                                                     'shunt_capacitance_f': 1e-09,
                                                     'output_resistance_ohm': 220.0,
                                                     'adc_capacitance_f': 2e-09,
                                                     'second_resistance_ohm': 0.0,
                                                     'second_capacitance_f': 0.0,
                                                     'normalize_to_engineering_units': True,
                                                     'adc_vref_v': 3.3,
                                                     'adc_bits': 12,
                                                     'timing': {'__type__': 'ADCTimingConfig',
                                                                'sample_rate_hz': 50000.0,
                                                                'adc_clock_hz': 60000000.0,
                                                                'acquisition_time_s': 3e-07,
                                                                'conversion_cycles': 13.0,
                                                                'soc_count': 1,
                                                                'soc_spacing_s': 0.0,
                                                                'recursive_previous_weight': 0.0,
                                                                'computation_delay_s': 0.0,
                                                                'pwm_update_delay_s': 0.0,
                                                                'include_zero_order_hold': True,
                                                                'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                   'alpha': 1.0}}},
                                       'vbus_sense': {'__type__': 'ExternalSenseConfig',
                                                      'name': 'PFC bus voltage',
                                                      'front_end_gain_v_per_unit': 0.006384676775738229,
                                                      'amplifier_gain': 1.0,
                                                      'amplifier_bandwidth_hz': 1000000.0,
                                                      'source_resistance_ohm': 1589.7845171588187,
                                                      'shunt_capacitance_f': 1e-09,
                                                      'output_resistance_ohm': 220.0,
                                                      'adc_capacitance_f': 2e-09,
                                                      'second_resistance_ohm': 0.0,
                                                      'second_capacitance_f': 0.0,
                                                      'normalize_to_engineering_units': True,
                                                      'adc_vref_v': 3.3,
                                                      'adc_bits': 12,
                                                      'timing': {'__type__': 'ADCTimingConfig',
                                                                 'sample_rate_hz': 10000.0,
                                                                 'adc_clock_hz': 60000000.0,
                                                                 'acquisition_time_s': 3e-07,
                                                                 'conversion_cycles': 13.0,
                                                                 'soc_count': 1,
                                                                 'soc_spacing_s': 0.0,
                                                                 'recursive_previous_weight': 0.0,
                                                                 'computation_delay_s': 0.0,
                                                                 'pwm_update_delay_s': 0.0,
                                                                 'include_zero_order_hold': True,
                                                                 'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                    'alpha': 1.0}}},
                                       'frequency_start_hz': 0.5,
                                       'frequency_stop_hz': 20000.0,
                                       'frequency_points': 120,
                                       'waveform_line_cycles': 3,
                                       'switching_cycles': 1,
                                       'switching_samples_per_cycle': 100,
                                       'waveform_integration_rate_hz': 200000.0},
                            'targets': {'desired_phase_margin_deg': 55.0,
                                        'minimum_phase_margin_deg': 50.0,
                                        'minimum_gain_margin_db': 10.0}}}]},
 {'id': 'engineering-vienna',
  'title': 'Vienna 三环控制',
  'description': '复用桌面数值与会话内核；候选与裕度不等于硬件稳定性证明。',
  'actions': ['engineering.vienna.analysis',
              'engineering.vienna.waveforms',
              'engineering.vienna.session',
              'engineering.vienna.exact_controller'],
  'examples': [{'id': 'engineering.vienna.analysis',
                'title': '环路分析',
                'request': {'action': 'engineering.vienna.analysis',
                            'config': {'__type__': 'ViennaControlLabConfig',
                                       'power_stage': {'__type__': 'ViennaPowerStageConfig',
                                                       'line_line_rms_v': 400.0,
                                                       'line_frequency_hz': 50.0,
                                                       'bus_voltage_v': 700.0,
                                                       'output_power_w': 10000.0,
                                                       'switching_frequency_hz': 65000.0,
                                                       'boost_inductance_h': 0.0006,
                                                       'phase_series_resistance_ohm': 0.08,
                                                       'upper_bus_capacitance_f': 0.00068,
                                                       'lower_bus_capacitance_f': 0.00068,
                                                       'efficiency': 0.98,
                                                       'load_model': 'constant_power',
                                                       'modulation_limit': 0.96,
                                                       'minimum_effective_pulse_s': 0.0,
                                                       'deadtime_s': 1e-07},
                                       'firmware': {'__type__': 'ViennaFirmwareConfig',
                                                    'current_loop_rate_hz': 50000.0,
                                                    'reference_rate_hz': 25000.0,
                                                    'voltage_loop_rate_hz': 10000.0,
                                                    'balance_loop_rate_hz': 10000.0,
                                                    'current_computation_delay_s': 2e-06,
                                                    'pwm_update_delay_s': 7e-06,
                                                    'reference_update_delay_s': 2e-05,
                                                    'voltage_computation_delay_s': 4e-06,
                                                    'balance_injection_limit': 0.08,
                                                    'midpoint_current_gain_a_per_pu': 30.0,
                                                    'third_harmonic_injection_enabled': True,
                                                    'inductor_voltage_drop_feedforward_enabled': True},
                                       'current_controller': {'__type__': 'PIControllerConfig',
                                                              'kp': 0.02,
                                                              'ti_s': 0.00025,
                                                              'sample_time_s': 2e-05,
                                                              'output_min': -0.45,
                                                              'output_max': 0.45},
                                       'voltage_controller': {'__type__': 'PIControllerConfig',
                                                              'kp': 2e-05,
                                                              'ti_s': 0.08,
                                                              'sample_time_s': 0.0001,
                                                              'output_min': 0.0,
                                                              'output_max': 0.3},
                                       'balance_controller': {'__type__': 'PIControllerConfig',
                                                              'kp': 0.001,
                                                              'ti_s': 0.02,
                                                              'sample_time_s': 0.0001,
                                                              'output_min': -0.08,
                                                              'output_max': 0.08},
                                       'phase_current_sense': {'__type__': 'ExternalSenseConfig',
                                                               'name': 'Vienna phase current',
                                                               'front_end_gain_v_per_unit': 0.03,
                                                               'amplifier_gain': 1.0,
                                                               'amplifier_bandwidth_hz': 1500000.0,
                                                               'source_resistance_ohm': 0.0,
                                                               'shunt_capacitance_f': 0.0,
                                                               'output_resistance_ohm': 220.0,
                                                               'adc_capacitance_f': 2e-09,
                                                               'second_resistance_ohm': 0.0,
                                                               'second_capacitance_f': 0.0,
                                                               'normalize_to_engineering_units': True,
                                                               'adc_vref_v': 3.3,
                                                               'adc_bits': 12,
                                                               'timing': {'__type__': 'ADCTimingConfig',
                                                                          'sample_rate_hz': 50000.0,
                                                                          'adc_clock_hz': 60000000.0,
                                                                          'acquisition_time_s': 3e-07,
                                                                          'conversion_cycles': 13.0,
                                                                          'soc_count': 1,
                                                                          'soc_spacing_s': 0.0,
                                                                          'recursive_previous_weight': 0.0,
                                                                          'computation_delay_s': 0.0,
                                                                          'pwm_update_delay_s': 0.0,
                                                                          'include_zero_order_hold': True,
                                                                          'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                             'alpha': 1.0}}},
                                       'phase_voltage_sense': {'__type__': 'ExternalSenseConfig',
                                                               'name': 'Vienna phase voltage',
                                                               'front_end_gain_v_per_unit': 0.004,
                                                               'amplifier_gain': 1.0,
                                                               'amplifier_bandwidth_hz': 1500000.0,
                                                               'source_resistance_ohm': 0.0,
                                                               'shunt_capacitance_f': 0.0,
                                                               'output_resistance_ohm': 220.0,
                                                               'adc_capacitance_f': 2e-09,
                                                               'second_resistance_ohm': 0.0,
                                                               'second_capacitance_f': 0.0,
                                                               'normalize_to_engineering_units': True,
                                                               'adc_vref_v': 3.3,
                                                               'adc_bits': 12,
                                                               'timing': {'__type__': 'ADCTimingConfig',
                                                                          'sample_rate_hz': 50000.0,
                                                                          'adc_clock_hz': 60000000.0,
                                                                          'acquisition_time_s': 3e-07,
                                                                          'conversion_cycles': 13.0,
                                                                          'soc_count': 1,
                                                                          'soc_spacing_s': 0.0,
                                                                          'recursive_previous_weight': 0.0,
                                                                          'computation_delay_s': 0.0,
                                                                          'pwm_update_delay_s': 0.0,
                                                                          'include_zero_order_hold': True,
                                                                          'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                             'alpha': 1.0}}},
                                       'split_bus_sense': {'__type__': 'ExternalSenseConfig',
                                                           'name': 'Vienna split bus voltage',
                                                           'front_end_gain_v_per_unit': 0.006384676775738229,
                                                           'amplifier_gain': 1.0,
                                                           'amplifier_bandwidth_hz': 1000000.0,
                                                           'source_resistance_ohm': 1589.7845171588187,
                                                           'shunt_capacitance_f': 1e-09,
                                                           'output_resistance_ohm': 220.0,
                                                           'adc_capacitance_f': 2e-09,
                                                           'second_resistance_ohm': 0.0,
                                                           'second_capacitance_f': 0.0,
                                                           'normalize_to_engineering_units': True,
                                                           'adc_vref_v': 3.3,
                                                           'adc_bits': 12,
                                                           'timing': {'__type__': 'ADCTimingConfig',
                                                                      'sample_rate_hz': 10000.0,
                                                                      'adc_clock_hz': 60000000.0,
                                                                      'acquisition_time_s': 3e-07,
                                                                      'conversion_cycles': 13.0,
                                                                      'soc_count': 1,
                                                                      'soc_spacing_s': 0.0,
                                                                      'recursive_previous_weight': 0.0,
                                                                      'computation_delay_s': 0.0,
                                                                      'pwm_update_delay_s': 0.0,
                                                                      'include_zero_order_hold': True,
                                                                      'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                         'alpha': 1.0}}},
                                       'frequency_start_hz': 0.5,
                                       'frequency_stop_hz': 20000.0,
                                       'frequency_points': 120,
                                       'waveform_line_cycles': 3,
                                       'waveform_integration_rate_hz': 200000.0,
                                       'switching_cycles': 1,
                                       'switching_samples_per_cycle': 100,
                                       'switching_line_angle_deg': 30.0,
                                       'initial_midpoint_imbalance_v': 4.0,
                                       'phase_current_gain_scale': [1.0, 1.0, 1.0],
                                       'phase_current_offset_a': [0.0, 0.0, 0.0],
                                       'phase_voltage_gain_scale': [1.0, 1.0, 1.0],
                                       'phase_voltage_offset_v': [0.0, 0.0, 0.0],
                                       'split_bus_gain_scale': [1.0, 1.0],
                                       'split_bus_offset_v': [0.0, 0.0]}}},
               {'id': 'engineering.vienna.waveforms',
                'title': '工频与开关波形',
                'request': {'action': 'engineering.vienna.waveforms',
                            'config': {'__type__': 'ViennaControlLabConfig',
                                       'power_stage': {'__type__': 'ViennaPowerStageConfig',
                                                       'line_line_rms_v': 400.0,
                                                       'line_frequency_hz': 50.0,
                                                       'bus_voltage_v': 700.0,
                                                       'output_power_w': 10000.0,
                                                       'switching_frequency_hz': 65000.0,
                                                       'boost_inductance_h': 0.0006,
                                                       'phase_series_resistance_ohm': 0.08,
                                                       'upper_bus_capacitance_f': 0.00068,
                                                       'lower_bus_capacitance_f': 0.00068,
                                                       'efficiency': 0.98,
                                                       'load_model': 'constant_power',
                                                       'modulation_limit': 0.96,
                                                       'minimum_effective_pulse_s': 0.0,
                                                       'deadtime_s': 1e-07},
                                       'firmware': {'__type__': 'ViennaFirmwareConfig',
                                                    'current_loop_rate_hz': 50000.0,
                                                    'reference_rate_hz': 25000.0,
                                                    'voltage_loop_rate_hz': 10000.0,
                                                    'balance_loop_rate_hz': 10000.0,
                                                    'current_computation_delay_s': 2e-06,
                                                    'pwm_update_delay_s': 7e-06,
                                                    'reference_update_delay_s': 2e-05,
                                                    'voltage_computation_delay_s': 4e-06,
                                                    'balance_injection_limit': 0.08,
                                                    'midpoint_current_gain_a_per_pu': 30.0,
                                                    'third_harmonic_injection_enabled': True,
                                                    'inductor_voltage_drop_feedforward_enabled': True},
                                       'current_controller': {'__type__': 'PIControllerConfig',
                                                              'kp': 0.02,
                                                              'ti_s': 0.00025,
                                                              'sample_time_s': 2e-05,
                                                              'output_min': -0.45,
                                                              'output_max': 0.45},
                                       'voltage_controller': {'__type__': 'PIControllerConfig',
                                                              'kp': 2e-05,
                                                              'ti_s': 0.08,
                                                              'sample_time_s': 0.0001,
                                                              'output_min': 0.0,
                                                              'output_max': 0.3},
                                       'balance_controller': {'__type__': 'PIControllerConfig',
                                                              'kp': 0.001,
                                                              'ti_s': 0.02,
                                                              'sample_time_s': 0.0001,
                                                              'output_min': -0.08,
                                                              'output_max': 0.08},
                                       'phase_current_sense': {'__type__': 'ExternalSenseConfig',
                                                               'name': 'Vienna phase current',
                                                               'front_end_gain_v_per_unit': 0.03,
                                                               'amplifier_gain': 1.0,
                                                               'amplifier_bandwidth_hz': 1500000.0,
                                                               'source_resistance_ohm': 0.0,
                                                               'shunt_capacitance_f': 0.0,
                                                               'output_resistance_ohm': 220.0,
                                                               'adc_capacitance_f': 2e-09,
                                                               'second_resistance_ohm': 0.0,
                                                               'second_capacitance_f': 0.0,
                                                               'normalize_to_engineering_units': True,
                                                               'adc_vref_v': 3.3,
                                                               'adc_bits': 12,
                                                               'timing': {'__type__': 'ADCTimingConfig',
                                                                          'sample_rate_hz': 50000.0,
                                                                          'adc_clock_hz': 60000000.0,
                                                                          'acquisition_time_s': 3e-07,
                                                                          'conversion_cycles': 13.0,
                                                                          'soc_count': 1,
                                                                          'soc_spacing_s': 0.0,
                                                                          'recursive_previous_weight': 0.0,
                                                                          'computation_delay_s': 0.0,
                                                                          'pwm_update_delay_s': 0.0,
                                                                          'include_zero_order_hold': True,
                                                                          'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                             'alpha': 1.0}}},
                                       'phase_voltage_sense': {'__type__': 'ExternalSenseConfig',
                                                               'name': 'Vienna phase voltage',
                                                               'front_end_gain_v_per_unit': 0.004,
                                                               'amplifier_gain': 1.0,
                                                               'amplifier_bandwidth_hz': 1500000.0,
                                                               'source_resistance_ohm': 0.0,
                                                               'shunt_capacitance_f': 0.0,
                                                               'output_resistance_ohm': 220.0,
                                                               'adc_capacitance_f': 2e-09,
                                                               'second_resistance_ohm': 0.0,
                                                               'second_capacitance_f': 0.0,
                                                               'normalize_to_engineering_units': True,
                                                               'adc_vref_v': 3.3,
                                                               'adc_bits': 12,
                                                               'timing': {'__type__': 'ADCTimingConfig',
                                                                          'sample_rate_hz': 50000.0,
                                                                          'adc_clock_hz': 60000000.0,
                                                                          'acquisition_time_s': 3e-07,
                                                                          'conversion_cycles': 13.0,
                                                                          'soc_count': 1,
                                                                          'soc_spacing_s': 0.0,
                                                                          'recursive_previous_weight': 0.0,
                                                                          'computation_delay_s': 0.0,
                                                                          'pwm_update_delay_s': 0.0,
                                                                          'include_zero_order_hold': True,
                                                                          'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                             'alpha': 1.0}}},
                                       'split_bus_sense': {'__type__': 'ExternalSenseConfig',
                                                           'name': 'Vienna split bus voltage',
                                                           'front_end_gain_v_per_unit': 0.006384676775738229,
                                                           'amplifier_gain': 1.0,
                                                           'amplifier_bandwidth_hz': 1000000.0,
                                                           'source_resistance_ohm': 1589.7845171588187,
                                                           'shunt_capacitance_f': 1e-09,
                                                           'output_resistance_ohm': 220.0,
                                                           'adc_capacitance_f': 2e-09,
                                                           'second_resistance_ohm': 0.0,
                                                           'second_capacitance_f': 0.0,
                                                           'normalize_to_engineering_units': True,
                                                           'adc_vref_v': 3.3,
                                                           'adc_bits': 12,
                                                           'timing': {'__type__': 'ADCTimingConfig',
                                                                      'sample_rate_hz': 10000.0,
                                                                      'adc_clock_hz': 60000000.0,
                                                                      'acquisition_time_s': 3e-07,
                                                                      'conversion_cycles': 13.0,
                                                                      'soc_count': 1,
                                                                      'soc_spacing_s': 0.0,
                                                                      'recursive_previous_weight': 0.0,
                                                                      'computation_delay_s': 0.0,
                                                                      'pwm_update_delay_s': 0.0,
                                                                      'include_zero_order_hold': True,
                                                                      'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                         'alpha': 1.0}}},
                                       'frequency_start_hz': 0.5,
                                       'frequency_stop_hz': 20000.0,
                                       'frequency_points': 120,
                                       'waveform_line_cycles': 3,
                                       'waveform_integration_rate_hz': 200000.0,
                                       'switching_cycles': 1,
                                       'switching_samples_per_cycle': 100,
                                       'switching_line_angle_deg': 30.0,
                                       'initial_midpoint_imbalance_v': 4.0,
                                       'phase_current_gain_scale': [1.0, 1.0, 1.0],
                                       'phase_current_offset_a': [0.0, 0.0, 0.0],
                                       'phase_voltage_gain_scale': [1.0, 1.0, 1.0],
                                       'phase_voltage_offset_v': [0.0, 0.0, 0.0],
                                       'split_bus_gain_scale': [1.0, 1.0],
                                       'split_bus_offset_v': [0.0, 0.0]},
                            'line_angle_deg': 30.0}},
               {'id': 'engineering.vienna.session',
                'title': '保存重开并重算',
                'request': {'action': 'engineering.vienna.session',
                            'config': {'__type__': 'ViennaControlLabConfig',
                                       'power_stage': {'__type__': 'ViennaPowerStageConfig',
                                                       'line_line_rms_v': 400.0,
                                                       'line_frequency_hz': 50.0,
                                                       'bus_voltage_v': 700.0,
                                                       'output_power_w': 10000.0,
                                                       'switching_frequency_hz': 65000.0,
                                                       'boost_inductance_h': 0.0006,
                                                       'phase_series_resistance_ohm': 0.08,
                                                       'upper_bus_capacitance_f': 0.00068,
                                                       'lower_bus_capacitance_f': 0.00068,
                                                       'efficiency': 0.98,
                                                       'load_model': 'constant_power',
                                                       'modulation_limit': 0.96,
                                                       'minimum_effective_pulse_s': 0.0,
                                                       'deadtime_s': 1e-07},
                                       'firmware': {'__type__': 'ViennaFirmwareConfig',
                                                    'current_loop_rate_hz': 50000.0,
                                                    'reference_rate_hz': 25000.0,
                                                    'voltage_loop_rate_hz': 10000.0,
                                                    'balance_loop_rate_hz': 10000.0,
                                                    'current_computation_delay_s': 2e-06,
                                                    'pwm_update_delay_s': 7e-06,
                                                    'reference_update_delay_s': 2e-05,
                                                    'voltage_computation_delay_s': 4e-06,
                                                    'balance_injection_limit': 0.08,
                                                    'midpoint_current_gain_a_per_pu': 30.0,
                                                    'third_harmonic_injection_enabled': True,
                                                    'inductor_voltage_drop_feedforward_enabled': True},
                                       'current_controller': {'__type__': 'PIControllerConfig',
                                                              'kp': 0.02,
                                                              'ti_s': 0.00025,
                                                              'sample_time_s': 2e-05,
                                                              'output_min': -0.45,
                                                              'output_max': 0.45},
                                       'voltage_controller': {'__type__': 'PIControllerConfig',
                                                              'kp': 2e-05,
                                                              'ti_s': 0.08,
                                                              'sample_time_s': 0.0001,
                                                              'output_min': 0.0,
                                                              'output_max': 0.3},
                                       'balance_controller': {'__type__': 'PIControllerConfig',
                                                              'kp': 0.001,
                                                              'ti_s': 0.02,
                                                              'sample_time_s': 0.0001,
                                                              'output_min': -0.08,
                                                              'output_max': 0.08},
                                       'phase_current_sense': {'__type__': 'ExternalSenseConfig',
                                                               'name': 'Vienna phase current',
                                                               'front_end_gain_v_per_unit': 0.03,
                                                               'amplifier_gain': 1.0,
                                                               'amplifier_bandwidth_hz': 1500000.0,
                                                               'source_resistance_ohm': 0.0,
                                                               'shunt_capacitance_f': 0.0,
                                                               'output_resistance_ohm': 220.0,
                                                               'adc_capacitance_f': 2e-09,
                                                               'second_resistance_ohm': 0.0,
                                                               'second_capacitance_f': 0.0,
                                                               'normalize_to_engineering_units': True,
                                                               'adc_vref_v': 3.3,
                                                               'adc_bits': 12,
                                                               'timing': {'__type__': 'ADCTimingConfig',
                                                                          'sample_rate_hz': 50000.0,
                                                                          'adc_clock_hz': 60000000.0,
                                                                          'acquisition_time_s': 3e-07,
                                                                          'conversion_cycles': 13.0,
                                                                          'soc_count': 1,
                                                                          'soc_spacing_s': 0.0,
                                                                          'recursive_previous_weight': 0.0,
                                                                          'computation_delay_s': 0.0,
                                                                          'pwm_update_delay_s': 0.0,
                                                                          'include_zero_order_hold': True,
                                                                          'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                             'alpha': 1.0}}},
                                       'phase_voltage_sense': {'__type__': 'ExternalSenseConfig',
                                                               'name': 'Vienna phase voltage',
                                                               'front_end_gain_v_per_unit': 0.004,
                                                               'amplifier_gain': 1.0,
                                                               'amplifier_bandwidth_hz': 1500000.0,
                                                               'source_resistance_ohm': 0.0,
                                                               'shunt_capacitance_f': 0.0,
                                                               'output_resistance_ohm': 220.0,
                                                               'adc_capacitance_f': 2e-09,
                                                               'second_resistance_ohm': 0.0,
                                                               'second_capacitance_f': 0.0,
                                                               'normalize_to_engineering_units': True,
                                                               'adc_vref_v': 3.3,
                                                               'adc_bits': 12,
                                                               'timing': {'__type__': 'ADCTimingConfig',
                                                                          'sample_rate_hz': 50000.0,
                                                                          'adc_clock_hz': 60000000.0,
                                                                          'acquisition_time_s': 3e-07,
                                                                          'conversion_cycles': 13.0,
                                                                          'soc_count': 1,
                                                                          'soc_spacing_s': 0.0,
                                                                          'recursive_previous_weight': 0.0,
                                                                          'computation_delay_s': 0.0,
                                                                          'pwm_update_delay_s': 0.0,
                                                                          'include_zero_order_hold': True,
                                                                          'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                             'alpha': 1.0}}},
                                       'split_bus_sense': {'__type__': 'ExternalSenseConfig',
                                                           'name': 'Vienna split bus voltage',
                                                           'front_end_gain_v_per_unit': 0.006384676775738229,
                                                           'amplifier_gain': 1.0,
                                                           'amplifier_bandwidth_hz': 1000000.0,
                                                           'source_resistance_ohm': 1589.7845171588187,
                                                           'shunt_capacitance_f': 1e-09,
                                                           'output_resistance_ohm': 220.0,
                                                           'adc_capacitance_f': 2e-09,
                                                           'second_resistance_ohm': 0.0,
                                                           'second_capacitance_f': 0.0,
                                                           'normalize_to_engineering_units': True,
                                                           'adc_vref_v': 3.3,
                                                           'adc_bits': 12,
                                                           'timing': {'__type__': 'ADCTimingConfig',
                                                                      'sample_rate_hz': 10000.0,
                                                                      'adc_clock_hz': 60000000.0,
                                                                      'acquisition_time_s': 3e-07,
                                                                      'conversion_cycles': 13.0,
                                                                      'soc_count': 1,
                                                                      'soc_spacing_s': 0.0,
                                                                      'recursive_previous_weight': 0.0,
                                                                      'computation_delay_s': 0.0,
                                                                      'pwm_update_delay_s': 0.0,
                                                                      'include_zero_order_hold': True,
                                                                      'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                         'alpha': 1.0}}},
                                       'frequency_start_hz': 0.5,
                                       'frequency_stop_hz': 20000.0,
                                       'frequency_points': 120,
                                       'waveform_line_cycles': 3,
                                       'waveform_integration_rate_hz': 200000.0,
                                       'switching_cycles': 1,
                                       'switching_samples_per_cycle': 100,
                                       'switching_line_angle_deg': 30.0,
                                       'initial_midpoint_imbalance_v': 4.0,
                                       'phase_current_gain_scale': [1.0, 1.0, 1.0],
                                       'phase_current_offset_a': [0.0, 0.0, 0.0],
                                       'phase_voltage_gain_scale': [1.0, 1.0, 1.0],
                                       'phase_voltage_offset_v': [0.0, 0.0, 0.0],
                                       'split_bus_gain_scale': [1.0, 1.0],
                                       'split_bus_offset_v': [0.0, 0.0]},
                            'mode': 'roundtrip',
                            'filename': 'engineering/vienna-session.json'}},
               {'id': 'engineering.vienna.exact_controller',
                'title': '导入精确控制器',
                'request': {'action': 'engineering.vienna.exact_controller',
                            'config': {'__type__': 'ViennaControlLabConfig',
                                       'power_stage': {'__type__': 'ViennaPowerStageConfig',
                                                       'line_line_rms_v': 400.0,
                                                       'line_frequency_hz': 50.0,
                                                       'bus_voltage_v': 700.0,
                                                       'output_power_w': 10000.0,
                                                       'switching_frequency_hz': 65000.0,
                                                       'boost_inductance_h': 0.0006,
                                                       'phase_series_resistance_ohm': 0.08,
                                                       'upper_bus_capacitance_f': 0.00068,
                                                       'lower_bus_capacitance_f': 0.00068,
                                                       'efficiency': 0.98,
                                                       'load_model': 'constant_power',
                                                       'modulation_limit': 0.96,
                                                       'minimum_effective_pulse_s': 0.0,
                                                       'deadtime_s': 1e-07},
                                       'firmware': {'__type__': 'ViennaFirmwareConfig',
                                                    'current_loop_rate_hz': 50000.0,
                                                    'reference_rate_hz': 25000.0,
                                                    'voltage_loop_rate_hz': 10000.0,
                                                    'balance_loop_rate_hz': 10000.0,
                                                    'current_computation_delay_s': 2e-06,
                                                    'pwm_update_delay_s': 7e-06,
                                                    'reference_update_delay_s': 2e-05,
                                                    'voltage_computation_delay_s': 4e-06,
                                                    'balance_injection_limit': 0.08,
                                                    'midpoint_current_gain_a_per_pu': 30.0,
                                                    'third_harmonic_injection_enabled': True,
                                                    'inductor_voltage_drop_feedforward_enabled': True},
                                       'current_controller': {'__type__': 'PIControllerConfig',
                                                              'kp': 0.02,
                                                              'ti_s': 0.00025,
                                                              'sample_time_s': 2e-05,
                                                              'output_min': -0.45,
                                                              'output_max': 0.45},
                                       'voltage_controller': {'__type__': 'PIControllerConfig',
                                                              'kp': 2e-05,
                                                              'ti_s': 0.08,
                                                              'sample_time_s': 0.0001,
                                                              'output_min': 0.0,
                                                              'output_max': 0.3},
                                       'balance_controller': {'__type__': 'PIControllerConfig',
                                                              'kp': 0.001,
                                                              'ti_s': 0.02,
                                                              'sample_time_s': 0.0001,
                                                              'output_min': -0.08,
                                                              'output_max': 0.08},
                                       'phase_current_sense': {'__type__': 'ExternalSenseConfig',
                                                               'name': 'Vienna phase current',
                                                               'front_end_gain_v_per_unit': 0.03,
                                                               'amplifier_gain': 1.0,
                                                               'amplifier_bandwidth_hz': 1500000.0,
                                                               'source_resistance_ohm': 0.0,
                                                               'shunt_capacitance_f': 0.0,
                                                               'output_resistance_ohm': 220.0,
                                                               'adc_capacitance_f': 2e-09,
                                                               'second_resistance_ohm': 0.0,
                                                               'second_capacitance_f': 0.0,
                                                               'normalize_to_engineering_units': True,
                                                               'adc_vref_v': 3.3,
                                                               'adc_bits': 12,
                                                               'timing': {'__type__': 'ADCTimingConfig',
                                                                          'sample_rate_hz': 50000.0,
                                                                          'adc_clock_hz': 60000000.0,
                                                                          'acquisition_time_s': 3e-07,
                                                                          'conversion_cycles': 13.0,
                                                                          'soc_count': 1,
                                                                          'soc_spacing_s': 0.0,
                                                                          'recursive_previous_weight': 0.0,
                                                                          'computation_delay_s': 0.0,
                                                                          'pwm_update_delay_s': 0.0,
                                                                          'include_zero_order_hold': True,
                                                                          'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                             'alpha': 1.0}}},
                                       'phase_voltage_sense': {'__type__': 'ExternalSenseConfig',
                                                               'name': 'Vienna phase voltage',
                                                               'front_end_gain_v_per_unit': 0.004,
                                                               'amplifier_gain': 1.0,
                                                               'amplifier_bandwidth_hz': 1500000.0,
                                                               'source_resistance_ohm': 0.0,
                                                               'shunt_capacitance_f': 0.0,
                                                               'output_resistance_ohm': 220.0,
                                                               'adc_capacitance_f': 2e-09,
                                                               'second_resistance_ohm': 0.0,
                                                               'second_capacitance_f': 0.0,
                                                               'normalize_to_engineering_units': True,
                                                               'adc_vref_v': 3.3,
                                                               'adc_bits': 12,
                                                               'timing': {'__type__': 'ADCTimingConfig',
                                                                          'sample_rate_hz': 50000.0,
                                                                          'adc_clock_hz': 60000000.0,
                                                                          'acquisition_time_s': 3e-07,
                                                                          'conversion_cycles': 13.0,
                                                                          'soc_count': 1,
                                                                          'soc_spacing_s': 0.0,
                                                                          'recursive_previous_weight': 0.0,
                                                                          'computation_delay_s': 0.0,
                                                                          'pwm_update_delay_s': 0.0,
                                                                          'include_zero_order_hold': True,
                                                                          'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                             'alpha': 1.0}}},
                                       'split_bus_sense': {'__type__': 'ExternalSenseConfig',
                                                           'name': 'Vienna split bus voltage',
                                                           'front_end_gain_v_per_unit': 0.006384676775738229,
                                                           'amplifier_gain': 1.0,
                                                           'amplifier_bandwidth_hz': 1000000.0,
                                                           'source_resistance_ohm': 1589.7845171588187,
                                                           'shunt_capacitance_f': 1e-09,
                                                           'output_resistance_ohm': 220.0,
                                                           'adc_capacitance_f': 2e-09,
                                                           'second_resistance_ohm': 0.0,
                                                           'second_capacitance_f': 0.0,
                                                           'normalize_to_engineering_units': True,
                                                           'adc_vref_v': 3.3,
                                                           'adc_bits': 12,
                                                           'timing': {'__type__': 'ADCTimingConfig',
                                                                      'sample_rate_hz': 10000.0,
                                                                      'adc_clock_hz': 60000000.0,
                                                                      'acquisition_time_s': 3e-07,
                                                                      'conversion_cycles': 13.0,
                                                                      'soc_count': 1,
                                                                      'soc_spacing_s': 0.0,
                                                                      'recursive_previous_weight': 0.0,
                                                                      'computation_delay_s': 0.0,
                                                                      'pwm_update_delay_s': 0.0,
                                                                      'include_zero_order_hold': True,
                                                                      'digital_filter': {'__type__': 'DigitalFilterConfig',
                                                                                         'alpha': 1.0}}},
                                       'frequency_start_hz': 0.5,
                                       'frequency_stop_hz': 20000.0,
                                       'frequency_points': 120,
                                       'waveform_line_cycles': 3,
                                       'waveform_integration_rate_hz': 200000.0,
                                       'switching_cycles': 1,
                                       'switching_samples_per_cycle': 100,
                                       'switching_line_angle_deg': 30.0,
                                       'initial_midpoint_imbalance_v': 4.0,
                                       'phase_current_gain_scale': [1.0, 1.0, 1.0],
                                       'phase_current_offset_a': [0.0, 0.0, 0.0],
                                       'phase_voltage_gain_scale': [1.0, 1.0, 1.0],
                                       'phase_voltage_offset_v': [0.0, 0.0, 0.0],
                                       'split_bus_gain_scale': [1.0, 1.0],
                                       'split_bus_offset_v': [0.0, 0.0]},
                            'loop': 'current',
                            'numerator': [0.020800000000000003, -0.0192],
                            'denominator': [1.0, -1.0],
                            'sample_time_s': 2e-05}}]},
 {'id': 'engineering-llc-loop',
  'title': 'LLC 数字控制与会话',
  'description': '重新求解工作点及线性化；会话历史响应不会替代重算。',
  'actions': ['engineering.llc.analysis', 'engineering.llc.session'],
  'examples': [{'id': 'engineering.llc.analysis',
                'title': 'LLC 数字环路',
                'request': {'action': 'engineering.llc.analysis',
                            'spec': {'__type__': 'LLCDesignSpec',
                                     'vbus_nom_v': 400.0,
                                     'vbus_min_normal_v': 360.0,
                                     'vbus_max_v': 420.0,
                                     'vbus_hold_end_v': 300.0,
                                     'vout_v': 53.0,
                                     'pout_w': 3000.0,
                                     'efficiency_assumption': 0.96,
                                     'primary_topology': 'FULL_BRIDGE',
                                     'secondary_topology': 'FULL_BRIDGE_SR',
                                     'magnetics_mode': 'SEPARATE',
                                     'integrated_inductance_source': 'INDUCTANCE_MATRIX',
                                     'integrated_characterized_primary_turns': None,
                                     'integrated_characterized_secondary_turns': None,
                                     'integrated_characterized_core': '',
                                     'integrated_minimum_insulation_m': 0.0002,
                                     'integrated_geometry_tolerance': 0.35,
                                     'integrated_interwinding_gap_m': 0.0002,
                                     'integrated_interlayer_gap_m': 5e-05,
                                     'integrated_lp_h': None,
                                     'integrated_ls_h': None,
                                     'integrated_mutual_h': None,
                                     'integrated_lshort_h': None,
                                     'integrated_measurement_frequency_hz': 100000.0,
                                     'integrated_measurement_note': '',
                                     'integrated_target_lr_h': None,
                                     'integrated_target_tolerance': 0.1,
                                     'parameter_mode': 'AUTO_DESIGN',
                                     'resonant_frequency_hz': 100000.0,
                                     'minimum_frequency_hz': 60000.0,
                                     'maximum_frequency_hz': 180000.0,
                                     'ln_ratio': 5.0,
                                     'q_full_load': 0.35,
                                     'primary_turns': 30,
                                     'secondary_turns': 4,
                                     'user_lr_h': None,
                                     'user_cr_f': None,
                                     'user_lm_h': None,
                                     'rectifier_equivalent_drop_v': 0.4,
                                     'bus_capacitance_f': 0.0018,
                                     'requested_hold_time_s': 0.02,
                                     'output_capacitance_f': 0.0015,
                                     'output_cap_esr_ohm': 0.0015,
                                     'output_ripple_limit_vpp': 0.5,
                                     'resonant_cap_esr_ohm': 0.004,
                                     'resonant_cap_voltage_rating_v': 1000.0,
                                     'resonant_cap_rms_current_rating_a': 30.0,
                                     'primary_device': 'REF_650V_SIC_45M',
                                     'primary_parallel_devices': 1,
                                     'primary_deadtime_s': 2e-07,
                                     'primary_zvs_margin_required': 1.2,
                                     'primary_turnoff_current_factor': 1.2,
                                     'sr_device': 'REF_100V_SI_1P8M',
                                     'sr_parallel_devices_per_position': 2,
                                     'sr_deadtime_s': 1e-07,
                                     'sr_turnoff_advance_s': 3e-08,
                                     'sr_coss_dissipation_factor': 0.35,
                                     'sr_turnon_delay_s': 6e-08,
                                     'sr_driver_propagation_s': 3e-08,
                                     'sr_turnoff_propagation_s': 3e-08,
                                     'sr_blanking_s': 4e-08,
                                     'sr_timing_guard_s': 2e-08,
                                     'sr_reverse_current_limit_a': 0.5,
                                     'ambient_temperature_c': 45.0,
                                     'primary_junction_temperature_c': 100.0,
                                     'sr_junction_temperature_c': 100.0,
                                     'winding_temperature_c': 100.0,
                                     'transformer_rth_k_per_w': 5.0,
                                     'resonant_inductor_rth_k_per_w': 6.0,
                                     'magnetic_thermal_max_iterations': 12,
                                     'magnetic_thermal_tolerance_c': 0.25,
                                     'magnetic_waveform_samples': 2048,
                                     'magnetic_hotspot_limit_c': 130.0,
                                     'magnetic_candidate_full_evaluation_limit': 32,
                                     'litz_strand_copper_diameter_m': 0.0001,
                                     'litz_strand_outer_diameter_m': 0.000112,
                                     'litz_packing_factor': 0.55,
                                     'litz_current_density_target_a_per_mm2': 5.0,
                                     'litz_current_density_max_a_per_mm2': 6.0,
                                     'transformer_winding_layout': 'P/2-S-P/2',
                                     'transformer_winding_type': 'litz',
                                     'transformer_core_families': ['PQ', 'EE', 'EC', 'EER', 'ETD'],
                                     'resonant_inductor_core_families': ['PQ', 'EE', 'EC', 'EER', 'ETD'],
                                     'transformer_max_fill_factor': 0.6,
                                     'transformer_max_b_t': 0.2,
                                     'transformer_max_gap_mm': 4.0,
                                     'transformer_insulation_area_mm2': 28.0,
                                     'resonant_inductor_max_layers': 2,
                                     'resonant_inductor_max_fill_factor': 0.55,
                                     'resonant_inductor_max_b_t': 0.22,
                                     'resonant_inductor_max_gap_mm': 3.0,
                                     'litz_max_harmonic': 15,
                                     'litz_transposition_quality': 0.9,
                                     'litz_sub_bundle_coupling_factor': 0.12,
                                     'winding_termination_resistance_fraction': 0.03,
                                     'litz_proximity_correction': 1.0,
                                     'transformer_proximity_severity': 1.0,
                                     'inductor_proximity_severity': 1.0,
                                     'include_gap_fringing_loss': True,
                                     'gap_to_winding_distance_mm': 3.0,
                                     'gap_fringing_calibration': 1.0,
                                     'minimum_inductive_angle_deg': 3.0,
                                     'primary_voltage_derating': 0.8,
                                     'sr_voltage_overshoot_factor': 1.35,
                                     'sr_voltage_derating': 0.8,
                                     'capacitor_voltage_derating': 0.8,
                                     'minimum_modeled_load_fraction': 0.1},
                            'controller': {'__type__': 'PIControllerConfig',
                                           'kp': 0.01,
                                           'ti_s': 0.001,
                                           'sample_time_s': 2e-05,
                                           'output_min': 0.0,
                                           'output_max': 1.0},
                            'small_signal': {'vbus_v': 380.0, 'load_fraction': 0.85, 'sample_time_s': 2e-05},
                            'frequency_grid': {'start_hz': 1.0, 'stop_hz': 10000.0, 'points': 120}}},
               {'id': 'engineering.llc.session',
                'title': '保存重开并重算',
                'request': {'action': 'engineering.llc.session',
                            'spec': {'__type__': 'LLCDesignSpec',
                                     'vbus_nom_v': 400.0,
                                     'vbus_min_normal_v': 360.0,
                                     'vbus_max_v': 420.0,
                                     'vbus_hold_end_v': 300.0,
                                     'vout_v': 53.0,
                                     'pout_w': 3000.0,
                                     'efficiency_assumption': 0.96,
                                     'primary_topology': 'FULL_BRIDGE',
                                     'secondary_topology': 'FULL_BRIDGE_SR',
                                     'magnetics_mode': 'SEPARATE',
                                     'integrated_inductance_source': 'INDUCTANCE_MATRIX',
                                     'integrated_characterized_primary_turns': None,
                                     'integrated_characterized_secondary_turns': None,
                                     'integrated_characterized_core': '',
                                     'integrated_minimum_insulation_m': 0.0002,
                                     'integrated_geometry_tolerance': 0.35,
                                     'integrated_interwinding_gap_m': 0.0002,
                                     'integrated_interlayer_gap_m': 5e-05,
                                     'integrated_lp_h': None,
                                     'integrated_ls_h': None,
                                     'integrated_mutual_h': None,
                                     'integrated_lshort_h': None,
                                     'integrated_measurement_frequency_hz': 100000.0,
                                     'integrated_measurement_note': '',
                                     'integrated_target_lr_h': None,
                                     'integrated_target_tolerance': 0.1,
                                     'parameter_mode': 'AUTO_DESIGN',
                                     'resonant_frequency_hz': 100000.0,
                                     'minimum_frequency_hz': 60000.0,
                                     'maximum_frequency_hz': 180000.0,
                                     'ln_ratio': 5.0,
                                     'q_full_load': 0.35,
                                     'primary_turns': 30,
                                     'secondary_turns': 4,
                                     'user_lr_h': None,
                                     'user_cr_f': None,
                                     'user_lm_h': None,
                                     'rectifier_equivalent_drop_v': 0.4,
                                     'bus_capacitance_f': 0.0018,
                                     'requested_hold_time_s': 0.02,
                                     'output_capacitance_f': 0.0015,
                                     'output_cap_esr_ohm': 0.0015,
                                     'output_ripple_limit_vpp': 0.5,
                                     'resonant_cap_esr_ohm': 0.004,
                                     'resonant_cap_voltage_rating_v': 1000.0,
                                     'resonant_cap_rms_current_rating_a': 30.0,
                                     'primary_device': 'REF_650V_SIC_45M',
                                     'primary_parallel_devices': 1,
                                     'primary_deadtime_s': 2e-07,
                                     'primary_zvs_margin_required': 1.2,
                                     'primary_turnoff_current_factor': 1.2,
                                     'sr_device': 'REF_100V_SI_1P8M',
                                     'sr_parallel_devices_per_position': 2,
                                     'sr_deadtime_s': 1e-07,
                                     'sr_turnoff_advance_s': 3e-08,
                                     'sr_coss_dissipation_factor': 0.35,
                                     'sr_turnon_delay_s': 6e-08,
                                     'sr_driver_propagation_s': 3e-08,
                                     'sr_turnoff_propagation_s': 3e-08,
                                     'sr_blanking_s': 4e-08,
                                     'sr_timing_guard_s': 2e-08,
                                     'sr_reverse_current_limit_a': 0.5,
                                     'ambient_temperature_c': 45.0,
                                     'primary_junction_temperature_c': 100.0,
                                     'sr_junction_temperature_c': 100.0,
                                     'winding_temperature_c': 100.0,
                                     'transformer_rth_k_per_w': 5.0,
                                     'resonant_inductor_rth_k_per_w': 6.0,
                                     'magnetic_thermal_max_iterations': 12,
                                     'magnetic_thermal_tolerance_c': 0.25,
                                     'magnetic_waveform_samples': 2048,
                                     'magnetic_hotspot_limit_c': 130.0,
                                     'magnetic_candidate_full_evaluation_limit': 32,
                                     'litz_strand_copper_diameter_m': 0.0001,
                                     'litz_strand_outer_diameter_m': 0.000112,
                                     'litz_packing_factor': 0.55,
                                     'litz_current_density_target_a_per_mm2': 5.0,
                                     'litz_current_density_max_a_per_mm2': 6.0,
                                     'transformer_winding_layout': 'P/2-S-P/2',
                                     'transformer_winding_type': 'litz',
                                     'transformer_core_families': ['PQ', 'EE', 'EC', 'EER', 'ETD'],
                                     'resonant_inductor_core_families': ['PQ', 'EE', 'EC', 'EER', 'ETD'],
                                     'transformer_max_fill_factor': 0.6,
                                     'transformer_max_b_t': 0.2,
                                     'transformer_max_gap_mm': 4.0,
                                     'transformer_insulation_area_mm2': 28.0,
                                     'resonant_inductor_max_layers': 2,
                                     'resonant_inductor_max_fill_factor': 0.55,
                                     'resonant_inductor_max_b_t': 0.22,
                                     'resonant_inductor_max_gap_mm': 3.0,
                                     'litz_max_harmonic': 15,
                                     'litz_transposition_quality': 0.9,
                                     'litz_sub_bundle_coupling_factor': 0.12,
                                     'winding_termination_resistance_fraction': 0.03,
                                     'litz_proximity_correction': 1.0,
                                     'transformer_proximity_severity': 1.0,
                                     'inductor_proximity_severity': 1.0,
                                     'include_gap_fringing_loss': True,
                                     'gap_to_winding_distance_mm': 3.0,
                                     'gap_fringing_calibration': 1.0,
                                     'minimum_inductive_angle_deg': 3.0,
                                     'primary_voltage_derating': 0.8,
                                     'sr_voltage_overshoot_factor': 1.35,
                                     'sr_voltage_derating': 0.8,
                                     'capacitor_voltage_derating': 0.8,
                                     'minimum_modeled_load_fraction': 0.1},
                            'controller': {'__type__': 'PIControllerConfig',
                                           'kp': 0.01,
                                           'ti_s': 0.001,
                                           'sample_time_s': 2e-05,
                                           'output_min': 0.0,
                                           'output_max': 1.0},
                            'small_signal': {'vbus_v': 380.0, 'load_fraction': 0.85, 'sample_time_s': 2e-05},
                            'frequency_grid': {'start_hz': 1.0, 'stop_hz': 10000.0, 'points': 120},
                            'mode': 'roundtrip',
                            'filename': 'engineering/llc-session.json'}}]},
 {'id': 'engineering-runtime',
  'title': '数字执行运行时',
  'description': 'ADC、精确 H(z)、FM 与调度器。闭环示例为一阶替代模型；不调用 ngspice/gcc。',
  'actions': ['engineering.runtime.sampler',
              'engineering.runtime.transfer',
              'engineering.runtime.fm',
              'engineering.runtime.fm_lut',
              'engineering.runtime.closed_loop'],
  'examples': [{'id': 'engineering.runtime.sampler',
                'title': 'ADC 采样量化与延迟',
                'request': {'action': 'engineering.runtime.sampler',
                            'config': {'sample_rate_hz': 50000.0,
                                       'adc_bits': 12,
                                       'gain': 0.01,
                                       'delay_samples': 1},
                            'values': [0.0, 50.0, 100.0, 200.0, 300.0]}},
               {'id': 'engineering.runtime.transfer',
                'title': '逐样本 H(z)',
                'request': {'action': 'engineering.runtime.transfer',
                            'transfer': {'b': [0.1, 0.05], 'a': [1.0, -0.8], 'sample_rate_hz': 50000.0},
                            'limits': {'minimum': -1.0, 'maximum': 1.0},
                            'values': [0.0, 1.0, 1.0, 0.0, -0.5]}},
               {'id': 'engineering.runtime.fm',
                'title': '线性调频与计数器',
                'request': {'action': 'engineering.runtime.fm',
                            'config': {'mode': 'linear_fm', 'count_mode': 'up_down', 'quantize_tbprd': True},
                            'values': [-0.2, 0.0, 0.2, 2.0]}},
               {'id': 'engineering.runtime.fm_lut',
                'title': 'PCMD 查表调频',
                'request': {'action': 'engineering.runtime.fm_lut',
                            'config': {'pcmd': [0.0, 0.5, 1.0],
                                       'values': [240.0, 600.0, 857.0],
                                       'command_bias_pu': 0.5,
                                       'count_mode': 'up_down',
                                       'values_are_tbprd': True},
                            'values': [-0.2, 0.0, 0.2, 0.8]}},
               {'id': 'engineering.runtime.closed_loop',
                'title': '调度器替代模型验证',
                'request': {'action': 'engineering.runtime.closed_loop',
                            'plant': {'nominal_output_v': 53.0,
                                      'nominal_frequency_hz': 100000.0,
                                      'time_constant_s': 0.0008},
                            'controller': {'b': [0.01, -0.009], 'a': [1.0, -1.0], 'sample_rate_hz': 50000.0},
                            'sampler': {'sample_rate_hz': 50000.0},
                            'timing': {'duration_s': 0.01},
                            'scenario': {'reference_v': {'initial': 53.0,
                                                         'step_time_s': 0.004,
                                                         'final': 54.0}}}}]},
 {'id': 'engineering-guided',
  'title': '引导建模、专家分析与候选应用',
  'description': 'LLC/TTPL定义生成真实专家模型；保存重开重算。候选独立生成且需显式Apply；来源变化拒绝过期候选，条件候选需明确接受。专家会话同时可由engineering.llc/ttpl.session读取。',
  'actions': ['engineering.guided.review',
              'engineering.guided.analyze',
              'engineering.guided.candidate',
              'engineering.guided.apply',
              'engineering.guided.session'],
  'examples': [{'id': 'engineering.guided.review',
                'title': 'LLC 系统定义检查',
                'request': {'action': 'engineering.guided.review',
                            'definition': {'__type__': 'ControlSystemDefinition',
                                           'topology': 'llc',
                                           'plant_source': 'analytical',
                                           'architecture': 'llc_fm_voltage',
                                           'llc_stage': {'__type__': 'LLCStageDefinition',
                                                         'vbus_min_v': 360.0,
                                                         'vbus_nom_v': 400.0,
                                                         'vbus_max_v': 420.0,
                                                         'vout_v': 53.0,
                                                         'pout_w': 3000.0,
                                                         'resonant_frequency_hz': 100000.0,
                                                         'minimum_frequency_hz': 60000.0,
                                                         'maximum_frequency_hz': 180000.0,
                                                         'ln_ratio': 5.0,
                                                         'q_full_load': 0.35,
                                                         'primary_turns': 30,
                                                         'secondary_turns': 4},
                                           'ttpl_stage': None,
                                           'sensors': [{'__type__': 'SensorDefinition',
                                                        'name': 'LLC output voltage',
                                                        'front_end_gain_v_per_unit': 0.01,
                                                        'amplifier_gain': 1.0,
                                                        'amplifier_bandwidth_hz': 1000000.0,
                                                        'source_resistance_ohm': 0.0,
                                                        'source_capacitance_f': 0.0,
                                                        'adc_series_resistance_ohm': 220.0,
                                                        'adc_shunt_capacitance_f': 2e-09,
                                                        'digital_filter_alpha': 1.0,
                                                        'sample_rate_hz': 50000.0,
                                                        'divider_upper_ohm': 0.0,
                                                        'divider_lower_ohm': 0.0}],
                                           'adc': {'__type__': 'ADCDefinition',
                                                   'vref_v': 3.3,
                                                   'bits': 12,
                                                   'clock_hz': 60000000.0,
                                                   'acquisition_time_s': 3e-07,
                                                   'conversion_cycles': 13.0,
                                                   'soc_count': 1,
                                                   'soc_spacing_s': 0.0,
                                                   'recursive_previous_weight': 0.0},
                                           'modulator': {'__type__': 'ModulatorDefinition',
                                                         'kind': 'FM/TBPRD',
                                                         'switching_frequency_hz': 100000.0,
                                                         'timer_clock_hz': 120000000.0,
                                                         'count_mode': 'up_down',
                                                         'duty_min': 0.01,
                                                         'duty_max': 0.98,
                                                         'minimum_pulse_s': 0.0,
                                                         'deadtime_s': 1e-07},
                                           'timing': {'__type__': 'TimingDefinition',
                                                      'computation_delay_s': 1e-06,
                                                      'pwm_update_delay_s': 0.0,
                                                      'include_zero_order_hold': True},
                                           'controller': {'__type__': 'ControllerIntent',
                                                          'structure': 'PI',
                                                          'design_mode': 'manual',
                                                          'target_crossover_hz': None,
                                                          'target_phase_margin_deg': None,
                                                          'minimum_gain_margin_db': None,
                                                          'maximum_sensitivity': None,
                                                          'maximum_switching_loop_gain_db': None,
                                                          'source': 'existing_workspace_baseline'},
                                           'schema_version': '1.0'}}},
               {'id': 'engineering.guided.analyze.llc',
                'title': 'LLC 定义驱动真实专家分析',
                'request': {'action': 'engineering.guided.analyze',
                            'definition': {'__type__': 'ControlSystemDefinition',
                                           'topology': 'llc',
                                           'plant_source': 'analytical',
                                           'architecture': 'llc_fm_voltage',
                                           'llc_stage': {'__type__': 'LLCStageDefinition',
                                                         'vbus_min_v': 360.0,
                                                         'vbus_nom_v': 400.0,
                                                         'vbus_max_v': 420.0,
                                                         'vout_v': 53.0,
                                                         'pout_w': 3000.0,
                                                         'resonant_frequency_hz': 100000.0,
                                                         'minimum_frequency_hz': 60000.0,
                                                         'maximum_frequency_hz': 180000.0,
                                                         'ln_ratio': 5.0,
                                                         'q_full_load': 0.35,
                                                         'primary_turns': 30,
                                                         'secondary_turns': 4},
                                           'ttpl_stage': None,
                                           'sensors': [{'__type__': 'SensorDefinition',
                                                        'name': 'LLC output voltage',
                                                        'front_end_gain_v_per_unit': 0.01,
                                                        'amplifier_gain': 1.0,
                                                        'amplifier_bandwidth_hz': 1000000.0,
                                                        'source_resistance_ohm': 0.0,
                                                        'source_capacitance_f': 0.0,
                                                        'adc_series_resistance_ohm': 220.0,
                                                        'adc_shunt_capacitance_f': 2e-09,
                                                        'digital_filter_alpha': 1.0,
                                                        'sample_rate_hz': 50000.0,
                                                        'divider_upper_ohm': 0.0,
                                                        'divider_lower_ohm': 0.0}],
                                           'adc': {'__type__': 'ADCDefinition',
                                                   'vref_v': 3.3,
                                                   'bits': 12,
                                                   'clock_hz': 60000000.0,
                                                   'acquisition_time_s': 3e-07,
                                                   'conversion_cycles': 13.0,
                                                   'soc_count': 1,
                                                   'soc_spacing_s': 0.0,
                                                   'recursive_previous_weight': 0.0},
                                           'modulator': {'__type__': 'ModulatorDefinition',
                                                         'kind': 'FM/TBPRD',
                                                         'switching_frequency_hz': 100000.0,
                                                         'timer_clock_hz': 120000000.0,
                                                         'count_mode': 'up_down',
                                                         'duty_min': 0.01,
                                                         'duty_max': 0.98,
                                                         'minimum_pulse_s': 0.0,
                                                         'deadtime_s': 1e-07},
                                           'timing': {'__type__': 'TimingDefinition',
                                                      'computation_delay_s': 1e-06,
                                                      'pwm_update_delay_s': 0.0,
                                                      'include_zero_order_hold': True},
                                           'controller': {'__type__': 'ControllerIntent',
                                                          'structure': 'PI',
                                                          'design_mode': 'manual',
                                                          'target_crossover_hz': None,
                                                          'target_phase_margin_deg': None,
                                                          'minimum_gain_margin_db': None,
                                                          'maximum_sensitivity': None,
                                                          'maximum_switching_loop_gain_db': None,
                                                          'source': 'existing_workspace_baseline'},
                                           'schema_version': '1.0'},
                            'expert': {'frequency_grid': {'start_hz': 1.0,
                                                          'stop_hz': 24000.0,
                                                          'points': 1600}}}},
               {'id': 'engineering.guided.candidate.llc',
                'title': 'LLC 生成候选（不应用）',
                'request': {'action': 'engineering.guided.candidate',
                            'definition': {'__type__': 'ControlSystemDefinition',
                                           'topology': 'llc',
                                           'plant_source': 'analytical',
                                           'architecture': 'llc_fm_voltage',
                                           'llc_stage': {'__type__': 'LLCStageDefinition',
                                                         'vbus_min_v': 360.0,
                                                         'vbus_nom_v': 400.0,
                                                         'vbus_max_v': 420.0,
                                                         'vout_v': 53.0,
                                                         'pout_w': 3000.0,
                                                         'resonant_frequency_hz': 100000.0,
                                                         'minimum_frequency_hz': 60000.0,
                                                         'maximum_frequency_hz': 180000.0,
                                                         'ln_ratio': 5.0,
                                                         'q_full_load': 0.35,
                                                         'primary_turns': 30,
                                                         'secondary_turns': 4},
                                           'ttpl_stage': None,
                                           'sensors': [{'__type__': 'SensorDefinition',
                                                        'name': 'LLC output voltage',
                                                        'front_end_gain_v_per_unit': 0.01,
                                                        'amplifier_gain': 1.0,
                                                        'amplifier_bandwidth_hz': 1000000.0,
                                                        'source_resistance_ohm': 0.0,
                                                        'source_capacitance_f': 0.0,
                                                        'adc_series_resistance_ohm': 220.0,
                                                        'adc_shunt_capacitance_f': 2e-09,
                                                        'digital_filter_alpha': 1.0,
                                                        'sample_rate_hz': 50000.0,
                                                        'divider_upper_ohm': 0.0,
                                                        'divider_lower_ohm': 0.0}],
                                           'adc': {'__type__': 'ADCDefinition',
                                                   'vref_v': 3.3,
                                                   'bits': 12,
                                                   'clock_hz': 60000000.0,
                                                   'acquisition_time_s': 3e-07,
                                                   'conversion_cycles': 13.0,
                                                   'soc_count': 1,
                                                   'soc_spacing_s': 0.0,
                                                   'recursive_previous_weight': 0.0},
                                           'modulator': {'__type__': 'ModulatorDefinition',
                                                         'kind': 'FM/TBPRD',
                                                         'switching_frequency_hz': 100000.0,
                                                         'timer_clock_hz': 120000000.0,
                                                         'count_mode': 'up_down',
                                                         'duty_min': 0.01,
                                                         'duty_max': 0.98,
                                                         'minimum_pulse_s': 0.0,
                                                         'deadtime_s': 1e-07},
                                           'timing': {'__type__': 'TimingDefinition',
                                                      'computation_delay_s': 1e-06,
                                                      'pwm_update_delay_s': 0.0,
                                                      'include_zero_order_hold': True},
                                           'controller': {'__type__': 'ControllerIntent',
                                                          'structure': 'PI',
                                                          'design_mode': 'manual',
                                                          'target_crossover_hz': None,
                                                          'target_phase_margin_deg': None,
                                                          'minimum_gain_margin_db': None,
                                                          'maximum_sensitivity': None,
                                                          'maximum_switching_loop_gain_db': None,
                                                          'source': 'existing_workspace_baseline'},
                                           'schema_version': '1.0'},
                            'expert': {'frequency_grid': {'start_hz': 1.0,
                                                          'stop_hz': 24000.0,
                                                          'points': 1600}},
                            'target': {'crossover_hz': 100.0, 'phase_margin_deg': 90.0}}},
               {'id': 'engineering.guided.apply.llc',
                'title': 'LLC 显式采用示例条件候选',
                'request': {'action': 'engineering.guided.apply',
                            'definition': {'__type__': 'ControlSystemDefinition',
                                           'topology': 'llc',
                                           'plant_source': 'analytical',
                                           'architecture': 'llc_fm_voltage',
                                           'llc_stage': {'__type__': 'LLCStageDefinition',
                                                         'vbus_min_v': 360.0,
                                                         'vbus_nom_v': 400.0,
                                                         'vbus_max_v': 420.0,
                                                         'vout_v': 53.0,
                                                         'pout_w': 3000.0,
                                                         'resonant_frequency_hz': 100000.0,
                                                         'minimum_frequency_hz': 60000.0,
                                                         'maximum_frequency_hz': 180000.0,
                                                         'ln_ratio': 5.0,
                                                         'q_full_load': 0.35,
                                                         'primary_turns': 30,
                                                         'secondary_turns': 4},
                                           'ttpl_stage': None,
                                           'sensors': [{'__type__': 'SensorDefinition',
                                                        'name': 'LLC output voltage',
                                                        'front_end_gain_v_per_unit': 0.01,
                                                        'amplifier_gain': 1.0,
                                                        'amplifier_bandwidth_hz': 1000000.0,
                                                        'source_resistance_ohm': 0.0,
                                                        'source_capacitance_f': 0.0,
                                                        'adc_series_resistance_ohm': 220.0,
                                                        'adc_shunt_capacitance_f': 2e-09,
                                                        'digital_filter_alpha': 1.0,
                                                        'sample_rate_hz': 50000.0,
                                                        'divider_upper_ohm': 0.0,
                                                        'divider_lower_ohm': 0.0}],
                                           'adc': {'__type__': 'ADCDefinition',
                                                   'vref_v': 3.3,
                                                   'bits': 12,
                                                   'clock_hz': 60000000.0,
                                                   'acquisition_time_s': 3e-07,
                                                   'conversion_cycles': 13.0,
                                                   'soc_count': 1,
                                                   'soc_spacing_s': 0.0,
                                                   'recursive_previous_weight': 0.0},
                                           'modulator': {'__type__': 'ModulatorDefinition',
                                                         'kind': 'FM/TBPRD',
                                                         'switching_frequency_hz': 100000.0,
                                                         'timer_clock_hz': 120000000.0,
                                                         'count_mode': 'up_down',
                                                         'duty_min': 0.01,
                                                         'duty_max': 0.98,
                                                         'minimum_pulse_s': 0.0,
                                                         'deadtime_s': 1e-07},
                                           'timing': {'__type__': 'TimingDefinition',
                                                      'computation_delay_s': 1e-06,
                                                      'pwm_update_delay_s': 0.0,
                                                      'include_zero_order_hold': True},
                                           'controller': {'__type__': 'ControllerIntent',
                                                          'structure': 'PI',
                                                          'design_mode': 'manual',
                                                          'target_crossover_hz': None,
                                                          'target_phase_margin_deg': None,
                                                          'minimum_gain_margin_db': None,
                                                          'maximum_sensitivity': None,
                                                          'maximum_switching_loop_gain_db': None,
                                                          'source': 'existing_workspace_baseline'},
                                           'schema_version': '1.0'},
                            'expert': {'frequency_grid': {'start_hz': 1.0,
                                                          'stop_hz': 24000.0,
                                                          'points': 1600}},
                            'candidate': {'schema': 'power-design-toolkit/mobile-guided-v1/candidate',
                                          'source_identity': 'c32b35b0d4f325f078c1e935a6bb8c71b3a5d8f8f3b99442629023963b68e75f',
                                          'target': {'loop': 'voltage',
                                                     'crossover_hz': 100.0,
                                                     'phase_margin_deg': 90.0,
                                                     'constraints': {'minimum_gain_margin_db': 6.0,
                                                                     'maximum_sensitivity': 2.0,
                                                                     'maximum_switching_loop_gain_db': None,
                                                                     'crossover_tolerance_fraction': 0.05,
                                                                     'phase_margin_tolerance_deg': 3.0}},
                                          'candidate_id': '1cebccbfa498134b7b915f7758e05c690f12c529993b6006212ab2766660ac07'},
                            'accept_conditional': True}},
               {'id': 'engineering.guided.session.llc',
                'title': 'LLC 保存定义并重开重算',
                'request': {'action': 'engineering.guided.session',
                            'definition': {'__type__': 'ControlSystemDefinition',
                                           'topology': 'llc',
                                           'plant_source': 'analytical',
                                           'architecture': 'llc_fm_voltage',
                                           'llc_stage': {'__type__': 'LLCStageDefinition',
                                                         'vbus_min_v': 360.0,
                                                         'vbus_nom_v': 400.0,
                                                         'vbus_max_v': 420.0,
                                                         'vout_v': 53.0,
                                                         'pout_w': 3000.0,
                                                         'resonant_frequency_hz': 100000.0,
                                                         'minimum_frequency_hz': 60000.0,
                                                         'maximum_frequency_hz': 180000.0,
                                                         'ln_ratio': 5.0,
                                                         'q_full_load': 0.35,
                                                         'primary_turns': 30,
                                                         'secondary_turns': 4},
                                           'ttpl_stage': None,
                                           'sensors': [{'__type__': 'SensorDefinition',
                                                        'name': 'LLC output voltage',
                                                        'front_end_gain_v_per_unit': 0.01,
                                                        'amplifier_gain': 1.0,
                                                        'amplifier_bandwidth_hz': 1000000.0,
                                                        'source_resistance_ohm': 0.0,
                                                        'source_capacitance_f': 0.0,
                                                        'adc_series_resistance_ohm': 220.0,
                                                        'adc_shunt_capacitance_f': 2e-09,
                                                        'digital_filter_alpha': 1.0,
                                                        'sample_rate_hz': 50000.0,
                                                        'divider_upper_ohm': 0.0,
                                                        'divider_lower_ohm': 0.0}],
                                           'adc': {'__type__': 'ADCDefinition',
                                                   'vref_v': 3.3,
                                                   'bits': 12,
                                                   'clock_hz': 60000000.0,
                                                   'acquisition_time_s': 3e-07,
                                                   'conversion_cycles': 13.0,
                                                   'soc_count': 1,
                                                   'soc_spacing_s': 0.0,
                                                   'recursive_previous_weight': 0.0},
                                           'modulator': {'__type__': 'ModulatorDefinition',
                                                         'kind': 'FM/TBPRD',
                                                         'switching_frequency_hz': 100000.0,
                                                         'timer_clock_hz': 120000000.0,
                                                         'count_mode': 'up_down',
                                                         'duty_min': 0.01,
                                                         'duty_max': 0.98,
                                                         'minimum_pulse_s': 0.0,
                                                         'deadtime_s': 1e-07},
                                           'timing': {'__type__': 'TimingDefinition',
                                                      'computation_delay_s': 1e-06,
                                                      'pwm_update_delay_s': 0.0,
                                                      'include_zero_order_hold': True},
                                           'controller': {'__type__': 'ControllerIntent',
                                                          'structure': 'PI',
                                                          'design_mode': 'manual',
                                                          'target_crossover_hz': None,
                                                          'target_phase_margin_deg': None,
                                                          'minimum_gain_margin_db': None,
                                                          'maximum_sensitivity': None,
                                                          'maximum_switching_loop_gain_db': None,
                                                          'source': 'existing_workspace_baseline'},
                                           'schema_version': '1.0'},
                            'expert': {'frequency_grid': {'start_hz': 1.0,
                                                          'stop_hz': 24000.0,
                                                          'points': 1600}},
                            'mode': 'roundtrip',
                            'filename': 'engineering/guided-llc.json'}},
               {'id': 'engineering.guided.analyze.ttpl',
                'title': 'TTPL 定义驱动真实专家分析',
                'request': {'action': 'engineering.guided.analyze',
                            'definition': {'__type__': 'ControlSystemDefinition',
                                           'topology': 'ttpl_pfc',
                                           'plant_source': 'analytical',
                                           'architecture': 'ttpl_dual_loop',
                                           'llc_stage': None,
                                           'ttpl_stage': {'__type__': 'TTPLStageDefinition',
                                                          'vin_min_rms_v': 176.0,
                                                          'vin_nom_rms_v': 230.0,
                                                          'vin_max_rms_v': 264.0,
                                                          'line_frequency_hz': 50.0,
                                                          'bus_voltage_v': 400.0,
                                                          'output_power_w': 3300.0,
                                                          'efficiency': 0.97,
                                                          'switching_frequency_hz': 50000.0,
                                                          'boost_inductance_h': 0.00022,
                                                          'inductor_dcr_ohm': 0.055,
                                                          'bus_capacitance_f': 0.00132,
                                                          'bus_cap_esr_ohm': 0.035},
                                           'sensors': [{'__type__': 'SensorDefinition',
                                                        'name': 'PFC inductor current',
                                                        'front_end_gain_v_per_unit': 0.03,
                                                        'amplifier_gain': 1.0,
                                                        'amplifier_bandwidth_hz': 1000000.0,
                                                        'source_resistance_ohm': 0.0,
                                                        'source_capacitance_f': 0.0,
                                                        'adc_series_resistance_ohm': 220.0,
                                                        'adc_shunt_capacitance_f': 2e-09,
                                                        'digital_filter_alpha': 1.0,
                                                        'sample_rate_hz': 50000.0,
                                                        'divider_upper_ohm': 0.0,
                                                        'divider_lower_ohm': 0.0},
                                                       {'__type__': 'SensorDefinition',
                                                        'name': 'AC input voltage',
                                                        'front_end_gain_v_per_unit': 0.006666666666666667,
                                                        'amplifier_gain': 1.0,
                                                        'amplifier_bandwidth_hz': 1000000.0,
                                                        'source_resistance_ohm': 0.0,
                                                        'source_capacitance_f': 0.0,
                                                        'adc_series_resistance_ohm': 220.0,
                                                        'adc_shunt_capacitance_f': 2e-09,
                                                        'digital_filter_alpha': 1.0,
                                                        'sample_rate_hz': 50000.0,
                                                        'divider_upper_ohm': 0.0,
                                                        'divider_lower_ohm': 0.0},
                                                       {'__type__': 'SensorDefinition',
                                                        'name': 'PFC bus voltage',
                                                        'front_end_gain_v_per_unit': 0.006384676775738229,
                                                        'amplifier_gain': 1.0,
                                                        'amplifier_bandwidth_hz': 1000000.0,
                                                        'source_resistance_ohm': 0.0,
                                                        'source_capacitance_f': 0.0,
                                                        'adc_series_resistance_ohm': 220.0,
                                                        'adc_shunt_capacitance_f': 2e-09,
                                                        'digital_filter_alpha': 1.0,
                                                        'sample_rate_hz': 10000,
                                                        'divider_upper_ohm': 0.0,
                                                        'divider_lower_ohm': 0.0}],
                                           'adc': {'__type__': 'ADCDefinition',
                                                   'vref_v': 3.3,
                                                   'bits': 12,
                                                   'clock_hz': 60000000.0,
                                                   'acquisition_time_s': 3e-07,
                                                   'conversion_cycles': 13.0,
                                                   'soc_count': 1,
                                                   'soc_spacing_s': 0.0,
                                                   'recursive_previous_weight': 0.0},
                                           'modulator': {'__type__': 'ModulatorDefinition',
                                                         'kind': 'PWM',
                                                         'switching_frequency_hz': 65000,
                                                         'timer_clock_hz': 120000000.0,
                                                         'count_mode': 'up_down',
                                                         'duty_min': 0.01,
                                                         'duty_max': 0.98,
                                                         'minimum_pulse_s': 0.0,
                                                         'deadtime_s': 1e-07},
                                           'timing': {'__type__': 'TimingDefinition',
                                                      'computation_delay_s': 1e-06,
                                                      'pwm_update_delay_s': 0.0,
                                                      'include_zero_order_hold': True},
                                           'controller': {'__type__': 'ControllerIntent',
                                                          'structure': 'PI',
                                                          'design_mode': 'manual',
                                                          'target_crossover_hz': None,
                                                          'target_phase_margin_deg': None,
                                                          'minimum_gain_margin_db': None,
                                                          'maximum_sensitivity': None,
                                                          'maximum_switching_loop_gain_db': None,
                                                          'source': 'existing_workspace_baseline'},
                                           'schema_version': '1.0'},
                            'expert': {'config': {'frequency_points': 600}}}},
               {'id': 'engineering.guided.candidate.ttpl',
                'title': 'TTPL 生成候选（不应用）',
                'request': {'action': 'engineering.guided.candidate',
                            'definition': {'__type__': 'ControlSystemDefinition',
                                           'topology': 'ttpl_pfc',
                                           'plant_source': 'analytical',
                                           'architecture': 'ttpl_dual_loop',
                                           'llc_stage': None,
                                           'ttpl_stage': {'__type__': 'TTPLStageDefinition',
                                                          'vin_min_rms_v': 176.0,
                                                          'vin_nom_rms_v': 230.0,
                                                          'vin_max_rms_v': 264.0,
                                                          'line_frequency_hz': 50.0,
                                                          'bus_voltage_v': 400.0,
                                                          'output_power_w': 3300.0,
                                                          'efficiency': 0.97,
                                                          'switching_frequency_hz': 50000.0,
                                                          'boost_inductance_h': 0.00022,
                                                          'inductor_dcr_ohm': 0.055,
                                                          'bus_capacitance_f': 0.00132,
                                                          'bus_cap_esr_ohm': 0.035},
                                           'sensors': [{'__type__': 'SensorDefinition',
                                                        'name': 'PFC inductor current',
                                                        'front_end_gain_v_per_unit': 0.03,
                                                        'amplifier_gain': 1.0,
                                                        'amplifier_bandwidth_hz': 1000000.0,
                                                        'source_resistance_ohm': 0.0,
                                                        'source_capacitance_f': 0.0,
                                                        'adc_series_resistance_ohm': 220.0,
                                                        'adc_shunt_capacitance_f': 2e-09,
                                                        'digital_filter_alpha': 1.0,
                                                        'sample_rate_hz': 50000.0,
                                                        'divider_upper_ohm': 0.0,
                                                        'divider_lower_ohm': 0.0},
                                                       {'__type__': 'SensorDefinition',
                                                        'name': 'AC input voltage',
                                                        'front_end_gain_v_per_unit': 0.006666666666666667,
                                                        'amplifier_gain': 1.0,
                                                        'amplifier_bandwidth_hz': 1000000.0,
                                                        'source_resistance_ohm': 0.0,
                                                        'source_capacitance_f': 0.0,
                                                        'adc_series_resistance_ohm': 220.0,
                                                        'adc_shunt_capacitance_f': 2e-09,
                                                        'digital_filter_alpha': 1.0,
                                                        'sample_rate_hz': 50000.0,
                                                        'divider_upper_ohm': 0.0,
                                                        'divider_lower_ohm': 0.0},
                                                       {'__type__': 'SensorDefinition',
                                                        'name': 'PFC bus voltage',
                                                        'front_end_gain_v_per_unit': 0.006384676775738229,
                                                        'amplifier_gain': 1.0,
                                                        'amplifier_bandwidth_hz': 1000000.0,
                                                        'source_resistance_ohm': 0.0,
                                                        'source_capacitance_f': 0.0,
                                                        'adc_series_resistance_ohm': 220.0,
                                                        'adc_shunt_capacitance_f': 2e-09,
                                                        'digital_filter_alpha': 1.0,
                                                        'sample_rate_hz': 10000,
                                                        'divider_upper_ohm': 0.0,
                                                        'divider_lower_ohm': 0.0}],
                                           'adc': {'__type__': 'ADCDefinition',
                                                   'vref_v': 3.3,
                                                   'bits': 12,
                                                   'clock_hz': 60000000.0,
                                                   'acquisition_time_s': 3e-07,
                                                   'conversion_cycles': 13.0,
                                                   'soc_count': 1,
                                                   'soc_spacing_s': 0.0,
                                                   'recursive_previous_weight': 0.0},
                                           'modulator': {'__type__': 'ModulatorDefinition',
                                                         'kind': 'PWM',
                                                         'switching_frequency_hz': 65000,
                                                         'timer_clock_hz': 120000000.0,
                                                         'count_mode': 'up_down',
                                                         'duty_min': 0.01,
                                                         'duty_max': 0.98,
                                                         'minimum_pulse_s': 0.0,
                                                         'deadtime_s': 1e-07},
                                           'timing': {'__type__': 'TimingDefinition',
                                                      'computation_delay_s': 1e-06,
                                                      'pwm_update_delay_s': 0.0,
                                                      'include_zero_order_hold': True},
                                           'controller': {'__type__': 'ControllerIntent',
                                                          'structure': 'PI',
                                                          'design_mode': 'manual',
                                                          'target_crossover_hz': None,
                                                          'target_phase_margin_deg': None,
                                                          'minimum_gain_margin_db': None,
                                                          'maximum_sensitivity': None,
                                                          'maximum_switching_loop_gain_db': None,
                                                          'source': 'existing_workspace_baseline'},
                                           'schema_version': '1.0'},
                            'expert': {'config': {'frequency_points': 600}},
                            'target': {'crossover_hz': 50.0, 'phase_margin_deg': 60.0}}},
               {'id': 'engineering.guided.apply.ttpl',
                'title': 'TTPL 显式采用示例条件候选',
                'request': {'action': 'engineering.guided.apply',
                            'definition': {'__type__': 'ControlSystemDefinition',
                                           'topology': 'ttpl_pfc',
                                           'plant_source': 'analytical',
                                           'architecture': 'ttpl_dual_loop',
                                           'llc_stage': None,
                                           'ttpl_stage': {'__type__': 'TTPLStageDefinition',
                                                          'vin_min_rms_v': 176.0,
                                                          'vin_nom_rms_v': 230.0,
                                                          'vin_max_rms_v': 264.0,
                                                          'line_frequency_hz': 50.0,
                                                          'bus_voltage_v': 400.0,
                                                          'output_power_w': 3300.0,
                                                          'efficiency': 0.97,
                                                          'switching_frequency_hz': 50000.0,
                                                          'boost_inductance_h': 0.00022,
                                                          'inductor_dcr_ohm': 0.055,
                                                          'bus_capacitance_f': 0.00132,
                                                          'bus_cap_esr_ohm': 0.035},
                                           'sensors': [{'__type__': 'SensorDefinition',
                                                        'name': 'PFC inductor current',
                                                        'front_end_gain_v_per_unit': 0.03,
                                                        'amplifier_gain': 1.0,
                                                        'amplifier_bandwidth_hz': 1000000.0,
                                                        'source_resistance_ohm': 0.0,
                                                        'source_capacitance_f': 0.0,
                                                        'adc_series_resistance_ohm': 220.0,
                                                        'adc_shunt_capacitance_f': 2e-09,
                                                        'digital_filter_alpha': 1.0,
                                                        'sample_rate_hz': 50000.0,
                                                        'divider_upper_ohm': 0.0,
                                                        'divider_lower_ohm': 0.0},
                                                       {'__type__': 'SensorDefinition',
                                                        'name': 'AC input voltage',
                                                        'front_end_gain_v_per_unit': 0.006666666666666667,
                                                        'amplifier_gain': 1.0,
                                                        'amplifier_bandwidth_hz': 1000000.0,
                                                        'source_resistance_ohm': 0.0,
                                                        'source_capacitance_f': 0.0,
                                                        'adc_series_resistance_ohm': 220.0,
                                                        'adc_shunt_capacitance_f': 2e-09,
                                                        'digital_filter_alpha': 1.0,
                                                        'sample_rate_hz': 50000.0,
                                                        'divider_upper_ohm': 0.0,
                                                        'divider_lower_ohm': 0.0},
                                                       {'__type__': 'SensorDefinition',
                                                        'name': 'PFC bus voltage',
                                                        'front_end_gain_v_per_unit': 0.006384676775738229,
                                                        'amplifier_gain': 1.0,
                                                        'amplifier_bandwidth_hz': 1000000.0,
                                                        'source_resistance_ohm': 0.0,
                                                        'source_capacitance_f': 0.0,
                                                        'adc_series_resistance_ohm': 220.0,
                                                        'adc_shunt_capacitance_f': 2e-09,
                                                        'digital_filter_alpha': 1.0,
                                                        'sample_rate_hz': 10000,
                                                        'divider_upper_ohm': 0.0,
                                                        'divider_lower_ohm': 0.0}],
                                           'adc': {'__type__': 'ADCDefinition',
                                                   'vref_v': 3.3,
                                                   'bits': 12,
                                                   'clock_hz': 60000000.0,
                                                   'acquisition_time_s': 3e-07,
                                                   'conversion_cycles': 13.0,
                                                   'soc_count': 1,
                                                   'soc_spacing_s': 0.0,
                                                   'recursive_previous_weight': 0.0},
                                           'modulator': {'__type__': 'ModulatorDefinition',
                                                         'kind': 'PWM',
                                                         'switching_frequency_hz': 65000,
                                                         'timer_clock_hz': 120000000.0,
                                                         'count_mode': 'up_down',
                                                         'duty_min': 0.01,
                                                         'duty_max': 0.98,
                                                         'minimum_pulse_s': 0.0,
                                                         'deadtime_s': 1e-07},
                                           'timing': {'__type__': 'TimingDefinition',
                                                      'computation_delay_s': 1e-06,
                                                      'pwm_update_delay_s': 0.0,
                                                      'include_zero_order_hold': True},
                                           'controller': {'__type__': 'ControllerIntent',
                                                          'structure': 'PI',
                                                          'design_mode': 'manual',
                                                          'target_crossover_hz': None,
                                                          'target_phase_margin_deg': None,
                                                          'minimum_gain_margin_db': None,
                                                          'maximum_sensitivity': None,
                                                          'maximum_switching_loop_gain_db': None,
                                                          'source': 'existing_workspace_baseline'},
                                           'schema_version': '1.0'},
                            'expert': {'config': {'frequency_points': 600}},
                            'candidate': {'schema': 'power-design-toolkit/mobile-guided-v1/candidate',
                                          'source_identity': '9e312bda77d7f8e2a5b229344519c087d985a73ef9c281c51fdd898903a1834a',
                                          'target': {'loop': 'current',
                                                     'crossover_hz': 50.0,
                                                     'phase_margin_deg': 60.0,
                                                     'constraints': {'minimum_gain_margin_db': 6.0,
                                                                     'maximum_sensitivity': 2.0,
                                                                     'maximum_switching_loop_gain_db': None,
                                                                     'crossover_tolerance_fraction': 0.05,
                                                                     'phase_margin_tolerance_deg': 3.0}},
                                          'candidate_id': '3d12045499be32c08b4a023fcf4f64dbc5d0e46e2e4453c9faf8869a74e68855'},
                            'accept_conditional': True}},
               {'id': 'engineering.guided.session.ttpl',
                'title': 'TTPL 保存定义并重开重算',
                'request': {'action': 'engineering.guided.session',
                            'definition': {'__type__': 'ControlSystemDefinition',
                                           'topology': 'ttpl_pfc',
                                           'plant_source': 'analytical',
                                           'architecture': 'ttpl_dual_loop',
                                           'llc_stage': None,
                                           'ttpl_stage': {'__type__': 'TTPLStageDefinition',
                                                          'vin_min_rms_v': 176.0,
                                                          'vin_nom_rms_v': 230.0,
                                                          'vin_max_rms_v': 264.0,
                                                          'line_frequency_hz': 50.0,
                                                          'bus_voltage_v': 400.0,
                                                          'output_power_w': 3300.0,
                                                          'efficiency': 0.97,
                                                          'switching_frequency_hz': 50000.0,
                                                          'boost_inductance_h': 0.00022,
                                                          'inductor_dcr_ohm': 0.055,
                                                          'bus_capacitance_f': 0.00132,
                                                          'bus_cap_esr_ohm': 0.035},
                                           'sensors': [{'__type__': 'SensorDefinition',
                                                        'name': 'PFC inductor current',
                                                        'front_end_gain_v_per_unit': 0.03,
                                                        'amplifier_gain': 1.0,
                                                        'amplifier_bandwidth_hz': 1000000.0,
                                                        'source_resistance_ohm': 0.0,
                                                        'source_capacitance_f': 0.0,
                                                        'adc_series_resistance_ohm': 220.0,
                                                        'adc_shunt_capacitance_f': 2e-09,
                                                        'digital_filter_alpha': 1.0,
                                                        'sample_rate_hz': 50000.0,
                                                        'divider_upper_ohm': 0.0,
                                                        'divider_lower_ohm': 0.0},
                                                       {'__type__': 'SensorDefinition',
                                                        'name': 'AC input voltage',
                                                        'front_end_gain_v_per_unit': 0.006666666666666667,
                                                        'amplifier_gain': 1.0,
                                                        'amplifier_bandwidth_hz': 1000000.0,
                                                        'source_resistance_ohm': 0.0,
                                                        'source_capacitance_f': 0.0,
                                                        'adc_series_resistance_ohm': 220.0,
                                                        'adc_shunt_capacitance_f': 2e-09,
                                                        'digital_filter_alpha': 1.0,
                                                        'sample_rate_hz': 50000.0,
                                                        'divider_upper_ohm': 0.0,
                                                        'divider_lower_ohm': 0.0},
                                                       {'__type__': 'SensorDefinition',
                                                        'name': 'PFC bus voltage',
                                                        'front_end_gain_v_per_unit': 0.006384676775738229,
                                                        'amplifier_gain': 1.0,
                                                        'amplifier_bandwidth_hz': 1000000.0,
                                                        'source_resistance_ohm': 0.0,
                                                        'source_capacitance_f': 0.0,
                                                        'adc_series_resistance_ohm': 220.0,
                                                        'adc_shunt_capacitance_f': 2e-09,
                                                        'digital_filter_alpha': 1.0,
                                                        'sample_rate_hz': 10000,
                                                        'divider_upper_ohm': 0.0,
                                                        'divider_lower_ohm': 0.0}],
                                           'adc': {'__type__': 'ADCDefinition',
                                                   'vref_v': 3.3,
                                                   'bits': 12,
                                                   'clock_hz': 60000000.0,
                                                   'acquisition_time_s': 3e-07,
                                                   'conversion_cycles': 13.0,
                                                   'soc_count': 1,
                                                   'soc_spacing_s': 0.0,
                                                   'recursive_previous_weight': 0.0},
                                           'modulator': {'__type__': 'ModulatorDefinition',
                                                         'kind': 'PWM',
                                                         'switching_frequency_hz': 65000,
                                                         'timer_clock_hz': 120000000.0,
                                                         'count_mode': 'up_down',
                                                         'duty_min': 0.01,
                                                         'duty_max': 0.98,
                                                         'minimum_pulse_s': 0.0,
                                                         'deadtime_s': 1e-07},
                                           'timing': {'__type__': 'TimingDefinition',
                                                      'computation_delay_s': 1e-06,
                                                      'pwm_update_delay_s': 0.0,
                                                      'include_zero_order_hold': True},
                                           'controller': {'__type__': 'ControllerIntent',
                                                          'structure': 'PI',
                                                          'design_mode': 'manual',
                                                          'target_crossover_hz': None,
                                                          'target_phase_margin_deg': None,
                                                          'minimum_gain_margin_db': None,
                                                          'maximum_sensitivity': None,
                                                          'maximum_switching_loop_gain_db': None,
                                                          'source': 'existing_workspace_baseline'},
                                           'schema_version': '1.0'},
                            'expert': {'config': {'frequency_points': 600}},
                            'mode': 'roundtrip',
                            'filename': 'engineering/guided-ttpl.json'}}]}]

def catalog_entries():
    from copy import deepcopy
    result = deepcopy(_CATALOG)
    for group in result:
        for example in group["examples"]:
            if not example["id"].startswith("engineering."):
                example["id"] = example["request"]["action"]
    return result
