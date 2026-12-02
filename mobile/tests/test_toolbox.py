"""Adapter regression through the same actions as the mobile worker."""
from copy import deepcopy
from dataclasses import asdict, is_dataclass
from enum import Enum
import json
from pathlib import Path
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
from mobile_toolbox import DATABASE_FILES, TOOL_DEFAULTS, toolbox_catalog, toolbox_dispatch


def serializable(value):
    if is_dataclass(value):
        return serializable(asdict(value))
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(k): serializable(v) for k, v in value.items()}
    if isinstance(value, np.ndarray):
        return serializable(value.tolist())
    if isinstance(value, (tuple, list)):
        return [serializable(v) for v in value]
    if isinstance(value, complex):
        return {"real": value.real, "imag": value.imag}
    if isinstance(value, np.generic):
        return serializable(value.item())
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value


EXAMPLES = [e for module in toolbox_catalog() for e in module["examples"]]


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda e: e["id"])
def test_catalog_examples_execute_real_engine(example, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    request = deepcopy(example["request"])
    action = request.pop("action")
    if action in {"fra.tuning_load", "fra.loop_load"}:
        save_action = action.replace("_load", "_save")
        seed = next(e["request"] for e in EXAMPLES if e["request"]["action"] == save_action)
        toolbox_dispatch(save_action, {k: deepcopy(v) for k, v in seed.items() if k != "action"})
    result = toolbox_dispatch(action, request)
    assert result is not None
    encoded = json.dumps(serializable(result), allow_nan=False)
    assert len(encoded) > 2


def test_hold_up_matches_independent_energy_balance():
    result = toolbox_dispatch("toolbox.calculate", {"tool": "G04"})
    capacitance = result["outputs"]["capacitance_f"]
    assert .5 * capacitance * (400**2 - 300**2) == pytest.approx(100 * .02)


def test_capacitor_branch_complex_currents_obey_kcl():
    result = toolbox_dispatch("toolbox.calculate", {"tool": "X03"})
    point = result["outputs"]["spectrum"][0]
    current = sum(complex(x["current_real_a"], x["current_imag_a"]) for x in point["branches"])
    assert current == pytest.approx(3 + 0j, abs=1e-12)


def test_missing_fet_data_stays_unknown_and_no_total_efficiency():
    request = deepcopy(TOOL_DEFAULTS["X01"])
    request["devices"] = [{"name": "Only Rds known", "rds_on_ohm": .025}]
    result = toolbox_dispatch("toolbox.calculate", {"tool": "X01", "inputs": request})
    assert result["outputs"]["conduction_w"] == pytest.approx(.1)
    assert result["outputs"]["missing_terms"]
    assert result["outputs"]["full_device_loss_w"] is None
    assert "efficiency" not in result["outputs"]


def test_fra_import_preserves_phase_and_rejects_invalid_data(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = toolbox_dispatch("fra.import", {"text": "frequency_hz,magnitude_db,phase_deg\n10,20,-60\n100,0,-120\n1000,-20,-170\n"})
    assert result["measurement"].raw_phase_deg.tolist() == [-60, -120, -170]
    with pytest.raises(ValueError):
        toolbox_dispatch("fra.analyze", {"frequency_hz": [100, 10], "magnitude_db": [0, 1], "phase_deg": [0, -60]})


def test_fra_deembedding_unity_preserves_response():
    result = toolbox_dispatch("fra.deembed", {"synthetic_example": True,
        "controller": {"b": [1], "a": [1], "sample_rate_hz": 40000}})
    expected = result["measurement"].complex_response()
    deembedded = result["deembedded"]
    assert np.allclose(deembedded.equivalent_plant, expected)


def test_database_names_are_fixed_and_paths_confined(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(KeyError):
        toolbox_dispatch("database.read", {"name": "../../secret"})
    for path in ("../secret.csv", "/etc/passwd"):
        with pytest.raises(ValueError, match="工作区|相对路径"):
            toolbox_dispatch("fra.import", {"path": path})
    for name in DATABASE_FILES:
        result = toolbox_dispatch("database.read", {"name": name})
        assert result["data"]


def test_unsupported_action_is_explicit():
    with pytest.raises(ValueError, match="Unknown toolbox action"):
        toolbox_dispatch("spice.native", {})


def test_defaults_are_independent_copies():
    first = toolbox_dispatch("toolbox.defaults", {"tool": "X01"})
    first["devices"][0]["rds_on_ohm"] = 999
    assert toolbox_dispatch("toolbox.defaults", {"tool": "X01"})["devices"][0]["rds_on_ohm"] == .02


def test_quasi_pr_parallel_dc_gain_and_float32_runtime(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    config = {"kp": .2, "branches": [{"harmonic": 1, "kr": 10, "bandwidth_hz": 1},
                                     {"harmonic": 3, "kr": 5, "bandwidth_hz": 1}],
              "output_min": -1000, "output_max": 1000}
    result = toolbox_dispatch("control.quasi_pr", {"config": config, "frequency_hz": [0, 10, 50, 150],
         "error_samples": [1, 0, 0, 0, 0], "export_prefix": "exports/controller"})
    assert result["frequency_response"][0] == pytest.approx(.2, abs=1e-7)
    assert len(result["branch_responses"]) == 2
    assert len(result["sampled_output"]) == 5
    assert result["native_verification"].startswith("NOT_RUN")
    assert "NOT_RUN" in (tmp_path / "exports/controller.h").read_text()
    assert (tmp_path / "exports/controller.json").exists()
    with pytest.raises(ValueError, match="Nyquist"):
        toolbox_dispatch("control.quasi_pr", {"config": {"sample_rate_hz": 1000,
            "branches": [{"harmonic": 11, "kr": 1, "bandwidth_hz": 1}]}})


def test_catalog_defaults_match_current_kernel_definitions():
    from mobile_toolbox import CATALOG_DEFAULTS
    from pfc_design.three_phase.model import ThreePhaseConfig
    from pfc_design.three_phase.pll import PLLConfig, PLLScenario
    from pfc_design.three_phase.performance import LossParameters
    from dab_design.core import DABConfig
    from dab_design.optimization import TPSConstraints
    from llc_design.core.spec import LLCDesignSpec
    from llc_design.magnetics.transformer_designer import FerriteCoreInput, TransformerSynthesisSettings
    for cls in [ThreePhaseConfig, PLLConfig, PLLScenario, LossParameters, DABConfig,
                TPSConstraints, LLCDesignSpec, FerriteCoreInput, TransformerSynthesisSettings]:
        assert CATALOG_DEFAULTS[cls.__name__] == serializable(asdict(cls()))


def workflow_request(action):
    return {k: deepcopy(v) for k, v in next(e['request'] for e in EXAMPLES if e['request']['action'] == action).items() if k != 'action'}


def test_fra_exact_session_roundtrip_preserves_leading_delay_and_recomputes(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    request = workflow_request('fra.loop_save')
    request['controller']['b'] = [0, 1.0125, -.9875]
    saved = toolbox_dispatch('fra.loop_save', request)
    reopened = toolbox_dispatch('fra.loop_load', {'path': request['path']})
    assert reopened['source_identity'] == saved['source_identity']
    assert reopened['session']['controller']['b'][0] == 0
    np.testing.assert_allclose(reopened['loop_response'], saved['loop_response'])
    assert reopened['session'].keys().isdisjoint({'metrics', 'margin', 'validated', 'results'})
    document = json.loads(Path(request['path']).read_text())
    document['metrics'] = {'status': 'PASS'}
    Path(request['path']).write_text(json.dumps(document))
    with pytest.raises(ValueError, match='unsupported fields'):
        toolbox_dispatch('fra.loop_load', {'path': request['path']})


def test_fra_stale_identity_blocks_save_and_export_before_writing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    request = workflow_request('fra.loop_session')
    baseline = toolbox_dispatch('fra.loop_session', request)
    request['source_identity'] = baseline['source_identity']
    request['controller']['b'][0] += .1
    with pytest.raises(ValueError, match='Stale FRA'):
        toolbox_dispatch('fra.loop_save', {**request, 'path': 'must-not-exist.json'})
    with pytest.raises(ValueError, match='Stale FRA'):
        toolbox_dispatch('fra.research_export', {**request, 'export_prefix': 'must-not-exist'})
    assert not list(tmp_path.iterdir())


def test_fra_tuning_session_semantics_and_mismatch_gates(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    request = workflow_request('fra.tuning_map')
    analyzed = toolbox_dispatch('fra.tuning_map', request)
    assert analyzed['candidates']
    assert all(c['status'] == 'PREDICTION_ONLY_NOT_APPLIED' for c in analyzed['candidates'])
    blocked = deepcopy(request)
    blocked['scan']['measurement_type'] = 'unknown'
    result = toolbox_dispatch('fra.tuning_map', blocked)
    assert result['prediction_blocker'] and not result['candidates']
    session = deepcopy(analyzed['session'])
    second = deepcopy(session['scans'][0])
    second['name'] = 'Mismatched repeat'
    second['measurement']['magnitude_db'] = [v + 12 for v in second['measurement']['magnitude_db']]
    session['scans'].append(second); session['current_index'] = 1
    result = toolbox_dispatch('fra.tuning_map', {'session': session})
    assert result['mismatch']['status'] == 'mismatch'
    assert result['prediction_blocker'] and not result['candidates']
    with pytest.raises(ValueError, match='Stale FRA'):
        toolbox_dispatch('fra.tuning_save', {**blocked, 'path': 'stale.json', 'source_identity': analyzed['source_identity']})
    assert not (tmp_path / 'stale.json').exists()


def test_fra_research_scripts_preserve_snapshot_and_run_checks(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    import runpy
    request = workflow_request('fra.research_export')
    result = toolbox_dispatch('fra.research_export', request)
    assert len(result['exported']) == 3
    python_path = next(Path(p) for p in result['exported'] if p.endswith('.py'))
    matlab_path = next(Path(p) for p in result['exported'] if p.endswith('.m'))
    code = python_path.read_text()
    assert result['source_identity'] in code
    assert 'NOT_RUN' in code
    assert 'z^-1' in matlab_path.read_text()
    # Generated code is an output of the trusted exporter, not imported user code.
    namespace = runpy.run_path(str(python_path))
    assert namespace
    with pytest.raises(ValueError, match='工作区'):
        toolbox_dispatch('fra.research_export', {**request, 'export_prefix': '../escape'})


def test_inline_fra_source_identity_is_stable_between_runs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    request = workflow_request('fra.loop_session')
    request.pop('synthetic_example')
    request['text'] = 'frequency_hz,magnitude_db,phase_deg\n10,20,-60\n100,0,-120\n1000,-20,-170\n'
    first = toolbox_dispatch('fra.loop_session', request)
    second = toolbox_dispatch('fra.loop_session', {**request, 'source_identity': first['source_identity']})
    assert first['source_identity'] == second['source_identity']


def test_fra_requested_step_uses_original_fit_confidence_and_link_gates(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    request = workflow_request('fra.loop_session')
    result = toolbox_dispatch('fra.loop_session', {**request, 'step_enabled': True, 'step_max_order': 3, 'step_samples': 300})
    assert result['fitted_plant'] is not None
    assert result['linked_model'] is not None
    assert result['step_status'] == result['linked_model'].step_status
    if result['linked_model'].step is not None:
        assert result['linked_model'].step.stable
    assert 'hardware' in result['warnings'][1]
