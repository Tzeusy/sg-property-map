from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from scripts import run_local_quality_gates as local_gates  # noqa: E402
from scripts.check_ci_quality_gates import validate_workflow  # noqa: E402

WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"
QUALITY_GATE_GUIDE = REPO_ROOT / "docs" / "CI_QUALITY_GATES.md"
AGENT_GUIDE = REPO_ROOT / "AGENTS.md"
EXPECTED_MANDATORY_GATES = {
    "python-dependencies",
    "web-dependencies",
    "postgres-ready",
    "postgres-test-database",
    "postgres-test-database-cleanup",
    "diff-sanity",
    "local-gate-contract",
    "local-gate-tests",
    "python-lint",
    "python-typecheck",
    "static-export-contracts",
    "supply-chain-policy",
    "supply-chain-removal-tests",
    "supply-chain-tests",
    "backend-tests",
    "web-lint",
    "web-typecheck",
    "web-build",
    "web-city",
    "web-unit-tests",
    "openspec-strict",
}


Workflow = dict[str | bool, Any]


def _load_workflow() -> Workflow:
    return cast(Workflow, yaml.safe_load(WORKFLOW.read_text(encoding="utf-8")))


def _write_workflow(tmp_path: Path, workflow: Workflow) -> Path:
    path = tmp_path / "ci.yml"
    path.write_text(yaml.safe_dump(workflow, sort_keys=False), encoding="utf-8")
    return path


def _advisory_job(workflow: Workflow) -> dict[str, Any]:
    jobs = cast(dict[str, Any], workflow["jobs"])
    return cast(dict[str, Any], jobs["advisory-local-quality-gates"])


def test_repository_workflow_is_a_valid_manual_advisory_adapter() -> None:
    assert validate_workflow(WORKFLOW) == []


def test_automatic_actions_trigger_is_rejected(tmp_path: Path) -> None:
    workflow = _load_workflow()
    trigger = cast(dict[str, Any], workflow.get("on", workflow.get(True)))
    trigger["pull_request"] = {"branches": ["main"]}

    errors = validate_workflow(_write_workflow(tmp_path, workflow))

    assert any("manual-only" in error and "pull_request" in error for error in errors)


def test_github_hosted_runner_is_rejected(tmp_path: Path) -> None:
    workflow = _load_workflow()
    advisory = _advisory_job(workflow)
    advisory["runs-on"] = "ubuntu-latest"

    errors = validate_workflow(_write_workflow(tmp_path, workflow))

    assert any("self-hosted" in error for error in errors)


def test_advisory_workflow_must_delegate_to_local_runner(tmp_path: Path) -> None:
    workflow = _load_workflow()
    advisory = _advisory_job(workflow)
    steps = cast(list[dict[str, Any]], advisory["steps"])
    run_step = next(step for step in steps if isinstance(step, dict) and "run" in step)
    run_step["run"] = "true"

    errors = validate_workflow(_write_workflow(tmp_path, workflow))

    assert any("run_local_quality_gates.py" in error for error in errors)


def test_advisory_workflow_must_bind_and_widen_local_evidence(tmp_path: Path) -> None:
    workflow = _load_workflow()
    advisory = _advisory_job(workflow)
    steps = cast(list[dict[str, Any]], advisory["steps"])
    run_step = next(step for step in steps if "run_local_quality_gates.py" in step.get("run", ""))
    run_step["run"] = str(run_step["run"]).replace("--expect-head", "--removed")

    errors = validate_workflow(_write_workflow(tmp_path, workflow))

    assert any("--expect-head" in error for error in errors)

    run_step["run"] = str(run_step["run"]).replace("--all", "--removed-all")
    errors = validate_workflow(_write_workflow(tmp_path, workflow))

    assert any("--all" in error for error in errors)


def test_advisory_workflow_preserves_local_report_artifact(tmp_path: Path) -> None:
    workflow = _load_workflow()
    advisory = _advisory_job(workflow)
    steps = cast(list[dict[str, Any]], advisory["steps"])
    advisory["steps"] = [
        step
        for step in steps
        if not str(step.get("uses", "")).startswith("actions/upload-artifact@")
    ]

    errors = validate_workflow(_write_workflow(tmp_path, workflow))

    assert any("diagnostic artifact" in error for error in errors)


def test_advisory_workflow_retains_supply_chain_reports() -> None:
    workflow = _load_workflow()
    advisory = _advisory_job(workflow)
    steps = cast(list[dict[str, Any]], advisory["steps"])
    artifact = next(
        step for step in steps if str(step.get("uses", "")).startswith("actions/upload-artifact@")
    )

    assert "build/supply-chain/" in str(artifact["with"]["path"])


