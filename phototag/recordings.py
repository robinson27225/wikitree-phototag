"""Voice clips of the family talking about a photo. Saved as files in the data folder; nothing is uploaded."""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

TYPES = {"audio/webm": "webm", "audio/mp4": "m4a", "audio/ogg": "ogg"}
_NAME = re.compile(r"^\d{8}-\d{6}(-\d+)?\.(webm|m4a|ogg)$")
MAX_BYTES = 300_000_000


def folder(data_dir: Path, photo_id: int) -> Path:
    return data_dir / "recordings" / f"photo-{int(photo_id)}"


def save(data_dir: Path, photo_id: int, content_type: str, data: bytes) -> str | None:
    ext = TYPES.get(content_type.split(";")[0].strip().lower())
    if not ext or not data or len(data) > MAX_BYTES:
        return None
    out = folder(data_dir, photo_id)
    out.mkdir(parents=True, exist_ok=True)
    stamp, n = f"{datetime.now():%Y%m%d-%H%M%S}", 1
    name = f"{stamp}.{ext}"
    while (out / name).exists():
        n += 1
        name = f"{stamp}-{n}.{ext}"
    (out / name).write_bytes(data)
    return name


def names(data_dir: Path, photo_id: int) -> list[str]:
    out = folder(data_dir, photo_id)
    return sorted(p.name for p in out.iterdir() if _NAME.match(p.name)) if out.exists() else []


def path(data_dir: Path, photo_id: int, name: str) -> Path | None:
    p = folder(data_dir, photo_id) / name
    return p if _NAME.match(name) and p.exists() else None


def remove(data_dir: Path, photo_id: int, name: str) -> bool:
    """Set aside, not destroyed: a voice cannot be recorded twice."""
    p = path(data_dir, photo_id, name)
    if not p:
        return False
    bin_ = data_dir / "recordings" / "removed"
    bin_.mkdir(parents=True, exist_ok=True)
    p.rename(bin_ / f"photo-{int(photo_id)}-{name}")
    return True
