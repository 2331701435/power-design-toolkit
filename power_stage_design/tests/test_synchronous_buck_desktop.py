"""Real Qt entry, editable datasheet records, fresh restore, and T01 isolation."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
qt = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QCoreApplication, QEvent

from power_stage_design.gui import PRESETS, PowerStageMainWindow
from power_stage_design.project import read_project


@pytest.fixture(scope="module")
def app():
    application = qt.QApplication.instance() or qt.QApplication([])
    yield application
    application.processEvents()


@pytest.fixture
def window(app):
    view = PowerStageMainWindow()
    view.show()
    app.processEvents()
    yield view
    view.close()
    view.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def synthetic_records():
    def device(name, resistance):
        return {"part_number": name, "data_kind": "synthetic", "source_url": None,
                "source_note": "Synthetic arithmetic validation only; not a physical MOSFET",
                "junction_temperature_c": 25.0, "gate_voltage_v": 10.0,
                "gate_resistance_ohm": None, "voltage_rating_v": 30.0,
                "current_rating_a": 10.0, "rds_on_ohm": resistance,
                "rds_reference_temperature_c": 25.0, "rds_reference_gate_voltage_v": 10.0,
                "rds_temperature_coefficient_per_c": None, "rds_temperature_note": None,
                "switching": None}
    return {"Q1": device("Synthetic Q1 25mOhm", .025), "Q2": device("Synthetic Q2 12mOhm", .012)}


def select_t22(window):
    window.topology_combo.setCurrentIndex(window.topology_combo.findData("T22"))
    window.preset_button.click()
    assert window.result is not None, window.status.text()
    assert window.result.topology_id == "T22"


def save_evidence(app, window, name):
    folder = os.environ.get("PSD_EVIDENCE_DIR")
    if folder:
        path = Path(folder)
        path.mkdir(parents=True, exist_ok=True)
        app.processEvents()
        assert window.grab().save(str(path / name))


def test_topology_entry_q2_waveform_and_scope(app, window):
    select_t22(window)
    assert "ΔIL,pp=0.6205674 A" in window.status.text()
    assert window.tabs.isTabVisible(window.synchronous_buck_tab_index)
    assert not window.tabs.isTabEnabled(window.tabs.indexOf(window.loop_tab))
    assert not window.suggest_button.isEnabled()
    window.select_component("Q2")
    assert window.component_combo.currentData() == "Q2"
    assert window.result.stress["Q2"]["current_min_a"] < 0
    assert float(window.stress_table.item(0, 4).text()) == pytest.approx(2.295369, abs=1e-6)
    items = window.current_plot.listDataItems()
    assert len(items) == 1
    time_values, currents = items[0].getData()
    expected_time, expected_current = window.result.waveforms["Q2"].current_a.sample(count=800, periods=2)
    np.testing.assert_array_equal(time_values, expected_time)
    np.testing.assert_array_equal(currents, expected_current)
    assert window.synchronous_buck_editor.last_assessment["total_loss_w"] is None
    save_evidence(app, window, "synchronous-buck-q2.png")


def test_independent_records_edit_save_restore_report_and_legacy(app, window, tmp_path):
    # An old single-device selection must not silently become Q1's T22 record.
    window.device_combo.setCurrentIndex(1)
    select_t22(window)
    window.synchronous_buck_editor.restore(synthetic_records())
    window.calculate()
    editor = window.synchronous_buck_editor
    expected = editor.record()
    assert editor.last_assessment["known_conduction_loss_w"] == pytest.approx(.1573089354751, rel=1e-7)
    assert editor.last_assessment["total_loss_w"] is None
    assert editor.last_assessment["devices"]["Q2"]["known_switching_loss_w"] is None
    target = tmp_path / "sync.json"
    window.save_to(target)
    inputs, document = read_project(target)
    assert inputs.topology == "T22"
    assert document["selected_device"] is None
    assert document["synchronous_buck_devices"] == expected
    assert document["loop_request"] is None
    editor.editors["Q2"]["rds_on_ohm"].setText("0.02")
    assert window.result is None
    window.calculate()
    assert editor.last_assessment["known_conduction_loss_w"] != pytest.approx(.1573089354751)
    window.open_from(target)
    assert editor.record() == expected
    assert window.result.topology_id == "T22"
    assert editor.last_assessment["known_conduction_loss_w"] == pytest.approx(.1573089354751, rel=1e-7)
    report = tmp_path / "sync.html"
    window.report_to(report)
    content = report.read_text()
    assert "T22" in content and "Synthetic Q1 25mOhm" in content and "Synthetic Q2 12mOhm" in content
    window.tabs.setCurrentIndex(window.synchronous_buck_tab_index)
    save_evidence(app, window, "synchronous-buck-datasheet-editor.png")
    legacy = Path(__file__).resolve().parents[2] / "examples/power_stage_design/buck-loop.json"
    window.open_from(legacy)
    assert window.result.topology_id == "T01"
    assert window.result.design_id == "3999e680cbe7f7dc5c19"
    assert "D1" in window.result.waveforms and "Q2" not in window.result.waveforms
    assert window.synchronous_buck_devices() is None
    assert editor.record() == {"Q1": None, "Q2": None}
    assert not window.tabs.isTabVisible(window.synchronous_buck_tab_index)
    assert window.tabs.isTabEnabled(window.tabs.indexOf(window.loop_tab))
    legacy_saved = tmp_path / "legacy.json"
    window.save_to(legacy_saved)
    assert "synchronous_buck_devices" not in json.loads(legacy_saved.read_text())


def test_invalid_device_text_and_modal_snapshot_do_not_export_old_losses(window, tmp_path):
    select_t22(window)
    window.synchronous_buck_editor.restore(synthetic_records())
    window.calculate()
    token = window._modal_revision()
    window.synchronous_buck_editor.editors["Q1"]["rds_on_ohm"].setText("not-a-number")
    assert window._modal_revision() != token
    assert window.result is None
    assert window.synchronous_buck_editor.last_assessment is None
    assert not window.report_action.isEnabled()
    for method, suffix in ((window.save_to, "json"), (window.report_to, "html")):
        target = tmp_path / ("invalid." + suffix)
        with pytest.raises(ValueError):
            method(target)
        assert not target.exists()
    window.synchronous_buck_editor.editors["Q1"]["rds_on_ohm"].setText("0.025")
    window.calculate()
    assert window.result is not None
    assert window.synchronous_buck_editor.last_assessment["known_conduction_loss_w"] == pytest.approx(.1573089354751, rel=1e-7)


def test_background_save_keeps_independent_device_snapshot(app, window, tmp_path):
    select_t22(window)
    window.synchronous_buck_editor.restore(synthetic_records())
    window.calculate()
    target = tmp_path / "async-save.json"
    expected = window.synchronous_buck_devices()
    window._start_project_save(target)
    deadline = time.monotonic() + 10
    while window._jobs:
        app.processEvents()
        assert time.monotonic() < deadline, window.status.text()
        time.sleep(.005)
    assert target.exists(), window.status.text()
    assert json.loads(target.read_text())["synchronous_buck_devices"] == expected


def test_switching_reference_form_roundtrip_and_low_side_unknown(window, tmp_path):
    select_t22(window)
    records = synthetic_records()
    for key in ("Q1", "Q2"):
        records[key]["gate_resistance_ohm"] = 2.0
        records[key]["switching"] = {
            "eon_j": .2e-6, "eoff_j": .1e-6,
            "reference_voltage_v": 12.0, "reference_current_a": 3.0,
            "reference_temperature_c": 25.0, "reference_gate_voltage_v": 10.0,
            "reference_gate_resistance_ohm": 2.0,
            "source_url": None, "source_note": "Synthetic hard-switching arithmetic only",
            "scaling_assumption": "Linear V*I only within supported ratio range",
            "energy_scope": "Synthetic combined event energy; no additional Coss or Qrr term",
        }
    editor = window.synchronous_buck_editor
    editor.restore(records)
    window.calculate()
    assert editor.last_assessment["devices"]["Q1"]["known_switching_loss_w"] is not None
    assert editor.last_assessment["devices"]["Q2"]["known_switching_loss_w"] is None
    snapshot = editor.record()
    target = tmp_path / "energy-references.json"
    window.save_to(target)
    editor.editors["Q1"]["switching.reference_current_a"].setText("1")
    window.calculate()
    assert editor.last_assessment["devices"]["Q1"]["known_switching_loss_w"] is None
    window.open_from(target)
    assert editor.record() == snapshot
    assert editor.last_assessment["devices"]["Q1"]["known_switching_loss_w"] is not None
    assert editor.last_assessment["devices"]["Q2"]["total_loss_w"] is None


def invalid_temperature_records():
    records = synthetic_records()
    records["Q1"].update(
        junction_temperature_c=-40.0,
        rds_temperature_coefficient_per_c=1.0,
        rds_temperature_note="Deliberately invalid synthetic coefficient for negative resistance rejection",
    )
    return records


def test_nonpositive_temperature_resistance_rejects_current_result_and_exports(window, tmp_path):
    select_t22(window)
    window.synchronous_buck_editor.restore(invalid_temperature_records())
    window.calculate()
    assert window.result is None
    assert window.synchronous_buck_editor.last_assessment is None
    assert "未得到有效设计" in window.status.text()
    assert not window.save_action.isEnabled()
    assert not window.report_action.isEnabled()
    for method, suffix in ((window.save_to, "json"), (window.report_to, "html")):
        target = tmp_path / ("invalid-temperature." + suffix)
        with pytest.raises(ValueError):
            method(target)
        assert not target.exists()
    window.synchronous_buck_editor.restore(synthetic_records())
    window.calculate()
    assert window.result is not None
    assert window.save_action.isEnabled() and window.report_action.isEnabled()


@pytest.mark.parametrize("background", [False, True])
def test_open_invalid_temperature_project_preserves_current_stage_and_devices(app, window, tmp_path, background):
    select_t22(window)
    window.synchronous_buck_editor.restore(synthetic_records())
    window.calculate()
    good = tmp_path / "current.json"
    window.save_to(good)
    previous_result = window.result
    previous_devices = window.synchronous_buck_devices()
    previous_loss = window.synchronous_buck_editor.last_assessment
    document = json.loads(good.read_text())
    document["synchronous_buck_devices"] = invalid_temperature_records()
    bad = tmp_path / "invalid-temperature-project.json"
    bad.write_text(json.dumps(document))
    if background:
        window._start_project_open(bad)
        deadline = time.monotonic() + 10
        while window._jobs:
            app.processEvents()
            assert time.monotonic() < deadline, window.status.text()
            time.sleep(.005)
        assert "项目未载入" in window.status.text()
    else:
        with pytest.raises(ValueError):
            window.open_from(bad)
    assert window.result is previous_result
    assert window.synchronous_buck_devices() == previous_devices
    assert window.synchronous_buck_editor.last_assessment == previous_loss
    assert window.save_action.isEnabled() and window.report_action.isEnabled()


def test_gui_module_main_entry_opens_public_project_in_fresh_process(tmp_path):
    """Run the real public GUI main, event loop, project restore and shutdown."""
    import subprocess
    import sys

    repo = Path(__file__).resolve().parents[2]
    project = repo / "examples/power_stage_design/synchronous-buck-datasheet.json"
    evidence = Path(os.environ.get("PSD_EVIDENCE_DIR", str(tmp_path)))
    evidence.mkdir(parents=True, exist_ok=True)
    screenshot = evidence / "synchronous-buck-module-entry.png"
    script = r'''
import json
import math
import sys
import time
import traceback
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from power_stage_design import __main__ as entry
from power_stage_design.gui import PowerStageMainWindow

project, screenshot = sys.argv[1:]
source = json.loads(Path(project).read_text())
sys.argv = ["power-stage-design", project]
app = QApplication(sys.argv)
outcome = {"verified": False, "project": project}
deadline = time.monotonic() + 15


def failure(message):
    outcome["error"] = message
    app.exit(1)


def verify_visible_window():
    try:
        candidates = [widget for widget in app.topLevelWidgets()
                      if isinstance(widget, PowerStageMainWindow) and widget.isVisible()]
        if not candidates:
            if time.monotonic() >= deadline:
                raise AssertionError("PowerStageMainWindow did not become visible")
            QTimer.singleShot(25, verify_visible_window)
            return
        assert len(candidates) == 1
        window = candidates[0]
        assert window.result is not None, window.status.text()
        assert window.result.topology_id == "T22"
        assert {"Q1", "Q2"} <= window.result.waveforms.keys()
        assert "D1" not in window.result.waveforms
        assert math.isclose(window.result.duty, 5 / 12, rel_tol=1e-12)
        assert math.isclose(window.result.metrics["inductor_ripple_pp_a"], .6205673758865249, rel_tol=1e-12)
        devices = window.synchronous_buck_devices()
        assert devices == source["synchronous_buck_devices"]
        assert devices["Q1"]["part_number"] == "CSD17308Q3"
        assert devices["Q2"]["part_number"] == "CSD17577Q3A"
        assessment = window.synchronous_buck_editor.last_assessment
        assert assessment is not None
        ripple = (12 - 5) * (5 / 12) / (47e-6 * 100e3)
        mean_square = 3 ** 2 + ripple ** 2 / 12
        expected_conduction = mean_square * ((5 / 12) * .0118 + (7 / 12) * .0064)
        assert math.isclose(assessment["conduction_loss_w"], expected_conduction, rel_tol=1e-12)
        assert assessment["devices"]["Q1"]["known_switching_loss_w"] is None
        assert assessment["devices"]["Q2"]["known_switching_loss_w"] is None
        assert assessment["total_loss_w"] is None
        window.tabs.setCurrentIndex(window.synchronous_buck_tab_index)
        outcome.update(topology=window.result.topology_id,
                       design_id=window.result.design_id,
                       devices={key: devices[key]["part_number"] for key in ("Q1", "Q2")},
                       conduction_loss_w=assessment["conduction_loss_w"],
                       total_loss_w=None)
        QTimer.singleShot(50, lambda: capture_and_quit(window))
    except BaseException:
        failure(traceback.format_exc())


def capture_and_quit(window):
    try:
        assert window.isVisible()
        assert window.grab().save(screenshot)
        outcome.update(verified=True, screenshot=screenshot)
        app.quit()
    except BaseException:
        failure(traceback.format_exc())


QTimer.singleShot(0, verify_visible_window)
QTimer.singleShot(16000, lambda: failure("GUI entry watchdog timeout"))
try:
    outcome["entry_returncode"] = entry.main()
except BaseException:
    outcome["error"] = traceback.format_exc()
    outcome["entry_returncode"] = 1
print("GUI_ENTRY_EVIDENCE=" + json.dumps(outcome, ensure_ascii=False))
raise SystemExit(0 if outcome.get("verified") and outcome["entry_returncode"] == 0 and "error" not in outcome else 1)
'''
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONDONTWRITEBYTECODE="1")
    completed = subprocess.run([sys.executable, "-c", script, str(project), str(screenshot)],
                               cwd=repo, env=env, capture_output=True, text=True, timeout=25)
    assert completed.returncode == 0, completed.stdout + "\n" + completed.stderr
    lines = [line for line in completed.stdout.splitlines() if line.startswith("GUI_ENTRY_EVIDENCE=")]
    assert len(lines) == 1, completed.stdout
    receipt = json.loads(lines[0].split("=", 1)[1])
    assert receipt["verified"] and receipt["entry_returncode"] == 0
    assert screenshot.stat().st_size > 0
    (evidence / "synchronous-buck-module-entry.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2))
