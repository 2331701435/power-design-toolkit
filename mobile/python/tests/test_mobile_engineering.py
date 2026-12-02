"""Numerical adapter checks, independent recurrence checks and actual sessions."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import fields, is_dataclass
from enum import Enum
import importlib.util
import json
import math
from pathlib import Path
import sys

import numpy as np
import pytest

# The source checkout must win over the environment's older editable install.
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "mobile/python"))
from mobile_engineering import catalog_entries, dispatch_engineering

EXAMPLES = [example for group in catalog_entries() for example in group["examples"]]


def execute(example, root):
    request = deepcopy(example["request"])
    action = request.pop("action")
    return dispatch_engineering(action, request, root)


def json_safe(value):
    """Check bridge-compatible data without turning unknown objects into str."""
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value):
        return {field.name: json_safe(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, np.ndarray):
        return json_safe(value.tolist())
    if isinstance(value, np.generic):
        return json_safe(value.item())
    if isinstance(value, complex):
        return {"real": json_safe(value.real), "imag": json_safe(value.imag)}
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [json_safe(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if value is None or type(value) in (str, bool, int, float):
        return value
    raise AssertionError(f"Unexpected bridge result type: {type(value)}")


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda x: x["request"]["action"])
def test_every_catalog_example_executes_real_kernel_and_serializes(example, tmp_path, monkeypatch):
    import subprocess
    import ctypes
    import builtins
    original_import = builtins.__import__
    def no_gui(name, *args, **kwargs):
        if name.split(".")[0] in ("PySide6", "fastapi"):
            raise AssertionError("Adapter imported a desktop/server dependency")
        return original_import(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", no_gui)
    def no_native(*args, **kwargs):
        raise AssertionError("Engineering adapters must not execute native processes/libraries")
    monkeypatch.setattr(subprocess, "run", no_native)
    monkeypatch.setattr(subprocess, "Popen", no_native)
    monkeypatch.setattr(ctypes, "CDLL", no_native)
    result = execute(example, tmp_path)
    assert result is not None
    json.dumps(json_safe(result), allow_nan=False)


def test_catalog_is_stdlib_only_and_returns_independent_data(monkeypatch):
    import builtins
    real_import = builtins.__import__
    forbidden = ("numpy", "scipy", "matplotlib", "pandas", "power_sim", "dab_design",
                 "pfc_design", "llc_design", "power_control_tools")
    def guard(name, *args, **kwargs):
        if name.split(".")[0] in forbidden:
            raise AssertionError(f"Catalog eagerly imported {name}")
        return real_import(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", guard)
    spec = importlib.util.spec_from_file_location("mobile_engineering_catalog_check", ROOT / "mobile/python/mobile_engineering.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    one = module.catalog_entries()
    json.dumps(one, allow_nan=False)
    one[0]["examples"][0]["request"]["power_w"] = -123
    assert module.catalog_entries()[0]["examples"][0]["request"]["power_w"] == 3000.


def test_exact_transfer_matches_independent_recurrence():
    values = [0., 1., .5, -.5, 0.]
    result = dispatch_engineering("engineering.runtime.transfer", {
        "transfer": {"b": [.2, .1], "a": [1., -.5], "sample_rate_hz": 1000.},
        "limits": {"minimum": -10., "maximum": 10.}, "values": values})
    previous_x = previous_y = 0.
    expected = []
    for x in values:
        y = .2*x + .1*previous_x + .5*previous_y
        expected.append(y)
        previous_x, previous_y = x, y
    assert [step.output for step in result["steps"]] == pytest.approx(expected)


def test_sampler_quantization_and_one_sample_delay_independent():
    result = dispatch_engineering("engineering.runtime.sampler", {
        "config": {"sample_rate_hz": 1000., "adc_bits": 2, "adc_min": 0., "adc_max": 3., "delay_samples": 1},
        "values": [0., .6, 1.8, 3.5]})
    assert result["output"] == [0., 0., 1., 2.]


def test_fm_lut_keeps_timer_semantics():
    result = dispatch_engineering("engineering.runtime.fm_lut", {
        "config": {"pcmd": [0., .5, 1.], "values": [240., 600.2, 857.], "command_bias_pu": .5},
        "values": [0., .8]})
    zero, clipped = result["steps"]
    assert zero.tbprd == 600
    assert zero.actual_frequency_hz == pytest.approx(100000.)
    assert clipped.saturated and clipped.tbprd == 857


@pytest.mark.parametrize("kind", ["llc", "ttpl", "vienna"])
def test_save_close_load_recomputes_exact_loop(kind, tmp_path):
    example = next(x for x in EXAMPLES if x["request"]["action"] == f"engineering.{kind}.session")
    initial = execute(example, tmp_path)
    loaded = dispatch_engineering(f"engineering.{kind}.session", {
        "mode": "load", "filename": example["request"]["filename"]}, tmp_path)
    a, b = initial["analysis"], loaded["analysis"]
    if kind == "llc":
        np.testing.assert_array_equal(a.nominal_open_loop, b.nominal_open_loop)
    else:
        np.testing.assert_array_equal(a.current_loop.responses["open_current"], b.current_loop.responses["open_current"])
    assert loaded["recomputed"]


def test_session_replay_ignores_saved_history(tmp_path):
    example = next(x for x in EXAMPLES if x["request"]["action"] == "engineering.llc.session")
    original = execute(example, tmp_path)
    document = original["document"]
    document["solution_map"] = {"historical_ui_text": "this is not a calculation"}
    rebuilt = dispatch_engineering("engineering.llc.session", {"mode": "replay", "document": document}, tmp_path)
    np.testing.assert_array_equal(original["analysis"].nominal_open_loop, rebuilt["analysis"].nominal_open_loop)


@pytest.mark.parametrize("filename", ["../escape.json", "/tmp/escape.json", "nested/../../escape.json"])
def test_session_filename_cannot_escape_trusted_root(filename, tmp_path):
    with pytest.raises(ValueError, match="mobile workspace"):
        dispatch_engineering("engineering.ttpl.session", {"filename": filename}, tmp_path)


def test_unknown_model_fields_and_unlisted_actions_rejected():
    with pytest.raises(ValueError, match="Unknown"):
        dispatch_engineering("engineering.dab.voltage_loop", {"stage": {"unexpected": 1}})
    with pytest.raises(ValueError, match="Unsupported"):
        dispatch_engineering("engineering.runtime.ngspice", {})
    with pytest.raises(ValueError):
        dispatch_engineering("engineering.gcc.compile", {})
    with pytest.raises(ValueError):
        dispatch_engineering("engineering.runtime.fm", {"config": {"count_mode": "invalid"}})
    with pytest.raises(ValueError):
        dispatch_engineering("engineering.runtime.transfer", {"values": [float("nan")]})


def test_dab_scan_preserves_rejected_operating_points():
    result = dispatch_engineering("engineering.dab.voltage_scan", {
        "points": [{"voltage_v": 400., "power_w": 3000.}, {"voltage_v": 400., "power_w": -1.}]})
    assert result[0]["valid"] is True
    assert result[1]["valid"] is False
    assert result[1]["reason"]


def test_nested_config_edits_change_real_analysis():
    original = dispatch_engineering("engineering.ttpl.analysis", {"config": {"frequency_points": 120}})
    edited = dispatch_engineering("engineering.ttpl.analysis", {"config": {
        "frequency_points": 120, "current_controller": {"kp": .03}}})
    assert edited["analysis"].config.current_controller.kp == .03
    assert not np.array_equal(original["analysis"].current_loop.responses["open_current"], edited["analysis"].current_loop.responses["open_current"])


def test_runtime_surrogate_scope_is_explicit():
    result = dispatch_engineering("engineering.runtime.closed_loop", {})
    assert "surrogate" in result["scope"]
    assert "not an LLC switching model" in result["scope"]


def test_example_ids_are_global_action_names():
    ids = [example["id"] for group in catalog_entries() for example in group["examples"]]
    assert len(ids) == len(set(ids))
    assert all(example["id"].startswith(example["request"]["action"]) for example in EXAMPLES)


def test_bode_plot_uses_each_loops_actual_nyquist_band():
    result = dispatch_engineering("engineering.vienna.analysis", {"config": {"frequency_points": 120}})
    analysis = result["analysis"]
    assert len(result["plots"]) == 6
    for index, name in enumerate(("current", "voltage", "balance")):
        loop = getattr(analysis, name + "_loop")
        gain, phase = result["plots"][index*2:index*2+2]
        np.testing.assert_array_equal(gain["x"], loop.frequencies_hz)
        np.testing.assert_array_equal(phase["x"], loop.frequencies_hz)
        assert gain["x"][-1] < loop.nyquist_hz
        np.testing.assert_allclose(gain["traces"][0]["y"], 20*np.log10(np.abs(loop.responses["open_" + name])))


def test_time_plots_preserve_kernel_samples_and_units(tmp_path):
    example = next(x for x in EXAMPLES if x["request"]["action"] == "engineering.vienna.waveforms")
    result = execute(example, tmp_path)
    phase_currents = result["plots"][0]
    np.testing.assert_array_equal(phase_currents["x"], result["line_cycle"].time_s)
    for phase, trace in zip("abc", phase_currents["traces"]):
        np.testing.assert_array_equal(trace["y"], result["line_cycle"].signals["i" + phase])
        assert trace["unit"] == "A"
    assert len(result["plots"]) >= 6


def test_runtime_plots_preserve_quantized_values():
    result = dispatch_engineering("engineering.runtime.fm_lut", {"values": [0., .8]})
    assert result["plots"][0]["traces"][1]["y"] == [step.actual_frequency_hz for step in result["steps"]]
    assert result["plots"][1]["traces"][0]["y"] == [step.tbprd for step in result["steps"]]


def guided_request(kind, operation="analyze"):
    return deepcopy(next(x["request"] for x in EXAMPLES
        if x["id"] == "engineering.guided."+operation+"."+kind))


@pytest.mark.parametrize("kind", ["llc", "ttpl"])
def test_guided_definition_really_runs_expert_and_replays_exactly(kind):
    request = guided_request(kind)
    result = dispatch_engineering(request.pop("action"), request)
    replay = dispatch_engineering("engineering."+kind+".session", {
        "mode": "replay", "document": result["expert_document"]})
    if kind == "llc":
        np.testing.assert_array_equal(result["analysis"].nominal_open_loop, replay["analysis"].nominal_open_loop)
        assert result["analysis"].small_signal.spec.pout_w == request["definition"]["llc_stage"]["pout_w"]
    else:
        np.testing.assert_array_equal(result["analysis"].current_loop.responses["open_current"], replay["analysis"].current_loop.responses["open_current"])
        assert result["analysis"].config.power_stage.bus_voltage_v == request["definition"]["ttpl_stage"]["bus_voltage_v"]
    assert not result["applied"]


@pytest.mark.parametrize("kind", ["llc", "ttpl"])
def test_guided_candidate_requires_separate_apply_and_conditional_acceptance(kind):
    request = guided_request(kind, "candidate")
    candidate = dispatch_engineering(request.pop("action"), request)
    assert candidate["eligible_for_apply"]
    assert candidate["applied"] is False
    assert candidate["status"] == "CONDITIONAL"
    adoption = {**request, "candidate": candidate["candidate"]}
    with pytest.raises(ValueError, match="accept_conditional"):
        dispatch_engineering("engineering.guided.apply", adoption)
    applied = dispatch_engineering("engineering.guided.apply", {**adoption, "accept_conditional": True})
    assert applied["applied"] is True
    assert applied["candidate_evidence"]["accepted_current"] is True
    assert applied["candidate_evidence"]["conditional_adoption"] is True
    assert "UNKNOWN" in applied["candidate_evidence"]["scope"]
    next_request = applied["next_request"]
    rerun = dispatch_engineering(next_request.pop("action"), next_request)
    assert rerun["source_identity"] == applied["applied_source_identity"]
    if kind == "llc":
        np.testing.assert_allclose(applied["analysis"].nominal_open_loop, rerun["analysis"].nominal_open_loop, rtol=2e-12)
    else:
        np.testing.assert_allclose(applied["analysis"].current_loop.responses["open_current"], rerun["analysis"].current_loop.responses["open_current"], rtol=2e-12)
    assert not rerun["applied"]  # fresh analysis is not a new explicit adoption


@pytest.mark.parametrize("kind", ["llc", "ttpl"])
def test_guided_apply_rejects_stale_inputs_and_tampered_target(kind):
    request = guided_request(kind, "apply")
    request.pop("action")
    stale = deepcopy(request)
    stale["definition"]["timing"]["computation_delay_s"] += 1e-6
    with pytest.raises(ValueError, match="Stale candidate"):
        dispatch_engineering("engineering.guided.apply", stale)
    tampered = deepcopy(request)
    tampered["candidate"]["target"]["crossover_hz"] *= 1.1
    with pytest.raises(ValueError, match="identity/target"):
        dispatch_engineering("engineering.guided.apply", tampered)
    altered_target = deepcopy(request)
    altered_target["target"] = {**request["candidate"]["target"], "phase_margin_deg": 50.}
    with pytest.raises(ValueError, match="target changed"):
        dispatch_engineering("engineering.guided.apply", altered_target)


@pytest.mark.parametrize("kind", ["llc", "ttpl"])
def test_guided_saved_definition_reopens_and_recomputes(kind, tmp_path):
    request = guided_request(kind, "session")
    first = dispatch_engineering(request.pop("action"), request, tmp_path)
    loaded = dispatch_engineering("engineering.guided.session", {"mode":"load", "filename":request["filename"]}, tmp_path)
    assert loaded["recomputed"] and not loaded["applied"]
    assert first["definition"] == loaded["definition"]
    assert first["source_identity"] == loaded["source_identity"]
    saved = json.loads((tmp_path/request["filename"]).read_text())
    saved["definition"]["timing"]["computation_delay_s"] += 1e-6
    (tmp_path/request["filename"]).write_text(json.dumps(saved))
    with pytest.raises(ValueError, match="source identity mismatch"):
        dispatch_engineering("engineering.guided.session", {"mode":"load", "filename":request["filename"]}, tmp_path)


def test_guided_llc_adc_offsets_and_timing_reach_real_kernel():
    request = guided_request("llc")
    request["definition"]["adc"].update(soc_count=3, soc_spacing_s=2e-6, acquisition_time_s=400e-9)
    request["definition"]["timing"].update(computation_delay_s=1.7e-6,pwm_update_delay_s=2.3e-6,include_zero_order_hold=False)
    result = dispatch_engineering(request.pop("action"), request)["analysis"]
    assert result.adc_sampling.soc_sample_offsets_s == pytest.approx((.2e-6,2.2e-6,4.2e-6))
    assert result.command_timing.computation_delay_s == 1.7e-6
    assert result.command_timing.pwm_update_delay_s == 2.3e-6
    assert not result.command_timing.include_zero_order_hold


def test_guided_nonanalytical_source_is_not_silently_replaced():
    request = guided_request("ttpl")
    request["definition"]["plant_source"] = "imported_fra"
    with pytest.raises(ValueError, match="analytical plant_source"):
        dispatch_engineering(request.pop("action"), request)


def test_guided_unreachable_candidate_cannot_be_applied():
    request = guided_request("llc", "candidate")
    request["target"] = {"crossover_hz": 100., "phase_margin_deg": 20.}
    candidate = dispatch_engineering(request.pop("action"), request)
    assert not candidate["eligible_for_apply"]
    with pytest.raises(ValueError, match="not adoptable"):
        dispatch_engineering("engineering.guided.apply", {**request,"candidate":candidate["candidate"],"accept_conditional":True})
