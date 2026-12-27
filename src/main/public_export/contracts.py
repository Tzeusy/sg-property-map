from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from main.application.queries.geodata import (
    AmenitiesResponse,
    RoadOverlayResponse,
    TransitOverlayResponse,
)
from main.application.queries.transactions import TransactionHeatmapResponse
from main.application.queries.transport_style import TransportStyleContractResponse

ExportDatasetKey = Literal[
    "accessibility_signals",
    "heatmap",
    "heatmap_sale",
    "heatmap_rental",
    "heatmap_price_sale",
    "heatmap_price_rental",
    "heatmap_accessibility",
    "heatmap_accessibility_sale",
    "heatmap_accessibility_rental",
    "heatmap_filterable_sale",
    "heatmap_filterable_rental",
    "heatmap_bootstrap",
    "amenities",
    "residential_listings",
    "road_overlay",
    "transit_overlay",
    "transport_style",
    "geodata_freshness",
    "transactions_browsable",
]

ALL_EXPORT_DATASET_KEYS: tuple[ExportDatasetKey, ...] = (
    "accessibility_signals",
    "heatmap",
    "heatmap_sale",
    "heatmap_rental",
    "heatmap_price_sale",
    "heatmap_price_rental",
    "heatmap_accessibility",
    "heatmap_accessibility_sale",
    "heatmap_accessibility_rental",
    "heatmap_filterable_sale",
    "heatmap_filterable_rental",
    "heatmap_bootstrap",
    "amenities",
    "residential_listings",
    "road_overlay",
    "transit_overlay",
    "transport_style",
    "geodata_freshness",
    "transactions_browsable",
)

STATIC_EXPORT_CONTRACT_VERSIONING_POLICY = "semver"
ContractChangeKind = Literal["breaking", "non_breaking"]


class GeodataFreshnessItemContract(BaseModel):
    family: str
    cadence_bucket: str
    source_name: str
    fetched_at: str | None
    published_at: str | None
    freshness_state: str
    active_alerts: list[str]
    last_error: str | None


class GeodataFreshnessDatasetContract(BaseModel):
    items: list[GeodataFreshnessItemContract]
    total: int


class ResidentialListingRecordContract(BaseModel):
    property_id: int
    canonical_name: str
    address: str | None
    lat: float
    lon: float
    district: int | None
    property_class: str | None
    tenure: str | None
    lease_commence_year: int | None
    lease_total_years: int | None


class ResidentialListingsDatasetContract(BaseModel):
    items: list[ResidentialListingRecordContract]
    total: int


class AccessibilitySignalRecordContract(BaseModel):
    project: str
    project_key: str
    lat: float
    lon: float
    signals: dict[str, float]


class AccessibilityDimensionMetadataContract(BaseModel):
    code: str
    display_name: str
    hidden_by_default: bool = False
    tooltip: str | None = None


class AccessibilitySignalsDatasetContract(BaseModel):
    items: list[AccessibilitySignalRecordContract]
    total: int
    dimensions: list[str]
    dimension_metadata: list[AccessibilityDimensionMetadataContract] = []


PropertyClass = Literal["private", "hdb", "landed", "other"]
HeatmapFilterableDatasetScope = Literal["sale", "rental"]


class HeatmapFilterableRecordContract(BaseModel):
    transaction_id: int
    project: str
    project_key: str
    contract_date: str | None
    property_class: PropertyClass
    room_count_source_text: str
    size_sqft: float | None
    dataset_scope: HeatmapFilterableDatasetScope
    lat: float
    lon: float
    psf_signal: float
    price_sgd: float | None
    rent_sgd: float | None
    lease_total_years: int | None


class HeatmapFilterableDatasetContract(BaseModel):
    items: list[HeatmapFilterableRecordContract]
    total: int


class HeatmapBootstrapChunkArtifactContract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1)
    bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    content_encoding: Literal["gzip"]


