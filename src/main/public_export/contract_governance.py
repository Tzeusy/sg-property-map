from __future__ import annotations

import hashlib
import json
from typing import Any

from main.public_export.contracts import (
    ALL_EXPORT_DATASET_KEYS,
    STATIC_EXPORT_CONTRACT_VERSIONING_POLICY,
    get_static_export_contract,
)


def _hash_schema(schema: dict[str, Any]) -> str:
    rendered = json.dumps(schema, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(rendered.encode("utf-8")).hexdigest()


def build_backend_contract_snapshot() -> dict[str, Any]:
    datasets: dict[str, Any] = {}
    for dataset_key in ALL_EXPORT_DATASET_KEYS:
        contract = get_static_export_contract(dataset_key)
        schema = contract.model.model_json_schema()
        datasets[dataset_key] = {
            "contract_id": contract.contract_id,
            "contract_version": contract.version,
            "contract": {"id": contract.contract_id, "version": contract.version},
            "schema_sha256": _hash_schema(schema),
        }
    return {
        "versioning_policy": STATIC_EXPORT_CONTRACT_VERSIONING_POLICY,
        "datasets": datasets,
    }
