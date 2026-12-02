#!/usr/bin/env python3
"""Bundle the Python engine and every runtime asset locally; no runtime CDN.

Run npm ci then this script. --refresh-lock is an explicit maintainer operation;
normal builds require the committed hashes and fail rather than silently upgrade.
"""
from __future__ import annotations
import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import urllib.request
import urllib.parse
import zipfile

MOBILE = Path(__file__).resolve().parents[1]
REPO = MOBILE.parent
PUBLIC = MOBILE / "public"
RUNTIME = PUBLIC / "runtime"
LOCK = MOBILE / "runtime-lock.json"
VERSION = "314.0.8"
CDN = f"https://cdn.jsdelivr.net/pyodide/v{VERSION}/full/"
# Includes the research helpers used by existing toolbox modules. These packages
# are bundled here but the worker loads expensive native packages on demand.
ROOT_PACKAGES = ["numpy", "scipy", "matplotlib", "pandas", "click", "rich", "pillow", "fonttools", "pygments", "scikit-learn", "threadpoolctl", "xlrd", "sympy", "pydantic", "lxml", "pyyaml", "cryptography", "charset-normalizer", "beautifulsoup4", "requests"]
PURE_PACKAGES = {"fpdf2":"2.9.0", "openpyxl":"3.1.5", "et-xmlfile":"2.0.0", "markdown-it-py":"4.0.0", "mdurl":"0.1.2", "defusedxml":"0.7.1", "pdfminer.six":"20260107", "python-docx":"1.2.0"}
SOURCE_DIRS = ["power_stage_design", "llc_design", "pfc_design", "dab_design", "power_control_tools", "power_codegen", "power_sim", "backend", "engineering_data", "webapp", "examples", "schemas", "reference_designs"]
CORE_FILES = ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]


def sha(data): return hashlib.sha256(data).hexdigest()

def fetch(url):
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent":"PowerDesignToolkit-offline-build/0.1"}), timeout=120) as r:
                return r.read()
        except Exception:
            if attempt == 3: raise
            time.sleep(attempt + 1)

def deterministic_zip(path, entries):
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in sorted(entries.items()):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)

def refresh_lock():
    upstream = json.loads((MOBILE / "node_modules/pyodide/pyodide-lock.json").read_text())
    packages = upstream["packages"]
    selected = set()
    def add(name):
        name=name.lower().replace("_","-")
        if name in selected: return
        if name not in packages: raise ValueError(f"No Pyodide package: {name}")
        selected.add(name)
        for dep in packages[name]["depends"]: add(dep)
    for name in ROOT_PACKAGES: add(name)
    rows = []
    for name in sorted(selected):
        p = packages[name]
        rows.append({"name":name, "version":p["version"], "file":p["file_name"], "url":CDN+p["file_name"], "sha256":p["sha256"], "kind":"pyodide"})
    for name, version in PURE_PACKAGES.items():
        meta = json.loads(fetch(f"https://pypi.org/pypi/{name}/{version}/json"))
        wheels = [p for p in meta["urls"] if p["filename"].endswith("-none-any.whl")]
        if len(wheels) != 1: raise ValueError(f"Expected one pure wheel for {name}: {wheels}")
        p = wheels[0]
        rows.append({"name":name, "version":version, "file":p["filename"], "url":p["url"], "sha256":p["digests"]["sha256"], "kind":"pure"})
    # Noto is a redistribution-permitted OFL font used for Chinese PDF metadata.
    commit = json.loads(fetch("https://api.github.com/repos/google/fonts/commits?path=ofl/notosanssc&per_page=1"))[0]["sha"]
    for filename in ["NotoSansSC[wght].ttf", "OFL.txt"]:
        url = f"https://raw.githubusercontent.com/google/fonts/{commit}/ofl/notosanssc/{urllib.parse.quote(filename)}"
        data = fetch(url)
        rows.append({"name":"Noto Sans SC", "version":commit, "file":filename, "url":url, "sha256":sha(data), "kind":"font"})
    license_url=f"https://raw.githubusercontent.com/pyodide/pyodide/{VERSION}/LICENSE"
    license_data=fetch(license_url)
    rows.append({"name":"Pyodide license", "version":VERSION, "file":"Pyodide-MPL-2.0.txt", "url":license_url, "sha256":sha(license_data), "kind":"license"})
    core = [{"file":name, "sha256":sha((MOBILE/"node_modules/pyodide"/name).read_bytes())} for name in CORE_FILES]
    result = {"schema":1,"pyodide":VERSION,"python":upstream["info"]["python"],"core":core,"root_packages":ROOT_PACKAGES,"packages":sorted(rows,key=lambda p:(p["kind"],p["name"]))}
    LOCK.write_text(json.dumps(result, indent=2)+"\n")

