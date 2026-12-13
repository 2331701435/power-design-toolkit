"""Finish the Windows CI package and qualify the per-user installer, without publishing."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

import add_windows_notices as notices
import verify_fork_windows as verifier

ROOT = Path(__file__).resolve().parents[1]
TAG = "desktop-v9.9.0-topology-alpha.2"
ARCHIVE = verifier.ARCHIVE_NAME
SETUP = Path(ARCHIVE).stem + "-Setup.exe"
INSTALLER_PROOF = "installer-proof-Windows.json"
ASSETS = {ARCHIVE, SETUP, INSTALLER_PROOF, "FORK_RELEASE.json",
          "archive-proof-Windows.json", "bundle-proof-Windows.json", "SHA256SUMS.txt"}


def check_installer(directory: Path) -> dict:
    def read(name: str) -> dict:
        return json.loads((directory / name).read_text(encoding="utf-8"))

    identity, proof = read("FORK_RELEASE.json"), read("bundle-proof-Windows.json")
    installed = read(INSTALLER_PROOF)
    with zipfile.ZipFile(directory / ARCHIVE) as archive:
        count = sum(not info.is_dir() for info in archive.infolist())
        notices_count = sum(name.startswith(notices.PREFIX) for name in archive.namelist())
    if notices_count != 15:
        raise RuntimeError("The packaged third-party notice set is incomplete")
    expected = {
        "schema": 1, "source_commit": identity["source_commit"],
        "source_tree": identity["source_tree"], "release_tag": TAG,
        "archive_sha256": notices.sha_file(directory / ARCHIVE),
        "installer_name": SETUP, "installer_sha256": notices.sha_file(directory / SETUP),
        "installer_size_bytes": (directory / SETUP).stat().st_size,
        "executable_sha256": proof["fork_package"]["executable_sha256"],
        "installed_files_verified": count, "third_party_files_verified": notices_count,
        "legacy_t01_identity": "3999e680cbe7f7dc5c19",
        "topology_cases": sorted(proof["native_fork_topology_expansion"]["cases"]),
        "per_user": True, "start_menu_shortcut": True, "desktop_shortcut": True,
        "native_gui_self_test": True, "uninstalled": True, "user_data_preserved": True,
    }
    for key, value in expected.items():
        if type(installed.get(key)) is not type(value) or installed[key] != value:
            raise RuntimeError("Missing or mismatched installer evidence: " + key)
    return installed


def main() -> None:
    if sys.platform != "win32" or os.environ.get("GITHUB_REPOSITORY") != verifier.REPOSITORY:
        raise RuntimeError("Run this Windows packager only in the fork's application CI")
    if os.environ.get("GITHUB_REF") != verifier.REF or os.environ.get("FORK_RELEASE_TAG") != TAG:
        raise RuntimeError("Unexpected CI branch or release tag")
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    tree = subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], cwd=ROOT, text=True).strip()
    if commit != os.environ["GITHUB_SHA"]:
        raise RuntimeError("Windows checkout does not match the workflow source")
    build = ROOT / "build" / "fork-windows"
    release = ROOT / "release" / "fork-windows"
    staged, installer = build / "with-notices", build / "installer"
    receipt = notices.assemble(release, build / "dependencies.txt", staged, build / ".notice-cache",
                               commit=commit, tree=tree, tag=TAG)
    subprocess.run([sys.executable, str(ROOT / "packaging" / "build_windows_installer.py"),
                    "--archive", str(staged / ARCHIVE), "--sha256", receipt["sha256"],
                    "--source", commit, "--output", str(installer)], check=True, cwd=ROOT)
    for name in (SETUP, INSTALLER_PROOF):
        shutil.copyfile(installer / name, staged / name)
    proof = check_installer(staged)
    if {p.name for p in staged.iterdir()} != ASSETS:
        raise RuntimeError("Unexpected files in staging directory")
    checksum_file = "SHA256SUMS.txt"
    checksums = "".join(f"{notices.sha_file(staged / name)}  {name}\n"
                        for name in sorted(ASSETS - {checksum_file}))
    (staged / checksum_file).write_text(checksums, encoding="utf-8", newline="\n")
    # Preserve the five pre-assembly files for runner-side diagnostics.
    release.rename(build / "before-notices")
    staged.rename(release)
    print(json.dumps({"archive": receipt, "installer": proof}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
