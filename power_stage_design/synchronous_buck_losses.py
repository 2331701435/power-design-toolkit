"""Auditable, partial datasheet loss screening for the ideal T22 CCM stage.

The circuit solution stays ideal. These estimates never feed back into duty,
waveforms or input-power balance and never claim full efficiency or thermal
qualification. Missing terms remain None. No Coss/Qrr term is added to imported
switching energies because vendor energy definitions and commutation tests differ.
"""
from __future__ import annotations

import ipaddress
import math
from urllib.parse import urlsplit


_DEVICE_NUMBERS = {
    "junction_temperature_c", "gate_voltage_v", "gate_resistance_ohm",
    "voltage_rating_v", "current_rating_a", "rds_on_ohm",
    "rds_reference_temperature_c", "rds_reference_gate_voltage_v",
    "rds_temperature_coefficient_per_c",
}
_DEVICE_FIELDS = _DEVICE_NUMBERS | {
    "part_number", "data_kind", "source_url", "source_note",
    "rds_temperature_note", "switching",
}
_SWITCH_NUMBERS = {
    "eon_j", "eoff_j", "reference_voltage_v", "reference_current_a",
    "reference_temperature_c", "reference_gate_voltage_v",
    "reference_gate_resistance_ohm",
}
_SWITCH_TEXT = {"source_url", "source_note", "scaling_assumption", "energy_scope"}
_EXCLUSIONS = (
    "Low-side channel/body-diode commutation losses are UNKNOWN; hard-switching Eon/Eoff are not transplanted to Q2.",
    "No separate Coss/Eoss or Qrr loss is added. Coverage depends on each quoted switching-energy test and its energy_scope.",
    "Dead-time/body-diode conduction, gate-driver power, magnetics, capacitor ESR, PCB parasitics and thermal feedback are not evaluated.",
    "Ideal-stage power balance excludes this separate datasheet screening; partial loss sums are not total loss or efficiency.",
)


def _text(value, field, *, nullable=False, limit=2048):
    if value is None and nullable:
        return None
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{field} requires a nonempty string of at most {limit} characters")
    if any(ord(char) < 32 and char not in "\n\t" for char in value):
        raise ValueError(f"Invalid control character in {field}")
    return value.strip()


def _source_url(value, field, *, nullable=False):
    value = _text(value, field, nullable=nullable)
    if value is None:
        return None
    try:
        parsed = urlsplit(value)
        host = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise ValueError(f"Invalid public source URL in {field}") from exc
    if (parsed.scheme not in {"http", "https"} or not host or parsed.username is not None
            or parsed.password is not None or port not in {None, 80, 443}
            or host.lower() == "localhost" or host.lower().endswith((".local", ".localhost"))
            or any(char.isspace() for char in value)):
        raise ValueError(f"{field} requires a public HTTP(S) source URL")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if "." not in host:
            raise ValueError(f"{field} requires a public source hostname")
    else:
        if not address.is_global:
            raise ValueError(f"{field} cannot refer to a private or reserved address")
    # This is citation metadata only. Validation never fetches the URL.
    return value


def _number(value, field, *, temperature=False, zero=False):
    if value is None:
        return None
    try:
        finite = type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        finite = False
    if not finite:
        raise ValueError(f"{field} must be a finite numeric value or null")
    if temperature:
        if not -40 <= value <= 175:
            raise ValueError(f"{field} must be within -40 to 175 degrees C")
    elif value < 0 or (not zero and value == 0):
        raise ValueError(f"{field} must be {'nonnegative' if zero else 'positive'}")
    return value


def _switching(record, key, *, synthetic):
    if record is None:
        return None
    if type(record) is not dict or set(record) - _SWITCH_NUMBERS - _SWITCH_TEXT:
        raise ValueError(f"Invalid {key}.switching fields")
    result = {}
    for field in sorted(_SWITCH_NUMBERS):
        result[field] = _number(record.get(field), f"{key}.switching.{field}",
            temperature=field == "reference_temperature_c",
            zero=field in {"eon_j", "eoff_j", "reference_gate_resistance_ohm"})
    has_energy = result["eon_j"] is not None or result["eoff_j"] is not None
    for field in sorted(_SWITCH_TEXT):
        nullable = not has_energy or (synthetic and field == "source_url")
        result[field] = (_source_url if field == "source_url" else _text)(
            record.get(field), f"{key}.switching.{field}", nullable=nullable)
    if has_energy:
        missing = sorted(field for field in _SWITCH_NUMBERS - {"eon_j", "eoff_j"}
                         if result[field] is None)
        if missing:
            raise ValueError(f"{key}.switching energies require reference conditions: {', '.join(missing)}")
    return result


