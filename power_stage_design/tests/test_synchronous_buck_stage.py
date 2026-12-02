"""Independent circuit checks for the strictly positive-CCM synchronous Buck."""
from dataclasses import replace
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
import pytest
from scipy.integrate import quad

from power_stage_design.models import DesignInputs, ModelDomainError
from power_stage_design.schematic import _circuit, layout, svg_schematic
from power_stage_design.topologies import calculate_stage, supported_topologies

NOMINAL = DesignInputs("T22", 12, 5, 3, 100e3, 47e-6)


def _at(wave, phase):
    for segment in wave.segments:
        if segment.start_fraction <= phase < segment.end_fraction:
            return float(segment.evaluate((phase-segment.start_fraction)/segment.duration_fraction))
    raise AssertionError("test sample outside period")


def test_public_hand_calculation_and_signed_terminal_references():
    result = calculate_stage(NOMINAL)
    assert result.topology_id == "T22"
    assert result.mode == "CCM"
    assert result.model_version == "synchronous-buck-ccm-1"
    assert result.duty == pytest.approx(5/12)
    assert result.metrics["inductor_ripple_pp_a"] == pytest.approx(0.6205673758865249)
    assert result.stress["Q1"]["current_rms_a"] == pytest.approx(1.9399411491289738)
    assert result.stress["Q2"]["current_rms_a"] == pytest.approx(2.2953693225529914)
    assert result.stress["Q1"]["current_max_a"] == pytest.approx(3.3102836879432624)
    assert result.stress["Q2"]["current_min_a"] == pytest.approx(-3.3102836879432624)
    assert result.stress["Q2"]["current_max_a"] == 0
    assert result.stress["Q1"]["voltage_max_v"] == result.stress["Q2"]["voltage_max_v"] == 12
    assert result.metrics["input_power_w"] == pytest.approx(15)
    assert result.metrics["output_power_w"] == pytest.approx(15)
    assert result.metrics["output_ripple_pp_v"] == pytest.approx(0.00775709219858156)
    assert result.waveforms["Q1"].current_a.reference.startswith("VIN to SW")
    assert result.waveforms["Q2"].current_a.reference.startswith("SW to GND")
    assert set(result.waveforms) == {"Q1", "Q2", "L1", "Cout", "Cin"}
    # Synthetic 25/12 mOhm values: this independent I^2R check is not a
    # claimed datasheet loss or full converter efficiency.
    synthetic_loss = result.stress["Q1"]["current_rms_a"]**2*.025 + result.stress["Q2"]["current_rms_a"]**2*.012
    assert synthetic_loss == pytest.approx(0.1573089354751046)


@pytest.mark.parametrize("vin,vo,load,inductance,frequency", [
    (12, 5, 3, 47e-6, 100e3), (48, 5, 4, 100e-6, 200e3),
    (5, 4.5, 1, 10e-6, 500e3), (24, 1.2, .8, 100e-6, 250e3),
])
def test_independent_quadrature_kcl_kvl_and_charge_balance(vin, vo, load, inductance, frequency):
    result = calculate_stage(DesignInputs("T22", vin, vo, load, frequency, inductance))
    duty = vo/vin
    # Independently integrate the circuit's analytical current on each gate
    # interval, rather than asking Waveform.statistics to verify itself.
    slope_on = (vin-vo)/inductance/frequency
    low = load-slope_on*duty/2
    expected_i = lambda phase: low+slope_on*phase if phase < duty else low+slope_on*duty-vo/inductance/frequency*(phase-duty)
    on_integral = quad(lambda x: expected_i(x)**2, 0, duty, epsabs=1e-12)[0]
    off_integral = quad(lambda x: expected_i(x)**2, duty, 1, epsabs=1e-12)[0]
    assert result.stress["Q1"]["current_rms_a"]**2 == pytest.approx(on_integral)
    assert result.stress["Q2"]["current_rms_a"]**2 == pytest.approx(off_integral)
    assert result.stress["L1"]["current_rms_a"]**2 == pytest.approx(on_integral+off_integral)
    for phase in np.r_[np.linspace(.01*duty, .99*duty, 15), np.linspace(duty+.01*(1-duty), 1-.01*(1-duty), 15)]:
        current = lambda key: _at(result.waveforms[key].current_a, phase)
        voltage = lambda key: _at(result.waveforms[key].voltage_v, phase)
        assert current("L1") == pytest.approx(expected_i(phase))
        assert current("Q1")-current("Q2")-current("L1") == pytest.approx(0, abs=1e-12)
        assert voltage("Q1")+voltage("Q2") == pytest.approx(vin)
        assert voltage("L1") == pytest.approx(voltage("Q2")-vo)
        assert current("Cout") == pytest.approx(current("L1")-load)
        assert current("Q1")*voltage("Q1") == 0
        assert current("Q2")*voltage("Q2") == 0
    for residual in result.diagnostics.values():
        assert residual == pytest.approx(0, abs=1e-10)


