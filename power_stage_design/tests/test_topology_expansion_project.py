"""User-facing project/CLI contracts for the independent T23/T24 models."""
from __future__ import annotations
import copy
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
from power_stage_design.models import DesignInputs, ModelDomainError
from power_stage_design.project import project_document, read_project, save_project, write_json
from power_stage_design.report import write_report
from power_stage_design.topologies import calculate_stage

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples" / "power_stage_design"
CASES = ["four-switch-buck", "four-switch-boost", "four-switch-unity", "active-clamp-flyback"]


def snapshot(path):
    for block in re.findall(r"<pre>(.*?)</pre>", path.read_text(encoding="utf-8"), re.S):
        data = json.loads(html.unescape(block))
        if "inputs" in data and "component_assessments" in data:
            return data
    raise AssertionError("Missing reproducible report snapshot")


@pytest.mark.parametrize("name", CASES)
def test_public_project_cli_and_roundtrip(name, tmp_path):
    original = EXAMPLES / (name + ".json")
    inputs, document = read_project(original)
    result = calculate_stage(inputs)
    keys = {"Q1", "Q2", "Q3", "Q4"} if inputs.topology == "T23" else {"Q1", "Q2"}
    assert set(document["switch_devices"]) == keys
    assert all(record["data_kind"] == "datasheet" for record in document["switch_devices"].values())
    saved = tmp_path / (name + ".json")
    save_project(inputs, saved, switch_devices=document["switch_devices"])
    restored_inputs, restored = read_project(saved)
    assert restored_inputs == inputs
    assert restored["switch_devices"] == document["switch_devices"]
    installed_cli = Path(sysconfig.get_path("scripts")) / ("power-stage-design.exe" if os.name == "nt" else "power-stage-design")
    assert installed_cli.is_file(), f"Installed console entry point is missing: {installed_cli}"
    for entry_name, command in (("module", [sys.executable, "-m", "power_stage_design"]),
                                ("installed", [str(installed_cli)])):
        output = tmp_path / (name + "-" + entry_name + ".html")
        run = subprocess.run([*command, str(saved), "--report", str(output)], cwd=ROOT,
                             text=True, encoding="utf-8", capture_output=True, timeout=90,
                             env=dict(os.environ, PYTHONUTF8="1"))
        assert run.returncode == 0, run.stderr
        data = snapshot(output)
        assert data["design_id"] == result.design_id
        assert data["switch_devices"] == restored["switch_devices"]
        assert set(data["switch_assessment"]["devices"]) == keys
        assert data["switch_assessment"]["conduction_loss_w"] > 0
        assert data["switch_assessment"]["total_loss_w"] is None
        assert data["switch_assessment"]["thermal_status"] == "UNKNOWN"
        assert not any(data["switch_assessment"]["devices"][key]["rating_violations"] for key in keys)


@pytest.mark.parametrize("name", ["four-switch-buck", "active-clamp-flyback"])
def test_restored_loss_is_recomputed_and_notes_escaped(name, tmp_path):
    inputs, document = read_project(EXAMPLES / (name + ".json"))
    baseline = tmp_path / "baseline.html"
    write_report(calculate_stage(inputs), baseline, switch_devices=document["switch_devices"])
    old = snapshot(baseline)["switch_assessment"]
    changed = copy.deepcopy(document["switch_devices"])
    changed["Q2"]["rds_on_ohm"] *= 2
    changed["Q2"]["source_note"] = '<script>alert("untrusted")</script>'
    doc = project_document(inputs, switch_devices=changed)
    doc["result_identity"] = "stale historical identity"
    project = tmp_path / "edited.json"
    write_json(doc, project)
    restored_inputs, restored = read_project(project)
    output = tmp_path / "edited.html"
    write_report(calculate_stage(restored_inputs), output, switch_devices=restored["switch_devices"])
    data = snapshot(output)
    assert data["design_id"] != "stale historical identity"
    losses = data["switch_assessment"]
    assert losses["devices"]["Q2"]["known_conduction_loss_w"] == pytest.approx(2*old["devices"]["Q2"]["known_conduction_loss_w"])
    assert losses["devices"]["Q1"]["known_conduction_loss_w"] == old["devices"]["Q1"]["known_conduction_loss_w"]
    assert '<script>' not in output.read_text(encoding="utf-8")


def test_new_records_and_options_cannot_leak_to_old_topologies():
    old, document = read_project(EXAMPLES / "buck-loop.json")
    assert old.design_id == "3999e680cbe7f7dc5c19"
    saved = project_document(old, loop_settings=document["loop_settings"])
    assert "switch_devices" not in saved
    assert "four_switch_options" not in saved["inputs"]
    assert "active_clamp_options" not in saved["inputs"]
    with pytest.raises(ValueError, match="T23 or T24"):
        project_document(old, switch_devices={})
    with pytest.raises(ModelDomainError, match="T23"):
        calculate_stage(replace(old, four_switch_options={"modulation":"auto"}))
    with pytest.raises(ModelDomainError, match="T24"):
        calculate_stage(replace(old, active_clamp_options={"clamp_capacitance_f":10e-6}))
    with pytest.raises(ModelDomainError, match="Only one"):
        replace(old, four_switch_options={}, active_clamp_options={})


def test_invalid_record_is_rejected_without_replacing_saved_file(tmp_path):
    inputs, document = read_project(EXAMPLES / "four-switch-buck.json")
    target = tmp_path / "retained.json"
    save_project(inputs,target,switch_devices=document["switch_devices"])
    original = target.read_bytes()
    invalid = copy.deepcopy(document["switch_devices"])
    invalid["Q4"]["rds_on_ohm"] = -1
    with pytest.raises(ValueError):
        save_project(inputs,target,switch_devices=invalid)
    assert target.read_bytes() == original
    with pytest.raises(ValueError, match="independent"):
        project_document(inputs,selected_device={})
    with pytest.raises(ValueError, match="T22"):
        project_document(inputs,synchronous_buck_devices={})
