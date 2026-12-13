"""Build identity, real frozen verification and archive gates for this fork only."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path, PurePosixPath

import verify_bundle

REPOSITORY = "2331701435/power-design-toolkit"
REF = "refs/heads/feat/topology-expansion"
EXE_NAME = "PowerDesignToolkit-Fork.exe"
APP_DIRECTORY = "PowerDesignToolkit-Fork"
ARCHIVE_NAME = "PowerDesignToolkit-Fork-Windows-x64-topology-alpha.2.zip"
EXAMPLES = ("synchronous-buck-datasheet.json", "four-switch-buck.json", "four-switch-boost.json",
            "four-switch-unity.json", "active-clamp-flyback.json", "buck-loop.json")


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def resource_sources(root: Path) -> dict[str, Path]:
    values = {"fork_examples/power_stage_design/" + name: root / "examples/power_stage_design" / name
              for name in EXAMPLES}
    values.update({"fork_docs/" + name: root / "docs" / name for name in (
        "T22_SYNCHRONOUS_BUCK.md", "T23_FOUR_SWITCH_BUCK_BOOST.md", "T24_ACTIVE_CLAMP_FLYBACK.md",
        "FORK_WINDOWS_RELEASE.md")})
    values["fork_docs/README.md"] = root / "README.md"
    for name in ("LICENSE", "COPYRIGHT.md", "THIRD_PARTY_NOTICES.md"):
        values["fork_docs/" + name] = root / name
    return values


def validate_identity(identity: dict, *, commit: str, tree: str, version: str, tag: str) -> None:
    expected = {"schema": 1, "repository": REPOSITORY, "source_commit": commit,
                "source_tree": tree, "source_ref": REF, "base_app_version": version,
                "release_tag": tag, "target_platform": "win32", "target_architecture": "AMD64"}
    if any(identity.get(key) != value for key, value in expected.items()):
        raise RuntimeError("fork release identity does not match this exact source")
    if not re.fullmatch(r"[0-9a-f]{40}", commit) or not re.fullmatch(r"[0-9a-f]{40}", tree):
        raise RuntimeError("fork source identity must use full Git object IDs")
    if not re.fullmatch(re.escape("desktop-v" + version) + r"-topology-alpha\.[1-9][0-9]*", tag):
        raise RuntimeError("fork tag must stay separate from upstream release versions")
    resources = identity.get("resource_sha256")
    if not isinstance(resources, dict) or not resources:
        raise RuntimeError("fork resource hashes are missing")
    for name, digest in resources.items():
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or "\\" in name or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise RuntimeError("invalid fork resource name/hash")


def prepare(root: Path, output: Path, tag: str) -> dict:
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    tree = subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], cwd=root, text=True).strip()
    dirty = subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=normal"], cwd=root, text=True)
    if dirty:
        raise RuntimeError("refusing to package an uncommitted checkout")
    if (os.environ.get("GITHUB_REPOSITORY") != REPOSITORY or os.environ.get("GITHUB_REF") != REF
            or os.environ.get("GITHUB_SHA") != commit):
        raise RuntimeError("build must bind to this fork's exact feature-branch Actions SHA")
    version = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    sources = resource_sources(root)
    identity = {"schema": 1, "repository": REPOSITORY, "source_commit": commit, "source_tree": tree,
        "source_ref": REF, "base_app_version": version, "release_tag": tag,
        "target_platform": "win32", "target_architecture": "AMD64",
        "actions_run_id": os.environ.get("GITHUB_RUN_ID"), "actions_run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
        "resource_sha256": {name: sha256(source) for name, source in sources.items()},
        "distribution": "Unsigned Windows x64 preview with per-user Setup and portable ZIP.",
        "upstream_release": False, "hardware_verified": False, "automatic_upstream_updates": False}
    validate_identity(identity, commit=commit, tree=tree, version=version, tag=tag)
    output.mkdir(parents=True, exist_ok=True)
    for name, source in sources.items():
        target = output / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    (output / "FORK_RELEASE.json").write_text(json.dumps(identity, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    return identity


def check_source(root: Path, identity: dict) -> dict:
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    tree = subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], cwd=root, text=True).strip()
    dirty = subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=normal"], cwd=root, text=True)
    if dirty:
        raise RuntimeError("qualification changed source files; refusing to freeze different code")
    validate_identity(identity, commit=commit, tree=tree, version=identity["base_app_version"], tag=identity["release_tag"])
    actual = {name: sha256(path) for name, path in resource_sources(root).items()}
    if actual != identity["resource_sha256"]:
        raise RuntimeError("qualification changed source resources")
    return {"source_commit": commit, "source_tree": tree, "source_clean": True}


def validate_topology_proof(proof: dict, identity: dict, *, qt_platform: str) -> None:
    topology = proof.get("fork_topology_expansion", {})
    expected = {"schema": 1, "success": True, "frozen": True, "platform": "win32",
        "qt_platform": qt_platform, "source_commit": identity["source_commit"],
        "release_tag": identity["release_tag"], "base_app_version": identity["base_app_version"],
        "legacy_t01_identity": "3999e680cbe7f7dc5c19", "legacy_device_isolation": True,
        "hardware_verified": False, "zvs_qualification": False}
    if any(type(topology.get(key)) is not type(value) or topology.get(key) != value for key, value in expected.items()):
        raise RuntimeError("incomplete, wrong-platform or stale frozen topology proof")
    if proof.get("fork_release") != identity:
        raise RuntimeError("frozen bundle identity differs from packaging source")
    cases = topology.get("cases", {})
    if set(cases) != set(EXAMPLES) - {"buck-loop.json"}:
        raise RuntimeError("frozen topology cases are incomplete")
    expected_topologies = ("T22", "T23", "T23", "T23", "T24")
    for name, topology_id in zip(EXAMPLES, expected_topologies):
        case = cases[name]
        if case.get("topology") != topology_id or case.get("total_loss_w", "missing") is not None:
            raise RuntimeError("wrong topology or fabricated total loss")
        if case.get("example_sha256") != identity["resource_sha256"]["fork_examples/power_stage_design/" + name]:
            raise RuntimeError("frozen example is not source-bound")
        for key in ("all_branch_curves_equal", "independent_numerics", "device_edit_invalidates",
                    "device_edit_recalculates", "project_roundtrip", "backup_roundtrip", "report_consistency", "unsupported_dead_time_rejected"):
            if case.get(key) is not True:
                raise RuntimeError("frozen topology proof lacks real workflow checks: " + key)
        if not re.fullmatch(r"[0-9a-f]{20}", case.get("design_id", "")):
            raise RuntimeError("invalid frozen design identity")
        required = {"Q1", "Q2", "Q3", "Q4", "L1"} if topology_id == "T23" else {"Q1", "Q2", "Cclamp", "Lm", "Llk"} if topology_id == "T24" else {"Q1", "Q2", "L1"}
        if not required <= set(case.get("branches", [])):
            raise RuntimeError("frozen topology lacks physical branches")


def verify(executable: Path, identity: dict, root: Path, output: Path) -> dict:
    if sys.platform != "win32":
        raise RuntimeError("Windows frozen application must be verified on Windows")
    executable = executable.resolve(strict=True)
    taxonomy_sha = sha256(root / "engineering_data/brand_taxonomy.json")
    full = verify_bundle.verify_bundle([str(executable)], expected_version=identity["base_app_version"],
        expected_taxonomy_sha256=taxonomy_sha, timeout_s=1800)
    validate_topology_proof(full, identity, qt_platform="offscreen")
    # The existing complete self-test is kept intact. A second, bounded run
    # proves the fork-specific GUI workflows using Windows' real platform.
    with tempfile.TemporaryDirectory(prefix="pdt-fork-native-") as directory:
        destination = Path(directory) / "native-proof.json"
        env = dict(os.environ, QT_QPA_PLATFORM="windows", PDT_SELF_TEST_REPORT=str(destination), PYTHONUTF8="1")
        env.pop("PYTHONPATH", None)
        env.pop("PYTHONHOME", None)
        run = subprocess.run([str(executable), "--fork-self-test"], cwd=directory, env=env,
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.with_suffix(".native.log").write_text(run.stdout+run.stderr, encoding="utf-8")
        run.check_returncode()
        native = json.loads(destination.read_text(encoding="utf-8"))
        validate_topology_proof(native, identity, qt_platform="windows")
    full["native_fork_topology_expansion"] = native["fork_topology_expansion"]
    full["fork_package"] = {"source_commit": identity["source_commit"], "source_tree": identity["source_tree"],
        "executable_name": executable.name, "executable_sha256": sha256(executable),
        "executable_size_bytes": executable.stat().st_size,
        "native_windows_fork_self_test": True, "complete_upstream_frozen_self_test": True}
    output.write_text(json.dumps(full, ensure_ascii=False, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    return full


def validate_archive(archive: Path, identity: dict, proof: dict) -> dict:
    package = proof.get("fork_package", {})
    if (package.get("source_commit") != identity["source_commit"]
            or package.get("source_tree") != identity["source_tree"]
            or package.get("executable_name") != EXE_NAME):
        raise RuntimeError("ZIP proof is not bound to this exact source/executable")
    with zipfile.ZipFile(archive) as bundle:
        raw_names = bundle.namelist()
        normalized = [name.replace("\\", "/") for name in raw_names]
        if len(set(normalized)) != len(normalized):
            raise RuntimeError("ambiguous ZIP member names")
        for name in normalized:
            path = PurePosixPath(name)
            if path.is_absolute() or ".." in path.parts or not path.parts or path.parts[0] != APP_DIRECTORY:
                raise RuntimeError("ZIP member escapes application directory")
        if bundle.testzip() is not None:
            raise RuntimeError("ZIP CRC verification failed")
        names = dict(zip(normalized, raw_names))
        executable = APP_DIRECTORY + "/" + EXE_NAME
        if (executable not in names
                or hashlib.sha256(bundle.read(names[executable])).hexdigest() != package["executable_sha256"]
                or bundle.getinfo(names[executable]).file_size != package["executable_size_bytes"]):
            raise RuntimeError("ZIP executable differs from verified executable")
        for suffix in ("/FORK_RELEASE.json", "/_internal/FORK_RELEASE.json"):
            if json.loads(bundle.read(names[APP_DIRECTORY + suffix])) != identity:
                raise RuntimeError("ZIP release identity differs from source")
        for name, digest in identity["resource_sha256"].items():
            member = APP_DIRECTORY + "/_internal/" + name
            if member not in names or hashlib.sha256(bundle.read(names[member])).hexdigest() != digest:
                raise RuntimeError("ZIP missing/wrong source resource: " + name)
        if any(name.lower().endswith("/wechat_official_account.jpg") for name in names):
            raise RuntimeError("Unexpected contact image in Windows distribution")
        for name in ("COPYRIGHT.md", "THIRD_PARTY_NOTICES.md", "LICENSE"):
            member = APP_DIRECTORY + "/" + name
            if member not in names or hashlib.sha256(bundle.read(names[member])).hexdigest() != identity["resource_sha256"]["fork_docs/" + name]:
                raise RuntimeError("Missing or changed Windows notice: " + name)
        for name in ("LICENSE", "README-WINDOWS-ZH.txt"):
            if APP_DIRECTORY + "/" + name not in names:
                raise RuntimeError("ZIP distribution documentation is missing")
        # The shared brand taxonomy must remain the same file validated by the
        # actual frozen executable, not a source-tree substitute.
        taxonomy = APP_DIRECTORY + "/_internal/engineering_data/brand_taxonomy.json"
        if taxonomy not in names or hashlib.sha256(bundle.read(names[taxonomy])).hexdigest() != proof["brand_taxonomy_sha256"]:
            raise RuntimeError("ZIP taxonomy differs from frozen self-test")
    return {"archive": archive.name, "sha256": sha256(archive), "size_bytes": archive.stat().st_size,
            "crc_verified": True, "resource_hashes_verified": True, "source_commit": identity["source_commit"]}


def package(application: Path, identity_path: Path, proof_path: Path, root: Path, output: Path) -> dict:
    identity = json.loads(identity_path.read_text(encoding="utf-8"))
    proof = json.loads(proof_path.read_text(encoding="utf-8"))
    validate_topology_proof(proof, identity, qt_platform="offscreen")
    validate_topology_proof({"fork_release": identity, "fork_topology_expansion": proof.get("native_fork_topology_expansion")}, identity, qt_platform="windows")
    verify_bundle.validate_report(proof, expected_version=identity["base_app_version"], expected_platform="win32",
                                  expected_taxonomy_sha256=sha256(root / "engineering_data/brand_taxonomy.json"))
    shutil.copyfile(identity_path, application / "FORK_RELEASE.json")
    for name in ("LICENSE", "COPYRIGHT.md", "THIRD_PARTY_NOTICES.md"):
        shutil.copyfile(root / name, application / name)
    readme = ("Power Design Toolkit - 2331701435 fork Windows x64 预览版\n"
        + identity["release_tag"] + "\n基础应用版本: " + identity["base_app_version"]
        + "\n完整源码提交: " + identity["source_commit"]
        + "\n\n安装版从开始菜单启动。便携版完整解压后双击 PowerDesignToolkit-Fork.exe。\n"
          "功率级项目覆盖前自动备份。可用“打开备份”选取项目旁 .backups 目录中的历史版本并重算。\n"
          "未签名。可能出现 Windows SmartScreen 提示；请先核对发布页 SHA256SUMS.txt。\n"
          "更新请手动访问 https://github.com/2331701435/power-design-toolkit/releases ，本包不会提供上游自动更新。\n"
          "新增 T22 同步 Buck、T23 四开关 Buck-Boost、T24 有源钳位反激均有模型边界；软件验证不是实测。\n"
          "未知开关损耗不会按零计入完整效率；有源钳位反激不保证 ZVS。\n"
          "内置公开算例和说明位于 _internal/fork_examples 与 _internal/fork_docs。\n")
    (application / "README-WINDOWS-ZH.txt").write_text(readme, encoding="utf-8")
    output.mkdir(parents=True, exist_ok=True)
    expected_assets = {ARCHIVE_NAME, "archive-proof-Windows.json", "bundle-proof-Windows.json", "FORK_RELEASE.json", "SHA256SUMS.txt"}
    if {path.name for path in output.iterdir()} - expected_assets:
        raise RuntimeError("unexpected files in fork publication directory")
    archive = output / ARCHIVE_NAME
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
        for path in sorted(application.rglob("*")):
            if path.is_file():
                bundle.write(path, str(PurePosixPath(APP_DIRECTORY, *path.relative_to(application).parts)))
    receipt = validate_archive(archive, identity, proof)
    (output / "archive-proof-Windows.json").write_text(json.dumps(receipt, indent=2)+"\n", encoding="utf-8")
    shutil.copyfile(proof_path, output / "bundle-proof-Windows.json")
    shutil.copyfile(identity_path, output / "FORK_RELEASE.json")
    lines = [sha256(path) + "  " + path.name for path in sorted(output.iterdir()) if path.is_file() and path.name != "SHA256SUMS.txt"]
    (output / "SHA256SUMS.txt").write_text("\n".join(lines)+"\n", encoding="utf-8")
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare_parser = commands.add_parser("prepare")
    prepare_parser.add_argument("--tag", required=True)
    commands.add_parser("check-source")
    verify_parser = commands.add_parser("verify")
    verify_parser.add_argument("executable", type=Path)
    package_parser = commands.add_parser("package")
    package_parser.add_argument("application", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    resources = root / "build/fork-windows/resources"
    identity_path = resources / "FORK_RELEASE.json"
    proof_path = root / "build/fork-windows/bundle-proof-Windows.json"
    if args.command == "prepare":
        result = prepare(root, resources, args.tag)
    elif args.command == "check-source":
        result = check_source(root, json.loads(identity_path.read_text(encoding="utf-8")))
    elif args.command == "verify":
        result = verify(args.executable, json.loads(identity_path.read_text(encoding="utf-8")), root, proof_path)
    else:
        result = package(args.application, identity_path, proof_path, root, root / "release/fork-windows")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
