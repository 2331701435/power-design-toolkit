"""Preserve Python float/int identity across JavaScript JSON number transport.

Desktop input hashes deliberately distinguish 100000.0 from 100000. JavaScript
has a single Number type and JSON.stringify erases that distinction. Metadata
records only numeric representation, never substitutes a stored result or skips
core identity/domain checks. Keep this on editable requests/projects, not plots.
"""
from copy import deepcopy
import json
import math

KEY = '_mobile_numeric_types'


def annotate_numbers(document):
    if not isinstance(document, dict):
        raise TypeError('Numeric transport document must be an object')
    result = restore_numbers(document)
    floats, negative_zero = [], []
    def walk(value, path):
        if isinstance(value, dict):
            for key, item in value.items():
                walk(item, path + [key])
        elif isinstance(value, list):
            for index, item in enumerate(value):
                walk(item, path + [index])
        elif type(value) is float and math.isfinite(value) and value.is_integer():
            floats.append(path)
            if value == 0 and math.copysign(1, value) < 0:
                negative_zero.append(path)
    walk(result, [])
    if floats:
        result[KEY] = {'version': 1, 'float_paths': floats, 'negative_zero_paths': negative_zero}
    return result


def restore_numbers(document):
    result = deepcopy(document)
    def restore(value):
        if isinstance(value, list):
            return [restore(item) for item in value]
        if not isinstance(value, dict):
            return value
        metadata = value.pop(KEY, None)
        value = {key: restore(item) for key, item in value.items()}
        if metadata is None:
            return value
        if not isinstance(metadata, dict) or metadata.get('version') != 1 or set(metadata) != {'version', 'float_paths', 'negative_zero_paths'}:
            raise ValueError('Unsupported numeric transport metadata')
        floats = metadata['float_paths']; negative = metadata['negative_zero_paths']
        if not isinstance(floats, list) or not isinstance(negative, list) or len(floats) + len(negative) > 20000:
            raise ValueError('Invalid numeric transport path list')
        def target(path):
            if not isinstance(path, list) or not 1 <= len(path) <= 40 or any(type(k) not in (str, int) for k in path):
                raise ValueError('Invalid numeric transport path')
            current = value
            for key in path[:-1]:
                if isinstance(current, dict) and isinstance(key, str) and key in current:
                    current = current[key]
                elif isinstance(current, list) and type(key) is int and 0 <= key < len(current):
                    current = current[key]
                else:
                    return None  # A user may intentionally remove/disable an optional record.
            key = path[-1]
            if isinstance(current, dict) and isinstance(key, str) and key in current:
                return current, key
            if isinstance(current, list) and type(key) is int and 0 <= key < len(current):
                return current, key
            return None
        for paths, is_negative in ((floats, False), (negative, True)):
            for path in paths:
                pair = target(path)
                if pair is None:
                    continue
                parent, key = pair
                number = parent[key]
                # Null/text/bool are not coerced: the original core validates them.
                if type(number) not in (int, float):
                    continue
                if not math.isfinite(number):
                    raise ValueError('Transported numbers must be finite')
                if is_negative:
                    if number == 0:
                        parent[key] = -0.0
                else:
                    parent[key] = float(number)
        return value
    return restore(result)


def project_request_from_text(text):
    if not isinstance(text, str) or len(text.encode('utf-8')) > 8 * 1024 * 1024:
        raise ValueError('Project text must be bounded UTF-8 JSON')
    def invalid_constant(token):
        raise ValueError('Non-finite JSON constant: ' + token)
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Duplicate JSON key: ' + key)
            result[key] = value
        return result
    document = json.loads(text, parse_constant=invalid_constant, object_pairs_hook=unique_object)
    if not isinstance(document, dict):
        raise ValueError('Project JSON must be an object')
    if document.get('schema') == 'power-design-toolkit/power-stage-project':
        return {'action': 'powerstage.calculate', 'project': annotate_numbers(document)}
    if document.get('schema') == 'power-design-toolkit/mobile-project':
        # An identified project envelope must never fall back to a bare request:
        # a future format may contain action/inputs fields with new semantics.
        if type(document.get('schema_version')) is not int or document['schema_version'] != 1:
            raise ValueError('Unsupported mobile project version; expected integer schema_version 1')
        request = document.get('request')
        if not isinstance(request, dict):
            raise ValueError('Mobile project request is missing')
        if not isinstance(request.get('action'), str) or not request['action'].strip():
            raise ValueError('Mobile project request action must be a non-empty string')
        return annotate_numbers(request)
    if 'schema' in document:
        raise ValueError('Unknown project schema; refusing to reinterpret it as a bare request')
    if isinstance(document.get('action'), str):
        return annotate_numbers(document)
    if isinstance(document.get('inputs'), dict) and document['inputs'].get('topology'):
        return {'action': 'powerstage.calculate', 'project': annotate_numbers(document)}
    if document.get('topology'):
        return annotate_numbers({'action': 'powerstage.calculate', 'inputs': document})
    raise ValueError('Unknown mobile/desktop project format')
