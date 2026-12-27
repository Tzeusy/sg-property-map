from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tomllib
from datetime import date
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

import scripts.check_supply_chain_policy as supply_chain_policy  # noqa: E402
from scripts.check_supply_chain_policy import (  # noqa: E402
    validate_dependency_reports,
    validate_repository,
)

POLICY_PATHS = (
    ".github/dependabot.yml",
    ".github/workflows/ci.yml",
    "config/dependency_policy.json",
    "web/package.json",
    "pyproject.toml",
    "docker/postgres/Dockerfile",
    "scripts/run_local_quality_gates.py",
)

TYPING_COMPATIBILITY_CONSTRAINTS = {
    "ty": ("0.0.15", "ty>=0.0.1a6"),
    "pyshp": ("3.0.3", "pyshp>=2.3"),
    "sqlalchemy": ("2.0.46", "sqlalchemy>=2.0"),
}


def _copy_policy_fixture(tmp_path: Path) -> Path:
    for relative in POLICY_PATHS:
        source = REPO_ROOT / relative
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    return tmp_path


def _add_typing_constraint_fixture(root: Path) -> None:
    pyproject_path = root / "pyproject.toml"
    contents = pyproject_path.read_text(encoding="utf-8")
    for package, (version, unconstrained) in TYPING_COMPATIBILITY_CONSTRAINTS.items():
        contents = contents.replace(unconstrained, f"{package}=={version}")
    pyproject_path.write_text(contents, encoding="utf-8")

    policy_path = root / "config/dependency_policy.json"
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    policy["compatibility_constraints"] = [
        {
            "id": "python-typing-toolchain",
            "ecosystem": "uv",
            "constraints": [
                {
                    "package": package,
                    "version": version,
                    "unconstrained": unconstrained,
                }
                for package, (version, unconstrained) in TYPING_COMPATIBILITY_CONSTRAINTS.items()
            ],
            "introduced_on": "2026-07-18",
            "review_by": "2026-08-18",
            "reason": "Keep the alpha checker and dependency typing contracts compatible.",
            "removal_test": True,
            "probe_command": ["uv", "run", "ty", "check"],
        }
    ]
    policy_path.write_text(json.dumps(policy, indent=2) + "\n", encoding="utf-8")


def _add_web_hooks_constraint_fixture(root: Path) -> None:
    package_path = root / "web/package.json"
    package = json.loads(package_path.read_text(encoding="utf-8"))
    package["devDependencies"]["eslint-plugin-react-hooks"] = "7.0.1"
    package_path.write_text(json.dumps(package, indent=2) + "\n", encoding="utf-8")
    policy_path = root / "config/dependency_policy.json"
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    policy["compatibility_constraints"] = [
        constraint
        for constraint in policy.get("compatibility_constraints", [])
        if constraint.get("id") != "web-react-hooks-lint"
    ]
    policy["compatibility_constraints"].append(
        {
            "id": "web-react-hooks-lint",
            "ecosystem": "npm",
            "constraints": [
                {
                    "package": "eslint-plugin-react-hooks",
                    "version": "7.0.1",
                    "unconstrained": "^7.0.1",
                }
            ],
            "introduced_on": "2026-07-18",
            "review_by": "2027-03-31",
            "reason": "Keep the recommended lint preset compatible with the current UI.",
            "removal_test": True,
            "probe_command": ["npm", "run", "lint"],
        }
    )
    policy_path.write_text(json.dumps(policy, indent=2) + "\n", encoding="utf-8")


def test_repository_supply_chain_policy_is_complete() -> None:
    assert validate_repository(REPO_ROOT, today=date(2026, 7, 18)) == []


