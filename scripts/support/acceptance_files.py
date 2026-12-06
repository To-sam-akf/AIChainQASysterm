"""Local acceptance files and complete-directory backups; no service access."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def write_new(path, value):
    """Never overwrite prior evidence, including a failed run's evidence."""
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def tree_hashes(directory):
    root = Path(directory).resolve()
    result = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError("Symlinks are not accepted in an acceptance backup")
        if path.is_file():
            result[str(path.relative_to(root))] = sha(path)
    return result


def backup(source, destination):
    if Path(source).is_symlink() or Path(destination).is_symlink():
        raise ValueError("Backup roots must not be symlinks")
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if not source.is_dir() or destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ValueError("Use disjoint source and new destination directories")
    before = tree_hashes(source)
    shutil.copytree(source, destination)  # existing destination is an error
    if tree_hashes(source) != before or tree_hashes(destination) != before:
        raise ValueError("Source changed during copy; keep both copies and stop writers before retrying")
    return before
