"""Tests for the fixture dataset.

Validates that the sample data module provides internally consistent,
realistic Singapore CBD listing data suitable for downstream test suites.
"""

from __future__ import annotations

import statistics

from test.fixtures.sample_data import (
    SHORTLISTED_PROJECTS,
    get_deal_fingerprint,
    get_duplicate_fingerprints,
    get_listing_fixtures,
    get_price_change_listing,
    get_source_fixtures,
    get_transaction_fixtures,
)

# ---------------------------------------------------------------------------
# Required fields for each entity type
# ---------------------------------------------------------------------------

_LISTING_REQUIRED_FIELDS = {
    "fingerprint",
    "source_id",
    "url",
    "project",
    "property_type",
}

_TRANSACTION_REQUIRED_FIELDS = {
    "project",
    "property_type",
    "psf",
    "contract_date",
    "source",
}


# ---------------------------------------------------------------------------
# Source fixtures
# ---------------------------------------------------------------------------


class TestSourceFixtures:
    def test_two_portals(self) -> None:
        sources = get_source_fixtures()
        assert len(sources) == 2

    def test_source_required_fields(self) -> None:
        for src in get_source_fixtures():
            assert "id" in src
            assert "name" in src
            assert "type" in src
            assert src["type"] == "portal"


# ---------------------------------------------------------------------------
# Listing fixtures
# ---------------------------------------------------------------------------


class TestListingFixtures:
    def test_listing_count(self) -> None:
        listings = get_listing_fixtures()
        assert len(listings) >= 8

    def test_listings_have_required_fields(self) -> None:
        for listing in get_listing_fixtures():
            missing = _LISTING_REQUIRED_FIELDS - listing.keys()
            assert not missing, (
                f"Listing {listing.get('fingerprint', '?')} missing: {missing}"
            )

    def test_listings_from_both_sources(self) -> None:
        source_ids = {lst["source_id"] for lst in get_listing_fixtures()}
        sources = get_source_fixtures()
        expected_ids = {s["id"] for s in sources}
        assert source_ids == expected_ids

    def test_all_projects_in_shortlist(self) -> None:
        projects = {lst["project"] for lst in get_listing_fixtures()}
        for project in projects:
            assert project in SHORTLISTED_PROJECTS, (
                f"{project!r} is not in the shortlist"
            )

    def test_realistic_rent_values(self) -> None:
        for listing in get_listing_fixtures():
            rent = listing.get("rent_sgd")
            if rent is not None:
                assert 2500 <= rent <= 8000, (
                    f"Rent ${rent} outside realistic CBD range "
                    f"for {listing['fingerprint']}"
                )

    def test_realistic_psf_values(self) -> None:
        for listing in get_listing_fixtures():
            psf = listing.get("psf")
            if psf is not None:
                assert 3.0 <= psf <= 9.0, (
                    f"PSF ${psf} outside realistic range "
                    f"for {listing['fingerprint']}"
                )

    def test_has_incomplete_listing(self) -> None:
        listings = get_listing_fixtures()
        incomplete = [lst for lst in listings if not lst["is_complete"]]
        assert len(incomplete) >= 1


# ---------------------------------------------------------------------------
# Duplicate detection
# ---------------------------------------------------------------------------


class TestDuplicates:
    def test_duplicate_fingerprints_exist_in_fixtures(self) -> None:
        listings = get_listing_fixtures()
        for dup_fp in get_duplicate_fingerprints():
            matches = [lst for lst in listings if lst["fingerprint"] == dup_fp]
            assert len(matches) >= 2, (
                f"Fingerprint {dup_fp!r} should appear in at least 2 listings"
            )

    def test_duplicates_span_different_sources(self) -> None:
        listings = get_listing_fixtures()
        for dup_fp in get_duplicate_fingerprints():
            source_ids = {
                lst["source_id"]
                for lst in listings
                if lst["fingerprint"] == dup_fp
            }
            assert len(source_ids) >= 2, (
                f"Duplicate {dup_fp!r} should come from at least 2 sources"
            )


# ---------------------------------------------------------------------------
# Deal detection
# ---------------------------------------------------------------------------


class TestDeal:
    def test_deal_fingerprint_exists(self) -> None:
        deal_fp = get_deal_fingerprint()
        listings = get_listing_fixtures()
        matches = [lst for lst in listings if lst["fingerprint"] == deal_fp]
        assert len(matches) == 1

    def test_deal_psf_below_median(self) -> None:
        listings = get_listing_fixtures()
        psf_values = [
            lst["psf"] for lst in listings if lst.get("psf") is not None
        ]
        median_psf = statistics.median(psf_values)

        deal_fp = get_deal_fingerprint()
        deal = next(lst for lst in listings if lst["fingerprint"] == deal_fp)
        assert deal["psf"] is not None
        assert deal["psf"] < median_psf, (
            f"Deal PSF {deal['psf']} should be below median {median_psf}"
        )


# ---------------------------------------------------------------------------
# Price change
# ---------------------------------------------------------------------------


class TestPriceChange:
    def test_price_change_has_required_keys(self) -> None:
        pc = get_price_change_listing()
        assert "fingerprint" in pc
        assert "old_rent" in pc
        assert "new_rent" in pc

    def test_price_change_is_a_reduction(self) -> None:
        pc = get_price_change_listing()
        assert pc["old_rent"] > pc["new_rent"]

    def test_price_change_listing_in_fixtures(self) -> None:
        pc = get_price_change_listing()
        listings = get_listing_fixtures()
        matches = [
            lst for lst in listings if lst["fingerprint"] == pc["fingerprint"]
        ]
        assert len(matches) == 1
        # The current rent should match the new (reduced) rent
        assert matches[0]["rent_sgd"] == pc["new_rent"]


# ---------------------------------------------------------------------------
# Transaction fixtures
# ---------------------------------------------------------------------------


class TestTransactionFixtures:
    def test_transaction_count(self) -> None:
        txns = get_transaction_fixtures()
        assert len(txns) >= 6

    def test_transactions_have_required_fields(self) -> None:
        for txn in get_transaction_fixtures():
            missing = _TRANSACTION_REQUIRED_FIELDS - txn.keys()
            assert not missing, (
                f"Transaction for {txn.get('project', '?')} missing: {missing}"
            )

    def test_transaction_projects_in_shortlist(self) -> None:
        projects = {txn["project"] for txn in get_transaction_fixtures()}
        for project in projects:
            assert project in SHORTLISTED_PROJECTS, (
                f"{project!r} is not in the shortlist"
            )

    def test_transaction_psf_realistic(self) -> None:
        for txn in get_transaction_fixtures():
            psf = txn.get("psf")
            if psf is not None:
                assert 3.0 <= psf <= 9.0, (
                    f"Transaction PSF ${psf} outside realistic range"
                )

    def test_transactions_within_90_days(self) -> None:
        from datetime import UTC, datetime, timedelta

        cutoff = datetime.now(UTC) - timedelta(days=91)
        for txn in get_transaction_fixtures():
            contract_date = txn.get("contract_date")
            if contract_date is not None:
                assert contract_date >= cutoff, (
                    f"Transaction date {contract_date} is older than 90 days"
                )

    def test_one_shenton_transactions(self) -> None:
        txns = get_transaction_fixtures()
        os_txns = [t for t in txns if t["project"] == "One Shenton"]
        assert len(os_txns) >= 5

    def test_v_on_shenton_transactions(self) -> None:
        txns = get_transaction_fixtures()
        vos_txns = [t for t in txns if t["project"] == "V on Shenton"]
        assert len(vos_txns) >= 2
