"""Append pinned Qt for Python notices to one qualified Windows alpha archive.

This does not rebuild or execute the application. All existing ZIP members,
FORK_RELEASE.json and the frozen bundle proof must remain byte-identical.
"""
from __future__ import annotations

import argparse
import email.parser
import hashlib
import json
import shutil
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

import verify_fork_windows

SOURCE_COMMIT = "4df6e2f9f212776458086b742c91851d2b9c5739"
SOURCE_TREE = "84753089fe7670f0ef4fa137c7969c782000dd5c"
ORIGINAL_SHA256 = "3996ccb6a0d4e21bb36d40393c3e5faa72095e5afaac5b54f73f71f48afc3865"
ARCHIVE = "PowerDesignToolkit-Fork-Windows-x64-topology-alpha.1.zip"
PREFIX = "PowerDesignToolkit-Fork/THIRD_PARTY_LICENSES/"
VERSION = "6.11.2"
WHEELS = {
    "PySide6": ("pyside6-6.11.2-cp310-abi3-win_amd64.whl", "3201d67e3c10be2eaedd3910ff0f02351eca7e88c95a291cde5e7f2f55ef207f"),
    "PySide6_Addons": ("pyside6_addons-6.11.2-cp310-abi3-win_amd64.whl", "f449ea4431da20e7b86752cca8d166f93434516fe417f981c27e5f8e1b554407"),
    "PySide6_Essentials": ("pyside6_essentials-6.11.2-cp310-abi3-win_amd64.whl", "c8a29def77032773a30879f7f24415b5395ad08592d147c170824ef4c735dfc1"),
    "shiboken6": ("shiboken6-6.11.2-cp310-abi3-win_amd64.whl", "6ab0eba1c904455df621f9a6df3ca2bb896bab8670572d2bc4e37804ae91f19a"),
}
SOURCE_LICENSES = {
    "LGPL-3.0-only.txt": "da7eabb7bafdf7d3ae5e9f223aa5bdc1eece45ac569dc21b3b037520b4464768",
    "GPL-2.0-only.txt": "8177f97513213526df2cf6184d8ff986c675afb514d4e68a404010521b880643",
    "GPL-3.0-only.txt": "8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903",
    "Qt-GPL-exception-1.0.txt": "40678d338ce53cd93f8b22b281a2ecbcaa3ee65ce60b25ffb0c462b0530846b2",
    "GFDL-1.3-no-invariants-only.txt": "110535522396708cea37c72a802c5e7e81391139f5f7985631c93ef242b206a4",
}
README = """# Qt for Python 许可与来源补充

本应用使用 Qt for Python（PySide6、PySide6 Addons、PySide6 Essentials、shiboken6）6.11.2。
这些组件的版权归其各自作者，包括 The Qt Company Ltd.；详细声明见各组件原始 METADATA、许可文本和源代码。

本目录按实际 Windows 构建依赖版本，从公开 PyPI Windows wheels 保留原始 METADATA 和许可文件，
并补充 Qt for Python 官方 v6.11.2 源仓中的 GPL/LGPL、Qt GPL exception 与 GFDL 正文。
四个 wheel 的 METADATA 声明 LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only，
但原始 wheel 仅包含 LicenseRef-Qt-Commercial.txt；该文本被原样保留作为来源记录，
不表示本发行或使用者拥有商业许可。不同 Qt 组件及其第三方代码可能适用不同许可。

来源、版本、原始下载地址和每份文本的 SHA-256 见 SOURCES.json。
Qt for Python 源码：https://code.qt.io/cgit/pyside/pyside-setup.git/?h=v6.11.2
Qt 源码与许可：https://code.qt.io/qt/qt5.git/?h=v6.11.2
Qt 许可说明：https://doc.qt.io/qt-6/licensing.html
本 fork 的对应应用源码：https://github.com/2331701435/power-design-toolkit/tree/4df6e2f9f212776458086b742c91851d2b9c5739

应用使用独立目录中的共享运行库；本补充不增加对依法修改相关库或为调试这些修改进行逆向工程的限制。
完整应用源码和构建脚本保存在上述公开提交中；本目录不替代各组件许可规定。

这次仅追加许可/来源文本，原包内全部文件（包括 EXE、Qt/Python 库、模型和项目算例）内容均未改变。
应用构建身份与冻结自测仍对应原 CI；追加文本的 ZIP 校验值单独更新。
这是针对上述四个发行包的许可补充，不是覆盖全部间接依赖的完整法律合规审查。
"""


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_file(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def json_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "PowerDesignToolkit-notice-assembly/1"})
    with urllib.request.urlopen(request, timeout=90) as response:
        return response.read()


