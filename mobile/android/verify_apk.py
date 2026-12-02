"""Verify APK signature, no-network manifest, and every bundled runtime hash."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import zipfile


def verify(apk: Path, sdk: Path, build_tools: str, web_dir: Path | None = None) -> dict:
    native=sdk/'build-tools'/build_tools
    def command(name,*args):
        extension='.bat' if os.name=='nt' and name=='apksigner' else '.exe' if os.name=='nt' else ''
        return subprocess.run([str(native/(name+extension)),*args,str(apk)],capture_output=True,text=True,check=True).stdout
    permissions=command('aapt','dump','permissions')
    if 'android.permission.INTERNET' in permissions:
        raise AssertionError('APK unexpectedly declares INTERNET permission')
    badging=command('aapt','dump','badging')
    if "sdkVersion:'26'" not in badging or "targetSdkVersion:'37'" not in badging:
        raise AssertionError('Unexpected Android SDK support range')
    signature=command('apksigner','verify','--verbose','--print-certs')
    prefix='assets/public/'
    with zipfile.ZipFile(apk) as archive:
        manifest=json.loads(archive.read(prefix+'runtime-manifest.json'))
        for item in manifest['files']:
            content=archive.read(prefix+item['path'])
            if len(content)!=item['bytes'] or hashlib.sha256(content).hexdigest()!=item['sha256']:
                raise AssertionError('Bundled asset differs from manifest: '+item['path'])
        source_hash=hashlib.sha256(archive.read(prefix+'python-source.zip')).hexdigest()
        if source_hash!=manifest['source_archive_sha256']:
            raise AssertionError('Python source archive checksum mismatch')
        web_assets_verified=0
        if web_dir is not None:
            for path in sorted(web_dir.rglob('*')):
                if not path.is_file():continue
                relative=path.relative_to(web_dir).as_posix()
                if hashlib.sha256(archive.read(prefix+relative)).digest()!=hashlib.sha256(path.read_bytes()).digest():
                    raise AssertionError('APK differs from current web build: '+relative)
                web_assets_verified+=1
        for required in ['index.html','worker.js','engine.mjs','unsupported-webview.html']:
            if prefix+required not in archive.namelist():raise AssertionError('Missing '+required)
    return {'apk':str(apk.resolve()),'bytes':apk.stat().st_size,'sha256':hashlib.sha256(apk.read_bytes()).hexdigest(),
            'offline_runtime_files_verified':len(manifest['files']),'web_assets_verified':web_assets_verified,'source_archive_sha256':source_hash,
            'pyodide':manifest['pyodide'],'python':manifest['python'],'no_internet_permission':True,
            'signature_output':signature,'permissions_output':permissions,'badging_output':badging}

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('apk',type=Path);parser.add_argument('--sdk',type=Path,required=True)
    parser.add_argument('--build-tools',default='37.0.0');parser.add_argument('--output',type=Path)
    parser.add_argument('--web-dir',type=Path)
    args=parser.parse_args();result=verify(args.apk,args.sdk,args.build_tools,args.web_dir)
    if args.output:args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({key:value for key,value in result.items() if not key.endswith('_output')},ensure_ascii=False,indent=2))
