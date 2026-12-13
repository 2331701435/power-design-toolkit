"""Power Stage desktop saves. Validate on the worker, commit only a current request."""
from __future__ import annotations

import os
import stat
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .project import MAX_FILE_BYTES, read_project, write_json


def backup_directory(path: Path) -> Path:
    return path.with_name(path.name + ".backups")


def _revision(path: Path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE_BYTES:
        raise ValueError("目标不是普通项目文件或超过大小限制，请另存为新文件。")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _read_bytes(path: Path) -> bytes:
    with path.open("rb") as stream:
        data = stream.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("项目文件超过大小限制，请另存为新文件。")
    return data


def _backup(path: Path, original: bytes) -> Path:
    directory = backup_directory(path)
    directory.mkdir(mode=0o700, exist_ok=True)
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("备份目录不能是链接，请另存为新文件。")
    prefix = datetime.now().strftime("%Y-%m-%d_%H-%M-%S_")
    with tempfile.NamedTemporaryFile(dir=directory, prefix=prefix, suffix=".tmp", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(original)
            stream.flush()
            os.fsync(stream.fileno())
        except OSError:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        if _read_bytes(temporary) != original:
            raise OSError("备份校验失败，原项目已保留。")
        backup = temporary.with_suffix(".json")
        if backup.exists():
            raise FileExistsError("备份文件名冲突，请重试。")
        temporary.rename(backup)
        return backup
    finally:
        temporary.unlink(missing_ok=True)


@dataclass(frozen=True)
class DesktopSave:
    path: Path
    revision: tuple | None

    @classmethod
    def capture(cls, path):
        path = Path(path)
        return cls(path, _revision(path))

    def _check(self):
        if _revision(self.path) != self.revision:
            raise ValueError("保存期间目标文件已变化，请重新打开或另存为新文件。")

    def validate_original(self, *, cancelled=None):
        self._check()
        if self.revision is None:
            return None
        original = _read_bytes(self.path)
        try:
            read_project(self.path, cancelled=cancelled)
        except ValueError as exc:
            raise ValueError("原文件无法作为功率级项目重开，已停止覆盖。请另存为新文件。") from exc
        self._check()
        return original

    def commit(self, document, original) -> Path | None:
        backup = None

        def preserve_previous():
            nonlocal backup
            self._check()
            if self.revision is None:
                return
            if original is None or _read_bytes(self.path) != original:
                raise ValueError("保存期间原文件内容已变化，已停止覆盖。")
            backup = _backup(self.path, original)
            self._check()

        write_json(document, self.path, before_replace=preserve_previous)
        return backup
