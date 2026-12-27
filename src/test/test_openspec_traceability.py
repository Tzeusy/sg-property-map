"""Regression coverage for the active OpenSpec traceability contract."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from scripts import run_local_quality_gates as local_gates  # noqa: E402

MIGRATION_MAP = REPO_ROOT / "docs" / "openspec" / "requirement-id-migration.md"
TRACE_CHECKER = REPO_ROOT / "scripts" / "spec_trace_check.py"
TRACE_GUIDE = REPO_ROOT / "docs" / "openspec" / "README.md"
MIGRATION_HELPER = REPO_ROOT / "scripts" / "migrate_openspec_traceability.py"
FIXTURE_REQUIREMENT_ID = "REQ-" + "demo-001"
MECHANICAL_INVENTORY_MARKER = "# spec-trace: mechanical-inventory"


def _run_trace_fixture(
    tmp_path: Path,
    delta_operations: tuple[str, ...],
    *,
    final_writer: str | None = None,
) -> subprocess.CompletedProcess[str]:
    main_spec = tmp_path / "openspec" / "specs" / "demo" / "spec.md"
    main_spec.parent.mkdir(parents=True)
    main_spec.write_text(
        textwrap.dedent(
            f"""\
            # Demo

            ## Purpose

            Exercise requirement identity validation.

            ## Requirements

            ### Requirement: Shared behavior
            The system SHALL expose shared behavior.

            ID: {FIXTURE_REQUIREMENT_ID}
            Source: openspec/specs/demo/spec.md#Shared behavior
            Scope: v1-reserved

            #### Scenario: Shared behavior is exposed
            - **WHEN** the behavior is requested
            - **THEN** the system exposes it
            """
        ),
        encoding="utf-8",
    )
    for ordinal, operation in enumerate(delta_operations, start=1):
        delta_spec = (
            tmp_path / "openspec" / "changes" / f"change-{ordinal}" / "specs" / "demo" / "spec.md"
        )
        delta_spec.parent.mkdir(parents=True)
        delta_spec.write_text(
            textwrap.dedent(
                f"""\
                ## {operation} Requirements

                ### Requirement: Shared behavior
                The system SHALL expose shared behavior.

                ID: {FIXTURE_REQUIREMENT_ID}
                Source: openspec/changes/change-{ordinal}/specs/demo/spec.md#Shared behavior
                Scope: v1-reserved

                #### Scenario: Shared behavior is exposed
                - **WHEN** the behavior is requested
                - **THEN** the system exposes it
                """
            ),
            encoding="utf-8",
        )
    if final_writer is not None:
        order_path = tmp_path / "openspec" / "delta-writer-order.json"
        order_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "final_writers": [
                        {
                            "capability": "demo",
                            "requirement": "Shared behavior",
                            "change": final_writer,
                            "after": [
                                f"change-{ordinal}"
                                for ordinal in range(1, len(delta_operations) + 1)
                                if f"change-{ordinal}" != final_writer
                            ],
                            "source": (
                                f"openspec/changes/{final_writer}/specs/demo/spec.md"
                                "#Shared behavior"
                            ),
                        }
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    return subprocess.run(
        [sys.executable, str(TRACE_CHECKER), str(tmp_path), "--strict"],
        check=False,
        capture_output=True,
        text=True,
    )


def _write_untraced_requirement(path: Path, heading: str, source_label: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        textwrap.dedent(
            f"""\
            {heading}

            ### Requirement: Shared behavior
            The system SHALL expose shared behavior from {source_label}.

            #### Scenario: Shared behavior is exposed
            - **WHEN** the behavior is requested
            - **THEN** the system exposes it
            """
        ),
        encoding="utf-8",
    )


def _run_behavior_evidence_fixture(
    tmp_path: Path,
    *,
    catalog_citation: bool,
    behavior_citation: bool,
    migration_baseline_ids: tuple[str, ...] = (),
) -> subprocess.CompletedProcess[str]:
    spec = tmp_path / "openspec" / "specs" / "demo" / "spec.md"
    spec.parent.mkdir(parents=True)
    spec.write_text(
        textwrap.dedent(
            f"""\
            # Demo

            ## Purpose

            Exercise behavior-evidence validation.

            ## Requirements

            ### Requirement: Implemented behavior
            The system SHALL expose implemented behavior.

            ID: {FIXTURE_REQUIREMENT_ID}
            Source: openspec/specs/demo/spec.md#Implemented behavior
            Scope: v1-mandatory

            #### Scenario: Implemented behavior is exposed
            - **WHEN** the behavior is requested
            - **THEN** the system exposes it
            """
        ),
        encoding="utf-8",
    )
    tests = tmp_path / "tests"
    tests.mkdir()
    if migration_baseline_ids:
        migration_map = tmp_path / "docs" / "openspec" / "requirement-id-migration.md"
        migration_map.parent.mkdir(parents=True)
        rows = "\n".join(
            f"| `openspec/specs/demo/spec.md` | `Fixture` | `{req_id}` | `fixture` | "
            "`v1-mandatory` |"
            for req_id in migration_baseline_ids
        )
        migration_map.write_text(
            "\n".join(
                (
                    "# Fixture migration baseline",
                    "",
                    "| Active artifact | Heading | Stable requirement ID | Source | Scope |",
                    "| --- | --- | --- | --- | --- |",
                    rows,
                    "",
                )
            ),
            encoding="utf-8",
        )
    if catalog_citation:
        (tests / "test_requirement_catalog.py").write_text(
            f'{MECHANICAL_INVENTORY_MARKER}\nREQUIREMENT_IDS = {{"{FIXTURE_REQUIREMENT_ID}"}}\n',
            encoding="utf-8",
        )
    if behavior_citation:
        (tmp_path / "demo.py").write_text(
            'def expose_behavior() -> str:\n    return "implemented"\n',
            encoding="utf-8",
        )
        (tests / "test_demo_behavior.py").write_text(
            textwrap.dedent(
                f'''\
                """Behavior evidence for {FIXTURE_REQUIREMENT_ID}."""

                from demo import expose_behavior


                def test_implemented_behavior_is_exposed() -> None:
                    assert expose_behavior() == "implemented"
                '''
            ),
            encoding="utf-8",
        )
    return subprocess.run(
        [sys.executable, str(TRACE_CHECKER), str(tmp_path), "--strict"],
        check=False,
        capture_output=True,
        text=True,
    )


# BEGIN GENERATED MIGRATION REQUIREMENT IDS
# spec-trace: mechanical-inventory
MIGRATED_REQUIREMENT_IDS = {
    "REQ-accessibility-heatmap-weight-profiles-001",
    "REQ-accessibility-heatmap-weight-profiles-002",
    "REQ-accessibility-heatmap-weight-profiles-003",
    "REQ-accessibility-heatmap-weight-profiles-004",
    "REQ-accessibility-heatmap-weight-profiles-005",
    "REQ-accessibility-heatmap-weight-profiles-006",
    "REQ-accessibility-heatmap-weight-profiles-007",
    "REQ-accessibility-heatmap-weight-profiles-008",
    "REQ-accessibility-heatmap-weight-profiles-009",
    "REQ-accessibility-heatmap-weight-profiles-010",
    "REQ-accessibility-heatmap-weight-profiles-011",
    "REQ-accessibility-heatmap-weight-profiles-012",
    "REQ-accessibility-heatmap-weight-profiles-013",
    "REQ-accessibility-heatmap-weight-profiles-014",
    "REQ-accessibility-heatmap-weight-profiles-015",
    "REQ-accessibility-heatmap-weight-profiles-016",
    "REQ-amenity-catalog-001",
    "REQ-amenity-catalog-002",
    "REQ-amenity-catalog-003",
    "REQ-amenity-catalog-004",
    "REQ-data-model-023",
    "REQ-data-model-024",
    "REQ-data-model-025",
    "REQ-data-model-026",
    "REQ-data-model-027",
    "REQ-data-model-028",
    "REQ-data-model-029",
    "REQ-data-model-030",
    "REQ-data-model-031",
    "REQ-data-model-032",
    "REQ-data-model-033",
    "REQ-data-model-034",
    "REQ-data-model-035",
    "REQ-data-model-036",
    "REQ-data-model-037",
    "REQ-data-model-038",
    "REQ-data-model-039",
    "REQ-data-model-040",
    "REQ-data-model-041",
    "REQ-data-model-042",
    "REQ-data-model-043",
    "REQ-data-model-044",
    "REQ-data-model-045",
    "REQ-data-sources-001",
    "REQ-data-sources-002",
    "REQ-data-sources-003",
    "REQ-data-sources-004",
    "REQ-data-sources-005",
    "REQ-data-sources-006",
    "REQ-data-sources-007",
    "REQ-data-sources-008",
    "REQ-data-sources-009",
    "REQ-data-sources-010",
    "REQ-data-sources-011",
    "REQ-data-sources-012",
    "REQ-fixture-snapshots-001",
    "REQ-fixture-snapshots-002",
    "REQ-fixture-snapshots-003",
    "REQ-fixture-snapshots-004",
    "REQ-fixture-snapshots-005",
    "REQ-fixture-snapshots-006",
    "REQ-fixture-snapshots-007",
    "REQ-geodata-operations-001",
    "REQ-geodata-operations-002",
    "REQ-geodata-operations-003",
    "REQ-geodata-operations-004",
    "REQ-geodata-operations-005",
    "REQ-geodata-operations-006",
    "REQ-geodata-operations-007",
    "REQ-geodata-operations-008",
    "REQ-geodata-operations-009",
    "REQ-geodata-operations-010",
    "REQ-housing-price-research-001",
    "REQ-housing-price-research-002",
    "REQ-housing-price-research-003",
    "REQ-housing-price-research-004",
    "REQ-housing-price-research-005",
    "REQ-housing-price-research-006",
    "REQ-housing-price-research-007",
    "REQ-housing-price-research-008",
    "REQ-housing-price-research-009",
    "REQ-housing-price-research-010",
    "REQ-lta-datamall-ingestion-001",
    "REQ-lta-datamall-ingestion-002",
    "REQ-lta-datamall-ingestion-003",
    "REQ-lta-datamall-ingestion-004",
    "REQ-lta-datamall-ingestion-005",
    "REQ-lta-datamall-ingestion-006",
    "REQ-lta-datamall-ingestion-007",
    "REQ-neighborhood-scoring-006",
    "REQ-neighborhood-scoring-007",
    "REQ-neighborhood-scoring-008",
    "REQ-neighborhood-scoring-009",
    "REQ-neighborhood-scoring-010",
    "REQ-neighborhood-scoring-011",
    "REQ-price-forecasting-001",
    "REQ-road-overlay-001",
    "REQ-road-overlay-002",
    "REQ-road-overlay-003",
    "REQ-road-overlay-004",
    "REQ-road-overlay-005",
    "REQ-school-type-classification-001",
    "REQ-school-type-classification-002",
    "REQ-school-type-classification-003",
    "REQ-school-type-classification-004",
    "REQ-shortlist-matching-010",
    "REQ-shortlist-matching-011",
    "REQ-shortlist-matching-012",
    "REQ-shortlist-matching-013",
    "REQ-shortlist-matching-014",
    "REQ-shortlist-matching-015",
    "REQ-shortlist-matching-016",
    "REQ-shortlist-matching-017",
    "REQ-static-export-contract-governance-001",
    "REQ-static-export-contract-governance-002",
    "REQ-static-map-publish-001",
    "REQ-static-map-publish-002",
    "REQ-static-map-publish-003",
    "REQ-static-map-publish-004",
    "REQ-static-public-publication-store-001",
    "REQ-static-public-publication-store-002",
    "REQ-static-public-publication-store-003",
    "REQ-static-public-transactions-001",
    "REQ-transaction-data-017",
    "REQ-transaction-data-018",
    "REQ-transaction-data-019",
    "REQ-transaction-data-020",
    "REQ-transaction-data-021",
    "REQ-transaction-data-022",
    "REQ-transaction-data-023",
    "REQ-transaction-data-024",
    "REQ-transaction-data-025",
    "REQ-transaction-data-026",
    "REQ-transaction-data-027",
    "REQ-transaction-data-028",
    "REQ-transaction-data-029",
    "REQ-transaction-data-030",
    "REQ-transaction-data-031",
    "REQ-transaction-data-032",
    "REQ-transaction-data-033",
    "REQ-transaction-data-034",
    "REQ-transit-overlay-001",
    "REQ-transit-overlay-002",
    "REQ-transit-overlay-003",
    "REQ-transit-overlay-004",
}
# END GENERATED MIGRATION REQUIREMENT IDS


def test_active_openspec_corpus_passes_strict_trace_check() -> None:
    result = subprocess.run(
        [sys.executable, str(TRACE_CHECKER), str(REPO_ROOT), "--strict"],
        cwd=REPO_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "migration-baseline exemption; this is not behavior evidence" in result.stderr
    assert "active delta writer conflict" not in result.stdout
    assert "unsafe sync order" not in result.stdout
    assert "0 error(s), 0 warning(s) — PASS" in result.stdout


def test_trace_checker_rejects_mechanical_catalog_as_behavior_evidence(tmp_path: Path) -> None:
    result = _run_behavior_evidence_fixture(
        tmp_path,
        catalog_citation=True,
        behavior_citation=False,
    )

    assert result.returncode == 1
    assert (
        f"v1-mandatory requirement '{FIXTURE_REQUIREMENT_ID}' has no behavior test citation"
        in result.stdout
    )


def test_trace_checker_accepts_independent_behavior_evidence(tmp_path: Path) -> None:
    result = _run_behavior_evidence_fixture(
        tmp_path,
        catalog_citation=True,
        behavior_citation=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr


def test_trace_checker_rejects_new_id_added_to_migration_baseline(tmp_path: Path) -> None:
    result = _run_behavior_evidence_fixture(
        tmp_path,
        catalog_citation=True,
        behavior_citation=False,
        migration_baseline_ids=(FIXTURE_REQUIREMENT_ID,),
    )

    assert result.returncode == 1
    assert "immutable migration baseline ID set changed" in result.stdout
    assert (
        f"v1-mandatory requirement '{FIXTURE_REQUIREMENT_ID}' has no behavior test citation"
        in result.stdout
    )


def test_trace_checker_diagnoses_stale_migration_baseline_id(tmp_path: Path) -> None:
    stale_id = "REQ-" + "demo-999"
    result = _run_behavior_evidence_fixture(
        tmp_path,
        catalog_citation=False,
        behavior_citation=True,
        migration_baseline_ids=(FIXTURE_REQUIREMENT_ID, stale_id),
    )

    assert result.returncode == 1
    assert f"stale migration baseline ID: '{stale_id}' not found in any spec" in result.stdout


def test_migration_map_covers_each_migrated_requirement_id_once() -> None:
    migration_text = MIGRATION_MAP.read_text(encoding="utf-8")
    mapped_rows = re.findall(
        r"\| `([^`]+/spec\.md)` \| `([^`]+)` \| `(REQ-[a-z0-9-]+-\d{3})` \|",
        migration_text,
    )
    mapped_ids = [row[2] for row in mapped_rows]
    cited_ids = re.findall(r"REQ-[a-z0-9-]+-\d{3}", Path(__file__).read_text(encoding="utf-8"))

    assert mapped_rows
    assert len(mapped_rows) == len({row[:2] for row in mapped_rows})
    assert set(mapped_ids) == set(cited_ids)


def test_local_gate_runner_runs_both_openspec_contract_validators() -> None:
    guide = TRACE_GUIDE.read_text(encoding="utf-8")
    gate_argv = {gate.id: gate.argv for gate in local_gates.GATES}

    assert gate_argv["openspec-strict"] == (
        "npx",
        "--yes",
        "@fission-ai/openspec@1.3.1",
        "validate",
        "--all",
        "--strict",
    )
    assert gate_argv["changed-spec-trace"] == (
        "python3",
        "scripts/spec_trace_check.py",
        ".",
        "--strict",
    )
    assert "openspec validate --all --strict" in guide
    assert "python3 scripts/spec_trace_check.py . --strict" in guide


def test_trace_checker_allows_one_modified_delta_to_keep_the_main_requirement_id(
    tmp_path: Path,
) -> None:
    result = _run_trace_fixture(tmp_path, ("MODIFIED",))

    assert result.returncode == 0, result.stdout + result.stderr
    assert "active delta writer conflict" not in result.stdout


def test_trace_checker_normalizes_main_and_delta_requirement_identity(tmp_path: Path) -> None:
    _run_trace_fixture(tmp_path, ("MODIFIED",))
    delta = tmp_path / "openspec" / "changes" / "change-1" / "specs" / "demo" / "spec.md"
    delta.write_text(
        delta.read_text(encoding="utf-8").replace(
            "### Requirement: Shared behavior",
            "### Requirement: Shared Behavior!",
        ),
        encoding="utf-8",
    )

    result = subprocess.run(
        [sys.executable, str(TRACE_CHECKER), str(tmp_path), "--strict"],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr


def test_trace_checker_rejects_a_second_delta_reusing_the_main_requirement_id(
    tmp_path: Path,
) -> None:
    result = _run_trace_fixture(tmp_path, ("MODIFIED", "MODIFIED"))

    assert result.returncode == 1
    assert f"duplicate ID '{FIXTURE_REQUIREMENT_ID}'" in result.stdout
    assert "active delta writer conflict" in result.stdout
    assert "change-1/specs/demo/spec.md" in result.stdout
    assert "change-2/specs/demo/spec.md" in result.stdout
    assert "MODIFIED Requirements" in result.stdout
    assert "unsafe sync order" in result.stdout


def test_trace_checker_resolves_declared_final_writer_for_overlapping_deltas(
    tmp_path: Path,
) -> None:
    result = _run_trace_fixture(
        tmp_path,
        ("MODIFIED", "REMOVED"),
        final_writer="change-2",
    )

    assert "active delta writer conflict" in result.stdout
    assert "final writer change-2" in result.stdout
    assert "after change-1" in result.stdout
    assert "unsafe sync order" not in result.stdout


def test_trace_checker_rejects_stale_final_writer_rule(tmp_path: Path) -> None:
    result = _run_trace_fixture(
        tmp_path,
        ("MODIFIED",),
        final_writer="change-1",
    )

    assert result.returncode == 1
    assert "stale delta writer order entry for demo/Shared behavior" in result.stdout


def test_trace_checker_rejects_non_object_final_writer_metadata(tmp_path: Path) -> None:
    _run_trace_fixture(tmp_path, ())
    order_path = tmp_path / "openspec" / "delta-writer-order.json"
    order_path.write_text("[]\n", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(TRACE_CHECKER), str(tmp_path), "--strict"],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 1
    assert "delta writer order metadata must be an object" in result.stdout


def test_trace_checker_rejects_final_writer_rule_with_unrelated_predecessor(
    tmp_path: Path,
) -> None:
    _run_trace_fixture(
        tmp_path,
        ("MODIFIED", "REMOVED"),
        final_writer="change-2",
    )
    unrelated_change = tmp_path / "openspec" / "changes" / "unrelated-change"
    unrelated_change.mkdir(parents=True)
    order_path = tmp_path / "openspec" / "delta-writer-order.json"
    payload = json.loads(order_path.read_text(encoding="utf-8"))
    payload["final_writers"][0]["after"].append("unrelated-change")
    order_path.write_text(json.dumps(payload), encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(TRACE_CHECKER), str(tmp_path), "--strict"],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 1
    assert "invalid final-writer rule" in result.stdout


def test_trace_checker_rejects_final_writer_rule_without_source(tmp_path: Path) -> None:
    _run_trace_fixture(
        tmp_path,
        ("MODIFIED", "REMOVED"),
        final_writer="change-2",
    )
    order_path = tmp_path / "openspec" / "delta-writer-order.json"
    payload = json.loads(order_path.read_text(encoding="utf-8"))
    del payload["final_writers"][0]["source"]
    order_path.write_text(json.dumps(payload), encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(TRACE_CHECKER), str(tmp_path), "--strict"],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 1
    assert "invalid schema" in result.stdout


def test_trace_checker_rejects_source_with_missing_file(tmp_path: Path) -> None:
    _run_trace_fixture(tmp_path, ())
    spec = tmp_path / "openspec" / "specs" / "demo" / "spec.md"
    spec.write_text(
        spec.read_text(encoding="utf-8").replace(
            "openspec/specs/demo/spec.md#Shared behavior",
            "docs/missing.md#Shared behavior",
        ),
        encoding="utf-8",
    )

    result = subprocess.run(
        [sys.executable, str(TRACE_CHECKER), str(tmp_path), "--strict"],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 1
    assert "Source target file does not exist: 'docs/missing.md'" in result.stdout


def test_trace_checker_rejects_source_with_missing_heading(tmp_path: Path) -> None:
    _run_trace_fixture(tmp_path, ())
    spec = tmp_path / "openspec" / "specs" / "demo" / "spec.md"
    spec.write_text(
        spec.read_text(encoding="utf-8").replace("#Shared behavior", "#Missing heading"),
        encoding="utf-8",
    )

    result = subprocess.run(
        [sys.executable, str(TRACE_CHECKER), str(tmp_path), "--strict"],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 1
    assert "Source heading or requirement does not exist: 'Missing heading'" in result.stdout


def test_trace_checker_rejects_source_outside_repository(tmp_path: Path) -> None:
    _run_trace_fixture(tmp_path, ())
    outside_source = tmp_path.parent / "outside-source.py"
    outside_source.write_text("# not repository provenance\n", encoding="utf-8")
    spec = tmp_path / "openspec" / "specs" / "demo" / "spec.md"
    spec.write_text(
        spec.read_text(encoding="utf-8").replace(
            "openspec/specs/demo/spec.md#Shared behavior",
            "../outside-source.py",
        ),
        encoding="utf-8",
    )

    result = subprocess.run(
        [sys.executable, str(TRACE_CHECKER), str(tmp_path), "--strict"],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 1
    assert "escapes the repository" in result.stdout


def test_trace_checker_resolves_exact_numbered_decision_heading(tmp_path: Path) -> None:
    _run_trace_fixture(tmp_path, ())
    design = tmp_path / "openspec" / "changes" / "example" / "design.md"
    design.parent.mkdir(parents=True)
    design.write_text("# Design\n\n## Decision 1\n\nUse the explicit contract.\n", encoding="utf-8")
    spec = tmp_path / "openspec" / "specs" / "demo" / "spec.md"
    spec.write_text(
        spec.read_text(encoding="utf-8").replace(
            "openspec/specs/demo/spec.md#Shared behavior",
            "openspec/changes/example/design.md Decision 1",
        ),
        encoding="utf-8",
    )

    result = subprocess.run(
        [sys.executable, str(TRACE_CHECKER), str(tmp_path), "--strict"],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr


def test_trace_checker_rejects_an_added_delta_reusing_the_main_requirement_id(
    tmp_path: Path,
) -> None:
    result = _run_trace_fixture(tmp_path, ("ADDED",))

    assert result.returncode == 1
    assert f"duplicate ID '{FIXTURE_REQUIREMENT_ID}'" in result.stdout


def test_migration_helper_is_idempotent_and_advances_later_delta_ordinals(
    tmp_path: Path,
) -> None:
    helper = tmp_path / "scripts" / MIGRATION_HELPER.name
    helper.parent.mkdir(parents=True)
    shutil.copy2(MIGRATION_HELPER, helper)
    trace_test = tmp_path / "src" / "test" / "test_openspec_traceability.py"
    trace_test.parent.mkdir(parents=True)
    trace_test.write_text(
        '"""Fixture trace test."""\n\n\ndef test_active_openspec_corpus() -> None:\n    pass\n',
        encoding="utf-8",
    )
    _write_untraced_requirement(
        tmp_path / "openspec" / "specs" / "demo" / "spec.md",
        "# Demo\n\n## Purpose\n\nFixture.\n\n## Requirements",
        "main",
    )
    for change in ("change-a", "change-b"):
        _write_untraced_requirement(
            tmp_path / "openspec" / "changes" / change / "specs" / "demo" / "spec.md",
            "## MODIFIED Requirements",
            change,
        )
    archived = tmp_path / "openspec" / "changes" / "archive" / "old" / "specs" / "demo" / "spec.md"
    _write_untraced_requirement(archived, "## MODIFIED Requirements", "archive")
    archived_before = archived.read_text(encoding="utf-8")

    first = subprocess.run(
        [sys.executable, str(helper)],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )
    assert first.returncode == 0, first.stdout + first.stderr
    first_snapshot = {
        path.relative_to(tmp_path): path.read_bytes()
        for path in tmp_path.rglob("*")
        if path.is_file()
    }

    second = subprocess.run(
        [sys.executable, str(helper)],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )
    second_snapshot = {
        path.relative_to(tmp_path): path.read_bytes()
        for path in tmp_path.rglob("*")
        if path.is_file()
    }

    assert second.returncode == 0, second.stdout + second.stderr
    assert second_snapshot == first_snapshot
    assert archived.read_text(encoding="utf-8") == archived_before
    assert f"ID: {FIXTURE_REQUIREMENT_ID}" in (
        tmp_path / "openspec" / "changes" / "change-a" / "specs" / "demo" / "spec.md"
    ).read_text(encoding="utf-8")
    assert f"ID: {'REQ-' + 'demo-002'}" in (
        tmp_path / "openspec" / "changes" / "change-b" / "specs" / "demo" / "spec.md"
    ).read_text(encoding="utf-8")
