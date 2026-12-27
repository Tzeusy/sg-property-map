"""Tests for the geocoding enrichment service."""

from __future__ import annotations

import time
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from main.config.shortlist import Development, DevelopmentRegistry
from main.models.geocode_cache import GeocodeCache
from main.services.geocoding import (
    _PROVIDER_CIRCUIT_MIN_COOLDOWN_SECONDS,
    _PROVIDER_FAILURE_AUTH,
    GeocodingService,
    _make_lookup_key,
    _ProviderLookupOutcome,
)


@pytest.fixture
def registry() -> DevelopmentRegistry:
    return DevelopmentRegistry([
        Development(
            canonical="One Shenton",
            aliases=["1 Shenton"],
            lat=1.2793,
            lon=103.8506,
        ),
        Development(canonical="No Coords Dev", aliases=[]),
    ])


@pytest.fixture
def geo_service(registry: DevelopmentRegistry) -> GeocodingService:
    return GeocodingService(registry=registry, http_client=httpx.AsyncClient())


def test_make_lookup_key_both() -> None:
    assert _make_lookup_key("One Shenton", "1 Shenton Way") == "one shenton | 1 shenton way"


def test_make_lookup_key_project_only() -> None:
    assert _make_lookup_key("One Shenton", None) == "one shenton"


def test_make_lookup_key_address_only() -> None:
    assert _make_lookup_key(None, "1 Shenton Way") == "1 shenton way"


def test_make_lookup_key_neither() -> None:
    assert _make_lookup_key(None, None) == ""


async def test_resolve_from_registry(
    geo_service: GeocodingService, db_session: AsyncSession
) -> None:
    """Tier 1: registry match returns coordinates immediately."""
    result = await geo_service.resolve(db_session, "One Shenton", None)
    assert result is not None
    assert result.provider == "registry"
    assert result.lat == 1.2793
    assert result.lon == 103.8506
    assert result.confidence == 1.0


async def test_resolve_registry_no_coords_falls_through(
    geo_service: GeocodingService, db_session: AsyncSession
) -> None:
    """Registry match without coords should fall through to cache/API."""
    with patch.object(geo_service, "_onemap_geocode", new_callable=AsyncMock) as mock_onemap:
        mock_onemap.return_value = _ProviderLookupOutcome(
            result=None,
            property_attempted=False,
        )
        with patch.object(
            geo_service, "_nominatim_geocode", new_callable=AsyncMock
        ) as mock_nom:
            mock_nom.return_value = _ProviderLookupOutcome(
                result=None,
                property_attempted=False,
            )
            result = await geo_service.resolve(db_session, "No Coords Dev", None)
    assert result is None
    mock_onemap.assert_called_once()


async def test_resolve_from_cache(
    geo_service: GeocodingService, db_session: AsyncSession
) -> None:
    """Tier 2: cached result is returned without hitting API."""
    # Pre-seed cache
    entry = GeocodeCache(
        lookup_key="test project | test address",
        project="Test Project",
        address="Test Address",
        lat=1.3000,
        lon=103.8000,
        provider="onemap",
        confidence=0.9,
    )
    db_session.add(entry)
    await db_session.flush()
    await db_session.commit()

    with patch.object(geo_service, "_onemap_geocode", new_callable=AsyncMock) as mock_api:
        result = await geo_service.resolve(db_session, "Test Project", "Test Address")

    assert result is not None
    assert result.provider == "onemap"
    assert result.lat == 1.3000
    mock_api.assert_not_called()


async def test_resolve_does_not_autoflush_caller_session(
    geo_service: GeocodingService,
    db_session: AsyncSession,
) -> None:
    property_row = GeocodeCache(
        lookup_key="existing lookup",
        project="Existing",
        address="Existing Address",
        lat=1.3,
        lon=103.8,
        provider="onemap",
        confidence=0.9,
    )
    db_session.add(property_row)
    await db_session.flush()

    pending_property = GeocodeCache(
        lookup_key="pending lookup",
        project="Pending",
        address="Pending Address",
        lat=1.31,
        lon=103.81,
        provider="onemap",
        confidence=0.9,
    )
    db_session.add(pending_property)
    await db_session.flush()

    pending_property.project = "Pending Updated"
    assert pending_property in db_session.dirty

    with (
        patch.object(
            geo_service,
            "_onemap_geocode",
            new_callable=AsyncMock,
            return_value=_ProviderLookupOutcome(result=None, property_attempted=False),
        ),
        patch.object(
            geo_service,
            "_nominatim_geocode",
            new_callable=AsyncMock,
            return_value=_ProviderLookupOutcome(result=None, property_attempted=False),
        ),
    ):
        await geo_service.resolve_with_diagnostics(
            db_session,
            project=None,
            address="Unknown Address",
        )

    assert pending_property in db_session.dirty