def test_web_license_inventory_reads_node_modules_and_excludes_fixtures(tmp_path: Path) -> None:
    web_dir = tmp_path / "web"
    (web_dir / "node_modules" / "alpha").mkdir(parents=True)
    (web_dir / "node_modules" / "alpha" / "package.json").write_text(
        json.dumps({"name": "alpha", "version": "1.0.0", "license": "MIT"}),
        encoding="utf-8",
    )
    (web_dir / "node_modules" / "@scope" / "beta").mkdir(parents=True)
    (web_dir / "node_modules" / "@scope" / "beta" / "package.json").write_text(
        json.dumps({"name": "@scope/beta", "version": "2.1.0", "license": "Apache-2.0"}),
        encoding="utf-8",
    )
    # Legitimate nested node_modules dependency must be included.
    (web_dir / "node_modules" / "alpha" / "node_modules" / "nested-dep").mkdir(parents=True)
    (
        web_dir / "node_modules" / "alpha" / "node_modules" / "nested-dep" / "package.json"
    ).write_text(
        json.dumps({"name": "nested-dep", "version": "0.5.0", "license": "ISC"}),
        encoding="utf-8",
    )
    # Fixture package.json under test/fixtures/node_modules and dist/ must be ignored.
    fixture_pkg = (
        web_dir / "node_modules" / "alpha" / "test" / "fixtures" / "node_modules" / "fake-fixture"
    )
    fixture_pkg.mkdir(parents=True)
    (fixture_pkg / "package.json").write_text(
        json.dumps({"name": "fake-fixture", "version": "9.9.9", "license": "AGPL-3.0"}),
        encoding="utf-8",
    )
    subpath_pkg = web_dir / "node_modules" / "alpha" / "dist"
    subpath_pkg.mkdir(parents=True)
    (subpath_pkg / "package.json").write_text(
        json.dumps({"name": "alpha-dist", "version": "1.0.0", "license": "UNLICENSED"}),
        encoding="utf-8",
    )

    inventory = supply_chain_policy._collect_web_license_inventory(web_dir)

    assert inventory == {
        "@scope/beta@2.1.0": {"licenses": "Apache-2.0"},
        "alpha@1.0.0": {"licenses": "MIT"},
        "nested-dep@0.5.0": {"licenses": "ISC"},
    }


def test_web_license_inventory_falls_back_to_package_lock_when_node_modules_absent(
    tmp_path: Path,
) -> None:
    web_dir = tmp_path / "web"
    web_dir.mkdir(parents=True)
    (web_dir / "package-lock.json").write_text(
        json.dumps(
            {
                "packages": {
                    "": {"name": "property-map", "version": "2.0.0"},
                    "node_modules/gamma": {"version": "3.0.0", "license": "MIT"},
                    "node_modules/@org/delta": {
                        "version": "1.2.0",
                        "license": "BSD-3-Clause",
                    },
                    "node_modules/gamma/node_modules/inner": {
                        "version": "0.1.0",
                        "license": "ISC",
                    },
                }
            }
        ),
        encoding="utf-8",
    )

    inventory = supply_chain_policy._collect_web_license_inventory(web_dir)

    assert inventory == {
        "@org/delta@1.2.0": {"licenses": "BSD-3-Clause"},
        "gamma@3.0.0": {"licenses": "MIT"},
        "inner@0.1.0": {"licenses": "ISC"},
    }


def test_web_license_inventory_handles_dict_list_string_and_missing_license_shapes(
    tmp_path: Path,
) -> None:
    web_dir = tmp_path / "web"
    packages = {
        "dict-lic": {"name": "dict-lic", "version": "1.0.0", "license": {"type": "BSD-2-Clause"}},
        "list-lic": {
            "name": "list-lic",
            "version": "1.0.0",
            "licenses": [{"type": "MIT"}, "Apache-2.0"],
        },
        "str-lics": {"name": "str-lics", "version": "1.0.0", "licenses": "MPL-2.0"},
        "missing-lic": {"name": "missing-lic", "version": "1.0.0"},
    }
    for folder, metadata in packages.items():
        pkg_dir = web_dir / "node_modules" / folder
        pkg_dir.mkdir(parents=True)
        (pkg_dir / "package.json").write_text(json.dumps(metadata), encoding="utf-8")

    inventory = supply_chain_policy._collect_web_license_inventory(web_dir)

    assert inventory == {
        "dict-lic@1.0.0": {"licenses": "BSD-2-Clause"},
        "list-lic@1.0.0": {"licenses": "MIT OR Apache-2.0"},
        "missing-lic@1.0.0": {"licenses": ""},
        "str-lics@1.0.0": {"licenses": "MPL-2.0"},
    }