def test_governance_makes_local_report_authoritative_and_actions_advisory() -> None:
    guide = QUALITY_GATE_GUIDE.read_text(encoding="utf-8")
    agent_guide = AGENT_GUIDE.read_text(encoding="utf-8")

    assert "scripts/run_local_quality_gates.py" in guide
    assert "authoritative" in guide.lower()
    assert "manual" in guide.lower() and "advisory" in guide.lower()
    assert "GitHub Actions" in agent_guide
    assert "never a merge blocker" in agent_guide


def test_mandatory_gate_inventory_preserves_rfc_0005_evidence() -> None:
    assert {gate.id for gate in local_gates.GATES if gate.selection == "mandatory"} == (
        EXPECTED_MANDATORY_GATES
    )


def test_browser_gate_delegates_to_web_map_gate() -> None:
    browser_gate = next(gate for gate in local_gates.GATES if gate.id == "web-gate")

    assert browser_gate.selection == "browser"
    assert browser_gate.argv == ("npm", "--prefix", "web", "run", "gate")


def test_web_build_and_city_precede_web_unit_tests() -> None:
    gate_ids = [gate.id for gate in local_gates.GATES]

    assert gate_ids.index("web-build") < gate_ids.index("web-unit-tests")
    assert gate_ids.index("web-city") < gate_ids.index("web-unit-tests")


def test_test_database_is_prepared_and_bound_to_exact_head() -> None:
    identity = local_gates.GitIdentity("main", "base", "merge", "a" * 40)
    run_id = "b" * 12

    gates = local_gates._materialize_gates(local_gates.GATES, identity, run_id=run_id)
    prepare = next(gate for gate in gates if gate.id == "postgres-test-database")
    cleanup = next(gate for gate in gates if gate.id == "postgres-test-database-cleanup")
    export = next(gate for gate in gates if gate.id == "static-public-export")
    database_name = f"test_property_agent_{identity.head_sha[:12]}_{run_id}"

    assert prepare.argv[-1] == database_name
    assert cleanup.argv[-1] == database_name
    assert "--drop" in cleanup.argv
    assert cleanup.blocking is False
    assert dict(export.env)["DATABASE_URL"].endswith(f"/{database_name}")


def test_shared_web_hotspot_selects_static_and_browser_gates() -> None:
    selection = local_gates.classify_changed_paths(["web/src/main.tsx"])

    assert selection.matches["static_public"] == ("web/src/main.tsx",)
    assert selection.matches["browser"] == ("web/src/main.tsx",)
    assert selection.matches["specs"] == ()


def test_openspec_change_selects_trace_and_shape_gates() -> None:
    selection = local_gates.classify_changed_paths(["openspec/specs/static-public-mode/spec.md"])

    assert selection.matches["specs"]
    assert selection.matches["shape"]


def test_gate_policy_change_selects_every_conditional_gate() -> None:
    selection = local_gates.classify_changed_paths(["scripts/run_local_quality_gates.py"])

    assert all(selection.matches[name] for name in local_gates.CONDITIONAL_SELECTIONS)


def test_irrelevant_change_records_every_conditional_as_not_selected() -> None:
    selection = local_gates.classify_changed_paths(["docs/SETUP_GUIDE.md"])
    gates = local_gates.select_gates(selection)

    assert all(gate.selection == "mandatory" for gate in gates)
    assert all(
        selection.rationale(name).startswith("not selected")
        for name in local_gates.CONDITIONAL_SELECTIONS
    )


def test_forced_conditional_gate_is_additive() -> None:
    selection = local_gates.classify_changed_paths(["README.md"])

    gates = local_gates.select_gates(
        selection,
        required_gate_ids={"project-shape"},
    )

    assert "project-shape" in {gate.id for gate in gates}
    assert {gate.id for gate in gates} >= EXPECTED_MANDATORY_GATES


def test_failed_gate_does_not_hide_later_results(tmp_path: Path, monkeypatch: Any) -> None:
    gates = (
        local_gates.Gate("first", "First", ("first",), "mandatory"),
        local_gates.Gate("second", "Second", ("second",), "mandatory"),
    )
    calls: list[str] = []
    monkeypatch.chdir(tmp_path)

    def executor(gate: local_gates.Gate, log_path: Path) -> int:
        calls.append(gate.id)
        log_path.write_text(gate.id, encoding="utf-8")
        return 1 if gate.id == "first" else 0

    results = local_gates.execute_gate_plan(
        gates,
        repo_root=tmp_path,
        log_dir=Path("logs"),
        executor=executor,
    )

    assert calls == ["first", "second"]
    assert [result.status for result in results] == ["failed", "passed"]
    assert [result.log_path for result in results] == [
        "logs/first.log",
        "logs/second.log",
    ]


