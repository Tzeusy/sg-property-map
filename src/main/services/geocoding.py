"""Geocoding enrichment service with tiered lookup and persistent cache.

Resolves lat/lon for listing addresses using a cascade of providers:
1. Development registry (shortlist.yaml coordinates)
2. geocode_cache table (previously resolved)
3. OneMap API (Singapore government geocoding)
4. OpenStreetMap Nominatim fallback

Results are cached in the geocode_cache table for reuse across runs.
All external API calls are instrumented with OpenTelemetry spans.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx
from opentelemetry.trace import Span, StatusCode
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from main.config.logging import get_logger
from main.config.shortlist import DevelopmentRegistry, load_registry
from main.models.geocode_cache import GeocodeCache
from main.telemetry.setup import get_tracer

logger = get_logger(__name__, service="geocoding")

_TRACER_NAME = "property-agent.services.geocoding"

# OneMap API (Singapore government geocoding service)
_ONEMAP_URL = "https://www.onemap.gov.sg/api/common/elastic/search"
_ONEMAP_AUTH_URL = "https://www.onemap.gov.sg/api/auth/post/getToken"

# OpenStreetMap Nominatim (fallback)
_NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"

# Nominatim requires a custom User-Agent per their usage policy
_NOMINATIM_USER_AGENT = "property-agent/0.1.0"

# Nominatim usage policy: max 1 request per second.
# Use 1.5s to avoid 429s — the public API enforces the limit aggressively
# and network jitter can cause bursts that appear sub-second server-side.
_NOMINATIM_MIN_INTERVAL = 1.5

# Retry/cooldown policy for external geocoding providers.
_GEOCODE_TRANSIENT_STATUSES = frozenset({408, 500, 502, 503, 504})
_ONEMAP_AUTH_FAILURE_STATUSES = frozenset({401, 403})
_NOMINATIM_THROTTLE_STATUSES = frozenset({403, 429})

_PROVIDER_FAILURE_RATE_LIMIT = "rate_limit"
_PROVIDER_FAILURE_AUTH = "auth"
_PROVIDER_FAILURE_TRANSIENT = "transient"

_PROVIDER_BACKOFF_BASE_SECONDS = {
    _PROVIDER_FAILURE_RATE_LIMIT: 5.0,
    _PROVIDER_FAILURE_AUTH: 15.0,
    _PROVIDER_FAILURE_TRANSIENT: 2.0,
}
_PROVIDER_BACKOFF_CAP_SECONDS = 300.0
_PROVIDER_CIRCUIT_THRESHOLD = 3
_PROVIDER_CIRCUIT_MIN_COOLDOWN_SECONDS = 120.0
_PROVIDER_CIRCUIT_CAP_SECONDS = 900.0


@dataclass(frozen=True)
class GeoResult:
    """Resolved geocoding result."""

    lat: float
    lon: float
    provider: str
    confidence: float


@dataclass(frozen=True)
class GeocodeResolutionDiagnostics:
    """Resolution outcome plus provider attempt signals for property cooldowns."""

    result: GeoResult | None
    onemap_attempted: bool
    onemap_succeeded: bool
    nominatim_attempted: bool
    nominatim_succeeded: bool


@dataclass(frozen=True)
class _ProviderLookupOutcome:
    """Internal provider lookup result for property-level failure accounting."""

    result: GeoResult | None
    property_attempted: bool
    provider: str = ""


@dataclass
class _OneMapToken:
    """Cached OneMap access token with expiry."""

    access_token: str
    expiry: datetime


@dataclass
class _ProviderRuntimeState:
    """Runtime cooldown/backoff state for one external geocode provider."""

    last_call: float = 0.0
    consecutive_failures: int = 0
    cooldown_until: float = 0.0
    last_failure_reason: str | None = None


class OneMapTokenManager:
    """Manages OneMap API authentication tokens.

    Tokens are obtained via email/password and cached until expiry.
    Auth failures are cached for 5 minutes to avoid hammering the endpoint.
    """

    _FAILURE_COOLDOWN = 300.0  # seconds to wait after auth failure

    def __init__(
        self,
        email: str,
        password: str,
        http_client: httpx.AsyncClient,
    ) -> None:
        self._email = email
        self._password = password
        self._client = http_client
        self._token: _OneMapToken | None = None
        self._last_failure: float = 0.0

    @property
    def is_configured(self) -> bool:
        """Return True if credentials are available."""
        return bool(self._email and self._password)

    @property
    def has_recent_failure(self) -> bool:
        """Return True when auth failed and the cooldown window is still active."""
        return bool(
            self._last_failure and (time.monotonic() - self._last_failure < self._FAILURE_COOLDOWN)
        )

    async def get_token(self) -> str | None:
        """Return a valid access token, refreshing if expired.

        Returns None if credentials are not configured or auth fails.
        Caches failures for 5 minutes to avoid repeated bad requests.
        """
        if not self.is_configured:
            return None

        if self._token and self._token.expiry > datetime.now(UTC):
            return self._token.access_token

        # Don't retry auth if we recently failed
        if self.has_recent_failure:
            return None

        tracer = get_tracer(_TRACER_NAME)
        with tracer.start_as_current_span("geocoding.onemap_auth") as span:
            try:
                resp = await self._client.post(
                    _ONEMAP_AUTH_URL,
                    json={"email": self._email, "password": self._password},
                )
                resp.raise_for_status()
                data = resp.json()
                token = data.get("access_token", "")
                expiry_str = data.get("expiry_timestamp", "")
                if not token:
                    span.set_status(StatusCode.ERROR, "No access_token in response")
                    logger.warning("onemap_auth_no_token")
                    self._last_failure = time.monotonic()
                    return None

                # Parse expiry — OneMap returns a Unix timestamp string
                try:
                    expiry = datetime.fromtimestamp(float(expiry_str), tz=UTC)
                except (ValueError, TypeError):
                    # Default to 3 days from now if expiry is unparseable
                    from datetime import timedelta

                    expiry = datetime.now(UTC) + timedelta(days=3)

                self._token = _OneMapToken(access_token=token, expiry=expiry)
                self._last_failure = 0.0
                span.set_status(StatusCode.OK)
                logger.debug("onemap_auth_success")
                return token
            except (httpx.HTTPError, ValueError) as exc:
                span.set_status(StatusCode.ERROR, str(exc))
                logger.warning("onemap_auth_failed", error=str(exc))
                self._last_failure = time.monotonic()
                return None


# Pattern to extract real project name from garbled portal strings like:
# "2 Bed Condo for Rent inOne Shenton" → "One Shenton"
# "Common Room (Condo) for Rent inThe Sail @ Marina Bay" → "The Sail @ Marina Bay"
# "Condo for Room Rent: One Shenton" → "One Shenton"
_GARBLED_RENT_PATTERN = re.compile(r"(?:.*?\bfor (?:Rent|Sale) in)(.+)$", re.IGNORECASE)
_GARBLED_ROOM_RENT_PATTERN = re.compile(r"(?:.*?\bfor Room Rent:\s*)(.+)$", re.IGNORECASE)

# OneMap rate limit: 250 req/min official, we cap at 200 for safety
_ONEMAP_MIN_INTERVAL = 60.0 / 200  # 0.3 seconds between requests


def _extract_project_name(project: str) -> str:
    """Extract the real project name from garbled upstream strings.

    Some historical records contain prefixed project names like
    "2 Bed Condo for Rent inOne Shenton" — this extracts "One Shenton".
    Returns the original string if no garbled pattern is detected.
    """
    m = _GARBLED_RENT_PATTERN.match(project)
    if m:
        return m.group(1).strip()
    m = _GARBLED_ROOM_RENT_PATTERN.match(project)
    if m:
        return m.group(1).strip()
    return project


def _make_lookup_key(project: str | None, address: str | None) -> str:
    """Build a normalised lookup key from project name and/or address."""
    parts = [p.strip().lower() for p in (project, address) if p]
    return " | ".join(parts)


class GeocodingService:
    """Tiered geocoding with persistent cache."""

    def __init__(
        self,
        registry: DevelopmentRegistry | None = None,
        http_client: httpx.AsyncClient | None = None,
        onemap_email: str = "",
        onemap_password: str = "",
    ) -> None:
        self._registry = registry
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(timeout=10.0)
        self._onemap_tokens = OneMapTokenManager(onemap_email, onemap_password, self._client)
        self._onemap_state = _ProviderRuntimeState()
        self._nominatim_state = _ProviderRuntimeState()

    @property
    def registry(self) -> DevelopmentRegistry:
        if self._registry is None:
            self._registry = load_registry()
        return self._registry

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def resolve(
        self,
        session: AsyncSession,
        project: str | None,
        address: str | None,
    ) -> GeoResult | None:
        diagnostics = await self.resolve_with_diagnostics(session, project, address)
        return diagnostics.result

    async def resolve_with_diagnostics(
        self,
        session: AsyncSession,
        project: str | None,
        address: str | None,
    ) -> GeocodeResolutionDiagnostics:
        """Resolve lat/lon for a listing, checking each tier in order.

        Returns GeoResult on success, None if all tiers fail.
        On success from an API provider, persists the result to geocode_cache.
        """
        if not project and not address:
            return GeocodeResolutionDiagnostics(
                result=None,
                onemap_attempted=False,
                onemap_succeeded=False,
                nominatim_attempted=False,
                nominatim_succeeded=False,
            )

        # Clean garbled project names (e.g. "2 Bed Condo for Rent inOne Shenton")
        if project:
            project = _extract_project_name(project)

        tracer = get_tracer(_TRACER_NAME)
        with tracer.start_as_current_span(
            "geocoding.resolve",
            attributes={
                "geocoding.project": project or "",
                "geocoding.address": address or "",
            },
        ) as span:
            # Tier 1: Development registry (shortlist.yaml coordinates)
            if project:
                dev = self.registry.match(project)
                if dev and dev.lat is not None and dev.lon is not None:
                    span.set_attribute("geocoding.cache_hit", True)
                    span.set_attribute("geocoding.provider", "registry")
                    span.set_status(StatusCode.OK)
                    logger.debug(
                        "geocode_resolved",
                        provider="registry",
                        project=project,
                    )
                    return GeocodeResolutionDiagnostics(
                        result=GeoResult(
                            lat=dev.lat,
                            lon=dev.lon,
                            provider="registry",
                            confidence=1.0,
                        ),
                        onemap_attempted=False,
                        onemap_succeeded=False,
                        nominatim_attempted=False,
                        nominatim_succeeded=False,
                    )

            # Tier 2: geocode_cache table
            lookup_key = _make_lookup_key(project, address)
            cached = await self._lookup_cache(session, lookup_key)
            if cached:
                span.set_attribute("geocoding.cache_hit", True)
                span.set_attribute("geocoding.provider", cached.provider)
                span.set_status(StatusCode.OK)
                logger.debug(
                    "geocode_resolved",
                    provider=cached.provider,
                    cache_hit=True,
                    project=project,
                )
                return GeocodeResolutionDiagnostics(
                    result=cached,
                    onemap_attempted=False,
                    onemap_succeeded=False,
                    nominatim_attempted=False,
                    nominatim_succeeded=False,
                )

            span.set_attribute("geocoding.cache_hit", False)

            # Tier 3: OneMap API
            search_term = address or project or ""
            onemap = await self._onemap_geocode(search_term)
            if onemap.result:
                await self._save_cache(
                    session,
                    lookup_key,
                    project,
                    address,
                    onemap.result,
                )
                span.set_attribute("geocoding.provider", "onemap")
                span.set_status(StatusCode.OK)
                return GeocodeResolutionDiagnostics(
                    result=onemap.result,
                    onemap_attempted=onemap.property_attempted,
                    onemap_succeeded=True,
                    nominatim_attempted=False,
                    nominatim_succeeded=False,
                )

            # Tier 4: OpenStreetMap Nominatim fallback
            nominatim = await self._nominatim_geocode(search_term)
            if nominatim.result:
                await self._save_cache(
                    session,
                    lookup_key,
                    project,
                    address,
                    nominatim.result,
                )
                span.set_attribute("geocoding.provider", "nominatim")
                span.set_status(StatusCode.OK)
                return GeocodeResolutionDiagnostics(
                    result=nominatim.result,
                    onemap_attempted=onemap.property_attempted,
                    onemap_succeeded=False,
                    nominatim_attempted=nominatim.property_attempted,
                    nominatim_succeeded=True,
                )

            logger.warning(
                "geocode_failed",
                project=project,
                address=address,
            )
            span.set_attribute("geocoding.provider", "none")
            span.set_status(StatusCode.ERROR, "All geocoding tiers failed")
            return GeocodeResolutionDiagnostics(
                result=None,
                onemap_attempted=onemap.property_attempted,
                onemap_succeeded=False,
                nominatim_attempted=nominatim.property_attempted,
                nominatim_succeeded=False,
            )

    @staticmethod
    def _compute_cooldown_seconds(
        *,
        failure_reason: str,
        consecutive_failures: int,
    ) -> tuple[float, bool]:
        """Compute adaptive cooldown and whether the provider circuit is open."""
        base = _PROVIDER_BACKOFF_BASE_SECONDS.get(
            failure_reason,
            _PROVIDER_BACKOFF_BASE_SECONDS[_PROVIDER_FAILURE_TRANSIENT],
        )
        backoff = min(
            base * (2 ** max(0, consecutive_failures - 1)),
            _PROVIDER_BACKOFF_CAP_SECONDS,
        )
        circuit_open = consecutive_failures >= _PROVIDER_CIRCUIT_THRESHOLD
        if circuit_open:
            circuit_cooldown = min(
                _PROVIDER_CIRCUIT_MIN_COOLDOWN_SECONDS
                * (2 ** (consecutive_failures - _PROVIDER_CIRCUIT_THRESHOLD)),
                _PROVIDER_CIRCUIT_CAP_SECONDS,
            )
            backoff = max(backoff, circuit_cooldown)
        return backoff, circuit_open

    async def _enter_provider_window(
        self,
        *,
        provider: str,
        state: _ProviderRuntimeState,
        min_interval_seconds: float,
        span: Span,
    ) -> bool:
        """Enforce provider cooldown and per-provider minimum request interval."""
        now = time.monotonic()
        remaining = state.cooldown_until - now
        if remaining > 0:
            span.set_attribute("geocoding.cooldown_remaining_s", remaining)
            span.add_event(
                "provider_cooldown",
                attributes={
                    "geocoding.service": provider,
                    "geocoding.cooldown_remaining_s": remaining,
                    "geocoding.failure_reason": state.last_failure_reason or "",
                },
            )
            logger.warning(
                "geocode_provider_cooldown",
                provider=provider,
                cooldown_remaining_s=round(remaining, 2),
                failure_reason=state.last_failure_reason,
                consecutive_failures=state.consecutive_failures,
                action="waiting",
            )
            await asyncio.sleep(remaining)
            now = time.monotonic()

        elapsed = now - state.last_call
        if elapsed < min_interval_seconds:
            await asyncio.sleep(min_interval_seconds - elapsed)
        state.last_call = time.monotonic()
        return True

    def _record_provider_success(
        self,
        *,
        provider: str,
        state: _ProviderRuntimeState,
        span: Span,
    ) -> None:
        """Reset provider failure state after a successful upstream response."""
        if state.consecutive_failures > 0:
            logger.info(
                "geocode_provider_recovered",
                provider=provider,
                prior_failures=state.consecutive_failures,
            )
        state.consecutive_failures = 0
        state.cooldown_until = 0.0
        state.last_failure_reason = None
        span.set_attribute("geocoding.cooldown_seconds", 0.0)

    def _record_provider_failure(
        self,
        *,
        provider: str,
        state: _ProviderRuntimeState,
        failure_reason: str,
        span: Span,
        http_status: int | None = None,
    ) -> None:
        """Track adaptive cooldown/backoff for provider failures."""
        state.consecutive_failures += 1
        state.last_failure_reason = failure_reason
        cooldown_seconds, circuit_open = self._compute_cooldown_seconds(
            failure_reason=failure_reason,
            consecutive_failures=state.consecutive_failures,
        )
        state.cooldown_until = max(state.cooldown_until, time.monotonic() + cooldown_seconds)

        span.set_attribute("geocoding.failure_reason", failure_reason)
        span.set_attribute("geocoding.cooldown_seconds", cooldown_seconds)
        span.set_attribute("geocoding.consecutive_failures", state.consecutive_failures)
        span.add_event(
            "provider_failure",
            attributes={
                "geocoding.service": provider,
                "geocoding.failure_reason": failure_reason,
                "geocoding.cooldown_seconds": cooldown_seconds,
                "geocoding.consecutive_failures": state.consecutive_failures,
                "http.status_code": http_status if http_status is not None else 0,
            },
        )
        if circuit_open:
            span.add_event(
                "circuit_open",
                attributes={
                    "geocoding.service": provider,
                    "geocoding.failure_reason": failure_reason,
                    "geocoding.cooldown_seconds": cooldown_seconds,
                    "geocoding.consecutive_failures": state.consecutive_failures,
                },
            )

        logger.warning(
            "geocode_provider_failure",
            provider=provider,
            failure_reason=failure_reason,
            http_status=http_status,
            cooldown_seconds=round(cooldown_seconds, 2),
            circuit_open=circuit_open,
            consecutive_failures=state.consecutive_failures,
        )

    async def _lookup_cache(self, session: AsyncSession, lookup_key: str) -> GeoResult | None:
        stmt = select(GeocodeCache).where(GeocodeCache.lookup_key == lookup_key)
        async with self._cache_session(session) as cache_session:
            row = (await cache_session.execute(stmt)).scalar_one_or_none()
        if row is None:
            return None
        return GeoResult(
            lat=row.lat,
            lon=row.lon,
            provider=row.provider,
            confidence=row.confidence or 0.0,
        )

    async def _save_cache(
        self,
        session: AsyncSession,
        lookup_key: str,
        project: str | None,
        address: str | None,
        result: GeoResult,
    ) -> None:
        entry = GeocodeCache(
            lookup_key=lookup_key,
            project=project,
            address=address,
            lat=result.lat,
            lon=result.lon,
            provider=result.provider,
            confidence=result.confidence,
        )
        async with self._cache_session(session) as cache_session:
            cache_session.add(entry)
            try:
                await cache_session.commit()
            except IntegrityError:
                await cache_session.rollback()

    @asynccontextmanager
    async def _cache_session(
        self,
        session: AsyncSession,
    ) -> AsyncIterator[AsyncSession]:
        bind = session.bind
        if bind is None:
            raise RuntimeError("GeocodingService requires a session bound to an async engine")

        factory = async_sessionmaker(
            bind=bind,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
        async with factory() as cache_session:
            yield cache_session

    async def _onemap_geocode(self, search_term: str) -> _ProviderLookupOutcome:
        """Query the Singapore OneMap API.

        Enforces a minimum interval between requests to stay within
        the 250 req/min rate limit (capped at 200 for safety).
        """
        tracer = get_tracer(_TRACER_NAME)
        with tracer.start_as_current_span(
            "geocoding.onemap",
            attributes={
                "geocoding.service": "onemap",
                "geocoding.endpoint": _ONEMAP_URL,
                "geocoding.search_term": search_term,
            },
        ) as span:
            can_call = await self._enter_provider_window(
                provider="onemap",
                state=self._onemap_state,
                min_interval_seconds=_ONEMAP_MIN_INTERVAL,
                span=span,
            )
            if not can_call:
                span.set_status(StatusCode.ERROR, "Provider cooldown active")
                return _ProviderLookupOutcome(
                    result=None, property_attempted=False, provider="onemap"
                )

            # Obtain auth token (returns None if credentials not configured)
            token = await self._onemap_tokens.get_token()
            if (
                self._onemap_tokens.is_configured
                and token is None
                and self._onemap_tokens.has_recent_failure
            ):
                self._record_provider_failure(
                    provider="onemap",
                    state=self._onemap_state,
                    failure_reason=_PROVIDER_FAILURE_AUTH,
                    span=span,
                )
                span.set_status(StatusCode.ERROR, "OneMap auth unavailable")
                return _ProviderLookupOutcome(
                    result=None, property_attempted=False, provider="onemap"
                )

            headers: dict[str, str] = {}
            if token:
                headers["Authorization"] = f"Bearer {token}"

            # OneMap is Singapore-only; strip trailing ", Singapore" or
            # ", Singapore XXXXXX" (with postal code) which cause zero-result
            # responses from the elastic search endpoint.
            onemap_query = re.sub(
                r",\s*Singapore(?:\s+\d{6})?\s*$", "", search_term, flags=re.IGNORECASE
            )

            start = time.monotonic()
            try:
                resp = await self._client.get(
                    _ONEMAP_URL,
                    params={
                        "searchVal": onemap_query,
                        "returnGeom": "Y",
                        "getAddrDetails": "Y",
                    },
                    headers=headers or None,
                )
                elapsed_ms = (time.monotonic() - start) * 1000
                span.set_attribute("geocoding.latency_ms", elapsed_ms)
                span.set_attribute("http.status_code", resp.status_code)

                if resp.status_code == 429:
                    self._record_provider_failure(
                        provider="onemap",
                        state=self._onemap_state,
                        failure_reason=_PROVIDER_FAILURE_RATE_LIMIT,
                        span=span,
                        http_status=429,
                    )
                    span.add_event(
                        "rate_limit",
                        attributes={"http.status_code": 429, "geocoding.service": "onemap"},
                    )
                    span.set_status(StatusCode.ERROR, "Rate limited (429)")
                    logger.warning(
                        "geocode_rate_limited",
                        provider="onemap",
                        latency_ms=round(elapsed_ms, 1),
                    )
                    return _ProviderLookupOutcome(
                        result=None, property_attempted=False, provider="onemap"
                    )

                if resp.status_code in _ONEMAP_AUTH_FAILURE_STATUSES:
                    self._record_provider_failure(
                        provider="onemap",
                        state=self._onemap_state,
                        failure_reason=_PROVIDER_FAILURE_AUTH,
                        span=span,
                        http_status=resp.status_code,
                    )
                    span.set_status(
                        StatusCode.ERROR,
                        f"Authentication failure ({resp.status_code})",
                    )
                    return _ProviderLookupOutcome(
                        result=None, property_attempted=False, provider="onemap"
                    )

                if resp.status_code in _GEOCODE_TRANSIENT_STATUSES:
                    self._record_provider_failure(
                        provider="onemap",
                        state=self._onemap_state,
                        failure_reason=_PROVIDER_FAILURE_TRANSIENT,
                        span=span,
                        http_status=resp.status_code,
                    )
                    span.set_status(
                        StatusCode.ERROR,
                        f"Transient upstream failure ({resp.status_code})",
                    )
                    return _ProviderLookupOutcome(
                        result=None, property_attempted=False, provider="onemap"
                    )

                resp.raise_for_status()
                data = resp.json()
            except (httpx.TimeoutException, httpx.ConnectError) as exc:
                elapsed_ms = (time.monotonic() - start) * 1000
                span.set_attribute("geocoding.latency_ms", elapsed_ms)
                self._record_provider_failure(
                    provider="onemap",
                    state=self._onemap_state,
                    failure_reason=_PROVIDER_FAILURE_TRANSIENT,
                    span=span,
                )
                span.set_status(StatusCode.ERROR, str(exc))
                logger.debug(
                    "geocode_api_error",
                    provider="onemap",
                    search_term=search_term,
                    exc_info=True,
                )
                return _ProviderLookupOutcome(
                    result=None, property_attempted=False, provider="onemap"
                )
            except (httpx.HTTPStatusError, httpx.HTTPError, ValueError) as exc:
                elapsed_ms = (time.monotonic() - start) * 1000
                span.set_attribute("geocoding.latency_ms", elapsed_ms)
                if isinstance(exc, httpx.HTTPStatusError):
                    status_code = exc.response.status_code
                    span.set_attribute("http.status_code", status_code)
                    if status_code == 429:
                        span.add_event(
                            "rate_limit",
                            attributes={
                                "http.status_code": 429,
                                "geocoding.service": "onemap",
                            },
                        )
                span.set_status(StatusCode.ERROR, str(exc))
                logger.debug(
                    "geocode_api_error",
                    provider="onemap",
                    search_term=search_term,
                    exc_info=True,
                )
                return _ProviderLookupOutcome(
                    result=None, property_attempted=False, provider="onemap"
                )

            self._record_provider_success(
                provider="onemap",
                state=self._onemap_state,
                span=span,
            )

            results = data.get("results", [])
            if not results:
                span.set_attribute("geocoding.result_count", 0)
                span.set_status(StatusCode.OK)
                return _ProviderLookupOutcome(
                    result=None, property_attempted=True, provider="onemap"
                )

            span.set_attribute("geocoding.result_count", len(results))
            top = results[0]
            try:
                lat = float(top["LATITUDE"])
                lon = float(top["LONGITUDE"])
            except (KeyError, ValueError):
                span.set_status(StatusCode.ERROR, "Failed to parse coordinates")
                return _ProviderLookupOutcome(
                    result=None, property_attempted=False, provider="onemap"
                )

            logger.debug(
                "geocode_resolved",
                provider="onemap",
                search_term=search_term,
                latency_ms=round(elapsed_ms, 1),
            )
            span.set_status(StatusCode.OK)
            return _ProviderLookupOutcome(
                result=GeoResult(lat=lat, lon=lon, provider="onemap", confidence=0.9),
                property_attempted=True,
                provider="onemap",
            )

    async def _nominatim_geocode(self, search_term: str) -> _ProviderLookupOutcome:
        """Query OpenStreetMap Nominatim as a fallback.

        Enforces a minimum interval of 1 second between requests per
        Nominatim's usage policy.
        """
        tracer = get_tracer(_TRACER_NAME)
        with tracer.start_as_current_span(
            "geocoding.nominatim",
            attributes={
                "geocoding.service": "nominatim",
                "geocoding.endpoint": _NOMINATIM_URL,
                "geocoding.search_term": search_term,
            },
        ) as span:
            can_call = await self._enter_provider_window(
                provider="nominatim",
                state=self._nominatim_state,
                min_interval_seconds=_NOMINATIM_MIN_INTERVAL,
                span=span,
            )
            if not can_call:
                span.set_status(StatusCode.ERROR, "Provider cooldown active")
                return _ProviderLookupOutcome(
                    result=None, property_attempted=False, provider="nominatim"
                )

            start = time.monotonic()
            try:
                resp = await self._client.get(
                    _NOMINATIM_URL,
                    params={
                        "q": f"{search_term}, Singapore",
                        "format": "json",
                        "limit": "1",
                        "countrycodes": "sg",
                    },
                    headers={"User-Agent": _NOMINATIM_USER_AGENT},
                )
                elapsed_ms = (time.monotonic() - start) * 1000
                span.set_attribute("geocoding.latency_ms", elapsed_ms)
                span.set_attribute("http.status_code", resp.status_code)

                if resp.status_code in _NOMINATIM_THROTTLE_STATUSES:
                    self._record_provider_failure(
                        provider="nominatim",
                        state=self._nominatim_state,
                        failure_reason=_PROVIDER_FAILURE_RATE_LIMIT,
                        span=span,
                        http_status=resp.status_code,
                    )
                    span.add_event(
                        "rate_limit",
                        attributes={
                            "http.status_code": resp.status_code,
                            "geocoding.service": "nominatim",
                        },
                    )
                    span.set_status(
                        StatusCode.ERROR,
                        f"Rate limited ({resp.status_code})",
                    )
                    logger.warning(
                        "geocode_rate_limited",
                        provider="nominatim",
                        latency_ms=round(elapsed_ms, 1),
                    )
                    return _ProviderLookupOutcome(
                        result=None, property_attempted=False, provider="nominatim"
                    )

                if resp.status_code in _GEOCODE_TRANSIENT_STATUSES:
                    self._record_provider_failure(
                        provider="nominatim",
                        state=self._nominatim_state,
                        failure_reason=_PROVIDER_FAILURE_TRANSIENT,
                        span=span,
                        http_status=resp.status_code,
                    )
                    span.set_status(
                        StatusCode.ERROR,
                        f"Transient upstream failure ({resp.status_code})",
                    )
                    return _ProviderLookupOutcome(
                        result=None, property_attempted=False, provider="nominatim"
                    )

                resp.raise_for_status()
                data = resp.json()
            except (httpx.TimeoutException, httpx.ConnectError) as exc:
                elapsed_ms = (time.monotonic() - start) * 1000
                span.set_attribute("geocoding.latency_ms", elapsed_ms)
                self._record_provider_failure(
                    provider="nominatim",
                    state=self._nominatim_state,
                    failure_reason=_PROVIDER_FAILURE_TRANSIENT,
                    span=span,
                )
                span.set_status(StatusCode.ERROR, str(exc))
                logger.debug(
                    "geocode_api_error",
                    provider="nominatim",
                    search_term=search_term,
                    exc_info=True,
                )
                return _ProviderLookupOutcome(
                    result=None, property_attempted=False, provider="nominatim"
                )
            except (httpx.HTTPStatusError, httpx.HTTPError, ValueError) as exc:
                elapsed_ms = (time.monotonic() - start) * 1000
                span.set_attribute("geocoding.latency_ms", elapsed_ms)
                if isinstance(exc, httpx.HTTPStatusError):
                    status_code = exc.response.status_code
                    span.set_attribute("http.status_code", status_code)
                    if status_code == 429:
                        span.add_event(
                            "rate_limit",
                            attributes={
                                "http.status_code": 429,
                                "geocoding.service": "nominatim",
                            },
                        )
                span.set_status(StatusCode.ERROR, str(exc))
                logger.debug(
                    "geocode_api_error",
                    provider="nominatim",
                    search_term=search_term,
                    exc_info=True,
                )
                return _ProviderLookupOutcome(
                    result=None, property_attempted=False, provider="nominatim"
                )

            self._record_provider_success(
                provider="nominatim",
                state=self._nominatim_state,
                span=span,
            )

            if not data:
                span.set_attribute("geocoding.result_count", 0)
                span.set_status(StatusCode.OK)
                return _ProviderLookupOutcome(
                    result=None, property_attempted=True, provider="nominatim"
                )

            span.set_attribute("geocoding.result_count", len(data))
            top = data[0]
            try:
                lat = float(top["lat"])
                lon = float(top["lon"])
            except (KeyError, ValueError):
                span.set_status(StatusCode.ERROR, "Failed to parse coordinates")
                return _ProviderLookupOutcome(
                    result=None, property_attempted=False, provider="nominatim"
                )

            logger.debug(
                "geocode_resolved",
                provider="nominatim",
                search_term=search_term,
                latency_ms=round(elapsed_ms, 1),
            )
            span.set_status(StatusCode.OK)
            return _ProviderLookupOutcome(
                result=GeoResult(
                    lat=lat,
                    lon=lon,
                    provider="nominatim",
                    confidence=0.7,
                ),
                property_attempted=True,
                provider="nominatim",
            )


def create_geocoding_service(
    registry: DevelopmentRegistry | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> GeocodingService:
    """Factory that builds a GeocodingService with credentials from settings.

    Reads ``ONEMAP_EMAIL`` and ``ONEMAP_PASSWORD`` from the application
    settings so callers don't need to wire credentials manually.
    """
    from main.config.settings import get_settings

    settings = get_settings()
    if registry is None:
        registry = load_registry()
    return GeocodingService(
        registry=registry,
        http_client=http_client,
        onemap_email=settings.onemap_email,
        onemap_password=settings.onemap_password,
    )
