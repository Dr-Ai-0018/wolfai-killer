"""Crash-safe writes for administrator-owned JSON catalogs."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


def _write_temp(path: Path, data: bytes) -> Path:
    name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False) as tmp:
            name = tmp.name
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
        return Path(name)
    except BaseException:
        if name is not None:
            Path(name).unlink(missing_ok=True)
        raise


def write_json_with_backup(path: Path, payload: Any) -> None:
    """Keep the old bytes until the replacement is fully written and synced."""
    encoded = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if path.exists():
        backup = path.with_name(f"{path.name}.pre-write.bak")
        backup_tmp = _write_temp(path, path.read_bytes())
        try:
            os.replace(backup_tmp, backup)
        finally:
            backup_tmp.unlink(missing_ok=True)
    replacement = _write_temp(path, encoded)
    try:
        os.replace(replacement, path)
    finally:
        replacement.unlink(missing_ok=True)
