"""Private mobile user overlays, using the existing device/core library formats.

Only /mobilefs/user-libraries is mutated. Packaged reference records cannot be
shadowed. Provenance is preserved separately because legacy record dataclasses
cannot carry it; evaluators return both the exact selected record and provenance.
"""
from __future__ import annotations
from dataclasses import asdict
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path

KINDS = ('llc_primary', 'llc_sr', 'pfc_mosfet', 'pfc_core', 'pfc_material')
SCHEMA = 'power-design-toolkit-mobile-user-library-v1'


def _paths():
    from mobile_bridge import user_path
    return {name: user_path('user-libraries/' + file, create_parent=True) for name, file in {
        'llc': 'llc-devices.json', 'pfc': 'pfc-devices.json', 'core': 'pfc-cores.json', 'provenance': 'provenance.json'}.items()}


def _builtin(kind):
    from mobile_bridge import source_path
    if kind in ('llc_primary', 'llc_sr'):
        data = json.loads((source_path() / 'llc_design/data/devices.json').read_text())
        return data['primary_mosfets' if kind == 'llc_primary' else 'sr_mosfets']
    if kind == 'pfc_mosfet':
        return json.loads((source_path() / 'pfc_design/data/mosfets.json').read_text())['mosfets']
    if kind == 'pfc_core':
        return json.loads((source_path() / 'pfc_design/data/cores.json').read_text())['cores']
    if kind == 'pfc_material':
        rows = json.loads((source_path() / 'pfc_design/data/steinmetz_coefficients.json').read_text())['materials']
        return [{'name': name, 'k': row['k'], 'alpha': row['alpha'], 'beta': row['beta'],
                 'f_min_khz': row['f_range_kHz'][0], 'f_max_khz': row['f_range_kHz'][1]} for name, row in rows.items()]
    raise ValueError('Unknown user library kind')


def _id(kind, record):
    value = record.get('name' if kind == 'pfc_material' else 'part_number')
    if not isinstance(value, str) or not value.strip() or len(value) > 160:
        raise ValueError('A nonempty part number/material name of at most 160 characters is required')
    return value.strip()


def _db(kind):
    paths = _paths()
    if kind.startswith('llc_'):
        from llc_design.models.devices import DeviceDatabase
        return DeviceDatabase(user_path=paths['llc'])
    if kind == 'pfc_mosfet':
        from pfc_design.engineering.device_library import PFCDeviceDatabase
        return PFCDeviceDatabase(user_path=paths['pfc'])
    from pfc_design.magnetics.user_core_library import UserCoreLibrary
    return UserCoreLibrary(paths['core'])


def _records(kind):
    db = _db(kind)
    if kind == 'llc_primary':
        return [asdict(x) for x in db.user_primary]
    if kind == 'llc_sr':
        return [asdict(x) for x in db.user_sr]
    if kind == 'pfc_mosfet':
        return [asdict(x) for x in db.user]
    if kind == 'pfc_core':
        return [asdict(x) for x in db.cores]
    return [{k: getattr(x, k) for k in ('name', 'k', 'alpha', 'beta', 'f_min_khz', 'f_max_khz')} for x in db.steinmetz.values()]


def _metadata():
    path = _paths()['provenance']
    if not path.exists():
        return {}
    from llc_design.control.design_session import strict_json_loads
    value = strict_json_loads(path.read_text())
    if not isinstance(value, dict):
        raise ValueError('Invalid user-library provenance document')
    return value


def _atomic(path, value):
    text = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(text, encoding='utf-8')
    temporary.replace(path)


def _provenance(value):
    if not isinstance(value, dict) or set(value) - {'data_kind', 'source_url', 'source_note', 'reference_conditions'}:
        raise ValueError('Provide data_kind, source_note and optional source_url/reference_conditions')
    if value.get('data_kind') not in {'datasheet', 'synthetic', 'user_model'}:
        raise ValueError('data_kind must be datasheet, synthetic or user_model')
    if not isinstance(value.get('source_note'), str) or not value['source_note'].strip():
        raise ValueError('A source note describing reference conditions is required')
    url = value.get('source_url')
    if value['data_kind'] == 'datasheet' and (not isinstance(url, str) or not url.startswith(('https://', 'http://'))):
        raise ValueError('Datasheet records require an explicit public source URL')
    return deepcopy(value)


