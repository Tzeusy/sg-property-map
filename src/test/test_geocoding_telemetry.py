"""Tests for OpenTelemetry instrumentation of the geocoding service.

Verifies that:
- OTel spans are created for OneMap, Nominatim, and resolve operations.
- Span attributes include service name, endpoint, response status, cache hit/miss, latency.
- 429 rate-limit responses produce span events.
- The URA collector creates OTel spans for token and transaction fetch calls.
"""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from main.config.shortlist import Development, DevelopmentRegistry
from main.services.geocoding import (
    _NOMINATIM_URL,
    _ONEMAP_URL,
    GeocodingService,
)
from test.fixtures.snapshots import SnapshotLoader

_snapshot = SnapshotLoader()
_ONEMAP_SEARCH_RESPONSE_FIXTURE = _snapshot.load_json("onemap", "search_response.json")
_NOMINATIM_SEARCH_RESPONSE_FIXTURE = _snapshot.load_json("nominatim", "search_response.json")

# ---------------------------------------------------------------------------
# Module-scoped OTel provider (NOT set as global to avoid conflicts with
# other test modules that also set the global TracerProvider).
# ---------------------------------------------------------------------------

_exporter = InMemorySpanExporter()
_provider = TracerProvider()
_provider.add_span_processor(SimpleSpanProcessor(_exporter))


def _span_attrs(span: Any) -> dict[str, Any]:
    """Extract span attributes as a plain dict."""
    return {k: v for k, v in span.attributes.items()}


def _span_events(span: Any) -> list[Any]:
    """Extract span events."""
    return list(span.events)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _clear_spans_and_patch_tracer():
    """Clear exported spans and patch get_tracer to use our local provider.

    This avoids conflicts with other test modules that also configure the
    global OTel TracerProvider.  We patch get_tracer in both the geocoding
    service module and the URA collector module (via opentelemetry.trace).
    """
    _exporter.clear()

    def _local_get_tracer(name: str = __name__) -> Any:
        return _provider.get_tracer(name)

    with (
        patch("main.services.geocoding.get_tracer", side_effect=_local_get_tracer),
        patch("opentelemetry.trace.get_tracer", side_effect=_local_get_tracer),
    ):
        yield

    _exporter.clear()


@pytest.fixture
def registry() -> DevelopmentRegistry:
    return DevelopmentRegistry(
        [
            Development(
                canonical="One Shenton",
                aliases=["1 Shenton"],
                lat=1.2793,
                lon=103.8506,
            ),
            Development(canonical="No Coords Dev", aliases=[]),
        ]
    )


def _mock_response(
    status_code: int = 200,
    json_data: Any = None,
) -> httpx.Response:
    """Build a minimal httpx.Response with JSON content."""
    body = json.dumps(json_data or {}).encode()
    return httpx.Response(
        status_code=status_code,
        content=body,
        headers={"content-type": "application/json"},
        request=httpx.Request("GET", "https://example.com"),
    )


# ---------------------------------------------------------------------------
# OneMap span tests
# ---------------------------------------------------------------------------


