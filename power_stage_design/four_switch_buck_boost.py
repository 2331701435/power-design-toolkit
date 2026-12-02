"""Ideal positive-current CCM four-switch non-inverting Buck-Boost (T23).

The modulation is explicit. No controller-specific transition law, dead-time
commutation, reverse-current mode or switching-energy result is implied.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace

from .models import DesignInputs, DeviceWaveforms, ModelDomainError, StageResult
from .waveforms import capacitor_voltage

MODEL_VERSION = "four-switch-buck-boost-ccm-1"
REFERENCE_URL = "https://www.ti.com/lit/ds/symlink/lm5176.pdf"


@dataclass(frozen=True)
class FourSwitchOptions:
    modulation: str = "auto"

    def __post_init__(self):
        if not isinstance(self.modulation, str) or self.modulation not in {"auto", "buck", "boost", "buck_boost"}:
            raise ModelDomainError("T23 modulation must be auto, buck, boost or buck_boost")


def _options(inputs):
    options = getattr(inputs, "four_switch_options", None)
    if options is None:
        return FourSwitchOptions()
    if type(options) is dict:
        try:
            return FourSwitchOptions(**options)
        except TypeError as exc:
            raise ModelDomainError(f"Invalid four_switch_options: {exc}") from exc
    if type(options) is not FourSwitchOptions:
        raise ModelDomainError("four_switch_options requires FourSwitchOptions")
    return options


def calculate_four_switch_buck_boost(inputs: DesignInputs) -> StageResult:
    # Local import allows the topology dispatcher to import this kernel.
    from .topologies import _finish, _validate, _voltage, _wave

    _validate(inputs)
    if inputs.mode.lower() not in {"auto", "ccm"}:
        raise ModelDomainError("T23 supports only positive-current CCM; DCM/BCM and reverse current are not modeled")
    if inputs.dead_time_s != 0:
        raise ModelDomainError("T23 requires zero dead time; body-diode commutation is not modeled")
    if inputs.diode_drop_v != 0:
        raise ModelDomainError("T23 requires zero diode drop; ideal synchronous switches are used")
    if inputs.turns_ratio_np_ns != 1 or inputs.reset_turns_ratio_np_nr != 1:
        raise ModelDomainError("T23 has no transformer; turns ratios must remain 1")
    for field in ("secondary_inductance_h", "transfer_capacitance_f", "magnetizing_inductance_h",
                  "resonant_capacitance_f", "leakage_inductance_h", "primary_capacitance_f",
                  "primary_output_current_a", "two_switch_options", "qr_options", "psfb_options",
                  "active_clamp_options"):
        if getattr(inputs, field, None) is not None:
            raise ModelDomainError(f"T23 does not consume {field}; remove the unsupported input")
    options = _options(inputs)
    vin, vo = inputs.vin_v, inputs.vout_v
    modulation = options.modulation
    warnings = ()
    if modulation == "auto":
        if vin > vo:
            modulation = "buck"
        elif vin < vo:
            modulation = "boost"
        else:
            modulation = "buck_boost"
            warnings = ("At Vin = Vout, auto selects explicit two-state buck_boost PWM. This is not a seamless controller transition law; select modulation explicitly for comparisons.",)
    if modulation == "buck":
        if not vin > vo:
            raise ModelDomainError("T23 buck modulation requires Vin > Vout")
        duty = vo / vin
        rising_voltage, falling_voltage = vin - vo, -vo
        average = inputs.iout_a
        gates = {"Q1": (1, 0), "Q2": (0, 1), "Q3": (1, 1), "Q4": (0, 0)}
        voltages = {"Q1": (0, vin), "Q2": (vin, 0), "Q3": (0, 0), "Q4": (vo, vo)}
    elif modulation == "boost":
        if not vin < vo:
            raise ModelDomainError("T23 boost modulation requires Vin < Vout")
        duty = 1 - vin / vo
        rising_voltage, falling_voltage = vin, vin - vo
        average = inputs.iout_a / (1 - duty)
        gates = {"Q1": (1, 1), "Q2": (0, 0), "Q3": (0, 1), "Q4": (1, 0)}
        voltages = {"Q1": (0, 0), "Q2": (vin, vin), "Q3": (vo, 0), "Q4": (0, vo)}
    else:
        duty = vo / (vin + vo)
        rising_voltage, falling_voltage = vin, -vo
        average = inputs.iout_a / (1 - duty)
        gates = {"Q1": (1, 0), "Q2": (0, 1), "Q3": (0, 1), "Q4": (1, 0)}
        voltages = {"Q1": (0, vin), "Q2": (vin, 0), "Q3": (vo, 0), "Q4": (0, vo)}
    if not 0 < duty < 1 or not math.isfinite(average):
        raise ModelDomainError("T23 modulation has no representable finite two-interval solution")
    ripple = rising_voltage * duty / (inputs.inductance_h * inputs.fsw_hz)
    low, high = average - ripple / 2, average + ripple / 2
    if not all(math.isfinite(value) for value in (ripple, low, high)):
        raise ModelDomainError("T23 current solution must remain finite")
    if low <= 1e-11 * max(1.0, high):
        raise ModelDomainError("T23 requires strictly positive inductor valley current (CCM); boundary, DCM and reverse current are not modeled")
    intervals = (duty, 1 - duty)
    linear_current = ((low, high), (high, low))
    il = _wave(inputs, intervals, linear_current, "A", "A to B (input bridge to output bridge)")
    vl = _voltage(inputs, intervals, (rising_voltage, falling_voltage), "A minus B")
    refs = {"Q1": "VIN to A (drain to source)", "Q2": "A to GND (drain to source; negative in freewheel)",
            "Q3": "OUT to B (drain to source; negative in rectification)", "Q4": "B to GND (drain to source)"}
    labels = {"Q1": "Input high-side switch", "Q2": "Input low-side synchronous switch",
              "Q3": "Output high-side synchronous switch", "Q4": "Output low-side switch"}
    devices = {"L1": DeviceWaveforms("Inter-bridge inductor", il, vl)}
    for key, states in gates.items():
        sign = -1 if key in {"Q2", "Q3"} else 1
        values = tuple((sign * a, sign * b) if gate else (0, 0) for gate, (a, b) in zip(states, linear_current))
        devices[key] = DeviceWaveforms(labels[key], _wave(inputs, intervals, values, "A", refs[key]),
                                      _voltage(inputs, intervals, voltages[key], refs[key].split(" (")[0] + " (drain minus source)"))
    output_current = devices["Q3"].current_a.affine(scale=-1, reference="B to OUT")
    capacitor_current = output_current.affine(offset=-inputs.iout_a, reference="OUT to GND (into Cout positive plate)")
    devices["Cout"] = DeviceWaveforms("Output capacitor", capacitor_current,
                                     capacitor_voltage(capacitor_current, inputs.capacitance_f, vo))
    metrics = {f"{key.lower()}_duty": duty * states[0] + (1 - duty) * states[1] for key, states in gates.items()}
    metrics.update({"input_bridge_high_side_duty": metrics["q1_duty"],
                    "output_bridge_low_side_duty": metrics["q4_duty"],
                    "inductor_valley_a": low, "inductor_peak_a": high})
    for key in ("Q1", "Q2", "Q3", "Q4"):
        switching = gates[key][0] != gates[key][1]
        hard = key in {"Q1", "Q4"} and switching
        metrics[f"{key.lower()}_switching_frequency_hz"] = inputs.fsw_hz if switching else 0.0
        if hard:
            metrics[f"{key.lower()}_turn_on_current_a"] = low
            metrics[f"{key.lower()}_turn_off_current_a"] = high
            metrics[f"{key.lower()}_switching_voltage_v"] = vin if key == "Q1" else vo
    result = _finish(inputs, "T23", "CCM", duty, devices, devices["Q1"].current_a, il, 0,
        assumptions=(
            "Independent four-switch non-inverting topology: Q1 VIN-A, Q2 A-GND, L1 A-B, Q3 OUT-B, Q4 B-GND. Q2/Q3 source-to-drain current is negative in the displayed drain-to-source reference.",
            f"Explicit {modulation} modulation. Duty is the rising-inductor-current interval: Q1 in buck, Q4 in boost, Q1 and Q4 together in buck_boost. Per-switch duties are reported separately.",
            "Buck holds Q3 on and Q4 off; boost holds Q1 on and Q2 off; two-state buck_boost alternates Q1/Q4 with Q2/Q3. A real controller's transition region, minimum pulse widths, bootstrap refresh and dead time are excluded.",
            "Positive-current CCM, ideal complementary switches, zero dead time and zero voltage drop. No ZVS, body-diode or reverse-recovery assumption is made.",
            "Output ripple is reconstructed by integrating the same capacitor current. Stiff DC output is used in current slopes; ESR, magnetic and device losses are excluded from this stage solution.",
        ), warnings=warnings,
        diagnostics={"inductor_mean_voltage_v": vl.statistics()["mean"]}, metrics=metrics)
    return replace(result, model_version=MODEL_VERSION,
        provenance={"model": "Independent four-switch CCM KCL/KVL and exact piecewise-linear integrals",
                    "modulation": modulation, "requested_modulation": options.modulation,
                    "reference_url": REFERENCE_URL,
                    "reference_note": "TI LM5176 Rev D, sections 7.1 and 8.2.2.12-13 support bridge topology and buck/boost roles. Two-state buck_boost is the declared analytical policy, not LM5176 proprietary transition control.",
                    "evidence": "Analytical software model; no controller executable, SPICE or hardware correlation claimed"})


def four_switch_commutation(result: StageResult) -> dict:
    """Return explicitly solved event roles; never infer events from peak RMS."""
    if result.topology_id != "T23" or result.model_version != MODEL_VERSION:
        raise ValueError("T23 commutation metadata requires the current four-switch CCM model")
    modulation = result.provenance["modulation"]
    roles = {"buck": ("hard_switching", "reverse_commutation", "constant_on", "constant_off"),
             "boost": ("constant_on", "constant_off", "reverse_commutation", "hard_switching"),
             "buck_boost": ("hard_switching", "reverse_commutation", "reverse_commutation", "hard_switching")}[modulation]
    events = {}
    for key, role in zip(("Q1", "Q2", "Q3", "Q4"), roles):
        event = {"role": role, "frequency_hz": result.metrics[f"{key.lower()}_switching_frequency_hz"],
                 "voltage_v": None, "turn_on_current_a": None, "turn_off_current_a": None,
                 "note": "Event roles follow the declared ideal gate pattern; no finite commutation waveform or ZVS claim."}
        if role == "hard_switching":
            event.update({"voltage_v": result.metrics[f"{key.lower()}_switching_voltage_v"],
                          "turn_on_current_a": result.metrics[f"{key.lower()}_turn_on_current_a"],
                          "turn_off_current_a": result.metrics[f"{key.lower()}_turn_off_current_a"]})
        events[key] = event
    return events
