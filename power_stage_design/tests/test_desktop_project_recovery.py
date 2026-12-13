"""Drive project overwrite and recovery through Qt, replacing only file choosers and alerts."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
qt = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QCoreApplication, QEvent

from power_stage_design.gui import PRESETS, PowerStageMainWindow
from power_stage_design.project import read_project, save_project

EXAMPLE = Path(__file__).resolve().parents[2] / "examples/power_stage_design/synchronous-buck-datasheet.json"


@pytest.fixture(scope="module")
def app():
    return qt.QApplication.instance() or qt.QApplication([])


@pytest.fixture
def desktop(app, monkeypatch):
    warnings = []
    monkeypatch.setattr(qt.QMessageBox, "warning", lambda *args: warnings.append(args[1:]))
    window = PowerStageMainWindow()
    window.show()
    app.processEvents()
    yield window, warnings
    window.close()
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def settle(app, window):
    deadline = time.monotonic() + 20
    while window._jobs or window._timer.isActive():
        app.processEvents()
        assert time.monotonic() < deadline, window.status.text()
        time.sleep(.002)
    app.processEvents()


def choose(monkeypatch, path, *, opening=False):
    calls = []

    def dialog(*args, **kwargs):
        calls.append(args)
        return str(path), ""

    name = "getOpenFileName" if opening else "getSaveFileName"
    monkeypatch.setattr(qt.QFileDialog, name, dialog)
    return calls


def test_toolbar_backup_roundtrip_preserves_device_sources_and_keeps_current_file(
    desktop, app, tmp_path, monkeypatch,
):
    window, warnings = desktop
    path = tmp_path / "同步 Buck 项目.json"
    history = path.with_name(path.name + ".backups")
    window.open_from(EXAMPLE)
    settle(app, window)
    initial = window.result
    devices = window.synchronous_buck_devices()
    assert initial.topology_id == "T22" and devices["Q1"]["source_url"]
    window.save_to(path)
    assert not history.exists()
    # Noncanonical JSON whitespace and CRLF must survive byte-for-byte.
    previous = b"  " + path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    path.write_bytes(previous)
    window.set_inputs(PRESETS["T01"])
    calls = choose(monkeypatch, path)
    window.save_action.trigger()
    settle(app, window)
    assert len(calls) == 1
    assert read_project(path)[0].topology == "T01", window.status.text()
    current = path.read_bytes()
    (backup,) = history.glob("*.json")
    assert backup.read_bytes() == previous

    calls = choose(monkeypatch, backup, opening=True)
    assert window.backup_action.text() == "打开备份"
    window.backup_action.trigger()
    settle(app, window)
    assert len(calls) == 1
    assert window.result is not initial and window.result.design_id == initial.design_id
    assert window.result.topology_id == "T22" and "Q2" in window.result.waveforms
    assert window.synchronous_buck_devices() == devices
    assert path.read_bytes() == current and backup.read_bytes() == previous

    # A subsequent explicit synchronous save must preserve both generations.
    window.save_to(path)
    assert read_project(path)[0].topology == "T22"
    assert sorted(p.read_bytes() for p in history.glob("*.json")) == sorted([previous, current])
    assert not warnings


@pytest.mark.parametrize("problem", ["truncated", "future-version", "backup-path-blocked"])
def test_failed_overwrite_preserves_file_and_active_design(
    desktop, app, tmp_path, monkeypatch, problem,
):
    window, warnings = desktop
    target = tmp_path / "existing.json"
    history = target.with_name(target.name + ".backups")
    original = EXAMPLE.read_bytes()
    if problem == "truncated":
        original = original[:80]
    elif problem == "future-version":
        original = json.dumps({**json.loads(original), "schema_version": 999}).encode()
    else:
        history.write_bytes(b"existing unrelated file")
    target.write_bytes(original)
    window.set_inputs(PRESETS["T01"])
    current = window.result
    status = window.status.text()
    calls = choose(monkeypatch, target)
    window.save_action.trigger()
    settle(app, window)
    assert len(calls) == 1
    assert target.read_bytes() == original
    assert window.result is current and window.report_action.isEnabled()
    assert warnings or (window.status.text() != status and "未保存" in window.status.text())
    if problem == "backup-path-blocked":
        assert history.read_bytes() == b"existing unrelated file"
    else:
        assert not list(history.glob("*.json"))


@pytest.mark.parametrize("existing", [False, True])
def test_external_save_before_worker_delivery_is_never_clobbered(
    desktop, app, tmp_path, existing,
):
    window, warnings = desktop
    path = tmp_path / "external.json"
    if existing:
        path.write_bytes(EXAMPLE.read_bytes())
    window.set_inputs(PRESETS["T01"])
    current = window.result
    window._start_project_save(path)
    # Wait for the reader to close its Windows file handle without dispatching
    # the queued Qt result. A second writer can now replace the target exactly
    # between validation and commit, even on a filesystem with mandatory locks.
    assert window._pool.waitForDone(10_000)
    assert window._jobs
    save_project(PRESETS["T02"], path)
    newer = path.read_bytes()
    settle(app, window)
    assert path.read_bytes() == newer
    assert window.result is current
    assert warnings or "未保存" in window.status.text()


def test_cancel_backup_chooser_preserves_design_and_files(desktop, app, tmp_path, monkeypatch):
    window, warnings = desktop
    path = tmp_path / "cancel.json"
    window.set_inputs(PRESETS["T22"])
    window.save_to(path)
    window.set_inputs(PRESETS["T01"])
    window.save_to(path)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*.json")}
    current = window.result
    calls = choose(monkeypatch, "", opening=True)
    window.backup_action.trigger()
    settle(app, window)
    assert len(calls) == 1
    assert window.result is current and not warnings
    assert {p: p.read_bytes() for p in tmp_path.rglob("*.json")} == before