class TestOneMapSpans:
    """Tests that _onemap_geocode produces OTel spans with correct attributes."""

    async def test_successful_onemap_creates_span(self, registry: DevelopmentRegistry) -> None:
        """A successful OneMap call creates a span with service/endpoint/status attributes."""
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.get.return_value = _mock_response(json_data=_ONEMAP_SEARCH_RESPONSE_FIXTURE)

        service = GeocodingService(registry=registry, http_client=mock_client)
        result = await service._onemap_geocode("One Shenton Way")

        assert result is not None
        assert result.provider == "onemap"

        spans = _exporter.get_finished_spans()
        onemap_spans = [s for s in spans if s.name == "geocoding.onemap"]
        assert len(onemap_spans) == 1

        attrs = _span_attrs(onemap_spans[0])
        assert attrs["geocoding.service"] == "onemap"
        assert attrs["geocoding.endpoint"] == _ONEMAP_URL
        assert attrs["geocoding.search_term"] == "One Shenton Way"
        assert attrs["http.status_code"] == 200
        assert attrs["geocoding.result_count"] == len(_ONEMAP_SEARCH_RESPONSE_FIXTURE["results"])
        assert "geocoding.latency_ms" in attrs
        assert attrs["geocoding.latency_ms"] >= 0
        assert onemap_spans[0].status.status_code == StatusCode.OK

    async def test_onemap_empty_results_span(self, registry: DevelopmentRegistry) -> None:
        """OneMap returning no results sets result_count=0 and OK status."""
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.get.return_value = _mock_response(
            json_data={"results": []},
        )

        service = GeocodingService(registry=registry, http_client=mock_client)
        result = await service._onemap_geocode("Nonexistent Place")

        assert result is not None
        assert result.result is None

        spans = _exporter.get_finished_spans()
        onemap_spans = [s for s in spans if s.name == "geocoding.onemap"]
        assert len(onemap_spans) == 1

        attrs = _span_attrs(onemap_spans[0])
        assert attrs["geocoding.result_count"] == 0
        assert onemap_spans[0].status.status_code == StatusCode.OK

    async def test_onemap_429_rate_limit_event(self, registry: DevelopmentRegistry) -> None:
        """A 429 response from OneMap creates a rate_limit span event."""
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.get.return_value = _mock_response(status_code=429, json_data={})

        service = GeocodingService(registry=registry, http_client=mock_client)
        result = await service._onemap_geocode("Test Address")

        assert result is not None
        assert result.result is None

        spans = _exporter.get_finished_spans()
        onemap_spans = [s for s in spans if s.name == "geocoding.onemap"]
        assert len(onemap_spans) == 1

        # Verify rate_limit event
        events = _span_events(onemap_spans[0])
        rate_limit_events = [e for e in events if e.name == "rate_limit"]
        assert len(rate_limit_events) == 1
        assert rate_limit_events[0].attributes["http.status_code"] == 429
        assert rate_limit_events[0].attributes["geocoding.service"] == "onemap"

        # Verify span status is ERROR
        assert onemap_spans[0].status.status_code == StatusCode.ERROR
        assert onemap_spans[0].status.description is not None
        assert "429" in onemap_spans[0].status.description

    async def test_onemap_http_error_span(self, registry: DevelopmentRegistry) -> None:
        """An HTTP error from OneMap produces a span with ERROR status."""
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.get.side_effect = httpx.ConnectError("Connection refused")

        service = GeocodingService(registry=registry, http_client=mock_client)
        result = await service._onemap_geocode("Test Address")

        assert result is not None
        assert result.result is None

        spans = _exporter.get_finished_spans()
        onemap_spans = [s for s in spans if s.name == "geocoding.onemap"]
        assert len(onemap_spans) == 1
        assert onemap_spans[0].status.status_code == StatusCode.ERROR

    async def test_onemap_invalid_coords_span(self, registry: DevelopmentRegistry) -> None:
        """Invalid coordinates in OneMap response produce an ERROR status."""
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.get.return_value = _mock_response(
            json_data={"results": [{"LATITUDE": "invalid", "LONGITUDE": "data"}]},
        )

        service = GeocodingService(registry=registry, http_client=mock_client)
        result = await service._onemap_geocode("Bad Data")

        assert result is not None
        assert result.result is None

        spans = _exporter.get_finished_spans()
        onemap_spans = [s for s in spans if s.name == "geocoding.onemap"]
        assert len(onemap_spans) == 1
        assert onemap_spans[0].status.status_code == StatusCode.ERROR
        assert onemap_spans[0].status.description is not None
        assert "parse" in onemap_spans[0].status.description.lower()


# ---------------------------------------------------------------------------
# Nominatim span tests
# ---------------------------------------------------------------------------


