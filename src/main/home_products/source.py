"""Reads an exported ``datasets/`` directory."""

from __future__ import annotations

import gzip
import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

Row = dict[str, Any]

FILES = {
    "transactions": "transactions-browsable.json",
    "signals": "accessibility-signals.json",
    "amenities": "geodata/amenities.json",
    "residential": "geodata/residential-listings.json",
    "transit": "geodata/transit-overlay.json",
    "roads": "geodata/road-overlay.json",
}


class SourceError(ValueError):
    """The source directory cannot be used."""


@dataclass(slots=True)
class Source:
    transactions: list[Row]
    signals: Row
    amenities: list[Row]
    residential: list[Row]
    transit: Row
    roads: Row
    as_of: str | None
    digest: str
    revision: str | None


def _read(root: Path, relative: str) -> bytes:
    for path in (root / relative, root / f"{relative}.gz"):
        if path.is_file():
            return path.read_bytes()
    raise SourceError(f"missing source file: {root / relative}[.gz]")


def active_datasets(root: Path) -> Path:
    """The datasets directory itself, or the active one of a whole export."""
    manifest = root / "manifest.json"
    if not manifest.is_file():
        return root
    paths = [Path(d["path"]) for d in json.loads(manifest.read_text())["datasets"].values()]
    found = {
        Path(*p.parts[: p.parts.index("datasets") + 1]) for p in paths if "datasets" in p.parts
    }
    if len(found) != 1:
        raise SourceError(f"{manifest} names {len(found)} dataset directories instead of one")
    return root / found.pop()


def load_source(root: Path) -> Source:
    root = active_datasets(root)
    digest = hashlib.sha256()
    data: dict[str, Any] = {}
    for key, relative in FILES.items():
        raw = _read(root, relative)
        text = gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
        digest.update(f"{key}:{hashlib.sha256(text).hexdigest()};".encode())
        data[key] = json.loads(text)
    revision = next((p.name for p in (root, *root.parents) if p.name.startswith("rev-")), None)
    return Source(
        transactions=data["transactions"]["items"],
        signals=data["signals"],
        amenities=data["amenities"]["items"],
        residential=data["residential"]["items"],
        transit=data["transit"],
        roads=data["roads"],
        as_of=data["amenities"].get("as_of") or data["transit"].get("as_of"),
        digest=digest.hexdigest(),
        revision=revision,
    )


def most_common(values: Counter[str]) -> str:
    return min(values, key=lambda k: (-values[k], k)) if values else ""
