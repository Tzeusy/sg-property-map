"""URA (Urban Redevelopment Authority) API collector for private residential transactions.

Fetches transaction data from the URA Data Service, normalizes it to the
Transaction ORM model, and persists deduplicated records to the database.

Includes rate limiting with staggered delays between batch fetches and
exponential backoff on transient failures.
"""

from __future__ import annotations

import asyncio
import json as _json
import random
import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse

import httpx
from pyproj import Transformer
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from main.config.logging import get_logger
from main.heatmap.filter_semantics import classify_property_class
from main.models.property import Property
from main.models.transaction import Transaction
from main.services.property_resolver import (
    PropertyResolver,
    normalize_property_name,
    promote_property_class,
    promote_property_coordinates,
    promote_property_tenure,
)

logger = get_logger(__name__, portal="URA")


@dataclass
class UraSyncResult:
    """Summary of a URA transaction sync operation."""

    inserted: int = 0
    total_fetched: int = 0
    duplicates_skipped: int = 0
    failed_batches: tuple[str, ...] = ()


class UraHostCooldownError(RuntimeError):
    """Raised when the URA host is in cooldown after repeated 429/403 responses."""


class UraCollectionError(RuntimeError):
    """Raised when one or more URA sale batches or rental quarters fail."""

    def __init__(
        self,
        message: str,
        *,
        failures: tuple[str, ...],
        result: UraSyncResult,
    ) -> None:
        super().__init__(message)
        self.failures = failures
        self.result = result


_URA_USER_AGENT = "PropertyAgent/1.0 (https://github.com/Tzeusy/sg-property-map)"
_TOKEN_URL = "https://eservice.ura.gov.sg/uraDataService/insertNewToken/v1"
_TRANSACTION_URL = "https://eservice.ura.gov.sg/uraDataService/invokeUraDS/v1"

_SERVICE_BY_SCOPE: dict[str, str] = {
    "sale": "PMI_Resi_Transaction",
    "rental": "PMI_Resi_Rental",
}
_SALE_SCOPE = "sale"
_RENTAL_SCOPE = "rental"
_ALL_SCOPE = "all"

# Number of batches the URA API exposes (1-4, covering different postal districts)
_MAX_BATCH = 4
# Number of years of rental data to fetch (URA keeps ~5 years)
_RENTAL_LOOKBACK_YEARS = 5
# Maximum tuples per dedup IN clause to avoid PostgreSQL stack overflow
_DEDUP_CHUNK_SIZE = 5000

# URA API rate limiting defaults
_BATCH_DELAY_MIN = 2.0  # minimum seconds between batch requests
_BATCH_DELAY_MAX = 5.0  # maximum seconds between batch requests
_RETRY_BASE = 1.0       # base backoff in seconds (>= 1s per source-safety policy)
_RETRY_MAX = 60.0       # maximum backoff in seconds (<= 60s per source-safety policy)
_MAX_RETRIES = 3        # number of retries per request (max 4 attempts <= 5)
_TRANSIENT_STATUS_CODES = frozenset({408, 429, 500, 502, 503, 504})
_COOLDOWN_STATUS_CODES = frozenset({403, 429})
_COOLDOWN_THRESHOLD = 2
_COOLDOWN_SECONDS = 60.0


_SQM_TO_SQFT = 10.7639
UraDatasetScope = Literal["sale", "rental", "all"]
AreaBandKind = Literal["exact", "band", "open_low", "open_high"]

# Pattern: "99 yrs lease commencing from 2013" or "999 yrs lease commencing from 1885"
_TENURE_LEASE_PATTERN = re.compile(
    r"(\d+)\s*yrs?\s*lease\s*commencing\s*from\s*(\d{4})",
    re.IGNORECASE,
)


_LONGEST_STORED_LEASE_YEARS = 32_767


def parse_tenure_lease(tenure: str) -> tuple[int | None, int | None]:
    """Extract lease total years and commencement year from a URA tenure string.

    Returns:
        ``(lease_total_years, lease_commence_year)`` or ``(None, None)``
        for freehold or unparseable strings.
    """
    if not tenure:
        return None, None
    m = _TENURE_LEASE_PATTERN.search(tenure)
    if m:
        total_years = int(m.group(1))
        # URA lists some land as 999,999 years: freehold in effect, and too long to store.
        if total_years <= _LONGEST_STORED_LEASE_YEARS:
            return total_years, int(m.group(2))
    return None, None


def svy21_to_wgs84(x: object, y: object) -> tuple[float, float] | None:
    """Latitude and longitude of a URA project's easting and northing, or None if unusable."""
    try:
        easting, northing = float(str(x)), float(str(y))
    except ValueError:
        return None
    if not (0 < easting < 60_000 and 10_000 < northing < 60_000):
        return None
    lon, lat = _svy21().transform(easting, northing)
    return round(lat, 7), round(lon, 7)