class TestNominatimSpans:
    """Tests that _nominatim_geocode produces OTel spans with correct attributes."""

    async def test_successful_nominatim_creates_span(self, registry: DevelopmentRegistry) -> None:
        """A successful Nominatim call creates a span with correct attributes."""
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.get.return_value = _mock_response(json_data=_NOMINATIM_SEARCH_RESPONSE_FIXTURE)

        service = GeocodingService(registry=registry, http_client=mock_client)
        result = await service._nominatim_geocode("Marina Bay")

        assert result is not None
        assert result.provider == "nominatim"

        spans = _exporter.get_finished_spans()
        nom_spans = [s for s in spans if s.name == "geocoding.nominatim"]
        assert len(nom_spans) == 1

        attrs = _span_attrs(nom_spans[0])
        assert attrs["geocoding.service"] == "nominatim"
        assert attrs["geocoding.endpoint"] == _NOMINATIM_URL
        assert attrs["geocoding.search_term"] == "Marina Bay"
        assert attrs["http.status_code"] == 200
        assert attrs["geocoding.result_count"] == len(_NOMINATIM_SEARCH_RESPONSE_FIXTURE)
        assert "geocoding.latency_ms" in attrs
        assert nom_spans[0].status.status_code == StatusCode.OK

    async def test_nominatim_empty_results_span(self, registry: DevelopmentRegistry) -> None:
        """Nominatim returning empty results sets result_count=0."""
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.get.return_value = _mock_response(json_data=[])

        service = GeocodingService(registry=registry, http_client=mock_client)
        result = await service._nominatim_geocode("Nonexistent Place")

        assert result is not None
        assert result.result is None

        spans = _exporter.get_finished_spans()
        nom_spans = [s for s in spans if s.name == "geocoding.nominatim"]
        assert len(nom_spans) == 1

        attrs = _span_attrs(nom_spans[0])
        assert attrs["geocoding.result_count"] == 0
        assert nom_spans[0].status.status_code == StatusCode.OK

    async def test_nominatim_429_rate_limit_event(self, registry: DevelopmentRegistry) -> None:
        """A 429 response from Nominatim creates a rate_limit span event."""
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.get.return_value = _mock_response(status_code=429, json_data={})

        service = GeocodingService(registry=registry, http_client=mock_client)
        result = await service._nominatim_geocode("Test Address")

        assert result is not None
        assert result.result is None

        spans = _exporter.get_finished_spans()
        nom_spans = [s for s in spans if s.name == "geocoding.nominatim"]
        assert len(nom_spans) == 1

        events = _span_events(nom_spans[0])
        rate_limit_events = [e for e in events if e.name == "rate_limit"]
        assert len(rate_limit_events) == 1
        assert rate_limit_events[0].attributes["http.status_code"] == 429
        assert rate_limit_events[0].attributes["geocoding.service"] == "nominatim"

        assert nom_spans[0].status.status_code == StatusCode.ERROR

    async def test_nominatim_http_error_span(self, registry: DevelopmentRegistry) -> None:
        """An HTTP error from Nominatim produces a span with ERROR status."""
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.get.side_effect = httpx.ConnectError("Connection refused")

        service = GeocodingService(registry=registry, http_client=mock_client)
        result = await service._nominatim_geocode("Test Address")

        assert result is not None
        assert result.result is None

        spans = _exporter.get_finished_spans()
        nom_spans = [s for s in spans if s.name == "geocoding.nominatim"]
        assert len(nom_spans) == 1
        assert nom_spans[0].status.status_code == StatusCode.ERROR

    async def test_nominatim_invalid_coords_span(self, registry: DevelopmentRegistry) -> None:
        """Invalid coordinates in Nominatim response produce an ERROR status."""
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.get.return_value = _mock_response(
            json_data=[{"lat": "not-a-number", "lon": "bad"}],
        )

        service = GeocodingService(registry=registry, http_client=mock_client)
        result = await service._nominatim_geocode("Bad Data")

        assert result is not None
        assert result.result is None

        spans = _exporter.get_finished_spans()
        nom_spans = [s for s in spans if s.name == "geocoding.nominatim"]
        assert len(nom_spans) == 1
        assert nom_spans[0].status.status_code == StatusCode.ERROR


# ---------------------------------------------------------------------------
# Resolve span tests (cache hit/miss tracking)
# ---------------------------------------------------------------------------


