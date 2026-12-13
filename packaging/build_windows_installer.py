"""Build the per-user Windows setup and exercise it on a disposable CI runner."""
from __future__ import annotations

import argparse
import ctypes
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import zipfile

import verify_fork_windows as gate

TAG = "desktop-v9.9.0-topology-alpha.2"
SETUP = "PowerDesignToolkit-Fork-Windows-x64-topology-alpha.2-Setup.exe"
PROOF = "installer-proof-Windows.json"
SCRIPT = Path(__file__).with_name("windows_topology.iss")
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\PowerDesignToolkit.Fork.Topology_is1"
LINK = "电源设计工具箱（拓扑扩展版）.lnk"
SILENT = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def extract_payload(archive: Path, workspace: Path, expected_sha: str, source: str):
    require(gate.sha256(archive) == expected_sha, "Wrong notice-complete archive digest")
    payload = workspace / gate.APP_DIRECTORY
    manifest = {}
    names = set()
    with zipfile.ZipFile(archive) as bundle:
        for member in bundle.infolist():
            path = member.filename
            parts = path.split("/")
            # This release's package() emits regular files with POSIX archive paths.
            require(len(parts) >= 2 and parts[0] == gate.APP_DIRECTORY and "\\" not in path
                    and not any(part in {"", ".", ".."} or ":" in part or part.endswith((" ", "."))
                                or PureWindowsPath(part).is_reserved() for part in parts)
                    and path.casefold() not in names and not stat.S_ISLNK(member.external_attr >> 16),
                    f"Unsafe or duplicated Windows path: {path}")
            names.add(path.casefold())
            relative = "/".join(parts[1:])
            require(not re.match(r"unins\d+\.", relative, re.I), "Payload includes an uninstaller")
            destination = payload / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(member) as src, destination.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            manifest[relative] = gate.sha256(destination)
    required = {"LICENSE", "README-WINDOWS-ZH.txt", "FORK_RELEASE.json", "_internal/FORK_RELEASE.json",
                gate.EXE_NAME, "THIRD_PARTY_LICENSES/SOURCES.json",
                "THIRD_PARTY_LICENSES/qt-for-python-source-licenses/LGPL-3.0-only.txt"}
    require(required <= manifest.keys(), "Missing executable, documentation or license notices")
    identity = json.loads((payload / "FORK_RELEASE.json").read_text(encoding="utf-8"))
    gate.validate_identity(identity, commit=source, tree=identity["source_tree"], version="9.9.0", tag=TAG)
    require(manifest["FORK_RELEASE.json"] == manifest["_internal/FORK_RELEASE.json"],
            "Packaged application identity mismatch")
    for name, digest in identity["resource_sha256"].items():
        require(manifest.get("_internal/" + name) == digest, "Resource changed: " + name)
    return payload, manifest, identity


def compiler_path():
    for base in ("ProgramFiles(x86)", "ProgramFiles"):
        candidate = Path(os.environ[base]) / "Inno Setup 6" / "ISCC.exe"
        if candidate.is_file():
            return candidate
    raise RuntimeError("Inno Setup 6.5+ is required")


def shell_folder(csidl: int) -> Path:
    buf = ctypes.create_unicode_buffer(260)
    status = ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf)
    require(status == 0 and buf.value, f"Cannot resolve user shell folder {csidl}")
    return Path(buf.value)


def registration():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
            return winreg.QueryValueEx(key, "InstallLocation")[0]
    except FileNotFoundError as error:
        # Distinguish a missing key from a previous, incomplete installation.
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY):
                raise RuntimeError("Incomplete prior installation") from error
        except FileNotFoundError:
            return None


def verify_link(link: Path, exe: Path):
    # IShellLinkW preserves Chinese names. The shell may return an 8.3 alias,
    # so compare the target file itself, not the display spelling of its path.
    import pythoncom
    from win32com.shell import shell

    require(link.is_file(), "Missing shortcut: " + link.name)
    shortcut = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                          shell.IID_IShellLink)
    shortcut.QueryInterface(pythoncom.IID_IPersistFile).Load(str(link))
    target, _ = shortcut.GetPath(0)
    actual = Path(os.path.expandvars(target))
    require(actual.is_absolute() and actual.is_file() and actual.samefile(exe),
            f"Wrong shortcut target {link!s}: {target!r}, expected {str(exe)!r}")
    require(not shortcut.GetArguments(), "Unexpected shortcut arguments: " + link.name)
    print(f"Verified shortcut {link!s} -> {actual!s}", flush=True)


