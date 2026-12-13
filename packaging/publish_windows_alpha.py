"""Verify one immutable Windows application build, then publish its seven assets.

The offline 'prepare' command consumes the five downloaded CI artifact ZIPs,
writes a review manifest and renders draft notes. Only 'publish' can write to
GitHub, and only on the designated release branch in this fork.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

import add_windows_notices as notices
import prepare_windows_alpha2 as assembly
import verify_bundle
import verify_fork_windows as verifier

REPO = "2331701435/power-design-toolkit"
BRANCH = "refs/heads/release/windows-alpha2"
TAG = "desktop-v9.9.0-topology-alpha.2"
NAME = "电源设计工具箱 Windows x64 拓扑扩展版 9.9.0 alpha.2"
ROOT = Path(__file__).resolve().parents[1]
APP = Path(verifier.__file__).resolve().parents[1]
CONFIG = ROOT / "packaging/windows_alpha2.json"
NOTES = ROOT / "docs/releases/windows-alpha2.md"
GROUPS = ("tests-core", "tests-layout", "tests-packaging")
KINDS = ("x64", "evidence", *GROUPS)
ASSETS = assembly.ASSETS
SUMS = "SHA256SUMS.txt"
sha = notices.sha_file


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def artifact_name(kind, source):
    return f"fork-windows-{kind}-{source}"


def artifact_member(archive, filename):
    names = [name for name in archive.namelist() if name.split("/")[-1] == filename]
    require(len(names) == 1, f"Expected one {filename} in {archive.filename}")
    return archive.read(names[0])


def check_tests(files):
    totals = {}
    seen = set()
    skips = []
    for group in GROUPS:
        with zipfile.ZipFile(files[group]) as artifact:
            root = ET.fromstring(artifact_member(artifact, "windows-regression.xml"))
        count = {key: sum(int(s.attrib[key]) for s in root.iter("testsuite"))
                 for key in ("tests", "errors", "failures", "skipped")}
        cases = list(root.iter("testcase"))
        require(len(cases) == count["tests"] > 0, f"{group}: wrong case count")
        require(not count["errors"] and not count["failures"] and
                all(c.find("error") is None and c.find("failure") is None for c in cases),
                f"{group}: tests did not pass")
        group_skips = list(root.iter("skipped"))
        require(len(group_skips) == count["skipped"], f"{group}: wrong skipped count")
        skips.extend(group_skips)
        identifiers = {(c.get("classname"), c.get("name")) for c in cases}
        require(not identifiers.intersection(seen), f"{group}: tests also counted in a different group")
        seen.update(identifiers)
        totals[group] = count
    require(not skips or (len(skips) == 1 and
            "Opt-in finite-Coss joint sizing" in skips[0].get("message", "")),
            "Unexpected skipped Windows tests")
    tests = sum(count["tests"] for count in totals.values())
    return {"total": tests, "passed": tests - len(skips), "skipped": len(skips), "groups": totals}


def check_notices(archive, receipt, dependencies, source):
    info = receipt["notice_assembly"]
    require(info["original_members_unchanged"] is True and info["original_frozen_proof_preserved"] is True
            and info["added_notice_file_count"] == 15 and
            info["original_member_count"] + 15 == len(archive.namelist()), "Missing notice assembly evidence")
    require(info["dependencies_sha256"] == notices.sha_bytes(dependencies), "Build dependency evidence differs")
    prefix = notices.PREFIX
    inventory = archive.read(prefix + "SOURCES.json")
    require(info["sources_json_sha256"] == notices.sha_bytes(inventory), "Notice inventory digest mismatch")
    records = json.loads(inventory)
    expected = {"README-zh-CN.md", "SOURCES.json"}
    require(source in archive.read(prefix + "README-zh-CN.md").decode(), "Incorrect corresponding source URL")
    require({p["name"] for p in records["packages"]} == set(notices.WHEELS), "Missing Qt dependencies")
    entries = list(records["source_licenses"])
    require({Path(item["included_path"]).name: item["sha256"] for item in entries} ==
            notices.SOURCE_LICENSES, "Qt license versions differ")
    for package in records["packages"]:
        require(package["version"] == notices.VERSION and
                (package["wheel_filename"], package["wheel_sha256"]) == notices.WHEELS[package["name"]],
                "Qt package version or origin mismatch")
        entries.extend(package["files"])
    for item in entries:
        path = item["included_path"]
        require(path not in expected, "Duplicated notice")
        expected.add(path)
        raw = archive.read(prefix + path)
        require(len(raw) == item["size_bytes"] and notices.sha_bytes(raw) == item["sha256"],
                "Wrong notice content: " + path)
    require({n for n in archive.namelist() if n.startswith(prefix)} == {prefix + n for n in expected},
            "Incomplete or unexpected notice set")


def check_files(directory, dependencies, source, run):
    checks = {}
    for line in (directory / SUMS).read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        require(name not in checks, "Duplicate checksum")
        checks[name] = digest
    require(set(checks) == ASSETS - {SUMS}, "Expected six SHA-256 entries")
    files = {name: {"size": (directory / name).stat().st_size, "digest": "sha256:" + sha(directory / name)}
             for name in sorted(ASSETS)}
    require(all(files[name]["digest"] == "sha256:" + digest for name, digest in checks.items()),
            "Release file checksum mismatch")
    identity = read(directory / "FORK_RELEASE.json")
    tree = identity["source_tree"]
    verifier.validate_identity(identity, commit=source, tree=tree, version="9.9.0", tag=TAG)
    require(int(identity["actions_run_id"]) == run, "Build belongs to another Actions run")
    proof = read(directory / "bundle-proof-Windows.json")
    verifier.validate_topology_proof(proof, identity, qt_platform="offscreen")
    native = {"fork_release": identity, "fork_topology_expansion": proof["native_fork_topology_expansion"]}
    verifier.validate_topology_proof(native, identity, qt_platform="windows")
    archive = directory / assembly.ARCHIVE
    receipt = read(directory / "archive-proof-Windows.json")
    actual = verifier.validate_archive(archive, identity, proof)
    require(all(receipt.get(k) == v for k, v in actual.items()), "Archive proof mismatch")
    with zipfile.ZipFile(archive) as bundle:
        check_notices(bundle, receipt, dependencies, source)
        # Windows checkouts may have CRLF. Compare the text to the source and use
        # the exact packaged bytes when checking the frozen execution evidence.
        hashes = {}
        for name in ("csc_magnetic_catalog.json", "magnetic_supplemental_records.json", "brand_taxonomy.json"):
            raw = bundle.read(verifier.APP_DIRECTORY + "/_internal/engineering_data/" + name)
            original = (APP / "engineering_data" / name).read_bytes()
            require(raw.replace(b"\r\n", b"\n") == original.replace(b"\r\n", b"\n"), "Wrong " + name)
            hashes[name] = notices.sha_bytes(raw)
    taxonomy = hashes.pop("brand_taxonomy.json")
    verify_bundle.validate_report(proof, expected_version="9.9.0", expected_platform="win32",
                                  expected_taxonomy_sha256=taxonomy, expected_magnetic_sha256=hashes)
    installer = assembly.check_installer(directory)
    for script, digest in (("windows_topology.iss", installer["installer_script_sha256"]),
                           ("add_windows_notices.py", receipt["notice_assembly"]["assembly_script_sha256"])):
        # CI checkout may use Windows newlines while the verification host uses LF.
        raw = (APP / "packaging" / script).read_bytes().replace(b"\r\n", b"\n")
        require(digest in {notices.sha_bytes(raw), notices.sha_bytes(raw.replace(b"\n", b"\r\n"))},
                "Build script does not match the reviewed source: " + script)
    return {"source": source, "tree": tree, "run": run, "attempt": int(identity["actions_run_attempt"]),
            "assets": files, "installed_files": installer["installed_files_verified"]}


def inspect(artifacts, directory, source, run):
    paths = {kind: artifacts / (artifact_name(kind, source) + ".zip") for kind in KINDS}
    digests = {kind: sha(path) for kind, path in paths.items()}
    tests = check_tests(paths)
    with zipfile.ZipFile(paths["evidence"]) as evidence:
        dependencies = artifact_member(evidence, "dependencies.txt")
    with zipfile.ZipFile(paths["x64"]) as bundle:
        require(sorted(bundle.namelist()) == sorted(ASSETS), "Windows CI must contain seven unique files")
        for name in ASSETS:
            with bundle.open(name) as src, (directory / name).open("xb") as dst:
                shutil.copyfileobj(src, dst)
    pin = check_files(directory, dependencies, source, run)
    pin.update(tests=tests, artifacts=digests)
    return pin


def render(pin):
    tests = pin["tests"]
    substitutions = {
        "SOURCE": pin["source"], "RUN": pin["run"], "TOTAL": tests["total"], "PASSED": tests["passed"],
        "SKIPPED": tests["skipped"], "INSTALLED": pin["installed_files"],
        "SKIP_NOTE": "跳过项为需显式启用的 PSFB finite-Coss 联合尺寸测试。" if tests["skipped"] else "",
        "ARCHIVE": assembly.ARCHIVE, "SETUP": assembly.SETUP,
        "ZIP_SHA": pin["assets"][assembly.ARCHIVE]["digest"].split(":")[1],
        "SETUP_SHA": pin["assets"][assembly.SETUP]["digest"].split(":")[1],
    }
    text = NOTES.read_text(encoding="utf-8")
    for key, value in substitutions.items():
        text = text.replace("{{" + key + "}}", str(value))
    require("{{" not in text, "Missing release-note value")
    return text


def api(method, path, *, data=None, upload=None):
    host = "uploads.github.com" if upload else "api.github.com"
    url = f"https://{host}/repos/{REPO}/{path}"
    body = upload.read_bytes() if upload else json.dumps(data).encode() if data is not None else None
    headers = {"Authorization": "Bearer " + os.environ["GH_TOKEN"], "Accept": "application/vnd.github+json",
               "Content-Type": "application/octet-stream" if upload else "application/json",
               "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "PDT-Windows-alpha2"}
    request = urllib.request.Request(url, headers=headers, data=body, method=method)
    with urllib.request.urlopen(request, timeout=240) as response:
        return json.load(response)


def download(pin, output):
    run = api("GET", f"actions/runs/{pin['run']}")
    require(run["status"] == "completed" and run["conclusion"] == "success"
            and run["head_sha"] == pin["source"] and run["head_branch"] == verifier.REF.removeprefix("refs/heads/")
            and run["path"] == ".github/workflows/fork-windows-preview.yml" and run["event"] == "push",
            "The pinned Windows workflow did not qualify this exact application source")
    require(api("GET", "git/commits/" + pin["source"])["tree"]["sha"] == pin["tree"], "Application tree differs")
    artifacts = api("GET", f"actions/runs/{pin['run']}/artifacts?per_page=100")["artifacts"]
    for kind in KINDS:
        name = artifact_name(kind, pin["source"])
        expected = pin["artifacts"][kind]
        matches = [a for a in artifacts if a["name"] == name and not a["expired"]
                   and a["digest"] == "sha256:" + expected]
        require(len(matches) == 1, "Missing or changed Actions artifact: " + name)
        artifact = matches[0]
        dest = output / (name + ".zip")
        print("Checking", name, flush=True)
        with dest.open("xb") as stream:
            subprocess.run(["gh", "api", f"repos/{REPO}/actions/artifacts/{artifact['id']}/zip"],
                           stdout=stream, check=True, timeout=240)
        require(sha(dest) == expected and dest.stat().st_size == artifact["size_in_bytes"],
                "Downloaded CI artifact differs: " + name)


def target():
    try:
        obj = api("GET", f"git/ref/tags/{TAG}")["object"]
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        return None
    if obj["type"] == "tag":
        obj = api("GET", "git/tags/" + obj["sha"])["object"]
    require(obj["type"] == "commit", "Unexpected tag target")
    return obj["sha"]


def current_release(marker):
    # A draft can have an internal GitHub placeholder tag. Resume only if its
    # body includes this exact source and artifact marker. Never alter another.
    page = 1
    matches = []
    while True:
        items = api("GET", f"releases?per_page=100&page={page}")
        matches.extend(item for item in items if item["tag_name"] == TAG or marker in (item.get("body") or ""))
        if len(items) < 100:
            break
        page += 1
    require(len(matches) <= 1, "Several existing releases or drafts match the target")
    if not matches:
        return None
    release = matches[0]
    require(marker in (release.get("body") or "") and release["prerelease"] is True and
            (release["tag_name"] == TAG or (release["draft"] and release["tag_name"].startswith("untagged-"))),
            "An unrelated draft or release already exists")
    return release


def check_upload(item, expected):
    require(item["state"] == "uploaded" and item["size"] == expected["size"] and
            item["digest"] == expected["digest"], "Release bytes differ: " + item["name"])


def uploaded(release, pin):
    found = set()
    for item in release["assets"]:
        name = item["name"]
        require(name in ASSETS and name not in found, "Unexpected or duplicated release asset")
        check_upload(item, pin["assets"][name])
        found.add(name)
    return found


def publish(pin, directory):
    marker = f"<!-- windows-alpha2 {pin['source']} {pin['artifacts']['x64']} -->"
    body = render(pin).rstrip() + "\n\n" + marker
    metadata = {"tag_name": TAG, "target_commitish": pin["source"], "name": NAME,
                "body": body, "prerelease": True, "make_latest": "false"}
    require(target() in (None, pin["source"]), "Release tag already points to another commit")
    release = current_release(marker)
    if release is None:
        release = api("POST", "releases", data={**metadata, "draft": True})
        require(release["draft"] and release["prerelease"], "Draft creation failed")
    path = f"releases/{release['id']}"
    existing = uploaded(release, pin)
    if release["draft"]:
        print("Verified draft ID", release["id"], flush=True)
        for name in sorted(ASSETS - existing):
            print("Uploading", name, flush=True)
            item = api("POST", path + "/assets?name=" + urllib.parse.quote(name), upload=directory / name)
            check_upload(item, pin["assets"][name])
        release = api("GET", path)
        require(release["draft"] and marker in (release.get("body") or "") and
                uploaded(release, pin) == ASSETS, "Draft changed or uploads incomplete")
        if target() is None:
            api("POST", "git/refs", data={"ref": "refs/tags/" + TAG, "sha": pin["source"]})
        require(target() == pin["source"], "Tag verification failed")
        api("PATCH", path, data={**metadata, "draft": False})
    release = api("GET", path)
    require(not release["draft"] and release["prerelease"] and release["tag_name"] == TAG and
            marker in (release["body"] or "") and target() == pin["source"] and
            uploaded(release, pin) == ASSETS and api("GET", "releases/tags/" + TAG)["id"] == release["id"],
            "Post-publication verification failed")
    return {**pin, "release_id": release["id"], "release_url": release["html_url"],
            "publication_commit": os.environ["GITHUB_SHA"], "prerelease": True, "draft": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare", help="Review local artifacts without using GitHub")
    prepare.add_argument("--source", required=True)
    prepare.add_argument("--run", type=int, required=True)
    prepare.add_argument("--artifacts", type=Path, required=True)
    commands.add_parser("publish", help="Publish the verified GitHub Actions artifacts once")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="windows-alpha2-") as working:
        work = Path(working)
        if args.command == "prepare":
            require(re.fullmatch(r"[a-f0-9]{40}", args.source) and args.run > 0, "Invalid source or run")
            pin = inspect(args.artifacts, work, args.source, args.run)
            notes = render(pin)
            CONFIG.write_text(json.dumps(pin, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            print(notes)
            print("Local validation succeeded. Review before committing:", CONFIG)
            return
        require(os.getenv("GITHUB_ACTIONS") == "true" and os.getenv("GITHUB_REPOSITORY") == REPO and
                os.getenv("GITHUB_REF") == BRANCH and os.getenv("GITHUB_EVENT_NAME") == "push",
                "Run this one-release publisher only from the designated fork release branch")
        pin = read(CONFIG)
        require(re.fullmatch(r"[a-f0-9]{40}", pin["source"]) and isinstance(pin["run"], int) and
                pin["run"] > 0 and set(pin["artifacts"]) == set(KINDS), "Incomplete release manifest")
        download(pin, work)
        require(inspect(work, work, pin["source"], pin["run"]) == pin, "Verification differs from prior review")
        receipt = publish(pin, work)
        output = ROOT / "build/windows-publication-receipt.json"
        output.parent.mkdir(exist_ok=True)
        output.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("Verified release:", receipt["release_url"])


if __name__ == "__main__":
    main()
