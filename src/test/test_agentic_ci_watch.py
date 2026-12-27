"""Deterministic tests for the independent post-landing cold watcher (tools/watch-main).

Spec: REQ-agentic-ci-005
"""

from __future__ import annotations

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
            "GIT_AUTHOR_NAME": "Watch Author",
            "GIT_AUTHOR_EMAIL": "watch@example.invalid",
            "GIT_COMMITTER_NAME": "Watch Author",
            "GIT_COMMITTER_EMAIL": "watch@example.invalid",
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


def _install_tools(repo: Path) -> None:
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
    (dest / "host-tools.json").write_text(MINIMAL_HOST_TOOLS + "\n", encoding="utf-8")


def _setup_remote_and_author(tmp_path: Path) -> tuple[Path, Path]:
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))

    author = tmp_path / "author"
    _git(tmp_path, "clone", "-q", str(remote), str(author))
    _git(author, "checkout", "-qb", "main")
    _install_tools(author)
    (author / "tests").mkdir(parents=True, exist_ok=True)
    (author / "tests" / "test_ok.py").write_text(
        "def test_ok():\n    assert 2 * 2 == 4\n", encoding="utf-8"
    )
    _git(author, "add", "-A")
    _git(author, "commit", "-qm", "initial green commit\n\nReview: 1 round — initial")
    _git(author, "push", "-q", "origin", "main")
    return remote, author


def _run_watch(
    remote: str | Path,
    clone_dir: Path,
    log_dir: Path,
    *,
    report_json: Path | None = None,
    branch: str = "main",
    issue_cmd: str | None = None,
) -> subprocess.CompletedProcess[str]:
    cmd = [
        str(TOOLS_SRC / "watch-main"),
        "--remote",
        str(remote),
        "--branch",
        branch,
        "--clone-dir",
        str(clone_dir),
        "--log-dir",
        str(log_dir),
        "--venv",
        str(VENV_DIR),
    ]
    if report_json is not None:
        cmd.extend(["--report-json", str(report_json)])
    if issue_cmd is not None:
        cmd.extend(["--issue-cmd", issue_cmd])
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def test_req_agentic_ci_005_clean_pass_advances_private_ref_and_writes_immutable_log(
    tmp_path: Path,
) -> None:
    remote, author = _setup_remote_and_author(tmp_path)
    clone_dir = tmp_path / "watch_clone"
    log_dir = tmp_path / "watch_logs"
    report_path = tmp_path / "report.json"

    head1 = _git(remote, "rev-parse", "main")
    r1 = _run_watch(remote, clone_dir, log_dir, report_json=report_path)
    assert r1.returncode == ci_lib.EXIT_PASS, f"stdout={r1.stdout}\nstderr={r1.stderr}"
    assert "WATCH_SUMMARY: status=PASS" in r1.stdout

    # Private ref advanced inside independent unshared clone (zero git alternates).
    assert _git(clone_dir, "rev-parse", "refs/agentic-ci/watch/main/last-seen") == head1
    assert not (clone_dir / ".git" / "objects" / "info" / "alternates").exists()

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == "PASS"
    assert report["commit"] == head1
    assert report["failures"] == []
    assert Path(report["log_path"]).is_file()

    # Re-running on already verified head exits 0 without error.
    r_again = _run_watch(remote, clone_dir, log_dir, report_json=report_path)
    assert r_again.returncode == ci_lib.EXIT_PASS
    assert "already-verified" in r_again.stdout

    # Pushing a new passing commit advances watch-last-seen cleanly.
    (author / "tests" / "test_ok.py").write_text(
        "def test_ok():\n    assert 3 * 3 == 9\n", encoding="utf-8"
    )
    _git(author, "add", "tests/test_ok.py")
    _git(author, "commit", "-qm", "second green\n\nReview: none — test")
    _git(author, "push", "-q", "origin", "main")
    head2 = _git(remote, "rev-parse", "main")

    r2 = _run_watch(remote, clone_dir, log_dir, report_json=report_path)
    assert r2.returncode == ci_lib.EXIT_PASS, r2.stderr
    assert _git(clone_dir, "rev-parse", "refs/agentic-ci/watch/main/last-seen") == head2
    # Both immutable run logs exist on disk.
    assert len(list(log_dir.glob("*.log"))) == 2


