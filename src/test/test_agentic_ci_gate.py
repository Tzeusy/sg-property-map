"""Deterministic tests for the hermetic committed-tree gate, guards, and reuse caches.

Spec: REQ-agentic-ci-001, REQ-agentic-ci-002, REQ-agentic-ci-003, REQ-agentic-ci-006
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOLS_SRC = REPO_ROOT / "tools"
VENV_DIR = Path(sys.prefix).resolve()

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import ci_lib  # noqa: E402


def _git_env() -> dict[str, str]:
    env = ci_lib.clean_git_env()
    env.update(
        {
            "GIT_AUTHOR_NAME": "Test Author",
            "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Test Author",
            "GIT_COMMITTER_EMAIL": "test@example.invalid",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_SYSTEM": "/dev/null",
        }
    )
    return env


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        env=_git_env(),
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _write_files(root: Path, files: dict[str, str]) -> None:
    for rel, content in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


MINIMAL_HOST_TOOLS = json.dumps(
    {
        "schema_version": 1,
        "tools": [
            {
                "name": "python3",
                "version_args": ["--version"],
                "required": True,
                "min_version": "3.12.0",
                "expected_prefix": "Python ",
            },
            {
                "name": "git",
                "version_args": ["--version"],
                "required": True,
                "min_version": "2.40.0",
                "expected_prefix": "git version ",
            },
            {
                "name": "bwrap",
                "version_args": ["--version"],
                "required": True,
                "min_version": "0.8.0",
                "expected_prefix": "bubblewrap ",
            },
        ],
    },
    indent=2,
)


def _install_tools(repo: Path, *, full_manifest: bool = False) -> None:
    dest = repo / "tools"
    dest.mkdir(parents=True, exist_ok=True)
    for name in (
        "__init__.py",
        "host-tools.json",
        "ci_lib.py",
        "gate_cli.py",
        "gate",
        "land_cli.py",
        "land",
        "watch_main_cli.py",
        "watch-main",
    ):
        shutil.copy2(TOOLS_SRC / name, dest / name)
    if not full_manifest:
        (dest / "host-tools.json").write_text(MINIMAL_HOST_TOOLS + "\n", encoding="utf-8")


def _init_synth_repo(
    tmp_path: Path,
    files: dict[str, str] | None = None,
    *,
    full_manifest: bool = False,
) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    _install_tools(repo, full_manifest=full_manifest)
    default_files = {
        "tests/test_ok.py": "def test_passes():\n    assert 1 + 1 == 2\n",
    }
    if files:
        default_files.update(files)
    _write_files(repo, default_files)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "initial commit\n\nReview: none — test fixture")
    return repo


def _run_gate(
    repo: Path,
    *extra_args: str,
    env_overrides: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    if env_overrides:
        env.update(env_overrides)
    cmd = [
        str(repo / "tools" / "gate"),
        "--repo",
        str(repo),
        "--venv",
        str(VENV_DIR),
        *extra_args,
    ]
    return subprocess.run(
        cmd,
        cwd=str(repo),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


# --- REQ-agentic-ci-001: Hermetic committed-tree gate ---


def test_req_agentic_ci_001_refuses_dirty_and_untracked_even_when_git_hides_untracked(
    tmp_path: Path,
) -> None:
    repo = _init_synth_repo(tmp_path)

    # Dirty tracked modification refused.
    (repo / "tests" / "test_ok.py").write_text(
        "def test_passes():\n    assert 2 + 2 == 4\n", encoding="utf-8"
    )
    dirty_proc = _run_gate(repo)
    assert dirty_proc.returncode == ci_lib.EXIT_FAIL
    assert "dirty or untracked" in dirty_proc.stderr
    ci_lib.parse_and_verify_gate_summary(dirty_proc.stdout, dirty_proc.returncode)

    _git(repo, "checkout", "--", "tests/test_ok.py")

    # Configure git to hide untracked files; gate must STILL refuse untracked files.
    _git(repo, "config", "status.showUntrackedFiles", "no")
    (repo / "sneaky_untracked.txt").write_text("untracked\n", encoding="utf-8")
    untracked_proc = _run_gate(repo)
    assert untracked_proc.returncode == ci_lib.EXIT_FAIL
    assert "sneaky_untracked.txt" in untracked_proc.stderr


def test_req_agentic_ci_001_refuses_submodule_in_committed_tree(tmp_path: Path) -> None:
    sub = tmp_path / "submod"
    sub.mkdir()
    _git(sub, "init", "-q", "-b", "main")
    (sub / "a.txt").write_text("sub\n", encoding="utf-8")
    _git(sub, "add", "a.txt")
    _git(sub, "commit", "-qm", "sub commit")
    sub_sha = _git(sub, "rev-parse", "HEAD")

    repo = _init_synth_repo(tmp_path)
    (repo / "vendor" / "sub").mkdir(parents=True, exist_ok=True)
    _git(repo, "update-index", "--add", "--cacheinfo", f"160000,{sub_sha},vendor/sub")
    _git(repo, "commit", "-qm", "add gitlink\n\nReview: 1 round — fixture")

    proc = _run_gate(repo)
    assert proc.returncode == ci_lib.EXIT_FAIL
    assert "submodule" in proc.stderr.lower()
    assert "vendor/sub" in proc.stderr


def test_req_agentic_ci_001_clean_sanitized_env_and_ephemeral_home(tmp_path: Path) -> None:
    probe_test = (
        "import os, pathlib\n"
        "def test_env_is_sanitized():\n"
        "    assert os.environ.get('CDPATH') is None\n"
        "    assert os.environ.get('GIT_DIR') is None\n"
        "    assert os.environ.get('PERSONAL_SECRET_LEAK') is None\n"
        "    assert os.environ.get('GIT_NO_REPLACE_OBJECTS') == '1'\n"
        "    home = pathlib.Path(os.environ['HOME'])\n"
        "    assert not (home / '.gitconfig').exists()\n"
        "    path_entries = [p for p in os.environ['PATH'].split(os.pathsep) if p]\n"
        "    assert len(path_entries) == 1\n"
        "    curated_tools = sorted(p.name for p in pathlib.Path(path_entries[0]).iterdir())\n"
        "    assert 'python3' in curated_tools and 'git' in curated_tools\n"
        "    assert 'curl' not in curated_tools\n"
    )
    repo = _init_synth_repo(tmp_path, {"tests/test_ok.py": probe_test}, full_manifest=True)

    proc = _run_gate(
        repo,
        env_overrides={
            "CDPATH": "/tmp",
            "PERSONAL_SECRET_LEAK": "should-not-appear",
            "GIT_DIR": str(tmp_path / "wrong.git"),
            "GIT_WORK_TREE": str(tmp_path),
        },
    )
    assert proc.returncode == ci_lib.EXIT_PASS, f"stdout={proc.stdout}\nstderr={proc.stderr}"
    summary = ci_lib.parse_and_verify_gate_summary(proc.stdout, proc.returncode)
    assert summary["status"] == "PASS"
    assert int(summary["tests"]) == 1


def test_req_agentic_ci_001_missing_host_tool_exits_2_without_sticky_fail(
    tmp_path: Path,
) -> None:
    repo = _init_synth_repo(tmp_path)
    manifest_path = repo / "tools" / "host-tools.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["tools"].append(
        {
            "name": "nonexistent_required_host_binary_xyz",
            "version_args": ["--version"],
            "required": True,
            "min_version": "1.0.0",
            "expected_prefix": "",
        }
    )
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    _git(repo, "add", "tools/host-tools.json")
    _git(repo, "commit", "-qm", "require missing binary\n\nReview: 1 round — fixture")

    proc = _run_gate(repo)
    assert proc.returncode == ci_lib.EXIT_PREREQ
    assert "nonexistent_required_host_binary_xyz" in proc.stderr
    summary = ci_lib.parse_and_verify_gate_summary(proc.stdout, proc.returncode)
    assert summary["status"] == "PREREQ"
    # Verify NO sticky .fail marker was recorded for a host prereq failure.
    reuse_dir = ci_lib.git_common_dir(repo) / "agentic-ci-cache" / "test-reuse"
    assert not list(reuse_dir.glob("*.fail")) if reuse_dir.exists() else True


# --- REQ-agentic-ci-002: Anti-false-green suite integrity & summary cross-check ---


def test_req_agentic_ci_002_hidden_tests_and_unrecognized_files_fail_gate(
    tmp_path: Path,
) -> None:
    # 1. Python skip / xfail / flaky markers caught in synthetic repo.
    bad_py = (
        "import pytest\n"
        f"@{'pytest.mark.' + 'skip'}(reason='hide')\n"
        "def test_hidden():\n"
        "    assert True\n"
    )
    repo = _init_synth_repo(tmp_path / "py_skip", {"tests/test_ok.py": bad_py})
    proc = _run_gate(repo)
    assert proc.returncode == ci_lib.EXIT_FAIL
    assert "hidden/skipped test directive" in proc.stderr

    # 2. Unrecognized / disabled file in test directory caught.
    repo2 = _init_synth_repo(
        tmp_path / "unrec",
        {"tests/test_disabled.py.off": "def test_x(): pass\n"},
    )
    proc2 = _run_gate(repo2)
    assert proc2.returncode == ci_lib.EXIT_FAIL
    assert "unrecognized or disabled file" in proc2.stderr

    # 3. Direct scan checks web/test and web/journeys for skip/only/retry/unrecognized/symlink.
    tree = tmp_path / "web_tree"
    _write_files(
        tree,
        {
            "web/test/a.test.ts": (
                f"it{'.skip'}('x', () => {{}})\n"
                f"describe{'.only'}('y', () => {{}})\n"
            ),
            "web/test/helpers.ts": "export const ok = 1;\n",
            "web/test/disabled.ts.bak": "export const bad = 1;\n",
            "web/journeys/j.mjs": "export default [{ retry: 2 }]\n",
            "web/journeys/readme.txt": "not a journey\n",
            "src/test/test_home_products.py": f"@{'pytest.mark.' + 'xfail'}\ndef test_a(): pass\n",
            "src/test/test_map_assets.py": f"@{'unittest.' + 'skip'}('no')\ndef test_b(): pass\n",
        },
    )
    os.symlink("helpers.ts", tree / "web/test/link.test.ts")
    problems = ci_lib.scan_hidden_tests(tree, is_full_repo=True)
    joined = "\n".join(problems)
    assert "web/test/a.test.ts:1" in joined
    assert "web/test/a.test.ts:2" in joined
    assert "web/test/disabled.ts.bak" in joined
    assert "web/test/link.test.ts" in joined
    assert "web/journeys/j.mjs:1" in joined
    assert "web/journeys/readme.txt" in joined
    assert "src/test/test_home_products.py:1" in joined
    assert "src/test/test_map_assets.py:1" in joined


def test_req_agentic_ci_002_summary_and_runner_reconciliation_reject_false_greens(
    tmp_path: Path,
) -> None:
    valid = ci_lib.format_gate_summary(
        status="PASS",
        commit="abc",
        tree="def",
        checks=2,
        tests=3,
        failed=0,
        cached=0,
        duration_s=0.1,
    )
    assert ci_lib.parse_and_verify_gate_summary(
        valid, 0, expected_commit="abc", expected_tree="def"
    )

    # Missing summary
    with pytest.raises(ci_lib.GateFailureError, match="missing GATE_SUMMARY"):
        ci_lib.parse_and_verify_gate_summary("no summary here", 0)

    # Duplicate summary
    with pytest.raises(ci_lib.GateFailureError, match="duplicate GATE_SUMMARY"):
        ci_lib.parse_and_verify_gate_summary(f"{valid}\n{valid}\n", 0)

    # Disagreement between exit status and summary
    with pytest.raises(ci_lib.GateFailureError, match="disagrees"):
        ci_lib.parse_and_verify_gate_summary(valid, 1)

    # Zero-case PASS summary rejected
    zero_tests = ci_lib.format_gate_summary(
        status="PASS", commit="a", tree="b", checks=1, tests=0, failed=0, cached=0, duration_s=0.1
    )
    with pytest.raises(ci_lib.GateFailureError, match="tests>=1"):
        ci_lib.parse_and_verify_gate_summary(zero_tests, 0)

    # Pytest JUnit: zero cases, skipped, and truncated XML rejected
    zero_xml = tmp_path / "zero.xml"
    zero_xml.write_text(
        '<testsuite tests="0" failures="0" errors="0" skipped="0"/>', encoding="utf-8"
    )
    with pytest.raises(ci_lib.GateFailureError, match="zero test cases"):
        ci_lib.judge_pytest_junit(zero_xml, "tests/test_empty.py", 0)

    skip_xml = tmp_path / "skip.xml"
    skip_xml.write_text(
        '<testsuite tests="1" failures="0" errors="0" skipped="1">'
        '<testcase classname="a" name="t"><skipped/></testcase></testsuite>',
        encoding="utf-8",
    )
    with pytest.raises(ci_lib.GateFailureError, match="skipped"):
        ci_lib.judge_pytest_junit(skip_xml, "tests/test_skip.py", 0)

    with pytest.raises(ci_lib.GateFailureError, match="missing JUnit"):
        ci_lib.judge_pytest_junit(tmp_path / "missing.xml", "tests/test_missing.py", 0)

    # Vitest JSON: missing expected file and zero-case file rejected
    vitest_json = tmp_path / "vitest.json"
    vitest_json.write_text(
        json.dumps(
            {
                "success": True,
                "numTotalTests": 1,
                "numPassedTests": 1,
                "testResults": [
                    {
                        "name": "/tree/web/test/a.test.ts",
                        "assertionResults": [{"status": "passed", "fullName": "ok"}],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ci_lib.GateFailureError, match="did not run"):
        ci_lib.judge_vitest_json(vitest_json, ["web/test/a.test.ts", "web/test/b.test.ts"], 0)

    # Journeys JSON: incomplete or zero expected rejected
    journeys_json = tmp_path / "results.json"
    journeys_json.write_text(
        json.dumps({"complete": False, "expected": 2, "failed": 0, "results": [{"ok": True}]}),
        encoding="utf-8",
    )
    with pytest.raises(ci_lib.GateFailureError, match="did not finish"):
        ci_lib.judge_journeys_json(journeys_json, 0)


def test_req_agentic_ci_002_zero_file_zero_case_and_timeout_controls(tmp_path: Path) -> None:
    # Zero test cases in test file -> gate fails.
    repo_zero = _init_synth_repo(
        tmp_path / "zero_case", {"tests/test_ok.py": "HELPER = 123\n"}
    )
    proc_zero = _run_gate(repo_zero)
    assert proc_zero.returncode == ci_lib.EXIT_FAIL

    # Raising --per-file-timeout above default 150s or --timeout-scale > 1.0 refused.
    repo_ok = _init_synth_repo(tmp_path / "timeouts")
    assert _run_gate(repo_ok, "--per-file-timeout", "151").returncode == ci_lib.EXIT_FAIL
    assert _run_gate(repo_ok, "--timeout-scale", "1.5").returncode == ci_lib.EXIT_FAIL

    # Lowering --per-file-timeout terminates a hanging test deterministically.
    hang_code = "import threading\ndef test_hangs_forever():\n    threading.Event().wait()\n"
    repo_hang = _init_synth_repo(tmp_path / "hang", {"tests/test_ok.py": hang_code})
    proc_hang = _run_gate(repo_hang, "--per-file-timeout", "0.5")
    assert proc_hang.returncode == ci_lib.EXIT_FAIL
    assert "timed out" in proc_hang.stderr


# --- REQ-agentic-ci-003: Three-layer clone-local reuse ---


def test_req_agentic_ci_003_layer1_gate_pass_and_layer3_physical_isolation_and_flaky(
    tmp_path: Path,
) -> None:
    # 1. Narrowed test attempting an undeclared file read fails with ENOENT.
    undeclared_test = (
        "# test-reuse: inputs data/allowed.txt\n"
        "from pathlib import Path\n"
        "def test_reads_undeclared():\n"
        "    assert Path('data/allowed.txt').read_text().strip() == 'ok'\n"
        "    Path('data/secret_undeclared.txt').read_text()\n"
    )
    repo_iso = _init_synth_repo(
        tmp_path / "iso",
        {
            "data/allowed.txt": "ok\n",
            "data/secret_undeclared.txt": "hidden\n",
            "tests/test_ok.py": undeclared_test,
        },
    )
    proc_iso = _run_gate(repo_iso)
    assert proc_iso.returncode == ci_lib.EXIT_FAIL
    assert "FileNotFoundError" in proc_iso.stderr or "No such file" in proc_iso.stderr

    # 2. Narrowed test reading only declared input passes, hits Layer 1 on second run,
    #    and triggers FLAKY + Layer 1 invalidation when sticky .fail exists (even under --no-reuse).
    declared_test = (
        "# test-reuse: inputs data/allowed.txt\n"
        "from pathlib import Path\n"
        "def test_reads_declared():\n"
        "    assert Path('data/allowed.txt').read_text().strip() == 'ok'\n"
    )
    repo = _init_synth_repo(
        tmp_path / "reuse",
        {
            "data/allowed.txt": "ok\n",
            "data/other.txt": "unrelated\n",
            "tests/test_ok.py": declared_test,
        },
    )
    first = _run_gate(repo)
    assert first.returncode == ci_lib.EXIT_PASS, first.stderr
    s1 = ci_lib.parse_and_verify_gate_summary(first.stdout, first.returncode)
    assert int(s1["cached"]) == 0

    second = _run_gate(repo)
    assert second.returncode == ci_lib.EXIT_PASS, second.stderr
    s2 = ci_lib.parse_and_verify_gate_summary(second.stdout, second.returncode)
    assert int(s2["cached"]) == 1
    assert "cached gate-pass hit" in second.stdout

    # Locate the recorded Layer 3 key, record a sticky .fail, and verify FLAKY detection.
    common = ci_lib.git_common_dir(repo)
    store = ci_lib.CacheStore(common)
    pass_files = list(store.test_reuse_dir.glob("*.pass"))
    assert len(pass_files) == 1
    key = pass_files[0].stem
    tree_sha = _git(repo, "rev-parse", "HEAD^{tree}")

    store.record_test_failure(
        key,
        unit_id="pytest:tests/test_ok.py",
        summary="simulated prior failure",
        tree_sha=tree_sha,
        is_host_prereq=False,
    )
    # Layer 1 gate-pass was invalidated by the failure.
    assert not list(store.gate_pass_dir.glob(f"{tree_sha}-*.json"))

    # Even if a stale Layer 1 marker were re-created, --no-reuse runs fresh and detects FLAKY.
    store.write_gate_pass(
        tree_sha,
        "stale-digest",
        {"commit": _git(repo, "rev-parse", "HEAD"), "tests": 1, "checks": 1, "failed": 0},
    )
    cold = _run_gate(repo, "--no-reuse")
    assert cold.returncode == ci_lib.EXIT_FAIL
    assert "FLAKY" in cold.stderr or "FLAKY" in cold.stdout
    assert not list(store.gate_pass_dir.glob(f"{tree_sha}-*.json"))

    # Host-prereq classification never writes a sticky .fail.
    prereq_key = "b" * 64
    store.record_test_failure(
        prereq_key,
        unit_id="pytest:tests/prereq.py",
        summary="missing cache",
        tree_sha=tree_sha,
        is_host_prereq=True,
    )
    assert not (store.test_reuse_dir / f"{prereq_key}.fail").exists()
    # Passing after host repair succeeds without FLAKY.
    store.record_test_pass_or_flaky(
        prereq_key,
        unit_id="pytest:tests/prereq.py",
        evidence={
            "test_files": ["tests/prereq.py"],
            "tests_run": 1,
            "passed": 1,
            "failed": 0,
            "skipped": 0,
        },
        tree_sha=tree_sha,
    )
    assert (store.test_reuse_dir / f"{prereq_key}.pass").is_file()


def test_req_agentic_ci_003_layer2_dep_cache_lock_contention_allowlist_lru_and_self_heal(
    tmp_path: Path,
) -> None:
    store = ci_lib.CacheStore(tmp_path / "common.git")
    src_deps = tmp_path / "src_deps"
    _write_files(
        src_deps,
        {
            "pkg_a/index.js": "export const a = 1;\n",
            ".package-lock.json": '{"lockfileVersion": 3}\n',
            "workspace_artifact/build.js": "must not leak\n",
        },
    )

    # Publish with allowlist excluding workspace_artifact.
    published = store.publish_dep_cache(
        "k1" + "0" * 62,
        src_deps,
        {"pkg_a", ".package-lock.json"},
        checksum_files=(".package-lock.json",),
        max_entries=2,
    )
    assert published is True

    with store.acquire_dep_cache_read("k1" + "0" * 62) as hit:
        assert hit is not None
        assert (hit / "pkg_a" / "index.js").is_file()
        assert not (hit / "workspace_artifact").exists()

    # Non-blocking read falls back immediately (returns None) when exclusive lock is held.
    lock_file = store.locks_dir / f"dep-{'k1' + '0' * 14}.lock"
    with (
        ci_lib.NonInheritableFileLock(lock_file, shared=False),
        store.acquire_dep_cache_read("k1" + "0" * 62) as contended,
    ):
        assert contended is None

    # Corrupt checksum self-heals by deleting the corrupt entry and returning None.
    corrupt_target = store.dep_cache_dir / ("k1" + "0" * 62) / "data" / ".package-lock.json"
    corrupt_target.write_text("CORRUPTED", encoding="utf-8")
    with store.acquire_dep_cache_read("k1" + "0" * 62) as healed:
        assert healed is None
    assert not (store.dep_cache_dir / ("k1" + "0" * 62)).exists()

    # Bounded LRU eviction keeps at most max_entries.
    for idx in range(1, 4):
        key = f"k{idx}" + "1" * 62
        assert store.publish_dep_cache(
            key,
            src_deps,
            {"pkg_a", ".package-lock.json"},
            checksum_files=(".package-lock.json",),
            max_entries=2,
        )
    remaining = [p.name for p in store.dep_cache_dir.iterdir() if p.is_dir()]
    assert len(remaining) == 2


def test_req_agentic_ci_001_sandbox_isolation_zero_home_sanitized_venv_and_bypass_resistance(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify Findings #2, #3, #4: no /home, no editable .pth leak, no bypass, no export-ignore."""
    # 1. clean_git_env strips AGENTIC_CI_SANDBOX_ACTIVE; ambient env cannot bypass kernel checks.
    monkeypatch.setenv("AGENTIC_CI_SANDBOX_ACTIVE", "1")
    assert "AGENTIC_CI_SANDBOX_ACTIVE" not in ci_lib.clean_git_env()
    # Even with AGENTIC_CI_SANDBOX_ACTIVE=1, missing kernel offline OR rw rootfs returns False!
    with monkeypatch.context() as mp:
        mp.setattr(ci_lib, "_network_is_loopback_only", lambda: False)
        assert ci_lib.in_verified_sandbox() is False
    with monkeypatch.context() as mp:
        mp.setattr(ci_lib, "_root_mounts_are_read_only", lambda: False)
        assert ci_lib.in_verified_sandbox() is False

    already_sandboxed = ci_lib.in_verified_sandbox()
    repo_unmounted_check = (
        ""
        if already_sandboxed
        else f"    assert not pathlib.Path({str(REPO_ROOT)!r}).exists()\n"
    )
    # 2. Inside real bwrap: live repo & /home dotfiles are unmounted, editable `main.home_products`
    #    cannot be imported, /proc/net/dev is loopback-only, / is ro, and export-ignore bypassed!
    probe_test = (
        "import importlib, os, pathlib, pytest\n"
        "def test_hardened_sandbox_and_direct_export():\n"
        f"{repo_unmounted_check}"
        "    home_root = pathlib.Path('/home')\n"
        "    if home_root.is_dir():\n"
        "        for user_dir in home_root.iterdir():\n"
        "            assert not (user_dir / '.gitconfig').exists()\n"
        "            assert not (user_dir / '.ssh').exists()\n"
        "            assert not (user_dir / '.bashrc').exists()\n"
        "    with pytest.raises(ModuleNotFoundError):\n"
        "        importlib.import_module('main.home_products')\n"
        "    # Kernel offline check: only loopback interface exists in /proc/net/dev.\n"
        "    ifaces = [\n"
        "        line.split(':', 1)[0].strip()\n"
        "        for line in pathlib.Path('/proc/net/dev').read_text().splitlines()[2:]\n"
        "        if ':' in line\n"
        "    ]\n"
        "    assert ifaces == ['lo'], f'unexpected net interfaces: {ifaces}'\n"
        "    # Root filesystem mounted read-only inside bwrap.\n"
        "    root_ro = False\n"
        "    for line in pathlib.Path('/proc/self/mountinfo').read_text().splitlines():\n"
        "        parts = line.split()\n"
        "        if len(parts) >= 6 and parts[4] == '/':\n"
        "            root_ro = 'ro' in parts[5].split(',')\n"
        "    assert root_ro, 'expected / to be mounted ro inside bwrap'\n"
        "    # File marked export-ignore in .git/info/attributes MUST still be exported!\n"
        "    assert pathlib.Path('exported_despite_ignore.txt').read_text().strip() == 'present'\n"
    )
    repo = _init_synth_repo(
        tmp_path,
        {
            "exported_despite_ignore.txt": "present\n",
            "tests/test_ok.py": probe_test,
        },
    )
    info_attrs = repo / ".git" / "info" / "attributes"
    info_attrs.parent.mkdir(parents=True, exist_ok=True)
    info_attrs.write_text("exported_despite_ignore.txt export-ignore\n", encoding="utf-8")

    # Even with AGENTIC_CI_SANDBOX_ACTIVE=1 spoofed in caller env, gate still enforces bwrap!
    proc = _run_gate(repo, env_overrides={"AGENTIC_CI_SANDBOX_ACTIVE": "1"})
    assert proc.returncode == ci_lib.EXIT_PASS, f"stdout={proc.stdout}\nstderr={proc.stderr}"

    # 3. Committed symlink-chain escape (aaa -> zzz/../../../etc/passwd + zzz -> ../..)
    #    and symlink loop (loop_a <-> loop_b) are BOTH rejected by export_committed_tree!
    chain_repo = tmp_path / "chain_repo"
    chain_repo.mkdir()
    _git(chain_repo, "init", "-q", "-b", "main")
    (chain_repo / "sub" / "deep").mkdir(parents=True)
    os.symlink("../..", chain_repo / "sub" / "deep" / "zzz")
    os.symlink("zzz/../../../etc/passwd", chain_repo / "sub" / "deep" / "aaa")
    _git(chain_repo, "add", "-A")
    _git(chain_repo, "commit", "-qm", "symlink chain\n\nReview: none — test")
    with pytest.raises(ci_lib.GateFailureError, match="escaping symlink"):
        ci_lib.export_committed_tree(chain_repo, "HEAD", tmp_path / "chain_out")

    loop_repo = tmp_path / "loop_repo"
    loop_repo.mkdir()
    _git(loop_repo, "init", "-q", "-b", "main")
    os.symlink("loop_b", loop_repo / "loop_a")
    os.symlink("loop_a", loop_repo / "loop_b")
    _git(loop_repo, "add", "-A")
    _git(loop_repo, "commit", "-qm", "symlink loop\n\nReview: none — test")
    with pytest.raises(ci_lib.GateFailureError, match="symlink loop"):
        ci_lib.export_committed_tree(loop_repo, "HEAD", tmp_path / "loop_out")