def test_repository_state_rejects_dirty_or_moved_head() -> None:
    assert local_gates.repository_state_errors(
        expected_head="abc",
        actual_head="def",
        porcelain=" M tracked.py",
    ) == [
        "HEAD moved during local quality gates: expected abc, found def",
        "worktree is dirty; exact-head evidence requires committed files",
    ]


def test_report_binds_results_to_exact_base_merge_base_and_head(tmp_path: Path) -> None:
    identity = local_gates.GitIdentity(
        base_ref="main",
        base_sha="base",
        merge_base_sha="merge-base",
        head_sha="head",
    )
    selection = local_gates.classify_changed_paths(["README.md"])
    result = local_gates.GateResult(
        id="diff-sanity",
        name="Diff Sanity",
        argv=("git", "diff", "--check"),
        cwd=".",
        status="passed",
        returncode=0,
        duration_seconds=0.25,
        log_path="logs/diff-sanity.log",
    )

    report = local_gates.build_report(
        identity=identity,
        changed_paths=("README.md",),
        selection=selection,
        results=(result,),
        final_head="head",
        final_porcelain="",
    )
    report_path = tmp_path / "report.json"
    local_gates.write_report(report_path, report)
    persisted = json.loads(report_path.read_text(encoding="utf-8"))

    assert persisted["identity"] == {
        "base_ref": "main",
        "base_sha": "base",
        "merge_base_sha": "merge-base",
        "head_sha": "head",
        "final_head_sha": "head",
    }
    assert persisted["authoritative"] is True
    assert persisted["conclusion"] == "success"
    assert "environment" not in json.dumps(persisted).lower()


def test_failed_or_moved_report_is_not_authoritative() -> None:
    identity = local_gates.GitIdentity("main", "base", "merge", "head")
    selection = local_gates.classify_changed_paths([])
    result = local_gates.GateResult(
        id="python-lint",
        name="Python Lint",
        argv=("uv", "run", "ruff", "check", "."),
        cwd=".",
        status="failed",
        returncode=1,
        duration_seconds=0.1,
        log_path="lint.log",
    )

    report = local_gates.build_report(
        identity=identity,
        changed_paths=(),
        selection=selection,
        results=(result,),
        final_head="moved",
        final_porcelain="",
    )

    assert report["authoritative"] is False
    assert report["conclusion"] == "failure"
    assert report["failures"] == [
        "python-lint failed with exit code 1",
        "HEAD moved during local quality gates: expected head, found moved",
    ]


def test_advisory_gate_failure_is_reported_without_invalidating_evidence() -> None:
    identity = local_gates.GitIdentity("main", "base", "merge", "head")
    selection = local_gates.classify_changed_paths([])
    result = local_gates.GateResult(
        id="fixture-freshness",
        name="Fixture freshness advisory",
        argv=("uv", "run", "capture-fixture"),
        cwd=".",
        status="failed",
        returncode=1,
        duration_seconds=0.1,
        log_path="fixture.log",
        blocking=False,
    )

    report = local_gates.build_report(
        identity=identity,
        changed_paths=(),
        selection=selection,
        results=(result,),
        final_head="head",
        final_porcelain="",
    )

    assert report["authoritative"] is True
    assert report["warnings"] == ["fixture-freshness failed with exit code 1"]


def test_git_context_uses_merge_base_and_exact_head(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path, check=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.invalid"], cwd=tmp_path, check=True
    )
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    (tmp_path / "base.txt").write_text("base\n", encoding="utf-8")
    subprocess.run(["git", "add", "base.txt"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "base"], cwd=tmp_path, check=True)
    base_sha = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, text=True
    ).strip()
    subprocess.run(["git", "switch", "-c", "feature"], cwd=tmp_path, check=True)
    (tmp_path / "feature.txt").write_text("feature\n", encoding="utf-8")
    subprocess.run(["git", "add", "feature.txt"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "feature"], cwd=tmp_path, check=True)

    context = local_gates.resolve_git_context(tmp_path, "main")

    assert context.identity.base_sha == base_sha
    assert context.identity.merge_base_sha == base_sha
    assert context.identity.head_sha != base_sha
    assert context.changed_paths == ("feature.txt",)
