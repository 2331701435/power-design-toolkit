"""Fail-closed fork release evidence and actual source GUI adapter checks."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKAGING = ROOT / "packaging"
# These are entry scripts rather than an installed `packaging` namespace;
# avoid shadowing the third-party packaging distribution itself.
sys.path.insert(0, str(PACKAGING))
import verify_fork_windows as gate


def identity():
    sources = gate.resource_sources(ROOT)
    return {"schema": 1, "repository": gate.REPOSITORY, "source_commit": "a"*40,
            "source_tree": "b"*40, "source_ref": gate.REF, "base_app_version": "9.9.0",
            "release_tag": "desktop-v9.9.0-topology-alpha.2", "target_platform": "win32",
            "target_architecture": "AMD64", "resource_sha256": {n:gate.sha256(p) for n,p in sources.items()}}


def check_identity(value):
    gate.validate_identity(value, commit="a"*40, tree="b"*40, version="9.9.0",
                           tag="desktop-v9.9.0-topology-alpha.2")


def test_identity_pins_source_tree_version_and_separate_fork_tag():
    value = identity()
    check_identity(value)
    for field, wrong in (("source_commit","c"*40), ("source_tree","c"*40),
                         ("base_app_version","9.9.1"), ("release_tag","v9.9.0"),
                         ("repository","yangshuai2022-star/power-design-toolkit"),
                         ("source_ref","refs/heads/main"), ("target_platform","linux")):
        with pytest.raises(RuntimeError, match="identity"):
            check_identity({**value, field:wrong})


@pytest.mark.parametrize("name,digest", [("../outside","a"*64), ("/absolute","a"*64),
                                       ("fork_docs\\file","a"*64), ("fork_docs/file","bad")])
def test_resource_manifest_rejects_escape_or_wrong_hash(name,digest):
    value=identity();value["resource_sha256"]={name:digest}
    with pytest.raises(RuntimeError, match="resource"):
        check_identity(value)


def archive_fixture(tmp_path, *, changed=None, extra=None):
    value=identity()
    executable=b"unit-test bytes, not a runnable or qualified Windows package"
    taxonomy=(ROOT/'engineering_data/brand_taxonomy.json').read_bytes()
    proof={"fork_package":{"source_commit":value["source_commit"], "source_tree":value["source_tree"],
             "executable_name":gate.EXE_NAME,"executable_sha256":hashlib.sha256(executable).hexdigest(),
             "executable_size_bytes":len(executable)}, "brand_taxonomy_sha256":hashlib.sha256(taxonomy).hexdigest()}
    prefix=gate.APP_DIRECTORY+'/'
    files={prefix+gate.EXE_NAME:executable,
           prefix+'FORK_RELEASE.json':json.dumps(value).encode(),
           prefix+'_internal/FORK_RELEASE.json':json.dumps(value).encode(),
           prefix+'_internal/engineering_data/brand_taxonomy.json':taxonomy,
           prefix+'LICENSE':b'license fixture',prefix+'README-WINDOWS-ZH.txt':b'readme fixture'}
    for name in ('LICENSE','COPYRIGHT.md','THIRD_PARTY_NOTICES.md'):
        files[prefix+name]=(ROOT/name).read_bytes()
    files.update({prefix+'_internal/'+name:path.read_bytes() for name,path in gate.resource_sources(ROOT).items()})
    if changed:
        files[prefix+changed]=b'changed bytes'
    if extra:
        files[extra]=b'extra'
    archive=tmp_path/'fixture.zip'
    with zipfile.ZipFile(archive,'w') as output:
        for name,data in files.items():output.writestr(name,data)
    return archive,value,proof


def test_archive_checks_crc_executable_resources_and_full_source_identity(tmp_path):
    archive,value,proof=archive_fixture(tmp_path)
    receipt=gate.validate_archive(archive,value,proof)
    assert receipt['crc_verified'] is True and receipt['resource_hashes_verified'] is True
    assert receipt['source_commit']=='a'*40
    assert receipt['sha256']==hashlib.sha256(archive.read_bytes()).hexdigest()


@pytest.mark.parametrize('changed,reason', [(gate.EXE_NAME,'executable'),
    ('_internal/fork_examples/power_stage_design/four-switch-boost.json','resource'),
    ('COPYRIGHT.md','notice'), ('_internal/engineering_data/brand_taxonomy.json','taxonomy')])
def test_archive_rejects_stale_exe_or_missing_source_resources(tmp_path,changed,reason):
    archive,value,proof=archive_fixture(tmp_path,changed=changed)
    with pytest.raises(RuntimeError,match=reason):gate.validate_archive(archive,value,proof)


@pytest.mark.parametrize('extra',['../escape','/absolute','OtherApplication/unexpected'])
def test_archive_rejects_wrong_root_and_traversal(tmp_path,extra):
    archive,value,proof=archive_fixture(tmp_path,extra=extra)
    with pytest.raises(RuntimeError,match='escapes'):gate.validate_archive(archive,value,proof)


def test_frozen_proof_cannot_be_substituted_by_source_or_wrong_platform():
    value=identity()
    for false_proof in ({},{'fork_topology_expansion':{'success':True,'frozen':False}},
                        {'fork_topology_expansion':{'success':True,'frozen':True,'platform':'linux'}}):
        with pytest.raises(RuntimeError,match='frozen topology proof'):
            gate.validate_topology_proof(false_proof,value,qt_platform='windows')


def test_workflow_is_fork_branch_only_read_permission_and_never_publishes():
    workflow=(ROOT/'.github/workflows/fork-windows-preview.yml').read_text(encoding='utf-8')
    assert 'branches: [feat/topology-expansion]' in workflow
    assert "github.repository == '2331701435/power-design-toolkit'" in workflow
    assert 'contents: read' in workflow and 'contents: write' not in workflow
    assert 'pull_request:' not in workflow and 'tags:' not in workflow
    assert 'gh release' not in workflow and 'git push' not in workflow
    assert 'continue-on-error' not in workflow
    assert 'verify_fork_windows.py verify ' in workflow
    assert workflow.index('verify_fork_windows.py verify ') < workflow.index('verify_fork_windows.py package ')
    assert workflow.index('verify_fork_windows.py package ') < workflow.index('name: Upload only')
    for package_test in ('test_four_switch_buck_boost.py','test_active_clamp_flyback.py',
                         'test_topology_expansion_desktop.py','test_verified_c99_delivery.py',
                         'test_packaging_contract.py','test_release_verification.py'):
        assert package_test in workflow


def test_real_source_adapter_exercises_all_public_projects_without_claiming_frozen(tmp_path,monkeypatch):
    os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
    pytest.importorskip('PySide6.QtWidgets')
    import fork_windows_launcher as entry
    resources=tmp_path/'resources';resources.mkdir()
    value=identity()
    for name,source in gate.resource_sources(ROOT).items():
        target=resources/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
    monkeypatch.setattr(entry,'resource_root',lambda:resources)
    proof=entry._exercise_topologies(tmp_path,value)
    assert proof['success'] is True and proof['frozen'] is False
    assert set(proof['cases'])==set(gate.EXAMPLES)-{'buck-loop.json'}
    assert proof['legacy_device_isolation'] is True
    # A source adapter pass is useful preflight, never Windows artifact evidence.
    with pytest.raises(RuntimeError,match='frozen topology proof'):
        gate.validate_topology_proof({'fork_release':value,'fork_topology_expansion':proof},value,qt_platform='windows')


def test_archive_rejects_matching_bytes_with_proof_from_a_different_source(tmp_path):
    archive,value,proof=archive_fixture(tmp_path)
    proof['fork_package']['source_commit']='c'*40
    with pytest.raises(RuntimeError,match='exact source'):
        gate.validate_archive(archive,value,proof)


def test_prepare_and_clean_source_gate_use_actual_git_objects(tmp_path,monkeypatch):
    import subprocess
    root=tmp_path/'source';root.mkdir()
    for name,source in gate.resource_sources(ROOT).items():
        relative=source.relative_to(ROOT)
        target=root/relative;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
    (root/'pyproject.toml').write_text('[project]\nversion="9.9.0"\n',encoding='utf-8')
    subprocess.run(['git','init','-q'],cwd=root,check=True)
    subprocess.run(['git','add','.'],cwd=root,check=True)
    subprocess.run(['git','-c','user.name=Fixture','-c','user.email=fixture@example.invalid',
                    '-c','commit.gpgsign=false','commit','-qm','fixture'],cwd=root,check=True)
    commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip()
    for name,value in {'GITHUB_REPOSITORY':gate.REPOSITORY,'GITHUB_REF':gate.REF,'GITHUB_SHA':commit}.items():
        monkeypatch.setenv(name,value)
    prepared=gate.prepare(root,tmp_path/'resources','desktop-v9.9.0-topology-alpha.2')
    assert prepared['source_commit']==commit
    assert gate.check_source(root,prepared)['source_clean'] is True
    target=root/'examples/power_stage_design/four-switch-boost.json'
    target.write_text('{}',encoding='utf-8')
    with pytest.raises(RuntimeError,match='changed source'):
        gate.check_source(root,prepared)
    with pytest.raises(RuntimeError,match='uncommitted'):
        gate.prepare(root,tmp_path/'resources2','desktop-v9.9.0-topology-alpha.2')
