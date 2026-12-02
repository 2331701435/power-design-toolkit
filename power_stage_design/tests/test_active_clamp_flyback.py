"""Independent circuit/energy checks for the bounded T24 ACF solution."""
from dataclasses import replace

import numpy as np
import pytest
from scipy.integrate import solve_ivp, trapezoid

from power_stage_design.active_clamp_flyback import ActiveClampOptions, calculate_active_clamp_flyback
from power_stage_design.models import DesignInputs, ModelDomainError
from power_stage_design.topologies import calculate_stage


def nominal(**changes):
    return replace(DesignInputs("T24", 12., 5., 3., 100e3, 47e-6,
                                leakage_inductance_h=1e-6), **changes)


def value(wave, index, u):
    return np.asarray(wave.segments[index].evaluate(u))


def test_public_low_voltage_case_and_nonzero_clamp_branch():
    result = calculate_stage(nominal())
    assert result.topology_id == "T24"
    assert result.mode == "CCM"
    assert result.model_version == "active-clamp-flyback-primary-resonance-1"
    assert result.duty == pytest.approx(0.3485074626865671, abs=1e-13)
    assert result.metrics["commutation_overlap_s"] == pytest.approx(.5e-6)
    assert result.stress["Q1"]["current_rms_a"] == pytest.approx(2.390323791292833, rel=1e-11)
    assert result.stress["Q2"]["current_rms_a"] == pytest.approx(2.326802944077291, rel=1e-11)
    assert result.stress["Q1"]["voltage_max_v"] == pytest.approx(18.705210841026698)
    assert result.stress["Q2"]["voltage_max_v"] == pytest.approx(17.8777282669201)
    assert result.stress["Cclamp"]["current_rms_a"] > 2
    assert result.stress["Cclamp"]["voltage_pp_v"] > .8
    assert result.stress["Q1"]["current_min_a"] == pytest.approx(-4.6231343283582085)
    assert result.metrics["input_power_w"] == pytest.approx(15.)
    assert result.duty != pytest.approx(5/17)  # leakage overlap is actually included


@pytest.mark.parametrize("inputs", [
    nominal(),
    nominal(vin_v=24., vout_v=12., iout_a=2., turns_ratio_np_ns=2., inductance_h=100e-6,
            leakage_inductance_h=2e-6, active_clamp_options=ActiveClampOptions(22e-6)),
    nominal(iout_a=.1, active_clamp_options=ActiveClampOptions(100e-6)),
])
def test_independent_ode_periodicity_power_and_waveform_integrals(inputs):
    """Integrate KVL/KCL states, output charge and source energy independently.

    The ODE uses circuit equations, not the harmonic implementation. Starting
    state/timings are checked against its periodic residual and specified load.
    Thus a wrong analytic timing/state cannot silently pass just by rendering.
    """
    result = calculate_active_clamp_flyback(inputs)
    lm, lk, cap = inputs.inductance_h, inputs.leakage_inductance_h, result.metrics["clamp_capacitance_f"]
    vr, period = inputs.turns_ratio_np_ns * inputs.vout_v, 1/inputs.fsw_hz
    waves = result.waveforms
    state = np.array([value(waves["primary"].current_a, 0, 0),
                      value(waves["Lm"].current_a, 0, 0),
                      value(waves["Cclamp"].voltage_v, 0, 0), 0., 0.])
    initial = state.copy()
    durations = [result.metrics["commutation_overlap_s"], result.metrics["energy_ramp_s"],
                 result.metrics["clamp_interval_s"]]
    all_square = {key: 0. for key in ("Q1", "Q2", "Cclamp", "D1")}
    for index, duration in enumerate(durations):
        def rhs(t, y):
            ip, im, vc, _, _ = y
            if index == 0:
                dip, dim, dvc = (inputs.vin_v + vr) / lk, -vr/lm, 0.
                output, source = inputs.turns_ratio_np_ns * (im-ip), ip
            elif index == 1:
                dip = dim = inputs.vin_v / (lm+lk)
                dvc, output, source = 0., 0., ip
            else:
                dip, dim, dvc = (vr-vc)/lk, -vr/lm, ip/cap
                output, source = inputs.turns_ratio_np_ns * (im-ip), 0.
            return [dip, dim, dvc, output, inputs.vin_v * source]
        sample_t = np.linspace(0., duration, 10001)
        solved = solve_ivp(rhs, (0., duration), state, rtol=2e-12, atol=2e-13,
                           t_eval=sample_t, max_step=duration/100)
        assert solved.success
        ip, im, vc = solved.y[:3]
        u = sample_t/duration
        np.testing.assert_allclose(ip, value(waves["primary"].current_a, index, u), rtol=2e-9, atol=2e-10)
        np.testing.assert_allclose(im, value(waves["Lm"].current_a, index, u), rtol=2e-9, atol=2e-10)
        np.testing.assert_allclose(vc, value(waves["Cclamp"].voltage_v, index, u), rtol=2e-9, atol=2e-10)
        currents = {"Q1": ip if index < 2 else ip*0,
                    "Q2": -ip if index == 2 else ip*0,
                    "Cclamp": ip if index == 2 else ip*0,
                    "D1": inputs.turns_ratio_np_ns * (im-ip) if index != 1 else ip*0}
        assert np.min(currents["D1"]) >= -1e-9
        for key, samples in currents.items():
            all_square[key] += trapezoid(samples*samples, sample_t)/period
        state = solved.y[:, -1]
    np.testing.assert_allclose(state[:3], initial[:3], rtol=2e-9, atol=2e-10)
    assert state[3]/period == pytest.approx(inputs.iout_a, rel=2e-9)
    assert state[4]/period == pytest.approx(inputs.vout_v*inputs.iout_a, rel=2e-9)
    for key, square in all_square.items():
        assert square**.5 == pytest.approx(result.stress[key]["current_rms_a"], rel=2e-8)
    for key in ("clamp_mean_current_a", "magnetizing_mean_voltage_v", "leakage_mean_voltage_v",
                "modeled_power_balance_w", "output_capacitor_mean_current_a"):
        assert abs(result.diagnostics[key]) < 1e-9