def cached_download(url: str, path: Path, expected: str) -> bytes:
    if path.exists():
        data = path.read_bytes()
    else:
        data = fetch(url)
        if sha_bytes(data) != expected:
            raise RuntimeError("Unexpected upstream SHA-256: " + path.name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    if sha_bytes(data) != expected:
        raise RuntimeError("Cached upstream file has unexpected SHA-256: " + path.name)
    return data


def collect_notices(dependencies: Path, cache: Path) -> tuple[dict[str, bytes], dict]:
    installed = {}
    for line in dependencies.read_text(encoding="utf-8-sig").splitlines():
        if "==" in line:
            name, version = line.split("==", 1)
            installed[name.lower().replace("-", "_")] = version
    files: dict[str, bytes] = {"README-zh-CN.md": README.encode("utf-8")}
    sources: dict = {"schema": 1, "scope": "Four Qt for Python Windows distributions; original wheel metadata plus pinned source license texts", "packages": [], "source_licenses": []}
    for package, (filename, expected) in sorted(WHEELS.items()):
        if installed.get(package.lower().replace("-", "_")) != VERSION:
            raise RuntimeError("CI dependency version mismatch: " + package)
        metadata_url = f"https://pypi.org/pypi/{package}/{VERSION}/json"
        metadata = json.loads(fetch(metadata_url))
        entries = [entry for entry in metadata["urls"] if entry["filename"] == filename]
        if len(entries) != 1 or entries[0]["digests"]["sha256"] != expected:
            raise RuntimeError("PyPI no longer identifies the pinned wheel: " + package)
        entry = entries[0]
        url = entry["url"]
        if urllib.parse.urlsplit(url).hostname != "files.pythonhosted.org":
            raise RuntimeError("Unexpected wheel origin")
        data = cached_download(url, cache / filename, expected)
        if len(data) != entry["size"]:
            raise RuntimeError("Wheel size differs from PyPI metadata")
        import io
        with zipfile.ZipFile(io.BytesIO(data)) as wheel:
            if wheel.testzip() is not None:
                raise RuntimeError("Wheel CRC failed: " + package)
            names = sorted(name for name in wheel.namelist() if not name.endswith("/") and
                           (name.endswith(".dist-info/METADATA") or any(part in name.lower() for part in ("license", "licence", "copying", "copyright", "notice"))))
            records = []
            for name in names:
                relative = PurePosixPath(name)
                if relative.is_absolute() or ".." in relative.parts:
                    raise RuntimeError("Unsafe wheel member")
                payload = wheel.read(name)
                target = package + "/" + name
                files[target] = payload
                records.append({"wheel_member": name, "included_path": target, "sha256": sha_bytes(payload), "size_bytes": len(payload)})
            metadata_names = [name for name in names if name.endswith(".dist-info/METADATA")]
            if len(metadata_names) != 1 or not any("LicenseRef-Qt-Commercial.txt" in name for name in names):
                raise RuntimeError("Pinned wheel notice inventory changed")
            header = email.parser.Parser().parsestr(wheel.read(metadata_names[0]).decode("utf-8"))
            sources["packages"].append({"name": package, "version": VERSION, "wheel_filename": filename,
                "wheel_url": url, "pypi_metadata_url": metadata_url, "wheel_sha256": expected,
                "wheel_size_bytes": len(data), "declared_license": header.get("License"), "files": records})
    for name, expected in sorted(SOURCE_LICENSES.items()):
        url = "https://raw.githubusercontent.com/pyside/pyside-setup/v6.11.2/LICENSES/" + name
        data = cached_download(url, cache / "qt-source-licenses" / name, expected)
        target = "qt-for-python-source-licenses/" + name
        files[target] = data
        sources["source_licenses"].append({"source_url": url, "included_path": target, "sha256": expected, "size_bytes": len(data)})
    files["SOURCES.json"] = json_bytes(sources)
    return files, sources


def assemble(source: Path, dependencies: Path, output: Path, cache: Path) -> dict:
    if output.exists():
        raise RuntimeError("Refusing to overwrite existing output directory")
    expected_names = {ARCHIVE, "FORK_RELEASE.json", "bundle-proof-Windows.json", "archive-proof-Windows.json", "SHA256SUMS.txt"}
    if {path.name for path in source.iterdir()} != expected_names:
        raise RuntimeError("Expected exactly the five original CI assets")
    recorded = {}
    for line in (source / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        if name not in expected_names - {"SHA256SUMS.txt"} or name in recorded:
            raise RuntimeError("Invalid original checksum manifest")
        recorded[name] = digest
    if set(recorded) != expected_names - {"SHA256SUMS.txt"}:
        raise RuntimeError("Incomplete original checksum manifest")
    if any(sha_file(source / name) != digest for name, digest in recorded.items()):
        raise RuntimeError("Original asset checksum mismatch")
    original = source / ARCHIVE
    if sha_file(original) != ORIGINAL_SHA256:
        raise RuntimeError("This assembler accepts only the qualified CI5 archive")
    identity = json.loads((source / "FORK_RELEASE.json").read_text(encoding="utf-8"))
    if identity["source_commit"] != SOURCE_COMMIT or identity["source_tree"] != SOURCE_TREE:
        raise RuntimeError("Unexpected application source identity")
    proof = json.loads((source / "bundle-proof-Windows.json").read_text(encoding="utf-8"))
    verify_fork_windows.validate_topology_proof(proof, identity, qt_platform="offscreen")
    verify_fork_windows.validate_topology_proof({"fork_release": identity, "fork_topology_expansion": proof["native_fork_topology_expansion"]}, identity, qt_platform="windows")
    verify_fork_windows.validate_archive(original, identity, proof)
    files, sources = collect_notices(dependencies, cache)
    with zipfile.ZipFile(original) as old:
        names = old.namelist()
        if len(names) != len(set(names)) or any(name.startswith(PREFIX) for name in names):
            raise RuntimeError("Original members are duplicate or notices already exist")
        if old.testzip() is not None:
            raise RuntimeError("Original ZIP CRC failed")
    output.mkdir(parents=True)
    for name in (ARCHIVE, "FORK_RELEASE.json", "bundle-proof-Windows.json"):
        shutil.copyfile(source / name, output / name)
    destination = output / ARCHIVE
    with zipfile.ZipFile(destination, "a") as new:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(PREFIX + name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.compress_type = zipfile.ZIP_STORED
            new.writestr(info, data)
    with zipfile.ZipFile(original) as old, zipfile.ZipFile(destination) as new:
        if new.testzip() is not None:
            raise RuntimeError("Updated ZIP CRC failed")
        if set(new.namelist()) != set(old.namelist()) | {PREFIX + name for name in files}:
            raise RuntimeError("Unexpected archive member added or removed")
        for info in old.infolist():
            if old.read(info.filename) != new.read(info.filename):
                raise RuntimeError("Original member bytes changed: " + info.filename)
        for name, data in files.items():
            if new.read(PREFIX + name) != data:
                raise RuntimeError("Notice bytes differ")
    archive_proof = verify_fork_windows.validate_archive(destination, identity, proof)
    archive_proof["notice_assembly"] = {
        "schema": 1, "original_archive_sha256": ORIGINAL_SHA256,
        "original_members_unchanged": True, "original_member_count": len(names),
        "added_notice_file_count": len(files), "sources_json_sha256": sha_bytes(files["SOURCES.json"]),
        "dependencies_sha256": sha_file(dependencies), "assembly_script_sha256": sha_file(Path(__file__)),
        "assembly_method": "Append fixed-metadata notice text only; no rebuild; original executable/runtime/model bytes preserved",
        "package_versions": {package: VERSION for package in WHEELS},
        "original_frozen_proof_preserved": True,
    }
    (output / "archive-proof-Windows.json").write_bytes(json_bytes(archive_proof))
    checksums = "".join(f"{sha_file(output / name)}  {name}\n" for name in sorted(expected_names - {"SHA256SUMS.txt"}))
    (output / "SHA256SUMS.txt").write_text(checksums, encoding="utf-8", newline="\n")
    for name in ("FORK_RELEASE.json", "bundle-proof-Windows.json"):
        if (output / name).read_bytes() != (source / name).read_bytes():
            raise RuntimeError("Original identity or frozen proof changed")
    return archive_proof


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--dependencies", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    cache = args.cache or args.output.parent / ".windows-notice-cache"
    proof = assemble(args.input, args.dependencies, args.output, cache)
    print(json.dumps(proof, indent=2, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
