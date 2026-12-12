"""Shared atomic JSON persistence for local cache files."""
import json
import os
import tempfile
from pathlib import Path


def write_json_atomic(path: Path, data: object, *, indent: int | None = 2) -> None:
    """Publish a complete JSON document without truncating the old cache."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, indent=indent)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