def test_supply_chain_policy_is_owned_by_the_local_exact_head_runner(tmp_path: Path) -> None:
    root = _copy_policy_fixture(tmp_path)
    runner_path = root / "scripts/run_local_quality_gates.py"
    contents = runner_path.read_text(encoding="utf-8")
    contents = contents.replace(
        '"--generate-reports",',
        '"--removed-generate-reports",',
        1,
    )
    runner_path.write_text(contents, encoding="utf-8")

    assert any(
        "local quality gates" in error and "--generate-reports" in error
        for error in validate_repository(root, today=date(2026, 7, 18))
    )


def test_dependency_report_generation_accepts_advisory_exit_codes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reports = tmp_path / "reports"
    web_pkg = tmp_path / "web" / "node_modules" / "example-pkg"
    web_pkg.mkdir(parents=True)
    (web_pkg / "package.json").write_text(
        json.dumps({"name": "example-pkg", "version": "1.0.0", "license": "MIT"}),
        encoding="utf-8",
    )
    calls: list[tuple[str, ...]] = []

    def run_report_command(
        argv: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        calls.append(tuple(argv))
        output_file = kwargs.get("stdout")
        if output_file is not None:
            cast(Any, output_file).write("{}")
        if "--output-file" in argv:
            output_path = Path(argv[argv.index("--output-file") + 1])
            output_path.write_text("[]", encoding="utf-8")
        if "--output" in argv:
            output_path = Path(argv[argv.index("--output") + 1])
            output_path.write_text('{"dependencies": []}', encoding="utf-8")
        return subprocess.CompletedProcess(
            args=argv,
            returncode=1 if "pip-audit" in argv or "audit" in argv else 0,
            stdout="",
            stderr="",
        )

    monkeypatch.setattr(supply_chain_policy.subprocess, "run", run_report_command)
    generate_reports = getattr(supply_chain_policy, "generate_dependency_reports", None)

    assert generate_reports is not None
    assert generate_reports(tmp_path, reports) == []
    assert reports.is_dir()
    assert json.loads((reports / "npm-licenses.json").read_text(encoding="utf-8")) == {
        "example-pkg@1.0.0": {"licenses": "MIT"}
    }
    assert any("pip-audit" in argv for argv in calls)
    assert any("audit" in argv for argv in calls)


def test_typing_compatibility_tuple_is_pinned_and_reviewable() -> None:
    policy = json.loads((REPO_ROOT / "config/dependency_policy.json").read_text())
    constraint_sets = {
        constraint["id"]: constraint
        for constraint in policy.get("compatibility_constraints", [])
    }
    constraint = constraint_sets["python-typing-toolchain"]
    assert constraint["removal_test"] is True
    assert constraint["probe_command"] == ["uv", "run", "ty", "check"]

    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text())
    declared = set(pyproject["project"]["dependencies"])
    declared.update(
        item for item in pyproject["dependency-groups"]["dev"] if isinstance(item, str)
    )
    for package, (version, _unconstrained) in TYPING_COMPATIBILITY_CONSTRAINTS.items():
        assert f"{package}=={version}" in declared


def test_expired_python_compatibility_constraint_is_rejected(tmp_path: Path) -> None:
    root = _copy_policy_fixture(tmp_path)
    _add_typing_constraint_fixture(root)
    policy_path = root / "config/dependency_policy.json"
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    policy["compatibility_constraints"][0]["review_by"] = "2026-07-17"
    policy_path.write_text(json.dumps(policy, indent=2) + "\n", encoding="utf-8")

    errors = validate_repository(root, today=date(2026, 7, 18))

    assert any("python-typing-toolchain" in error and "review expired" in error for error in errors)


def test_python_compatibility_constraint_must_match_pyproject(tmp_path: Path) -> None:
    root = _copy_policy_fixture(tmp_path)
    _add_typing_constraint_fixture(root)
    pyproject_path = root / "pyproject.toml"
    contents = pyproject_path.read_text(encoding="utf-8")
    contents = contents.replace("ty==0.0.15", "ty==0.0.16")
    pyproject_path.write_text(contents, encoding="utf-8")

    errors = validate_repository(root, today=date(2026, 7, 18))

    assert any("ty" in error and "does not match pyproject.toml" in error for error in errors)