def _validate_device_records(record, keys, *, label) -> dict:
    """Return canonical independent records without fetching any citation URL.

    Device numeric fields may be null. Known RDS(on) requires its measured
    temperature and gate voltage. Known energy requires all test conditions,
    source, explicit scaling assumption and energy accounting scope.
    """
    if record is None:
        record = {}
    if type(record) is not dict or set(record) - set(keys):
        raise ValueError(label)
    canonical = {}
    for key in keys:
        device = record.get(key)
        if device is None:
            canonical[key] = None
            continue
        if type(device) is not dict or set(device) - _DEVICE_FIELDS:
            raise ValueError(f"Invalid {key} device fields")
        kind = device.get("data_kind")
        if not isinstance(kind, str) or kind not in {"datasheet", "synthetic"}:
            raise ValueError(f"{key}.data_kind must be datasheet or synthetic")
        result = {
            "part_number": _text(device.get("part_number"), f"{key}.part_number", limit=160),
            "data_kind": kind,
            "source_note": _text(device.get("source_note"), f"{key}.source_note"),
            "source_url": _source_url(device.get("source_url"), f"{key}.source_url", nullable=kind == "synthetic"),
            "rds_temperature_note": _text(device.get("rds_temperature_note"), f"{key}.rds_temperature_note", nullable=True),
        }
        for field in sorted(_DEVICE_NUMBERS):
            result[field] = _number(device.get(field), f"{key}.{field}",
                temperature=field in {"junction_temperature_c", "rds_reference_temperature_c"},
                zero=field in {"gate_resistance_ohm", "rds_temperature_coefficient_per_c"})
        if result["rds_on_ohm"] is not None:
            for field in ("rds_reference_temperature_c", "rds_reference_gate_voltage_v"):
                if result[field] is None:
                    raise ValueError(f"{key}.rds_on_ohm requires {field}")
        if result["rds_temperature_coefficient_per_c"] is not None and result["rds_temperature_note"] is None:
            raise ValueError(f"{key} temperature coefficient requires rds_temperature_note")
        result["switching"] = _switching(device.get("switching"), key, synthetic=kind == "synthetic")
        canonical[key] = result
    return canonical


def validate_synchronous_buck_devices(record) -> dict:
    """Canonical Q1/Q2 records; the legacy T22 contract stays unchanged."""
    return _validate_device_records(record, ("Q1", "Q2"),
        label="Synchronous Buck devices must contain only Q1 and Q2")


def _known_sum(values):
    known = [value for value in values if value is not None]
    return sum(known) if known else None


def _same(a, b):
    return a is not None and b is not None and math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)


