"""Independent KCL/KVL, state integration and legacy checks for T23."""
from dataclasses import replace
import json
from pathlib import Path

import numpy as np
import pytest
from scipy.integrate import quad

from power_stage_design.models import DesignInputs, ModelDomainError
from power_stage_design.four_switch_buck_boost import FourSwitchOptions, four_switch_commutation
from power_stage_design.topologies import calculate_stage, supported_topologies


def nominal(vin=12, vo=5, modulation="auto", **kwargs):
    return DesignInputs("T23", vin, vo, 3, 100e3, 47e-6,
                        four_switch_options=FourSwitchOptions(modulation), **kwargs)


def at(wave, phase):
    for segment in wave.segments:
        if segment.start_fraction <= phase < segment.end_fraction:
            return float(segment.evaluate((phase - segment.start_fraction) / segment.duration_fraction))
    raise AssertionError("phase outside switching period")


@pytest.mark.parametrize("vin,vo,modulation,mode,duty,average,up,down,gates", [
    (12, 5, "auto", "buck", 5/12, 3, 7, -5, ((1,0),(0,1),(1,1),(0,0))),
    (5, 12, "auto", "boost", 7/12, 7.2, 5, -7, ((1,1),(0,0),(0,1),(1,0))),
    (12, 5, "buck_boost", "buck_boost", 5/17, 4.25, 12, -5, ((1,0),(0,1),(0,1),(1,0))),
    (5, 12, "buck_boost", "buck_boost", 12/17, 10.2, 5, -12, ((1,0),(0,1),(0,1),(1,0))),
    (12, 12, "auto", "buck_boost", .5, 6, 12, -12, ((1,0),(0,1),(0,1),(1,0))),
])
def test_independent_interval_quadrature_kcl_kvl(vin, vo, modulation, mode, duty, average, up, down, gates):
    inputs = nominal(vin, vo, modulation)
    result = calculate_stage(inputs)
    assert result.topology_id == "T23"
    assert result.model_version == "four-switch-buck-boost-ccm-1"
    assert result.mode == "CCM"
    assert result.provenance["modulation"] == mode
    assert result.duty == pytest.approx(duty)
    ripple = up * duty / (47e-6 * 100e3)
    low = average - ripple / 2
    high = average + ripple / 2
    # Solve the two physical slopes independently of Waveform's coefficients.
    def inductor(phase):
        return low + up / 4.7 * phase if phase < duty else high + down / 4.7 * (phase-duty)
    assert inductor(1) == pytest.approx(low)
    assert result.stress["L1"]["current_mean_a"] == pytest.approx(average)
    assert result.metrics["inductor_ripple_pp_a"] == pytest.approx(ripple)
    for key, gate in zip(("Q1", "Q2", "Q3", "Q4"), gates):
        rms2 = sum(on * quad(lambda t: inductor(t)**2, a, b, epsabs=1e-11)[0]
                   for on, (a, b) in zip(gate, ((0,duty),(duty,1))))
        assert result.stress[key]["current_rms_a"]**2 == pytest.approx(rms2, abs=1e-12)
        assert result.metrics[f"{key.lower()}_duty"] == pytest.approx(gate[0]*duty+gate[1]*(1-duty))
    expected_il_rms2 = average**2 + ripple**2/12
    assert result.stress["L1"]["current_rms_a"]**2 == pytest.approx(expected_il_rms2)
    # Exactly two channels conduct at any instant in every supported policy.
    assert sum(result.stress[q]["current_rms_a"]**2 for q in ("Q1","Q2","Q3","Q4")) == pytest.approx(2*expected_il_rms2)
    for phase in np.r_[np.linspace(.01*duty,.99*duty,17), np.linspace(duty+.01*(1-duty),1-.01*(1-duty),17)]:
        i = lambda key: at(result.waveforms[key].current_a, phase)
        v = lambda key: at(result.waveforms[key].voltage_v, phase)
        assert i("L1") == pytest.approx(inductor(phase))
        assert i("Q1") - i("Q2") - i("L1") == pytest.approx(0, abs=1e-12)
        assert i("L1") + i("Q3") - i("Q4") == pytest.approx(0, abs=1e-12)
        assert v("Q1") + v("Q2") == pytest.approx(vin)
        assert v("Q3") + v("Q4") == pytest.approx(vo)
        assert v("L1") == pytest.approx(v("Q2")-v("Q4"))
        assert i("Cout") == pytest.approx(-i("Q3")-3)
        assert all(i(q)*v(q) == 0 for q in ("Q1","Q2","Q3","Q4"))
    assert result.stress["Q2"]["current_max_a"] <= 0
    assert result.stress["Q3"]["current_max_a"] <= 0
    assert result.metrics["input_power_w"] == pytest.approx(vo*3)
    assert result.metrics["output_power_w"] == pytest.approx(vo*3)
    assert result.waveforms["Cin"].current_a.statistics()["mean"] == pytest.approx(0, abs=1e-12)
    for residual in result.diagnostics.values():
        assert residual == pytest.approx(0, abs=1e-10)


def test_buck_reproduces_independent_q1_q2_fixture_and_adds_q3_path():
    result = calculate_stage(nominal())
    assert result.stress["Q1"]["current_rms_a"] == pytest.approx(1.9399411491289738)
    assert result.stress["Q2"]["current_rms_a"] == pytest.approx(2.2953693225529914)
    assert result.stress["Q3"]["current_rms_a"]**2 == pytest.approx(9+0.6205673758865249**2/12)
    assert result.stress["Q4"]["current_rms_a"] == 0
    assert result.stress["Q4"]["voltage_min_v"] == 5
    assert result.stress["Q4"]["voltage_max_v"] == 5
    assert result.stress["Q3"]["voltage_max_v"] == 0
    assert set(result.waveforms) == {"Q1","Q2","Q3","Q4","L1","Cin","Cout"}


