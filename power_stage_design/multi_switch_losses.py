"""Independent MOSFET records and partial loss estimates for T23/T24.

Shared validation and temperature-dependent channel conduction use the T22
implementation. A topology's explicit commutation contract determines which
switching energy measurements are transferable; waveform peaks alone do not.
"""
from __future__ import annotations

import math

from .synchronous_buck_losses import (
    _assess_device_common,
    _known_sum,
    _same,
    _validate_device_records,
    assess_synchronous_buck,
    validate_synchronous_buck_devices,
)

SWITCH_KEYS = {"T22": ("Q1", "Q2"), "T23": ("Q1", "Q2", "Q3", "Q4"), "T24": ("Q1", "Q2")}


def switch_keys(topology_id):
    """Return the exact independent device slots accepted by this topology."""
    if topology_id not in SWITCH_KEYS:
        raise ValueError("Independent switch records require topology T22, T23 or T24")
    return SWITCH_KEYS[topology_id]


def validate_switch_devices(record, topology_id) -> dict:
    """Canonicalize independent source records; no source URL is fetched."""
    keys = switch_keys(topology_id)
    if topology_id == "T22":
        return validate_synchronous_buck_devices(record)
    return _validate_device_records(record, keys,
        label=f"{topology_id} switch devices must contain only {', '.join(keys)}")


def _commutation(result):
    if result.topology_id == "T23":
        from .four_switch_buck_boost import four_switch_commutation
        return four_switch_commutation(result)
    # No generic forward double-pulse energy may be transplanted to the
    # resonant active clamp. A later transition model can add qualified data.
    return {key: {
        "role": "active_clamp_commutation",
        "note": "Active-clamp resonant/leakage commutation is not the referenced forward hard-switching test; Eon/Eoff and ZVS/ZCS are not established by channel RMS.",
    } for key in switch_keys(result.topology_id)}


def _hard_switching(device, assessment, event):
    """Estimate one on/off pair using explicit event currents and voltage.

    The declared 0.5..2 ratios are screening limits, not accuracy guarantees.
    Temperature, Vgs and Rg must match the quoted reference exactly.
    """
    unknown, assumptions = assessment["unknown_terms"], assessment["assumptions"]
    switching = device["switching"]
    if switching is None:
        unknown.extend(("Eon: no referenced switching-energy data", "Eoff: no referenced switching-energy data"))
        return
    if not all(_same(device[operating], switching[reference]) for operating, reference in (
            ("junction_temperature_c", "reference_temperature_c"),
            ("gate_voltage_v", "reference_gate_voltage_v"),
            ("gate_resistance_ohm", "reference_gate_resistance_ohm"))):
        unknown.extend(("Eon: temperature/Vgs/Rg missing or different from the reference test; no scaling of those conditions assumed",
                        "Eoff: temperature/Vgs/Rg missing or different from the reference test; no scaling of those conditions assumed"))
        return
    if switching["eon_j"] is None and switching["eoff_j"] is None:
        unknown.extend(("Eon: energy missing", "Eoff: energy missing"))
        return
    values = [event.get(key) for key in ("voltage_v", "turn_on_current_a", "turn_off_current_a", "frequency_hz")]
    if not all(type(value) in (float, int) and math.isfinite(value) and value > 0 for value in values):
        raise ValueError("Hard-switching screening requires explicit finite positive voltage, event currents and frequency")
    voltage, on_current, off_current, frequency = values
    voltage_ratio = voltage / switching["reference_voltage_v"]
    assessment["switching_scaling"] = {
        "model": "linear_voltage_times_event_current",
        "voltage_ratio": voltage_ratio,
        "turn_on_current_a": on_current, "turn_off_current_a": off_current,
        "turn_on_current_ratio": on_current / switching["reference_current_a"],
        "turn_off_current_ratio": off_current / switching["reference_current_a"],
        "frequency_hz": frequency, "screening_ratio_bounds": [0.5, 2.0],
        "energy_scope": switching["energy_scope"],
        "scaling_assumption": switching["scaling_assumption"],
    }
    assumptions.extend((
        "E = Eref * (Vblocking/Vref) * (Ievent/Iref), P = E * event frequency. Event values come from the selected modulation; this user-declared linear estimate is not a validated device model.",
        "Voltage and each event-current ratio must be within 0.5 to 2.0. These are software screening limits, not physical validity or accuracy guarantees.",
        "Quoted energy accounting scope: " + switching["energy_scope"] + "; no separate Coss/Eoss/Qrr is added.",
    ))
    for field, output, current in (("eon_j", "eon_loss_w", on_current), ("eoff_j", "eoff_loss_w", off_current)):
        ratio = current / switching["reference_current_a"]
        if switching[field] is None:
            unknown.append(f"{field}: energy missing; retained as UNKNOWN")
        elif not (0.5 <= voltage_ratio <= 2 and 0.5 <= ratio <= 2):
            unknown.append(f"{field}: voltage or event-current ratio exceeds the 0.5..2.0 software screening bounds; extrapolation is UNKNOWN")
        else:
            power = switching[field] * voltage_ratio * ratio * frequency
            if not math.isfinite(power):
                raise ValueError(f"{assessment['component']}: scaled {field} is not finite")
            assessment[output] = power


