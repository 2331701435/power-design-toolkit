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
