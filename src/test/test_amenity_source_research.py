"""Checks for amenity source scorecard/config consistency."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_CONFIG_PATH = _PROJECT_ROOT / "config" / "amenity_sources.yaml"
_WORKFLOW_README_PATH = _PROJECT_ROOT / "docs" / "geodata" / "source-research" / "README.md"

_EXPECTED_FAMILIES = {
    "train_stations",
    "bus_stops",
    "hawker_centres",
    "shopping_malls",
    "supermarkets",
}

# Required data.gov.sg dataset IDs that must appear in scorecard candidate notes.
# Keys are the expected dataset IDs; values are human-readable descriptions for
# error messages.
_REQUIRED_DATA_GOV_DATASET_IDS: dict[str, str] = {
    "d_cac2c32f01960a3ad7202a99c27268a0": "supermarkets",
    "d_4a086da0a5553be1d89383cd90d07ecd": "hawker centres",
    "d_222bfc84eb86c7c11994d02f8939da8d": "rail line layer",
    "d_9a6bdc9d93bd041eb0cfbb6a8cb3248f": "rail line amendment",
    "d_b39d3a0871985372d7e1637193335da5": "train station exits",
    "d_5d668e3f544335f8028f546827b773b4": "childcare",
    "d_3f172c6feb3f4f92a2f47d93eed2908a": "bus stops",
}

# Scorecard families that are deprioritized (research-only, not in operational
# config/amenity_sources.yaml). These may appear in the scorecard but must carry
# the `deprioritized: true` flag and a non-empty `deprioritization_rationale`.
_DEPRIORITIZED_FAMILY_IDS = {
    "transport_data_gov_layers",
    "childcare",
}


def _load_yaml(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _load_config_and_scorecard() -> tuple[dict[str, Any], dict[str, Any]]:
    config = _load_yaml(_CONFIG_PATH)
    scorecard_path = _PROJECT_ROOT / config["scorecard"]["path"]
    scorecard = _load_yaml(scorecard_path)["scorecard"]
    return config, scorecard


def test_amenity_sources_config_references_existing_scorecard() -> None:
    config = _load_yaml(_CONFIG_PATH)
    scorecard_path = _PROJECT_ROOT / config["scorecard"]["path"]
    assert scorecard_path.is_file(), "Referenced scorecard artifact must exist"

    scorecard = _load_yaml(scorecard_path)["scorecard"]
    assert config["scorecard"]["id"] == scorecard["scorecard_id"]


def test_amenity_family_selection_matches_scorecard_decisions() -> None:
    config = _load_yaml(_CONFIG_PATH)
    scorecard_path = _PROJECT_ROOT / config["scorecard"]["path"]
    scorecard = _load_yaml(scorecard_path)["scorecard"]

    config_families = config["families"]
    assert set(config_families) == _EXPECTED_FAMILIES

    # Scorecard may contain additional deprioritized research entries beyond the
    # operational families. Operational families must be a subset of scorecard
    # families; deprioritized-only families must NOT appear in the operational
    # config.
    scorecard_families = {entry["family_id"]: entry for entry in scorecard["families"]}
    operational_scorecard_ids = set(scorecard_families) - _DEPRIORITIZED_FAMILY_IDS
    assert operational_scorecard_ids == _EXPECTED_FAMILIES, (
        f"Operational scorecard families {operational_scorecard_ids} must match "
        f"expected operational families {_EXPECTED_FAMILIES}"
    )

    for _family_id, cfg in config_families.items():
        decision = scorecard_families[cfg["decision_ref"]]["decision"]
        assert cfg["primary_source"] == decision["primary_source"]
        assert cfg["fallback_source"] == decision["fallback_source"]


def test_selected_sources_exist_in_candidate_list() -> None:
    config = _load_yaml(_CONFIG_PATH)
    scorecard_path = _PROJECT_ROOT / config["scorecard"]["path"]
    scorecard = _load_yaml(scorecard_path)["scorecard"]

    scorecard_families = {entry["family_id"]: entry for entry in scorecard["families"]}
    for _family_id, cfg in config["families"].items():
        family = scorecard_families[cfg["decision_ref"]]
        candidate_keys = {candidate["source_key"] for candidate in family["candidates"]}
        assert cfg["primary_source"] in candidate_keys
        assert cfg["fallback_source"] in candidate_keys


def test_review_cadence_and_unscheduled_triggers_defined() -> None:
    config = _load_yaml(_CONFIG_PATH)
    review = config["review"]
    assert review["cadence"] == "quarterly"
    assert review["owner_role"]
    assert review["reviewer_roles"]
    assert review["unscheduled_review_triggers"]


def test_paid_source_policy_requires_free_option_rationale() -> None:
    config = _load_yaml(_CONFIG_PATH)
    policy = config["paid_source_policy"]
    assert policy["free_first_required"] is True
    assert policy["require_free_option_insufficiency_rationale"] is True

    scorecard_path = _PROJECT_ROOT / config["scorecard"]["path"]
    scorecard = _load_yaml(scorecard_path)["scorecard"]
    assert scorecard["paid_source_policy"]["require_free_option_insufficiency_rationale"] is True

    for family in scorecard["families"]:
        decision = family["decision"]
        candidates = {item["source_key"]: item for item in family["candidates"]}
        primary = candidates[decision["primary_source"]]
        if primary["pricing"] == "paid":
            assert decision["free_option_insufficiency_rationale"].strip()


def test_supermarket_data_gov_baseline_selected() -> None:
    config, scorecard = _load_config_and_scorecard()
    assert config["families"]["supermarkets"]["primary_source"] == "data_gov_sg_supermarkets"

    families = {entry["family_id"]: entry for entry in scorecard["families"]}
    supermarket_family = families["supermarkets"]
    decision = supermarket_family["decision"]
    assert decision["primary_source"] == "data_gov_sg_supermarkets"
    assert decision["selected_candidate_id"] == "supermarket_data_gov"

    candidate_keys = {candidate["source_key"] for candidate in supermarket_family["candidates"]}
    assert "data_gov_sg_supermarkets" in candidate_keys


def test_data_gov_rate_limit_plan_is_testable() -> None:
    _config, scorecard = _load_config_and_scorecard()
    plan = scorecard["data_gov_sg_rate_limit_plan"]

    assert plan["reference"].endswith("/api-rate-limits")
    assert plan["api_key_env_var"] == "DATA_GOV_SG_API_KEY"

    throttling = plan["throttling"]
    assert throttling["requests_per_second_cap"] <= 1.0
    assert throttling["max_concurrent_requests_per_host"] <= 2
    assert throttling["scheduler_jitter_seconds"] > 0

    retries = plan["retries"]
    assert retries["transient_statuses"] == [408, 429, 500, 502, 503, 504]
    assert retries["max_attempts"] == 5
    assert retries["base_delay_seconds"] >= 1
    assert retries["multiplier"] == 2
    assert retries["cap_seconds"] == 60
    assert retries["jitter"] is True

    caching = plan["caching"]
    assert caching["prefer_conditional_requests"] is True
    assert caching["response_ttl_hours"] >= 1

    cadence = plan["safe_cadence"]
    assert cadence["collection_mode"] == "bulk_snapshot_with_local_diff"
    assert cadence["minimum_refresh_interval_minutes"] >= 60

    probes = scorecard["validation_probes"]
    assert probes
    for probe in probes:
        assert probe["requires_env_var"] == "DATA_GOV_SG_API_KEY"
        assert "pytest src/test/test_amenity_source_research.py" in probe["command"]


def test_workflow_readme_covers_rate_limit_and_probe_requirements() -> None:
    readme_text = _WORKFLOW_README_PATH.read_text(encoding="utf-8")
    assert "data.gov.sg Rate-Limit Compliance Plan" in readme_text
    assert "throttling" in readme_text
    assert "backoff" in readme_text
    assert "caching" in readme_text
    assert "DATA_GOV_SG_API_KEY" in readme_text


def test_data_gov_mapped_layer_ids_documented_in_scorecard() -> None:
    """All required data.gov.sg dataset IDs must appear in scorecard candidate notes."""
    _config, scorecard = _load_config_and_scorecard()

    # Collect all candidate notes and data_gov_sg_dataset_id values from every family.
    all_text: list[str] = []
    for family in scorecard["families"]:
        for candidate in family.get("candidates", []):
            if candidate.get("notes"):
                all_text.append(str(candidate["notes"]))
            if candidate.get("data_gov_sg_dataset_id"):
                all_text.append(candidate["data_gov_sg_dataset_id"])

    combined = " ".join(all_text)
    missing_ids: list[str] = []
    for dataset_id, description in _REQUIRED_DATA_GOV_DATASET_IDS.items():
        if dataset_id not in combined:
            missing_ids.append(f"{dataset_id} ({description})")

    assert not missing_ids, (
        "The following required data.gov.sg dataset IDs are not documented in any "
        f"scorecard candidate entry: {missing_ids}"
    )


def test_deprioritized_scorecard_families_have_rationale() -> None:
    """Deprioritized scorecard families must carry the deprioritized flag and rationale."""
    _config, scorecard = _load_config_and_scorecard()

    families_by_id = {entry["family_id"]: entry for entry in scorecard["families"]}
    for family_id in _DEPRIORITIZED_FAMILY_IDS:
        assert family_id in families_by_id, (
            f"Deprioritized family '{family_id}' must appear in scorecard"
        )
        entry = families_by_id[family_id]
        assert entry.get("deprioritized") is True, (
            f"Scorecard family '{family_id}' must have deprioritized: true"
        )
        rationale = str(entry.get("deprioritization_rationale", "")).strip()
        assert rationale, (
            f"Scorecard family '{family_id}' must have a non-empty "
            "deprioritization_rationale"
        )


def test_deprioritized_families_not_in_operational_config() -> None:
    """Deprioritized scorecard families must not appear in config/amenity_sources.yaml."""
    config = _load_yaml(_CONFIG_PATH)
    operational_families = set(config["families"])
    overlap = operational_families & _DEPRIORITIZED_FAMILY_IDS
    assert not overlap, (
        f"Deprioritized families {overlap} must not appear in operational "
        "config/amenity_sources.yaml families section"
    )
