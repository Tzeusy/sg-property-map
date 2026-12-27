"""Fixture dataset for property-agent tests.

Provides realistic Singapore CBD rental listings across two portals
(PropertyGuru and 99.co), with known duplicates, a deal listing,
a price-change listing, and URA transaction benchmarks.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_NOW = datetime.now(UTC)
_30_DAYS_AGO = _NOW - timedelta(days=30)
_60_DAYS_AGO = _NOW - timedelta(days=60)
_90_DAYS_AGO = _NOW - timedelta(days=90)

# Shared fingerprint for the cross-portal duplicate pair
_DUPLICATE_FINGERPRINT = "fp-oneshenton-2br-700-unit1201"

# Fingerprint for the "deal" listing (PSF well below median)
_DEAL_FINGERPRINT = "fp-marinaone-3br-1100-deal"

# Fingerprint for the price-change listing
_PRICE_CHANGE_FINGERPRINT = "fp-vshenton-2br-study-850"

# Source IDs (used as foreign-key references in listing dicts)
_SOURCE_PG_ID = 1  # PropertyGuru
_SOURCE_99_ID = 2  # 99.co

# Shortlisted developments
SHORTLISTED_PROJECTS = [
    "One Shenton",
    "V on Shenton",
    "One Bernam",
    "Marina One Residences",
    "Marina View Residences",
]


# ---------------------------------------------------------------------------
# Source fixtures
# ---------------------------------------------------------------------------


def get_source_fixtures() -> list[dict]:
    """Return source dicts for two property portals."""
    return [
        {
            "id": _SOURCE_PG_ID,
            "name": "PropertyGuru",
            "type": "portal",
            "compliance_mode": "robots_txt",
            "collection_strategy": "http",
            "base_url": "https://www.propertyguru.com.sg",
            "rate_limit_rpm": 30,
        },
        {
            "id": _SOURCE_99_ID,
            "name": "99.co",
            "type": "portal",
            "compliance_mode": "robots_txt",
            "collection_strategy": "http",
            "base_url": "https://www.99.co",
            "rate_limit_rpm": 30,
        },
    ]


# ---------------------------------------------------------------------------
# Listing fixtures
# ---------------------------------------------------------------------------


def get_listing_fixtures() -> list[dict]:
    """Return listing dicts covering duplicates, deals, and price changes.

    Listings (9 total):
      1-2) PropertyGuru  - One Shenton 2BR ~700 sqft (one is the duplicate)
      3-4) 99.co         - One Shenton 2BR (one shares fingerprint with #1)
      5)   PropertyGuru  - V on Shenton 2BR+study (price-change listing)
      6)   99.co         - Marina One Residences 3BR (the deal listing)
      7)   PropertyGuru  - One Bernam 2BR
      8)   99.co         - Marina View Residences 2BR
      9)   PropertyGuru  - One Shenton 1BR (incomplete, missing size)
    """
    return [
        # -- One Shenton via PropertyGuru (duplicate #1) --
        {
            "fingerprint": _DUPLICATE_FINGERPRINT,
            "source_id": _SOURCE_PG_ID,
            "url": "https://www.propertyguru.com.sg/listing/one-shenton-12-01",
            "project": "One Shenton",
            "address": "1 Shenton Way, Singapore 068803",
            "size_sqft": 700.0,
            "property_type": "condo",
            "rent_sgd": 4200.0,
            "price_sgd": None,
            "bedrooms": 2,
            "study": False,
            "lat": 1.2793,
            "lon": 103.8506,
            "psf": 6.0,
            "is_complete": True,
            "first_seen_at": _60_DAYS_AGO,
            "last_seen_at": _NOW,
        },
        # -- One Shenton via PropertyGuru (unique) --
        {
            "fingerprint": "fp-oneshenton-2br-710-unit0805",
            "source_id": _SOURCE_PG_ID,
            "url": "https://www.propertyguru.com.sg/listing/one-shenton-08-05",
            "project": "One Shenton",
            "address": "1 Shenton Way, Singapore 068803",
            "size_sqft": 710.0,
            "property_type": "condo",
            "rent_sgd": 4500.0,
            "price_sgd": None,
            "bedrooms": 2,
            "study": False,
            "lat": 1.2793,
            "lon": 103.8506,
            "psf": 6.34,
            "is_complete": True,
            "first_seen_at": _30_DAYS_AGO,
            "last_seen_at": _NOW,
        },
        # -- One Shenton via 99.co (duplicate of listing #1 — same fingerprint) --
        {
            "fingerprint": _DUPLICATE_FINGERPRINT,
            "source_id": _SOURCE_99_ID,
            "url": "https://www.99.co/listing/one-shenton-12-01",
            "project": "One Shenton",
            "address": "1 Shenton Way, Singapore 068803",
            "size_sqft": 700.0,
            "property_type": "condo",
            "rent_sgd": 4200.0,
            "price_sgd": None,
            "bedrooms": 2,
            "study": False,
            "lat": 1.2793,
            "lon": 103.8506,
            "psf": 6.0,
            "is_complete": True,
            "first_seen_at": _60_DAYS_AGO,
            "last_seen_at": _NOW,
        },
        # -- One Shenton via 99.co (unique) --
        {
            "fingerprint": "fp-oneshenton-2br-680-unit1505",
            "source_id": _SOURCE_99_ID,
            "url": "https://www.99.co/listing/one-shenton-15-05",
            "project": "One Shenton",
            "address": "1 Shenton Way, Singapore 068803",
            "size_sqft": 680.0,
            "property_type": "condo",
            "rent_sgd": 4100.0,
            "price_sgd": None,
            "bedrooms": 2,
            "study": False,
            "lat": 1.2793,
            "lon": 103.8506,
            "psf": 6.03,
            "is_complete": True,
            "first_seen_at": _30_DAYS_AGO,
            "last_seen_at": _NOW,
        },
        # -- V on Shenton via PropertyGuru (2BR+study, price-change listing) --
        {
            "fingerprint": _PRICE_CHANGE_FINGERPRINT,
            "source_id": _SOURCE_PG_ID,
            "url": "https://www.propertyguru.com.sg/listing/v-on-shenton-20-03",
            "project": "V on Shenton",
            "address": "5 Shenton Way, Singapore 068814",
            "size_sqft": 850.0,
            "property_type": "condo",
            "rent_sgd": 5200.0,
            "price_sgd": None,
            "bedrooms": 2,
            "study": True,
            "lat": 1.2777,
            "lon": 103.8496,
            "psf": 6.12,
            "is_complete": True,
            "first_seen_at": _60_DAYS_AGO,
            "last_seen_at": _NOW,
        },
        # -- Marina One Residences via 99.co (3BR — the deal listing) --
        {
            "fingerprint": _DEAL_FINGERPRINT,
            "source_id": _SOURCE_99_ID,
            "url": "https://www.99.co/listing/marina-one-25-08",
            "project": "Marina One Residences",
            "address": "21 Marina Way, Singapore 018978",
            "size_sqft": 1100.0,
            "property_type": "condo",
            "rent_sgd": 4400.0,
            "price_sgd": None,
            "bedrooms": 3,
            "study": False,
            "lat": 1.2767,
            "lon": 103.8533,
            "psf": 4.0,
            "is_complete": True,
            "first_seen_at": _30_DAYS_AGO,
            "last_seen_at": _NOW,
        },
        # -- One Bernam via PropertyGuru --
        {
            "fingerprint": "fp-onebernam-2br-650-unit1002",
            "source_id": _SOURCE_PG_ID,
            "url": "https://www.propertyguru.com.sg/listing/one-bernam-10-02",
            "project": "One Bernam",
            "address": "1 Bernam Street, Singapore 078852",
            "size_sqft": 650.0,
            "property_type": "condo",
            "rent_sgd": 3800.0,
            "price_sgd": None,
            "bedrooms": 2,
            "study": False,
            "lat": 1.2739,
            "lon": 103.8437,
            "psf": 5.85,
            "is_complete": True,
            "first_seen_at": _30_DAYS_AGO,
            "last_seen_at": _NOW,
        },
        # -- Marina View Residences via 99.co --
        {
            "fingerprint": "fp-marinaview-2br-750-unit1803",
            "source_id": _SOURCE_99_ID,
            "url": "https://www.99.co/listing/marina-view-18-03",
            "project": "Marina View Residences",
            "address": "22 Marina View, Singapore 019959",
            "size_sqft": 750.0,
            "property_type": "condo",
            "rent_sgd": 5100.0,
            "price_sgd": None,
            "bedrooms": 2,
            "study": False,
            "lat": 1.2767,
            "lon": 103.8497,
            "psf": 6.80,
            "is_complete": True,
            "first_seen_at": _30_DAYS_AGO,
            "last_seen_at": _NOW,
        },
        # -- One Shenton via PropertyGuru (incomplete — missing size) --
        {
            "fingerprint": "fp-oneshenton-1br-unknown-unit0301",
            "source_id": _SOURCE_PG_ID,
            "url": "https://www.propertyguru.com.sg/listing/one-shenton-03-01",
            "project": "One Shenton",
            "address": "1 Shenton Way, Singapore 068803",
            "size_sqft": None,
            "property_type": "condo",
            "rent_sgd": 3000.0,
            "price_sgd": None,
            "bedrooms": 1,
            "study": False,
            "lat": 1.2793,
            "lon": 103.8506,
            "psf": None,
            "is_complete": False,
            "first_seen_at": _30_DAYS_AGO,
            "last_seen_at": _NOW,
        },
    ]


# ---------------------------------------------------------------------------
# URA Transaction fixtures
# ---------------------------------------------------------------------------


def get_transaction_fixtures() -> list[dict]:
    """Return URA rental transaction dicts for benchmark comparisons.

    Transactions cover One Shenton and V on Shenton, with contract dates
    within the last 90 days and realistic PSF values.
    """
    return [
        # -- One Shenton transactions (5) --
        {
            "project": "One Shenton",
            "address": "1 Shenton Way, Singapore 068803",
            "size_sqft": 700.0,
            "property_type": "condo",
            "price_sgd": None,
            "rent_sgd": 4200.0,
            "psf": 6.0,
            "contract_date": _30_DAYS_AGO,
            "tenure": "99-year Leasehold",
            "floor_level": "10-15",
            "district": "01",
            "source": "URA",
        },
        {
            "project": "One Shenton",
            "address": "1 Shenton Way, Singapore 068803",
            "size_sqft": 710.0,
            "property_type": "condo",
            "price_sgd": None,
            "rent_sgd": 4100.0,
            "psf": 5.77,
            "contract_date": _60_DAYS_AGO,
            "tenure": "99-year Leasehold",
            "floor_level": "05-10",
            "district": "01",
            "source": "URA",
        },
        {
            "project": "One Shenton",
            "address": "1 Shenton Way, Singapore 068803",
            "size_sqft": 690.0,
            "property_type": "condo",
            "price_sgd": None,
            "rent_sgd": 4500.0,
            "psf": 6.52,
            "contract_date": _30_DAYS_AGO,
            "tenure": "99-year Leasehold",
            "floor_level": "15-20",
            "district": "01",
            "source": "URA",
        },
        {
            "project": "One Shenton",
            "address": "1 Shenton Way, Singapore 068803",
            "size_sqft": 720.0,
            "property_type": "condo",
            "price_sgd": None,
            "rent_sgd": 4000.0,
            "psf": 5.56,
            "contract_date": _90_DAYS_AGO,
            "tenure": "99-year Leasehold",
            "floor_level": "01-05",
            "district": "01",
            "source": "URA",
        },
        {
            "project": "One Shenton",
            "address": "1 Shenton Way, Singapore 068803",
            "size_sqft": 700.0,
            "property_type": "condo",
            "price_sgd": None,
            "rent_sgd": 4350.0,
            "psf": 6.21,
            "contract_date": _60_DAYS_AGO,
            "tenure": "99-year Leasehold",
            "floor_level": "20-25",
            "district": "01",
            "source": "URA",
        },
        # -- V on Shenton transactions (3) --
        {
            "project": "V on Shenton",
            "address": "5 Shenton Way, Singapore 068814",
            "size_sqft": 850.0,
            "property_type": "condo",
            "price_sgd": None,
            "rent_sgd": 5300.0,
            "psf": 6.24,
            "contract_date": _30_DAYS_AGO,
            "tenure": "99-year Leasehold",
            "floor_level": "15-20",
            "district": "01",
            "source": "URA",
        },
        {
            "project": "V on Shenton",
            "address": "5 Shenton Way, Singapore 068814",
            "size_sqft": 840.0,
            "property_type": "condo",
            "price_sgd": None,
            "rent_sgd": 5000.0,
            "psf": 5.95,
            "contract_date": _60_DAYS_AGO,
            "tenure": "99-year Leasehold",
            "floor_level": "10-15",
            "district": "01",
            "source": "URA",
        },
        {
            "project": "V on Shenton",
            "address": "5 Shenton Way, Singapore 068814",
            "size_sqft": 860.0,
            "property_type": "condo",
            "price_sgd": None,
            "rent_sgd": 5500.0,
            "psf": 6.40,
            "contract_date": _90_DAYS_AGO,
            "tenure": "99-year Leasehold",
            "floor_level": "20-25",
            "district": "01",
            "source": "URA",
        },
    ]


# ---------------------------------------------------------------------------
# Helper / query functions
# ---------------------------------------------------------------------------


def get_duplicate_fingerprints() -> list[str]:
    """Return fingerprints that appear in listings from multiple portals."""
    return [_DUPLICATE_FINGERPRINT]


def get_deal_fingerprint() -> str:
    """Return the fingerprint of the listing identified as a deal.

    The deal listing has a PSF of $4.00/sqft — well below the median
    of the fixture set (~$6.00/sqft).
    """
    return _DEAL_FINGERPRINT


def get_price_change_listing() -> dict:
    """Return metadata for the listing with a known price change.

    The V on Shenton 2BR+study was originally listed at $5,500/month
    and later reduced to $5,200/month.
    """
    return {
        "fingerprint": _PRICE_CHANGE_FINGERPRINT,
        "old_rent": 5500.0,
        "new_rent": 5200.0,
    }