def test_magnetizing_reverse_current_is_preserved_not_clipped():
    inputs = nominal(iout_a=.1, active_clamp_options=ActiveClampOptions(100e-6))
    result = calculate_stage(inputs)
    assert result.mode == "ACF"
    assert result.stress["Lm"]["current_min_a"] < -.2
    assert result.stress["Q1"]["current_min_a"] < 0
    with pytest.raises(ModelDomainError, match="crosses zero"):
        calculate_stage(replace(inputs, mode="ccm"))


@pytest.mark.parametrize("changes,match", [
    ({"leakage_inductance_h": None}, "leakage"),
    ({"diode_drop_v": .4}, "zero dead time"),
    ({"dead_time_s": 20e-9}, "zero dead time"),
    ({"iout_a": 0}, "positive"),
    ({"mode": "dcm"}, "DCM/BCM"),
    ({"mode": "bcm"}, "DCM/BCM"),
    ({"active_clamp_options": ActiveClampOptions(10e-9)}, "first Llk-Cclamp"),
    ({"iout_a": .01}, "secondary rectifier"),
    ({"iout_a": 1000}, "no clamp-on"),
    ({"magnetizing_inductance_h": 10e-6}, "does not consume"),
    ({"resonant_capacitance_f": 100e-12}, "does not consume"),
    ({"reset_turns_ratio_np_nr": 2}, "reset winding"),
])
def test_unsupported_states_are_explicitly_rejected(changes, match):
    with pytest.raises(ModelDomainError, match=match):
        calculate_stage(nominal(**changes))


@pytest.mark.parametrize("cap", [0, -1, float("nan"), float("inf"), True, "10u"])
def test_invalid_capacitance_option(cap):
    with pytest.raises(ModelDomainError, match="finite and positive"):
        ActiveClampOptions(cap)


def test_option_roundtrip_and_legacy_identity_unchanged():
    explicit = nominal(active_clamp_options={"clamp_capacitance_f": 22e-6})
    assert type(explicit.active_clamp_options) is ActiveClampOptions
    assert explicit.design_id != nominal().design_id
    old = DesignInputs("T01", 12, 5, 3, 100e3, 47e-6)
    assert old.active_clamp_options is None
    assert calculate_stage(old).topology_id == "T01"


def test_cancellation():
    with pytest.raises(InterruptedError, match="cancelled"):
        calculate_active_clamp_flyback(nominal(), cancelled=lambda: True)
