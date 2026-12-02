"""Bridge-level numerical, project, export and path-boundary regressions."""
from copy import deepcopy
import base64
import importlib.util
import json
from pathlib import Path
import sys

import pytest

HERE = Path(__file__).resolve().parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import mobile_bridge as bridge


@pytest.fixture(autouse=True)
def isolated_mobile_files(tmp_path, monkeypatch):
    monkeypatch.setenv('MOBILE_FS_ROOT', str(tmp_path / 'mobilefs'))


def request_example(id):
    return deepcopy(next(e['request'] for m in bridge.catalog()['modules'] for e in m['examples'] if e['id'] == id))


def call(request):
    result = json.loads(bridge.dispatch_json(json.dumps(request)))
    assert result['ok'], result
    return result


def test_t22_independent_reference_and_unknown_total():
    result = call(request_example('psd-synchronous-buck-synthetic'))['result']
    summary, losses = result['summary'], result['losses']
    assert summary['duty'] == pytest.approx(5 / 12, abs=1e-14)
    assert summary['stress']['Q1']['current_rms_a'] == pytest.approx(1.9399411491289738)
    assert summary['stress']['Q2']['current_rms_a'] == pytest.approx(2.295368978174803, abs=1e-6)
    assert losses['known_conduction_loss_w'] == pytest.approx(.1573089354751046)
    assert losses['total_loss_w'] is None
    assert losses['unknown_terms']
    assert result['plots'] and result['schematic_svg'].startswith('<svg')


def test_t22_missing_device_records_are_unknown_not_zero():
    req = request_example('psd-synchronous-buck-synthetic')
    req['project']['synchronous_buck_devices'] = None
    result = call(req)['result']['losses']
    assert result['known_conduction_loss_w'] is None
    assert result['total_loss_w'] is None
    assert result['status'] == 'UNKNOWN'


@pytest.mark.parametrize('change', [{'iout_a': .01}, {'dead_time_s': 1e-7}, {'diode_drop_v': .5}])
def test_synchronous_buck_retains_model_domain_rejection(change):
    req = request_example('psd-synchronous-buck-synthetic')
    req['project']['inputs'].update(change)
    result = bridge.dispatch(req)
    assert not result['ok']
    assert result['error']['type'] in {'ModelDomainError', 'ValueError'}


@pytest.mark.parametrize('id', ['psd-buck-loop', 'psd-synchronous-buck-synthetic', 'psd-four-switch-boost', 'psd-active-clamp-flyback'])
def test_save_reopen_recomputes_identity_and_reports(id):
    req = request_example(id)
    first = call(req)['result']
    project = first['project']
    call({'action': 'powerstage.save', 'project': project, 'path': 'projects/test.json'})
    reopened = call({'action': 'powerstage.load', 'path': 'projects/test.json'})['result']
    assert reopened['summary']['design_id'] == first['summary']['design_id']
    assert reopened['summary']['stress'] == first['summary']['stress']
    report = call({'action': 'powerstage.report', 'project': project, 'path': 'exports/test.html'})
    assert any(f['path'] == 'exports/test.html' for f in report['files'])
    text = call({'action': 'files.read', 'path': 'exports/test.html'})['result']['text']
    assert first['summary']['design_id'] in text
    assert first['summary']['topology_id'] in text


def test_desktop_psd_cli_report_entry():
    req = request_example('psd-buck-loop')
    call({'action': 'files.write', 'path': 'inputs/buck.json', 'text': json.dumps(req['project'])})
    result = call({'action': 'cli', 'command': 'power-stage-design', 'args': ['inputs/buck.json', '--report', 'exports/cli-buck.html']})
    assert any(f['path'] == 'exports/cli-buck.html' for f in result['files'])


def test_cli_returns_real_coefficients_and_no_native_verification():
    result = call({'action': 'cli', 'command': 'power-control-tools', 'args': ['s2z', '--kind', 'pi', '--kp', '1', '--ti', '.01', '--fs', '40000', '--export-dir', 'exports/pi']})['result']
    assert result['exit_code'] == 0
    assert result['data']['b'] == pytest.approx([1.00125, -.99875])
    assert result['data']['a'] == pytest.approx([1, -1])
    assert 'not found' in result['data']['c99']['verification'].lower()
    header = call({'action': 'files.read', 'path': 'exports/pi/power_ctrl.h'})['result']['text']
    assert 'POWER_CTRL_S1_B0' in header
    assert result['native_verification'].startswith('NOT_RUN')