async def test_resolve_from_onemap(
    geo_service: GeocodingService, db_session: AsyncSession
) -> None:
    """Tier 3: OneMap API result is returned and cached."""
    from main.services.geocoding import GeoResult

    mock_result = GeoResult(lat=1.2800, lon=103.8500, provider="onemap", confidence=0.9)
    with patch.object(
        geo_service,
        "_onemap_geocode",
        new_callable=AsyncMock,
        return_value=_ProviderLookupOutcome(
            result=mock_result,
            property_attempted=True,
        ),
    ):
        result = await geo_service.resolve(db_session, None, "123 Test Street")

    assert result is not None
    assert result.provider == "onemap"

    # Verify it was cached
    stmt = select(GeocodeCache).where(GeocodeCache.lookup_key == "123 test street")
    cached = (await db_session.execute(stmt)).scalar_one_or_none()
    assert cached is not None
    assert cached.lat == 1.2800


async def test_resolve_onemap_fail_falls_to_nominatim(
    geo_service: GeocodingService, db_session: AsyncSession
) -> None:
    """Tier 4: Nominatim fallback when OneMap fails."""
    from main.services.geocoding import GeoResult

    mock_result = GeoResult(lat=1.2900, lon=103.8600, provider="nominatim", confidence=0.7)
    with (
        patch.object(
            geo_service,
            "_onemap_geocode",
            new_callable=AsyncMock,
            return_value=_ProviderLookupOutcome(result=None, property_attempted=False),
        ),
        patch.object(
            geo_service,
            "_nominatim_geocode",
            new_callable=AsyncMock,
            return_value=_ProviderLookupOutcome(
                result=mock_result,
                property_attempted=True,
            ),
        ),
    ):
        result = await geo_service.resolve(db_session, None, "456 Unknown St")

    assert result is not None
    assert result.provider == "nominatim"
    assert result.confidence == 0.7


async def test_resolve_all_tiers_fail(
    geo_service: GeocodingService, db_session: AsyncSession
) -> None:
    """All tiers fail: returns None."""
    with (
        patch.object(
            geo_service,
            "_onemap_geocode",
            new_callable=AsyncMock,
            return_value=_ProviderLookupOutcome(result=None, property_attempted=False),
        ),
        patch.object(
            geo_service,
            "_nominatim_geocode",
            new_callable=AsyncMock,
            return_value=_ProviderLookupOutcome(result=None, property_attempted=False),
        ),
    ):
        result = await geo_service.resolve(db_session, None, "Totally Unknown Place")
    assert result is None


async def test_resolve_no_input(
    geo_service: GeocodingService, db_session: AsyncSession
) -> None:
    """No project or address returns None immediately."""
    result = await geo_service.resolve(db_session, None, None)
    assert result is None


def _http_response(status_code: int, json_data: dict | list | None = None) -> httpx.Response:
    return httpx.Response(
        status_code=status_code,
        json=json_data if json_data is not None else {},
        request=httpx.Request("GET", "https://example.com"),
    )


async def test_onemap_repeated_rate_limit_opens_circuit(
    registry: DevelopmentRegistry,
) -> None:
    """Repeated OneMap throttling should trigger escalating cooldown and circuit-open."""
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.get.return_value = _http_response(429, {})
    service = GeocodingService(registry=registry, http_client=mock_client)

    with patch("main.services.geocoding.asyncio.sleep", new_callable=AsyncMock):
        for _ in range(3):
            # Advance to next attempt without waiting for cooldown in test runtime.
            service._onemap_state.cooldown_until = 0.0
            result = await service._onemap_geocode("Rate Limited Address")
            assert result.result is None

    assert service._onemap_state.consecutive_failures == 3
    remaining = service._onemap_state.cooldown_until - time.monotonic()
    assert remaining >= (_PROVIDER_CIRCUIT_MIN_COOLDOWN_SECONDS - 1.0)


async def test_onemap_401_records_auth_failure(
    registry: DevelopmentRegistry,
) -> None:
    """OneMap auth HTTP failures should count toward auth cooldown state."""
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.get.return_value = _http_response(401, {})
    service = GeocodingService(registry=registry, http_client=mock_client)

    with patch.object(service._onemap_tokens, "get_token", new_callable=AsyncMock) as mock_token:
        mock_token.return_value = "fake-token"
        result = await service._onemap_geocode("Auth Failure Address")

    assert result.result is None
    assert service._onemap_state.consecutive_failures == 1
    assert service._onemap_state.last_failure_reason == _PROVIDER_FAILURE_AUTH
    assert service._onemap_state.cooldown_until > time.monotonic()


async def test_nominatim_waits_for_provider_cooldown_before_call(
    registry: DevelopmentRegistry,
) -> None:
    """Nominatim requests should wait through cooldown before calling provider."""
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.get.return_value = _http_response(
        200,
        [{"lat": "1.3000", "lon": "103.8000"}],
    )
    service = GeocodingService(registry=registry, http_client=mock_client)
    service._nominatim_state.cooldown_until = time.monotonic() + 30.0

    with patch("main.services.geocoding.asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        result = await service._nominatim_geocode("Cooldown Address")

    assert result.result is not None
    assert result.property_attempted is True
    assert result.result.provider == "nominatim"
    mock_sleep.assert_awaited_once()
    assert mock_sleep.await_args is not None
    assert mock_sleep.await_args.args[0] > 0
    mock_client.get.assert_awaited_once()