def test_npm_compatibility_constraint_must_match_package_json(tmp_path: Path) -> None:
    root = _copy_policy_fixture(tmp_path)
    _add_web_hooks_constraint_fixture(root)
    package_path = root / "web/package.json"
    package = json.loads(package_path.read_text(encoding="utf-8"))
    package["devDependencies"]["eslint-plugin-react-hooks"] = "7.1.1"
    package_path.write_text(json.dumps(package, indent=2) + "\n", encoding="utf-8")

    errors = validate_repository(root, today=date(2026, 7, 18))

    assert any(
        "eslint-plugin-react-hooks" in error and "does not match web/package.json" in error
        for error in errors
    )


def test_typing_compatibility_tuple_is_tested_for_removal() -> None:
    probe = getattr(supply_chain_policy, "test_compatibility_constraint_removal", None)
    assert probe is not None
    assert probe(REPO_ROOT) == []


def _write_override_removal_fixture(root: Path) -> None:
    web = root / "web"
    web.mkdir(parents=True)
    (web / "package.json").write_text(
        json.dumps({"overrides": {"example-transitive": "1.2.3"}}),
        encoding="utf-8",
    )
    (web / "package-lock.json").write_text(
        json.dumps({"packages": {}}), encoding="utf-8"
    )
    config = root / "config"
    config.mkdir()
    (config / "dependency_policy.json").write_text(
        json.dumps(
            {
                "overrides": [
                    {
                        "package": "example-transitive",
                        "version": "1.2.3",
                        "removal_test": True,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (
            OSError("sensitive executable detail"),
            "Override example-transitive removal test could not execute npm",
        ),
        (
            subprocess.TimeoutExpired(cmd=["npm", "sensitive-argument"], timeout=180),
            "Override example-transitive removal test timed out",
        ),
    ],
)
def test_override_removal_returns_subprocess_failures_as_policy_violations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: BaseException,
    expected: str,
) -> None:
    _write_override_removal_fixture(tmp_path)

    def fail_subprocess(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        raise failure

    monkeypatch.setattr(supply_chain_policy.subprocess, "run", fail_subprocess)

    assert supply_chain_policy.test_override_removal(tmp_path) == [expected]


def _write_compatibility_removal_fixture(root: Path) -> None:
    (root / "src").mkdir()
    (root / "scripts").mkdir()
    (root / "pyproject.toml").write_text(
        '[project]\nname = "probe-fixture"\nversion = "0.0.0"\n'
        'dependencies = ["ty==0.0.15"]\n',
        encoding="utf-8",
    )
    (root / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    config = root / "config"
    config.mkdir()
    (config / "dependency_policy.json").write_text(
        json.dumps(
            {
                "compatibility_constraints": [
                    {
                        "id": "python-typing-toolchain",
                        "ecosystem": "uv",
                        "constraints": [
                            {
                                "package": "ty",
                                "version": "0.0.15",
                                "unconstrained": "ty>=0.0.1a6",
                            }
                        ],
                        "removal_test": True,
                        "probe_command": ["uv", "run", "ty", "check"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    ("failing_call", "phase"),
    [(1, "resolution"), (2, "install"), (3, "validation")],
)
def test_compatibility_removal_returns_os_errors_as_constraint_violations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failing_call: int,
    phase: str,
) -> None:
    _write_compatibility_removal_fixture(tmp_path)
    calls = 0

    def run_with_injected_failure(
        *_args: object, **_kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        nonlocal calls
        calls += 1
        if calls == failing_call:
            raise OSError("sensitive executable detail")
        return subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")

    monkeypatch.setattr(supply_chain_policy.subprocess, "run", run_with_injected_failure)

    assert supply_chain_policy.test_compatibility_constraint_removal(tmp_path) == [
        "Compatibility constraint python-typing-toolchain removal probe could not execute "
        f"the {phase} command"
    ]


def test_unpinned_github_action_is_rejected(tmp_path: Path) -> None:
    root = _copy_policy_fixture(tmp_path)
    workflow = root / ".github/workflows/ci.yml"
    contents = workflow.read_text(encoding="utf-8")
    contents = contents.replace(
        "actions/checkout@34e114876b0b11c390a56381ad16ebd13914f8d5",
        "actions/checkout@v4",
        1,
    )
    workflow.write_text(contents, encoding="utf-8")

    assert any("immutable commit SHA" in error for error in validate_repository(root))


def test_unpinned_github_action_in_yaml_workflow_is_rejected(tmp_path: Path) -> None:
    root = _copy_policy_fixture(tmp_path)
    workflow = root / ".github/workflows/alternate.yaml"
    workflow.write_text(
        "name: Alternate\non: workflow_dispatch\njobs:\n"
        "  check:\n    runs-on: ubuntu-latest\n    steps:\n"
        "      - uses: actions/checkout@v4\n",
        encoding="utf-8",
    )

    assert any("alternate.yaml" in error for error in validate_repository(root))


def test_unpinned_base_image_is_rejected(tmp_path: Path) -> None:
    root = _copy_policy_fixture(tmp_path)
    dockerfile = root / "docker/postgres/Dockerfile"
    lines = dockerfile.read_text(encoding="utf-8").splitlines()
    unpinned = [
        line.split("@sha256:")[0]
        if line.strip().startswith("FROM ") and "@sha256:" in line
        else line
        for line in lines
    ]
    dockerfile.write_text("\n".join(unpinned) + "\n", encoding="utf-8")

    assert any("digest-pinned" in error for error in validate_repository(root))


def test_each_dependency_ecosystem_is_grouped(tmp_path: Path) -> None:
    root = _copy_policy_fixture(tmp_path)
    dependabot_path = root / ".github/dependabot.yml"
    dependabot = yaml.safe_load(dependabot_path.read_text(encoding="utf-8"))
    dependabot["updates"] = [
        update for update in dependabot["updates"] if update["package-ecosystem"] != "uv"
    ]
    dependabot_path.write_text(yaml.safe_dump(dependabot, sort_keys=False), encoding="utf-8")

    assert any("uv" in error and "Dependabot" in error for error in validate_repository(root))


def test_python_updates_must_target_the_repository_root(tmp_path: Path) -> None:
    root = _copy_policy_fixture(tmp_path)
    dependabot_path = root / ".github/dependabot.yml"
    dependabot = yaml.safe_load(dependabot_path.read_text(encoding="utf-8"))
    uv_update = next(
        update for update in dependabot["updates"] if update["package-ecosystem"] == "uv"
    )
    uv_update["directory"] = "/src"
    dependabot_path.write_text(yaml.safe_dump(dependabot, sort_keys=False), encoding="utf-8")

    assert any("canonical repository root" in error for error in validate_repository(root))


def test_browser_compatibility_refresh_group_is_required(tmp_path: Path) -> None:
    root = _copy_policy_fixture(tmp_path)
    dependabot_path = root / ".github/dependabot.yml"
    dependabot = yaml.safe_load(dependabot_path.read_text(encoding="utf-8"))
    npm_update = next(
        update for update in dependabot["updates"] if update["package-ecosystem"] == "npm"
    )
    del npm_update["groups"]["browser-compatibility-data"]
    dependabot_path.write_text(yaml.safe_dump(dependabot, sort_keys=False), encoding="utf-8")

    assert any("browser compatibility" in error for error in validate_repository(root))


def test_undocumented_override_is_rejected(tmp_path: Path) -> None:
    root = _copy_policy_fixture(tmp_path)
    package_path = root / "web/package.json"
    package = json.loads(package_path.read_text(encoding="utf-8"))
    package["overrides"] = {"example-transitive": "1.2.3"}
    package_path.write_text(json.dumps(package, indent=2) + "\n", encoding="utf-8")

    errors = validate_repository(root, today=date(2026, 7, 18))

    assert any("example-transitive" in error and "metadata" in error for error in errors)


def test_expired_override_review_is_rejected(tmp_path: Path) -> None:
    root = _copy_policy_fixture(tmp_path)
    package_path = root / "web/package.json"
    package = json.loads(package_path.read_text(encoding="utf-8"))
    package["overrides"] = {"example-transitive": "1.2.3"}
    package_path.write_text(json.dumps(package, indent=2) + "\n", encoding="utf-8")
    policy_path = root / "config/dependency_policy.json"
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    policy["overrides"] = [
        {
            "ecosystem": "npm",
            "package": "example-transitive",
            "version": "1.2.3",
            "introduced_on": "2026-06-01",
            "review_by": "2026-07-01",
            "reason": "Temporary upstream incompatibility with the patched release.",
            "removal_test": True,
        }
    ]
    policy_path.write_text(json.dumps(policy, indent=2) + "\n", encoding="utf-8")

    errors = validate_repository(root, today=date(2026, 7, 18))

    assert any("example-transitive" in error and "review expired" in error for error in errors)


def test_dependency_report_policy_blocks_python_findings_and_npm_highs(
    tmp_path: Path,
) -> None:
    policy = {
        "vulnerability_policy": {"python": "any-known", "npm_fail_at": "high"},
        "license_policy": {
            "deny_contains": ["AGPL", "SSPL", "BUSL", "Commons Clause", "PolyForm"],
            "unknown_values": ["", "UNKNOWN", "UNLICENSED"],
        },
    }
    python_audit = {
        "dependencies": [
            {
                "name": "unsafe-python",
                "version": "1.0",
                "vulns": [{"id": "PYSEC-test", "fix_versions": ["1.1"]}],
            }
        ]
    }
    npm_audit = {
        "metadata": {
            "vulnerabilities": {
                "info": 0,
                "low": 0,
                "moderate": 0,
                "high": 1,
                "critical": 0,
                "total": 1,
            }
        }
    }
    python_licenses = [{"Name": "safe", "Version": "1", "License": "MIT"}]
    npm_licenses = {"safe@1": {"licenses": "MIT"}}

    errors = validate_dependency_reports(
        policy,
        python_audit,
        npm_audit,
        python_licenses,
        npm_licenses,
    )

    assert any("unsafe-python" in error for error in errors)
    assert any("high" in error for error in errors)


def test_dependency_report_policy_reports_but_allows_lower_npm_severities() -> None:
    policy = {
        "vulnerability_policy": {"python": "any-known", "npm_fail_at": "high"},
        "license_policy": {
            "deny_contains": ["AGPL", "SSPL", "BUSL", "Commons Clause", "PolyForm"],
            "unknown_values": ["", "UNKNOWN", "UNLICENSED"],
        },
    }
    npm_audit = {
        "metadata": {
            "vulnerabilities": {
                "info": 0,
                "low": 2,
                "moderate": 1,
                "high": 0,
                "critical": 0,
                "total": 3,
            }
        }
    }

    assert (
        validate_dependency_reports(
            policy,
            {"dependencies": [{"name": "safe", "version": "1", "vulns": []}]},
            npm_audit,
            [{"Name": "safe", "Version": "1", "License": "BSD-3-Clause"}],
            {"safe@1": {"licenses": "MIT"}},
        )
        == []
    )


def test_dependency_report_policy_rejects_unknown_and_denied_licenses() -> None:
    policy = {
        "vulnerability_policy": {"python": "any-known", "npm_fail_at": "high"},
        "license_policy": {
            "deny_contains": ["AGPL", "SSPL", "BUSL", "Commons Clause", "PolyForm"],
            "unknown_values": ["", "UNKNOWN", "UNLICENSED"],
        },
    }
    empty_audit = {
        "metadata": {
            "vulnerabilities": {
                "info": 0,
                "low": 0,
                "moderate": 0,
                "high": 0,
                "critical": 0,
                "total": 0,
            }
        }
    }

    errors = validate_dependency_reports(
        policy,
        {"dependencies": []},
        empty_audit,
        [{"Name": "mystery", "Version": "1", "License": "UNKNOWN"}],
        {"network-copyleft@1": {"licenses": "AGPL-3.0-only"}},
    )

    assert any("mystery" in error and "unknown" in error for error in errors)
    assert any("network-copyleft" in error and "denied" in error for error in errors)


def test_dependency_report_policy_rejects_missing_report_structures() -> None:
    policy = {
        "vulnerability_policy": {"python": "any-known", "npm_fail_at": "high"},
        "license_policy": {
            "deny_contains": ["AGPL", "SSPL", "BUSL", "Commons Clause", "PolyForm"],
            "unknown_values": ["", "UNKNOWN", "UNLICENSED"],
        },
    }

    errors = validate_dependency_reports(policy, {}, {}, [], {})

    assert any("Python audit report" in error for error in errors)
    assert any("npm audit report" in error for error in errors)
    assert any("Python license report" in error for error in errors)
    assert any("npm license report" in error for error in errors)
