"""One release only: verify existing Windows CI bytes and publish its draft.

No application rebuild or branch mutation. The application tag remains bound to
its tested source; this release-preparation commit only assembles notices.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

import verify_bundle
import verify_fork_windows as verifier

REPO = '2331701435/power-design-toolkit'
SOURCE = '4df6e2f9f212776458086b742c91851d2b9c5739'
TREE = '84753089fe7670f0ef4fa137c7969c782000dd5c'
TAG = 'desktop-v9.9.0-topology-alpha.1'
RELEASE = 467194376
DRAFT_PLACEHOLDER_TAG = 'untagged-d86901c6df3a73df6fdc'
RUN = 47027673000
ARTIFACT = 15683188120
ARTIFACT_SHA = 'd95fe4be101c38b17d0712cf88b4583935fcf2ffde5cb88324bea8f4ac58d807'
EVIDENCE = 15683522570
EVIDENCE_SHA = '78ecbe9bae13d8c94e0bf26171375bd2195fcad0bc10e8cb2dc297db46b90122'
HASHES = {
    'archive-proof-Windows.json': 'b2669499073f8f8822699f5ce241959f9a30e55005c5adad6906ea45271c5bcb',
    'bundle-proof-Windows.json': '638e34655da15b6a85195d8a7abd793e1e0c85cd601b8b4bb92891d0b0ef5a45',
    'FORK_RELEASE.json': '60c713b8f9f9f24468790c4fc0f1ec9f18c20834f61cae44e3c0ee96213c18b1',
    verifier.ARCHIVE_NAME: '3996ccb6a0d4e21bb36d40393c3e5faa72095e5afaac5b54f73f71f48afc3865',
}
ASSETS = set(HASHES) | {'SHA256SUMS.txt'}
# Exact notice-only output independently reviewed before the publication run.
PUBLICATION_HASHES = {'FORK_RELEASE.json': '60c713b8f9f9f24468790c4fc0f1ec9f18c20834f61cae44e3c0ee96213c18b1', 'PowerDesignToolkit-Fork-Windows-x64-topology-alpha.1.zip': '74e4859c7394ad049c67278a0a0cbff2d0519c47eff304abc7099c6bae6a9f62', 'SHA256SUMS.txt': '7a0ec9ac725c594f86a37afa1198313b899ab23905402f0719852de101b3ad75', 'archive-proof-Windows.json': '8669c513cce789fa96e0eaf977308feacc686f53ba640ca5e7e1e421bf380502', 'bundle-proof-Windows.json': '638e34655da15b6a85195d8a7abd793e1e0c85cd601b8b4bb92891d0b0ef5a45'}
ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def api(method, path, data=None, upload=None):
    base = 'https://uploads.github.com/' if upload is not None else 'https://api.github.com/'
    body = Path(upload).read_bytes() if upload is not None else (json.dumps(data).encode() if data is not None else None)
    headers = {'Authorization': 'Bearer ' + os.environ['GH_TOKEN'], 'Accept': 'application/vnd.github+json',
               'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'PDT-fork-release',
               'Content-Type': 'application/octet-stream' if upload is not None else 'application/json'}
    with urllib.request.urlopen(urllib.request.Request(base + path, data=body, headers=headers, method=method), timeout=180) as response:
        raw = response.read()
    return json.loads(raw) if raw else None


def download_artifact(identifier, digest, destination):
    metadata = api('GET', f'repos/{REPO}/actions/artifacts/{identifier}')
    if metadata['expired'] or metadata['digest'] != 'sha256:' + digest:
        raise RuntimeError('Artifact is expired or its GitHub digest differs')
    if metadata['workflow_run']['id'] != RUN or metadata['workflow_run']['head_sha'] != SOURCE:
        raise RuntimeError('Artifact belongs to another source/run')
    with destination.open('wb') as stream:
        subprocess.run(['gh', 'api', f'repos/{REPO}/actions/artifacts/{identifier}/zip'], stdout=stream, check=True, timeout=180)
    if sha(destination) != digest or destination.stat().st_size != metadata['size_in_bytes']:
        raise RuntimeError('Downloaded artifact bytes differ')
    with zipfile.ZipFile(destination) as archive:
        if len(archive.namelist()) != len(set(archive.namelist())) or archive.testzip() is not None:
            raise RuntimeError('Artifact CRC/names failed')


def check_assets(directory, original=False):
    if {p.name for p in directory.iterdir()} != ASSETS:
        raise RuntimeError('Publication must contain exactly the five planned files')
    checks = {}
    for line in (directory / 'SHA256SUMS.txt').read_text().splitlines():
        digest, name = line.split('  ', 1)
        if name in checks:
            raise RuntimeError('Duplicate checksum entry')
        checks[name] = digest
    if set(checks) != set(HASHES) or any(sha(directory / name) != digest for name, digest in checks.items()):
        raise RuntimeError('Asset checksum mismatch')
    if original and checks != HASHES:
        raise RuntimeError('Original asset hashes differ from verified CI')
    for name in ('FORK_RELEASE.json', 'bundle-proof-Windows.json'):
        if sha(directory / name) != HASHES[name]:
            raise RuntimeError('Identity/frozen evidence must be byte-identical to Windows CI')
    identity = json.loads((directory / 'FORK_RELEASE.json').read_text())
    proof = json.loads((directory / 'bundle-proof-Windows.json').read_text())
    for key, value in {'source_commit': SOURCE, 'source_tree': TREE, 'release_tag': TAG, 'repository': REPO}.items():
        if identity[key] != value:
            raise RuntimeError('Application source identity mismatch')
    verifier.validate_topology_proof(proof, identity, qt_platform='offscreen')
    verifier.validate_topology_proof({'fork_release': identity, 'fork_topology_expansion': proof['native_fork_topology_expansion']}, identity, qt_platform='windows')
    # The successful Windows checkout used CRLF; publication runs on Linux.
    # Compare actual ZIP resource bytes with source after newline normalization,
    # then pass those exact Windows-byte hashes to the existing proof verifier.
    magnetic_hashes = {}
    with zipfile.ZipFile(directory / verifier.ARCHIVE_NAME) as archive:
        for name in ('csc_magnetic_catalog.json', 'magnetic_supplemental_records.json'):
            raw = archive.read('PowerDesignToolkit-Fork/_internal/engineering_data/' + name)
            source = (ROOT / 'engineering_data' / name).read_bytes()
            if raw.replace(b'\r\n', b'\n') != source.replace(b'\r\n', b'\n'):
                raise RuntimeError('Packaged magnetic source differs: ' + name)
            magnetic_hashes[name] = hashlib.sha256(raw).hexdigest()
    verify_bundle.validate_report(proof, expected_version='9.9.0', expected_platform='win32',
        expected_taxonomy_sha256=proof['brand_taxonomy_sha256'], expected_magnetic_sha256=magnetic_hashes)
    verified = verifier.validate_archive(directory / verifier.ARCHIVE_NAME, identity, proof)
    receipt = json.loads((directory / 'archive-proof-Windows.json').read_text())
    if any(receipt.get(k) != v for k, v in verified.items()):
        raise RuntimeError('Archive proof does not describe its exact bytes')
    return {p.name: {'size': p.stat().st_size, 'digest': 'sha256:' + sha(p)} for p in sorted(directory.iterdir())}


def check_xml(path):
    suites = list(ET.parse(path).getroot().iter('testsuite'))
    totals = {key: sum(int(s.attrib[key]) for s in suites) for key in ('tests', 'failures', 'errors', 'skipped')}
    if totals != {'tests': 854, 'failures': 0, 'errors': 0, 'skipped': 1}:
        raise RuntimeError('Windows qualification totals differ')
    skipped = list(ET.parse(path).getroot().iter('skipped'))
    if len(skipped) != 1 or 'Opt-in finite-Coss joint sizing' not in skipped[0].get('message', ''):
        raise RuntimeError('Windows skipped test differs')


def compare_assets(release, expected):
    assets = {a['name']: a for a in release['assets']}
    if set(assets) - set(expected):
        raise RuntimeError('Draft contains unexpected assets; refusing mutation')
    for name, asset in assets.items():
        if asset.get('state') != 'uploaded' or any(asset.get(k) != value for k, value in expected[name].items()):
            raise RuntimeError('Existing release asset differs; refusing overwrite: ' + name)
    return assets


def resolve_tag():
    try:
        obj = api('GET', f'repos/{REPO}/git/ref/tags/{TAG}')['object']
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise
    if obj['type'] == 'tag':
        obj = api('GET', f'repos/{REPO}/git/tags/{obj["sha"]}')['object']
    if obj['type'] != 'commit':
        raise RuntimeError('Release tag must resolve to a commit')
    return obj['sha']


def main():
    if (os.environ.get('GITHUB_ACTIONS') != 'true' or os.environ.get('GITHUB_REPOSITORY') != REPO
            or os.environ.get('GITHUB_REF') != 'refs/heads/release/windows-alpha1'):
        raise RuntimeError('This one-release publisher only runs in the authorized fork release branch')
    run = api('GET', f'repos/{REPO}/actions/runs/{RUN}')
    if run['status'] != 'completed' or run['conclusion'] != 'success' or run['head_sha'] != SOURCE:
        raise RuntimeError('Exact Windows CI run must have succeeded')
    if api('GET', f'repos/{REPO}/git/commits/{SOURCE}')['tree']['sha'] != TREE:
        raise RuntimeError('Tested source tree differs')
    build = ROOT / 'build'
    original, evidence, output = [build / name for name in ('windows-original', 'evidence', 'windows-publication')]
    original.mkdir(parents=True, exist_ok=False)
    evidence.mkdir()
    print('Downloading exact successful Windows CI artifacts', flush=True)
    download_artifact(ARTIFACT, ARTIFACT_SHA, build / 'windows-original.zip')
    download_artifact(EVIDENCE, EVIDENCE_SHA, build / 'windows-evidence.zip')
    with zipfile.ZipFile(build / 'windows-original.zip') as archive:
        if set(archive.namelist()) != ASSETS:
            raise RuntimeError('Unexpected original artifact members')
        for name in sorted(ASSETS):
            (original / name).write_bytes(archive.read(name))
    with zipfile.ZipFile(build / 'windows-evidence.zip') as archive:
        for name in ('dependencies.txt', 'windows-regression.xml'):
            (evidence / name).write_bytes(archive.read(name))
    check_xml(evidence / 'windows-regression.xml')
    check_assets(original, original=True)
    print('Adding upstream wheel notices without changing executable/runtime members', flush=True)
    subprocess.run([sys.executable, str(ROOT / 'packaging/add_windows_notices.py'), '--input', str(original),
                    '--dependencies', str(evidence / 'dependencies.txt'), '--output', str(output)], check=True, timeout=600)
    expected = check_assets(output)
    if {name: item['digest'].split(':')[1] for name, item in expected.items()} != PUBLICATION_HASHES:
        raise RuntimeError('Notice-only result differs from the independently reviewed bytes')
    release = api('GET', f'repos/{REPO}/releases/{RELEASE}')
    if release['tag_name'] not in (TAG, DRAFT_PLACEHOLDER_TAG) or release.get('prerelease') is not True:
        raise RuntimeError('Existing draft identity differs')
    assets = compare_assets(release, expected)
    tag_source = resolve_tag()
    if tag_source not in (None, SOURCE):
        raise RuntimeError('Tag points to other code; refusing to move it')
    body = (ROOT / 'docs/releases/windows-alpha1.md').read_text()
    body = body.replace('{{ZIP_SHA256}}', expected[verifier.ARCHIVE_NAME]['digest'].split(':')[1])
    body = body.replace('{{PUBLISH_COMMIT}}', os.environ['GITHUB_SHA'])
    if '{{' in body:
        raise RuntimeError('Unresolved release-note placeholder')
    if not release['draft']:
        if tag_source != SOURCE or set(assets) != ASSETS:
            raise RuntimeError('Published release is incomplete or differs')
        if release['tag_name'] == DRAFT_PLACEHOLDER_TAG:
            # GitHub's pre-existing web draft has an internal placeholder tag.
            # Attach this verified release to the already-pinned real tag;
            # never move or delete either Git ref or replace any uploaded bytes.
            api('PATCH', f'repos/{REPO}/releases/{RELEASE}', {'tag_name': TAG,
                'target_commitish': SOURCE, 'body': body, 'prerelease': True, 'make_latest': 'false'})
        print('Release already published with the exact verified assets')
    else:
        api('PATCH', f'repos/{REPO}/releases/{RELEASE}', {'tag_name': TAG, 'target_commitish': SOURCE, 'name': '电源设计工具箱 Windows 拓扑扩展 9.9.0-alpha.1（独立预发布）', 'body': body, 'prerelease': True})
        for name in sorted(ASSETS):
            if name not in assets:
                print('Uploading ' + name, flush=True)
                result = api('POST', f'repos/{REPO}/releases/{RELEASE}/assets?name=' + urllib.parse.quote(name), upload=output / name)
                if any(result.get(k) != value for k, value in expected[name].items()):
                    raise RuntimeError('Uploaded asset bytes differ: ' + name)
        release = api('GET', f'repos/{REPO}/releases/{RELEASE}')
        if set(compare_assets(release, expected)) != ASSETS:
            raise RuntimeError('Draft assets incomplete')
        if tag_source is None:
            api('POST', f'repos/{REPO}/git/refs', {'ref': 'refs/tags/' + TAG, 'sha': SOURCE})
        if resolve_tag() != SOURCE:
            raise RuntimeError('Tag verification failed')
        api('PATCH', f'repos/{REPO}/releases/{RELEASE}', {'tag_name': TAG, 'target_commitish': SOURCE, 'draft': False, 'prerelease': True, 'make_latest': 'false'})
    release = api('GET', f'repos/{REPO}/releases/{RELEASE}')
    if release['tag_name'] != TAG or release['draft'] or not release['prerelease'] or resolve_tag() != SOURCE or set(compare_assets(release, expected)) != ASSETS:
        raise RuntimeError('Post-publication verification failed')
    if api('GET', f'repos/{REPO}/releases/tags/{TAG}')['id'] != RELEASE:
        raise RuntimeError('Release-by-tag lookup does not resolve to this release')
    receipt = {'release_url': release['html_url'], 'release_id': RELEASE, 'source_commit': SOURCE,
               'source_tree': TREE, 'publication_commit': os.environ['GITHUB_SHA'], 'windows_ci_run': RUN,
               'assets': expected, 'draft': False, 'prerelease': True, 'user_pc_gui_result_confirmed': False}
    (build / 'windows-publication-receipt.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n')
    print('Published and verified: ' + release['html_url'], flush=True)


if __name__ == '__main__':
    main()