def _validate(kind, record):
    from mobile_bridge import _input
    _input(record)
    name = _id(kind, record)
    if any(_id(kind, item).casefold() == name.casefold() for item in _builtin(kind)):
        raise ValueError('Built-in names cannot be overwritten; clone to a new user name')
    if kind.startswith('llc_'):
        from llc_design.core.spec import MosfetSpec
        obj = MosfetSpec(**record)
        positive = ('vds_max_v', 'id_cont_a', 'rds_on_25_ohm', 'rds_on_hot_ohm', 'hot_temperature_c', 'eoff_ref_v', 'eoff_ref_i', 'gate_voltage_v')
    elif kind == 'pfc_mosfet':
        from pfc_design.core.spec import MosfetSpec
        obj = MosfetSpec(**record)
        positive = ('vds_max', 'id_25c', 'id_100c', 'rds_on_25c', 'rds_on_150c', 'vgs', 'e_ref_v', 'e_ref_i')
    elif kind == 'pfc_core':
        from pfc_design.magnetics.core_entry import CoreSpec
        obj = CoreSpec(**record)
        positive = ('od_mm', 'id_mm', 'ht_mm', 'ae_cm2', 'le_cm', 've_cm3', 'al_nH_per_t2', 'ui', 'bs_T')
        if obj.od_mm <= obj.id_mm or len(obj.dc_bias_coeffs) != 5:
            raise ValueError('Core OD must exceed ID and the explicit DC-bias polynomial needs five coefficients')
    else:
        from pfc_design.magnetics.steinmetz import SteinmetzMaterial
        obj = SteinmetzMaterial(**record)
        positive = ('k', 'alpha', 'beta', 'f_min_khz', 'f_max_khz')
        if obj.f_min_khz >= obj.f_max_khz:
            raise ValueError('Material frequency range must be increasing')
    for key in positive:
        value = getattr(obj, key)
        if type(value) not in (float, int) or value <= 0 or not math.isfinite(value):
            raise ValueError(f'{key} must be finite and positive')
    if kind in {'llc_primary', 'llc_sr', 'pfc_mosfet'}:
        for key, value in asdict(obj).items():
            if type(value) in (int, float) and value < 0:
                raise ValueError(f'{key} cannot be negative')
    return obj


def _upsert(kind, record, provenance, overwrite=False):
    obj = _validate(kind, record)
    source = _provenance(provenance)
    name = _id(kind, record)
    old = next((r for r in _records(kind) if _id(kind, r).casefold() == name.casefold()), None)
    if old is not None and not overwrite:
        raise FileExistsError('User record exists; explicit overwrite:true is required')
    db = _db(kind)
    if kind.startswith('llc_'):
        db.save_user_device('primary' if kind == 'llc_primary' else 'sr', obj, overwrite=overwrite)
    elif kind == 'pfc_mosfet':
        db.save_user_device(obj, overwrite=overwrite)
    elif kind == 'pfc_core':
        db.save_core(obj, overwrite=overwrite)
    else:
        db.save_steinmetz(obj)
    meta = _metadata()
    meta[kind + ':' + name.casefold()] = source
    _atomic(_paths()['provenance'], meta)
    return _get(kind, name)


def _get(kind, name):
    record = next((r for r in _records(kind) if _id(kind, r).casefold() == str(name).casefold()), None)
    if record is None:
        raise KeyError('User record not found: ' + str(name))
    encoded = json.dumps(record, sort_keys=True, allow_nan=False)
    return {'kind': kind, 'name': _id(kind, record), 'record': record,
            'record_identity': hashlib.sha256(encoded.encode()).hexdigest(),
            'provenance': _metadata().get(kind + ':' + str(name).casefold()), 'origin': 'user'}


