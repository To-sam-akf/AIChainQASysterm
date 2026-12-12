"""Immutable, content-addressed research objects. No progress is stored here."""
from __future__ import annotations

import errno
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
from uuid import uuid4


class WorkspaceError(ValueError):
    def __init__(self, reason_code: str, message: str):
        super().__init__(message)
        self.reason_code = reason_code


class CommitUncertainError(OSError):
    """Replacement happened, but directory durability could not be confirmed."""


def validate_component(value: str) -> str:
    if (type(value) is not str or value in {".", ".."}
            or not re.fullmatch(r"[A-Za-z0-9_.-]{1,160}", value)):
        raise WorkspaceError("invalid_identifier", "非法存储标识")
    return value


def validate_json(value):
    if type(value) in (str, int, bool, type(None)):
        return
    if type(value) is float and math.isfinite(value):
        return
    if type(value) is list:
        for item in value:
            validate_json(item)
        return
    if type(value) is dict and all(type(key) is str for key in value):
        for item in value.values():
            validate_json(item)
        return
    raise ValueError("Only finite JSON values with string keys can be persisted")


def encode_json(value) -> bytes:
    validate_json(value)
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def decode_json(data: bytes):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result

    value = json.loads(data.decode("utf-8"), object_pairs_hook=pairs,
                       parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite JSON")))
    validate_json(value)
    return value


def sync_directory(path: Path) -> None:
    """Only documented unsupported directory-sync errors are ignored."""
    if os.name == "nt":  # Python cannot open directory handles for fsync on Windows.
        return
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError as exc:
        if exc.errno not in {errno.EINVAL, errno.ENOTSUP, errno.ENOSYS}:
            raise


def ensure_directory(path: Path) -> None:
    if path.is_symlink():
        raise WorkspaceError("unsafe_path", "存储路径不能是符号链接")
    if path.exists():
        if not path.is_dir():
            raise WorkspaceError("unsafe_path", "存储目录类型不正确")
        # A previous mkdir may have succeeded just before its parent fsync failed.
        # Retrying must confirm that directory entry before publishing new files.
        sync_directory(path.parent)
        sync_directory(path)
        return
    ensure_directory(path.parent)
    try:
        path.mkdir()
    except FileExistsError:
        if path.is_symlink() or not path.is_dir():
            raise WorkspaceError("unsafe_path", "存储目录类型不正确") from None
    sync_directory(path.parent)
    sync_directory(path)


def atomic_write(path: Path, data: bytes) -> None:
    """Leave failed temporary files for diagnosis; readers never enumerate them."""
    ensure_directory(path.parent)
    if path.is_symlink():
        raise WorkspaceError("unsafe_path", "存储文件不能是符号链接")
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    with temporary.open("xb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    if temporary.read_bytes() != data:
        raise WorkspaceError("write_verification_failed", "临时文件写入校验失败")
    try:
        os.replace(temporary, path)
    except OSError as exc:
        # Some wrappers/filesystems can report failure after replacement. A
        # visible candidate is still not confirmation of directory durability.
        try:
            candidate_visible = path.read_bytes() == data
        except OSError:
            candidate_visible = False
        if candidate_visible:
            raise CommitUncertainError("replace 报错但候选已可见；请重新读取核对，不能确认目录持久性") from exc
        raise
    try:
        sync_directory(path.parent)
    except OSError as exc:
        raise CommitUncertainError("文件已替换，目录同步失败；请重新读取核对提交结果") from exc


class ResearchWorkspace:
    def __init__(self, conversation_directory: Path | str):
        # The configured storage root is trusted; all components below it are checked.
        self.directory = Path(conversation_directory).resolve()

    def _path(self, *components: str) -> Path:
        path = self.directory
        for component in components:
            validate_component(component)
            path = path / component
            if path.is_symlink():
                raise WorkspaceError("unsafe_path", "工作区路径不能是符号链接")
        return path

    def conversation_path(self, conversation_id: str) -> Path:
        return self._path("workspaces", conversation_id)

    def object_path(self, conversation_id: str, task_id: str, digest: str) -> Path:
        if type(digest) is not str or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise WorkspaceError("invalid_hash", "非法成果哈希")
        return self._path("workspaces", conversation_id, task_id, "objects", f"{digest}.json")

    def put(self, conversation_id: str, task_id: str, value) -> str:
        """Low-level writer; task lifecycle coordination belongs to ConversationStore."""
        data = encode_json(value)
        digest = hashlib.sha256(data).hexdigest()
        path = self.object_path(conversation_id, task_id, digest)
        if path.exists():
            self.read(conversation_id, task_id, digest)
            sync_directory(path.parent)
        else:
            atomic_write(path, data)
        return digest

    def read(self, conversation_id: str, task_id: str, digest: str):
        data = self._verified_bytes(conversation_id, task_id, digest)
        try:
            return decode_json(data)
        except (ValueError, UnicodeError, RecursionError):
            raise WorkspaceError("object_invalid_json", "成果文件 JSON 损坏") from None

    def _verified_bytes(self, conversation_id: str, task_id: str, digest: str) -> bytes:
        path = self.object_path(conversation_id, task_id, digest)
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            raise WorkspaceError("object_missing", "检查点引用的成果文件缺失") from None
        except OSError:
            raise WorkspaceError("object_unreadable", "检查点引用的成果文件无法读取") from None
        if hashlib.sha256(data).hexdigest() != digest:
            raise WorkspaceError("object_hash_mismatch", "成果文件哈希不匹配")
        return data

    def verify(self, state, *, parse_audits=True) -> None:
        # Even unavailable artifacts remain referenced bytes until explicit deletion.
        seen = set()
        for artifact in state.manifest.values():
            if artifact.original_object_hash and artifact.original_object_hash not in seen:
                self.read(state.conversation_id, state.task_id, artifact.original_object_hash)
                seen.add(artifact.original_object_hash)
            if artifact.content_hash not in seen:
                # Ordinary projections retain byte integrity checks, without
                # decoding or resolving audit bodies. Writes/recovery and
                # explicit reads retain full JSON validation.
                reader = self._verified_bytes if not parse_audits and artifact.type == "note" and artifact.purpose == "coverage" else self.read
                reader(state.conversation_id, state.task_id, artifact.content_hash)
                seen.add(artifact.content_hash)

    def delete_conversation(self, conversation_id: str) -> None:
        path = self.conversation_path(conversation_id)
        if path.exists():
            shutil.rmtree(path)  # Does not follow nested symbolic links.
        if path.parent.exists():
            sync_directory(path.parent)
