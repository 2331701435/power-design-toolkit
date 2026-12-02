"""T24 complementary primary-resonance active-clamp flyback.

Exact three-interval solution of an explicitly bounded ideal circuit: main-on
secondary commutation, main-on magnetization, and clamp-on secondary transfer.
The finite leakage inductance and clamp capacitor are actual energy states.
This is not a controller model, a ZVS proof, or the ordinary flyback renamed.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from numbers import Real

from .models import DeviceWaveforms, ModelDomainError, StageResult
from .waveforms import Waveform, WaveformSegment, capacitor_voltage

MODEL_VERSION = "active-clamp-flyback-primary-resonance-1"


@dataclass(frozen=True)
class ActiveClampOptions:
    clamp_capacitance_f: float = 10e-6

    def __post_init__(self):
        value = self.clamp_capacitance_f
        if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value) or value <= 0:
            raise ModelDomainError("T24 clamp_capacitance_f must be finite and positive")


def calculate_active_clamp_flyback(inputs, *, cancelled=None) -> StageResult:
    """Return the periodic primary-resonance sub-mode or reject it explicitly.

    Np/Ns is n; inductance_h is primary magnetizing Lm, leakage_inductance_h
    is the series primary-referred leakage Lk. Q1 is SW to ground; Q2 drain
    is CC and source is SW. Cclamp positive terminal CC returns to VIN.
    Secondary diode polarity is chosen for flyback transfer while vm < 0.
    """
    from .topologies import _finish, _validate
    _validate(inputs)
    if cancelled and cancelled():
        raise InterruptedError("Active-clamp calculation cancelled")
    options = inputs.active_clamp_options or ActiveClampOptions()
    if type(options) is not ActiveClampOptions:
        raise ModelDomainError("T24 requires ActiveClampOptions")
    if inputs.iout_a <= 0:
        raise ModelDomainError("T24 requires a strictly positive output load")
    if inputs.mode.lower() not in {"auto", "ccm"}:
        raise ModelDomainError("T24 implements the complementary continuous-secondary-transfer sub-mode; DCM/BCM control is not modeled")
    if inputs.dead_time_s != 0 or inputs.diode_drop_v != 0:
        raise ModelDomainError("T24 currently requires zero dead time and ideal zero-drop secondary rectification; ZVS is not evaluated")
    if inputs.leakage_inductance_h is None:
        raise ModelDomainError("T24 requires finite primary-referred leakage_inductance_h")
    unused = ("secondary_inductance_h", "transfer_capacitance_f", "magnetizing_inductance_h",
              "resonant_capacitance_f", "primary_capacitance_f", "primary_output_current_a",
              "two_switch_options", "qr_options", "psfb_options", "four_switch_options")
    for name in unused:
        if getattr(inputs, name, None) is not None:
            raise ModelDomainError(f"T24 does not consume {name}; remove the unsupported option")
    if inputs.reset_turns_ratio_np_nr != 1:
        raise ModelDomainError("T24 has no reset winding; reset_turns_ratio_np_nr must remain 1")

    vin, vo, io, n = inputs.vin_v, inputs.vout_v, inputs.iout_a, inputs.turns_ratio_np_ns
    lm, lk, cc = inputs.inductance_h, inputs.leakage_inductance_h, options.clamp_capacitance_f
    period = 1 / inputs.fsw_hz
    reflected = n * vo
    a = reflected / lm
    b = (vin + reflected) / lk
    c = vin / (lm + lk)
    # Main-on energy ramp duration follows magnetizing volt-second balance.
    d0 = a / (a + c)
    commutation = 2 * io / (n * (a + b) * (1 - d0))
    energy_ramp = d0 * period
    clamp_time = (1 - d0) * period - commutation
    if not math.isfinite(clamp_time) or clamp_time <= period * 1e-10:
        raise ModelDomainError("T24 load/leakage leaves no clamp-on transfer interval; reduce load, leakage or frequency")
    duty = d0 + commutation / period
    peak = ((a + b) * commutation + a * clamp_time) / 2
    magnetic_start = peak - a * clamp_time
    commutation_end = magnetic_start - a * commutation
    theta = clamp_time / math.sqrt(lk * cc)
    impedance = math.sqrt(lk / cc)
    if not math.isfinite(theta) or not 1e-7 < theta < math.pi:
        raise ModelDomainError("T24 requires the first Llk-Cclamp resonant lobe (0 < off_time/sqrt(Llk*Cclamp) < pi); choose a larger clamp capacitor or another operating point")
    excess = impedance * peak / math.tan(theta / 2)
    clamp_initial = reflected + excess
    # Minimum clamp voltage occurs at both ends of this first resonant lobe.
    # This inequality keeps secondary current nonnegative throughout Q2-on.
    if not math.isfinite(excess) or excess <= lk * a * (1 + 1e-10):
        raise ModelDomainError("T24 secondary rectifier would cease conducting inside the clamp interval; this sub-mode requires a larger Cclamp or a higher load")
    if magnetic_start <= 0 or commutation_end <= 0:
        mode = "ACF"
        if inputs.mode.lower() == "ccm":
            raise ModelDomainError("T24 magnetizing current crosses zero; select auto for the bidirectional ACF solution, not positive-magnetizing CCM")
    else:
        mode = "CCM"
    if cancelled and cancelled():
        raise InterruptedError("Active-clamp calculation cancelled")

    edges = (0., commutation / period, duty, 1.)
    def wave(polynomials, harmonics=None, *, unit="A", reference=""):
        harmonics = harmonics or ((0., 0., 0.),) * 3
        return Waveform(period, unit, reference, tuple(
            WaveformSegment(edges[k], edges[k+1], tuple(float(x) for x in polynomials[k]),
                            tuple(float(x) for x in harmonics[k])) for k in range(3)))
    zero = (0.,)
    ip_harmonic = (peak, -excess / impedance, theta)
    vc_harmonic = (excess, impedance * peak, theta)
    ip_poly = ((-peak, b * commutation), (commutation_end, c * energy_ramp), zero)
    im_poly = ((magnetic_start, -a * commutation), (commutation_end, c * energy_ramp), (peak, -a * clamp_time))
    primary_current = wave(ip_poly, ((0, 0, 0), (0, 0, 0), ip_harmonic), reference="P to SW, actual primary winding current")
    magnetic_current = wave(im_poly, reference="P to SW, primary-referred magnetizing state")
    vm = wave(((-reflected,), (c * lm,), (-reflected,)), unit="V", reference="P minus SW, dotted minus undotted primary")
    leakage_voltage = wave(((vin + reflected,), (c * lk,), zero),
                           ((0, 0, 0), (0, 0, 0), (-excess, -impedance * peak, theta)),
                           unit="V", reference="VIN minus P")
    secondary = wave(((n * (a + b) * commutation, -n * (a + b) * commutation), zero,
                      (n * peak, -n * a * clamp_time)),
                     ((0, 0, 0), (0, 0, 0), (-n * peak, n * excess / impedance, theta)),
                     reference="ISO to S, secondary current delivered through D1")
    clamp_voltage = wave(((clamp_initial,), (clamp_initial,), (reflected,)),
                         ((0, 0, 0), (0, 0, 0), vc_harmonic), unit="V", reference="CC minus VIN")
    clamp_current = wave((zero, zero, zero), ((0, 0, 0), (0, 0, 0), ip_harmonic), reference="into Cclamp positive plate CC, returning to VIN")
    q1_current = wave((ip_poly[0], ip_poly[1], zero), reference="SW to GND, drain to source (signed)")
    q2_current = clamp_current.affine(scale=-1, reference="CC to SW, drain to source (signed)")
    q1_voltage = wave((zero, zero, (vin + reflected,)),
                      ((0, 0, 0), (0, 0, 0), vc_harmonic), unit="V", reference="SW minus GND, drain to source")
    q2_voltage = wave(((vin + clamp_initial,), (vin + clamp_initial,), zero), unit="V", reference="CC minus SW, drain to source")
    diode_voltage = vm.affine(scale=1/n, offset=vo, unit="V", reference="OUT minus S, cathode minus anode")
    capacitor_current = secondary.affine(offset=-io, reference="into Cout positive plate OUT")
    devices = {
        "Q1": DeviceWaveforms("Main switch, signed bidirectional channel current", q1_current, q1_voltage),
        "Q2": DeviceWaveforms("Active clamp switch, signed bidirectional channel current", q2_current, q2_voltage),
        "Cclamp": DeviceWaveforms("Finite active clamp capacitor", clamp_current, clamp_voltage),
        "Llk": DeviceWaveforms("Primary series leakage inductance", primary_current.affine(reference="VIN to P"), leakage_voltage),
        "Lm": DeviceWaveforms("Primary-referred magnetizing state", magnetic_current, vm),
        "primary": DeviceWaveforms("Actual primary winding, excluding series leakage", primary_current, vm),
        "secondary": DeviceWaveforms("Ideal transformer secondary winding", secondary, vm.affine(scale=1/n, reference="ISO minus S, dotted minus undotted secondary")),
        "D1": DeviceWaveforms("Ideal secondary rectifier", secondary.affine(reference="S to OUT, anode to cathode"), diode_voltage),
        "Cout": DeviceWaveforms("Output capacitor", capacitor_current, capacitor_voltage(capacitor_current, inputs.capacitance_f, vo)),
    }
    # Return current in the clamp branch cancels winding current at VIN while
    # Q2 is on. The source supplies only the signed Q1-on winding current.
    source = q1_current.affine(reference="DC input source current; clamp return is subtracted")
    clamp_stats = clamp_voltage.statistics()
    inductor_stats = magnetic_current.statistics()
    primary_end = float(primary_current.segments[-1].evaluate(1))
    magnetic_end = float(magnetic_current.segments[-1].evaluate(1))
    clamp_end = float(clamp_voltage.segments[-1].evaluate(1))
    residuals = {
        "magnetizing_mean_voltage_v": vm.statistics()["mean"],
        "leakage_mean_voltage_v": leakage_voltage.statistics()["mean"],
        "clamp_mean_current_a": clamp_current.statistics()["mean"],
        "primary_periodicity_error_a": primary_end + peak,
        "magnetizing_periodicity_error_a": magnetic_end - magnetic_start,
        "clamp_periodicity_error_v": clamp_end - clamp_initial,
        "secondary_current_min_a": secondary.statistics()["min"],
    }
    if residuals["secondary_current_min_a"] < -1e-8 * max(1., n * peak):
        raise ModelDomainError("T24 secondary-current polarity failed the supported sub-mode check")
    result = _finish(inputs, "T24", mode, duty, devices, source, magnetic_current, 0.,
        metrics={"main_switch_duty": duty, "clamp_switch_duty": 1-duty,
                 "commutation_overlap_s": commutation, "energy_ramp_s": energy_ramp,
                 "clamp_interval_s": clamp_time, "clamp_resonant_angle_rad": theta,
                 "clamp_capacitance_f": cc, "clamp_voltage_mean_v": clamp_stats["mean"],
                 "clamp_voltage_peak_v": clamp_stats["max"],
                 "primary_current_peak_a": peak, "primary_current_valley_a": -peak,
                 "magnetizing_current_min_a": inductor_stats["min"],
                 "q1_gate_duty": duty, "q2_gate_duty": 1-duty},
        diagnostics=residuals,
        assumptions=(
            "T24 is a complementary, primary-resonance ACF sub-mode: Q1-on secondary commutation, Q1-on magnetization, Q2-on transfer. It is not a UCC28780 controller simulation.",
            "inductance_h is Lm; leakage_inductance_h is a finite primary-referred series Llk. The ideal transformer ratio is Np/Ns; Cclamp is connected CC-positive to VIN and Q2 drain CC/source SW.",
            "The first Llk-Cclamp resonant lobe and continuous secondary conduction throughout Q2-on are required. Boundary, early secondary turn-off, other resonance lobes, burst and startup modes are rejected.",
            "Q1 and Q2 channel currents are signed, can reverse, and include leakage/clamp circulation. Current RMS integrates the entire cycle. Negative current is not clipped.",
            "Ideal zero-capacitance switches change node voltage instantly with zero dead time. This approximation excludes transition charge/energy and does not establish ZVS or ZCS; no finite switching peak or loss follows from it.",
            "Cclamp charge, Lm/Llk flux, output-capacitor charge and input/output power close on the same periodic analytic solution. Output ripple is reconstructed at stiff DC output voltage.",
        ),
        warnings=("Switching-transition losses, gate-drive loss, transformer core/copper losses and thermal behavior remain UNKNOWN. Zero ideal stage loss is not an efficiency prediction.",))
    return replace(result, model_version=MODEL_VERSION, provenance={
        "physics_revision": MODEL_VERSION,
        "domain": "Complementary ideal primary-resonance first lobe, continuous secondary transfer during Q2-on; no dead time or Coss",
        "model": "Independent analytic three-interval primary-resonance active-clamp flyback circuit solution",
        "reference_url": "https://www.ti.com/lit/ds/symlink/ucc28780.pdf",
        "reference_note": "UCC28780 Rev A, sections 7.4.1-7.4.2 and 8.2.2.3: negative current/deadtime for ZVS and Llk-Cclamp primary resonance; this bounded fixed-frequency ideal model does not reproduce its control law.",
        "evidence": "Analytical circuit and independent numerical-integral verification only; no hardware or vendor executable correlation",
    })
