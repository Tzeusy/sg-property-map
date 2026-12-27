"""Tests for HDB source registry and schema-contract validation."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from main.db.init import seed_sources
from main.models.source import Source
from main.services.hdb_source_registry import (
    HDB_RENTAL_DATASET_ID,
    HDB_RENTAL_SOURCE_KEY,
    HDB_RESALE_DATASET_ID,
    HDB_RESALE_SOURCE_KEY,
    HDB_SCHEMA_DRIFT_SIGNAL,
    HdbSchemaContractError,
    enforce_hdb_schema_contract,
    load_hdb_source_definitions,
    validate_hdb_schema_contract,
)


def _sample_sources_config(*, include_source_identifier: bool = True) -> dict[str, dict[str, Any]]:
    rental: dict[str, Any] = {
        "name": "HDB Rental",
        "type": "government",
        "compliance_mode": "api",
        "collection_strategy": "http",
        "base_url": "https://data.gov.sg",
        "rate_limit_rpm": 60,
        "dataset_id": HDB_RENTAL_DATASET_ID,
        "dataset_family": "rental",
        "extraction_method": "datastore_search",
        "refresh_cadence": "monthly",
        "license": {
            "name": "Singapore Open Data Licence",
            "url": "https://data.gov.sg/open-data-licence",
        },
        "required_columns": [
            "rent_approval_date",
            "town",
            "block",
            "street_name",
            "flat_type",
            "monthly_rent",
        ],
    }
    resale: dict[str, Any] = {
        "name": "HDB Resale",
        "type": "government",
        "compliance_mode": "api",
        "collection_strategy": "http",
        "base_url": "https://data.gov.sg",
        "rate_limit_rpm": 60,
        "dataset_id": HDB_RESALE_DATASET_ID,
        "dataset_family": "resale",
        "extraction_method": "datastore_search",
        "refresh_cadence": "monthly",
        "license": {
            "name": "Singapore Open Data Licence",
            "url": "https://data.gov.sg/open-data-licence",
        },
        "required_columns": [
            "month",
            "town",
            "flat_type",
            "block",
            "street_name",
            "storey_range",
            "floor_area_sqm",
            "flat_model",
            "lease_commence_date",
            "remaining_lease",
            "resale_price",
        ],
    }
    if include_source_identifier:
        rental["source_identifier"] = f"hdb-public-housing:{HDB_RENTAL_DATASET_ID}"
        resale["source_identifier"] = f"hdb-public-housing:{HDB_RESALE_DATASET_ID}"

    return {
        HDB_RENTAL_SOURCE_KEY: rental,
        HDB_RESALE_SOURCE_KEY: resale,
    }


def test_load_hdb_source_definitions_success() -> None:
    registry = load_hdb_source_definitions(_sample_sources_config())

    assert set(registry) == {HDB_RENTAL_SOURCE_KEY, HDB_RESALE_SOURCE_KEY}
    rental = registry[HDB_RENTAL_SOURCE_KEY]
    resale = registry[HDB_RESALE_SOURCE_KEY]

    assert rental.dataset_id == HDB_RENTAL_DATASET_ID
    assert rental.dataset_family == "rental"
    assert rental.source_identifier == f"hdb-public-housing:{HDB_RENTAL_DATASET_ID}"
    assert "monthly_rent" in rental.required_columns

    assert resale.dataset_id == HDB_RESALE_DATASET_ID
    assert resale.dataset_family == "resale"
    assert resale.source_identifier == f"hdb-public-housing:{HDB_RESALE_DATASET_ID}"
    assert "resale_price" in resale.required_columns


def test_load_hdb_source_definitions_generates_deterministic_source_identifier() -> None:
    registry = load_hdb_source_definitions(
        _sample_sources_config(include_source_identifier=False)
    )

    assert (
        registry[HDB_RENTAL_SOURCE_KEY].source_identifier
        == f"hdb-public-housing:{HDB_RENTAL_DATASET_ID}"
    )
    assert (
        registry[HDB_RESALE_SOURCE_KEY].source_identifier
        == f"hdb-public-housing:{HDB_RESALE_DATASET_ID}"
    )


def test_load_hdb_source_definitions_missing_required_source_raises() -> None:
    sources = _sample_sources_config()
    sources.pop(HDB_RESALE_SOURCE_KEY)

    with pytest.raises(ValueError, match=HDB_RESALE_SOURCE_KEY):
        load_hdb_source_definitions(sources)


def test_validate_hdb_schema_contract_success() -> None:
    rental_source = load_hdb_source_definitions(_sample_sources_config())[HDB_RENTAL_SOURCE_KEY]
    rows = [{
        "rent_approval_date": "2025-12",
        "town": "QUEENSTOWN",
        "block": "1",
        "street_name": "COMMONWEALTH AVE",
        "flat_type": "3 ROOM",
        "monthly_rent": "3200",
        "ignored_extra": "ok",
    }]

    validation = validate_hdb_schema_contract(source=rental_source, rows=rows)
    assert validation.status == "ok"
    assert validation.signal is None
    assert validation.missing_columns == ()


def test_validate_hdb_schema_contract_missing_columns_marks_degraded() -> None:
    resale_source = load_hdb_source_definitions(_sample_sources_config())[HDB_RESALE_SOURCE_KEY]
    rows = [{
        "month": "2026-01",
        "town": "KALLANG/WHAMPOA",
        "flat_type": "4 ROOM",
        "block": "123",
        "street_name": "BENDMEER RD",
    }]

    validation = validate_hdb_schema_contract(source=resale_source, rows=rows)
    assert validation.status == "degraded"
    assert validation.signal == HDB_SCHEMA_DRIFT_SIGNAL
    assert "resale_price" in validation.missing_columns
    assert "floor_area_sqm" in validation.missing_columns


def test_enforce_hdb_schema_contract_raises_schema_contract_error() -> None:
    rental_source = load_hdb_source_definitions(_sample_sources_config())[HDB_RENTAL_SOURCE_KEY]
    rows = [{"town": "TAMPINES"}]

    with pytest.raises(HdbSchemaContractError) as err:
        enforce_hdb_schema_contract(source=rental_source, rows=rows)

    assert err.value.status == "degraded"
    assert err.value.signal == HDB_SCHEMA_DRIFT_SIGNAL
    assert "monthly_rent" in err.value.missing_columns
    assert err.value.to_status_payload() == {
        "status": "degraded",
        "signal": HDB_SCHEMA_DRIFT_SIGNAL,
        "dataset_id": HDB_RENTAL_DATASET_ID,
        "source_identifier": f"hdb-public-housing:{HDB_RENTAL_DATASET_ID}",
        "missing_columns": list(err.value.missing_columns),
    }


@pytest.mark.asyncio
async def test_seed_sources_persists_hdb_source_metadata(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sources_config = _sample_sources_config()
    settings = SimpleNamespace(sources_config=sources_config)
    monkeypatch.setattr("main.config.settings.get_settings", lambda: settings)

    await seed_sources(db_session)
    await db_session.flush()

    dataset_ids = [HDB_RENTAL_DATASET_ID, HDB_RESALE_DATASET_ID]
    first_rows = list(
        (await db_session.execute(
            select(Source)
            .where(Source.dataset_id.in_(dataset_ids))
            .order_by(Source.dataset_id.asc())
        )).scalars().all()
    )

    assert len(first_rows) == 2
    first_by_dataset = {row.dataset_id: row for row in first_rows}

    rental = first_by_dataset[HDB_RENTAL_DATASET_ID]
    resale = first_by_dataset[HDB_RESALE_DATASET_ID]

    assert rental.source_identifier == f"hdb-public-housing:{HDB_RENTAL_DATASET_ID}"
    assert rental.dataset_family == "rental"
    assert rental.extraction_method == "datastore_search"
    assert rental.refresh_cadence == "monthly"
    assert rental.license_name == "Singapore Open Data Licence"
    assert rental.license_url == "https://data.gov.sg/open-data-licence"

    assert resale.source_identifier == f"hdb-public-housing:{HDB_RESALE_DATASET_ID}"
    assert resale.dataset_family == "resale"
    assert resale.extraction_method == "datastore_search"
    assert resale.refresh_cadence == "monthly"
    assert resale.license_name == "Singapore Open Data Licence"
    assert resale.license_url == "https://data.gov.sg/open-data-licence"

    # Re-run seeding to confirm deterministic source identifiers are stable.
    await seed_sources(db_session)
    await db_session.flush()
    second_rows = list(
        (await db_session.execute(
            select(Source)
            .where(Source.dataset_id.in_(dataset_ids))
            .order_by(Source.dataset_id.asc())
        )).scalars().all()
    )
    assert len(second_rows) == 2
    second_by_dataset = {row.dataset_id: row for row in second_rows}
    assert (
        second_by_dataset[HDB_RENTAL_DATASET_ID].source_identifier
        == rental.source_identifier
    )
    assert (
        second_by_dataset[HDB_RESALE_DATASET_ID].source_identifier
        == resale.source_identifier
    )