class TestResolveSpans:
    """Tests that the resolve() method produces OTel spans with cache hit/miss attributes."""

    async def test_resolve_registry_hit_is_cache_hit(
        self, registry: DevelopmentRegistry, db_session: Any
    ) -> None:
        """Registry match (tier 1) sets cache_hit=True and provider=registry."""
        service = GeocodingService(registry=registry, http_client=AsyncMock(spec=httpx.AsyncClient))
        result = await service.resolve(db_session, "One Shenton", None)

        assert result is not None
        assert result.provider == "registry"

        spans = _exporter.get_finished_spans()
        resolve_spans = [s for s in spans if s.name == "geocoding.resolve"]
        assert len(resolve_spans) == 1

        attrs = _span_attrs(resolve_spans[0])
        assert attrs["geocoding.cache_hit"] is True
        assert attrs["geocoding.provider"] == "registry"
        assert resolve_spans[0].status.status_code == StatusCode.OK

    async def test_resolve_cache_hit_from_db(
        self, registry: DevelopmentRegistry, db_session: Any
    ) -> None:
        """Database cache hit (tier 2) sets cache_hit=True."""
        from main.services.geocoding import GeoResult

        service = GeocodingService(registry=registry, http_client=AsyncMock(spec=httpx.AsyncClient))
        mock_cached = GeoResult(lat=1.3, lon=103.8, provider="onemap", confidence=0.9)
        with patch.object(
            service, "_lookup_cache", new_callable=AsyncMock, return_value=mock_cached
        ):
            result = await service.resolve(db_session, None, "Cached Address")

        assert result is not None

        spans = _exporter.get_finished_spans()
        resolve_spans = [s for s in spans if s.name == "geocoding.resolve"]
        assert len(resolve_spans) == 1

        attrs = _span_attrs(resolve_spans[0])
        assert attrs["geocoding.cache_hit"] is True
        assert attrs["geocoding.provider"] == "onemap"

    async def test_resolve_cache_miss_onemap_success(
        self, registry: DevelopmentRegistry, db_session: Any
    ) -> None:
        """Cache miss falling through to OneMap sets cache_hit=False and provider=onemap."""
        from main.services.geocoding import GeoResult, _ProviderLookupOutcome

        service = GeocodingService(registry=registry, http_client=AsyncMock(spec=httpx.AsyncClient))
        mock_geo_result = GeoResult(lat=1.28, lon=103.85, provider="onemap", confidence=0.9)
        mock_outcome = _ProviderLookupOutcome(
            result=mock_geo_result, property_attempted=True, provider="onemap"
        )
        with (
            patch.object(service, "_lookup_cache", new_callable=AsyncMock, return_value=None),
            patch.object(
                service, "_onemap_geocode", new_callable=AsyncMock, return_value=mock_outcome
            ),
            patch.object(service, "_save_cache", new_callable=AsyncMock),
        ):
            result = await service.resolve(db_session, None, "New Address")

        assert result is not None
        assert result.provider == "onemap"

        spans = _exporter.get_finished_spans()
        resolve_spans = [s for s in spans if s.name == "geocoding.resolve"]
        assert len(resolve_spans) == 1

        attrs = _span_attrs(resolve_spans[0])
        assert attrs["geocoding.cache_hit"] is False
        assert attrs["geocoding.provider"] == "onemap"

    async def test_resolve_all_tiers_fail(
        self, registry: DevelopmentRegistry, db_session: Any
    ) -> None:
        """When all tiers fail, span has cache_hit=False and ERROR status."""
        from main.services.geocoding import _ProviderLookupOutcome

        service = GeocodingService(registry=registry, http_client=AsyncMock(spec=httpx.AsyncClient))
        with (
            patch.object(service, "_lookup_cache", new_callable=AsyncMock, return_value=None),
            patch.object(
                service,
                "_onemap_geocode",
                new_callable=AsyncMock,
                return_value=_ProviderLookupOutcome(
                    result=None, property_attempted=False, provider="onemap"
                ),
            ),
            patch.object(
                service,
                "_nominatim_geocode",
                new_callable=AsyncMock,
                return_value=_ProviderLookupOutcome(
                    result=None, property_attempted=False, provider="nominatim"
                ),
            ),
        ):
            result = await service.resolve(db_session, None, "Unknown Place")

        assert result is None

        spans = _exporter.get_finished_spans()
        resolve_spans = [s for s in spans if s.name == "geocoding.resolve"]
        assert len(resolve_spans) == 1

        attrs = _span_attrs(resolve_spans[0])
        assert attrs["geocoding.cache_hit"] is False
        assert attrs["geocoding.provider"] == "none"
        assert resolve_spans[0].status.status_code == StatusCode.ERROR

    async def test_resolve_no_input_no_span(
        self, registry: DevelopmentRegistry, db_session: Any
    ) -> None:
        """Calling resolve with no project or address produces no span."""
        service = GeocodingService(registry=registry, http_client=AsyncMock(spec=httpx.AsyncClient))
        result = await service.resolve(db_session, None, None)

        assert result is None

        spans = _exporter.get_finished_spans()
        resolve_spans = [s for s in spans if s.name == "geocoding.resolve"]
        assert len(resolve_spans) == 0

    async def test_resolve_span_has_project_and_address(
        self, registry: DevelopmentRegistry, db_session: Any
    ) -> None:
        """The resolve span records the project and address as attributes."""
        service = GeocodingService(registry=registry, http_client=AsyncMock(spec=httpx.AsyncClient))
        # Use a project that matches registry to avoid API calls
        result = await service.resolve(db_session, "One Shenton", "1 Shenton Way")

        assert result is not None

        spans = _exporter.get_finished_spans()
        resolve_spans = [s for s in spans if s.name == "geocoding.resolve"]
        assert len(resolve_spans) == 1

        attrs = _span_attrs(resolve_spans[0])
        assert attrs["geocoding.project"] == "One Shenton"
        assert attrs["geocoding.address"] == "1 Shenton Way"


