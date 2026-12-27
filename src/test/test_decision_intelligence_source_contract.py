"""Contract tests for the proposed decision-intelligence source gate.

Spec: REQ-decision-intelligence-sources-001
Spec: REQ-decision-intelligence-sources-002
Spec: REQ-decision-intelligence-sources-003
Spec: REQ-decision-intelligence-sources-004
Spec: REQ-decision-intelligence-sources-005
Spec: REQ-decision-intelligence-sources-007
Spec: REQ-data-sources-013
Spec: REQ-data-sources-014
Spec: REQ-transaction-data-035
Spec: REQ-transaction-data-036
Spec: REQ-neighborhood-scoring-012
"""

from __future__ import annotations

import json
from decimal import ROUND_FLOOR, Decimal
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
REGISTRY_PATH = REPO_ROOT / "config" / "decision_intelligence_sources.json"
FIXTURE_PATH = (
    REPO_ROOT / "src" / "test" / "fixtures" / "decision_intelligence" / "source_shapes.json"
)
METRIC_CASES_PATH = (
    REPO_ROOT / "src" / "test" / "fixtures" / "decision_intelligence" / "metric_cases.json"
)
METRIC_CONTRACT_PATH = REPO_ROOT / "docs" / "decision-intelligence" / "metric-contracts.md"
GEODATA_SOURCES_PATH = REPO_ROOT / "config" / "geodata_sources.yaml"

REQUIRED_SOURCE_FIELDS = {
    "source_id",
    "domain",
    "decision",
    "stable_identifier",
    "canonical_url",
    "owner",
    "licence",
    "schema",
    "coverage",
    "cadence",
    "revision",
    "access",
    "expected_volume",
    "sample_ref",
    "fallback",
    "terms",
    "rationale",
    "safe_fetch",
}
EXPECTED_DOMAINS = {
    "market_regime",
    "future_supply",
    "cost_estimate",
    "commute_accessibility",
}


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def test_registry_is_complete_and_records_owner_approval() -> None:
    registry = _load_json(REGISTRY_PATH)

    assert registry["schema_version"] == "1.0.0"
    assert registry["status"] == "approved"
    approval = registry["owner_approval"]
    assert approval["approved_commit"] == "037cff0dc9ba251d32826f1fd78e75c98da208d3"
    assert approval["approver_role"] == "repository_owner"
    assert set(approval["scope"]) == {
        "accepted_rejected_source_set",
        "retention_defaults",
        "affordability_boundary",
        "commute_wording",
    }
    assert REPO_ROOT / registry["metric_fixture_ref"] == METRIC_CASES_PATH

    sources = registry["sources"]
    assert isinstance(sources, list)
    assert len(sources) >= 13
    assert {source["domain"] for source in sources} == EXPECTED_DOMAINS
    assert len({source["source_id"] for source in sources}) == len(sources)

    for source in sources:
        assert source.keys() >= REQUIRED_SOURCE_FIELDS
        assert source["rationale"]
        assert source["fallback"]
        assert source["terms"]
        assert source["access"]["auth"]


def test_registry_preserves_rejections_and_source_safe_defaults() -> None:
    registry = _load_json(REGISTRY_PATH)
    sources = {source["source_id"]: source for source in registry["sources"]}

    assert sources["ura-realis-project-level-data"]["decision"] == "reject"
    assert sources["lta-live-bus-arrival"]["decision"].startswith("reject")
    assert sources["onemap-live-routing"]["decision"].startswith("reject")
    assert sources["commercial-bank-advertised-rates"]["decision"] == "reject"

    defaults = registry["source_safety_defaults"]
    assert defaults["max_concurrency"] == 1
    assert defaults["retry"]["max_attempts"] == 5
    assert defaults["retry"]["statuses"] == [408, 429, 500, 502, 503, 504]
    assert defaults["retry"]["transport_errors"] == [
        "timeout",
        "connection_reset",
        "connection_error",
    ]
    assert defaults["cooldown"]["statuses"] == [403, 429]
    assert defaults["cooldown"]["trigger_count"] == 3
    assert defaults["cooldown"]["seconds"] >= 900

    for source in registry["sources"]:
        planned_rate = source["access"]["planned_rate_rps"]
        if source["decision"].startswith("reject") or planned_rate == 0:
            continue
        assert planned_rate <= 1
        assert source["safe_fetch"]["cache_ttl_hours"] > 0
        assert source["safe_fetch"]["conditional_requests"] is True
        assert source["safe_fetch"]["schedule_jitter_minutes"] > 0


def test_accepted_source_fixtures_are_synthetic_and_resolvable() -> None:
    registry = _load_json(REGISTRY_PATH)
    fixtures = _load_json(FIXTURE_PATH)

    assert fixtures["fixture_policy"]["synthetic"] is True
    assert fixtures["fixture_policy"]["contains_source_bytes"] is False

    for source in registry["sources"]:
        sample_ref = source["sample_ref"]
        if source["decision"].startswith("reject"):
            assert sample_ref is None
            assert source["sample_unavailable_reason"]
            continue
        assert isinstance(sample_ref, str)
        path_text, fixture_name = sample_ref.split("#", maxsplit=1)
        assert REPO_ROOT / path_text == FIXTURE_PATH
        assert fixture_name in fixtures