def _evaluate(kind, request):
    if 'record' in request:
        obj = _validate(kind, request['record'])
        selected = {'kind': kind, 'record': request['record'], 'provenance': _provenance(request['provenance']), 'origin': 'inline-not-saved'}
    else:
        selected = _get(kind, request['name'])
        obj = _validate(kind, selected['record'])
    if kind.startswith('llc_'):
        from llc_design.models.devices import DeviceDatabase
        from llc_design.models.system import LLCSystemAnalyzer
        from webapp.service import spec_from_payload
        db = DeviceDatabase(user_path=_paths()['llc'])
        role = 'primary' if kind == 'llc_primary' else 'sr'
        collection = db.primary if role == 'primary' else db.sr
        collection[:] = [r for r in collection if r.part_number != obj.part_number] + [obj]
        spec = spec_from_payload({**request.get('spec', {}), role + '_device': obj.part_number})
        result = LLCSystemAnalyzer(device_database=db).analyze(spec)
        return {'selection': selected, 'analysis': result, 'summary': {'nominal_efficiency': result.nominal.efficiency, 'nominal_total_loss_w': result.nominal.total_loss_w, 'selected_device': obj.part_number}, 'scope': 'Existing LLC loss model, with exactly the selected user record; legacy optional fields retain their original model semantics.'}
    if kind == 'pfc_mosfet':
        from pfc_design.engineering.ttpl_design import TTPLDesignSpec, analyze_ttpl_design
        from pfc_design.engineering.device_loss import evaluate_hf_device
        spec = TTPLDesignSpec(**request.get('spec', {}))
        result = evaluate_hf_device(analyze_ttpl_design(spec), obj, vin_rms_v=request.get('vin_rms_v', spec.vin_nom_rms_v), **request.get('conditions', {}))
        return {'selection': selected, 'analysis': result, 'summary': {'total_modeled_loss_w': result.total_w, 'rds_hot_ohm': result.rds_hot_ohm, 'selected_device': obj.part_number}, 'scope': 'Existing TTPL averaged sizing loss model; legacy Eon/Eoff/rise-time/Coss rules are preserved. This is not the separate T22/T23/T24 datasheet-loss contract.'}
    if kind == 'pfc_material':
        frequency = request.get('frequency_hz', 65000.0)
        flux = request.get('b_peak_t', .05)
        volume = request.get('volume_m3', 6e-6)
        duty = request.get('duty', .5)
        method = request.get('method', 'igse')
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in (frequency, flux, volume, duty)):
            raise ValueError('Material workpoint values must be finite numbers')
        if not obj.f_min_khz * 1000 <= frequency <= obj.f_max_khz * 1000:
            raise ValueError('Frequency lies outside the selected material fit range')
        if flux <= 0 or volume <= 0 or not 0 < duty < 1 or method not in {'ose', 'mse', 'igse'}:
            raise ValueError('Positive flux/volume, 0<duty<1 and an explicit OSE/MSE/iGSE method are required')
        return {'selection': selected, 'summary': {'core_loss_w': obj.core_loss(frequency, flux, volume, method, duty)}, 'scope': 'Existing Steinmetz model; the legacy record has no flux/temperature fit bounds, so verify those from the recorded source.'}
    from pfc_design.magnetics.core_database import CoreDatabase
    from pfc_design.models.system import SystemAnalyzer
    from pfc_design.core.spec import DesignSpec
    db = CoreDatabase(user_path=_paths()['core'])
    # Explicit selection is passed directly. User material fits are merged by the
    # original CoreDatabase, without editing the reference coefficients.
    material = db.get_steinmetz(obj.material)
    if material is None or material.name.casefold() != obj.material.casefold():
        raise ValueError('Select an exact saved or bundled material fit before evaluating this user core; no generic fallback is permitted')
    spec = DesignSpec(**request.get('spec', {}))
    if not material.f_min_khz * 1000 <= spec.fsw <= material.f_max_khz * 1000:
        raise ValueError('Switching frequency is outside the selected material fit range')
    result = SystemAnalyzer(db).analyze(spec, preferred_core=obj, n_cores=request.get('n_cores', 2))
    op, design = result['op'], result['inductor_design']
    result['op'] = {k: v for k, v in vars(op).items() if not k.startswith('_')}
    result['op'].update(d_min=op.d_min, d_max=op.d_max)
    result['inductor_design'] = {**vars(design), 'window_fill_factor': design.kw, 'ae_total_cm2': design.ae_total_cm2, 've_total_cm3': design.ve_total_cm3}
    material_source = next((r for r in _records('pfc_material') if r['name'].casefold() == material.name.casefold()), None)
    material_selection = _get('pfc_material', material_source['name']) if material_source else {'name': material.name, 'origin': 'bundled-reference'}
    return {'selection': selected, 'material_selection': material_selection, 'analysis': result, 'summary': {'efficiency': result['efficiency'], 'total_loss_w': result['total_loss'], 'selected_core': obj.part_number}, 'scope': 'Original interleaved PFC inductor/system design with the selected core and matching material. A missing material model is not invented.'}


