"""Deterministic tests for Slices 4-5: fast edit-loop tests, affected-graph selector,
deterministic local staging, semantic compatibility baselines, and offline reproducible
release packaging + non-executing verification.

Spec: REQ-agentic-ci-007, REQ-agentic-ci-008, REQ-agentic-ci-009
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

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
            "GIT_AUTHOR_NAME": "Slice45 Author",
            "GIT_AUTHOR_EMAIL": "slice45@example.invalid",
            "GIT_COMMITTER_NAME": "Slice45 Author",
            "GIT_COMMITTER_EMAIL": "slice45@example.invalid",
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


# --- REQ-agentic-ci-007: Fast targeted & affected test execution ---


def test_req_agentic_ci_007_targeted_runner_passes_matching_and_rejects_zero_match_or_zero_case(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "targeted"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _write_files(
        repo,
        {
            "tests/test_alpha.py": "def test_alpha_ok():\n    assert 2 + 2 == 4\n",
            "tests/test_beta.py": "def test_beta_ok():\n    assert 3 + 3 == 6\n",
            "tests/test_empty.py": "ONLY_A_CONSTANT = 1\n",
        },
    )

    # 1. File substring filter runs only matching file and passes.
    r_ok = subprocess.run(
        [str(TOOLS_SRC / "test"), "--repo", str(repo), "--venv", str(VENV_DIR), "alpha"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_ok.returncode == ci_lib.EXIT_PASS, f"{r_ok.stdout}\n{r_ok.stderr}"
    assert "TEST_SUMMARY: status=PASS files=1 tests=1 failed=0" in r_ok.stdout

    # 2. Expression filter matching zero tests fails closed!
    r_none = subprocess.run(
        [
            str(TOOLS_SRC / "test"),
            "--repo",
            str(repo),
            "--venv",
            str(VENV_DIR),
            "no_test_matches_this_xyz",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_none.returncode == ci_lib.EXIT_FAIL
    assert "TEST_SUMMARY: status=FAIL" in r_none.stdout

    # 3. Targeting a zero-case test file fails closed!
    r_empty = subprocess.run(
        [
            str(TOOLS_SRC / "test"),
            "--repo",
            str(repo),
            "--venv",
            str(VENV_DIR),
            "--file",
            "tests/test_empty.py",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_empty.returncode == ci_lib.EXIT_FAIL
    assert "TEST_SUMMARY: status=FAIL" in r_empty.stdout

    # 4. Non-existent --file fails closed!
    r_missing = subprocess.run(
        [
            str(TOOLS_SRC / "test"),
            "--repo",
            str(repo),
            "--venv",
            str(VENV_DIR),
            "--file",
            "tests/does_not_exist.py",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_missing.returncode == ci_lib.EXIT_FAIL

    # 5. Multi-file Python run combining a passing file with a zero-case file MUST fail closed!
    r_multi_zero = subprocess.run(
        [
            str(TOOLS_SRC / "test"),
            "--repo",
            str(repo),
            "--venv",
            str(VENV_DIR),
            "--file",
            "tests/test_alpha.py",
            "--file",
            "tests/test_empty.py",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_multi_zero.returncode == ci_lib.EXIT_FAIL
    assert "TEST_SUMMARY: status=FAIL" in r_multi_zero.stdout

    # 6. Non-git directory (no .git) does not crash _locate_venv/_locate_web_modules, and
    #    missing web/node_modules returns EXIT_PREREQ (2) naming `npm --prefix web ci`.
    nongit = tmp_path / "non_git_dir"
    _write_files(
        nongit,
        {
            "tests/test_only.py": "def test_one():\n    assert True\n",
            "web/test/sample.test.ts": (
                "import { it, expect } from 'vitest'\nit('x', () => expect(1).toBe(1))\n"
            ),
        },
    )
    r_nongit_py = subprocess.run(
        [
            str(TOOLS_SRC / "test"),
            "--repo",
            str(nongit),
            "--venv",
            str(VENV_DIR),
            "--python-only",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_nongit_py.returncode == ci_lib.EXIT_PASS, f"{r_nongit_py.stdout}\n{r_nongit_py.stderr}"

    r_nongit_web = subprocess.run(
        [
            str(TOOLS_SRC / "test"),
            "--repo",
            str(nongit),
            "--web-only",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_nongit_web.returncode == ci_lib.EXIT_PREREQ
    assert "npm --prefix web ci" in r_nongit_web.stderr

    # 7. Real Vitest `-t` name filter on linked worktree passes matching test, rejects zero-match.
    r_vitest_t = subprocess.run(
        [
            str(TOOLS_SRC / "test"),
            "--repo",
            str(REPO_ROOT),
            "--venv",
            str(VENV_DIR),
            "--web-only",
            "reproduces every part of the view",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_vitest_t.returncode == ci_lib.EXIT_PASS, f"{r_vitest_t.stdout}\n{r_vitest_t.stderr}"
    assert "TEST_SUMMARY: status=PASS" in r_vitest_t.stdout
    assert "tests=1 failed=0" in r_vitest_t.stdout

    r_vitest_zero = subprocess.run(
        [
            str(TOOLS_SRC / "test"),
            "--repo",
            str(REPO_ROOT),
            "--venv",
            str(VENV_DIR),
            "--web-only",
            "nonexistent_vitest_case_name_xyz",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_vitest_zero.returncode == ci_lib.EXIT_FAIL


def test_req_agentic_ci_007_affected_selector_uses_mechanical_import_graph_and_root_fallback(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "graph_repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _write_files(
        repo,
        {
            "pyproject.toml": "[project]\nname = 'demo'\n",
            "src/pkg/__init__.py": "",
            "src/pkg/leaf.py": "def leaf():\n    return 1\n",
            "src/pkg/mid.py": "from pkg.leaf import leaf\ndef mid():\n    return leaf() + 1\n",
            "src/pkg/unrelated.py": "def other():\n    return 99\n",
            "tests/test_mid.py": (
                "from pkg.mid import mid\ndef test_mid():\n    assert mid() == 2\n"
            ),
            "tests/test_unrelated.py": (
                "from pkg.unrelated import other\ndef test_other():\n    assert other() == 99\n"
            ),
            "web/src/core/calc.ts": "export const calc = () => 1\n",
            "web/src/core/foo.bar.ts": "export const dotted = () => 7\n",
            "web/src/core/view.ts": (
                "import { calc } from './calc'\nexport const view = () => calc()\n"
            ),
            "web/src/core/other.ts": "export const other = () => 2\n",
            "web/test/view.test.ts": (
                "import { view } from '../src/core/view'\nexport const v = view\n"
            ),
            "web/test/other.test.ts": (
                "import { other } from '../src/core/other'\nexport const o = other\n"
            ),
            "web/test/dotted.test.ts": (
                "import { dotted } from '../src/core/foo.bar'\nexport const d = dotted\n"
            ),
            "tools/land_cli.py": "X = 1\n",
            "tests/conftest.py": "FIXTURE = 1\n",
            "web/test/helpers.ts": "export const h = 1\n",
            "src/test/fixtures/shared.json": "{}\n",
        },
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")
    base_sha = _git(repo, "rev-parse", "HEAD")

    # 1. Editing Python leaf.py transitively selects ONLY tests/test_mid.py.
    (repo / "src" / "pkg" / "leaf.py").write_text("def leaf():\n    return 10\n", encoding="utf-8")
    r_py = subprocess.run(
        [str(TOOLS_SRC / "test-affected"), "--repo", str(repo), "--dry-run", base_sha],
        capture_output=True,
        text=True,
        check=True,
    )
    d_py = json.loads(r_py.stdout)
    assert d_py["fallback_full"] is False
    assert d_py["selected_tests"] == ["tests/test_mid.py"]

    # 1b. Deleting Python leaf.py STILL selects tests/test_mid.py (not [])!
    (repo / "src" / "pkg" / "leaf.py").unlink()
    r_py_del = subprocess.run(
        [str(TOOLS_SRC / "test-affected"), "--repo", str(repo), "--dry-run", base_sha],
        capture_output=True,
        text=True,
        check=True,
    )
    d_py_del = json.loads(r_py_del.stdout)
    assert d_py_del["fallback_full"] is False
    assert d_py_del["selected_tests"] == ["tests/test_mid.py"]
    _git(repo, "checkout", "--", "src/pkg/leaf.py")

    # 2. Editing & deleting TS web/src/core/calc.ts transitively selects ONLY web/test/view.test.ts!
    (repo / "web" / "src" / "core" / "calc.ts").write_text(
        "export const calc = () => 2\n", encoding="utf-8"
    )
    r_ts = subprocess.run(
        [str(TOOLS_SRC / "test-affected"), "--repo", str(repo), "--dry-run", base_sha],
        capture_output=True,
        text=True,
        check=True,
    )
    d_ts = json.loads(r_ts.stdout)
    assert d_ts["fallback_full"] is False
    assert d_ts["selected_tests"] == ["web/test/view.test.ts"]

    (repo / "web" / "src" / "core" / "calc.ts").unlink()
    r_ts_del = subprocess.run(
        [str(TOOLS_SRC / "test-affected"), "--repo", str(repo), "--dry-run", base_sha],
        capture_output=True,
        text=True,
        check=True,
    )
    d_ts_del = json.loads(r_ts_del.stdout)
    assert d_ts_del["fallback_full"] is False
    assert d_ts_del["selected_tests"] == ["web/test/view.test.ts"]
    _git(repo, "checkout", "--", "web/src/core/calc.ts")

    # 2b. Dotted TS filename (foo.bar.ts imported as './foo.bar') resolves accurately!
    (repo / "web" / "src" / "core" / "foo.bar.ts").write_text(
        "export const dotted = () => 8\n", encoding="utf-8"
    )
    r_dot = subprocess.run(
        [str(TOOLS_SRC / "test-affected"), "--repo", str(repo), "--dry-run", base_sha],
        capture_output=True,
        text=True,
        check=True,
    )
    d_dot = json.loads(r_dot.stdout)
    assert d_dot["fallback_full"] is False
    assert d_dot["selected_tests"] == ["web/test/dotted.test.ts"]
    _git(repo, "checkout", "--", "web/src/core/foo.bar.ts")

    # 3. Root config, tools/*, conftest.py, web/test/helpers.ts, and shared fixtures fall back full!
    expected_all = {
        "tests/test_mid.py",
        "tests/test_unrelated.py",
        "web/test/view.test.ts",
        "web/test/other.test.ts",
        "web/test/dotted.test.ts",
    }
    for rel_trigger in (
        "pyproject.toml",
        "tools/land_cli.py",
        "tests/conftest.py",
        "web/test/helpers.ts",
        "src/test/fixtures/shared.json",
    ):
        target = repo / rel_trigger
        orig = target.read_text(encoding="utf-8")
        target.write_text(orig + "\n# changed\n", encoding="utf-8")
        r_fb = subprocess.run(
            [str(TOOLS_SRC / "test-affected"), "--repo", str(repo), "--dry-run", base_sha],
            capture_output=True,
            text=True,
            check=True,
        )
        d_fb = json.loads(r_fb.stdout)
        assert d_fb["fallback_full"] is True, f"expected full fallback for {rel_trigger}"
        assert set(d_fb["selected_tests"]) == expected_all
        _git(repo, "checkout", "--", rel_trigger)


# --- REQ-agentic-ci-008: Local staging & immutable compatibility baselines ---


def test_req_agentic_ci_008_staging_replay_passes_and_catches_broken_expectations(
    tmp_path: Path,
) -> None:
    # 1. Real staging/smoke.scenario.json passes cleanly on ephemeral port with zero leaks.
    r_ok = subprocess.run(
        [
            str(TOOLS_SRC / "stage"),
            "--replay",
            "--repo",
            str(REPO_ROOT),
            "--venv",
            str(VENV_DIR),
            "staging/smoke.scenario.json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_ok.returncode == ci_lib.EXIT_PASS, f"{r_ok.stdout}\n{r_ok.stderr}"
    assert "STAGE_SUMMARY: status=PASS steps=7 failed=0" in r_ok.stdout

    # 2. Broken scenario expectation (impossible min_homes) fails closed!
    scenario_raw = (REPO_ROOT / "staging" / "smoke.scenario.json").read_text(encoding="utf-8")
    scenario = json.loads(scenario_raw)
    scenario["expectations"]["min_homes"] = 999999
    bad_scenario = tmp_path / "broken.scenario.json"
    bad_scenario.write_text(json.dumps(scenario, indent=2), encoding="utf-8")

    r_bad = subprocess.run(
        [
            str(TOOLS_SRC / "stage"),
            "--replay",
            "--repo",
            str(REPO_ROOT),
            "--venv",
            str(VENV_DIR),
            str(bad_scenario),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_bad.returncode == ci_lib.EXIT_FAIL
    assert "STAGE_SUMMARY: status=FAIL" in r_bad.stdout

    # 3. Unrecognized assertion name in scenario fails closed!
    bad_assert_sc = json.loads(scenario_raw)
    bad_assert_sc["steps"][0]["assert"] = "unknown_bogus_assertion"
    bad_assert_file = tmp_path / "bad_assert.scenario.json"
    bad_assert_file.write_text(json.dumps(bad_assert_sc, indent=2), encoding="utf-8")
    r_unk = subprocess.run(
        [
            str(TOOLS_SRC / "stage"),
            "--replay",
            "--repo",
            str(REPO_ROOT),
            "--venv",
            str(VENV_DIR),
            str(bad_assert_file),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_unk.returncode == ci_lib.EXIT_FAIL
    assert "unrecognized stage assertion" in r_unk.stderr


def test_req_agentic_ci_008_compat_baseline_passes_and_catches_tamper_stray_and_figure_drift(
    tmp_path: Path,
) -> None:
    py_exe = str(VENV_DIR / "bin" / "python")

    # 1. Committed immutable compatibility/v2.0.0 passes cleanly.
    r_ok = subprocess.run(
        [py_exe, str(TOOLS_SRC / "check_compat.py"), "--repo", str(REPO_ROOT)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_ok.returncode == ci_lib.EXIT_PASS, f"{r_ok.stdout}\n{r_ok.stderr}"
    assert "COMPAT_SUMMARY: status=PASS" in r_ok.stdout

    # 2. Tampering a byte in index.json without updating manifest is caught by SHA-256 check.
    compat_copy = tmp_path / "compat_tamper"
    shutil.copytree(REPO_ROOT / "compatibility", compat_copy)
    idx_file = compat_copy / "v2.0.0" / "index.json"
    idx_file.write_text(idx_file.read_text(encoding="utf-8") + " ", encoding="utf-8")
    r_tamper = subprocess.run(
        [
            py_exe,
            str(TOOLS_SRC / "check_compat.py"),
            "--repo",
            str(REPO_ROOT),
            "--compat-dir",
            str(compat_copy),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_tamper.returncode == ci_lib.EXIT_FAIL
    assert "differs from manifest" in r_tamper.stderr

    # 3. Stray file inside baseline directory is rejected.
    compat_stray = tmp_path / "compat_stray"
    shutil.copytree(REPO_ROOT / "compatibility", compat_stray)
    (compat_stray / "v2.0.0" / "stray.json").write_text("{}\n", encoding="utf-8")
    r_stray = subprocess.run(
        [
            py_exe,
            str(TOOLS_SRC / "check_compat.py"),
            "--repo",
            str(REPO_ROOT),
            "--compat-dir",
            str(compat_stray),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_stray.returncode == ci_lib.EXIT_FAIL
    assert "stray baseline file" in r_stray.stderr

    # 4. Semantic figure drift (even if manifest hash is updated) is caught by rule replay!
    compat_drift = tmp_path / "compat_drift"
    shutil.copytree(REPO_ROOT / "compatibility", compat_drift)
    drift_idx = compat_drift / "v2.0.0" / "index.json"
    idx_data = json.loads(drift_idx.read_text(encoding="utf-8"))
    idx_data["homes"]["psf"][0] = 99999
    raw_idx = (json.dumps(idx_data, indent=2) + "\n").encode("utf-8")
    drift_idx.write_bytes(raw_idx)
    manifest_p = compat_drift / "v2.0.0" / "manifest.json"
    m_data = json.loads(manifest_p.read_text(encoding="utf-8"))
    m_data["files"]["index.json"] = {
        "bytes": len(raw_idx),
        "sha256": hashlib.sha256(raw_idx).hexdigest(),
    }
    manifest_p.write_text(json.dumps(m_data, indent=2) + "\n", encoding="utf-8")
    r_drift = subprocess.run(
        [
            py_exe,
            str(TOOLS_SRC / "check_compat.py"),
            "--repo",
            str(REPO_ROOT),
            "--compat-dir",
            str(compat_drift),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_drift.returncode == ci_lib.EXIT_FAIL
    assert "drifted from current rules" in r_drift.stderr

    # 5. Symlinked baseline directory under compatibility/ is rejected.
    compat_sym = tmp_path / "compat_sym"
    compat_sym.mkdir()
    os.symlink(REPO_ROOT / "compatibility" / "v2.0.0", compat_sym / "v2.0.0")
    r_sym = subprocess.run(
        [
            py_exe,
            str(TOOLS_SRC / "check_compat.py"),
            "--repo",
            str(REPO_ROOT),
            "--compat-dir",
            str(compat_sym),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_sym.returncode == ci_lib.EXIT_FAIL
    assert "symlink prohibited" in r_sym.stderr

    # 6. Present but unparseable web/src/core/load.ts fails closed instead of silently skipping.
    fake_repo = tmp_path / "fake_load_repo"
    _write_files(fake_repo, {"web/src/core/load.ts": "export const NOT_VERSIONS = 1\n"})
    r_unparse = subprocess.run(
        [
            py_exe,
            str(TOOLS_SRC / "check_compat.py"),
            "--repo",
            str(fake_repo),
            "--compat-dir",
            str(REPO_ROOT / "compatibility"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_unparse.returncode == ci_lib.EXIT_FAIL
    assert "could not parse VERSIONS" in r_unparse.stderr


# --- REQ-agentic-ci-009: Offline reproducible packaging & non-executing receipt verifier ---


def test_req_agentic_ci_009_package_reproducibility_dirty_refusal_and_verify_release_faults(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "pkg_repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _write_files(
        repo,
        {
            "README.md": "# Release Demo\n",
            "src/app.py": "VALUE = 123\n",
            "openspec/specs/agentic-ci/spec.md": (
                "# Spec\n\n## Purpose\nDemo.\n\n## Requirements\n\n"
                "### Requirement: Packaging\nMust package.\n\n"
                "ID: REQ-agentic-ci-009\nSource: README.md\nScope: v1-mandatory\n"
            ),
        },
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "release base\n\nReview: 1 round — base")

    # 1. Dirty worktree refused without creating --out or release.json.
    (repo / "dirty.txt").write_text("untracked\n", encoding="utf-8")
    out_dirty = tmp_path / "out_dirty"
    r_dirty = subprocess.run(
        [str(TOOLS_SRC / "package"), "--repo", str(repo), "--out", str(out_dirty)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_dirty.returncode == ci_lib.EXIT_FAIL
    assert not out_dirty.exists()
    (repo / "dirty.txt").unlink()

    # 2. Clean committed HEAD packages reproducibly twice with identical release.json bytes!
    out1 = tmp_path / "release_1"
    out2 = tmp_path / "release_2"
    r1 = subprocess.run(
        [str(TOOLS_SRC / "package"), "--repo", str(repo), "--out", str(out1)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r1.returncode == ci_lib.EXIT_PASS, f"{r1.stdout}\n{r1.stderr}"
    assert "PACKAGE_SUMMARY: status=PASS" in r1.stdout

    r2 = subprocess.run(
        [str(TOOLS_SRC / "package"), "--repo", str(repo), "--out", str(out2)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r2.returncode == ci_lib.EXIT_PASS, f"{r2.stdout}\n{r2.stderr}"
    assert (out1 / "release.json").read_bytes() == (out2 / "release.json").read_bytes()

    # 3. verify-release passes on clean bundle.
    v_ok = subprocess.run(
        [str(TOOLS_SRC / "verify-release"), str(out1)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert v_ok.returncode == ci_lib.EXIT_PASS, f"{v_ok.stdout}\n{v_ok.stderr}"
    assert "VERIFY_RELEASE_SUMMARY: status=PASS" in v_ok.stdout

    # 4. Tampered artifact byte rejected by verify-release.
    tampered = tmp_path / "rel_tampered"
    shutil.copytree(out1, tampered)
    target = tampered / "bundle" / "source-tree-manifest.json"
    target.write_text(target.read_text(encoding="utf-8") + " ", encoding="utf-8")
    v_tamp = subprocess.run(
        [str(TOOLS_SRC / "verify-release"), str(tampered)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert v_tamp.returncode == ci_lib.EXIT_FAIL
    assert "byte size" in v_tamp.stderr or "sha256" in v_tamp.stderr

    # 5. Missing artifact rejected.
    missing = tmp_path / "rel_missing"
    shutil.copytree(out1, missing)
    (missing / "bundle" / "source-tree-manifest.json").unlink()
    v_miss = subprocess.run(
        [str(TOOLS_SRC / "verify-release"), str(missing)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert v_miss.returncode == ci_lib.EXIT_FAIL
    assert "missing declared artifact" in v_miss.stderr

    # 6. Stray file rejected.
    stray = tmp_path / "rel_stray"
    shutil.copytree(out1, stray)
    (stray / "extra_untracked.txt").write_text("sneaky\n", encoding="utf-8")
    v_stray = subprocess.run(
        [str(TOOLS_SRC / "verify-release"), str(stray)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert v_stray.returncode == ci_lib.EXIT_FAIL
    assert "stray file" in v_stray.stderr

    # 7. Symlink rejected.
    sym = tmp_path / "rel_symlink"
    shutil.copytree(out1, sym)
    os.symlink("evidence.json", sym / "link.json")
    v_sym = subprocess.run(
        [str(TOOLS_SRC / "verify-release"), str(sym)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert v_sym.returncode == ci_lib.EXIT_FAIL
    assert "symlink" in v_sym.stderr

    # 8. Host path leak (/home/alice/...) rejected even if receipt digests match!
    leak = tmp_path / "rel_leak"
    shutil.copytree(out1, leak)
    leak_file = leak / "bundle" / "source-tree-manifest.json"
    leaked_bytes = (
        leak_file.read_text(encoding="utf-8").replace("src/app.py", "/home/alice/app.py")
    ).encode("utf-8")
    leak_file.write_bytes(leaked_bytes)
    receipt = json.loads((leak / "release.json").read_text(encoding="utf-8"))
    receipt["artifacts"]["bundle/source-tree-manifest.json"] = {
        "bytes": len(leaked_bytes),
        "sha256": hashlib.sha256(leaked_bytes).hexdigest(),
    }
    (leak / "release.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    v_leak = subprocess.run(
        [str(TOOLS_SRC / "verify-release"), str(leak)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert v_leak.returncode == ci_lib.EXIT_FAIL
    assert "leaked host path" in v_leak.stderr

    # 9. Host path leak inside compressed .json.gz artifact is caught by verify-release!
    gz_leak = tmp_path / "rel_gz_leak"
    shutil.copytree(out1, gz_leak)
    gz_bytes = gzip.compress(b'{"note": "/home/bob/secret.json"}\n', mtime=0)
    (gz_leak / "bundle" / "data.json.gz").write_bytes(gz_bytes)
    gz_receipt = json.loads((gz_leak / "release.json").read_text(encoding="utf-8"))
    gz_receipt["artifacts"]["bundle/data.json.gz"] = {
        "bytes": len(gz_bytes),
        "sha256": hashlib.sha256(gz_bytes).hexdigest(),
    }
    (gz_leak / "release.json").write_text(json.dumps(gz_receipt, indent=2) + "\n", encoding="utf-8")
    v_gz = subprocess.run(
        [str(TOOLS_SRC / "verify-release"), str(gz_leak)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert v_gz.returncode == ci_lib.EXIT_FAIL
    assert "leaked host path" in v_gz.stderr

    # 10. Boolean `bytes: true` in release.json is rejected (bool is an int subclass in Python!).
    bool_bundle = tmp_path / "rel_bool"
    shutil.copytree(out1, bool_bundle)
    b_receipt = json.loads((bool_bundle / "release.json").read_text(encoding="utf-8"))
    b_receipt["artifacts"]["evidence.json"]["bytes"] = True
    (bool_bundle / "release.json").write_text(
        json.dumps(b_receipt, indent=2) + "\n", encoding="utf-8"
    )
    v_bool = subprocess.run(
        [str(TOOLS_SRC / "verify-release"), str(bool_bundle)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert v_bool.returncode == ci_lib.EXIT_FAIL
    assert "invalid bytes" in v_bool.stderr