def test_internal_dependencies_reuse_existing_lta_sources() -> None:
    registry = _load_json(REGISTRY_PATH)
    sources = {source["source_id"]: source for source in registry["sources"]}

    lta_source = sources["lta-static-transit-network"]
    assert lta_source["decision"] == "accept_reuse_existing_ingestion"
    geodata_sources = GEODATA_SOURCES_PATH.read_text(encoding="utf-8")
    for identifier in (
        "dataset_id: BusStops",
        "dataset_id: BusRoutes",
        "dataset_id: BusServices",
        "RapidTransitSystemStation.shp",
        "transit_topology.json",
    ):
        assert identifier in geodata_sources


def test_contract_keeps_evidence_classes_and_formulas_explicit() -> None:
    contract = METRIC_CONTRACT_PATH.read_text(encoding="utf-8")

    assert "Quarter-over-quarter change" in contract
    assert "Progressive BSD" in contract
    assert "Monthly annuity when `r > 0`" in contract
    assert "comparative static-network estimate" in contract
    assert "not an ETA" in contract
    assert "browser-local" in contract
    assert "needs_professional_review" in contract
    assert "minimum duty of S$1" in contract
    assert "sum(boarding_wait_proxy_min)" in contract
    assert "down payment cannot exceed purchase price" in contract


def test_synthetic_metric_cases_pin_arithmetic_and_suppression_boundaries() -> None:
    cases = _load_json(METRIC_CASES_PATH)

    assert cases["fixture_policy"] == {
        "synthetic_inputs": True,
        "contains_source_bytes": False,
        "uses_normalized_contract_rules": True,
        "purpose": (
            "Pin formula and suppression boundaries without reproducing source examples "
            "or source-page bytes."
        ),
    }
    assert cases["market_regime"]["adjacent_quarter_change"]["expected_percent"] == "5.0"
    assert cases["market_regime"]["non_adjacent_period"]["expected_state"] == "unavailable"
    assert cases["purchase_cost"]["bsd_progressive"]["expected_duty"] == "3600"
    assert cases["purchase_cost"]["bsd_minimum"]["expected_duty"] == "1"
    assert cases["purchase_cost"]["absd_simple_profile"]["expected_duty"] == "300000"
    assert cases["purchase_cost"]["absd_not_applicable"] == {
        "dutiable_value": "900000.00",
        "matrix_entry": "not_applicable",
        "expected_state": "not_applicable",
        "expected_duty": "0",
    }
    assert cases["financing"]["zero_rate"]["expected_monthly_payment"] == "1000.00"
    assert cases["financing"]["invalid_down_payment"]["expected_state"] == "unavailable"
    assert cases["commute"]["two_boardings"]["expected_path_minutes"] == "39.0"
    assert cases["commute"]["missing_frequency"]["expected_confidence"] == "topology_only"

    market = cases["market_regime"]["adjacent_quarter_change"]
    market_change = Decimal("100") * (
        Decimal(market["current_value"]) / Decimal(market["previous_value"]) - Decimal("1")
    )
    assert market_change == Decimal(market["expected_percent"])

    for case_name in ("bsd_progressive", "bsd_minimum"):
        case = cases["purchase_cost"][case_name]
        value = Decimal(case["dutiable_value"])
        unrounded = sum(
            (
                (
                    max(
                        Decimal("0"),
                        min(value, Decimal(band["upper_bound"])) - Decimal(band["lower_bound"]),
                    )
                    * Decimal(band["rate"])
                )
                for band in case["bands"]
            ),
            start=Decimal("0"),
        )
        duty = max(Decimal("1"), unrounded.quantize(Decimal("1"), rounding=ROUND_FLOOR))
        assert duty == Decimal(case["expected_duty"])

    absd = cases["purchase_cost"]["absd_simple_profile"]
    absd_duty = (Decimal(absd["dutiable_value"]) * Decimal(absd["rate"])).quantize(
        Decimal("1"), rounding=ROUND_FLOOR
    )
    assert max(Decimal("1"), absd_duty) == Decimal(absd["expected_duty"])

    financing = cases["financing"]["zero_rate"]
    assert Decimal(financing["principal"]) / financing["tenure_months"] == Decimal(
        financing["expected_monthly_payment"]
    )

    commute = cases["commute"]["two_boardings"]
    path_minutes = (
        Decimal(commute["walk_distance_m"]) / Decimal(commute["walk_speed_m_per_min"])
        + Decimal(commute["in_vehicle_distance_km"])
        / Decimal(str(commute["mode_speed_km_per_min"]))
        + Decimal(commute["transfer_count"]) * Decimal(commute["transfer_penalty_min"])
        + sum(Decimal(minutes) for minutes in commute["boarding_wait_proxy_min"])
    )
    assert path_minutes == Decimal(commute["expected_path_minutes"])


def test_evidence_artifacts_do_not_contain_secret_values() -> None:
    artifact_text = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (REGISTRY_PATH, FIXTURE_PATH, METRIC_CASES_PATH, METRIC_CONTRACT_PATH)
    )

    forbidden_fragments = (
        "OPENAI_API_KEY=",
        "ONEMAP_EMAIL=",
        "LITELLM_API_KEY=",
        "AccountKey: ",
        "Bearer ey",
        "sk-",
    )
    assert not any(fragment in artifact_text for fragment in forbidden_fragments)