def library_dispatch(action, payload):
    from mobile_bridge import user_path
    if 'overwrite' in payload and type(payload['overwrite']) is not bool:
        raise ValueError('overwrite must be an explicit JSON boolean')
    kind = payload.get('kind', 'llc_primary')
    if kind not in KINDS:
        raise ValueError('kind must be one of ' + ', '.join(KINDS))
    op = action.split('.', 1)[1]
    if op == 'template':
        record = deepcopy(_builtin(kind)[0])
        record['name' if kind == 'pfc_material' else 'part_number'] = 'MOBILE_SYNTHETIC_' + kind.upper()
        return {'record': record, 'provenance': {'data_kind': 'synthetic', 'source_note': 'Synthetic editable copy of the bundled reference; not a selected manufacturer part.'}, 'note': 'Review every parameter and reference condition before saving a real part.'}
    if op == 'list':
        return {'kind': kind, 'records': [_get(kind, _id(kind, r)) for r in _records(kind)], 'binding': 'LLC records are merged into all LLC calculations; PFC records/core fits are explicitly selectable through library.evaluate. Legacy pfc-design MOSFET CLI selection uses its original built-in-only database.'}
    if op == 'get':
        return _get(kind, payload['name'])
    if op == 'upsert':
        return _upsert(kind, payload['record'], payload['provenance'], payload.get('overwrite', False))
    if op == 'delete':
        selected = _get(kind, payload['name'])
        db = _db(kind)
        if kind.startswith('llc_'):
            db.delete_user_device('primary' if kind == 'llc_primary' else 'sr', payload['name'])
        elif kind == 'pfc_mosfet':
            db.delete_user_device(payload['name'])
        elif kind == 'pfc_core':
            db.delete_core(payload['name'])
        else:
            db.steinmetz.pop(selected['name'])
            _atomic(db.path, db._payload())
        meta = _metadata()
        meta.pop(kind + ':' + payload['name'].casefold(), None)
        _atomic(_paths()['provenance'], meta)
        return {'deleted': selected['name'], 'kind': kind}
    if op == 'evaluate':
        return _evaluate(kind, payload)
    if op == 'export':
        path = user_path(payload.get('path', 'exports/' + kind + '-library.json'), create_parent=True)
        bundle = {'schema': SCHEMA, 'kind': kind, 'records': [_get(kind, _id(kind, r)) for r in _records(kind)]}
        _atomic(path, bundle)
        return {'path': str(path.relative_to(_paths()['llc'].parents[1])), 'count': len(bundle['records'])}
    if op == 'import':
        from llc_design.control.design_session import strict_json_loads, MAX_FILE_BYTES
        path = user_path(payload['path'])
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ValueError('Library import exceeds project size limit')
        bundle = strict_json_loads(path.read_text())
        if bundle.get('schema') != SCHEMA or bundle.get('kind') != kind or not isinstance(bundle.get('records'), list):
            raise ValueError('Invalid or mismatched mobile user-library bundle')
        names = set()
        existing = {_id(kind, r).casefold() for r in _records(kind)}
        for entry in bundle['records']:
            _validate(kind, entry['record']); _provenance(entry['provenance'])
            name = _id(kind, entry['record']).casefold()
            if name in names or (name in existing and not payload.get('overwrite', False)):
                raise ValueError('Duplicate record; explicit overwrite required for existing names')
            names.add(name)
        for entry in bundle['records']:
            _upsert(kind, entry['record'], entry['provenance'], payload.get('overwrite', False))
        return {'imported': len(names), 'kind': kind}
    raise ValueError('Unknown user-library action')


def library_catalog():
    examples = []
    for kind in KINDS:
        template = library_dispatch('library.template', {'kind': kind})
        examples.append({'id': 'library-save-' + kind, 'title': '保存合成示例 · ' + kind,
                         'request': {'action': 'library.upsert', 'kind': kind, **{k: template[k] for k in ('record', 'provenance')}, 'overwrite': True}})
        examples.append({'id': 'library-evaluate-' + kind, 'title': '用示例参数计算 · ' + kind,
                         'request': {'action': 'library.evaluate', 'kind': kind, **{k: template[k] for k in ('record', 'provenance')}}})
    examples.append({'id': 'library-list', 'title': '本地用户库列表', 'request': {'action': 'library.list', 'kind': 'llc_primary'}})
    return [{'id': 'user-library', 'title': '本地器件与磁材库', 'description': '独立用户库：增改查删/导入导出、来源记录、LLC/TTPL/磁件真实选用；公开资料不改写。示例为合成演示值。',
             'actions': ['library.template', 'library.list', 'library.get', 'library.upsert', 'library.delete', 'library.import', 'library.export', 'library.evaluate'], 'examples': examples}]