def exercise_setup(setup, workspace, manifest, identity):
    install = workspace / "本机安装测试 Alpha 2"
    menu, desktop = shell_folder(0x02) / LINK, shell_folder(0x10) / LINK
    require(registration() is None and not any(p.exists() for p in (install, menu, desktop)),
            "Refusing to touch an existing installation or shortcuts")
    exe = install / gate.EXE_NAME
    uninstall = install / "unins000.exe"
    keep = install / "用户项目.json"
    probe = b'{"installer_test":"user-owned file"}\n'
    report = workspace / "installed-self-test.json"
    print("Installing the preview into a fresh per-user test directory", flush=True)
    subprocess.run([str(setup), *SILENT, "/SP-", "/TASKS=desktopicon", f"/DIR={install}"],
                   cwd=workspace, timeout=300, check=True)
    try:
        require(Path(registration() or "").resolve() == install and uninstall.is_file(),
                "Missing per-user installation or uninstaller")
        for name, digest in manifest.items():
            require(gate.sha256(install / name) == digest, "Installed bytes changed: " + name)
        for link in (menu, desktop):
            verify_link(link, exe)
        with keep.open("xb") as stream:
            stream.write(probe)
        print(f"Compared {len(manifest)} installed files. Running Windows GUI tests.", flush=True)
        env = dict(os.environ, QT_QPA_PLATFORM="windows", PDT_SELF_TEST_REPORT=str(report), PYTHONUTF8="1")
        for key in ("PYTHONPATH", "PYTHONHOME"):
            env.pop(key, None)
        subprocess.run([str(exe), "--fork-self-test"], cwd=workspace, env=env, timeout=300, check=True)
        proof = json.loads(report.read_text(encoding="utf-8"))
        gate.validate_topology_proof(proof, identity, qt_platform="windows")
    finally:
        if uninstall.is_file():
            subprocess.run([str(uninstall), *SILENT], cwd=workspace, timeout=180, check=True)
    for _ in range(40):
        if not uninstall.exists():
            break
        time.sleep(0.25)
    require(registration() is None and not any(p.exists() for p in (menu, desktop, uninstall)),
            "Uninstall left an entry behind")
    require(not any((install / name).exists() for name in manifest), "Installed files remain")
    require(keep.read_bytes() == probe, "Uninstall damaged a user project")
    return proof["fork_topology_expansion"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--source", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    require(sys.platform == "win32" and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.environ.get("GITHUB_REPOSITORY") == gate.REPOSITORY,
            "Installation tests are only for disposable Windows workers of this fork")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    require(not any(output.iterdir()), "Installer output must be empty")
    with tempfile.TemporaryDirectory(prefix="pdt-setup-") as temp:
        work = Path(temp).resolve()
        payload, manifest, identity = extract_payload(args.archive, work, args.sha256, args.source)
        compiler = compiler_path()
        chinese = compiler.parent / "Languages" / "ChineseSimplified.isl"
        options = [f"/DChineseMessages={chinese}"] if chinese.is_file() else []
        subprocess.run([str(compiler), "/Q", *options, f"/DPayload={payload}", f"/O{work}", str(SCRIPT.resolve())],
                       check=True, timeout=600)
        setup = work / SETUP
        before = gate.sha256(setup)
        topology = exercise_setup(setup, work, manifest, identity)
        require(gate.sha256(setup) == before, "Installer changed during validation")
        proof = {
            "schema": 1, "source_commit": args.source, "source_tree": identity["source_tree"],
            "wizard_locale": "zh-CN", "chinese_catalog": "Inno" if options else "project wizard text",
            "release_tag": TAG, "archive_sha256": args.sha256, "installer_name": SETUP,
            "installer_sha256": before, "installer_size_bytes": setup.stat().st_size,
            "installer_script_sha256": gate.sha256(SCRIPT), "compiler_sha256": gate.sha256(compiler),
            "executable_sha256": manifest[gate.EXE_NAME], "installed_files_verified": len(manifest),
            "third_party_files_verified": sum(n.startswith("THIRD_PARTY_LICENSES/") for n in manifest),
            "per_user": True, "start_menu_shortcut": True, "desktop_shortcut": True,
            "native_gui_self_test": True, "uninstalled": True, "user_data_preserved": True,
            "legacy_t01_identity": topology["legacy_t01_identity"],
            "topology_cases": sorted(topology["cases"]),
        }
        shutil.copyfile(setup, output / SETUP)
        require(gate.sha256(output / SETUP) == before, "Installer copy mismatch")
        (output / PROOF).write_text(json.dumps(proof, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(proof, indent=2))


if __name__ == "__main__":
    main()