@pytest.mark.parametrize("vin,vo,modulation,roles", [
    (12,5,"buck",("hard_switching","reverse_commutation","constant_on","constant_off")),
    (5,12,"boost",("constant_on","constant_off","reverse_commutation","hard_switching")),
    (12,12,"buck_boost",("hard_switching","reverse_commutation","reverse_commutation","hard_switching")),
])
def test_event_metadata_identifies_gate_policy_and_event_currents(vin, vo, modulation, roles):
    result = calculate_stage(nominal(vin, vo, modulation))
    events = four_switch_commutation(result)
    assert tuple(events[q]["role"] for q in ("Q1","Q2","Q3","Q4")) == roles
    for key, event in events.items():
        assert event["frequency_hz"] == (0 if event["role"].startswith("constant") else 100e3)
        if event["role"] == "hard_switching":
            assert event["turn_on_current_a"] == pytest.approx(result.stress["L1"]["current_min_a"])
            assert event["turn_off_current_a"] == pytest.approx(result.stress["L1"]["current_max_a"])
            assert event["voltage_v"] == (vin if key == "Q1" else vo)
        else:
            assert event["turn_on_current_a"] is None
            assert event["turn_off_current_a"] is None
            assert event["voltage_v"] is None


def test_unity_auto_selection_is_disclosed_and_not_a_seamless_controller_model():
    result = calculate_stage(nominal(12,12))
    assert result.duty == .5
    assert result.stress["L1"]["current_mean_a"] == 6
    assert any("not a seamless controller transition" in text for text in result.warnings)
    assert "proprietary transition" in result.provenance["reference_note"]


@pytest.mark.parametrize("updates,reason", [
    ({"mode":"dcm"}, "positive-current CCM"), ({"mode":"bcm"}, "positive-current CCM"),
    ({"iout_a":0}, "strictly positive"), ({"iout_a":.01}, "strictly positive"),
    ({"iout_a":0.6205673758865249/2}, "strictly positive"),
    ({"dead_time_s":1e-8}, "dead time"), ({"diode_drop_v":.5}, "diode drop"),
    ({"turns_ratio_np_ns":2}, "no transformer"), ({"reset_turns_ratio_np_nr":2}, "no transformer"),
    ({"leakage_inductance_h":1e-6}, "leakage_inductance_h"),
    ({"secondary_inductance_h":1e-6}, "secondary_inductance_h"),
    ({"transfer_capacitance_f":1e-6}, "transfer_capacitance_f"),
    ({"magnetizing_inductance_h":1e-3}, "magnetizing_inductance_h"),
    ({"resonant_capacitance_f":1e-9}, "resonant_capacitance_f"),
    ({"primary_capacitance_f":1e-6}, "primary_capacitance_f"),
    ({"primary_output_current_a":0}, "primary_output_current_a"),
    ({"vin_v":float("nan")}, "finite"), ({"fsw_hz":True}, "real scalar"),
])
def test_unsupported_or_invalid_inputs_are_refused(updates, reason):
    with pytest.raises(ModelDomainError, match=reason):
        calculate_stage(replace(nominal(), **updates))


@pytest.mark.parametrize("vin,vo,modulation,reason", [(5,12,"buck","Vin > Vout"), (12,5,"boost","Vin < Vout"),
                                                       (12,12,"buck","Vin > Vout"), (12,12,"boost","Vin < Vout")])
def test_wrong_explicit_policy_is_refused(vin, vo, modulation, reason):
    with pytest.raises(ModelDomainError, match=reason):
        calculate_stage(nominal(vin,vo,modulation))


@pytest.mark.parametrize("value", [None,True,5,"transition","BUCK"])
def test_invalid_modulation_is_not_silently_normalized(value):
    with pytest.raises(ModelDomainError, match="modulation"):
        FourSwitchOptions(value)


def test_input_options_serialization_and_dispatch():
    inputs = nominal()
    assert supported_topologies()["T23"] == "4-Switch Noninverting Buck-Boost"
    assert calculate_stage(replace(inputs, topology="four-switch-buck-boost")).topology_id == "T23"
    assert replace(inputs, four_switch_options={"modulation":"boost"}, vin_v=5, vout_v=12).four_switch_options == FourSwitchOptions("boost")
    assert replace(inputs, four_switch_options=None).design_id != inputs.design_id
    assert calculate_stage(replace(inputs, four_switch_options=None)).provenance["modulation"] == "buck"


def test_legacy_t01_identity_and_t05_diode_branch_remain_intact():
    path = Path(__file__).resolve().parents[2]/"examples/power_stage_design/buck-loop.json"
    old = DesignInputs(**json.loads(path.read_text(encoding="utf-8"))["inputs"])
    t01 = calculate_stage(old)
    assert t01.design_id == "3999e680cbe7f7dc5c19"
    assert "D1" in t01.waveforms and "Q2" not in t01.waveforms
    t05 = calculate_stage(replace(old, topology="T05"))
    assert "D1" in t05.waveforms and "Q4" not in t05.waveforms
    t22 = calculate_stage(replace(old, topology="T22"))
    assert t22.stress["Q1"]["current_rms_a"] == pytest.approx(1.9399411491289738)
    assert "Q3" not in t22.waveforms
