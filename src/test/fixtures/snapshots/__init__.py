"""SnapshotLoader: load HTML/JSON fixture files from per-source snapshot directories.

Each source has its own subdirectory under ``src/test/fixtures/snapshots/<source>/``.
An optional ``_metadata.json`` sidecar in each source directory records provenance
information (capture date, URL, etc.).

Usage::

    loader = SnapshotLoader()
    html = loader.load_text("propertyguru", "search_page_1.html")
    data = loader.load_json("ura", "rental_transactions.json")
    meta = loader.metadata("propertyguru")
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# Root of the snapshots directory (same directory as this file)
_SNAPSHOTS_ROOT = Path(__file__).parent


class SnapshotLoader:
    """Utility for loading snapshot fixture files from per-source directories.

    Each source's fixtures live under ``<snapshots_root>/<source>/``.  A
    special ``_metadata.json`` sidecar in each source directory can hold
    provenance data (capture date, source URL, etc.).

    Args:
        root: Override the snapshot root directory.  Defaults to the
            ``snapshots/`` directory that contains this module.
    """

    def __init__(self, root: Path | None = None) -> None:
        self._root = root if root is not None else _SNAPSHOTS_ROOT

    def _source_dir(self, source: str) -> Path:
        return self._root / source

    def load_text(self, source: str, filename: str) -> str:
        """Load a text (HTML/plain-text) fixture file.

        Args:
            source: Source subdirectory name (e.g. ``"propertyguru"``).
            filename: Filename within the source directory.

        Returns:
            File contents as a string.

        Raises:
            FileNotFoundError: If the file does not exist.
        """
        path = self._source_dir(source) / filename
        if not path.exists():
            raise FileNotFoundError(
                f"Snapshot fixture not found: {path}"
            )
        return path.read_text(encoding="utf-8")

    def load_json(self, source: str, filename: str) -> Any:
        """Load and parse a JSON fixture file.

        Args:
            source: Source subdirectory name.
            filename: Filename within the source directory.

        Returns:
            Parsed JSON value (dict, list, etc.).

        Raises:
            FileNotFoundError: If the file does not exist.
            json.JSONDecodeError: If the file is not valid JSON.
        """
        text = self.load_text(source, filename)
        return json.loads(text)

    def metadata(self, source: str) -> dict[str, Any]:
        """Load the ``_metadata.json`` sidecar for a source directory.

        Args:
            source: Source subdirectory name.

        Returns:
            Parsed metadata dict.

        Raises:
            FileNotFoundError: If ``_metadata.json`` does not exist.
            json.JSONDecodeError: If ``_metadata.json`` is not valid JSON.
        """
        result = self.load_json(source, "_metadata.json")
        if not isinstance(result, dict):
            raise json.JSONDecodeError(
                "_metadata.json must be a JSON object", doc="", pos=0
            )
        return result
