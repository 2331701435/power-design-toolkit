import json
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mobile_transport import annotate_numbers, restore_numbers, project_request_from_text, KEY
from power_stage_design.models import DesignInputs
from power_stage_design.project import read_project

REPO = Path(__file__).resolve().parents[3]


def javascript_roundtrip(value):
    result = subprocess.run(['node', '-e', 'let s="";process.stdin.on("data",x=>s+=x);process.stdin.on("end",()=>process.stdout.write(JSON.stringify(JSON.parse(s))));'], input=json.dumps(value), capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


@pytest.mark.parametrize('name', ['buck-loop', 'half-bridge-dcm-suggestion', 'push-pull-joint-ccm-suggestion', 'psfb-magnetizing-suggestion', 'synchronous-buck-synthetic'])
def test_desktop_identity_survives_real_javascript_and_core_validation(name, tmp_path):
    path=REPO/'examples/power_stage_design'/f'{name}.json'
    inputs, original=read_project(path)
    prepared=project_request_from_text(path.read_text())
    transported=javascript_roundtrip(prepared)
    restored=restore_numbers(transported)['project']
    assert DesignInputs(**restored['inputs']).design_id==inputs.design_id
    target=tmp_path/'restored.json';target.write_text(json.dumps(restored))
    after, record=read_project(target)
    assert after.design_id==inputs.design_id
    assert record.get('parameter_suggestion')==original.get('parameter_suggestion')


def test_actual_edit_still_rejected_as_stale_suggestion(tmp_path):
    request=javascript_roundtrip(project_request_from_text((REPO/'examples/power_stage_design/half-bridge-dcm-suggestion.json').read_text()))
    request['project']['inputs']['vin_v']=97
    doc=restore_numbers(request)['project']
    target=tmp_path/'changed.json';target.write_text(json.dumps(doc))
    with pytest.raises(ValueError,match='different algorithm or design'):
        read_project(target)


def test_unknown_optional_values_are_never_changed_to_zero():
    data=javascript_roundtrip(annotate_numbers({'a':1.0,'b':None,'c':2,'nested':[0.0,-0.0]}))
    data['a']=None
    result=restore_numbers(data)
    assert result['a'] is None and result['b'] is None
    assert type(result['c']) is int
    assert json.dumps(result['nested'])=='[0.0, -0.0]'
    assert KEY not in result


def test_removed_optional_record_and_new_fraction_are_preserved():
    data=javascript_roundtrip(annotate_numbers({'switching':{'reference':12.0},'integer':2,'float':3.0}))
    data['switching']=None;data['float']=3.5;data['integer']=2.5
    result=restore_numbers(data)
    assert result=={'switching':None,'integer':2.5,'float':3.5}


@pytest.mark.parametrize('text', ['{"topology":"T01","vin_v":12,"vin_v":24}', '{"action":"test","inputs":{"a":NaN}}'])
def test_raw_import_retains_strict_json_rejection(text):
    with pytest.raises(ValueError):
        project_request_from_text(text)


@pytest.mark.parametrize('version', [None, 0, 2, -1, True, False, '1', 1.0])
def test_mobile_envelope_version_rejected_before_ambiguous_fallback(version, tmp_path, monkeypatch):
    import mobile_bridge as bridge
    monkeypatch.setenv('MOBILE_FS_ROOT', str(tmp_path / 'mobilefs'))
    document = {
        'schema': 'power-design-toolkit/mobile-project', 'schema_version': version,
        'request': {'action': 'catalog'}, 'action': 'catalog',
        'inputs': {'topology': 'T01'}, 'topology': 'T01',
    }
    result = bridge.dispatch({'action': 'project.prepare', 'text': json.dumps(document)})
    assert not result['ok'], result
    assert result['error']['type'] == 'ValueError'
    assert 'Unsupported mobile project version' in result['error']['message']


def test_mobile_envelope_requires_explicit_version():
    with pytest.raises(ValueError, match='Unsupported mobile project version'):
        project_request_from_text(json.dumps({
            'schema': 'power-design-toolkit/mobile-project',
            'request': {'action': 'catalog'}, 'action': 'catalog',
        }))


@pytest.mark.parametrize('schema', ['power-design-toolkit/mobile-project-v2', '', None, 1, {}, []])
def test_unknown_explicit_schema_cannot_fall_back_to_a_bare_request(schema):
    with pytest.raises(ValueError, match='Unknown project schema'):
        project_request_from_text(json.dumps({
            'schema': schema, 'schema_version': 1, 'action': 'catalog',
            'inputs': {'topology': 'T01'}, 'topology': 'T01',
        }))


@pytest.mark.parametrize('stored_request', [None, [], {}, {'action': None}, {'action': 1}, {'action': ''}, {'action': '  '}])
def test_mobile_envelope_requires_an_actionable_request(stored_request):
    with pytest.raises(ValueError, match='Mobile project request'):
        project_request_from_text(json.dumps({
            'schema': 'power-design-toolkit/mobile-project', 'schema_version': 1,
            'request': stored_request,
        }))


def test_v1_mobile_project_reimport_preserves_numeric_transport_and_t01_identity(tmp_path, monkeypatch):
    import mobile_bridge as bridge
    monkeypatch.setenv('MOBILE_FS_ROOT', str(tmp_path / 'mobilefs'))
    path = REPO / 'examples/power_stage_design/buck-loop.json'
    inputs, _ = read_project(path)
    prepared = javascript_roundtrip(project_request_from_text(path.read_text()))
    # A real JavaScript export stores the numeric annotations on the request.
    assert KEY in prepared['project']
    envelope = javascript_roundtrip({
        'schema': 'power-design-toolkit/mobile-project', 'schema_version': 1,
        'id': 'existing-v1', 'name': '旧 Buck 项目', 'module': 'powerstage',
        'saved_at': '2026-12-03T04:00:00.000Z', 'request': prepared,
    })
    response = bridge.dispatch({'action': 'project.prepare', 'text': json.dumps(envelope)})
    assert response['ok'], response
    restored = restore_numbers(javascript_roundtrip(response['result']))
    assert type(restored['project']['inputs']['fsw_hz']) is float
    assert DesignInputs(**restored['project']['inputs']).design_id == inputs.design_id == '3999e680cbe7f7dc5c19'
    calculated = bridge.dispatch(javascript_roundtrip(response['result']))
    assert calculated['ok'], calculated
    assert calculated['result']['summary']['design_id'] == inputs.design_id
    assert calculated['result']['summary']['duty'] == pytest.approx(5 / 12)


@pytest.mark.parametrize('document, expected', [
    ({'action': 'catalog'}, {'action': 'catalog'}),
    ({'topology': 'T01', 'vin_v': 12}, {'action': 'powerstage.calculate', 'inputs': {'topology': 'T01', 'vin_v': 12}}),
    ({'inputs': {'topology': 'T01'}}, {'action': 'powerstage.calculate', 'project': {'inputs': {'topology': 'T01'}}}),
])
def test_legacy_schema_less_import_formats_keep_their_routing(document, expected):
    assert project_request_from_text(json.dumps(document)) == expected
