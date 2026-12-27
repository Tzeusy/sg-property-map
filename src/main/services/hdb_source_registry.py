"""HDB source registry loading and schema-contract validation."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, TypedDict

HdbDatasetFamily = Literal["rental", "resale"]
HdbContractStatus = Literal["ok", "degraded"]

HDB_RENTAL_SOURCE_KEY = "hdb_rental"
HDB_RESALE_SOURCE_KEY = "hdb_resale"
HDB_RENTAL_DATASET_ID = "d_c9f57187485a850908655db0e8cfe651"
HDB_RESALE_DATASET_ID = "d_8b84c4ee58e3cfc0ece0d773c8ca6abc"
HDB_SCHEMA_DRIFT_SIGNAL = "schema_drift"
HDB_DEGRADED_STATUS = "degraded"

_EXPECTED_SOURCE_DETAILS: dict[str, tuple[HdbDatasetFamily, str]] = {
    HDB_RENTAL_SOURCE_KEY: ("rental", HDB_RENTAL_DATASET_ID),
    HDB_RESALE_SOURCE_KEY: ("resale", HDB_RESALE_DATASET_ID),
}


@dataclass(slots=True, frozen=True)
class HdbSourceDefinition:
    """Machine-resolvable source definition for one HDB dataset."""

    source_key: str
    source_name: str
    source_identifier: str
    dataset_id: str
    dataset_family: HdbDatasetFamily
    extraction_method: str
    refresh_cadence: str
    license_name: str
    license_url: str | None
    required_columns: tuple[str, ...]


@dataclass(slots=True, frozen=True)
class HdbSchemaContractValidation:
    """Result of required-column validation for one payload."""

    source_identifier: str
    dataset_id: str
    status: HdbContractStatus
    signal: str | None
    missing_columns: tuple[str, ...]

    @property
    def is_degraded(self) -> bool:
        return self.status == HDB_DEGRADED_STATUS


class HdbSchemaContractError(RuntimeError):
    """Raised when an HDB dataset payload violates required-column contract."""

    def __init__(
        self,
        *,
        source_identifier: str,
        dataset_id: str,
        missing_columns: Sequence[str],
    ) -> None:
        missing = tuple(sorted(set(missing_columns)))
        self.source_identifier = source_identifier
        self.dataset_id = dataset_id
        self.status = HDB_DEGRADED_STATUS
        self.signal = HDB_SCHEMA_DRIFT_SIGNAL
        self.missing_columns = missing
        message = (
            f"HDB schema contract failed for dataset {dataset_id} "
            f"(source_identifier={source_identifier}). Missing required columns: "
            f"{', '.join(missing)}"
        )
        super().__init__(message)

    def to_status_payload(self) -> HdbSchemaDriftPayload:
        """Return structured schema-drift metadata for status persistence/logging."""
        return HdbSchemaDriftPayload(
            status=self.status,
            signal=self.signal,
            dataset_id=self.dataset_id,
            source_identifier=self.source_identifier,
            missing_columns=list(self.missing_columns),
        )


class HdbSchemaDriftPayload(TypedDict):
    """Structured payload emitted when HDB required columns drift."""

    status: HdbContractStatus
    signal: str
    dataset_id: str
    source_identifier: str
    missing_columns: list[str]


def load_hdb_source_definitions(
    sources_config: Mapping[str, Any],
) -> dict[str, HdbSourceDefinition]:
    """Load and validate HDB source definitions from sources config."""
    parsed: dict[str, HdbSourceDefinition] = {}
    for source_key, (expected_family, expected_dataset_id) in _EXPECTED_SOURCE_DETAILS.items():
        raw = sources_config.get(source_key)
        if not isinstance(raw, Mapping):
            raise ValueError(f"Missing required HDB source config entry: {source_key}")

        source_name = _require_str(raw, "name", source_key)
        dataset_id = _require_str(raw, "dataset_id", source_key)
        if dataset_id != expected_dataset_id:
            raise ValueError(
                f"HDB source '{source_key}' has unexpected dataset_id '{dataset_id}' "
                f"(expected '{expected_dataset_id}')"
            )

        dataset_family = _require_str(raw, "dataset_family", source_key)
        if dataset_family != expected_family:
            raise ValueError(
                f"HDB source '{source_key}' has unexpected dataset_family '{dataset_family}' "
                f"(expected '{expected_family}')"
            )
        typed_dataset_family: HdbDatasetFamily = expected_family

        source_identifier = _optional_str(raw.get("source_identifier"))
        if not source_identifier:
            source_identifier = _default_source_identifier(dataset_id)
        extraction_method = _require_str(raw, "extraction_method", source_key)
        refresh_cadence = _require_str(raw, "refresh_cadence", source_key)
        license_name, license_url = _parse_license(raw, source_key)
        required_columns = _parse_required_columns(raw, source_key)

        parsed[source_key] = HdbSourceDefinition(
            source_key=source_key,
            source_name=source_name,
            source_identifier=source_identifier,
            dataset_id=dataset_id,
            dataset_family=typed_dataset_family,
            extraction_method=extraction_method,
            refresh_cadence=refresh_cadence,
            license_name=license_name,
            license_url=license_url,
            required_columns=required_columns,
        )
    return parsed


def validate_hdb_schema_contract(
    *,
    source: HdbSourceDefinition,
    rows: Sequence[Mapping[str, Any]],
) -> HdbSchemaContractValidation:
    """Validate required columns for one HDB dataset payload."""
    observed_columns: set[str] = set()
    for row in rows:
        observed_columns.update(str(column).strip() for column in row if str(column).strip())

    missing_columns = tuple(
        sorted(column for column in source.required_columns if column not in observed_columns)
    )
    if missing_columns:
        return HdbSchemaContractValidation(
            source_identifier=source.source_identifier,
            dataset_id=source.dataset_id,
            status=HDB_DEGRADED_STATUS,
            signal=HDB_SCHEMA_DRIFT_SIGNAL,
            missing_columns=missing_columns,
        )

    return HdbSchemaContractValidation(
        source_identifier=source.source_identifier,
        dataset_id=source.dataset_id,
        status="ok",
        signal=None,
        missing_columns=(),
    )


def enforce_hdb_schema_contract(
    *,
    source: HdbSourceDefinition,
    rows: Sequence[Mapping[str, Any]],
) -> None:
    """Raise a schema-contract error when required columns are missing."""
    validation = validate_hdb_schema_contract(source=source, rows=rows)
    if validation.is_degraded:
        raise HdbSchemaContractError(
            source_identifier=validation.source_identifier,
            dataset_id=validation.dataset_id,
            missing_columns=validation.missing_columns,
        )


def _require_str(raw: Mapping[str, Any], field: str, source_key: str) -> str:
    value = _optional_str(raw.get(field))
    if value is None:
        raise ValueError(f"HDB source '{source_key}' is missing required field '{field}'")
    return value


def _optional_str(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip()
    return normalized or None


def _parse_license(raw: Mapping[str, Any], source_key: str) -> tuple[str, str | None]:
    license_raw = raw.get("license")
    if not isinstance(license_raw, Mapping):
        raise ValueError(f"HDB source '{source_key}' is missing required field 'license'")
    name = _require_str(license_raw, "name", source_key)
    url = _optional_str(license_raw.get("url"))
    return (name, url)


def _parse_required_columns(raw: Mapping[str, Any], source_key: str) -> tuple[str, ...]:
    columns_raw = raw.get("required_columns")
    if not isinstance(columns_raw, Sequence) or isinstance(columns_raw, (str, bytes)):
        raise ValueError(
            f"HDB source '{source_key}' must provide a non-empty required_columns list"
        )

    normalized: list[str] = []
    seen: set[str] = set()
    for item in columns_raw:
        column = _optional_str(item)
        if column is None or column in seen:
            continue
        normalized.append(column)
        seen.add(column)

    if not normalized:
        raise ValueError(
            f"HDB source '{source_key}' must provide a non-empty required_columns list"
        )
    return tuple(normalized)


def _default_source_identifier(dataset_id: str) -> str:
    return f"hdb-public-housing:{dataset_id}"