def _assess_switch(result, key, device, event):
    assessment = _assess_device_common(result, key, device)
    role = event["role"]
    assessment["commutation_role"] = role
    assessment["commutation_note"] = event["note"]
    assessment["assumptions"].append(event["note"])
    if result.topology_id == "T23":
        rail = result.inputs.vin_v if key in {"Q1", "Q2"} else result.inputs.vout_v
        requirement = max(assessment["voltage_peak_v"], rail)
        assessment["required_blocking_voltage_v"] = requirement
        assessment["blocking_requirement_basis"] = "At least the bridge supply rail, even when this operating point holds the switch on. Startup and switching overshoot are not modeled; additional design margin remains unassessed."
        assessment["assumptions"].append(assessment["blocking_requirement_basis"])
        if device is not None and device["voltage_rating_v"] is not None:
            rating = device["voltage_rating_v"]
            if assessment["voltage_peak_v"] <= rating < requirement:
                assessment["rating_violations"].append(f"Voltage rating below the bridge supply blocking requirement ({rating:g} < {requirement:g}); a zero steady-state Vds on a held-on switch does not remove this requirement")
    if device is None:
        return assessment
    if role == "hard_switching":
        _hard_switching(device, assessment, event)
    elif role in {"constant_on", "constant_off"}:
        assessment["eon_loss_w"] = 0.0
        assessment["eoff_loss_w"] = 0.0
        assessment["assumptions"].append("This ideal steady-state modulation has no gate turn-on/off events for this switch. Its Eon/Eoff contribution is zero for that reason, not because a datasheet value is missing. Startup, gate refresh, leakage and displacement losses are excluded.")
    elif role in {"reverse_commutation", "active_clamp_commutation"}:
        assessment["unknown_terms"].extend((f"Eon: {event['note']}", f"Eoff: {event['note']}"))
    else:
        raise ValueError(f"Unknown commutation role for {key}: {role}")
    assessment["known_switching_loss_w"] = _known_sum((assessment["eon_loss_w"], assessment["eoff_loss_w"]))
    assessment["known_loss_subtotal_w"] = _known_sum((assessment["known_conduction_loss_w"], assessment["known_switching_loss_w"]))
    assessment["assessment"] = "PARTIAL: known terms only; total loss and thermal behavior remain UNKNOWN." if assessment["known_loss_subtotal_w"] is not None else "UNKNOWN: supplied data do not establish a usable loss term."
    return assessment


def assess_switch_devices(result, record=None) -> dict:
    """Assess independent channel conduction and qualified switching energies."""
    keys = switch_keys(result.topology_id)
    if result.topology_id == "T22":
        return assess_synchronous_buck(result, record)
    if not set(keys) <= set(result.stress):
        raise ValueError("The power-stage result does not contain every independent switch")
    canonical = validate_switch_devices(record, result.topology_id)
    events = _commutation(result)
    if set(events) != set(keys):
        raise ValueError("The commutation contract does not match the topology's switch set")
    devices = {key: _assess_switch(result, key, canonical[key], events[key]) for key in keys}
    conduction = [item["known_conduction_loss_w"] for item in devices.values()]
    subtotal = _known_sum(item["known_loss_subtotal_w"] for item in devices.values())
    is_four_switch = result.topology_id == "T23"
    return {
        "design_id": result.design_id, "topology": result.topology_id,
        "devices": devices, "device_records": canonical,
        "known_conduction_loss_w": _known_sum(conduction),
        "conduction_loss_w": sum(conduction) if all(value is not None for value in conduction) else None,
        "known_switching_loss_w": _known_sum(item["known_switching_loss_w"] for item in devices.values()),
        "known_loss_subtotal_w": subtotal, "total_loss_w": None,
        "status": "PARTIAL" if subtotal is not None else "UNKNOWN", "thermal_status": "UNKNOWN",
        "unknown_terms": [f"{key}: {term}" for key, item in devices.items() for term in item["unknown_terms"]],
        "assumptions": [
            "Independent datasheet estimates use current model waveforms and do not change duty, current, or modeled power balance.",
            "RDS(T) conduction uses each switch's full-period RMS, including negative channel current where present.",
            "Forward hard-switching Eon/Eoff is used only for the model's explicitly identified hard-switching events; reference test circuit and source coverage must be checked.",
        ],
        "exclusions": [
            "Reverse-channel/body-diode or active-clamp resonant commutation remains UNKNOWN; ideal waveforms do not prove ZVS/ZCS.",
            "No separate Coss/Eoss or Qrr loss is added to imported switching energies.",
            "Gate drive, dead-time/body-diode loss, off-state leakage, magnetics, capacitor ESR, PCB parasitics and thermal feedback are not included in this MOSFET assessment.",
            "Known-item subtotals are not total converter loss or efficiency; unlisted components are not assumed lossless in real hardware.",
        ],
        "commutation_reference_url": "https://www.ti.com/lit/ds/symlink/lm5176.pdf" if is_four_switch else "https://www.ti.com/lit/ds/symlink/ucc28780.pdf",
        "commutation_reference_note": "LM5176 datasheet sections 8.2.2.12-13 distinguish the input high-side and output low-side switching roles; this ideal modulation is not an LM5176 controller simulation." if is_four_switch else "UCC28780 datasheet sections 7.4.1-7.4.2 and 8.2.2.3 (pp21-22, 41) describe negative magnetizing current, dead time, switch-node capacitance and Llk/Cclamp resonance; generic hard-switching energy does not establish those losses or guarantee ZVS/ZCS.",
    }