def _assess_device_common(result, key, device):
    """Assess ratings and RDS(T) conduction without assuming a commutation role."""
    stats = result.stress[key]
    voltage_peak = max(abs(stats["voltage_min_v"]), abs(stats["voltage_max_v"]))
    current_peak = max(abs(stats["current_min_a"]), abs(stats["current_max_a"]))
    assessment = {
        "design_id": result.design_id, "component": key, "source_record": device,
        "voltage_peak_v": voltage_peak, "current_peak_a": current_peak,
        "current_rms_a": stats["current_rms_a"], "rds_at_temperature_ohm": None,
        "known_conduction_loss_w": None, "eon_loss_w": None, "eoff_loss_w": None,
        "known_switching_loss_w": None, "known_loss_subtotal_w": None,
        "total_loss_w": None, "thermal_status": "UNKNOWN", "rating_violations": [],
        "unknown_terms": [], "assumptions": [], "switching_scaling": None,
        "loss_scope": f"Partial datasheet screening on ideal {result.topology_id} waveforms; no complete loss or thermal model.",
    }
    unknown = assessment["unknown_terms"]
    assumptions = assessment["assumptions"]
    if device is None:
        unknown.extend(("Conduction: no device record", "Eon: no device record", "Eoff: no device record"))
        assessment["assessment"] = "UNKNOWN: no independent device parameters supplied."
        return assessment
    assessment["part_number"] = device["part_number"]
    assessment["temperature_c"] = device["junction_temperature_c"]
    if device["data_kind"] == "synthetic":
        assumptions.append("SYNTHETIC validation data; not a real MOSFET selection or manufacturer specification.")
    for field, value, label in (("voltage_rating_v", voltage_peak, "Voltage"),
                                ("current_rating_a", current_peak, "Peak current versus continuous rating")):
        rating = device[field]
        if rating is None:
            unknown.append(f"{label} rating unavailable")
        elif value > rating:
            assessment["rating_violations"].append(f"{label} exceeds the entered rating ({value:g} > {rating:g})")
    rds, temperature, reference = device["rds_on_ohm"], device["junction_temperature_c"], device["rds_reference_temperature_c"]
    if rds is None or temperature is None:
        unknown.append("Conduction: RDS(on) or operating junction temperature missing")
    elif not _same(device["gate_voltage_v"], device["rds_reference_gate_voltage_v"]):
        unknown.append("Conduction: operating Vgs is missing or differs from the RDS(on) test; no gate-voltage scaling assumed")
    elif not _same(temperature, reference) and device["rds_temperature_coefficient_per_c"] is None:
        unknown.append("Conduction: temperature differs from the RDS(on) reference and no supported temperature coefficient was provided")
    else:
        coefficient = device["rds_temperature_coefficient_per_c"]
        resistance = rds if _same(temperature, reference) else rds * (1 + coefficient * (temperature - reference))
        conduction = stats["current_rms_a"] ** 2 * resistance
        if not math.isfinite(resistance) or resistance <= 0 or not math.isfinite(conduction):
            raise ValueError(f"{key}: temperature-scaled RDS(on) must remain finite and positive")
        assessment["rds_at_temperature_ohm"] = resistance
        assessment["known_conduction_loss_w"] = conduction
        assumptions.append("Conduction = full-period Irms squared times RDS(on) at the entered junction temperature; ideal waveforms are not recomputed for voltage drop.")
        if not _same(temperature, reference):
            assumptions.append("RDS(T) = RDS(Tref) * [1 + alpha * (T-Tref)]; " + device["rds_temperature_note"])
        else:
            assumptions.append("Operating temperature equals the quoted RDS(on) reference; no temperature extrapolation used.")
    return assessment


def _assess_device(result, key, device):
    assessment = _assess_device_common(result, key, device)
    if device is None:
        return assessment
    unknown = assessment["unknown_terms"]
    assumptions = assessment["assumptions"]
    switching = device["switching"]
    if key == "Q2":
        unknown.extend(("Eon: low-side reverse-channel/body-diode commutation is not the quoted hard-switching test",
                        "Eoff: low-side reverse-channel/body-diode commutation is not modeled"))
        assumptions.append("Q2 conducts source-to-drain in positive-current CCM. A hard-switching Eon/Eoff pair is retained as reference metadata but never applied to this different commutation.")
    elif switching is None:
        unknown.extend(("Eon: no referenced switching-energy data", "Eoff: no referenced switching-energy data"))
    else:
        matches = all(_same(device[operating], switching[reference_field]) for operating, reference_field in (
            ("junction_temperature_c", "reference_temperature_c"),
            ("gate_voltage_v", "reference_gate_voltage_v"),
            ("gate_resistance_ohm", "reference_gate_resistance_ohm")))
        if not matches:
            unknown.extend(("Eon: temperature/Vgs/Rg missing or different from the reference test; no scaling of those conditions assumed",
                            "Eoff: temperature/Vgs/Rg missing or different from the reference test; no scaling of those conditions assumed"))
        else:
            current_on = result.stress["L1"]["current_min_a"]
            current_off = result.stress["L1"]["current_max_a"]
            if current_on <= 0 or current_off <= 0:
                raise ValueError("T22 switching screening requires positive-current CCM")
            if switching["eon_j"] is not None or switching["eoff_j"] is not None:
                voltage_ratio = result.inputs.vin_v / switching["reference_voltage_v"]
                assessment["switching_scaling"] = {
                    "model": "linear_voltage_times_event_current",
                    "voltage_ratio": voltage_ratio,
                    "turn_on_current_a": current_on, "turn_off_current_a": current_off,
                    "turn_on_current_ratio": current_on / switching["reference_current_a"],
                    "turn_off_current_ratio": current_off / switching["reference_current_a"],
                    "frequency_hz": result.inputs.fsw_hz,
                    "screening_ratio_bounds": [0.5, 2.0],
                    "energy_scope": switching["energy_scope"],
                    "scaling_assumption": switching["scaling_assumption"],
                }
                assumptions.append("Q1 Eon scales at inductor valley current; Eoff at peak current. E = Eref * (Vin/Vref) * (Ievent/Iref), P = E * fsw. This user-declared linear estimate is not a validated device model or extrapolation accuracy guarantee.")
                assumptions.append("Voltage and event-current ratios must each be within 0.5 to 2.0. These are software screening limits, not physical validity or accuracy guarantees; current scaling is a simplification in place of manufacturer energy curves.")
                assumptions.append("Quoted energy accounting scope: " + switching["energy_scope"] + "; no separate Coss/Eoss/Qrr is added.")
                for field, output, current in (("eon_j", "eon_loss_w", current_on), ("eoff_j", "eoff_loss_w", current_off)):
                    if switching[field] is None:
                        unknown.append(f"{field}: energy missing; retained as UNKNOWN")
                    elif not (0.5 <= voltage_ratio <= 2.0 and 0.5 <= current / switching["reference_current_a"] <= 2.0):
                        unknown.append(f"{field}: voltage or event-current ratio exceeds the 0.5..2.0 software screening bounds; extrapolation is UNKNOWN")
                    else:
                        power = switching[field] * voltage_ratio * (current / switching["reference_current_a"]) * result.inputs.fsw_hz
                        if not math.isfinite(power):
                            raise ValueError(f"{key}: scaled {field} is not finite")
                        assessment[output] = power
            else:
                unknown.extend(("Eon: energy missing", "Eoff: energy missing"))
    assessment["known_switching_loss_w"] = _known_sum((assessment["eon_loss_w"], assessment["eoff_loss_w"]))
    assessment["known_loss_subtotal_w"] = _known_sum((assessment["known_conduction_loss_w"], assessment["known_switching_loss_w"]))
    assessment["assessment"] = "PARTIAL: known terms only; total loss and thermal behavior remain UNKNOWN." if assessment["known_loss_subtotal_w"] is not None else "UNKNOWN: supplied data do not establish a usable loss term."
    return assessment


