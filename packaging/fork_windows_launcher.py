"""Fork-only Windows entry; retain upstream qualification and add T22-T24.

This module is included with ``--paths packaging``. The ordinary upstream
launcher/version and its publication pause remain unchanged.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sys
import tempfile
from dataclasses import asdict, replace
from html import unescape
from pathlib import Path

import launcher as upstream_launcher

EXAMPLE_NAMES = (
    "synchronous-buck-datasheet.json", "four-switch-buck.json",
    "four-switch-boost.json", "four-switch-unity.json", "active-clamp-flyback.json",
)


def resource_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parents[1] / "build/fork-windows/resources"


def load_identity() -> dict:
    from llc_design import __version__
    value = json.loads((resource_root() / "FORK_RELEASE.json").read_text(encoding="utf-8"))
    if (value.get("schema") != 1 or value.get("repository") != "2331701435/power-design-toolkit"
            or value.get("base_app_version") != __version__
            or not value.get("release_tag", "").startswith(f"desktop-v{__version__}-topology-alpha.")
            or len(value.get("source_commit", "")) != 40):
        raise RuntimeError("Fork release identity is missing or invalid")
    return value


def _exercise_topologies(directory: Path, identity: dict) -> dict:
    import numpy as np
    from PySide6.QtWidgets import QApplication
    from llc_design.gui import theme
    from llc_design.gui.lifetime import dispose_widgets
    from power_stage_design.gui import PowerStageMainWindow
    from power_stage_design.models import ModelDomainError
    from power_stage_design.topologies import calculate_stage
    from power_stage_design import active_clamp_flyback, four_switch_buck_boost, multi_switch_losses
    from power_stage_design import synchronous_buck_losses, gui, project, topologies

    app = QApplication.instance() or QApplication(["PowerDesignToolkit-Fork", "--self-test"])
    theme.apply_app_theme(app)
    modules = (active_clamp_flyback, four_switch_buck_boost, multi_switch_losses,
               synchronous_buck_losses, gui, project, topologies)
    upstream_launcher._require_frozen_module_origins({m.__name__: m for m in modules})
    window = PowerStageMainWindow()
    window.resize(1200, 800)
    window.show()
    app.processEvents()
    evidence = {}
    require = upstream_launcher._require

    def settle():
        upstream_launcher._wait_for_worker(lambda: not window._jobs and not window._timer.isActive(), 90)
        app.processEvents()
        require(window.result is not None, window.status.text())

    try:
        for name in EXAMPLE_NAMES:
            source = resource_root() / "fork_examples/power_stage_design" / name
            expected_source = identity["resource_sha256"]["fork_examples/power_stage_design/" + name]
            require(hashlib.sha256(source.read_bytes()).hexdigest() == expected_source, "bundled example hash differs")
            window.open_from(source)
            settle()
            result = window.result
            topology = result.topology_id
            editor = window.synchronous_buck_editor if topology == "T22" else window.multi_switch_editor
            records = editor.record()
            assessment = editor.last_assessment
            require(assessment["total_loss_w"] is None, "partial device loss became a total")
            require(assessment["known_conduction_loss_w"] is not None, "public RDS data was lost")
            roles = four_switch_buck_boost.four_switch_commutation(result) if topology == "T23" else {}
            for key, device in assessment["devices"].items():
                constant = roles.get(key, {}).get("role") in {"constant_on", "constant_off"}
                expected_switching = 0.0 if constant else None
                require(device["known_switching_loss_w"] == expected_switching,
                        "missing public Eon/Eoff was fabricated for " + key)
            require(all(record["data_kind"] == "datasheet" and record["source_url"].startswith("https://www.ti.com/")
                        for record in records.values()), "public device evidence was replaced")
            for key, device in result.waveforms.items():
                window.select_component(key)
                require(window.component_combo.currentData() == key, "component selection failed")
                for plot, signal in ((window.current_plot, device.current_a), (window.voltage_plot, device.voltage_v)):
                    curve, = plot.listDataItems()
                    expected_time, expected_values = signal.sample(count=800, periods=2)
                    np.testing.assert_array_equal(curve.xData, expected_time)
                    np.testing.assert_array_equal(curve.yData, expected_values)
            # Independent numeric acceptance values, not copied result caches.
            if topology in {"T22", "T23"}:
                vin, vo, load = result.inputs.vin_v, result.inputs.vout_v, result.inputs.iout_a
                policy = "buck" if topology == "T22" else result.provenance["modulation"]
                duty = vo/vin if policy == "buck" else 1-vin/vo if policy == "boost" else vo/(vin+vo)
                average = load if policy == "buck" else load/(1-duty)
                rising = vin-vo if policy == "buck" else vin
                ripple = rising*duty/(result.inputs.inductance_h*result.inputs.fsw_hz)
                np.testing.assert_allclose([result.duty, result.metrics["inductor_ripple_pp_a"], result.stress["L1"]["current_rms_a"]],
                    [duty, ripple, math.sqrt(average**2+ripple**2/12)], rtol=1e-10, atol=1e-12)
                require(result.stress["Q2"]["current_max_a"] <= 0, "Q2 current reference changed")
            else:
                np.testing.assert_allclose([result.duty, result.stress["Q1"]["current_rms_a"], result.stress["Q2"]["current_rms_a"]],
                    [.3485074626865671, 2.390323791292833, 2.326802944077291], rtol=1e-10, atol=1e-12)
                require(result.stress["Cclamp"]["current_rms_a"] > 2, "clamp branch was omitted")
                for key in ("clamp_mean_current_a", "magnetizing_mean_voltage_v", "leakage_mean_voltage_v"):
                    require(abs(result.diagnostics[key]) < 1e-8, "clamp periodic balance failed")
            require(abs(result.diagnostics["modeled_power_balance_w"]) < 1e-8, "stage power does not close")
            snapshot = result.to_dict()
            target = directory / name
            report_path = directory / (Path(name).stem + ".html")
            window.save_to(target)
            old_rds = records["Q1"]["rds_on_ohm"]
            editor.editors["Q1"]["rds_on_ohm"].setText(str(old_rds * 1.5))
            require(window.result is None, "changed device retained stale calculation")
            window.calculate()
            settle()
            require(editor.last_assessment["known_conduction_loss_w"] != assessment["known_conduction_loss_w"], "device change did not recalculate")
            previous = target.read_bytes()
            window.save_to(target)
            saved = list(target.with_name(target.name + ".backups").glob("*.json"))
            require(len(saved) == 1 and saved[0].read_bytes() == previous,
                    "overwrite did not preserve an exact backup")
            updated = target.read_bytes()
            require(updated != previous and window.backup_action.isEnabled(), "backup action unavailable")
            from unittest.mock import patch
            from PySide6.QtWidgets import QFileDialog
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(saved[0]), "JSON")):
                window.backup_action.trigger()
                settle()
            require(target.read_bytes() == updated, "opening a backup overwrote the current project")
            require(window.result is not result and window.result.to_dict() == snapshot, "project reopen did not reproduce stage")
            require(editor.record() == records, "independent device records changed on reopen")
            window.report_to(report_path)
            html = report_path.read_text(encoding="utf-8")
            report = json.loads(unescape(html.split('<h2>可复现数据</h2><pre>', 1)[1].split('</pre>', 1)[0]))
            require(report["design_id"] == result.design_id and report["stress"] == result.stress
                    and report["inputs"] == json.loads(json.dumps(asdict(result.inputs))), "report is stale")
            record_key = "synchronous_buck_devices" if topology == "T22" else "switch_devices"
            require(report[record_key] == records, "report lost device sources")
            try:
                calculate_stage(replace(result.inputs, dead_time_s=20e-9))
            except ModelDomainError:
                rejected = True
            else:
                rejected = False
            require(rejected, "unmodeled dead time was silently accepted")
            evidence[name] = {
                "topology": topology, "design_id": result.design_id,
                "model_version": result.model_version, "branches": sorted(result.waveforms),
                "duty": result.duty, "input_power_w": result.metrics["input_power_w"],
                "output_power_w": result.metrics["output_power_w"],
                "known_conduction_loss_w": assessment["known_conduction_loss_w"], "total_loss_w": None,
                "example_sha256": expected_source, "all_branch_curves_equal": True,
                "independent_numerics": True, "device_edit_invalidates": True,
                "device_edit_recalculates": True, "project_roundtrip": True, "backup_roundtrip": True,
                "report_consistency": True, "unsupported_dead_time_rejected": True,
            }
        # Reopen a genuine old project after all three new topology families.
        legacy = resource_root() / "fork_examples/power_stage_design/buck-loop.json"
        window.open_from(legacy)
        settle()
        require(window.result.design_id == "3999e680cbe7f7dc5c19" and "D1" in window.result.waveforms
                and "Q2" not in window.result.waveforms, "legacy T01 changed")
        require(window.synchronous_buck_devices() is None and window.switch_devices() is None,
                "fork device records leaked into legacy T01")
        return {"schema": 1, "success": True, "frozen": bool(getattr(sys, "frozen", False)),
                "platform": sys.platform, "qt_platform": app.platformName(),
                "source_commit": identity["source_commit"], "release_tag": identity["release_tag"],
                "base_app_version": identity["base_app_version"], "cases": evidence,
                "legacy_t01_identity": window.result.design_id, "legacy_device_isolation": True,
                "module_origins": {m.__name__: str(m.__file__) for m in modules},
                "hardware_verified": False, "zvs_qualification": False}
    finally:
        dispose_widgets([window])
        app.processEvents()


def main() -> int:
    identity = load_identity()
    # Fork releases are installed manually. Never offer an upstream binary as
    # an update for a fork that has additional models and different qualification.
    from llc_design.gui.updater import wait_for_update_checks
    wait_for_update_checks()
    if "--self-test" in sys.argv[1:] or "--fork-self-test" in sys.argv[1:]:
        output = os.environ.get("PDT_SELF_TEST_REPORT")
        if not output:
            raise RuntimeError("Fork self-test requires a fresh PDT_SELF_TEST_REPORT")
        destination = Path(output)
        if destination.exists():
            raise RuntimeError("Fork self-test refuses an existing proof path")
        if "--self-test" in sys.argv[1:]:
            code = upstream_launcher._run_packaged_self_test()
            if code:
                return code
            proof = json.loads(destination.read_text(encoding="utf-8"))
        else:
            proof = {}
        with tempfile.TemporaryDirectory(prefix="pdt-fork-topologies-") as directory:
            proof["fork_topology_expansion"] = _exercise_topologies(Path(directory), identity)
        proof["fork_release"] = identity
        destination.write_text(json.dumps(proof, ensure_ascii=False, indent=2, allow_nan=False)+"\n", encoding="utf-8")
        return 0
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationDisplayName("Power Design Toolkit · 拓扑扩展版 alpha.2")
    app.setProperty("forkReleaseTag", identity["release_tag"])
    app.setProperty("forkSourceCommit", identity["source_commit"])
    return upstream_launcher.main()


if __name__ == "__main__":
    raise SystemExit(main())
