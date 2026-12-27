"""Unit tests for SnapshotLoader."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import ClassVar

import pytest

from test.fixtures.snapshots import SnapshotLoader

# ---------------------------------------------------------------------------
# SnapshotLoader helpers
# ---------------------------------------------------------------------------


def _write(root: Path, source: str, filename: str, content: str) -> None:
    """Write *content* to ``<root>/<source>/<filename>``."""
    target = root / source / filename
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


# ---------------------------------------------------------------------------
# SnapshotLoader.load_text
# ---------------------------------------------------------------------------


class TestSnapshotLoaderLoadText:
    def test_returns_file_contents(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write(root, "ura", "page1.txt", "hello")
            loader = SnapshotLoader(root=root)

            result = loader.load_text("ura", "page1.txt")

            assert result == "hello"

    def test_preserves_whitespace(self) -> None:
        content = "line1\nline2\n  indented\n"
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write(root, "onemap", "response.txt", content)
            loader = SnapshotLoader(root=root)

            assert loader.load_text("onemap", "response.txt") == content

    def test_missing_file_raises_file_not_found(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            loader = SnapshotLoader(root=Path(tmpdir))
            with pytest.raises(FileNotFoundError):
                loader.load_text("ura", "nonexistent.txt")

    def test_missing_source_dir_raises_file_not_found(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            loader = SnapshotLoader(root=Path(tmpdir))
            with pytest.raises(FileNotFoundError):
                loader.load_text("no_such_source", "page.txt")

    def test_utf8_content_round_trips(self) -> None:
        content = "Singapore — 新加坡 — 싱가포르"
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write(root, "onemap", "result.txt", content)
            loader = SnapshotLoader(root=root)

            assert loader.load_text("onemap", "result.txt") == content


# ---------------------------------------------------------------------------
# SnapshotLoader.load_json
# ---------------------------------------------------------------------------


class TestSnapshotLoaderLoadJson:
    def test_returns_parsed_dict(self) -> None:
        data = {"source": "ura", "count": 3}
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write(root, "ura", "transactions.json", json.dumps(data))
            loader = SnapshotLoader(root=root)

            result = loader.load_json("ura", "transactions.json")

            assert result == data

    def test_returns_parsed_list(self) -> None:
        data = [{"id": 1}, {"id": 2}]
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write(root, "nominatim", "results.json", json.dumps(data))
            loader = SnapshotLoader(root=root)

            result = loader.load_json("nominatim", "results.json")

            assert result == data

    def test_missing_file_raises_file_not_found(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            loader = SnapshotLoader(root=Path(tmpdir))
            with pytest.raises(FileNotFoundError):
                loader.load_json("ura", "missing.json")

    def test_invalid_json_raises_decode_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write(root, "ura", "bad.json", "this is not json {{{")
            loader = SnapshotLoader(root=root)

            with pytest.raises(json.JSONDecodeError):
                loader.load_json("ura", "bad.json")

    def test_empty_json_object(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write(root, "data_gov_sg", "empty.json", "{}")
            loader = SnapshotLoader(root=root)

            assert loader.load_json("data_gov_sg", "empty.json") == {}


# ---------------------------------------------------------------------------
# SnapshotLoader.metadata
# ---------------------------------------------------------------------------


class TestSnapshotLoaderMetadata:
    def test_returns_parsed_metadata(self) -> None:
        meta = {"captured_at": "2026-01-01", "url": "https://example.com"}
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write(root, "ura", "_metadata.json", json.dumps(meta))
            loader = SnapshotLoader(root=root)

            result = loader.metadata("ura")

            assert result == meta

    def test_missing_metadata_raises_file_not_found(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "ura").mkdir()
            loader = SnapshotLoader(root=root)

            with pytest.raises(FileNotFoundError):
                loader.metadata("ura")

    def test_invalid_json_raises_decode_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write(root, "ura", "_metadata.json", "not json")
            loader = SnapshotLoader(root=root)

            with pytest.raises(json.JSONDecodeError):
                loader.metadata("ura")

    def test_non_object_metadata_raises_decode_error(self) -> None:
        """metadata() must return a dict; a JSON array should raise."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write(root, "onemap", "_metadata.json", json.dumps([1, 2, 3]))
            loader = SnapshotLoader(root=root)

            with pytest.raises(json.JSONDecodeError):
                loader.metadata("onemap")


# ---------------------------------------------------------------------------
# SnapshotLoader source subdirectory scaffold
# ---------------------------------------------------------------------------


class TestSnapshotDirectoryScaffold:
    """Verify retained government and geodata snapshot directories exist."""

    EXPECTED_SOURCES: ClassVar[set[str]] = {
        "ura",
        "onemap",
        "data_gov_sg",
        "nominatim",
        "lta_datamall_bus_stops",
        "lta_datamall_bus_routes",
        "lta_datamall_bus_services",
    }

    def test_all_source_dirs_exist(self) -> None:
        snapshots_root = Path(__file__).parent / "fixtures" / "snapshots"
        existing = {p.name for p in snapshots_root.iterdir() if p.is_dir()}
        for source in self.EXPECTED_SOURCES:
            assert source in existing, f"Missing snapshot source dir: {source}"
