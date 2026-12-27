from __future__ import annotations

import json
from pathlib import Path

import pytest

from main.public_export import contracts as contract_module
from main.public_export.contract_governance import build_backend_contract_snapshot
from main.public_export.contracts import (
    ALL_EXPORT_DATASET_KEYS,
    StaticExportContractDefinition,
    get_static_export_contract,
    is_valid_contract_version_transition,
    resolve_static_export_contract,
    static_export_contract_manifest_metadata,
)


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def test_static_export_contract_definitions_cover_all_dataset_keys() -> None:
    for dataset_key in ALL_EXPORT_DATASET_KEYS:
        metadata = static_export_contract_manifest_metadata(dataset_key)
        assert metadata["contract_id"].startswith("static-public/")
        assert metadata["contract_version"].count(".") == 2
        assert metadata["id"] == metadata["contract_id"]
        assert metadata["version"] == metadata["contract_version"]


def test_gzip_only_bootstrap_contract_has_breaking_version_increment() -> None:
    metadata = static_export_contract_manifest_metadata("heatmap_bootstrap")

    assert metadata["contract_version"] == "2.0.0"


def test_static_export_contract_resolution_is_deterministic_from_manifest_metadata() -> None:
    for dataset_key in ALL_EXPORT_DATASET_KEYS:
        metadata = static_export_contract_manifest_metadata(dataset_key)
        resolved = resolve_static_export_contract(
            contract_id=metadata["contract_id"],
            contract_version=metadata["contract_version"],
        )
        assert resolved == get_static_export_contract(dataset_key)


def test_static_export_contract_resolution_supports_mixed_dataset_versions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    heatmap = get_static_export_contract("heatmap")
    patched = dict(contract_module._STATIC_EXPORT_CONTRACTS)
    patched["heatmap_sale"] = StaticExportContractDefinition(
        contract_id=heatmap.contract_id,
        version="1.1.0",
        model=heatmap.model,
    )
    monkeypatch.setattr(contract_module, "_STATIC_EXPORT_CONTRACTS", patched)
    contract_module._contracts_by_metadata.cache_clear()
    try:
        base = resolve_static_export_contract(
            contract_id=heatmap.contract_id,
            contract_version="1.0.0",
        )
        upgraded = resolve_static_export_contract(
            contract_id=heatmap.contract_id,
            contract_version="1.1.0",
        )
        assert base.model is upgraded.model
        assert (
            static_export_contract_manifest_metadata("heatmap_sale")["contract_version"]
            == "1.1.0"
        )
    finally:
        contract_module._contracts_by_metadata.cache_clear()


def test_static_export_contract_resolution_rejects_ambiguous_metadata_mapping(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    heatmap = get_static_export_contract("heatmap")
    amenities = get_static_export_contract("amenities")
    patched = dict(contract_module._STATIC_EXPORT_CONTRACTS)
    patched["heatmap_sale"] = StaticExportContractDefinition(
        contract_id=heatmap.contract_id,
        version=heatmap.version,
        model=amenities.model,
    )
    monkeypatch.setattr(contract_module, "_STATIC_EXPORT_CONTRACTS", patched)
    contract_module._contracts_by_metadata.cache_clear()
    try:
        with pytest.raises(ValueError, match="Ambiguous static export contract definition"):
            resolve_static_export_contract(
                contract_id=heatmap.contract_id,
                contract_version=heatmap.version,
            )
    finally:
        contract_module._contracts_by_metadata.cache_clear()


def test_static_export_contract_version_transition_policy() -> None:
    assert is_valid_contract_version_transition(
        previous_version="1.0.0",
        next_version="2.0.0",
        change_kind="breaking",
    )
    assert not is_valid_contract_version_transition(
        previous_version="1.0.0",
        next_version="1.1.0",
        change_kind="breaking",
    )
    assert is_valid_contract_version_transition(
        previous_version="1.0.0",
        next_version="1.0.1",
        change_kind="non_breaking",
    )
    assert is_valid_contract_version_transition(
        previous_version="1.0.0",
        next_version="1.1.0",
        change_kind="non_breaking",
    )
    assert not is_valid_contract_version_transition(
        previous_version="1.0.0",
        next_version="2.0.0",
        change_kind="non_breaking",
    )
    assert not is_valid_contract_version_transition(
        previous_version="1.1.0",
        next_version="1.0.5",
        change_kind="non_breaking",
    )


def test_backend_static_export_contract_snapshot_is_current() -> None:
    target = (
        _repo_root()
        / "src"
        / "main"
        / "public_export"
        / "static_export_contract_snapshot.json"
    )
    recorded = json.loads(target.read_text(encoding="utf-8"))
    assert recorded == build_backend_contract_snapshot()