def assess_synchronous_buck(result, record=None) -> dict:
    """Assess independent Q1/Q2 records against the current ideal T22 result."""
    if result.topology_id != "T22":
        raise ValueError("Synchronous Buck device records require topology T22")
    if result.mode != "CCM" or not {"Q1", "Q2", "L1"} <= set(result.stress):
        raise ValueError("Synchronous Buck loss screening requires a valid T22 CCM result")
    canonical = validate_synchronous_buck_devices(record)
    devices = {key: _assess_device(result, key, canonical[key]) for key in ("Q1", "Q2")}
    conduction = [item["known_conduction_loss_w"] for item in devices.values()]
    switching = [item["known_switching_loss_w"] for item in devices.values()]
    subtotal = _known_sum(item["known_loss_subtotal_w"] for item in devices.values())
    return {
        "design_id": result.design_id, "topology": "T22", "devices": devices,
        "device_records": canonical,
        "known_conduction_loss_w": _known_sum(conduction),
        "conduction_loss_w": sum(conduction) if all(value is not None for value in conduction) else None,
        "known_switching_loss_w": _known_sum(switching),
        "known_loss_subtotal_w": subtotal, "total_loss_w": None,
        "status": "PARTIAL" if subtotal is not None else "UNKNOWN", "thermal_status": "UNKNOWN",
        "unknown_terms": [f"{key}: {term}" for key, item in devices.items() for term in item["unknown_terms"]],
        "assumptions": ["Datasheet screening uses current ideal waveforms; it does not alter stage power balance, duty or operating mode.",
                        "Only user-supplied referenced energy values are used. Manufacturer definitions and test circuits must be checked for transferability."],
        "exclusions": list(_EXCLUSIONS),
        "commutation_reference_url": "https://www.ti.com/lit/ds/symlink/lm5146.pdf",
        "commutation_reference_note": "LM5146 datasheet, MOSFET selection/loss discussion: low-side channel/body-diode commutation differs from high-side hard switching.",
    }


def example_synthetic_devices() -> dict:
    """Independent numerical fixture only; never presented as a real device."""
    return validate_synchronous_buck_devices({key: {
        "part_number": f"SYNTHETIC-{key}-{resistance * 1000:g}mOhm",
        "data_kind": "synthetic", "source_url": None,
        "source_note": "Synthetic analytical acceptance fixture; not a manufacturer datasheet or a suggested part.",
        "junction_temperature_c": 25, "gate_voltage_v": 4.5,
        "rds_on_ohm": resistance, "rds_reference_temperature_c": 25,
        "rds_reference_gate_voltage_v": 4.5,
    } for key, resistance in (("Q1", .025), ("Q2", .012))})
