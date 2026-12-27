#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml>=6.0"]
# ///
"""Validate dependency automation, immutable pins, reports, and override hygiene."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import tempfile
import tomllib
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml

DEPENDABOT_PATH = Path(".github/dependabot.yml")
CI_WORKFLOW_PATH = Path(".github/workflows/ci.yml")
POLICY_PATH = Path("config/dependency_policy.json")
WEB_PACKAGE_PATH = Path("web/package.json")
WEB_LOCK_PATH = Path("web/package-lock.json")

REQUIRED_ECOSYSTEMS = frozenset({"uv", "npm", "github-actions", "docker"})
REQUIRED_BROWSER_DATA_PACKAGES = frozenset(
    {"browserslist", "caniuse-lite", "update-browserslist-db"}
)
ACTION_SHA_PATTERN = re.compile(r"^[0-9a-f]{40}$")
DIGEST_PATTERN = re.compile(r"@sha256:[0-9a-f]{64}$")
SEMVER_PATTERN = re.compile(r"^\d+\.\d+\.\d+$")


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_yaml(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _mapping(value: Any) -> Mapping[Any, Any]:
    return value if isinstance(value, Mapping) else {}


def _sequence(value: Any) -> Sequence[Any]:
    return value if isinstance(value, list) else []


def _action_name(reference: str) -> str:
    return reference.split("@", maxsplit=1)[0]


def _iter_action_references(workflow: Mapping[Any, Any]) -> list[str]:
    references: list[str] = []
    for job in _mapping(workflow.get("jobs")).values():
        for step in _sequence(_mapping(job).get("steps")):
            reference = _mapping(step).get("uses")
            if isinstance(reference, str) and not reference.startswith(("./", "docker://")):
                references.append(reference)
    return references


def _iter_steps(workflow: Mapping[Any, Any]) -> list[Mapping[Any, Any]]:
    return [
        _mapping(step)
        for job in _mapping(workflow.get("jobs")).values()
        for step in _sequence(_mapping(job).get("steps"))
    ]


def _validate_dependabot(root: Path) -> list[str]:
    errors: list[str] = []
    path = root / DEPENDABOT_PATH
    try:
        config = _mapping(_load_yaml(path))
    except (OSError, ValueError, yaml.YAMLError) as exc:
        return [f"Unable to load Dependabot configuration: {exc}"]

    updates = [_mapping(update) for update in _sequence(config.get("updates"))]
    ecosystems = {str(update.get("package-ecosystem", "")) for update in updates}
    for ecosystem in sorted(REQUIRED_ECOSYSTEMS - ecosystems):
        errors.append(f"Dependabot must cover the {ecosystem} package ecosystem")

    for update in updates:
        ecosystem = str(update.get("package-ecosystem", ""))
        groups = _mapping(update.get("groups"))
        if ecosystem in REQUIRED_ECOSYSTEMS and not groups:
            errors.append(f"Dependabot {ecosystem} updates must define a grouped PR policy")
        schedule = _mapping(update.get("schedule"))
        if schedule.get("interval") not in {"weekly", "monthly"}:
            errors.append(f"Dependabot {ecosystem} updates must use a reviewable cadence")

    npm_updates = [update for update in updates if update.get("package-ecosystem") == "npm"]
    if len(npm_updates) != 1 or npm_updates[0].get("directory") != "/web":
        errors.append("Dependabot npm updates must target the canonical /web lockfile")
    elif npm_updates:
        browser_group = _mapping(
            _mapping(npm_updates[0].get("groups")).get("browser-compatibility-data")
        )
        patterns = {str(pattern) for pattern in _sequence(browser_group.get("patterns"))}
        missing = REQUIRED_BROWSER_DATA_PACKAGES - patterns
        if missing:
            errors.append(
                "Dependabot browser compatibility group must refresh " + ", ".join(sorted(missing))
            )

    for ecosystem in ("uv", "github-actions"):
        ecosystem_updates = [
            update for update in updates if update.get("package-ecosystem") == ecosystem
        ]
        if len(ecosystem_updates) != 1 or ecosystem_updates[0].get("directory") != "/":
            errors.append(
                f"Dependabot {ecosystem} updates must target the canonical repository root"
            )

    docker_directories = {
        str(update.get("directory"))
        for update in updates
        if update.get("package-ecosystem") == "docker"
    }
    for directory in ("/docker/postgres",):
        if directory not in docker_directories:
            errors.append(f"Dependabot Docker updates must cover {directory}")

    return errors


def _validate_action_and_tool_pins(root: Path) -> list[str]:
    errors: list[str] = []
    workflow_directory = root / ".github/workflows"
    workflow_paths = sorted(
        {*workflow_directory.glob("*.yml"), *workflow_directory.glob("*.yaml")}
    )
    for path in workflow_paths:
        try:
            workflow = _mapping(_load_yaml(path))
        except (OSError, ValueError, yaml.YAMLError) as exc:
            errors.append(f"Unable to load {path.relative_to(root)}: {exc}")
            continue
        for reference in _iter_action_references(workflow):
            _, separator, revision = reference.partition("@")
            if not separator or not ACTION_SHA_PATTERN.fullmatch(revision):
                errors.append(
                    f"{path.relative_to(root)} action {reference} must use an immutable commit SHA"
                )

        for step in _iter_steps(workflow):
            action = _action_name(str(step.get("uses", "")))
            settings = _mapping(step.get("with"))
            if action == "astral-sh/setup-uv":
                version = str(settings.get("version", ""))
                if not SEMVER_PATTERN.fullmatch(version):
                    errors.append(f"{path.relative_to(root)} must pin setup-uv to an exact version")
            if action == "actions/setup-node":
                version = str(settings.get("node-version", ""))
                if not SEMVER_PATTERN.fullmatch(version):
                    errors.append(f"{path.relative_to(root)} must pin Node to an exact version")
            if action == "docker/setup-buildx-action":
                version = str(settings.get("version", ""))
                if not SEMVER_PATTERN.fullmatch(version.removeprefix("v")):
                    errors.append(f"{path.relative_to(root)} must pin Buildx to an exact version")
    return errors


def _docker_image_references(path: Path) -> list[str]:
    references: list[str] = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line.startswith("FROM "):
            tokens = line.split()
            reference = next(
                (token for token in tokens[1:] if not token.startswith("--") and token != "AS"),
                "",
            )
            if reference:
                references.append(reference)
        match = re.search(r"\bCOPY\s+--from=(\S+)", line)
        if match and any(marker in match.group(1) for marker in ("/", ".", ":")):
            references.append(match.group(1))
    return references


def _validate_image_pins(root: Path) -> list[str]:
    errors: list[str] = []
    for relative in (Path("docker/postgres/Dockerfile"),):
        path = root / relative
        try:
            references = _docker_image_references(path)
        except OSError as exc:
            errors.append(f"Unable to inspect {relative}: {exc}")
            continue
        for reference in references:
            if not DIGEST_PATTERN.search(reference):
                errors.append(f"{relative} base image {reference} must be digest-pinned")

    try:
        ci = _mapping(_load_yaml(root / CI_WORKFLOW_PATH))
    except (OSError, ValueError, yaml.YAMLError) as exc:
        return [*errors, f"Unable to inspect CI service images: {exc}"]
    for job_id, job in _mapping(ci.get("jobs")).items():
        for service_name, service in _mapping(_mapping(job).get("services")).items():
            image = str(_mapping(service).get("image", ""))
            if image and not DIGEST_PATTERN.search(image):
                errors.append(
                    f"CI service image {job_id}.{service_name} ({image}) must be digest-pinned"
                )
    return errors


def _parse_iso_date(value: Any, field: str, package: str, errors: list[str]) -> date | None:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        errors.append(f"Override {package} has invalid {field}; expected YYYY-MM-DD")
        return None


def _validate_override_policy(root: Path, today: date) -> list[str]:
    try:
        package = _mapping(_load_json(root / WEB_PACKAGE_PATH))
        policy = _mapping(_load_json(root / POLICY_PATH))
    except (OSError, ValueError) as exc:
        return [f"Unable to load dependency override policy: {exc}"]

    errors: list[str] = []
    overrides = {
        str(name): str(version)
        for name, version in _mapping(package.get("overrides")).items()
    }
    metadata: dict[str, Mapping[Any, Any]] = {}
    for item in _sequence(policy.get("overrides")):
        entry = _mapping(item)
        package_name = str(entry.get("package", ""))
        if package_name in metadata:
            errors.append(f"Override metadata is duplicated for {package_name}")
        metadata[package_name] = entry

    for package_name, version in overrides.items():
        entry = metadata.get(package_name)
        if entry is None:
            errors.append(f"Override {package_name} is missing dated justification metadata")
            continue
        if entry.get("ecosystem") != "npm" or str(entry.get("version")) != version:
            errors.append(f"Override {package_name} metadata does not match package.json")
        reason = str(entry.get("reason", "")).strip()
        if len(reason) < 20:
            errors.append(f"Override {package_name} must include a concrete reason")
        _parse_iso_date(entry.get("introduced_on"), "introduced_on", package_name, errors)
        review_by = _parse_iso_date(entry.get("review_by"), "review_by", package_name, errors)
        if review_by is not None and review_by < today:
            errors.append(f"Override {package_name} review expired on {review_by.isoformat()}")
        if entry.get("removal_test") is not True:
            errors.append(f"Override {package_name} must opt into the automated removal test")

    for package_name in sorted(metadata.keys() - overrides.keys()):
        errors.append(f"Override metadata for {package_name} has no matching package.json override")
    return errors


def _declared_python_dependencies(pyproject: Mapping[Any, Any]) -> set[str]:
    project_dependencies = {
        str(item) for item in _sequence(_mapping(pyproject.get("project")).get("dependencies"))
    }
    group_dependencies = {
        str(item)
        for dependencies in _mapping(pyproject.get("dependency-groups")).values()
        for item in _sequence(dependencies)
    }
    return project_dependencies | group_dependencies


def _validate_compatibility_constraints(root: Path, today: date) -> list[str]:
    try:
        policy = _mapping(_load_json(root / POLICY_PATH))
        pyproject = _mapping(tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8")))
        web_package = _mapping(_load_json(root / WEB_PACKAGE_PATH))
        dependabot = _mapping(_load_yaml(root / DEPENDABOT_PATH))
    except (OSError, ValueError, tomllib.TOMLDecodeError, yaml.YAMLError) as exc:
        return [f"Unable to load compatibility constraints: {exc}"]

    errors: list[str] = []
    declared_python = _declared_python_dependencies(pyproject)
    declared_npm = {
        str(package): str(version)
        for section in ("dependencies", "devDependencies")
        for package, version in _mapping(web_package.get(section)).items()
    }
    constraint_sets = [
        _mapping(item) for item in _sequence(policy.get("compatibility_constraints"))
    ]
    seen_ids: set[str] = set()
    constrained_packages: set[tuple[str, str]] = set()
    for constraint_set in constraint_sets:
        constraint_id = str(constraint_set.get("id", "")).strip()
        if not constraint_id:
            errors.append("Compatibility constraint set is missing an id")
            continue
        if constraint_id in seen_ids:
            errors.append(f"Compatibility constraint id is duplicated: {constraint_id}")
        seen_ids.add(constraint_id)
        ecosystem = str(constraint_set.get("ecosystem", ""))
        if ecosystem not in {"uv", "npm"}:
            errors.append(
                f"Compatibility constraint {constraint_id} must use the uv or npm ecosystem"
            )
        reason = str(constraint_set.get("reason", "")).strip()
        if len(reason) < 40:
            errors.append(f"Compatibility constraint {constraint_id} needs a concrete reason")
        _parse_iso_date(
            constraint_set.get("introduced_on"), "introduced_on", constraint_id, errors
        )
        review_by = _parse_iso_date(
            constraint_set.get("review_by"), "review_by", constraint_id, errors
        )
        if review_by is not None and review_by < today:
            errors.append(
                f"Compatibility constraint {constraint_id} review expired on "
                f"{review_by.isoformat()}"
            )
        if constraint_set.get("removal_test") is not True:
            errors.append(
                f"Compatibility constraint {constraint_id} must enable its removal test"
            )
        probe_command = [str(item) for item in _sequence(constraint_set.get("probe_command"))]
        expected_probe = {
            "uv": ["uv", "run", "ty", "check"],
            "npm": ["npm", "run", "lint"],
        }.get(ecosystem)
        if expected_probe is not None and probe_command != expected_probe:
            errors.append(
                f"Compatibility constraint {constraint_id} must probe the mandatory "
                f"{'ty' if ecosystem == 'uv' else 'web lint'} gate"
            )

        constraints = [_mapping(item) for item in _sequence(constraint_set.get("constraints"))]
        if not constraints:
            errors.append(f"Compatibility constraint {constraint_id} has no package pins")
        for constraint in constraints:
            package = str(constraint.get("package", "")).strip()
            version = str(constraint.get("version", "")).strip()
            unconstrained = str(constraint.get("unconstrained", "")).strip()
            if not package or not version or not unconstrained:
                errors.append(
                    f"Compatibility constraint {constraint_id} has incomplete package metadata"
                )
                continue
            package_key = (ecosystem, package)
            if package_key in constrained_packages:
                errors.append(f"Compatibility constraint metadata is duplicated for {package}")
            constrained_packages.add(package_key)
            if ecosystem == "uv":
                exact = f"{package}=={version}"
                if exact not in declared_python:
                    errors.append(
                        f"Compatibility constraint {package} does not match "
                        f"pyproject.toml ({exact})"
                    )
                if unconstrained in declared_python:
                    errors.append(
                        f"Compatibility constraint {package} leaves its unconstrained "
                        "specifier active"
                    )
            elif ecosystem == "npm" and declared_npm.get(package) != version:
                errors.append(
                    f"Compatibility constraint {package} does not match "
                    f"web/package.json ({version})"
                )

    ignored_packages = {
        (str(_mapping(update).get("package-ecosystem", "")), dependency_name)
        for update in _sequence(dependabot.get("updates"))
        for ignored in _sequence(_mapping(update).get("ignore"))
        for dependency_name in [str(_mapping(ignored).get("dependency-name", ""))]
        if dependency_name
    }
    for ecosystem, package in sorted(constrained_packages & ignored_packages):
        errors.append(
            f"Dependabot must surface {ecosystem} compatibility constraint {package} "
            "for review, not ignore it"
        )
    return errors


def _validate_local_supply_chain_gates(root: Path) -> list[str]:
    try:
        runner = (root / "scripts/run_local_quality_gates.py").read_text(encoding="utf-8")
    except OSError as exc:
        return [f"Unable to inspect local supply-chain gates: {exc}"]

    errors: list[str] = []
    required_fragments = (
        '"supply-chain-policy"',
        '"--generate-reports"',
        '"supply-chain-removal-tests"',
        '"--test-override-removal"',
        '"supply-chain-tests"',
        '"src/test/test_supply_chain_policy.py"',
    )
    for fragment in required_fragments:
        if fragment not in runner:
            errors.append(f"Authoritative local quality gates must include {fragment}")
    return errors


def validate_repository(root: Path, *, today: date | None = None) -> list[str]:
    """Return supply-chain policy violations for a repository checkout."""

    effective_today = today or datetime.now(UTC).date()
    errors: list[str] = []
    errors.extend(_validate_dependabot(root))
    errors.extend(_validate_action_and_tool_pins(root))
    errors.extend(_validate_image_pins(root))
    errors.extend(_validate_override_policy(root, effective_today))
    errors.extend(_validate_compatibility_constraints(root, effective_today))
    errors.extend(_validate_local_supply_chain_gates(root))
    if (root / "package-lock.json").exists() and not (root / "package.json").exists():
        errors.append("Root package-lock.json is orphaned; npm state belongs under web/")
    return errors


def _license_errors(
    entries: Sequence[tuple[str, str]],
    *,
    deny_contains: Sequence[str],
    unknown_values: Sequence[str],
) -> list[str]:
    errors: list[str] = []
    unknown = {value.casefold() for value in unknown_values}
    denied = tuple(value.casefold() for value in deny_contains)
    for package, license_name in entries:
        normalized = license_name.strip().casefold()
        if normalized in unknown:
            errors.append(f"Dependency {package} has an unknown license: {license_name!r}")
        elif any(marker in normalized for marker in denied):
            errors.append(f"Dependency {package} has a denied license: {license_name}")
    return errors


def validate_dependency_reports(
    policy: Mapping[str, Any],
    python_audit: Mapping[str, Any],
    npm_audit: Mapping[str, Any],
    python_licenses: Sequence[Mapping[str, Any]],
    npm_licenses: Mapping[str, Any],
) -> list[str]:
    """Return violations from machine-readable vulnerability and license reports."""

    errors: list[str] = []
    vulnerability_policy = _mapping(policy.get("vulnerability_policy"))
    python_dependencies = _sequence(python_audit.get("dependencies"))
    if not python_dependencies:
        errors.append("Python audit report has no dependency records")
    if vulnerability_policy.get("python") == "any-known":
        for dependency in python_dependencies:
            entry = _mapping(dependency)
            vulnerabilities = _sequence(entry.get("vulns"))
            if vulnerabilities:
                ids = ", ".join(str(_mapping(vuln).get("id")) for vuln in vulnerabilities)
                errors.append(
                    f"Python dependency {entry.get('name')} {entry.get('version')} has known "
                    f"vulnerabilities: {ids}"
                )

    npm_counts = _mapping(_mapping(npm_audit.get("metadata")).get("vulnerabilities"))
    if not npm_counts:
        errors.append("npm audit report has no vulnerability summary")
    threshold = str(vulnerability_policy.get("npm_fail_at", "high"))
    severity_order = ("info", "low", "moderate", "high", "critical")
    try:
        threshold_index = severity_order.index(threshold)
    except ValueError:
        errors.append(f"Unknown npm vulnerability threshold: {threshold}")
    else:
        for severity in severity_order[threshold_index:]:
            count = int(npm_counts.get(severity, 0) or 0)
            if count:
                errors.append(f"npm audit reports {count} {severity} vulnerabilities")

    license_policy = _mapping(policy.get("license_policy"))
    deny_contains = [str(item) for item in _sequence(license_policy.get("deny_contains"))]
    unknown_values = [str(item) for item in _sequence(license_policy.get("unknown_values"))]
    python_entries = [
        (str(entry.get("Name", "unknown")), str(entry.get("License", "")))
        for entry in python_licenses
    ]
    npm_entries = [
        (str(package), str(_mapping(details).get("licenses", "")))
        for package, details in npm_licenses.items()
    ]
    if not python_entries:
        errors.append("Python license report has no dependency records")
    if not npm_entries:
        errors.append("npm license report has no dependency records")
    errors.extend(
        _license_errors(
            [*python_entries, *npm_entries],
            deny_contains=deny_contains,
            unknown_values=unknown_values,
        )
    )
    return errors


def _extract_package_license(metadata: Mapping[Any, Any]) -> str:
    raw = metadata.get("license")
    if isinstance(raw, str):
        return raw.strip()
    if isinstance(raw, Mapping):
        return str(raw.get("type", "")).strip()
    raw_list = metadata.get("licenses")
    if isinstance(raw_list, list):
        parts: list[str] = []
        for item in raw_list:
            if isinstance(item, Mapping):
                value = str(item.get("type", "")).strip()
            else:
                value = str(item).strip()
            if value:
                parts.append(value)
        return " OR ".join(parts)
    if isinstance(raw_list, str):
        return raw_list.strip()
    return ""


def _is_installed_node_modules_package_json(rel_parts: tuple[str, ...]) -> bool:
    """Return True iff *rel_parts* (under node_modules/) matches an installed package root.

    Every hop must follow ``(<pkg>|@scope/<pkg>)(/node_modules/(<pkg>|@scope/<pkg>))*/package.json``
    so nested fixture files like ``pkg/test/fixtures/node_modules/fake/package.json`` are ignored.
    """
    if len(rel_parts) < 2 or rel_parts[-1] != "package.json":
        return False
    if any(not part or part.startswith(".") for part in rel_parts):
        return False
    idx = 0
    end = len(rel_parts) - 1
    while True:
        if idx >= end:
            return False
        part = rel_parts[idx]
        if part == "node_modules":
            return False
        if part.startswith("@"):
            if idx + 1 >= end:
                return False
            pkg = rel_parts[idx + 1]
            if pkg == "node_modules" or pkg.startswith("@"):
                return False
            idx += 2
        else:
            idx += 1
        if idx == end:
            return True
        if rel_parts[idx] != "node_modules":
            return False
        idx += 1


def _collect_web_license_inventory(web_dir: Path) -> dict[str, dict[str, str]]:
    """Collect npm dependency licenses from web/node_modules (or web/package-lock.json)."""
    inventory: dict[str, dict[str, str]] = {}
    node_modules = web_dir / "node_modules"
    if node_modules.is_dir():
        for package_json in sorted(node_modules.rglob("package.json")):
            rel_parts = package_json.relative_to(node_modules).parts
            if not _is_installed_node_modules_package_json(rel_parts):
                continue
            metadata = _mapping(_load_json(package_json))
            name = str(metadata.get("name", "")).strip()
            version = str(metadata.get("version", "")).strip()
            if not name or not version:
                continue
            inventory[f"{name}@{version}"] = {"licenses": _extract_package_license(metadata)}
        return dict(sorted(inventory.items()))

    lock_path = web_dir / "package-lock.json"
    if lock_path.is_file():
        lock = _mapping(_load_json(lock_path))
        for package_path, raw_details in sorted(_mapping(lock.get("packages")).items()):
            if not package_path or not isinstance(package_path, str):
                continue
            details = _mapping(raw_details)
            version = str(details.get("version", "")).strip()
            if not version:
                continue
            name = str(details.get("name", "")).strip()
            if not name:
                _, _, tail = package_path.rpartition("node_modules/")
                name = tail
            if not name:
                continue
            inventory[f"{name}@{version}"] = {"licenses": _extract_package_license(details)}
        return dict(sorted(inventory.items()))

    raise FileNotFoundError(f"Missing both {node_modules} and {lock_path}")


def generate_dependency_reports(root: Path, reports_dir: Path) -> list[str]:
    """Generate frozen dependency vulnerability and license reports."""

    reports_dir.mkdir(parents=True, exist_ok=True)
    reports_dir = reports_dir.resolve()
    commands = (
        (
            "Python requirements export",
            [
                "uv",
                "export",
                "--frozen",
                "--format",
                "requirements-txt",
                "--no-dev",
                "--no-emit-project",
                "--no-hashes",
                "--output-file",
                str(reports_dir / "python-requirements.txt"),
            ],
            frozenset({0}),
            None,
        ),
        (
            "Python vulnerability audit",
            [
                "uv",
                "run",
                "pip-audit",
                "--no-deps",
                "--requirement",
                str(reports_dir / "python-requirements.txt"),
                "--format",
                "json",
                "--output",
                str(reports_dir / "python-audit.json"),
            ],
            frozenset({0, 1}),
            None,
        ),
        (
            "npm vulnerability audit",
            ["npm", "--prefix", "web", "audit", "--json"],
            frozenset({0, 1}),
            reports_dir / "npm-audit.json",
        ),
        (
            "Python license inventory",
            [
                "uv",
                "run",
                "pip-licenses",
                "--format=json",
                "--with-urls",
                "--ignore-packages",
                "property-agent",
                "--output-file",
                str(reports_dir / "python-licenses.json"),
            ],
            frozenset({0}),
            None,
        ),
    )
    errors: list[str] = []
    for label, command, allowed_returncodes, stdout_path in commands:
        try:
            if stdout_path is None:
                completed = subprocess.run(
                    command,
                    cwd=root,
                    text=True,
                    capture_output=True,
                    check=False,
                    timeout=300,
                )
            else:
                with stdout_path.open("w", encoding="utf-8") as output:
                    completed = subprocess.run(
                        command,
                        cwd=root,
                        text=True,
                        stdout=output,
                        stderr=subprocess.PIPE,
                        check=False,
                        timeout=300,
                    )
        except subprocess.TimeoutExpired:
            errors.append(f"{label} timed out")
            continue
        except OSError:
            errors.append(f"{label} could not execute")
            continue
        if completed.returncode not in allowed_returncodes:
            errors.append(f"{label} failed with exit code {completed.returncode}")

    try:
        npm_inventory = _collect_web_license_inventory(root / "web")
        (reports_dir / "npm-licenses.json").write_text(
            json.dumps(npm_inventory, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except (OSError, ValueError) as exc:
        errors.append(f"npm license inventory failed: {exc}")

    return errors


def _version_key(value: str) -> tuple[int, ...]:
    match = re.match(r"^(\d+(?:\.\d+)*)", value)
    return tuple(int(part) for part in match.group(1).split(".")) if match else ()


def test_override_removal(root: Path) -> list[str]:
    """Resolve each npm override without the pin and flag pins that are now removable."""

    package = _mapping(_load_json(root / WEB_PACKAGE_PATH))
    lock = root / WEB_LOCK_PATH
    policy = _mapping(_load_json(root / POLICY_PATH))
    overrides = _mapping(package.get("overrides"))
    errors: list[str] = []
    for item in _sequence(policy.get("overrides")):
        entry = _mapping(item)
        package_name = str(entry.get("package", ""))
        if not package_name or entry.get("removal_test") is not True:
            continue
        with tempfile.TemporaryDirectory(prefix="dependency-override-") as temporary:
            target = Path(temporary)
            candidate_package = dict(package)
            candidate_overrides = dict(overrides)
            candidate_overrides.pop(package_name, None)
            candidate_package["overrides"] = candidate_overrides
            (target / "package.json").write_text(
                json.dumps(candidate_package, indent=2) + "\n", encoding="utf-8"
            )
            shutil.copy2(lock, target / "package-lock.json")
            try:
                completed = subprocess.run(
                    [
                        "npm",
                        "install",
                        "--package-lock-only",
                        "--ignore-scripts",
                        "--no-audit",
                        "--no-fund",
                    ],
                    cwd=target,
                    text=True,
                    capture_output=True,
                    check=False,
                    timeout=180,
                )
            except subprocess.TimeoutExpired:
                errors.append(f"Override {package_name} removal test timed out")
                continue
            except OSError:
                errors.append(f"Override {package_name} removal test could not execute npm")
                continue
            if completed.returncode != 0:
                errors.append(
                    f"Override {package_name} removal test could not resolve the lockfile"
                )
                continue
            candidate_lock = _mapping(_load_json(target / "package-lock.json"))
            versions = [
                str(_mapping(details).get("version", ""))
                for dependency_path, details in _mapping(candidate_lock.get("packages")).items()
                if str(dependency_path).endswith(f"node_modules/{package_name}")
            ]
            required = str(entry.get("version", ""))
            resolves_safely = versions and all(
                _version_key(version) >= _version_key(required) for version in versions
            )
            if resolves_safely:
                errors.append(
                    f"Override {package_name} is removable; unpinned resolution is "
                    + ", ".join(sorted(set(versions)))
                )
    return errors


def test_compatibility_constraint_removal(root: Path) -> list[str]:
    """Resolve each compatibility tuple without pins and flag a now-green probe."""

    policy = _mapping(_load_json(root / POLICY_PATH))
    errors: list[str] = []
    for raw_constraint_set in _sequence(policy.get("compatibility_constraints")):
        constraint_set = _mapping(raw_constraint_set)
        constraint_id = str(constraint_set.get("id", "unknown"))
        if constraint_set.get("removal_test") is not True:
            continue
        ecosystem = str(constraint_set.get("ecosystem", ""))
        constraints = [_mapping(item) for item in _sequence(constraint_set.get("constraints"))]
        probe_command = [str(item) for item in _sequence(constraint_set.get("probe_command"))]
        with tempfile.TemporaryDirectory(prefix="dependency-constraint-") as temporary:
            target = Path(temporary) / "repository"
            target.mkdir()
            packages: list[str] = []
            if ecosystem == "uv":
                for filename in ("pyproject.toml", "uv.lock"):
                    shutil.copy2(root / filename, target / filename)
                for directory in ("src", "scripts"):
                    shutil.copytree(
                        root / directory,
                        target / directory,
                        ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"),
                    )
                manifest_path = target / "pyproject.toml"
                contents = manifest_path.read_text(encoding="utf-8")
                for constraint in constraints:
                    package = str(constraint.get("package", ""))
                    version = str(constraint.get("version", ""))
                    unconstrained = str(constraint.get("unconstrained", ""))
                    exact = f"{package}=={version}"
                    if exact not in contents:
                        errors.append(
                            f"Compatibility constraint {constraint_id} removal probe cannot "
                            f"find {exact}"
                        )
                        continue
                    contents = contents.replace(exact, unconstrained)
                    packages.append(package)
                manifest_path.write_text(contents, encoding="utf-8")
                working_directory = target
                resolution_command = ["uv", "lock"]
                for package in packages:
                    resolution_command.extend(("--upgrade-package", package))
                install_command = ["uv", "sync", "--frozen"]
            elif ecosystem == "npm":
                shutil.copytree(
                    root / "web",
                    target / "web",
                    ignore=shutil.ignore_patterns(
                        "node_modules",
                        "dist",
                        "build",
                        "coverage",
                        "playwright-report",
                        "test-results",
                        ".cache",
                        ".out",
                    ),
                )
                manifest_path = target / WEB_PACKAGE_PATH
                package_json = _mapping(_load_json(manifest_path))
                package_sections = {
                    section: dict(_mapping(package_json.get(section)))
                    for section in ("dependencies", "devDependencies")
                }
                for constraint in constraints:
                    package = str(constraint.get("package", ""))
                    version = str(constraint.get("version", ""))
                    unconstrained = str(constraint.get("unconstrained", ""))
                    section = next(
                        (
                            section_name
                            for section_name, dependencies in package_sections.items()
                            if dependencies.get(package) == version
                        ),
                        None,
                    )
                    if section is None:
                        errors.append(
                            f"Compatibility constraint {constraint_id} removal probe cannot "
                            f"find {package}@{version}"
                        )
                        continue
                    package_sections[section][package] = unconstrained
                    packages.append(package)
                mutable_package_json = dict(package_json)
                mutable_package_json.update(package_sections)
                manifest_path.write_text(
                    json.dumps(mutable_package_json, indent=2) + "\n", encoding="utf-8"
                )
                working_directory = target / "web"
                resolution_command = [
                    "npm",
                    "update",
                    *packages,
                    "--package-lock-only",
                    "--ignore-scripts",
                    "--no-audit",
                    "--no-fund",
                ]
                install_command = [
                    "npm",
                    "ci",
                    "--ignore-scripts",
                    "--no-audit",
                    "--no-fund",
                ]
            else:
                errors.append(
                    f"Compatibility constraint {constraint_id} removal probe does not support "
                    f"ecosystem {ecosystem or 'missing'}"
                )
                continue

            if len(packages) != len(constraints):
                continue
            phase = "resolution"
            try:
                resolution_result = subprocess.run(
                    resolution_command,
                    cwd=working_directory,
                    text=True,
                    capture_output=True,
                    check=False,
                    timeout=300,
                )
                if resolution_result.returncode != 0:
                    errors.append(
                        f"Compatibility constraint {constraint_id} removal probe could not "
                        "resolve the unpinned lock"
                    )
                    continue
                phase = "install"
                install_result = subprocess.run(
                    install_command,
                    cwd=working_directory,
                    text=True,
                    capture_output=True,
                    check=False,
                    timeout=300,
                )
                if install_result.returncode != 0:
                    errors.append(
                        f"Compatibility constraint {constraint_id} removal probe could not "
                        "install the unpinned lock"
                    )
                    continue
                phase = "validation"
                probe_result = subprocess.run(
                    probe_command,
                    cwd=working_directory,
                    text=True,
                    capture_output=True,
                    check=False,
                    timeout=300,
                )
            except subprocess.TimeoutExpired:
                errors.append(f"Compatibility constraint {constraint_id} removal probe timed out")
                continue
            except OSError:
                errors.append(
                    f"Compatibility constraint {constraint_id} removal probe could not execute "
                    f"the {phase} command"
                )
                continue
            if probe_result.returncode == 0:
                errors.append(
                    f"Compatibility constraint {constraint_id} is removable; its unpinned "
                    "validation probe now passes"
                )
    return errors


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--reports-dir", type=Path)
    parser.add_argument("--generate-reports", action="store_true")
    parser.add_argument("--test-override-removal", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    root = args.root.resolve()
    errors = validate_repository(root)
    if args.generate_reports:
        if args.reports_dir is None:
            errors.append("--generate-reports requires --reports-dir")
        else:
            errors.extend(generate_dependency_reports(root, args.reports_dir))
    if args.test_override_removal:
        errors.extend(test_override_removal(root))
        errors.extend(test_compatibility_constraint_removal(root))
    if args.reports_dir is not None:
        reports = args.reports_dir
        policy = _mapping(_load_json(root / POLICY_PATH))
        errors.extend(
            validate_dependency_reports(
                policy,
                _mapping(_load_json(reports / "python-audit.json")),
                _mapping(_load_json(reports / "npm-audit.json")),
                [
                    _mapping(entry)
                    for entry in _sequence(_load_json(reports / "python-licenses.json"))
                ],
                _mapping(_load_json(reports / "npm-licenses.json")),
            )
        )
    if errors:
        print("Supply-chain policy violations:")
        for error in errors:
            print(f"- {error}")
        return 1
    print("Supply-chain policy verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
