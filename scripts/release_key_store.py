"""Store and load the release signing key protected for the current Windows user."""

from __future__ import annotations

import ctypes
import os
from pathlib import Path

from white_background_batch.secure_storage import protect_for_current_user, unprotect_for_current_user


def key_store_path() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        raise OSError("LOCALAPPDATA is not configured.")
    return Path(local_app_data) / "WhiteBackgroundBatch" / "release-signing-key.dpapi"


def store_private_key(private_key: str, path: Path | None = None) -> Path:
    target = path or key_store_path()
    protected = protect_for_current_user(private_key.encode("ascii"), "MPR Remove BG release key")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_bytes(protected)
    os.replace(temporary, target)
    return target


def load_stored_private_key(path: Path | None = None) -> str:
    protected = (path or key_store_path()).read_bytes()
    return unprotect_for_current_user(protected).decode("ascii")
