"""Shared service_process fixtures and helpers; no collected tests."""
from __future__ import annotations
import hashlib


def hashes(root):
    return {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in root.rglob("*") if path.is_file()}