def test_req_agentic_ci_005_repo_regression_exits_1_with_immutable_log_and_json_report(
    tmp_path: Path,
) -> None:
    remote, author = _setup_remote_and_author(tmp_path)
    clone_dir = tmp_path / "watch_clone"
    log_dir = tmp_path / "watch_logs"
    report_path = tmp_path / "report.json"

    good_sha = _git(remote, "rev-parse", "main")
    assert _run_watch(remote, clone_dir, log_dir, report_json=report_path).returncode == 0

    # Push a broken test commit to main (simulating a bypassed gate).
    (author / "tests" / "test_ok.py").write_text(
        "def test_ok():\n    assert 1 == 2\n", encoding="utf-8"
    )
    _git(author, "add", "tests/test_ok.py")
    _git(author, "commit", "-qm", "broken commit\n\nReview: none — oops")
    _git(author, "push", "-q", "origin", "main")
    bad_sha = _git(remote, "rev-parse", "main")

    r_bad = _run_watch(remote, clone_dir, log_dir, report_json=report_path)
    assert r_bad.returncode == ci_lib.EXIT_FAIL
    assert "WATCH_SUMMARY: status=REGRESSION" in r_bad.stdout

    # watch-last-seen remains at good_sha; broken commit is NOT marked verified.
    assert _git(clone_dir, "rev-parse", "refs/agentic-ci/watch/main/last-seen") == good_sha

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == "REGRESSION"
    assert report["reason"] == "GATE_FAILURE"
    assert report["commit"] == bad_sha
    assert report["failures"]
    first_log = Path(report["log_path"])
    assert first_log.is_file()

    # Running again creates a NEW immutable log without overwriting the first log.
    r_bad2 = _run_watch(remote, clone_dir, log_dir, report_json=report_path)
    assert r_bad2.returncode == ci_lib.EXIT_FAIL
    report2 = json.loads(report_path.read_text(encoding="utf-8"))
    second_log = Path(report2["log_path"])
    assert second_log != first_log
    assert first_log.is_file() and second_log.is_file()


def test_req_agentic_ci_005_host_prereq_exits_2_no_report_and_leaves_head_pending(
    tmp_path: Path,
) -> None:
    remote, author = _setup_remote_and_author(tmp_path)
    clone_dir = tmp_path / "watch_clone"
    log_dir = tmp_path / "watch_logs"
    report_path = tmp_path / "report.json"

    # 1. Unreachable remote -> exit 2, NO report written.
    r_unreach = _run_watch(
        tmp_path / "missing_remote.git", clone_dir, log_dir, report_json=report_path
    )
    assert r_unreach.returncode == ci_lib.EXIT_PREREQ
    assert not report_path.exists()

    # 2. Clean pass on first commit.
    good_sha = _git(remote, "rev-parse", "main")
    assert _run_watch(remote, clone_dir, log_dir, report_json=report_path).returncode == 0
    report_path.unlink()

    # 3. Commit requiring a missing host tool -> cold gate exits 2 -> watch-main exits 2,
    #    emits NO regression report, and leaves watch-last-seen at good_sha (pending!).
    manifest_path = author / "tools" / "host-tools.json"
    orig_manifest = manifest_path.read_text(encoding="utf-8")
    data = json.loads(orig_manifest)
    data["tools"].append(
        {
            "name": "missing_watch_prereq_tool_xyz",
            "version_args": ["--version"],
            "required": True,
            "min_version": "1.0.0",
            "expected_prefix": "",
        }
    )
    manifest_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    _git(author, "add", "tools/host-tools.json")
    _git(author, "commit", "-qm", "require missing host tool\n\nReview: 1 round — prereq")
    _git(author, "push", "-q", "origin", "main")

    r_prereq = _run_watch(remote, clone_dir, log_dir, report_json=report_path)
    assert r_prereq.returncode == ci_lib.EXIT_PREREQ
    assert not report_path.exists()
    assert _git(clone_dir, "rev-parse", "refs/agentic-ci/watch/main/last-seen") == good_sha

    # 4. Once repaired (commit restores valid manifest), watch-main passes exit 0 and advances ref.
    manifest_path.write_text(orig_manifest, encoding="utf-8")
    _git(author, "add", "tools/host-tools.json")
    _git(author, "commit", "-qm", "restore valid manifest\n\nReview: 1 round — repair")
    _git(author, "push", "-q", "origin", "main")
    repaired_sha = _git(remote, "rev-parse", "main")

    r_ok = _run_watch(remote, clone_dir, log_dir, report_json=report_path)
    assert r_ok.returncode == ci_lib.EXIT_PASS, r_ok.stderr
    assert _git(clone_dir, "rev-parse", "refs/agentic-ci/watch/main/last-seen") == repaired_sha


def test_req_agentic_ci_005_detects_force_push_history_rewrite(tmp_path: Path) -> None:
    remote, author = _setup_remote_and_author(tmp_path)
    clone_dir = tmp_path / "watch_clone"
    log_dir = tmp_path / "watch_logs"
    report_path = tmp_path / "report.json"

    first_sha = _git(remote, "rev-parse", "main")
    assert _run_watch(remote, clone_dir, log_dir, report_json=report_path).returncode == 0

    # Push a second commit and watch it cleanly.
    (author / "notes.txt").write_text("v2\n", encoding="utf-8")
    _git(author, "add", "notes.txt")
    _git(author, "commit", "-qm", "v2\n\nReview: none — note")
    _git(author, "push", "-q", "origin", "main")
    second_sha = _git(remote, "rev-parse", "main")
    assert _run_watch(remote, clone_dir, log_dir, report_json=report_path).returncode == 0
    assert _git(clone_dir, "rev-parse", "refs/agentic-ci/watch/main/last-seen") == second_sha

    # Force-push a rewritten non-descendant history replacing second_sha!
    _git(author, "reset", "--hard", "-q", first_sha)
    (author / "rewritten.txt").write_text("rewritten\n", encoding="utf-8")
    _git(author, "add", "rewritten.txt")
    _git(author, "commit", "-qm", "rewritten history\n\nReview: none — rewrite")
    _git(author, "push", "--force", "-q", "origin", "main")
    rewritten_sha = _git(remote, "rev-parse", "main")
    assert rewritten_sha != second_sha

    r_rw = _run_watch(remote, clone_dir, log_dir, report_json=report_path)
    assert r_rw.returncode == ci_lib.EXIT_FAIL
    assert "HISTORY_REWRITE" in r_rw.stderr or "HISTORY_REWRITE" in r_rw.stdout
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == "REGRESSION"
    assert report["reason"] == "HISTORY_REWRITE"
    assert report["commit"] == rewritten_sha
    assert Path(report["log_path"]).is_file()
    # watch-last-seen remains at second_sha (never silently accepts a rewrite).
    assert _git(clone_dir, "rev-parse", "refs/agentic-ci/watch/main/last-seen") == second_sha