def main():
    parser=argparse.ArgumentParser();parser.add_argument("--refresh-lock",action="store_true");args=parser.parse_args()
    PUBLIC.mkdir(exist_ok=True);RUNTIME.mkdir(exist_ok=True)
    if args.refresh_lock: refresh_lock()
    lock=json.loads(LOCK.read_text())
    if lock["pyodide"] != VERSION: raise ValueError("Runtime lock version mismatch")
    for item in lock["core"]:
        data=(MOBILE/"node_modules/pyodide"/item["file"]).read_bytes()
        if sha(data)!=item["sha256"]: raise ValueError(f"Core hash mismatch: {item['file']}")
        (RUNTIME/item["file"]).write_bytes(data)
    def download(item):
        folder=PUBLIC/"fonts" if item["kind"]=="font" else PUBLIC/"licenses" if item["kind"]=="license" else RUNTIME
        folder.mkdir(exist_ok=True)
        path=folder/item["file"]
        if path.exists() and sha(path.read_bytes())==item["sha256"]: return
        data=fetch(item["url"])
        if sha(data)!=item["sha256"]: raise ValueError(f"Download hash mismatch: {item['file']}")
        path.write_bytes(data)
        print(f"Bundled {item['file']} ({len(data):,} bytes)",flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool: list(pool.map(download,lock["packages"]))
    entries={}
    for directory in SOURCE_DIRS:
        for path in (REPO/directory).rglob("*"):
            if not path.is_file() or any(p in {"__pycache__","tests",".pytest_cache"} for p in path.parts): continue
            if path.suffix in {".pyc",".pyo"}: continue
            if path.stat().st_size>10_000_000: raise ValueError(f"Unexpected large source asset: {path}")
            entries[path.relative_to(REPO).as_posix()]=path.read_bytes()
    for name in ["LICENSE","THIRD_PARTY_NOTICES.md","pyproject.toml","power_ctrl.h","README.md"]:
        entries[name]=(REPO/name).read_bytes()
    for path in (MOBILE/"python").rglob("*.py"):
        if "tests" not in path.parts and "__pycache__" not in path.parts: entries[path.relative_to(MOBILE/"python").as_posix()]=path.read_bytes()
    deterministic_zip(PUBLIC/"python-source.zip",entries)
    # Keep upstream license texts intact, both in their wheels and a readable list.
    license_dir=PUBLIC/"licenses"; license_dir.mkdir(exist_ok=True)
    (license_dir/"Power-Design-Toolkit-GPL-3.0.txt").write_bytes((REPO/"LICENSE").read_bytes())
    index=[]
    for item in lock["packages"]:
        if item["kind"] in {"font","license"}: continue
        path=RUNTIME/item["file"]
        if not zipfile.is_zipfile(path): continue
        with zipfile.ZipFile(path) as wheel:
            for member in wheel.namelist():
                base=Path(member).name.lower()
                if base.startswith(("license","copying","notice","copyright")) and not member.endswith("/"):
                    name=item["name"].replace("/","_")+"--"+member.replace("/","__")
                    (license_dir/name).write_bytes(wheel.read(member));index.append({"package":item["name"],"file":name})
    (license_dir/"NotoSansSC-OFL.txt").write_bytes((PUBLIC/"fonts/OFL.txt").read_bytes())
    for package in ["core","android","ios","filesystem","share"]:
        folder=MOBILE/"node_modules/@capacitor"/package
        metadata=json.loads((folder/"package.json").read_text())
        for source in sorted(folder.glob("*")):
            if source.is_file() and source.name.lower().startswith(("license","notice")):
                name="capacitor-"+package+"--"+source.name
                (license_dir/name).write_bytes(source.read_bytes())
                index.append({"package":"@capacitor/"+package,"version":metadata["version"],"file":name})
    for platform,native_licenses in [("android",MOBILE/"android/app/src/main/assets/native-licenses"),
                                     ("ios",MOBILE/"ios/App/App/NativeLicenses")]:
        if native_licenses.is_dir():
            for source in sorted(native_licenses.rglob("*")):
                if not source.is_file(): continue
                relative=source.relative_to(native_licenses)
                destination=license_dir/("native-"+platform)/relative
                destination.parent.mkdir(parents=True,exist_ok=True)
                destination.write_bytes(source.read_bytes())
                index.append({"package":platform+" native: "+source.stem,"file":destination.relative_to(license_dir).as_posix()})
    index.extend([{"package":"Power Design Toolkit","file":"Power-Design-Toolkit-GPL-3.0.txt"},
                  {"package":"Pyodide","version":VERSION,"file":"Pyodide-MPL-2.0.txt"},
                  {"package":"Noto Sans SC","file":"NotoSansSC-OFL.txt"}])
    (license_dir/"index.json").write_text(json.dumps(index,indent=2)+"\n")
    commit=subprocess.check_output(["git","rev-parse","HEAD"],cwd=REPO,text=True).strip()
    files=[]
    for folder in [RUNTIME,PUBLIC/"fonts",license_dir]:
        for path in sorted(folder.rglob("*")):
            if path.is_file(): files.append({"path":path.relative_to(PUBLIC).as_posix(),"bytes":path.stat().st_size,"sha256":sha(path.read_bytes())})
    files.append({"path":"python-source.zip","bytes":(PUBLIC/"python-source.zip").stat().st_size,"sha256":sha((PUBLIC/"python-source.zip").read_bytes())})
    manifest={"schema":1,"pyodide":VERSION,"python":lock["python"],"base_commit":commit,"base_tree":subprocess.check_output(["git","rev-parse","HEAD^{tree}"],cwd=REPO,text=True).strip(),"source_archive_sha256":files[-1]["sha256"],"runtime_lock_sha256":sha(LOCK.read_bytes()),"root_packages":ROOT_PACKAGES,"pure_wheels":[p["file"] for p in lock["packages"] if p["kind"]=="pure"],"files":files,"total_bytes":sum(f["bytes"] for f in files)}
    (PUBLIC/"runtime-manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    print(f"Offline bundle: {len(entries)} source files, {len(files)} assets, {manifest['total_bytes']/1024**2:.1f} MiB",flush=True)
if __name__=="__main__": main()