class HeatmapBootstrapChunkArtifactsContract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gzip: HeatmapBootstrapChunkArtifactContract


class HeatmapBootstrapChunkContract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_key: str
    dataset_scope: HeatmapFilterableDatasetScope
    partition: dict[str, str]
    record_count: int = Field(ge=0)
    artifacts: HeatmapBootstrapChunkArtifactsContract


class HeatmapBootstrapScopeMetadataContract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset_scope: HeatmapFilterableDatasetScope
    record_count: int = Field(ge=0)
    chunk_keys: list[str]
    scale: dict[str, float | int] | None = None


class HeatmapBootstrapBudgetContract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_chunk_bytes: int = Field(gt=0)
    max_startup_bytes: int = Field(gt=0)


class HeatmapBootstrapIndexContract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1]
    chunks: list[HeatmapBootstrapChunkContract]
    scopes: dict[HeatmapFilterableDatasetScope, HeatmapBootstrapScopeMetadataContract]
    budgets: HeatmapBootstrapBudgetContract


class TransactionsBrowsableRecordContract(BaseModel):
    transaction_id: int
    project: str
    address: str | None
    size_sqft: float | None
    property_type: str
    price_sgd: float | None
    rent_sgd: float | None
    psf: float | None
    contract_date: str | None
    tenure: str | None
    floor_level: str | None
    hdb_flat_type: str | None = None
    district: str | None
    property_id: int | None
    lat: float | None
    lon: float | None
    housing_segment: str | None
    source: str


class TransactionsBrowsableDatasetContract(BaseModel):
    items: list[TransactionsBrowsableRecordContract]
    total: int


@dataclass(frozen=True, slots=True)
class StaticExportContractDefinition:
    contract_id: str
    version: str
    model: type[BaseModel]


_TRANSACTIONS_BROWSABLE_CONTRACT = StaticExportContractDefinition(
    contract_id="static-public/transactions-browsable",
    version="1.0.0",
    model=TransactionsBrowsableDatasetContract,
)

_HEATMAP_CONTRACT = StaticExportContractDefinition(
    contract_id="static-public/transactions-heatmap",
    version="1.0.0",
    model=TransactionHeatmapResponse,
)
_HEATMAP_FILTERABLE_CONTRACT = StaticExportContractDefinition(
    contract_id="static-public/transactions-heatmap-filterable",
    version="1.0.0",
    model=HeatmapFilterableDatasetContract,
)
_HEATMAP_BOOTSTRAP_CONTRACT = StaticExportContractDefinition(
    contract_id="static-public/transactions-heatmap-bootstrap-index",
    version="2.0.0",
    model=HeatmapBootstrapIndexContract,
)

_ACCESSIBILITY_SIGNALS_CONTRACT = StaticExportContractDefinition(
    contract_id="static-public/accessibility-signals",
    version="1.0.0",
    model=AccessibilitySignalsDatasetContract,
)

