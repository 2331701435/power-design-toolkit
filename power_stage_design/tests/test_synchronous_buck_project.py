"""Public entry point and persisted evidence contract for independent T22."""
from __future__ import annotations

import html
import json
import os
import re
import subprocess
import sys
import sysconfig
from dataclasses import replace
from pathlib import Path

import pytest

from power_stage_design.models import DesignInputs
from power_stage_design.project import project_document, read_project, save_project, write_json
from power_stage_design.report import write_report
from power_stage_design.synchronous_buck_losses import example_synthetic_devices
from power_stage_design.topologies import calculate_stage

ROOT = Path(__file__).resolve().parents[2]
INPUTS = DesignInputs('T22', 12, 5, 3, 100e3, 47e-6)


def snapshot(path):
    text = path.read_text(encoding='utf-8')
    data = re.search(r'<h2>可复现数据</h2><pre>(.*?)</pre>', text, re.S)
    assert data
    return json.loads(html.unescape(data.group(1)))


def test_saved_devices_round_trip_and_report_recompute(tmp_path):
    devices = example_synthetic_devices()
    project = tmp_path / 'project.json'
    save_project(INPUTS, project, synchronous_buck_devices=devices)
    document = json.loads(project.read_text())
    document['result_identity'] = 'historical-only-not-a-result'
    write_json(document, project)
    inputs, restored = read_project(project)
    assert inputs == INPUTS
    assert restored['synchronous_buck_devices']['Q1']['rds_on_ohm'] == .025
    assert restored['synchronous_buck_devices']['Q2']['rds_on_ohm'] == .012
    report = tmp_path / 'report.html'
    write_report(calculate_stage(inputs), report,
                 synchronous_buck_devices=restored['synchronous_buck_devices'])
    data = snapshot(report)
    assert data['design_id'] != 'historical-only-not-a-result'
    assert data['synchronous_buck_devices'] == restored['synchronous_buck_devices']
    losses = data['synchronous_buck_assessment']
    expected = (3**2 + (.6205673758865249**2)/12) * ((5/12)*.025 + (7/12)*.012)
    assert losses['known_conduction_loss_w'] == pytest.approx(expected)
    assert losses['total_loss_w'] is None
    assert set(data['component_assessments']) >= {'Q1', 'Q2'}
    assert 'D1' not in data['stress']


def test_real_module_cli_and_installed_entry_point(tmp_path):
    project = tmp_path / 'project.json'
    save_project(INPUTS, project, synchronous_buck_devices=example_synthetic_devices())
    installed_cli = Path(sysconfig.get_path('scripts')) / ('power-stage-design.exe' if os.name == 'nt' else 'power-stage-design')
    assert installed_cli.is_file(), f'Installed console entry point is missing: {installed_cli}'
    for name, command in [('module', [sys.executable, '-m', 'power_stage_design']),
                          ('installed', [str(installed_cli)])]:
        report = tmp_path / f'{name}.html'
        run = subprocess.run([*command, str(project), '--report', str(report)], cwd=ROOT,
                             env=dict(os.environ, QT_QPA_PLATFORM='offscreen'),
                             text=True, capture_output=True, timeout=60)
        assert run.returncode == 0, run.stderr
        assert str(report) in run.stdout
        assert snapshot(report)['inputs']['topology'] == 'T22'
        assert snapshot(report)['synchronous_buck_assessment']['total_loss_w'] is None


def test_legacy_t01_project_and_identity_are_unchanged(tmp_path):
    inputs, old = read_project(ROOT / 'examples/power_stage_design/buck-loop.json')
    assert 'synchronous_buck_devices' not in old
    result = calculate_stage(inputs)
    assert result.design_id == '3999e680cbe7f7dc5c19'
    assert result.model_version == 'psd-piecewise-2'
    assert 'D1' in result.waveforms and 'Q2' not in result.waveforms
    resaved = project_document(inputs, loop_settings=old['loop_settings'])
    assert 'synchronous_buck_devices' not in resaved
    report = tmp_path / 'old.html'
    write_report(result, report)
    assert 'synchronous_buck_assessment' not in snapshot(report)
    assert calculate_stage(replace(inputs, iout_a=.001)).mode == 'DCM'


def test_unknown_devices_stay_unknown_and_records_are_topology_scoped(tmp_path):
    report = tmp_path / 'unknown.html'
    write_report(calculate_stage(INPUTS), report)
    assert snapshot(report)['synchronous_buck_assessment']['total_loss_w'] is None
    assert snapshot(report)['synchronous_buck_devices'] == {'Q1': None, 'Q2': None}
    with pytest.raises(ValueError, match='T22'):
        project_document(replace(INPUTS, topology='T01'), synchronous_buck_devices={})
    with pytest.raises(ValueError, match='independent'):
        project_document(INPUTS, selected_device={})


def test_invalid_saved_evidence_rejected_before_report(tmp_path):
    document = project_document(INPUTS)
    document['synchronous_buck_devices'] = {'Q1': {'rds_on_ohm': -1}}
    project = tmp_path / 'invalid.json'
    write_json(document, project)
    report = tmp_path / 'must-not-exist.html'
    run = subprocess.run([sys.executable, '-m', 'power_stage_design', str(project), '--report', str(report)],
                         cwd=ROOT, text=True, capture_output=True, timeout=60)
    assert run.returncode != 0
    assert not report.exists()


def test_report_escapes_device_notes(tmp_path):
    devices = example_synthetic_devices()
    devices['Q1']['source_note'] = '<script>alert("untrusted note")</script>'
    report = tmp_path / 'escaped.html'
    write_report(calculate_stage(INPUTS), report, synchronous_buck_devices=devices)
    text = report.read_text(encoding='utf-8')
    assert '<script>' not in text
    assert '&lt;script&gt;' in text


def test_impossible_temperature_resistance_rejected_before_save_or_restore(tmp_path):
    project = tmp_path / 'retained.json'
    save_project(INPUTS, project)
    original = project.read_bytes()
    devices = example_synthetic_devices()
    devices['Q1'].update(junction_temperature_c=-40,
                         rds_temperature_coefficient_per_c=.1,
                         rds_temperature_note='Deliberately invalid synthetic extrapolation')
    with pytest.raises(ValueError, match='positive'):
        save_project(INPUTS, project, synchronous_buck_devices=devices)
    assert project.read_bytes() == original
    invalid = json.loads(original)
    invalid['synchronous_buck_devices'] = devices
    candidate = tmp_path / 'invalid-temperature.json'
    write_json(invalid, candidate)
    with pytest.raises(ValueError, match='positive'):
        read_project(candidate)
