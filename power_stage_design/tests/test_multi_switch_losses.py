"""Independent loss arithmetic and modulation-aware MOSFET accounting."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from power_stage_design.four_switch_buck_boost import calculate_four_switch_buck_boost
from power_stage_design.models import DesignInputs
from power_stage_design.multi_switch_losses import assess_switch_devices, validate_switch_devices
from power_stage_design.synchronous_buck_losses import assess_synchronous_buck, example_synthetic_devices
from power_stage_design.topologies import calculate_stage


def device(resistance=.01, *, current=3, voltage=12, energy=True):
    record = {
        "part_number": "SYNTHETIC-loss-arithmetic-only", "data_kind": "synthetic",
        "source_note": "Independent numerical fixture, not a manufacturer device or suggested part.",
        "source_url": None, "junction_temperature_c": 25, "gate_voltage_v": 4.5,
        "gate_resistance_ohm": 2, "rds_on_ohm": resistance,
        "rds_reference_temperature_c": 25, "rds_reference_gate_voltage_v": 4.5,
    }
    if energy:
        record["switching"] = {
            "eon_j": 2e-6, "eoff_j": 3e-6,
            "reference_voltage_v": voltage, "reference_current_a": current,
            "reference_temperature_c": 25, "reference_gate_voltage_v": 4.5,
            "reference_gate_resistance_ohm": 2, "source_url": None,
            "source_note": "Synthetic energy arithmetic fixture; not a datasheet.",
            "scaling_assumption": "Synthetic local linear V times I law for arithmetic only.",
            "energy_scope": "Lumped synthetic Eon/Eoff; no separately added Coss/Qrr.",
        }
    return record


def four_switch(vin=12, vout=5, modulation="auto"):
    return calculate_four_switch_buck_boost(DesignInputs("T23", vin, vout, 3, 100e3, 47e-6,
        four_switch_options={"modulation": modulation}))


def test_buck_conduction_includes_continuously_on_output_switch():
    stage = four_switch()
    records = {key: device(resistance, energy=False) for key, resistance in
               (("Q1", .025), ("Q2", .012), ("Q3", .009), ("Q4", .020))}
    out = assess_switch_devices(stage, records)
    d = 5 / 12
    delta = (12 - 5) * d / (47e-6 * 100e3)
    mean_i2 = 3**2 + delta**2 / 12
    expected = mean_i2 * (d * .025 + (1-d) * .012 + .009)
    assert out["conduction_loss_w"] == pytest.approx(expected, rel=1e-12)
    assert out["devices"]["Q4"]["known_conduction_loss_w"] == 0
    assert out["devices"]["Q3"]["commutation_role"] == "constant_on"
    assert out["devices"]["Q4"]["commutation_role"] == "constant_off"
    assert out["devices"]["Q3"]["eon_loss_w"] == 0
    assert out["devices"]["Q4"]["eoff_loss_w"] == 0
    assert out["devices"]["Q1"]["eon_loss_w"] is None
    assert out["devices"]["Q2"]["eon_loss_w"] is None
    assert out["total_loss_w"] is None


def test_boost_hard_switching_is_q4_at_output_voltage_not_q1_or_input_voltage():
    stage = four_switch(5, 12)
    il_mean = 3 * 12 / 5
    records = {key: device(current=il_mean, voltage=12) for key in ("Q1", "Q2", "Q3", "Q4")}
    out = assess_switch_devices(stage, records)
    d = 1 - 5 / 12
    delta = 5 * d / (47e-6 * 100e3)
    low, high = il_mean - delta / 2, il_mean + delta / 2
    q4 = out["devices"]["Q4"]
    assert q4["eon_loss_w"] == pytest.approx(2e-6 * low / il_mean * 100e3)
    assert q4["eoff_loss_w"] == pytest.approx(3e-6 * high / il_mean * 100e3)
    assert q4["switching_scaling"]["voltage_ratio"] == 1
    assert out["devices"]["Q1"]["eon_loss_w"] == 0
    assert out["devices"]["Q2"]["eoff_loss_w"] == 0
    assert out["devices"]["Q3"]["eon_loss_w"] is None
    assert out["devices"]["Q3"]["eoff_loss_w"] is None
    assert out["devices"]["Q3"]["commutation_role"] == "reverse_commutation"
    assert out["conduction_loss_w"] == pytest.approx(2 * .01 * (il_mean**2 + delta**2/12))
    assert out["known_loss_subtotal_w"] == pytest.approx(out["conduction_loss_w"] + q4["eon_loss_w"] + q4["eoff_loss_w"])
    assert out["total_loss_w"] is None


def test_two_state_modulation_uses_two_independent_hard_switching_records():
    stage = four_switch(12, 24, "buck_boost")
    records = {key: device(current=9, voltage=12) for key in ("Q1", "Q2", "Q3", "Q4")}
    records["Q4"]["switching"]["eon_j"] = 7e-6
    records["Q4"]["switching"]["eoff_j"] = None
    out = assess_switch_devices(stage, records)
    delta = 12 * (2/3) / (47e-6 * 100e3)
    low, high = 9-delta/2, 9+delta/2
    assert out["devices"]["Q1"]["eon_loss_w"] == pytest.approx(2e-6 * low/9 * 100e3)
    assert out["devices"]["Q1"]["eoff_loss_w"] == pytest.approx(3e-6 * high/9 * 100e3)
    assert out["devices"]["Q4"]["eon_loss_w"] == pytest.approx(7e-6 * 2 * low/9 * 100e3)
    assert out["devices"]["Q4"]["eoff_loss_w"] is None
    assert out["devices"]["Q4"]["switching_scaling"]["voltage_ratio"] == 2
    assert all(out["devices"][key]["known_switching_loss_w"] is None for key in ("Q2", "Q3"))
    assert any("No separate Coss/Eoss or Qrr" in note for note in out["exclusions"])


@pytest.mark.parametrize("field,value", [("junction_temperature_c", 100), ("gate_voltage_v", 5), ("gate_resistance_ohm", 5)])
def test_mismatched_energy_reference_keeps_both_events_unknown(field, value):
    record = device()
    record[field] = value
    out = assess_switch_devices(four_switch(), {"Q1": record})["devices"]["Q1"]
    assert out["eon_loss_w"] is None
    assert out["eoff_loss_w"] is None
    assert any("reference test" in item for item in out["unknown_terms"])


def test_temperature_rds_parameters_are_independent_for_all_four_switches():
    records = {key: device(energy=False) for key in ("Q1", "Q2", "Q3", "Q4")}
    records["Q1"].update(junction_temperature_c=100, rds_temperature_coefficient_per_c=.004,
                          rds_temperature_note="Synthetic coefficient applies only to this numerical fixture.")
    records["Q3"]["junction_temperature_c"] = 100
    stage = four_switch()
    out = assess_switch_devices(stage, records)
    assert out["devices"]["Q1"]["rds_at_temperature_ohm"] == pytest.approx(.013)
    assert out["devices"]["Q2"]["rds_at_temperature_ohm"] == .01
    assert out["devices"]["Q3"]["known_conduction_loss_w"] is None
    assert out["conduction_loss_w"] is None
    assert out["known_conduction_loss_w"] == pytest.approx(.013 * stage.stress["Q1"]["current_rms_a"]**2 + .01 * stage.stress["Q2"]["current_rms_a"]**2)


def test_absent_device_records_do_not_become_zero_even_for_constant_switches():
    out = assess_switch_devices(four_switch())
    assert out["device_records"] == dict.fromkeys(("Q1", "Q2", "Q3", "Q4"))
    assert out["known_loss_subtotal_w"] is None
    assert out["known_switching_loss_w"] is None
    assert out["conduction_loss_w"] is None
    assert out["status"] == "UNKNOWN"


def test_each_energy_ratio_is_screened_separately():
    record = device(current=6)
    out = assess_switch_devices(four_switch(), {"Q1": record})["devices"]["Q1"]
    assert out["eon_loss_w"] is None
    assert out["eoff_loss_w"] > 0
    record["switching"]["reference_voltage_v"] = 400
    out = assess_switch_devices(four_switch(), {"Q1": record})["devices"]["Q1"]
    assert out["known_switching_loss_w"] is None


def test_active_clamp_rms_conduction_does_not_imply_known_resonant_energy():
    # Independent current statistics fixture isolates the loss calculation from
    # the active-clamp differential-equation solver; signed peaks are retained.
    stage = SimpleNamespace(topology_id="T24", design_id="independent-resonant-fixture",
        stress={
            "Q1": {"current_min_a": -1, "current_max_a": 4, "current_rms_a": 2,
                   "voltage_min_v": 0, "voltage_max_v": 120},
            "Q2": {"current_min_a": -3, "current_max_a": 1, "current_rms_a": .5,
                   "voltage_min_v": 0, "voltage_max_v": 120},
        })
    out = assess_switch_devices(stage, {"Q1": device(.05), "Q2": device(.1)})
    assert out["conduction_loss_w"] == pytest.approx(.225)
    assert out["devices"]["Q2"]["current_peak_a"] == 3
    assert out["devices"]["Q1"]["eon_loss_w"] is None
    assert out["devices"]["Q1"]["eoff_loss_w"] is None
    assert out["devices"]["Q2"]["known_switching_loss_w"] is None
    assert out["total_loss_w"] is None
    assert "ZVS/ZCS" in out["devices"]["Q1"]["commutation_note"]


def test_device_sets_are_scoped_and_canonicalization_never_mutates_input():
    record = {"Q4": device()}
    before = deepcopy(record)
    canonical = validate_switch_devices(record, "T23")
    canonical["Q4"]["switching"]["source_note"] = "different"
    assert record == before
    assert canonical["Q1"] is None
    with pytest.raises(ValueError, match="only Q1, Q2"):
        validate_switch_devices(record, "T24")
    with pytest.raises(ValueError, match="T22, T23 or T24"):
        validate_switch_devices({}, "T05")
    with pytest.raises(ValueError, match="fields"):
        validate_switch_devices({"Q4": {**device(), "Coss": 1e-9}}, "T23")


def test_t22_public_loss_api_result_remains_identical():
    stage = calculate_stage(DesignInputs("T22", 12, 5, 3, 100e3, 47e-6))
    record = example_synthetic_devices()
    assert assess_switch_devices(stage, record) == assess_synchronous_buck(stage, record)


@pytest.mark.parametrize("load,mode", [(3, "CCM"), (.25, "ACF")])
def test_actual_active_clamp_bidirectional_current_rms_drives_channel_loss(load, mode):
    from scipy.integrate import quad
    stage = calculate_stage(DesignInputs("T24", 12, 5, load, 100e3, 47e-6,
        leakage_inductance_h=1e-6, active_clamp_options={"clamp_capacitance_f": 10e-6}))
    assert stage.mode == mode
    records = {"Q1": device(.025), "Q2": device(.012)}
    out = assess_switch_devices(stage, records)
    total = 0
    for key, resistance in (("Q1", .025), ("Q2", .012)):
        waveform = stage.waveforms[key].current_a
        # Numerical quadrature independently checks the analytic RMS primitive,
        # including negative and resonant currents; no clipping or abs-mean law.
        numerical_i2 = sum(quad(lambda u: float(segment.evaluate(u))**2, 0, 1,
                               epsabs=1e-12, epsrel=1e-12)[0] * segment.duration_fraction
                           for segment in waveform.segments)
        estimate = out["devices"][key]
        assert stage.stress[key]["current_min_a"] < 0 < stage.stress[key]["current_max_a"]
        assert estimate["known_conduction_loss_w"] == pytest.approx(numerical_i2 * resistance, rel=1e-10)
        assert estimate["eon_loss_w"] is None
        assert estimate["eoff_loss_w"] is None
        total += numerical_i2 * resistance
    assert out["conduction_loss_w"] == pytest.approx(total, rel=1e-10)
    assert out["known_loss_subtotal_w"] == pytest.approx(total, rel=1e-10)
    assert out["total_loss_w"] is None
    assert out["thermal_status"] == "UNKNOWN"


@pytest.mark.parametrize("vin,vout,key,rail", [(12, 5, "Q3", 5), (5, 12, "Q1", 5)])
def test_held_on_switch_still_requires_its_bridge_blocking_voltage(vin, vout, key, rail):
    stage = four_switch(vin, vout)
    record = device(energy=False)
    record["voltage_rating_v"] = 1
    estimate = assess_switch_devices(stage, {key: record})["devices"][key]
    assert estimate["voltage_peak_v"] == 0  # actual ideal operating waveform
    assert estimate["required_blocking_voltage_v"] == rail
    assert len(estimate["rating_violations"]) == 1
    assert "bridge supply blocking requirement" in estimate["rating_violations"][0]
    assert "Startup and switching overshoot are not modeled" in estimate["blocking_requirement_basis"]