@lru_cache(maxsize=1)
def _svy21() -> Transformer:
    return Transformer.from_crs("EPSG:3414", "EPSG:4326", always_xy=True)


def _rental_ref_periods(lookback_years: int = _RENTAL_LOOKBACK_YEARS) -> list[str]:
    """Generate quarterly refPeriod values for the last *lookback_years* years.

    Returns a list like ``["21q1", "21q2", ..., "26q1"]`` covering from
    *lookback_years* ago up to the current quarter (inclusive).
    """
    now = datetime.now(UTC)
    current_year = now.year
    current_quarter = (now.month - 1) // 3 + 1
    start_year = current_year - lookback_years

    periods: list[str] = []
    for year in range(start_year, current_year + 1):
        for quarter in range(1, 5):
            if year == current_year and quarter > current_quarter:
                break
            # URA uses 2-digit year: 2025 → "25"
            periods.append(f"{year % 100:02d}q{quarter}")
    return periods
_UraSingleDatasetScope = Literal["sale", "rental"]


def _naive(dt: object) -> object:
    """Strip tzinfo from a datetime for consistent fingerprint hashing."""
    if isinstance(dt, datetime) and dt.tzinfo is not None:
        return dt.replace(tzinfo=None)
    return dt


def _fingerprint(txn: Transaction) -> tuple[object, ...]:
    """Build a dataset-specific dedup fingerprint for a transaction."""
    if txn.rent_sgd is not None:
        return (
            _RENTAL_SCOPE,
            txn.project,
            _naive(txn.contract_date),
            txn.size_sqft,
            txn.rent_sgd,
        )
    return (
        _SALE_SCOPE,
        txn.project,
        _naive(txn.contract_date),
        txn.size_sqft,
        txn.price_sgd,
    )


def parse_area_bound(area: str) -> tuple[float, AreaBandKind]:
    """Parse a URA area string (sqm) into ``(size_sqft, bound_kind)``.

    Preserves open-ended bound direction so ``<=100`` / ``<=50`` / ``<50``
    are distinguished from ``>300`` / ``>=300``.
    """
    # URA returns area in various formats:
    #   Sale:   "101 - 150"  (range with spaces)
    #   Rental: "190-200"    (compact range)
    #   Rental: ">300"       (open upper bound)
    #   Rental: "<=100"      (open lower bound)
    stripped = area.strip()

    if stripped.startswith(">="):
        return float(stripped[2:]) * _SQM_TO_SQFT, "open_high"
    if stripped.startswith(">"):
        return float(stripped[1:]) * _SQM_TO_SQFT, "open_high"
    if stripped.startswith("<="):
        return float(stripped[2:]) * _SQM_TO_SQFT, "open_low"
    if stripped.startswith("<"):
        return float(stripped[1:]) * _SQM_TO_SQFT, "open_low"
    if " - " in stripped:
        parts = stripped.split(" - ", maxsplit=1)
        return ((float(parts[0]) + float(parts[1])) / 2.0) * _SQM_TO_SQFT, "band"
    if "-" in stripped:
        parts = stripped.split("-", maxsplit=1)
        return ((float(parts[0]) + float(parts[1])) / 2.0) * _SQM_TO_SQFT, "band"
    return float(stripped) * _SQM_TO_SQFT, "exact"


def parse_area_sqft(area: str) -> float:
    """Parse the URA area string (sqm) and return sqft.

    The URA API returns area in square metres as a string range like
    ``"101 - 150"`` or a single number like ``"60"``.  This function
    computes the midpoint (if a range) and converts to square feet.

    Args:
        area: Area string in sqm, e.g. ``"101 - 150"`` or ``"60"``.

    Returns:
        Area in square feet.

    Raises:
        ValueError: If *area* cannot be parsed as a numeric range.
    """
    return parse_area_bound(area)[0]


def parse_contract_date(contract_date: str) -> datetime:
    """Parse the URA ``contractDate`` field from MMYY format to a datetime.

    The URA API encodes contract dates as a four-character string in MMYY
    format, e.g. ``"0125"`` means January 2025.  The returned datetime is
    set to the first day of that month at midnight UTC.

    Args:
        contract_date: Four-character MMYY string.

    Returns:
        A timezone-aware ``datetime`` (UTC) for the first of the month.

    Raises:
        ValueError: If *contract_date* is not a valid MMYY string.
    """
    if len(contract_date) != 4:
        msg = f"Expected 4-character MMYY string, got {contract_date!r}"
        raise ValueError(msg)

    month = int(contract_date[:2])
    year_short = int(contract_date[2:])
    # URA uses two-digit year; assume 2000s for values < 100
    year = 2000 + year_short

    return datetime(year, month, 1, tzinfo=UTC)