def test_req_agentic_ci_002_nan_and_inf_timeouts_refused_and_ast_hidden_test_scans(
    tmp_path: Path,
) -> None:
    """Verify Findings #11 & #13: NaN/inf timeouts, AST hidden tests, journey coverage."""
    repo = _init_synth_repo(tmp_path / "nan_repo")
    for flag, val in (
        ("--per-file-timeout", "nan"),
        ("--per-file-timeout", "inf"),
        ("--timeout-scale", "nan"),
        ("--timeout-scale", "inf"),
        ("--budget-seconds", "nan"),
    ):
        proc = _run_gate(repo, flag, val)
        assert proc.returncode == ci_lib.EXIT_FAIL, f"expected fail for {flag} {val}"

    # AST scan: duplicate def test_* and imported/aliased skip + disabled gated test file.
    tree = tmp_path / "ast_tree"
    _write_files(
        tree,
        {
            "src/test/test_home_products.py": (
                "from pytest import mark\n"
                f"@{'mark.' + 'skip'}(reason='aliased')\n"
                "def test_dup():\n    assert True\n"
                "def test_dup():\n    assert True\n"
            ),
            "src/test/test_home_products.py.off": "def test_disabled(): pass\n",
        },
    )
    problems = ci_lib.scan_hidden_tests(
        tree,
        gated_python_tests=["src/test/test_home_products.py"],
        is_full_repo=True,
    )
    joined = "\n".join(problems)
    assert "duplicate test definition 'test_dup'" in joined
    assert "hidden/skipped test decorator @mark." in joined
    assert "test_home_products.py.off" in joined

    # Journey verification rejects unexecuted journey file.
    j_tree = tmp_path / "j_tree"
    _write_files(
        j_tree,
        {
            "web/journeys/one.mjs": "export default [{ name: 'j1' }]\n",
            "web/journeys/two.mjs": "export default [{ name: 'j2' }]\n",
        },
    )
    j_json = tmp_path / "journeys.json"
    j_json.write_text(
        json.dumps(
            {
                "complete": True,
                "expected": 1,
                "failed": 0,
                "results": [{"name": "j1", "ok": True}],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ci_lib.GateFailureError, match=r"two\.mjs"):
        ci_lib.judge_journeys_json(
            j_json,
            0,
            expected_journey_files=["web/journeys/one.mjs", "web/journeys/two.mjs"],
            tree_dir=j_tree,
        )


def test_req_agentic_ci_003_cross_commit_reuse_cache_invisibility_and_layer1_fail_invalidation(
    tmp_path: Path,
) -> None:
    """Verify Findings #2, #8, #15: cross-commit Layer 3 hit, hidden cache, Layer 1 .fail check."""
    common_probe = (
        "# test-reuse: inputs data/allowed.txt\n"
        "import os, pathlib\n"
        "def test_isolated_view_and_no_cache_visible():\n"
        "    assert pathlib.Path('data/allowed.txt').read_text().strip() == 'ok'\n"
        "    # Narrowed unit must NOT see sibling tree dir or agentic-ci-cache.\n"
        "    assert not pathlib.Path('../tree').exists()\n"
        "    assert not pathlib.Path('data/unrelated.txt').exists()\n"
        "    cache_probe = os.environ.get('EXPECTED_CACHE_ROOT')\n"
        "    assert cache_probe is None\n"
    )
    repo = _init_synth_repo(
        tmp_path / "cross",
        {
            "data/allowed.txt": "ok\n",
            "data/unrelated.txt": "v1\n",
            "tests/test_ok.py": common_probe,
        },
    )
    # Commit 1: cold miss -> populates Layer 1 and Layer 3.
    r1 = _run_gate(repo)
    assert r1.returncode == ci_lib.EXIT_PASS, f"{r1.stdout}\n{r1.stderr}"
    s1 = ci_lib.parse_and_verify_gate_summary(r1.stdout, r1.returncode)
    assert int(s1["cached"]) == 0

    # Verify Layer 1 refuses reuse when a referenced Layer 3 unit key has a sticky .fail!
    common = ci_lib.git_common_dir(repo)
    store = ci_lib.CacheStore(common)
    pass_files = list(store.gate_pass_dir.glob("*.json"))
    assert len(pass_files) == 1
    gate_payload = json.loads(pass_files[0].read_text(encoding="utf-8"))
    unit_keys = gate_payload["unit_keys"]
    assert len(unit_keys) == 1
    # Directly place a .fail marker for that unit key (simulating out-of-band failure)
    # and assert has_valid_gate_pass rejects AND deletes the Layer 1 marker.
    fail_marker = store.test_reuse_dir / f"{unit_keys[0]}.fail"
    fail_marker.write_text('{"unit_id":"x"}\n', encoding="utf-8")
    tree1 = _git(repo, "rev-parse", "HEAD^{tree}")
    digest1 = gate_payload["digest"]
    assert store.has_valid_gate_pass(tree1, digest1) is None
    assert not pass_files[0].exists()
    fail_marker.unlink()

    # Commit 2: edit ONLY undeclared file data/unrelated.txt -> new tree SHA (Layer 1 misses),
    #           but Layer 3 key for narrowed test_ok.py is IDENTICAL -> Layer 3 HIT!
    (repo / "data" / "unrelated.txt").write_text("v2\n", encoding="utf-8")
    _git(repo, "add", "data/unrelated.txt")
    _git(repo, "commit", "-qm", "edit undeclared file\n\nReview: none — data")
    r2 = _run_gate(repo)
    assert r2.returncode == ci_lib.EXIT_PASS, f"{r2.stdout}\n{r2.stderr}"
    s2 = ci_lib.parse_and_verify_gate_summary(r2.stdout, r2.returncode)
    assert int(s2["cached"]) == 1
    assert "cached" in r2.stdout

    # Host-tool manifest drift invalidates Layer 1 gate-pass (different manifest digest).
    tree2 = _git(repo, "rev-parse", "HEAD^{tree}")
    assert store.has_valid_gate_pass(tree2, "drifted-digest") is None


def test_req_agentic_ci_003_layer2_dep_cache_hit_works_inside_bwrap(tmp_path: Path) -> None:
    """Verify Findings #1 & #9: Layer 2 dep-cache hit resolves in bwrap with hidden cache_root."""
    web_lock = {
        "name": "synth-web",
        "lockfileVersion": 3,
        "packages": {
            "": {"name": "synth-web"},
            "node_modules/demo-pkg": {"version": "1.0.0"},
        },
    }
    web_pkg = {"name": "synth-web", "type": "module", "private": True}
    host_modules = tmp_path / "host_node_modules"
    _write_files(
        host_modules,
        {
            ".package-lock.json": json.dumps(web_lock, indent=2) + "\n",
            "demo-pkg/package.json": json.dumps(
                {"name": "demo-pkg", "version": "1.0.0", "type": "module", "main": "index.js"}
            ),
            "demo-pkg/index.js": "export const answer = 42;\n",
            "stray-workspace-pkg/index.js": "export const leak = true;\n",
        },
    )

    full_with_node = json.loads(MINIMAL_HOST_TOOLS)
    full_with_node["tools"].append(
        {
            "name": "node",
            "version_args": ["--version"],
            "required": True,
            "min_version": "20.0.0",
            "expected_prefix": "v",
        }
    )

    test_code = (
        "import pathlib, subprocess\n"
        "def test_node_resolves_cached_dep_without_stray_pkg():\n"
        "    # Allowlisted dep resolves through .dep-ro/node_modules inside bwrap.\n"
        "    proc = subprocess.run(\n"
        "        ['node', '-e', \"import('demo-pkg').then(m => console.log(m.answer))\"],\n"
        "        cwd='web',\n"
        "        capture_output=True,\n"
        "        text=True,\n"
        "        check=True,\n"
        "    )\n"
        "    assert proc.stdout.strip() == '42'\n"
        "    # Unlisted workspace package MUST NOT be symlinked into web/node_modules.\n"
        "    assert not pathlib.Path('web/node_modules/stray-workspace-pkg').exists()\n"
    )
    repo = _init_synth_repo(
        tmp_path / "dep_repo",
        {
            "tools/host-tools.json": json.dumps(full_with_node, indent=2) + "\n",
            "web/package.json": json.dumps(web_pkg, indent=2) + "\n",
            "web/package-lock.json": json.dumps(web_lock, indent=2) + "\n",
            "notes.txt": "v1\n",
            "tests/test_ok.py": test_code,
        },
    )
    # Run 1: populates Layer 2 dep-cache from host_modules.
    r1 = _run_gate(repo, "--web-node-modules", str(host_modules))
    assert r1.returncode == ci_lib.EXIT_PASS, f"run1 failed:\n{r1.stdout}\n{r1.stderr}"

    # Remove host_modules and make a new commit (so Layer 1 misses and Layer 2 MUST hit!).
    shutil.rmtree(host_modules)
    (repo / "notes.txt").write_text("v2\n", encoding="utf-8")
    _git(repo, "add", "notes.txt")
    _git(repo, "commit", "-qm", "trigger layer2 hit\n\nReview: none — text")

    r2 = _run_gate(repo, "--web-node-modules", str(tmp_path / "does_not_exist"))
    assert r2.returncode == ci_lib.EXIT_PASS, f"run2 Layer 2 hit failed:\n{r2.stdout}\n{r2.stderr}"


def test_req_agentic_ci_006_relative_import_dependency_direction_caught(tmp_path: Path) -> None:
    """Verify Finding #11: relative imports across module boundaries are caught."""
    tree = tmp_path / "rel_imp"
    _write_files(
        tree,
        {
            "src/main/public_export/leak.py": "from ..webservice.routes import geo\n",
            "src/main/home_products/leak.py": "from ..db import session\n",
        },
    )
    errors = ci_lib.check_module_dependency_direction(tree)
    text = "\n".join(errors)
    assert "src/main/public_export/leak.py" in text
    assert "src/main/home_products/leak.py" in text


# --- REQ-agentic-ci-006: Offline structural guards & advisory budget warning ---


def test_req_agentic_ci_006_module_dependency_direction_and_doc_integrity_and_hooks(
    tmp_path: Path,
) -> None:
    tree = tmp_path / "guards"
    stale_id = "REQ" + "-agentic-ci-999"
    _write_files(
        tree,
        {
            "web/src/core/bad.ts": "import React from 'react'\nimport { x } from '../ui/panel'\n",
            "src/main/home_products/bad.py": "import sqlalchemy\nfrom main.webservice import app\n",
            "src/main/public_export/bad.py": "from main.webservice.routes import geo\n",
            "about/no_title.md": "Paragraph without opening H1\n",
            "about/unclosed.md": "# Title\n\n```bash\necho oops\n",
            "docs/CI_QUALITY_GATES.md": "# Gates\n\nSee [broken](./missing.md) and [bad](#nope).\n",
            "openspec/specs/agentic-ci/spec.md": (
                "# Agentic CI\n\n## Purpose\nDesc.\n\n## Requirements\n\n"
                "### Requirement: One\nMust work.\n\n"
                "ID: REQ-agentic-ci-001\nSource: docs/x.md #X\nScope: v1-mandatory\n"
            ),
            "tests/test_stale.py": f"# Spec: {stale_id}\ndef test_x(): assert True\n",
        },
    )

    dep_errors = ci_lib.check_module_dependency_direction(tree)
    dep_text = "\n".join(dep_errors)
    assert "web/src/core/bad.ts" in dep_text
    assert "src/main/home_products/bad.py" in dep_text
    assert "src/main/public_export/bad.py" in dep_text

    doc_errors, _ = ci_lib.check_documentation_integrity(tree)
    doc_text = "\n".join(doc_errors)
    assert "missing opening H1 title in about/no_title.md" in doc_text
    assert "unclosed code fence in about/unclosed.md" in doc_text
    assert "broken relative link in docs/CI_QUALITY_GATES.md" in doc_text
    assert "broken local heading anchor in docs/CI_QUALITY_GATES.md" in doc_text

    trace_errors = ci_lib.check_agentic_ci_trace(tree)
    trace_text = "\n".join(trace_errors)
    assert "REQ-agentic-ci-001 has no citing behavior test" in trace_text
    assert f"stale REQ-agentic-ci citation {stale_id}" in trace_text


def test_req_agentic_ci_006_advisory_budget_warning_and_staging_compat_hooks(
    tmp_path: Path,
) -> None:
    # 1. Advisory wall-clock warning fires at >=80% budget without failing exit 0.
    repo = _init_synth_repo(tmp_path / "budget")
    proc = _run_gate(repo, "--no-reuse", "--budget-seconds", "0.0001")
    assert proc.returncode == ci_lib.EXIT_PASS, proc.stderr
    assert "ADVISORY:" in proc.stderr
    assert ci_lib.parse_and_verify_gate_summary(proc.stdout, proc.returncode)["status"] == "PASS"

    # 2. Compatibility and staging hooks replay when committed and fail gate when broken.
    repo_hooks = _init_synth_repo(
        tmp_path / "hooks",
        {
            "compatibility/v2.0.0/baseline.json": '{"version": "2.0.0"}\n',
            "tools/check_compat.py": "import sys; print('compat drift'); sys.exit(1)\n",
            "staging/smoke.scenario.json": '{"steps": []}\n',
            "tools/stage": "#!/usr/bin/env python3\nimport sys; print('stage fail'); sys.exit(1)\n",
        },
    )
    os.chmod(repo_hooks / "tools" / "stage", 0o755)
    _git(repo_hooks, "add", "-A")
    _git(repo_hooks, "commit", "-qm", "add failing hooks\n\nReview: 1 round — fixture")
    hook_proc = _run_gate(repo_hooks)
    assert hook_proc.returncode == ci_lib.EXIT_FAIL
    assert "compatibility replay" in hook_proc.stderr
    assert "staging replay" in hook_proc.stderr
