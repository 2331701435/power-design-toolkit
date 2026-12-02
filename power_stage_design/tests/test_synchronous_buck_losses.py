"""Independent datasheet-loss arithmetic and unknown-term accounting for T22."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from power_stage_design.models import DesignInputs
from power_stage_design.synchronous_buck_losses import (
    assess_synchronous_buck,
    example_synthetic_devices,
    validate_synchronous_buck_devices,
)


@pytest.fixture
def stage():
    # This fixture independently integrates the ideal triangular CCM current;
    # it deliberately does not call the implementation's power-stage solver.
    inputs = DesignInputs("T22", 12, 5, 3, 100e3, 47e-6)
    duty = 5 / 12
    ripple = (12 - 5) * duty / (47e-6 * 100e3)
    low, high = 3 - ripple / 2, 3 + ripple / 2
    integral = (low * low + low * high + high * high) / 3
    return SimpleNamespace(topology_id="T22", mode="CCM", design_id="independent-fixture", inputs=inputs,
        stress={
            "Q1": {"current_min_a": 0, "current_max_a": high, "current_rms_a": (duty * integral) ** .5,
                   "voltage_min_v": 0, "voltage_max_v": 12},
            "Q2": {"current_min_a": -high, "current_max_a": 0, "current_rms_a": ((1-duty) * integral) ** .5,
                   "voltage_min_v": 0, "voltage_max_v": 12},
            "L1": {"current_min_a": low, "current_max_a": high},
        })


def energy_device():
    device = example_synthetic_devices()["Q1"]
    device["gate_resistance_ohm"] = 2
    device["switching"] = {
        "eon_j": 2e-6, "eoff_j": 3e-6,
        "reference_voltage_v": 12, "reference_current_a": 3,
        "reference_temperature_c": 25, "reference_gate_voltage_v": 4.5,
        "reference_gate_resistance_ohm": 2,
        "source_url": None, "source_note": "Synthetic independent energy arithmetic fixture, not a datasheet.",
        "scaling_assumption": "Synthetic linear voltage/current law only for checking the declared implementation.",
        "energy_scope": "Synthetic lumped Eon/Eoff; no separately added Coss or Qrr.",
    }
    return device


def test_synthetic_conduction_independent_integral(stage):
    record = example_synthetic_devices()
    result = assess_synchronous_buck(stage, record)
    current_square_average = 3**2 + (35 / 56.4)**2 / 12
    expected = current_square_average * ((5 / 12) * .025 + (7 / 12) * .012)
    assert result["conduction_loss_w"] == pytest.approx(expected, rel=1e-13)
    assert 1000 * result["known_conduction_loss_w"] == pytest.approx(157.309, abs=.0005)
    assert result["devices"]["Q1"]["current_peak_a"] == pytest.approx(3.3102836879432624)
    assert result["devices"]["Q2"]["current_peak_a"] == pytest.approx(3.3102836879432624)
    assert result["total_loss_w"] is None
    assert result["known_switching_loss_w"] is None
    assert result["status"] == "PARTIAL"


def test_temperature_uses_independent_coefficient_and_keeps_unknown_when_missing(stage):
    records = example_synthetic_devices()
    records["Q1"].update(junction_temperature_c=100, rds_temperature_coefficient_per_c=.004,
                         rds_temperature_note="Synthetic alpha fixture only.")
    records["Q2"]["junction_temperature_c"] = 100
    result = assess_synchronous_buck(stage, records)
    assert result["devices"]["Q1"]["rds_at_temperature_ohm"] == pytest.approx(.025 * 1.3)
    assert result["devices"]["Q1"]["known_conduction_loss_w"] == pytest.approx(stage.stress["Q1"]["current_rms_a"]**2 * .0325)
    assert result["devices"]["Q2"]["known_conduction_loss_w"] is None
    assert result["conduction_loss_w"] is None
    assert result["known_conduction_loss_w"] == result["devices"]["Q1"]["known_conduction_loss_w"]


def test_reference_condition_energy_uses_valley_and_peak_and_keeps_q2_unknown(stage):
    q1 = energy_device()
    result = assess_synchronous_buck(stage, {"Q1": q1, "Q2": deepcopy(q1)})
    high = result["devices"]["Q1"]
    low_current, high_current = stage.stress["L1"]["current_min_a"], stage.stress["L1"]["current_max_a"]
    assert high["eon_loss_w"] == pytest.approx(2e-6 * low_current / 3 * 100e3)
    assert high["eoff_loss_w"] == pytest.approx(3e-6 * high_current / 3 * 100e3)
    assert result["devices"]["Q2"]["eon_loss_w"] is None
    assert result["devices"]["Q2"]["eoff_loss_w"] is None
    assert result["known_switching_loss_w"] == pytest.approx(high["eon_loss_w"] + high["eoff_loss_w"])
    assert result["known_loss_subtotal_w"] == pytest.approx(result["known_conduction_loss_w"] + result["known_switching_loss_w"])
    assert result["total_loss_w"] is None
    assert any("No separate Coss/Eoss" in item for item in result["exclusions"])


def test_each_missing_energy_remains_unknown_not_zero(stage):
    q1 = energy_device()
    q1["switching"]["eon_j"] = None
    result = assess_synchronous_buck(stage, {"Q1": q1})["devices"]["Q1"]
    assert result["eon_loss_w"] is None
    assert result["eoff_loss_w"] > 0
    assert result["known_switching_loss_w"] == result["eoff_loss_w"]
    assert any("energy missing" in term for term in result["unknown_terms"])


@pytest.mark.parametrize("field,value", [("junction_temperature_c", 100), ("gate_voltage_v", 5), ("gate_resistance_ohm", 3)])
def test_unmatched_switching_conditions_cannot_be_silently_scaled(stage, field, value):
    q1 = energy_device()
    q1[field] = value
    result = assess_synchronous_buck(stage, {"Q1": q1})["devices"]["Q1"]
    assert result["eon_loss_w"] is None
    assert result["eoff_loss_w"] is None
    assert any("reference test" in item for item in result["unknown_terms"])


def test_energy_screening_limits_bound_voltage_and_each_current_separately(stage):
    q1 = energy_device()
    q1["switching"]["reference_voltage_v"] = 400
    out = assess_synchronous_buck(stage, {"Q1": q1})["devices"]["Q1"]
    assert out["known_switching_loss_w"] is None
    assert any("0.5..2.0" in item for item in out["unknown_terms"])
    q1["switching"]["reference_voltage_v"] = 12
    q1["switching"]["reference_current_a"] = 6
    out = assess_synchronous_buck(stage, {"Q1": q1})["devices"]["Q1"]
    assert out["eon_loss_w"] is None  # valley/6 < 0.5
    assert out["eoff_loss_w"] > 0  # peak/6 > 0.5
    assert out["switching_scaling"]["screening_ratio_bounds"] == [.5, 2.0]


def test_unknown_records_do_not_become_zero_loss(stage):
    result = assess_synchronous_buck(stage, None)
    assert result["device_records"] == {"Q1": None, "Q2": None}
    assert result["known_conduction_loss_w"] is None
    assert result["known_switching_loss_w"] is None
    assert result["known_loss_subtotal_w"] is None
    assert result["status"] == "UNKNOWN"


def test_missing_rds_does_not_hide_rating_failures(stage):
    q1 = example_synthetic_devices()["Q1"]
    q1.update(rds_on_ohm=None, voltage_rating_v=6, current_rating_a=1)
    result = assess_synchronous_buck(stage, {"Q1": q1})["devices"]["Q1"]
    assert result["known_conduction_loss_w"] is None
    assert len(result["rating_violations"]) == 2


@pytest.mark.parametrize("field,value", [("rds_on_ohm", True), ("rds_on_ohm", 0), ("rds_on_ohm", -1),
    ("rds_on_ohm", float("nan")), ("rds_on_ohm", float("inf")), ("rds_on_ohm", 10**1000),
    ("junction_temperature_c", 200), ("gate_resistance_ohm", -1), ("data_kind", []),
    ("rds_temperature_coefficient_per_c", -.003)])
def test_invalid_device_values_rejected(field, value):
    q1 = example_synthetic_devices()["Q1"]
    q1[field] = value
    with pytest.raises(ValueError):
        validate_synchronous_buck_devices({"Q1": q1})


@pytest.mark.parametrize("source", ["file:///etc/passwd", "javascript:alert(1)", "https://localhost/test", "http://127.0.0.1/", "https://user:password@example.com/a", "https://example.com:9000/a"])
def test_nonpublic_source_metadata_rejected_without_fetch(source):
    q1 = example_synthetic_devices()["Q1"]
    q1.update(data_kind="datasheet", source_url=source)
    with pytest.raises(ValueError):
        validate_synchronous_buck_devices({"Q1": q1})


def test_conditions_source_scope_and_fields_are_strict():
    q1 = energy_device()
    with pytest.raises(ValueError, match="only Q1 and Q2"):
        validate_synchronous_buck_devices({"Q3": q1})
    invalid = deepcopy(q1); invalid["unknown"] = 3
    with pytest.raises(ValueError, match="fields"):
        validate_synchronous_buck_devices({"Q1": invalid})
    for field in ("reference_temperature_c", "reference_voltage_v", "energy_scope", "scaling_assumption"):
        invalid = deepcopy(q1); invalid["switching"].pop(field)
        with pytest.raises(ValueError):
            validate_synchronous_buck_devices({"Q1": invalid})
    invalid = deepcopy(q1); invalid["rds_reference_gate_voltage_v"] = None
    with pytest.raises(ValueError):
        validate_synchronous_buck_devices({"Q1": invalid})
    invalid = deepcopy(q1); invalid["rds_temperature_coefficient_per_c"] = .004
    with pytest.raises(ValueError):
        validate_synchronous_buck_devices({"Q1": invalid})


def test_canonicalization_is_independent_and_loss_api_rejects_old_topology(stage):
    record = {"Q1": energy_device()}
    before = deepcopy(record)
    canonical = validate_synchronous_buck_devices(record)
    assert record == before
    assert canonical["Q2"] is None
    canonical["Q1"]["switching"]["source_note"] = "edited"
    assert record == before
    stage.topology_id = "T01"
    with pytest.raises(ValueError, match="T22"):
        assess_synchronous_buck(stage, record)


def test_public_datasheet_at_reference_temperature_needs_no_invented_coefficient(stage):
    records = {"Q1": {
        "part_number": "CSD17308Q3", "data_kind": "datasheet",
        "source_url": "https://www.ti.com/lit/ds/symlink/csd17308q3.pdf",
        "source_note": "p3: maximum RDS(on) at 25 C, Vgs=4.5 V, Id=10 A; no Eon/Eoff supplied.",
        "rds_on_ohm": .0118, "rds_reference_temperature_c": 25, "rds_reference_gate_voltage_v": 4.5,
        "junction_temperature_c": 25, "gate_voltage_v": 4.5, "voltage_rating_v": 30,
    }}
    output = assess_synchronous_buck(stage, records)["devices"]["Q1"]
    assert output["rds_at_temperature_ohm"] == .0118
    assert output["known_conduction_loss_w"] > 0
    assert output["eon_loss_w"] is None
    assert output["eoff_loss_w"] is None


def test_negative_temperature_resistance_is_rejected(stage):
    q1 = example_synthetic_devices()["Q1"]
    q1.update(junction_temperature_c=-40, rds_temperature_coefficient_per_c=.02,
              rds_temperature_note="Synthetic coefficient intentionally invalid outside its narrow fit.")
    with pytest.raises(ValueError, match="finite and positive"):
        assess_synchronous_buck(stage, {"Q1": q1})