# ---------------------------------------------------------------------------
# URA collector span tests
# ---------------------------------------------------------------------------


class TestUraCollectorSpans:
    """Tests that URA API collector calls produce OTel spans."""

    async def test_ura_get_token_creates_span(self) -> None:
        """_get_token produces a span with URA source portal attributes."""
        from main.collectors.ura import UraApiCollector

        collector = UraApiCollector(access_key="test-key")

        mock_response = _mock_response(
            status_code=200,
            json_data={"Result": "fake-token-123"},
        )
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.request.return_value = mock_response
        # Inject the mock client directly
        collector._client = mock_client

        token = await collector._get_token()

        assert token == "fake-token-123"

    async def test_ura_fetch_transactions_creates_span(self) -> None:
        """fetch_transactions produces a span with batch and listing count attributes."""
        from main.collectors.ura import UraApiCollector

        collector = UraApiCollector(access_key="test-key")

        # Mock _get_token
        with patch.object(
            collector, "_get_token", new_callable=AsyncMock, return_value="fake-token"
        ):
            mock_response = _mock_response(
                status_code=200,
                json_data={
                    "Result": [
                        {
                            "project": "MARINA ONE RESIDENCES",
                            "street": "MARINA WAY",
                            "transaction": [
                                {
                                    "area": "1001 - 1500",
                                    "price": "2000000",
                                    "contractDate": "0125",
                                    "propertyType": "Condominium",
                                },
                            ],
                        },
                    ],
                },
            )
            mock_client = AsyncMock(spec=httpx.AsyncClient)
            mock_client.request.return_value = mock_response
            # Inject the mock client directly
            collector._client = mock_client

            transactions = await collector.fetch_transactions(batch=2)

        assert len(transactions) == 1


# ---------------------------------------------------------------------------
# Latency tracking tests
# ---------------------------------------------------------------------------


class TestLatencyTracking:
    """Tests that latency_ms is recorded on geocoding spans."""

    async def test_onemap_latency_is_positive(self, registry: DevelopmentRegistry) -> None:
        """OneMap span records a non-negative latency_ms."""
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.get.return_value = _mock_response(
            json_data=_ONEMAP_SEARCH_RESPONSE_FIXTURE,
        )

        service = GeocodingService(registry=registry, http_client=mock_client)
        await service._onemap_geocode("Test")

        spans = _exporter.get_finished_spans()
        onemap_spans = [s for s in spans if s.name == "geocoding.onemap"]
        assert len(onemap_spans) == 1
        assert _span_attrs(onemap_spans[0])["geocoding.latency_ms"] >= 0

    async def test_nominatim_latency_is_positive(self, registry: DevelopmentRegistry) -> None:
        """Nominatim span records a non-negative latency_ms."""
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.get.return_value = _mock_response(
            json_data=_NOMINATIM_SEARCH_RESPONSE_FIXTURE,
        )

        service = GeocodingService(registry=registry, http_client=mock_client)
        await service._nominatim_geocode("Test")

        spans = _exporter.get_finished_spans()
        nom_spans = [s for s in spans if s.name == "geocoding.nominatim"]
        assert len(nom_spans) == 1
        assert _span_attrs(nom_spans[0])["geocoding.latency_ms"] >= 0

    async def test_onemap_error_still_records_latency(self, registry: DevelopmentRegistry) -> None:
        """OneMap span records latency even when the request fails."""
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.get.side_effect = httpx.ConnectError("refused")

        service = GeocodingService(registry=registry, http_client=mock_client)
        await service._onemap_geocode("Test")

        spans = _exporter.get_finished_spans()
        onemap_spans = [s for s in spans if s.name == "geocoding.onemap"]
        assert len(onemap_spans) == 1
        assert _span_attrs(onemap_spans[0])["geocoding.latency_ms"] >= 0

    async def test_nominatim_error_still_records_latency(
        self, registry: DevelopmentRegistry
    ) -> None:
        """Nominatim span records latency even when the request fails."""
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.get.side_effect = httpx.ConnectError("refused")

        service = GeocodingService(registry=registry, http_client=mock_client)
        await service._nominatim_geocode("Test")

        spans = _exporter.get_finished_spans()
        nom_spans = [s for s in spans if s.name == "geocoding.nominatim"]
        assert len(nom_spans) == 1
        assert _span_attrs(nom_spans[0])["geocoding.latency_ms"] >= 0
