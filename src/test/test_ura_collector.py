"""Tests for the URA API collector."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from sqlalchemy import select

from main.collectors.ura import (
    _SQM_TO_SQFT,
    _URA_USER_AGENT,
    PropertyResolver,
    UraApiCollector,
    UraCollectionError,
    UraHostCooldownError,
    normalize_property_type,
    parse_area_bound,
    parse_area_sqft,
    parse_contract_date,
    parse_tenure_lease,
    svy21_to_wgs84,
)
from main.models.property import Property
from main.models.transaction import Transaction
from test.fixtures.snapshots import SnapshotLoader

# ---------------------------------------------------------------------------
# Sample URA API data
# ---------------------------------------------------------------------------

_loader = SnapshotLoader()

_SAMPLE_RAW_TRANSACTION = _loader.load_json("ura", "sample_raw_transaction.json")
_SAMPLE_RAW_RENTAL_TRANSACTION = _loader.load_json("ura", "sample_raw_rental_transaction.json")
_SAMPLE_URA_RESPONSE = _loader.load_json("ura", "sample_ura_response.json")
_SAMPLE_URA_RENTAL_RESPONSE = _loader.load_json("ura", "sample_ura_rental_response.json")


def _mock_response(
    status_code: int = 200,
    json_data: dict | None = None,
) -> httpx.Response:
    """Build a minimal httpx.Response for testing."""
    resp = httpx.Response(
        status_code=status_code,
        json=json_data or {},
        request=httpx.Request("GET", "https://example.com"),
    )
    return resp


# ---------------------------------------------------------------------------
# parse_area_sqft tests
# ---------------------------------------------------------------------------


class TestParseAreaSqft:
    def test_range_converts_to_sqft(self) -> None:
        """A range like '101 - 150' (sqm) should return midpoint in sqft."""
        expected = 125.5 * _SQM_TO_SQFT
        assert parse_area_sqft("101 - 150") == pytest.approx(expected)

    def test_equal_range(self) -> None:
        """A range where both ends are equal should return that value in sqft."""
        assert parse_area_sqft("50 - 50") == pytest.approx(50.0 * _SQM_TO_SQFT)

    def test_single_value(self) -> None:
        """A single numeric value (no range) should be converted to sqft."""
        assert parse_area_sqft("75") == pytest.approx(75.0 * _SQM_TO_SQFT)

    def test_whitespace_handling(self) -> None:
        """Extra whitespace around numbers should be handled."""
        expected = 150.0 * _SQM_TO_SQFT
        assert parse_area_sqft("  100  -  200  ") == pytest.approx(expected)

    def test_invalid_area_raises(self) -> None:
        """Non-numeric area strings should raise ValueError."""
        with pytest.raises(ValueError):
            parse_area_sqft("unknown")


# ---------------------------------------------------------------------------
# parse_contract_date tests
# ---------------------------------------------------------------------------


class TestParseContractDate:
    def test_january_2025(self) -> None:
        """'0125' (MMYY) should parse to January 1, 2025."""
        result = parse_contract_date("0125")
        assert result == datetime(2025, 1, 1, tzinfo=UTC)

    def test_december_2023(self) -> None:
        """'1223' should parse to December 1, 2023."""
        result = parse_contract_date("1223")
        assert result == datetime(2023, 12, 1, tzinfo=UTC)

    def test_february_2024(self) -> None:
        """'0224' should parse to February 1, 2024."""
        result = parse_contract_date("0224")
        assert result == datetime(2024, 2, 1, tzinfo=UTC)

    def test_result_is_utc(self) -> None:
        """Parsed dates should be timezone-aware (UTC)."""
        result = parse_contract_date("0625")
        assert result.tzinfo is UTC

    def test_invalid_length_raises(self) -> None:
        """Strings not exactly 4 characters should raise ValueError."""
        with pytest.raises(ValueError, match="4-character MMYY"):
            parse_contract_date("125")
        with pytest.raises(ValueError, match="4-character MMYY"):
            parse_contract_date("01252")

    def test_invalid_month_raises(self) -> None:
        """Invalid month values should raise ValueError."""
        with pytest.raises(ValueError):
            parse_contract_date("1325")  # Month 13 is invalid


# ---------------------------------------------------------------------------
# normalize_property_type tests
# ---------------------------------------------------------------------------


class TestNormalizePropertyType:
    def test_condominium_to_condo(self) -> None:
        assert normalize_property_type("Condominium") == "condo"

    def test_apartment_to_condo(self) -> None:
        assert normalize_property_type("Apartment") == "condo"

    def test_executive_condominium_to_condo(self) -> None:
        assert normalize_property_type("Executive Condominium") == "condo"

    def test_case_insensitive(self) -> None:
        assert normalize_property_type("CONDOMINIUM") == "condo"
        assert normalize_property_type("apartment") == "condo"

    def test_other_types_preserved(self) -> None:
        assert normalize_property_type("Detached House") == "detached house"

    def test_whitespace_stripped(self) -> None:
        assert normalize_property_type("  Condominium  ") == "condo"


# ---------------------------------------------------------------------------
# parse_tenure_lease tests
# ---------------------------------------------------------------------------


class TestParseTenureLease:
    def test_99_year_lease(self) -> None:
        total, commence = parse_tenure_lease("99 yrs lease commencing from 2013")
        assert total == 99
        assert commence == 2013

    def test_999_year_lease(self) -> None:
        total, commence = parse_tenure_lease("999 yrs lease commencing from 1885")
        assert total == 999
        assert commence == 1885

    def test_freehold_returns_none(self) -> None:
        assert parse_tenure_lease("Freehold") == (None, None)

    def test_empty_string_returns_none(self) -> None:
        assert parse_tenure_lease("") == (None, None)

    def test_case_insensitive(self) -> None:
        total, commence = parse_tenure_lease("99 YRS LEASE COMMENCING FROM 2005")
        assert total == 99
        assert commence == 2005

    def test_single_yr(self) -> None:
        total, commence = parse_tenure_lease("99 yr lease commencing from 2010")
        assert total == 99
        assert commence == 2010


# ---------------------------------------------------------------------------
# UraApiCollector._get_token tests
# ---------------------------------------------------------------------------


class TestGetToken:
    async def test_get_token_success(self) -> None:
        """_get_token should POST to the token endpoint and return the token."""
        collector = UraApiCollector(access_key="test-key-123", max_retries=0)

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.request.return_value = _mock_response(
            json_data={"Result": "abc-token-xyz"},
        )
        collector._client = mock_client

        token = await collector._get_token()

        assert token == "abc-token-xyz"
        mock_client.request.assert_awaited_once()
        # Verify AccessKey header was sent
        call_kwargs = mock_client.request.call_args
        assert call_kwargs.kwargs.get("headers", {}).get("AccessKey") == "test-key-123"

    async def test_get_token_http_error(self) -> None:
        """_get_token should propagate HTTP errors."""
        collector = UraApiCollector(access_key="test-key", max_retries=0)

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.request.return_value = _mock_response(status_code=403)
        collector._client = mock_client

        with pytest.raises(httpx.HTTPStatusError):
            await collector._get_token()


# ---------------------------------------------------------------------------
# UraApiCollector.fetch_transactions tests
# ---------------------------------------------------------------------------


class TestFetchTransactions:
    async def test_fetch_transactions_extracts_records(self) -> None:
        """fetch_transactions should flatten project groups into individual records."""
        collector = UraApiCollector(access_key="test-key", max_retries=0)

        token_response = _mock_response(json_data={"Result": "test-token"})
        data_response = _mock_response(json_data=_SAMPLE_URA_RESPONSE)

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        # First call is POST (token), second is GET (data)
        mock_client.request.side_effect = [token_response, data_response]
        collector._client = mock_client

        transactions = await collector.fetch_transactions(batch=1)

        # The sample response has 1 project group with 2 transactions
        assert len(transactions) == 2
        assert transactions[0]["project"] == "MARINA ONE RESIDENCES"
        assert transactions[0]["street"] == "MARINA WAY"
        assert transactions[0]["price"] == "2100000"
        assert transactions[1]["price"] == "1200000"

    async def test_fetch_transactions_empty_result(self) -> None:
        """An empty Result array should return an empty list."""
        collector = UraApiCollector(access_key="test-key", max_retries=0)

        token_response = _mock_response(json_data={"Result": "test-token"})
        data_response = _mock_response(json_data={"Result": []})

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.request.side_effect = [token_response, data_response]
        collector._client = mock_client

        transactions = await collector.fetch_transactions(batch=1)

        assert transactions == []

    async def test_fetch_rental_transactions_extracts_records(self) -> None:
        """Rental fetch should extract records using the rental payload key."""
        collector = UraApiCollector(access_key="test-key", max_retries=0)

        token_response = _mock_response(json_data={"Result": "test-token"})
        data_response = _mock_response(json_data=_SAMPLE_URA_RENTAL_RESPONSE)

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.request.side_effect = [token_response, data_response]
        collector._client = mock_client

        transactions = await collector.fetch_transactions(
            dataset="rental", ref_period="25q1"
        )

        assert len(transactions) == 2
        assert transactions[0]["project"] == "MARINA ONE RESIDENCES"
        assert transactions[0]["monthlyRent"] == "6,200"
        assert transactions[1]["monthlyRent"] == "7,800"


# ---------------------------------------------------------------------------
# UraApiCollector.normalize_transaction tests
# ---------------------------------------------------------------------------


class TestNormalizeTransaction:
    async def test_normalize_sample_transaction(self) -> None:
        """Normalizing the sample record should produce correct field values."""
        collector = UraApiCollector(access_key="test-key")
        txn = await collector.normalize_transaction(_SAMPLE_RAW_TRANSACTION)

        assert isinstance(txn, Transaction)
        assert txn.project == "MARINA ONE RESIDENCES"
        assert txn.address == "MARINA WAY"
        expected_sqft = 1250.5 * _SQM_TO_SQFT
        assert txn.size_sqft == pytest.approx(expected_sqft)
        assert txn.property_type == "condo"
        assert txn.price_sgd == 2100000.0
        assert txn.rent_sgd is None
        assert txn.psf == pytest.approx(2100000.0 / expected_sqft, rel=1e-4)
        assert txn.contract_date == datetime(2025, 1, 1)
        assert txn.tenure == "99 yrs lease commencing from 2013"
        assert txn.lease_commence_year == 2013
        assert txn.lease_total_years == 99
        assert txn.floor_level == "06 - 10"
        assert txn.district == "01"
        assert txn.source == "URA"
        assert txn.fetched_at is not None

    async def test_normalize_missing_area_defaults_to_zero(self) -> None:
        """When area is '0', PSF should be None (division by zero guarded)."""
        collector = UraApiCollector(access_key="test-key")
        raw = dict(_SAMPLE_RAW_TRANSACTION)
        raw["area"] = "0"

        txn = await collector.normalize_transaction(raw)

        assert txn.size_sqft == 0.0
        assert txn.psf is None

    async def test_normalize_property_type_apartment(self) -> None:
        """'Apartment' should normalize to 'condo'."""
        collector = UraApiCollector(access_key="test-key")
        raw = dict(_SAMPLE_RAW_TRANSACTION)
        raw["propertyType"] = "Apartment"

        txn = await collector.normalize_transaction(raw)

        assert txn.property_type == "condo"

    async def test_normalize_rental_transaction(self) -> None:
        """Rental normalization should fill rent_sgd and leave price_sgd null."""
        collector = UraApiCollector(access_key="test-key")

        txn = await collector.normalize_transaction(
            _SAMPLE_RAW_RENTAL_TRANSACTION,
            dataset="rental",
        )

        expected_sqft = 90.0 * _SQM_TO_SQFT
        assert txn.project == "MARINA ONE RESIDENCES"
        assert txn.address == "MARINA WAY"
        assert txn.size_sqft == pytest.approx(expected_sqft)
        assert txn.price_sgd is None
        assert txn.rent_sgd == 6200.0
        assert txn.psf == pytest.approx(6200.0 / expected_sqft, rel=1e-4)
        assert txn.contract_date == datetime(2025, 2, 1)
        assert txn.property_type == "condo 2 bedroom"
        # Rental fixture has no tenure field
        assert txn.lease_commence_year is None
        assert txn.lease_total_years is None


# ---------------------------------------------------------------------------
# UraApiCollector.collect_and_persist tests (deduplication)
# ---------------------------------------------------------------------------


@patch(
    "main.collectors.ura._rental_ref_periods",
    return_value=["25q1", "25q2", "25q3", "25q4"],
)
class TestCollectAndPersist:
    async def test_inserts_new_transactions(self, _mock_periods, db_session) -> None:
        """New transactions should be inserted into the database."""
        collector = UraApiCollector(
            access_key="test-key",
            batch_delay_min=0.0,
            batch_delay_max=0.0,
            max_retries=0,
        )

        token_response = _mock_response(json_data={"Result": "test-token"})
        data_response = _mock_response(json_data=_SAMPLE_URA_RESPONSE)

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        # Token is cached after the first fetch, so 1 token + 4 data = 5 calls
        mock_client.request.side_effect = [
            token_response,
            data_response, data_response, data_response, data_response,
        ]
        collector._client = mock_client

        result = await collector.collect_and_persist(db_session)

        # 4 batches x 2 transactions per batch = 8 raw, but deduped to 2 unique
        assert result.inserted == 2
        assert result.total_fetched == 8
        assert result.duplicates_skipped == 6

        result = await db_session.execute(select(Transaction))
        rows = result.scalars().all()
        assert len(rows) == 2
        assert all(row.property_id is not None for row in rows)

    async def test_reuses_project_resolution_cache_across_sale_batches(
        self, _mock_periods, db_session
    ) -> None:
        """A repeated project across batches should resolve once per run."""
        collector = UraApiCollector(
            access_key="test-key",
            batch_delay_min=0.0,
            batch_delay_max=0.0,
            max_retries=0,
        )

        token_response = _mock_response(json_data={"Result": "test-token"})

        def _batch_response(contract_date: str, price: str) -> httpx.Response:
            txn = dict(_SAMPLE_RAW_TRANSACTION)
            txn["contractDate"] = contract_date
            txn["price"] = price
            return _mock_response(
                json_data={
                    "Result": [
                        {
                            "project": "MARINA ONE RESIDENCES",
                            "street": "MARINA WAY",
                            "transaction": [txn],
                        }
                    ]
                }
            )

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.request.side_effect = [
            token_response,
            _batch_response("0125", "1000000"),
            _batch_response("0225", "1100000"),
            _batch_response("0325", "1200000"),
            _batch_response("0425", "1300000"),
        ]
        collector._client = mock_client

        original_resolve = PropertyResolver.resolve
        resolve_calls = 0

        async def _counting_resolve(*args, **kwargs):
            nonlocal resolve_calls
            resolve_calls += 1
            return await original_resolve(*args, **kwargs)

        with patch(
            "main.collectors.ura.PropertyResolver.resolve",
            new=_counting_resolve,
        ):
            result = await collector.collect_and_persist(db_session)

        assert result.inserted == 4
        assert result.total_fetched == 4
        assert result.duplicates_skipped == 0
        assert resolve_calls == 1

        rows = (await db_session.execute(select(Transaction))).scalars().all()
        assert len(rows) == 4
        assert len({row.property_id for row in rows}) == 1

    async def test_inserts_new_rental_transactions(
        self, _mock_periods, db_session
    ) -> None:
        """Rental scope should ingest rent_sgd rows with sales field left null."""
        collector = UraApiCollector(
            access_key="test-key",
            batch_delay_min=0.0,
            batch_delay_max=0.0,
            max_retries=0,
        )

        token_response = _mock_response(json_data={"Result": "test-token"})
        data_response = _mock_response(json_data=_SAMPLE_URA_RENTAL_RESPONSE)

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        # Token is cached after the first fetch, so 1 token + 4 data = 5 calls
        mock_client.request.side_effect = [
            token_response,
            data_response, data_response, data_response, data_response,
        ]
        collector._client = mock_client

        result = await collector.collect_and_persist(db_session, dataset="rental")

        assert result.inserted == 2
        assert result.total_fetched == 8
        assert result.duplicates_skipped == 6

        result = await db_session.execute(select(Transaction))
        rows = result.scalars().all()
        assert len(rows) == 2
        assert all(row.property_id is not None for row in rows)
        assert all(row.price_sgd is None for row in rows)
        assert all(row.rent_sgd is not None for row in rows)

    async def test_unmapped_sale_project_creates_unresolved_property(
        self, _mock_periods, db_session
    ) -> None:
        """Unknown projects should persist via unresolved canonical properties."""
        collector = UraApiCollector(
            access_key="test-key",
            batch_delay_min=0.0,
            batch_delay_max=0.0,
            max_retries=0,
        )

        unknown_sale = dict(_SAMPLE_RAW_TRANSACTION)
        unknown_sale["project"] = "UNMAPPED TOWER 88"

        token_response = _mock_response(json_data={"Result": "test-token"})
        sale_response = _mock_response(
            json_data={
                "Result": [
                    {
                        "project": "UNMAPPED TOWER 88",
                        "street": "TEST STREET",
                        "transaction": [unknown_sale],
                    }
                ]
            }
        )

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.request.side_effect = [
            token_response,
            sale_response, sale_response, sale_response, sale_response,
        ]
        collector._client = mock_client

        result = await collector.collect_and_persist(db_session)

        assert result.inserted == 1
        tx_rows = (await db_session.execute(select(Transaction))).scalars().all()
        assert len(tx_rows) == 1
        assert tx_rows[0].property_id is not None

        property_row = await db_session.get(Property, tx_rows[0].property_id)
        assert property_row is not None
        assert property_row.canonical_name == "UNMAPPED TOWER 88"
        assert property_row.resolution_status == "unresolved"
        assert property_row.primary_source == "ura"

    async def test_all_scope_runs_sale_and_rental(self, _mock_periods, db_session) -> None:
        """Combined scope should ingest both sale and rental datasets."""
        collector = UraApiCollector(
            access_key="test-key",
            batch_delay_min=0.0,
            batch_delay_max=0.0,
            max_retries=0,
        )

        token_response = _mock_response(json_data={"Result": "test-token"})
        sale_response = _mock_response(
            json_data={
                "Result": [
                    {
                        "project": "MARINA ONE RESIDENCES",
                        "street": "MARINA WAY",
                        "transaction": [_SAMPLE_RAW_TRANSACTION],
                    }
                ]
            }
        )
        rental_response = _mock_response(
            json_data={
                "Result": [
                    {
                        "project": "MARINA ONE RESIDENCES",
                        "street": "MARINA WAY",
                        "rental": [_SAMPLE_RAW_RENTAL_TRANSACTION],
                    }
                ]
            }
        )

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        # Token is cached: 1 token + 4 sale data + 4 rental data = 9 calls
        mock_client.request.side_effect = [
            token_response,
            sale_response, sale_response, sale_response, sale_response,
            rental_response, rental_response, rental_response, rental_response,
        ]
        collector._client = mock_client

        result = await collector.collect_and_persist(db_session, dataset="all")

        assert result.inserted == 2
        assert result.total_fetched == 8
        assert result.duplicates_skipped == 6

        result = await db_session.execute(select(Transaction))
        rows = result.scalars().all()
        assert len(rows) == 2
        assert any(row.price_sgd is not None and row.rent_sgd is None for row in rows)
        assert any(row.price_sgd is None and row.rent_sgd is not None for row in rows)

    async def test_all_scope_does_not_cross_dedup_sale_and_rental(
        self, _mock_periods, db_session
    ) -> None:
        """Sale and rental rows with matching values must remain distinct."""
        collector = UraApiCollector(
            access_key="test-key",
            batch_delay_min=0.0,
            batch_delay_max=0.0,
            max_retries=0,
        )

        same_value_sale = dict(_SAMPLE_RAW_TRANSACTION)
        same_value_sale["area"] = "90"
        same_value_sale["contractDate"] = "0225"
        same_value_sale["price"] = "6200"

        same_value_rental = dict(_SAMPLE_RAW_RENTAL_TRANSACTION)
        same_value_rental["areaSqm"] = "90"
        same_value_rental["leaseDate"] = "0225"
        same_value_rental["monthlyRent"] = "6,200"

        token_response = _mock_response(json_data={"Result": "test-token"})
        sale_response = _mock_response(
            json_data={
                "Result": [
                    {
                        "project": "MARINA ONE RESIDENCES",
                        "street": "MARINA WAY",
                        "transaction": [same_value_sale],
                    }
                ]
            }
        )
        rental_response = _mock_response(
            json_data={
                "Result": [
                    {
                        "project": "MARINA ONE RESIDENCES",
                        "street": "MARINA WAY",
                        "rental": [same_value_rental],
                    }
                ]
            }
        )

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.request.side_effect = [
            # Token is cached: 1 token + 4 sale data + 4 rental data = 9 calls
            token_response,
            sale_response, sale_response, sale_response, sale_response,
            rental_response, rental_response, rental_response, rental_response,
        ]
        collector._client = mock_client

        result = await collector.collect_and_persist(db_session, dataset="all")

        # 8 raw records (4 sale + 4 rental), deduped to 1 unique per dataset.
        assert result.inserted == 2
        assert result.total_fetched == 8
        assert result.duplicates_skipped == 6

        result = await db_session.execute(select(Transaction))
        rows = result.scalars().all()
        assert len(rows) == 2
        assert sum(1 for row in rows if row.price_sgd is not None) == 1
        assert sum(1 for row in rows if row.rent_sgd is not None) == 1

    async def test_deduplication_skips_existing(self, _mock_periods, db_session) -> None:
        """Running collect_and_persist twice should not create duplicate records."""
        token_response = _mock_response(json_data={"Result": "test-token"})
        data_response = _mock_response(json_data=_SAMPLE_URA_RESPONSE)

        collector = UraApiCollector(
            access_key="test-key",
            batch_delay_min=0.0,
            batch_delay_max=0.0,
            max_retries=0,
        )

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.request.side_effect = [
            token_response,
            data_response, data_response, data_response, data_response,
        ]
        collector._client = mock_client

        first_result = await collector.collect_and_persist(db_session)
        await db_session.commit()

        # Second run with same data — should insert zero new records
        collector2 = UraApiCollector(
            access_key="test-key",
            batch_delay_min=0.0,
            batch_delay_max=0.0,
            max_retries=0,
        )

        mock_client2 = AsyncMock(spec=httpx.AsyncClient)
        mock_client2.request.side_effect = [
            token_response,
            data_response, data_response, data_response, data_response,
        ]
        collector2._client = mock_client2

        second_result = await collector2.collect_and_persist(db_session)

        assert first_result.inserted == 2
        assert second_result.inserted == 0
        assert second_result.duplicates_skipped == 8

        result = await db_session.execute(select(Transaction))
        rows = result.scalars().all()
        assert len(rows) == 2

    async def test_rental_deduplication_skips_existing(self, _mock_periods, db_session) -> None:
        """Rental reruns should stay idempotent with rental dedup keys."""
        token_response = _mock_response(json_data={"Result": "test-token"})
        data_response = _mock_response(json_data=_SAMPLE_URA_RENTAL_RESPONSE)

        collector = UraApiCollector(
            access_key="test-key",
            batch_delay_min=0.0,
            batch_delay_max=0.0,
            max_retries=0,
        )

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.request.side_effect = [
            token_response,
            data_response, data_response, data_response, data_response,
        ]
        collector._client = mock_client

        first_result = await collector.collect_and_persist(db_session, dataset="rental")
        await db_session.commit()

        collector2 = UraApiCollector(
            access_key="test-key",
            batch_delay_min=0.0,
            batch_delay_max=0.0,
            max_retries=0,
        )

        mock_client2 = AsyncMock(spec=httpx.AsyncClient)
        mock_client2.request.side_effect = [
            token_response,
            data_response, data_response, data_response, data_response,
        ]
        collector2._client = mock_client2

        second_result = await collector2.collect_and_persist(
            db_session,
            dataset="rental",
        )

        assert first_result.inserted == 2
        assert second_result.inserted == 0
        assert second_result.duplicates_skipped == 8

    async def test_handles_api_error_gracefully(self, _mock_periods, db_session) -> None:
        """If batches fail, collect_and_persist must fail closed with UraCollectionError."""
        collector = UraApiCollector(
            access_key="test-key",
            batch_delay_min=0.0,
            batch_delay_max=0.0,
            max_retries=0,
        )

        error_response = _mock_response(status_code=500, json_data={"error": "Internal"})

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.request.side_effect = [
            error_response,
            error_response,
            error_response,
            error_response,
        ]
        collector._client = mock_client

        with pytest.raises(UraCollectionError) as exc_info:
            await collector.collect_and_persist(db_session)

        assert len(exc_info.value.failures) == 4
        assert exc_info.value.result.inserted == 0
        assert exc_info.value.result.total_fetched == 0

    async def test_skips_malformed_records(self, _mock_periods, db_session) -> None:
        """Malformed transaction records should be skipped without stopping the run."""
        malformed_response = {
            "Result": [
                {
                    "project": "TEST PROJECT",
                    "street": "TEST STREET",
                    "transaction": [
                        {
                            "area": "not-a-number",  # Will fail parsing
                            "contractDate": "0125",
                            "price": "1000000",
                            "propertyType": "Condominium",
                        },
                        _SAMPLE_RAW_TRANSACTION,  # This one is valid
                    ],
                },
            ],
        }

        collector = UraApiCollector(
            access_key="test-key",
            batch_delay_min=0.0,
            batch_delay_max=0.0,
            max_retries=0,
        )

        token_response = _mock_response(json_data={"Result": "test-token"})
        data_response = _mock_response(json_data=malformed_response)

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.request.side_effect = [
            token_response,
            data_response, data_response, data_response, data_response,
        ]
        collector._client = mock_client

        result = await collector.collect_and_persist(db_session)

        # The valid transaction appears in all 4 batches but dedupes to 1
        # The malformed one is skipped in all 4 batches
        assert result.inserted == 1

        result = await db_session.execute(select(Transaction))
        rows = result.scalars().all()
        assert len(rows) == 1
        assert rows[0].project == "MARINA ONE RESIDENCES"

    async def test_bulk_dedup_per_batch(self, _mock_periods, db_session) -> None:
        """Each batch issues one SELECT for dedup, so 4 batches = 4 selects.

        Per-batch persistence keeps memory bounded and avoids a single
        giant flush at the end.
        """
        collector = UraApiCollector(
            access_key="test-key",
            batch_delay_min=0.0,
            batch_delay_max=0.0,
            max_retries=0,
        )

        token_response = _mock_response(json_data={"Result": "test-token"})
        data_response = _mock_response(json_data=_SAMPLE_URA_RESPONSE)

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.request.side_effect = [
            token_response,
            data_response, data_response, data_response, data_response,
        ]
        collector._client = mock_client

        original_execute = db_session.execute
        execute_call_count = 0

        async def counting_execute(stmt, *args, **kwargs):
            nonlocal execute_call_count
            execute_call_count += 1
            return await original_execute(stmt, *args, **kwargs)

        db_session.execute = counting_execute

        result = await collector.collect_and_persist(db_session)

        # 1 upfront SELECT (load all fingerprints) + 1 bulk INSERT (batch 1) = 2
        assert execute_call_count == 2, (
            f"Expected 2 execute calls (1 dedup + 1 insert), got {execute_call_count}"
        )

        # 2 unique transactions across 4 batches (8 raw total)
        assert result.inserted == 2
        assert result.total_fetched == 8
        assert result.duplicates_skipped == 6

    async def test_timeout_raises_asyncio_timeout_error(self, _mock_periods, db_session) -> None:
        """collect_and_persist raises asyncio.TimeoutError when timeout_seconds elapses."""
        import asyncio

        collector = UraApiCollector(
            access_key="test-key",
            batch_delay_min=0.0,
            batch_delay_max=0.0,
            max_retries=0,
        )

        async def _slow_collect(*args, **kwargs):
            await asyncio.sleep(10)

        collector._collect_and_persist_inner = _slow_collect  # type: ignore[method-assign]

        with pytest.raises(TimeoutError):
            await collector.collect_and_persist(db_session, timeout_seconds=0)

    async def test_no_timeout_when_none(self, _mock_periods, db_session) -> None:
        """collect_and_persist with timeout_seconds=None applies no deadline."""
        collector = UraApiCollector(
            access_key="test-key",
            batch_delay_min=0.0,
            batch_delay_max=0.0,
            max_retries=0,
        )

        token_response = _mock_response(json_data={"Result": "test-token"})
        data_response = _mock_response(json_data={"Result": []})

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.request.side_effect = [
            token_response,
            data_response, data_response, data_response, data_response,
        ]
        collector._client = mock_client

        # Should complete normally with no timeout
        result = await collector.collect_and_persist(db_session, timeout_seconds=None)
        assert result.total_fetched == 0
        assert result.inserted == 0


def test_svy21_conversion_matches_a_known_place_and_rejects_blanks() -> None:
    # The SVY21 origin, whose published position is 1°22'N 103°50'E.
    lat, lon = svy21_to_wgs84("28001.642", "38744.572") or (0.0, 0.0)
    assert (lat, lon) == pytest.approx((1.3666667, 103.8333333), abs=1e-5)
    assert svy21_to_wgs84(None, "") is None
    assert svy21_to_wgs84("0", "0") is None


@pytest.mark.parametrize(
    ("points", "expected"),
    [
        ([("28001.642", "38744.572")], (1.3666667, 103.8333333, "ura")),
        # One name at several places has no position of its own.
        ([("28001.642", "38744.572"), ("30000", "30000")], (1.2767, 103.8533, "onemap")),
    ],
)
async def test_published_position_replaces_a_geocoded_one(
    db_session, points: list[tuple[str, str]], expected: tuple[float, float, str]
) -> None:
    row = Property(
        canonical_name="SAMPLE TOWERS",
        normalized_name_key="sample towers",
        lat=1.2767,
        lon=103.8533,
        coordinate_source="onemap",
        resolution_status="verified",
        primary_source="ura",
    )
    db_session.add(row)
    await db_session.flush()
    collector = UraApiCollector(
        access_key="test-key", batch_delay_min=0.0, batch_delay_max=0.0, max_retries=0
    )
    groups = [
        {"project": "SAMPLE TOWERS", "street": "A", "x": x, "y": y,
         "transaction": [dict(_SAMPLE_RAW_TRANSACTION)]}
        for x, y in points
    ]
    for group in groups:
        rows = group["transaction"]
        assert isinstance(rows, list)
        rows[0].pop("project", None)
    client = AsyncMock(spec=httpx.AsyncClient)
    client.request.side_effect = [
        _mock_response(json_data={"Result": "test-token"}),
        _mock_response(json_data={"Result": groups}),
        *[_mock_response(json_data={"Result": []}) for _ in range(3)],
    ]
    collector._client = client
    await collector.collect_and_persist(db_session)

    assert (row.lat, row.lon) == pytest.approx(expected[:2], abs=1e-5)
    assert row.coordinate_source == expected[2]


def test_a_lease_too_long_to_store_counts_as_freehold() -> None:
    assert parse_tenure_lease("999999 yrs lease commencing from 1958") == (None, None)
    assert parse_tenure_lease("9999 yrs lease commencing from 1958") == (9999, 1958)


# --- Wave 1 regression tests (S5-02, S5-04, S5-05, S4-02 URA open bounds) ---


def test_parse_area_bound_preserves_open_bound_direction() -> None:
    sqft_low, kind_low = parse_area_bound("<=100")
    assert sqft_low == pytest.approx(100.0 * _SQM_TO_SQFT)
    assert kind_low == "open_low"

    sqft_lt, kind_lt = parse_area_bound("<50")
    assert sqft_lt == pytest.approx(50.0 * _SQM_TO_SQFT)
    assert kind_lt == "open_low"

    sqft_high, kind_high = parse_area_bound(">300")
    assert sqft_high == pytest.approx(300.0 * _SQM_TO_SQFT)
    assert kind_high == "open_high"

    sqft_band, kind_band = parse_area_bound("190-200")
    assert sqft_band == pytest.approx(195.0 * _SQM_TO_SQFT)
    assert kind_band == "band"

    sqft_exact, kind_exact = parse_area_bound("75")
    assert sqft_exact == pytest.approx(75.0 * _SQM_TO_SQFT)
    assert kind_exact == "exact"


async def test_normalize_rental_open_bounds_omit_psf() -> None:
    collector = UraApiCollector(access_key="test-key")
    for raw_area in ("<=100", "<50", ">300"):
        raw = {**_SAMPLE_RAW_RENTAL_TRANSACTION, "areaSqm": raw_area}
        txn = await collector.normalize_transaction(raw, dataset="rental")
        assert txn.psf is None
        assert txn.rent_sgd == 6200.0


async def test_ura_client_uses_honest_project_user_agent() -> None:
    collector = UraApiCollector(access_key="test-key")
    client = await collector._ensure_client()
    try:
        ua = client.headers.get("User-Agent", "")
        assert "Mozilla" not in ua
        assert ua == _URA_USER_AGENT
        assert ua.startswith("PropertyAgent/")
    finally:
        await collector.close()


async def test_ura_backoff_retries_408_enforces_bounds_and_cooldown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    delays: list[float] = []

    async def _fake_sleep(seconds: float) -> None:
        delays.append(seconds)

    monkeypatch.setattr("main.collectors.ura.asyncio.sleep", _fake_sleep)

    # 1. 408 Request Timeout is retried with delay in [1.0, 60.0].
    collector = UraApiCollector(access_key="test-key", max_retries=3)
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.request.side_effect = [
        _mock_response(status_code=408),
        _mock_response(status_code=503),
        _mock_response(status_code=200, json_data={"Result": "ok"}),
    ]
    collector._client = mock_client

    resp = await collector._request_with_backoff("GET", "https://eservice.ura.gov.sg/test")
    assert resp.status_code == 200
    assert len(delays) == 2
    assert all(1.0 <= d <= 60.0 for d in delays)

    # 2. Repeated 429 triggers host cooldown and stops hammering.
    delays.clear()
    collector2 = UraApiCollector(access_key="test-key", max_retries=4)
    mock_client2 = AsyncMock(spec=httpx.AsyncClient)
    mock_client2.request.side_effect = [
        _mock_response(status_code=429),
        _mock_response(status_code=429),
        _mock_response(status_code=200, json_data={"Result": "never-reached"}),
    ]
    collector2._client = mock_client2

    with pytest.raises(httpx.HTTPStatusError):
        await collector2._request_with_backoff("GET", "https://eservice.ura.gov.sg/test")
    assert mock_client2.request.await_count == 2
    assert len(delays) == 1
    assert 1.0 <= delays[0] <= 60.0

    # Subsequent call during cooldown raises UraHostCooldownError without sending traffic.
    with pytest.raises(UraHostCooldownError):
        await collector2._request_with_backoff("GET", "https://eservice.ura.gov.sg/test")
    assert mock_client2.request.await_count == 2

    # 3. HTTP-date Retry-After headers are parsed and clamped to [1.0, 60.0].
    from datetime import timedelta
    from email.utils import format_datetime

    future_http_date = format_datetime(datetime.now(UTC) + timedelta(seconds=240), usegmt=True)
    past_http_date = format_datetime(datetime.now(UTC) - timedelta(seconds=20), usegmt=True)
    assert UraApiCollector._bounded_backoff(1, retry_after=future_http_date) == 60.0
    assert UraApiCollector._bounded_backoff(1, retry_after=past_http_date) == 1.0


async def test_ura_collect_and_persist_fails_closed_on_partial_batch_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Even if 3 of 4 batches succeed, 1 failed batch must fail closed with UraCollectionError."""
    collector = UraApiCollector(
        access_key="test-key",
        batch_delay_min=0.0,
        batch_delay_max=0.0,
        max_retries=0,
    )

    class _FakeResult:
        def all(self) -> list[object]:
            return []

    class _FakeSession:
        def __init__(self) -> None:
            self.statements: list[object] = []

        async def execute(self, stmt: object, *_args: object, **_kwargs: object) -> _FakeResult:
            self.statements.append(stmt)
            return _FakeResult()

        async def scalar(self, _stmt: object) -> None:
            return None

    fake_session = _FakeSession()
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.request.side_effect = [
        _mock_response(json_data={"Result": "test-token"}),
        _mock_response(json_data={"Result": []}),  # batch 1 ok
        _mock_response(status_code=500),           # batch 2 fails
        _mock_response(json_data={"Result": []}),  # batch 3 ok
        _mock_response(json_data={"Result": []}),  # batch 4 ok
    ]
    collector._client = mock_client

    with pytest.raises(UraCollectionError) as exc_info:
        await collector.collect_and_persist(fake_session, dataset="sale")  # type: ignore[arg-type]

    assert len(exc_info.value.failures) == 1
    assert "sale:batch-2" in exc_info.value.failures[0]
    # Verify _load_existing_fingerprints filters by Transaction.source == "URA".
    compiled = str(fake_session.statements[0].compile(compile_kwargs={"literal_binds": True}))  # type: ignore[union-attr]
    assert "transactions.source = 'URA'" in compiled


async def test_place_projects_skips_none_property_id(monkeypatch: pytest.MonkeyPatch) -> None:
    collector = UraApiCollector(access_key="test-key")
    promoted: list[object] = []

    async def _record_promote(*args: object, **kwargs: object) -> None:
        promoted.append((args, kwargs))

    monkeypatch.setattr("main.collectors.ura.promote_property_coordinates", _record_promote)

    class _MissingPropertySession:
        async def scalar(self, _stmt: object) -> None:
            return None

    txn = Transaction(
        project="GHOST CONDO",
        property_type="condo",
        source="URA",
        lat=1.3001,
        lon=103.8501,
    )
    await collector._place_projects(_MissingPropertySession(), [txn])  # type: ignore[arg-type]
    assert promoted == []