_STATIC_EXPORT_CONTRACTS: dict[ExportDatasetKey, StaticExportContractDefinition] = {
    "accessibility_signals": _ACCESSIBILITY_SIGNALS_CONTRACT,
    "heatmap": _HEATMAP_CONTRACT,
    "heatmap_sale": _HEATMAP_CONTRACT,
    "heatmap_rental": _HEATMAP_CONTRACT,
    "heatmap_price_sale": _HEATMAP_CONTRACT,
    "heatmap_price_rental": _HEATMAP_CONTRACT,
    "heatmap_accessibility": _HEATMAP_CONTRACT,
    "heatmap_accessibility_sale": _HEATMAP_CONTRACT,
    "heatmap_accessibility_rental": _HEATMAP_CONTRACT,
    "heatmap_filterable_sale": _HEATMAP_FILTERABLE_CONTRACT,
    "heatmap_filterable_rental": _HEATMAP_FILTERABLE_CONTRACT,
    "heatmap_bootstrap": _HEATMAP_BOOTSTRAP_CONTRACT,
    "amenities": StaticExportContractDefinition(
        contract_id="static-public/geo-amenities",
        version="1.0.0",
        model=AmenitiesResponse,
    ),
    "residential_listings": StaticExportContractDefinition(
        contract_id="static-public/geo-residential-listings",
        version="1.0.0",
        model=ResidentialListingsDatasetContract,
    ),
    "road_overlay": StaticExportContractDefinition(
        contract_id="static-public/geo-road-overlay",
        version="1.0.0",
        model=RoadOverlayResponse,
    ),
    "transit_overlay": StaticExportContractDefinition(
        contract_id="static-public/geo-transit-overlay",
        version="1.0.0",
        model=TransitOverlayResponse,
    ),
    "transport_style": StaticExportContractDefinition(
        contract_id="static-public/geo-transport-style",
        version="1.0.0",
        model=TransportStyleContractResponse,
    ),
    "geodata_freshness": StaticExportContractDefinition(
        contract_id="static-public/geo-freshness",
        version="1.0.0",
        model=GeodataFreshnessDatasetContract,
    ),
    "transactions_browsable": _TRANSACTIONS_BROWSABLE_CONTRACT,
}


def get_static_export_contract(dataset_key: ExportDatasetKey) -> StaticExportContractDefinition:
    return _STATIC_EXPORT_CONTRACTS[dataset_key]


@lru_cache
def _contracts_by_metadata() -> dict[tuple[str, str], StaticExportContractDefinition]:
    contracts: dict[tuple[str, str], StaticExportContractDefinition] = {}
    for definition in _STATIC_EXPORT_CONTRACTS.values():
        key = (definition.contract_id, definition.version)
        existing = contracts.get(key)
        if existing is not None and existing != definition:
            msg = (
                "Ambiguous static export contract definition for "
                f"contract_id={definition.contract_id!r}, version={definition.version!r}"
            )
            raise ValueError(msg)
        contracts[key] = definition
    return contracts


def resolve_static_export_contract(
    *,
    contract_id: str,
    contract_version: str,
) -> StaticExportContractDefinition:
    try:
        return _contracts_by_metadata()[(contract_id, contract_version)]
    except KeyError as exc:
        msg = (
            "Unknown static export contract metadata: "
            f"contract_id={contract_id!r}, contract_version={contract_version!r}"
        )
        raise ValueError(msg) from exc


def static_export_contract_manifest_metadata(dataset_key: ExportDatasetKey) -> dict[str, str]:
    contract = get_static_export_contract(dataset_key)
    return {
        "contract_id": contract.contract_id,
        "contract_version": contract.version,
        "id": contract.contract_id,
        "version": contract.version,
    }


def parse_static_export_contract_semver(version: str) -> tuple[int, int, int]:
    major, minor, patch = version.split(".")
    return int(major), int(minor), int(patch)


def is_valid_contract_version_transition(
    *,
    previous_version: str,
    next_version: str,
    change_kind: ContractChangeKind,
) -> bool:
    previous = parse_static_export_contract_semver(previous_version)
    candidate = parse_static_export_contract_semver(next_version)
    if candidate <= previous:
        return False
    if change_kind == "breaking":
        return candidate[0] > previous[0]
    return candidate[0] == previous[0]


def validate_static_export_payload_for_contract(
    *,
    contract_id: str,
    contract_version: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    contract = resolve_static_export_contract(
        contract_id=contract_id,
        contract_version=contract_version,
    )
    validated = contract.model.model_validate(payload)
    return validated.model_dump(mode="json")


def validate_static_export_payload(
    dataset_key: ExportDatasetKey,
    payload: dict[str, Any],
) -> dict[str, Any]:
    contract = get_static_export_contract(dataset_key)
    return validate_static_export_payload_for_contract(
        contract_id=contract.contract_id,
        contract_version=contract.version,
        payload=payload,
    )