@pytest.mark.parametrize("updates,reason", [
    ({"vin_v": 5}, "Vin > Vout"), ({"vout_v": 13}, "Vin > Vout"),
    ({"iout_a": 0}, "strictly positive"), ({"iout_a": .01}, "strictly positive"),
    ({"iout_a": 7*(5/12)/(47e-6*100e3)/2}, "strictly positive"),
    ({"iout_a": -1}, "nonnegative"), ({"mode": "dcm"}, "only positive-current CCM"),
    ({"mode": "bcm"}, "only positive-current CCM"),
    ({"dead_time_s": 20e-9}, "dead time"), ({"diode_drop_v": .5}, "zero diode drop"),
    ({"turns_ratio_np_ns": 2}, "no transformer"), ({"reset_turns_ratio_np_nr": 2}, "no transformer"),
    ({"secondary_inductance_h": 1e-6}, "secondary_inductance_h"),
    ({"transfer_capacitance_f": 1e-6}, "transfer_capacitance_f"),
    ({"magnetizing_inductance_h": 1e-3}, "magnetizing_inductance_h"),
    ({"resonant_capacitance_f": 1e-9}, "resonant_capacitance_f"),
    ({"leakage_inductance_h": 1e-9}, "leakage_inductance_h"),
    ({"primary_capacitance_f": 1e-6}, "primary_capacitance_f"),
    ({"primary_output_current_a": 0}, "primary_output_current_a"),
    ({"qr_options": {}}, "only to T11"),
])
def test_unsupported_domains_are_rejected_instead_of_clipped_or_ignored(updates, reason):
    with pytest.raises(ModelDomainError, match=reason):
        calculate_stage(replace(NOMINAL, **updates))


def test_ccm_mode_and_explicit_name_alias():
    assert supported_topologies()["T22"] == "Synchronous Buck"
    assert calculate_stage(replace(NOMINAL, mode="CCM")).mode == "CCM"
    assert calculate_stage(replace(NOMINAL, topology="synchronous-buck")).topology_id == "T22"


def test_original_t01_project_and_diode_physics_remain_unchanged():
    example = Path(__file__).resolve().parents[2]/"examples/power_stage_design/buck-loop.json"
    inputs = DesignInputs(**json.loads(example.read_text())["inputs"])
    result = calculate_stage(inputs)
    assert result.design_id == "3999e680cbe7f7dc5c19"
    assert result.model_version == "psd-piecewise-2"
    assert "D1" in result.waveforms and "Q2" not in result.waveforms
    assert result.stress["D1"]["current_min_a"] == 0
    assert result.stress["D1"]["current_max_a"] == pytest.approx(3.3102836879432624)
    assert calculate_stage(replace(inputs, iout_a=.01)).mode == "DCM"
    nonideal = calculate_stage(replace(inputs, diode_drop_v=.5))
    assert nonideal.duty == pytest.approx(5.5/12.5)
    assert nonideal.metrics["modeled_diode_loss_w"] > 0


def test_schematic_has_two_selectable_fets_and_respects_electrical_terminal_order():
    circuit = _circuit("T22")
    parts = {part.key: part for part in circuit.elements}
    assert parts["Q1"].nets == ("VIN", "SW")
    assert parts["Q2"].nets == ("SW", "GND")
    assert parts["Q2"].kind == "switch" and not parts["Q2"].reverse
    assert "D1" not in parts
    assert {p.key for p in parts.values() if p.selectable} == set(calculate_stage(NOMINAL).waveforms)
    for key in ("Q1", "Q2"):
        p = parts[key]
        assert [e.key for e in parts.values() if e.contains(p.x, p.y)] == [key]
    def lies(point, line):
        x,y=point;a,b,c,d=line
        return (a==c==x and min(b,d)<=y<=max(b,d)) or (b==d==y and min(a,c)<=x<=max(a,c))
    for part in circuit.elements:
        for net, point in zip(part.nets, part.terminals):
            assert {name for name,line in circuit.routes if lies(point,line)} == {net}
    svg = ET.fromstring(svg_schematic("T22"))
    assert {node.attrib["data-device"] for node in svg.iter() if "data-device" in node.attrib} == set(calculate_stage(NOMINAL).waveforms)
    old = {p.key: p for p in layout("T01")[0]}
    assert old["D1"].kind == "diode" and old["D1"].reverse
    assert "Q2" not in old
