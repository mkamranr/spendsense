"""Private on-disk storage for original statements. Paths never contain user input."""

import os
import uuid
from pathlib import Path

from app.core.config import get_settings


def _root() -> Path:
    root = Path(get_settings().storage_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _resolve(relative: str) -> Path:
    root = _root()
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Invalid storage path")
    return path


def save(user_id: uuid.UUID, statement_id: uuid.UUID, file_type: str, data: bytes) -> str:
    relative = f"{user_id}/{statement_id}.{file_type}"
    path = _resolve(relative)
    path.parent.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    return relative


def read(relative: str) -> bytes:
    return _resolve(relative).read_bytes()


def delete(relative: str | None) -> None:
    if relative:
        _resolve(relative).unlink(missing_ok=True)


def save_blob(user_id: uuid.UUID, folder: str, name: str, data: bytes) -> str:
    """Generated files (reports, exports) under <user>/<folder>/; names are server-chosen."""
    relative = f"{user_id}/{folder}/{name}"
    path = _resolve(relative)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    return relative


def delete_user_files(user_id: uuid.UUID, folder: str | None = None) -> None:
    """Removes a user's whole storage folder (or one sub-folder such as 'reports')."""
    import shutil

    path = _resolve(f"{user_id}/{folder}" if folder else str(user_id))
    if path == _root():
        raise ValueError("Refusing to delete the storage root")
    shutil.rmtree(path, ignore_errors=True)