def normalize_property_type(raw_type: str) -> str:
    """Normalize URA property type strings to a consistent short label.

    Args:
        raw_type: Property type from the URA API, e.g. ``"Condominium"``,
            ``"Apartment"``, ``"Executive Condominium"``.

    Returns:
        Normalized property type string (``"condo"`` for most residential).
    """
    lowered = raw_type.strip().lower()
    if lowered in {"condominium", "apartment", "executive condominium"}:
        return "condo"
    return lowered


class UraApiCollector:
    """Collector for URA private residential transaction data.

    Uses the URA Data Service REST API to fetch transaction records,
    normalize them into ``Transaction`` ORM objects, and persist them
    with deduplication.

    Implements staggered delays between batch fetches and exponential
    backoff with jitter on transient API failures (429, 5xx, timeouts).

    Args:
        access_key: URA API access key (from developer registration).
        batch_delay_min: Minimum seconds between consecutive batch fetches.
        batch_delay_max: Maximum seconds between consecutive batch fetches.
        max_retries: Maximum number of retry attempts per API call.
    """

    _SOURCE_PORTAL = "URA"

    def __init__(
        self,
        access_key: str,
        batch_delay_min: float = _BATCH_DELAY_MIN,
        batch_delay_max: float = _BATCH_DELAY_MAX,
        max_retries: int = _MAX_RETRIES,
    ) -> None:
        self._access_key = access_key
        self._batch_delay_min = batch_delay_min
        self._batch_delay_max = batch_delay_max
        self._max_retries = max_retries
        self._client: httpx.AsyncClient | None = None
        self._cached_token: str | None = None
        self._host_block_counts: dict[str, int] = {}
        self._host_cooldown_until: dict[str, float] = {}

    async def _ensure_client(self) -> httpx.AsyncClient:
        """Return or create a shared httpx client for connection reuse."""
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=60.0,
                headers={"User-Agent": _URA_USER_AGENT},
            )
        return self._client

    def _check_host_cooldown(self, host: str) -> None:
        until = self._host_cooldown_until.get(host)
        if until is None:
            return
        remaining = until - time.monotonic()
        if remaining > 0:
            raise UraHostCooldownError(
                f"URA host {host!r} is in cooldown for {remaining:.1f}s "
                "after repeated 429/403 responses"
            )
        self._host_cooldown_until.pop(host, None)

    def _record_host_block(self, host: str, status: int) -> bool:
        count = self._host_block_counts.get(host, 0) + 1
        if count >= _COOLDOWN_THRESHOLD:
            self._host_block_counts.pop(host, None)
            self._host_cooldown_until[host] = time.monotonic() + _COOLDOWN_SECONDS
            logger.warning(
                "ura_host_cooldown_triggered",
                host=host,
                status_code=status,
                cooldown_seconds=_COOLDOWN_SECONDS,
            )
            return True
        self._host_block_counts[host] = count
        return False

    @staticmethod
    def _parse_retry_after(header_value: str | None) -> float | None:
        if not header_value:
            return None
        cleaned = header_value.strip()
        if not cleaned:
            return None
        try:
            return max(_RETRY_BASE, min(_RETRY_MAX, float(cleaned)))
        except ValueError:
            pass
        try:
            dt = parsedate_to_datetime(cleaned)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            delta = (dt - datetime.now(UTC)).total_seconds()
            return max(_RETRY_BASE, min(_RETRY_MAX, delta))
        except (TypeError, ValueError):
            return None

    @classmethod
    def _bounded_backoff(cls, attempt: int, retry_after: str | None = None) -> float:
        parsed_retry = cls._parse_retry_after(retry_after)
        if parsed_retry is not None:
            return parsed_retry
        base = min(_RETRY_MAX, _RETRY_BASE * (2 ** (attempt - 1)))
        high = min(_RETRY_MAX, base * 1.5)
        return max(_RETRY_BASE, min(_RETRY_MAX, random.uniform(base, high)))

    async def close(self) -> None:
        """Close the shared httpx client and clear cached token."""
        if self._client is not None:
            await self._client.aclose()
            self._client = None
        self._cached_token = None

    async def _request_with_backoff(
        self,
        method: str,
        url: str,
        **kwargs: object,
    ) -> httpx.Response:
        """Execute an HTTP request with exponential backoff on transient errors.

        Retries on 429, 5xx, and timeout exceptions up to max_retries times.

        Args:
            method: HTTP method (GET or POST).
            url: The URL to request.
            **kwargs: Passed through to httpx.AsyncClient.request.

        Returns:
            The successful httpx.Response.

        Raises:
            httpx.HTTPStatusError: After all retries exhausted.
            httpx.TimeoutException: After all retries exhausted.
        """
        client = await self._ensure_client()
        host = (urlparse(url).hostname or "eservice.ura.gov.sg").lower()
        self._check_host_cooldown(host)
        last_exc: Exception | None = None
        attempts = 1 + self._max_retries

        for attempt in range(1, attempts + 1):
            retry_after: str | None = None
            try:
                response = await client.request(method, url, **kwargs)  # type: ignore[arg-type]
                response.raise_for_status()
                self._host_block_counts.pop(host, None)
                return response
            except httpx.TimeoutException as exc:
                last_exc = exc
                logger.warning(
                    "URA API timeout %s %s (attempt %d/%d): %s",
                    method, url, attempt, attempts, exc,
                )
            except httpx.TransportError as exc:
                last_exc = exc
                logger.warning(
                    "URA API transport error %s %s (attempt %d/%d): %s",
                    method, url, attempt, attempts, exc,
                )
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                if status in _COOLDOWN_STATUS_CODES and self._record_host_block(host, status):
                    raise
                if status in _TRANSIENT_STATUS_CODES or status >= 500:
                    last_exc = exc
                    retry_after = exc.response.headers.get("Retry-After")
                    logger.warning(
                        "URA API error %d %s %s (attempt %d/%d)",
                        status, method, url, attempt, attempts,
                    )
                else:
                    raise

            if attempt < attempts:
                jittered = self._bounded_backoff(attempt, retry_after=retry_after)
                logger.info("URA API backing off %.2fs before retry", jittered)
                await asyncio.sleep(jittered)

        assert last_exc is not None  # pragma: no cover
        raise last_exc  # pragma: no cover

    async def _get_token(self) -> str:
        """Return a cached or freshly fetched daily access token.

        URA tokens are valid for a full day, so we cache the first successful
        result and reuse it for all subsequent requests within the same
        collector lifecycle.  This avoids redundant token fetches when
        iterating over many batches or quarters.

        Returns:
            The access token string.

        Raises:
            httpx.HTTPStatusError: On non-2xx responses after retries.
            KeyError: If the response does not contain the expected ``Result`` field.
        """
        if self._cached_token is not None:
            return self._cached_token

        response = await self._request_with_backoff(
            "GET",
            _TOKEN_URL,
            headers={"AccessKey": self._access_key},
        )
        content_type = response.headers.get("content-type", "")
        if "json" not in content_type:
            msg = (
                f"URA token endpoint returned non-JSON response "
                f"(Content-Type: {content_type}, HTTP {response.status_code}). "
                f"Check that URA_API_ACCESS_KEY is valid and the API is reachable."
            )
            raise httpx.DecodingError(msg)
        data = response.json()
        token = data.get("Result")
        if not token:
            msg = f"URA token response missing 'Result': {data}"
            raise KeyError(msg)
        self._cached_token = token
        logger.info("token_obtained")
        return token

    def _resolve_dataset_scope(
        self,
        dataset: UraDatasetScope,
    ) -> tuple[_UraSingleDatasetScope, ...]:
        """Expand dataset scope into one or more concrete service datasets."""
        if dataset == _SALE_SCOPE:
            return (_SALE_SCOPE,)
        if dataset == _RENTAL_SCOPE:
            return (_RENTAL_SCOPE,)
        if dataset == _ALL_SCOPE:
            return (_SALE_SCOPE, _RENTAL_SCOPE)
        msg = f"Unsupported dataset scope: {dataset!r}"
        raise ValueError(msg)

    async def fetch_transactions(
        self,
        batch: int = 1,
        *,
        dataset: _UraSingleDatasetScope = _SALE_SCOPE,
        ref_period: str | None = None,
    ) -> list[dict]:
        """Fetch raw transaction records from the URA API.

        Sale data is split by postal district into batches (1-4).
        Rental data is split by reference quarter (``refPeriod``, format
        ``yyqN`` e.g. ``25q1`` for 2025 Q1).

        Args:
            batch: Batch number (1-4) — used for sale dataset only.
            dataset: ``"sale"`` or ``"rental"``.
            ref_period: Quarter reference period (e.g. ``"25q1"``) — used
                for rental dataset only.

        Returns:
            List of raw transaction dictionaries from the API response.

        Raises:
            httpx.HTTPStatusError: On non-2xx responses after retries.
        """
        token = await self._get_token()
        params: dict[str, str] = {"service": _SERVICE_BY_SCOPE[dataset]}
        if dataset == _RENTAL_SCOPE:
            if ref_period is None:
                msg = "ref_period is required for rental dataset"
                raise ValueError(msg)
            params["refPeriod"] = ref_period
        else:
            params["batch"] = str(batch)

        label = ref_period if dataset == _RENTAL_SCOPE else f"batch {batch}"
        response = await self._request_with_backoff(
            "GET",
            _TRANSACTION_URL,
            headers={
                "AccessKey": self._access_key,
                "Token": token,
            },
            params=params,
        )
        # URA responses occasionally contain non-UTF-8 bytes (e.g. Latin-1
        # encoded project names).  Decode with replacement to avoid crashing.
        raw_bytes = response.content
        try:
            text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            text = raw_bytes.decode("utf-8", errors="replace")
            logger.warning(
                "non_utf8_response_decoded_with_replacement",
                dataset=dataset,
                label=label,
            )
        data = _json.loads(text)
        results = data.get("Result", [])
        logger.info(
            "project_groups_fetched",
            count=len(results),
            dataset=dataset,
            label=label,
        )

        # The URA response nests records under project groups.
        # Sales use the ``transaction`` key while rental payloads use
        # ``rental`` in some snapshots. Handle both consistently.
        transactions: list[dict] = []
        for project_group in results:
            project_name = project_group.get("project", "")
            street = project_group.get("street", "")
            tenure = project_group.get("tenure", "")
            records: list[dict] = []
            preferred_keys = (
                ("rental", "transaction")
                if dataset == _RENTAL_SCOPE
                else ("transaction", "rental")
            )
            for key in preferred_keys:
                value = project_group.get(key)
                if isinstance(value, list):
                    records = [item for item in value if isinstance(item, dict)]
                    break

            # Fallback for flat record responses.
            if not records and (
                "monthlyRent" in project_group
                or "rent" in project_group
                or "price" in project_group
            ):
                records = [project_group]

            for txn in records:
                # Attach project-level fields to each transaction record
                txn_copy = dict(txn)
                txn_copy.setdefault("project", project_name)
                txn_copy.setdefault("street", street)
                txn_copy.setdefault("tenure", tenure)
                txn_copy.setdefault("x", project_group.get("x"))
                txn_copy.setdefault("y", project_group.get("y"))
                transactions.append(txn_copy)

        logger.info(
            "transactions_extracted",
            count=len(transactions),
            dataset=dataset,
            label=label,
        )
        return transactions

    async def normalize_transaction(
        self,
        raw: dict,
        *,
        dataset: _UraSingleDatasetScope = _SALE_SCOPE,
    ) -> Transaction:
        """Convert a raw URA API transaction dict to a ``Transaction`` ORM object.

        Args:
            raw: A single transaction dictionary from the URA API.

        Returns:
            A ``Transaction`` ORM instance (not yet persisted).
        """
        area_key = "areaSqm" if dataset == _RENTAL_SCOPE else "area"
        area_str = str(raw.get(area_key, "0"))
        size_sqft, area_kind = parse_area_bound(area_str)

        contract_date_key = "leaseDate" if dataset == _RENTAL_SCOPE else "contractDate"
        contract_date_str = str(raw.get(contract_date_key, ""))
        contract_date = parse_contract_date(contract_date_str) if contract_date_str else None

        if dataset == _RENTAL_SCOPE:
            # URA rental API uses "rent" in newer responses and
            # "monthlyRent" in legacy responses.
            rent_raw = raw.get("monthlyRent") or raw.get("rent") or "0"
            monthly_rent = self._parse_money(rent_raw)
            price = None
            rent = monthly_rent
            psf = (
                monthly_rent / size_sqft
                if size_sqft > 0 and area_kind not in ("open_low", "open_high")
                else None
            )
        else:
            price_val = self._parse_money(raw.get("price", "0"))
            price = price_val
            rent = None
            psf = price_val / size_sqft if size_sqft > 0 else None

        bedroom_label = ""
        if dataset == _RENTAL_SCOPE:
            bedroom_raw = raw.get("noOfBedRoom")
            if bedroom_raw is not None:
                bedroom_clean = str(bedroom_raw).strip()
                if bedroom_clean and bedroom_clean not in {"-", "NA", "N/A"}:
                    bedroom_label = f" {bedroom_clean} bedroom"

        property_type_base = normalize_property_type(raw.get("propertyType", ""))
        property_type = f"{property_type_base}{bedroom_label}".strip()

        # Strip tzinfo to match naive DateTime columns (asyncpg is strict).
        naive_contract = (
            contract_date.replace(tzinfo=None) if contract_date else None
        )
        lat, lon = svy21_to_wgs84(raw.get("x"), raw.get("y")) or (None, None)
        tenure_raw = raw.get("tenure", "")
        lease_total_years, lease_commence_year = parse_tenure_lease(tenure_raw)
        return Transaction(
            project=raw.get("project", "").strip(),
            address=raw.get("street", "").strip(),
            size_sqft=size_sqft,
            property_type=property_type,
            price_sgd=price,
            rent_sgd=rent,
            psf=psf,
            contract_date=naive_contract,
            tenure=tenure_raw,
            floor_level=raw.get("floorRange", ""),
            district=raw.get("district", ""),
            source="URA",
            lat=lat,
            lon=lon,
            lease_commence_year=lease_commence_year,
            lease_total_years=lease_total_years,
            fetched_at=datetime.now(UTC).replace(tzinfo=None),
        )

    def _parse_money(self, value: object) -> float:
        """Parse URA monetary fields that may contain commas or currency text."""
        text = str(value).strip()
        if not text or text in {"-", "N/A", "NA"}:
            return 0.0
        cleaned = text.replace(",", "").replace("$", "")
        if cleaned.endswith("/mo"):
            cleaned = cleaned.removesuffix("/mo").strip()
        return float(cleaned)

    async def collect_and_persist(
        self,
        session: AsyncSession,
        *,
        dataset: UraDatasetScope = _SALE_SCOPE,
        timeout_seconds: int | None = None,
    ) -> UraSyncResult:
        """Fetch all batches, normalize, deduplicate, and persist to the database.

        Inserts a staggered delay between consecutive batch fetches to
        avoid overloading the URA API.  Deduplication is based on the tuple
        ``(project, contract_date, size_sqft, price_sgd)`` and is performed
        with a single bulk query rather than one query per transaction.

        Args:
            session: An active SQLAlchemy async session.
            timeout_seconds: Optional overall deadline in seconds.  If the
                operation does not complete within this time,
                ``asyncio.TimeoutError`` is raised.  ``None`` means no
                deadline (the default; the caller is responsible for
                enforcing one when needed).

        Returns:
            A :class:`UraSyncResult` with insert and dedup counts.

        Raises:
            asyncio.TimeoutError: When *timeout_seconds* is set and the
                operation exceeds the deadline.
        """
        async with asyncio.timeout(timeout_seconds):
            return await self._collect_and_persist_inner(session, dataset=dataset)

    async def _collect_and_persist_inner(
        self,
        session: AsyncSession,
        *,
        dataset: UraDatasetScope = _SALE_SCOPE,
    ) -> UraSyncResult:
        """Internal implementation of collect_and_persist without timeout wrapping.

        Fetches, normalises, deduplicates, and persists transactions
        incrementally — each batch (sale) or quarter (rental) is flushed
        to the database before moving to the next, keeping memory usage
        bounded and avoiding a single giant flush at the end.
        """
        datasets = self._resolve_dataset_scope(dataset)
        resolver = PropertyResolver()

        total_fetched = 0
        total_inserted = 0
        failures: list[str] = []
        # Pre-load ALL existing fingerprints in one query so per-batch
        # dedup is purely in-memory (no slow chunked IN-clause queries).
        fingerprints = await self._load_existing_fingerprints(session)
        # Cache canonical property resolutions for the full collector run
        # so repeat project names across batches/quarters resolve once.
        project_resolution_cache: dict[str, int] = {}

        try:
            for selected_dataset in datasets:
                if selected_dataset == _RENTAL_SCOPE:
                    fetched, ins, dataset_failures = await self._fetch_rental_quarters(
                        session,
                        selected_dataset,
                        fingerprints,
                        resolver,
                        project_resolution_cache,
                    )
                else:
                    fetched, ins, dataset_failures = await self._fetch_sale_batches(
                        session,
                        selected_dataset,
                        fingerprints,
                        resolver,
                        project_resolution_cache,
                    )
                total_fetched += fetched
                total_inserted += ins
                failures.extend(dataset_failures)
        finally:
            await self.close()

        duplicates_skipped = total_fetched - total_inserted
        result = UraSyncResult(
            inserted=total_inserted,
            total_fetched=total_fetched,
            duplicates_skipped=duplicates_skipped,
            failed_batches=tuple(failures),
        )
        if failures:
            logger.error(
                "transactions_collection_incomplete",
                dataset=dataset,
                total_fetched=total_fetched,
                inserted=total_inserted,
                failed_count=len(failures),
                failed_batches=failures[:10],
            )
            raise UraCollectionError(
                f"URA {dataset} collection failed for {len(failures)} batch(es)/quarter(s): "
                f"{', '.join(failures[:5])}",
                failures=tuple(failures),
                result=result,
            )

        logger.info(
            "transactions_persisted",
            dataset=dataset,
            total_fetched=total_fetched,
            inserted=total_inserted,
            duplicates_skipped=duplicates_skipped,
        )
        return result

    async def _load_existing_fingerprints(
        self,
        session: AsyncSession,
    ) -> set[tuple[object, ...]]:
        """Load all existing URA transaction fingerprints from the database.

        Runs a single query to fetch the dedup columns for every URA row in
        the ``transactions`` table and returns them as a set of tuples.
        Subsequent per-batch dedup is then purely in-memory.
        """
        stmt = select(
            Transaction.project,
            Transaction.contract_date,
            Transaction.size_sqft,
            Transaction.price_sgd,
            Transaction.rent_sgd,
        ).where(Transaction.source == self._SOURCE_PORTAL)
        result = await session.execute(stmt)
        fingerprints: set[tuple[object, ...]] = set()
        for row in result.all():
            if row.rent_sgd is not None:
                fingerprints.add((
                    _RENTAL_SCOPE, row.project,
                    _naive(row.contract_date),
                    row.size_sqft, row.rent_sgd,
                ))
            else:
                fingerprints.add((
                    _SALE_SCOPE, row.project,
                    _naive(row.contract_date),
                    row.size_sqft, row.price_sgd,
                ))
        logger.info(
            "existing_fingerprints_loaded",
            count=len(fingerprints),
        )
        return fingerprints

    async def _dedup_and_persist_batch(
        self,
        session: AsyncSession,
        transactions: list[Transaction],
        fingerprints: set[tuple[object, ...]],
        resolver: PropertyResolver,
        project_resolution_cache: dict[str, int],
        *,
        dataset: _UraSingleDatasetScope,
        label: str,
    ) -> tuple[int, int]:
        """Deduplicate and persist a batch of transactions.

        Dedup is purely in-memory against the pre-loaded fingerprint set.
        New records are bulk-inserted via a single INSERT statement.

        Args:
            session: Active SQLAlchemy async session.
            transactions: Normalised Transaction objects to persist.
            fingerprints: Running in-memory fingerprint set (mutated in place).
            project_resolution_cache: Cache shared across collector run for
                project->property_id resolution reuse.
            dataset: ``"sale"`` or ``"rental"``.
            label: Human-readable label for logging (e.g. ``"batch 2"``).

        Returns:
            ``(total_in_batch, inserted_count)`` tuple.
        """
        if not transactions:
            return 0, 0

        new_rows: list[dict] = []
        for txn in transactions:
            key = _fingerprint(txn)
            if key not in fingerprints:
                project_lookup = txn.project.strip() or (txn.address or "").strip()
                if not project_lookup:
                    logger.warning(
                        "skipping_unresolvable_transaction_without_project",
                        dataset=dataset,
                        label=label,
                    )
                    continue

                property_id = project_resolution_cache.get(project_lookup)
                if property_id is None:
                    resolution = await resolver.resolve(
                        session,
                        project_name=project_lookup,
                        source_system="ura",
                        unresolved_status="unresolved",
                    )
                    property_id = resolution.property_id
                    project_resolution_cache[project_lookup] = property_id
                    await promote_property_class(
                        session,
                        property_id=property_id,
                        property_class=classify_property_class(txn.property_type),
                    )
                    await promote_property_tenure(
                        session,
                        property_id=property_id,
                        tenure=txn.tenure,
                        lease_commence_year=txn.lease_commence_year,
                        lease_total_years=txn.lease_total_years,
                    )

                new_rows.append({
                    "property_id": property_id,
                    "project": txn.project,
                    "address": txn.address,
                    "size_sqft": txn.size_sqft,
                    "property_type": txn.property_type,
                    "price_sgd": txn.price_sgd,
                    "rent_sgd": txn.rent_sgd,
                    "psf": txn.psf,
                    "contract_date": txn.contract_date,
                    "tenure": txn.tenure,
                    "floor_level": txn.floor_level,
                    "district": txn.district,
                    "source": txn.source,
                    "lease_commence_year": txn.lease_commence_year,
                    "lease_total_years": txn.lease_total_years,
                    "fetched_at": txn.fetched_at,
                })
                fingerprints.add(key)

        await self._place_projects(session, transactions)
        inserted = len(new_rows)
        if new_rows:
            await session.execute(insert(Transaction), new_rows)
        logger.info(
            "batch_persisted",
            dataset=dataset,
            label=label,
            batch_size=len(transactions),
            inserted=inserted,
            duplicates_skipped=len(transactions) - inserted,
        )
        return len(transactions), inserted

    async def _place_projects(
        self,
        session: AsyncSession,
        transactions: list[Transaction],
    ) -> None:
        """Give each project the position URA publishes for it, replacing a geocoder's guess."""
        points: dict[str, set[tuple[float, float]]] = {}
        for txn in transactions:
            if txn.project.strip() and txn.lat is not None and txn.lon is not None:
                points.setdefault(txn.project.strip(), set()).add((txn.lat, txn.lon))
        for project, found in points.items():
            # A name with several positions covers several places, so none of them is its own.
            if len(found) > 1:
                continue
            # Only the project's own record: a near match belongs to another project.
            property_id = await session.scalar(
                select(Property.id).where(
                    Property.normalized_name_key == normalize_property_name(project)
                )
            )
            if property_id is None:
                continue
            lat, lon = next(iter(found))
            await promote_property_coordinates(
                session,
                property_id=property_id,
                lat=lat,
                lon=lon,
                coordinate_source="ura",
                replace=True,
            )

    async def _fetch_sale_batches(
        self,
        session: AsyncSession,
        selected_dataset: _UraSingleDatasetScope,
        fingerprints: set[tuple[object, ...]],
        resolver: PropertyResolver,
        project_resolution_cache: dict[str, int],
    ) -> tuple[int, int, list[str]]:
        """Fetch sale transactions across batches 1-4, persisting per batch."""
        total_fetched = 0
        total_inserted = 0
        failures: list[str] = []
        for batch in range(1, _MAX_BATCH + 1):
            if batch > 1:
                delay = random.uniform(
                    self._batch_delay_min, self._batch_delay_max
                )
                logger.debug(
                    "Staggering URA %s batch %d fetch by %.2fs",
                    selected_dataset,
                    batch,
                    delay,
                )
                await asyncio.sleep(delay)

            try:
                raw_txns = await self.fetch_transactions(
                    batch=batch, dataset=selected_dataset
                )
                transactions = await self._normalize_batch(
                    raw_txns, selected_dataset
                )
                fetched, inserted = await self._dedup_and_persist_batch(
                    session,
                    transactions,
                    fingerprints,
                    resolver,
                    project_resolution_cache,
                    dataset=selected_dataset, label=f"batch {batch}",
                )
                total_fetched += fetched
                total_inserted += inserted
            except UraHostCooldownError as exc:
                logger.error(
                    "batch_fetch_aborted_cooldown",
                    batch=batch,
                    dataset=selected_dataset,
                    error=str(exc),
                )
                failures.append(f"sale:batch-{batch} ({exc})")
                break
            except (
                httpx.HTTPStatusError,
                httpx.TransportError,
                httpx.DecodingError,
                KeyError,
                ValueError,
            ) as exc:
                logger.error(
                    "batch_fetch_failed",
                    batch=batch,
                    dataset=selected_dataset,
                    error=str(exc),
                )
                failures.append(f"sale:batch-{batch} ({exc})")
        return total_fetched, total_inserted, failures

    async def _fetch_rental_quarters(
        self,
        session: AsyncSession,
        selected_dataset: _UraSingleDatasetScope,
        fingerprints: set[tuple[object, ...]],
        resolver: PropertyResolver,
        project_resolution_cache: dict[str, int],
    ) -> tuple[int, int, list[str]]:
        """Fetch rental transactions across quarterly ref periods, persisting per quarter."""
        total_fetched = 0
        total_inserted = 0
        failures: list[str] = []
        periods = _rental_ref_periods()
        logger.info(
            "rental_fetch_plan",
            dataset=selected_dataset,
            quarters=len(periods),
            first=periods[0] if periods else None,
            last=periods[-1] if periods else None,
        )
        for idx, period in enumerate(periods):
            if idx > 0:
                delay = random.uniform(
                    self._batch_delay_min, self._batch_delay_max
                )
                logger.debug(
                    "Staggering URA rental %s fetch by %.2fs",
                    period,
                    delay,
                )
                await asyncio.sleep(delay)

            try:
                raw_txns = await self.fetch_transactions(
                    dataset=selected_dataset, ref_period=period
                )
                transactions = await self._normalize_batch(
                    raw_txns, selected_dataset
                )
                fetched, inserted = await self._dedup_and_persist_batch(
                    session,
                    transactions,
                    fingerprints,
                    resolver,
                    project_resolution_cache,
                    dataset=selected_dataset, label=period,
                )
                total_fetched += fetched
                total_inserted += inserted
            except UraHostCooldownError as exc:
                logger.error(
                    "rental_quarter_fetch_aborted_cooldown",
                    ref_period=period,
                    dataset=selected_dataset,
                    error=str(exc),
                )
                failures.append(f"rental:{period} ({exc})")
                break
            except (
                httpx.HTTPStatusError,
                httpx.TransportError,
                httpx.DecodingError,
                KeyError,
                ValueError,
            ) as exc:
                logger.error(
                    "rental_quarter_fetch_failed",
                    ref_period=period,
                    dataset=selected_dataset,
                    error=str(exc),
                )
                failures.append(f"rental:{period} ({exc})")
        return total_fetched, total_inserted, failures

    async def _normalize_batch(
        self,
        raw_txns: list[dict],
        dataset: _UraSingleDatasetScope,
    ) -> list[Transaction]:
        """Normalize raw transactions into Transaction objects."""
        transactions: list[Transaction] = []
        for raw in raw_txns:
            try:
                txn = await self.normalize_transaction(raw, dataset=dataset)
                transactions.append(txn)
            except (ValueError, KeyError) as exc:
                logger.warning(
                    "skipping_malformed_transaction",
                    raw_data=raw,
                    dataset=dataset,
                    error=str(exc),
                )
        return transactions
