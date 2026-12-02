from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

import pytest

HERE = Path(__file__).resolve().parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import mobile_bridge as bridge
from mobile_library import KINDS


@pytest.fixture(autouse=True)
def mobile_files(tmp_path, monkeypatch):
    monkeypatch.setenv('MOBILE_FS_ROOT', str(tmp_path / 'mobilefs'))


def call(request):
    r = json.loads(bridge.dispatch_json(json.dumps(request)))
    assert r['ok'], r
    return r['result']


def template(kind):
    return call({'action': 'library.template', 'kind': kind})


def save(kind, item, overwrite=False):
    return call({'action': 'library.upsert', 'kind': kind, 'record': item['record'],
                 'provenance': item['provenance'], 'overwrite': overwrite})


@pytest.mark.parametrize('kind', KINDS)
def test_user_record_crud_export_import_and_real_binding(kind):
    item = template(kind)
    saved = save(kind, item)
    name = saved['name']
    selected = call({'action': 'library.evaluate', 'kind': kind, 'name': name})
    assert selected['selection']['origin'] == 'user'
    assert selected['selection']['record_identity'] == saved['record_identity']
    assert selected['selection']['provenance']['data_kind'] == 'synthetic'
    export = call({'action': 'library.export', 'kind': kind, 'path': 'exports/library.json'})
    assert export['count'] == 1
    call({'action': 'library.delete', 'kind': kind, 'name': name})
    assert not bridge.dispatch({'action': 'library.get', 'kind': kind, 'name': name})['ok']
    call({'action': 'library.import', 'kind': kind, 'path': 'exports/library.json'})
    restored = call({'action': 'library.get', 'kind': kind, 'name': name})
    assert restored['record_identity'] == saved['record_identity']
    assert restored['provenance'] == saved['provenance']


def test_llc_saved_device_is_selected_by_normal_analysis_and_change_affects_loss():
    item = template('llc_primary')
    saved = save('llc_primary', item)
    req = {'action': 'llc.analyze', 'spec': {'primary_device': saved['name']}}
    baseline = call(req)
    assert baseline['spec']['primary_device'] == saved['name']
    item['record']['rds_on_25_ohm'] *= 2
    item['record']['rds_on_hot_ohm'] *= 2
    save('llc_primary', item, overwrite=True)
    changed = call(req)
    assert changed['nominal_loss_breakdown']['primary_conduction_w'] == pytest.approx(2 * baseline['nominal_loss_breakdown']['primary_conduction_w'])


def test_material_and_core_record_bind_to_native_core_database():
    material = template('pfc_material')
    saved = save('pfc_material', material)
    core = template('pfc_core')
    core['record']['material'] = saved['name']
    saved_core = save('pfc_core', core)
    selected = call({'action': 'library.evaluate', 'kind': 'pfc_core', 'name': saved_core['name']})
    assert selected['selection']['record']['material'] == saved['name']
    from pfc_design.magnetics.core_database import CoreDatabase
    db = CoreDatabase(user_path=bridge.user_path('user-libraries/pfc-cores.json'))
    assert db.get_steinmetz(saved['name']).k == material['record']['k']


def test_no_builtin_shadow_or_reference_file_mutation():
    source = bridge.source_path() / 'llc_design/data/devices.json'
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    item = template('llc_primary')
    item['record']['part_number'] = 'REF_650V_SIC_45M'
    r = bridge.dispatch({'action': 'library.upsert', 'kind': 'llc_primary', **item})
    assert not r['ok']
    assert 'Built-in' in r['error']['message']
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before


def test_explicit_overwrite_and_source_conditions_required():
    item = template('pfc_mosfet')
    save('pfc_mosfet', item)
    assert not bridge.dispatch({'action': 'library.upsert', 'kind': 'pfc_mosfet', **item})['ok']
    item['provenance'] = {'data_kind': 'datasheet', 'source_note': '25 C reference'}
    r = bridge.dispatch({'action': 'library.upsert', 'kind': 'pfc_mosfet', **item, 'overwrite': True})
    assert not r['ok']
    assert 'URL' in r['error']['message']


def test_invalid_record_and_out_of_fit_domain_are_rejected():
    item = template('pfc_core')
    item['record']['od_mm'] = 1
    assert not bridge.dispatch({'action': 'library.upsert', 'kind': 'pfc_core', **item})['ok']
    item = template('pfc_material')
    assert not bridge.dispatch({'action': 'library.evaluate', 'kind': 'pfc_material', **item, 'frequency_hz': 1})['ok']


def test_library_export_rejects_path_escape():
    r = bridge.dispatch({'action': 'library.export', 'kind': 'llc_primary', 'path': '../public-data.json'})
    assert not r['ok']


def test_library_catalog_needs_no_numerical_import(monkeypatch):
    import builtins
    from mobile_library import library_catalog
    original = builtins.__import__
    def guarded(name, *args, **kwargs):
        if name.split('.')[0] in {'numpy', 'scipy', 'matplotlib', 'PySide6'}:
            raise AssertionError(name)
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, '__import__', guarded)
    assert len(library_catalog()[0]['examples']) == 11


def test_core_without_exact_material_fit_is_rejected():
    item = template('pfc_core')
    item['record']['material'] = 'unknown-material-no-fit'
    r = bridge.dispatch({'action': 'library.evaluate', 'kind': 'pfc_core', **item})
    assert not r['ok']
    assert 'exact saved or bundled material' in r['error']['message']


def test_overwrite_requires_json_boolean():
    item = template('llc_primary')
    r = bridge.dispatch({'action': 'library.upsert', 'kind': 'llc_primary', **item, 'overwrite': 'false'})
    assert not r['ok']
    assert 'JSON boolean' in r['error']['message']