def test_req_agentic_ci_005_branch_scoped_refs_issue_hook_and_oserror_exit_2(
    tmp_path: Path,
) -> None:
    """Verify Finding #12: branch-scoped refs, --issue-cmd hook, OSError -> exit 2, bad remote."""
    remote, author = _setup_remote_and_author(tmp_path)
    clone_dir = tmp_path / "watch_clone"
    log_dir = tmp_path / "watch_logs"
    report_path = tmp_path / "report.json"

    # 1. Watch main and a separate release/v2 branch in the same clone_dir with isolated refs.
    main_sha = _git(remote, "rev-parse", "main")
    _git(author, "checkout", "-qb", "release/v2")
    (author / "rel.txt").write_text("v2\n", encoding="utf-8")
    _git(author, "add", "rel.txt")
    _git(author, "commit", "-qm", "release v2\n\nReview: none — release")
    _git(author, "push", "-q", "origin", "release/v2")
    rel_sha = _git(remote, "rev-parse", "release/v2")

    assert _run_watch(remote, clone_dir, log_dir, branch="main").returncode == ci_lib.EXIT_PASS
    r_rel = _run_watch(remote, clone_dir, log_dir, branch="release/v2")
    assert r_rel.returncode == ci_lib.EXIT_PASS
    assert _git(clone_dir, "rev-parse", "refs/agentic-ci/watch/main/last-seen") == main_sha
    assert _git(clone_dir, "rev-parse", "refs/agentic-ci/watch/release_v2/last-seen") == rel_sha

    # 2. --issue-cmd hook fires on exit-1 regression with WATCH_* env + report path.
    hook_out = tmp_path / "hook_captured.json"
    hook_script = tmp_path / "issue_hook.py"
    hook_script.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        f"open({str(hook_out)!r}, 'w').write(json.dumps({{\n"
        "  'arg': sys.argv[1],\n"
        "  'commit': os.environ.get('WATCH_COMMIT'),\n"
        "  'reason': os.environ.get('WATCH_REASON'),\n"
        "  'branch': os.environ.get('WATCH_BRANCH'),\n"
        "}))\n",
        encoding="utf-8",
    )
    os.chmod(hook_script, 0o755)

    _git(author, "checkout", "-q", "main")
    (author / "tests" / "test_ok.py").write_text(
        "def test_ok():\n    assert False\n", encoding="utf-8"
    )
    _git(author, "add", "tests/test_ok.py")
    _git(author, "commit", "-qm", "break main\n\nReview: none — oops")
    _git(author, "push", "-q", "origin", "main")
    broken_sha = _git(remote, "rev-parse", "main")

    r_reg = _run_watch(
        remote,
        clone_dir,
        log_dir,
        report_json=report_path,
        issue_cmd=f"{sys.executable} {hook_script}",
    )
    assert r_reg.returncode == ci_lib.EXIT_FAIL
    assert hook_out.is_file()
    captured = json.loads(hook_out.read_text(encoding="utf-8"))
    assert captured["commit"] == broken_sha
    assert captured["reason"] == "GATE_FAILURE"
    assert captured["branch"] == "main"
    assert Path(captured["arg"]).is_file()

    # 3. Unwritable log_dir (OSError on log write) returns exit 2 (host failure), never exit 1.
    ro_log_dir = tmp_path / "ro_logs"
    ro_log_dir.mkdir()
    os.chmod(ro_log_dir, 0o555)
    try:
        r_oserr = _run_watch(remote, clone_dir, ro_log_dir)
        assert r_oserr.returncode == ci_lib.EXIT_PREREQ
    finally:
        os.chmod(ro_log_dir, 0o755)

    # 4. Unresolvable bare remote name returns exit 2 with actionable error.
    r_bad_remote = _run_watch("no_such_named_remote_xyz", clone_dir, log_dir)
    assert r_bad_remote.returncode == ci_lib.EXIT_PREREQ
    assert "neither an existing path/URL nor a configured git remote" in r_bad_remote.stderr
