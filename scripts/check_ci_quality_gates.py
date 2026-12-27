#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml>=6.0"]
# ///
"""Validate the manual advisory Actions adapter for local quality gates."""

from __future__ import annotations

import argparse
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

DEFAULT_WORKFLOW = Path(".github/workflows/ci.yml")
ADVISORY_JOB_ID = "advisory-local-quality-gates"
LOCAL_RUNNER_COMMAND = "uv run python scripts/run_local_quality_gates.py"
REQUIRED_RUNNER_LABELS = {"self-hosted", "Linux", "X64", "tzeusy", "docker"}


def _workflow_trigger(workflow: Mapping[Any, Any]) -> Mapping[str, Any]:
    trigger = workflow.get("on", workflow.get(True, {}))
    return trigger if isinstance(trigger, Mapping) else {}


def _steps(job: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    steps = job.get("steps", [])
    if not isinstance(steps, list):
        return []
    return [step for step in steps if isinstance(step, Mapping)]


def _has_runner_command(job: Mapping[str, Any]) -> bool:
    return any(
        isinstance(step.get("run"), str) and LOCAL_RUNNER_COMMAND in str(step["run"])
        for step in _steps(job)
    )


def _runner_command(job: Mapping[str, Any]) -> str:
    for step in _steps(job):
        command = step.get("run")
        if isinstance(command, str) and LOCAL_RUNNER_COMMAND in command:
            return command
    return ""


def _has_report_artifact(job: Mapping[str, Any]) -> bool:
    for step in _steps(job):
        if not str(step.get("uses", "")).startswith("actions/upload-artifact@"):
            continue
        settings = step.get("with", {})
        if not isinstance(settings, Mapping):
            continue
        if "build/local-quality-gates" not in str(settings.get("path", "")):
            continue
        condition = str(step.get("if", "")).replace("${{", "").replace("}}", "").strip()
        if condition == "always()":
            return True
    return False


def validate_workflow(path: Path) -> list[str]:
    """Return actionable violations of the non-blocking Actions policy."""

    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        return [f"Unable to load {path}: {exc}"]
    if not isinstance(loaded, Mapping):
        return [f"{path} must contain a YAML mapping"]

    errors: list[str] = []
    trigger = _workflow_trigger(loaded)
    for event in sorted(set(trigger) - {"workflow_dispatch"}):
        errors.append(f"Actions is manual-only; remove automatic {event} trigger")
    if "workflow_dispatch" not in trigger:
        errors.append("Actions advisory adapter must expose workflow_dispatch")

    permissions = loaded.get("permissions", {})
    if not isinstance(permissions, Mapping) or permissions.get("contents") != "read":
        errors.append("Actions advisory permissions must default to contents: read")

    jobs = loaded.get("jobs", {})
    if not isinstance(jobs, Mapping):
        return [*errors, "Actions advisory adapter must define jobs"]
    unexpected_jobs = sorted(set(jobs) - {ADVISORY_JOB_ID})
    if unexpected_jobs:
        errors.append("Actions must not recreate merge-gate jobs: " + ", ".join(unexpected_jobs))
    job = jobs.get(ADVISORY_JOB_ID, {})
    if not isinstance(job, Mapping):
        return [*errors, f"Actions is missing advisory job {ADVISORY_JOB_ID}"]

    runs_on = job.get("runs-on", [])
    labels = {str(value) for value in runs_on} if isinstance(runs_on, list) else {str(runs_on)}
    missing_labels = sorted(REQUIRED_RUNNER_LABELS - labels)
    if missing_labels:
        errors.append(
            "Actions advisory job must use the trusted self-hosted runner labels: "
            + ", ".join(missing_labels)
        )
    if any("ubuntu-latest" in value for value in labels):
        errors.append("Actions advisory job must never consume a GitHub-hosted runner")
    if not _has_runner_command(job):
        errors.append(f"Actions advisory job must execute {LOCAL_RUNNER_COMMAND}")
    runner_command = _runner_command(job)
    for required_option in ("--expect-head", "--all", "--report-json"):
        if runner_command and required_option not in runner_command:
            errors.append(f"Actions advisory local evidence must include {required_option}")
    if not _has_report_artifact(job):
        errors.append("Actions advisory job must upload the local diagnostic artifact")
    return errors


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workflow", nargs="?", type=Path, default=DEFAULT_WORKFLOW)
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    errors = validate_workflow(args.workflow)
    if errors:
        print("Local quality-gate adapter violations:")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"Local quality-gate adapter verified: {args.workflow}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