@pytest.mark.parametrize('payload', [
    {'action': 'files.read', 'path': '/etc/passwd'},
    {'action': 'files.write', 'path': '../escape.txt', 'text': 'x'},
    {'action': 'cli', 'command': 'llc-design', 'args': ['write-template', '--path', '../escape.json']},
    {'action': 'cli', 'command': 'pfc-design', 'args': ['run', '--save-plot', '../escape']},
    {'action': 'cli', 'command': 'pfc-design', 'args': ['optimize', '--csv', '../outside.csv']},
    {'action': 'cli', 'command': 'pfc-design', 'args': ['map', '--csv', '../outside.csv']},
    {'action': 'cli', 'command': 'python', 'args': ['-c', 'print(1)']},
    {'action': 'cli', 'command': 'llc-design', 'args': ['gui']},
])
def test_file_and_command_boundaries(payload):
    result = bridge.dispatch(payload)
    assert not result['ok']


def test_binary_export_roundtrip():
    data = b'%PDF-1.7\n\x00\xff\x80'
    call({'action': 'files.write', 'path': 'exports/sample.pdf', 'base64': base64.b64encode(data).decode()})
    result = call({'action': 'files.read', 'path': 'exports/sample.pdf', 'encoding': 'base64'})['result']
    assert result['mime'] == 'application/pdf'
    assert base64.b64decode(result['base64']) == data


def test_reject_nan_request_preserve_unknown_result():
    result = bridge.dispatch({'action': 'ttpl.analyze', 'spec': {'output_power_w': float('nan')}})
    assert not result['ok']
    notices = []
    value = bridge.json_safe({'missing': None, 'limit': float('inf'), 'complex': 1+2j}, notices)
    assert value == {'missing': None, 'limit': None, 'complex': {'real': 1, 'imag': 2}}
    assert notices
    json.dumps(value, allow_nan=False)


def test_catalog_only_stdlib_imports(monkeypatch):
    # Fresh bridge module/catalog; helper catalogs must remain static too.
    import builtins
    original = builtins.__import__
    def guarded(name, *args, **kwargs):
        if name.split('.')[0] in {'numpy', 'scipy', 'matplotlib', 'PySide6', 'fastapi'}:
            raise AssertionError('Catalog imported numerical/GUI module: ' + name)
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, '__import__', guarded)
    catalog = bridge.catalog()
    assert len(catalog['modules']) >= 15
    assert all('request' in e for m in catalog['modules'] for e in m['examples'])
    assert any(c['id'] == 'native-ngspice' and c['status'] == 'unsupported' for c in catalog['capabilities'])


@pytest.mark.parametrize('kind', ['llc', 'ttpl'])
def test_dynamic_guided_candidate_apply_and_next_request_survive_javascript(kind):
    import shutil
    import subprocess
    node = shutil.which('node')
    if node is None:
        pytest.skip('Node is required for the real JavaScript transport regression')
    def wire(value):
        script = 'let s="";process.stdin.on("data",d=>s+=d);process.stdin.on("end",()=>process.stdout.write(JSON.stringify(JSON.parse(s))))'
        return subprocess.run([node, '-e', script], input=json.dumps(value), text=True,
                              capture_output=True, check=True).stdout
    request = request_example('engineering.guided.candidate.' + kind)
    candidate = bridge.dispatch(wire(request))
    assert candidate['ok'], candidate
    token = candidate['result']['candidate']
    applied = bridge.dispatch(wire({**request, 'action': 'engineering.guided.apply',
                                    'candidate': token, 'accept_conditional': True}))
    assert applied['ok'], applied
    assert applied['result']['applied'] is True
    replay = bridge.dispatch(wire(applied['result']['next_request']))
    assert replay['ok'], replay
    assert replay['result']['source_identity'] == applied['result']['applied_source_identity']
    assert replay['result']['applied'] is False  # analysis does not perform a new Apply
    assert all('_mobile_numeric_types' not in plot for plot in applied['result'].get('plots', []))
    tampered = deepcopy(token)
    tampered['target']['crossover_hz'] *= 1.1
    rejected = bridge.dispatch(wire({**request, 'action': 'engineering.guided.apply',
                                     'candidate': tampered, 'accept_conditional': True}))
    assert not rejected['ok']
