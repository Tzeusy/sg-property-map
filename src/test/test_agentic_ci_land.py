"""Deterministic tests for single-route landing (tools/land).

Spec: REQ-agentic-ci-004
"""

from __future__ import annotations

import json
import os
import re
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


def _git_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = ci_lib.clean_git_env()
    env.update(
        {
            "GIT_AUTHOR_NAME": "Test Author",
            "GIT_AUTHOR_EMAIL": "author@example.invalid",
            "GIT_COMMITTER_NAME": "Test Author",
            "GIT_COMMITTER_EMAIL": "author@example.invalid",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_SYSTEM": "/dev/null",
        }
    )
    if extra:
        env.update(extra)
    return env


def _git(cwd: Path, *args: str, extra_env: dict[str, str] | None = None) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        env=_git_env(extra_env),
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


def _setup_remote_and_clone(
    tmp_path: Path, extra_files: dict[str, str] | None = None
) -> tuple[Path, Path, Path]:
    """Create a bare remote, primary clone on feature branch, and secondary clone."""
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))

    work = tmp_path / "work"
    _git(tmp_path, "clone", "-q", str(remote), str(work))
    _git(work, "checkout", "-qb", "main")
    _install_tools(work)
    demo_req_1 = "REQ" + "-demo-001"
    files = {
        "README.md": "# Synth Repo\n",
        "openspec/specs/demo/spec.md": (
            "# Demo\n\n## Purpose\nDemo.\n\n## Requirements\n\n"
            "### Requirement: Base\nMust work.\n\n"
            f"ID: {demo_req_1}\nSource: README.md\nScope: v1-mandatory\n\n"
            "#### Scenario: Ok\n- **WHEN** run\n- **THEN** ok\n"
        ),
        "tests/test_ok.py": "def test_passes():\n    assert 1 + 1 == 2\n",
    }
    if extra_files:
        files.update(extra_files)
    _write_files(work, files)
    for exe in ("tools/gate", "tools/land", "tools/watch-main"):
        if (work / exe).is_file():
            os.chmod(work / exe, 0o755)
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "initial main\n\nReview: 1 round — initial")
    _git(work, "push", "-q", "origin", "main")
    _git(work, "checkout", "-qb", "feat/work")

    peer = tmp_path / "peer"
    _git(tmp_path, "clone", "-q", str(remote), str(peer))
    _git(peer, "checkout", "-q", "main")
    return remote, work, peer


def _run_land(
    repo: Path,
    *extra_args: str,
    env_overrides: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env.update(
        {
            "GIT_COMMITTER_NAME": "Land Committer",
            "GIT_COMMITTER_EMAIL": "land@example.invalid",
        }
    )
    if env_overrides:
        env.update(env_overrides)
    cmd = [
        str(TOOLS_SRC / "land"),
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


def _fast_passing_gate_script(extra_body: str = "") -> str:
    """Return a minimal committed Python gate script writing a full-scope pass marker + summary."""
    return (
        "#!/usr/bin/env python3\n"
        "import argparse, sys\n"
        "sys.dont_write_bytecode = True\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, str(Path(__file__).resolve().parent.parent))\n"
        "from tools import ci_lib\n"
        "p = argparse.ArgumentParser()\n"
        "p.add_argument('--repo', type=Path, required=True)\n"
        "p.add_argument('--venv', type=Path, default=None)\n"
        "p.add_argument('--web-node-modules', type=Path, default=None)\n"
        "p.add_argument('commit')\n"
        "a = p.parse_args()\n"
        "sha = ci_lib.git_text(a.repo, ['rev-parse', '--verify', f'{a.commit}^{{commit}}'])\n"
        "tree = ci_lib.git_text(a.repo, ['rev-parse', '--verify', f'{sha}^{{tree}}'])\n"
        "common = ci_lib.git_common_dir(a.repo)\n"
        "manifest = Path(__file__).resolve().parent / 'host-tools.json'\n"
        "import tempfile, shutil\n"
        "td = Path(tempfile.mkdtemp())\n"
        "try:\n"
        "    cur = ci_lib.build_curated_tool_path(manifest, td / 'bin')\n"
        "    _, eff_manifest = ci_lib.compute_runtime_tools_digest(cur, venv_dir=a.venv)\n"
        "    full_digest = ci_lib.compute_gate_cache_digest(\n"
        "        eff_manifest, cutover=False, scope='all', effective_timeout=150.0\n"
        "    )\n"
        f"{extra_body}"
        "    store = ci_lib.CacheStore(common)\n"
        "    store.write_gate_pass(tree, full_digest, "
        "{'commit': sha, 'tree': tree, 'manifest_digest': eff_manifest, "
        "'gate_cache_digest': full_digest, 'scope': 'all', 'unit_keys': [], "
        "'checks': 1, 'tests': 1, 'failed': 0})\n"
        "    print(ci_lib.format_gate_summary(status='PASS', commit=sha, tree=tree, "
        "checks=1, tests=1, failed=0, cached=0, duration_s=0.01))\n"
        "finally:\n"
        "    shutil.rmtree(td, ignore_errors=True)\n"
    )


# --- Pre-flight hygiene ---


def test_req_agentic_ci_004_preflight_refuses_landing_branch_detached_dirty_and_untracked(
    tmp_path: Path,
) -> None:
    _remote, work, _peer = _setup_remote_and_clone(tmp_path)

    # 1. Refuses on landing branch (main).
    _git(work, "checkout", "-q", "main")
    r_main = _run_land(work)
    assert r_main.returncode == ci_lib.EXIT_FAIL
    assert "landing branch 'main'" in r_main.stderr

    # 2. Refuses on detached HEAD.
    _git(work, "checkout", "-q", "--detach", "HEAD")
    r_detach = _run_land(work)
    assert r_detach.returncode == ci_lib.EXIT_FAIL
    assert "detached HEAD" in r_detach.stderr

    # 3. Refuses dirty tracked file and untracked file (even when git hides untracked).
    _git(work, "checkout", "-q", "feat/work")
    (work / "README.md").write_text("dirty\n", encoding="utf-8")
    assert _run_land(work).returncode == ci_lib.EXIT_FAIL
    _git(work, "checkout", "--", "README.md")

    _git(work, "config", "status.showUntrackedFiles", "no")
    (work / "untracked.tmp").write_text("x\n", encoding="utf-8")
    r_untracked = _run_land(work)
    assert r_untracked.returncode == ci_lib.EXIT_FAIL
    assert "untracked.tmp" in r_untracked.stderr


# --- Governance trailers ---


def test_req_agentic_ci_004_governance_trailers_enforce_review_scope_and_removals(
    tmp_path: Path,
) -> None:
    remote, work, _peer = _setup_remote_and_clone(tmp_path)
    base_tip = _git(remote, "rev-parse", "main")

    # 1. Missing Review trailer refused.
    (work / "notes.txt").write_text("hello\n", encoding="utf-8")
    _git(work, "add", "notes.txt")
    _git(work, "commit", "-qm", "no trailer at all")
    r_missing = _run_land(work)
    assert r_missing.returncode == ci_lib.EXIT_FAIL
    assert "missing required 'Review:' trailer" in r_missing.stderr
    assert _git(remote, "rev-parse", "main") == base_tip

    # 2. Invalid Review format refused (empty reason / 0 rounds).
    _git(work, "commit", "--amend", "-qm", "bad review\n\nReview: 0 rounds — bogus")
    assert "invalid 'Review:' trailer" in _run_land(work).stderr

    # 3. Review: none refused on high-risk tooling (tools/).
    (work / "tools" / "extra.py").write_text("X = 1\n", encoding="utf-8")
    _git(work, "add", "tools/extra.py")
    _git(work, "commit", "--amend", "-qm", "touch tools\n\nReview: none — trivial")
    r_hr = _run_land(work)
    assert r_hr.returncode == ci_lib.EXIT_FAIL
    assert "'Review: none' is forbidden when touching high-risk paths" in r_hr.stderr
    _git(work, "reset", "--hard", "-q", "main")

    # 4. Review: none refused when renaming or deleting a test file.
    _git(work, "mv", "tests/test_ok.py", "tests/test_renamed.py")
    _git(work, "commit", "-qm", "rename test\n\nReview: none — rename only")
    r_rename = _run_land(work)
    assert r_rename.returncode == ci_lib.EXIT_FAIL
    assert "deleting, moving, or renaming test file" in r_rename.stderr
    _git(work, "reset", "--hard", "-q", "main")

    # 5. Adding a new REQ- ID requires Scope-Review.
    demo_req_1 = "REQ" + "-demo-001"
    demo_req_2 = "REQ" + "-demo-002"
    spec = work / "openspec" / "specs" / "demo" / "spec.md"
    orig_spec = spec.read_text(encoding="utf-8")
    spec.write_text(
        orig_spec
        + "\n### Requirement: Added\nMust add.\n\n"
        + f"ID: {demo_req_2}\nSource: README.md\nScope: v1-mandatory\n\n"
        + "#### Scenario: S\n- **WHEN** x\n- **THEN** y\n",
        encoding="utf-8",
    )
    _git(work, "add", str(spec))
    _git(work, "commit", "-qm", "add req\n\nReview: 1 round — checked")
    r_scope = _run_land(work)
    assert r_scope.returncode == ci_lib.EXIT_FAIL
    assert "Scope-Review:" in r_scope.stderr
    assert demo_req_2 in r_scope.stderr

    # Providing Scope-Review passes trailer validation (tested with --no-push).
    _git(
        work,
        "commit",
        "--amend",
        "-qm",
        "add req\n\nReview: 1 round — checked\nScope-Review: checked overlap and cost",
    )
    r_scope_ok = _run_land(work, "--no-push")
    assert r_scope_ok.returncode == ci_lib.EXIT_PASS, r_scope_ok.stderr

    # 6. Removing an existing REQ- ID requires Removes-Requirements naming it.
    _git(work, "reset", "--hard", "-q", "main")
    spec.write_text("# Demo\n\n## Purpose\nEmpty.\n\n## Requirements\n", encoding="utf-8")
    _git(work, "add", str(spec))
    _git(work, "commit", "-qm", "remove req\n\nReview: 1 round — cleanup")
    r_rem = _run_land(work)
    assert r_rem.returncode == ci_lib.EXIT_FAIL
    assert "Removes-Requirements:" in r_rem.stderr
    assert demo_req_1 in r_rem.stderr

    _git(
        work,
        "commit",
        "--amend",
        "-qm",
        f"remove req\n\nReview: 1 round — cleanup\nRemoves-Requirements: {demo_req_1}",
    )
    r_rem_ok = _run_land(work, "--no-push")
    assert r_rem_ok.returncode == ci_lib.EXIT_PASS, r_rem_ok.stderr


# --- Rebase conflict, multi-commit squash, and FETCH_HEAD preservation ---


def test_req_agentic_ci_004_rebase_conflict_leaves_branch_untouched(tmp_path: Path) -> None:
    remote, work, peer = _setup_remote_and_clone(tmp_path)

    # Peer advances main on README.md.
    (peer / "README.md").write_text("# Peer Change\n", encoding="utf-8")
    _git(peer, "add", "README.md")
    _git(peer, "commit", "-qm", "peer edit\n\nReview: none — doc")
    _git(peer, "push", "-q", "origin", "main")
    remote_tip = _git(remote, "rev-parse", "main")

    # Local branch edits the same line in README.md.
    (work / "README.md").write_text("# Local Conflicting Change\n", encoding="utf-8")
    _git(work, "add", "README.md")
    _git(work, "commit", "-qm", "local edit\n\nReview: none — doc")
    mine_before = _git(work, "rev-parse", "HEAD")

    r = _run_land(work)
    assert r.returncode == ci_lib.EXIT_FAIL
    assert "rebase" in r.stderr.lower()
    assert _git(work, "rev-parse", "HEAD") == mine_before
    assert not ci_lib.git_status_dirty(work)
    assert _git(remote, "rev-parse", "main") == remote_tip


def test_req_agentic_ci_004_squashes_multi_commit_branch_and_preserves_fetch_head(
    tmp_path: Path,
) -> None:
    remote, work, _peer = _setup_remote_and_clone(tmp_path)
    base_tip = _git(remote, "rev-parse", "main")

    # Sentinel FETCH_HEAD that land must never overwrite.
    fetch_head = work / ".git" / "FETCH_HEAD"
    sentinel = "0" * 40 + "\tnot-for-merge\tbranch 'sentinel'\n"
    fetch_head.write_text(sentinel, encoding="utf-8")

    # Create 3 commits on feat/work with distinct tip author/body/trailers.
    (work / "a.txt").write_text("one\n", encoding="utf-8")
    _git(work, "add", "a.txt")
    _git(work, "commit", "-qm", "feat: first step")

    (work / "b.txt").write_text("two\n", encoding="utf-8")
    _git(work, "add", "b.txt")
    _git(work, "commit", "-qm", "feat: second step")

    (work / "c.txt").write_text("three\n", encoding="utf-8")
    _git(work, "add", "c.txt")
    _git(
        work,
        "commit",
        "-qm",
        "feat: final tip subject\n\nDetailed tip body.\n\nReview: none — doc-like text files",
        extra_env={
            "GIT_AUTHOR_NAME": "Tip Author",
            "GIT_AUTHOR_EMAIL": "tip@example.invalid",
        },
    )

    r = _run_land(
        work,
        env_overrides={
            "GIT_DIR": str(tmp_path / "wrong.git"),
            "GIT_WORK_TREE": str(tmp_path),
        },
    )
    assert r.returncode == ci_lib.EXIT_PASS, f"stdout={r.stdout}\nstderr={r.stderr}"
    assert "LAND_SUMMARY: status=LANDED" in r.stdout

    # FETCH_HEAD must remain untouched!
    assert fetch_head.read_text(encoding="utf-8") == sentinel

    # Exactly ONE commit landed on top of base_tip.
    new_tip = _git(remote, "rev-parse", "main")
    assert _git(work, "rev-list", "--count", f"{base_tip}..{new_tip}") == "1"
    assert _git(work, "rev-parse", "HEAD") == new_tip

    # Tip metadata, body, trailers, and Earlier commits summary are all preserved.
    assert _git(work, "log", "-1", "--format=%an", new_tip) == "Tip Author"
    assert _git(work, "log", "-1", "--format=%ae", new_tip) == "tip@example.invalid"
    msg = _git(work, "log", "-1", "--format=%B", new_tip)
    assert msg.startswith("feat: final tip subject")
    assert "Detailed tip body." in msg
    assert "Earlier commits:\n- feat: first step\n- feat: second step" in msg
    trailers = ci_lib.parse_trailers(msg)
    assert trailers.get("Review") == ["none — doc-like text files"]


# --- Anti-no-op gate verification ---


def test_req_agentic_ci_004_rejects_noop_gate_committed_in_branch(tmp_path: Path) -> None:
    remote, work, _peer = _setup_remote_and_clone(tmp_path)
    base_tip = _git(remote, "rev-parse", "main")

    # Replace committed tools/gate with a no-op script that simply exits 0.
    gate_path = work / "tools" / "gate"
    gate_path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    os.chmod(gate_path, 0o755)
    _git(work, "add", "tools/gate")
    _git(work, "commit", "-qm", "noop gate\n\nReview: 1 round — testing rejection")

    r = _run_land(work)
    assert r.returncode == ci_lib.EXIT_FAIL
    assert "missing GATE_SUMMARY" in r.stderr or "gate-pass" in r.stderr
    assert _git(remote, "rev-parse", "main") == base_tip


# --- Concurrent landings queue on non-inheritable OS flock ---


def test_req_agentic_ci_004_concurrent_landings_queue_on_non_inheritable_flock(
    tmp_path: Path,
) -> None:
    entered_fifo = tmp_path / "entered.fifo"
    release_fifo = tmp_path / "release.fifo"
    fd_check_file = tmp_path / "fd_check.txt"
    os.mkfifo(entered_fifo)
    os.mkfifo(release_fifo)

    # Gate checks FD_CLOEXEC (no inherited lock FD in /proc/self/fd) and pauses on FIFO for wt1.
    hook_body = (
        "    import os\n"
        "    if os.environ.get('SYNC_ROLE') == 'first':\n"
        "        leaked = []\n"
        "        proc_fd = Path('/proc/self/fd')\n"
        "        if proc_fd.is_dir():\n"
        "            for entry in proc_fd.iterdir():\n"
        "                try:\n"
        "                    target = os.readlink(entry)\n"
        "                except OSError:\n"
        "                    continue\n"
        "                if 'agentic-ci-land.lock' in target:\n"
        "                    leaked.append(target)\n"
        "        verdict = 'LEAK:' + ','.join(leaked) if leaked else 'CLEAN'\n"
        f"        Path({str(fd_check_file)!r}).write_text(verdict)\n"
        f"        with open({str(entered_fifo)!r}, 'w') as fh:\n"
        "            fh.write('entered\\n')\n"
        f"        with open({str(release_fifo)!r}, 'r') as fh:\n"
        "            fh.read()\n"
    )
    remote, wt1, _peer = _setup_remote_and_clone(
        tmp_path, {"tools/gate": _fast_passing_gate_script(hook_body)}
    )
    _git(wt1, "checkout", "-qB", "feat/one", "main")

    # Create second linked worktree sharing the SAME <git-common-dir>.
    wt2 = tmp_path / "wt2"
    _git(wt1, "worktree", "add", "-q", "-b", "feat/two", str(wt2), "main")

    (wt1 / "one.txt").write_text("one\n", encoding="utf-8")
    _git(wt1, "add", "one.txt")
    _git(wt1, "commit", "-qm", "land one\n\nReview: none — text")

    (wt2 / "two.txt").write_text("two\n", encoding="utf-8")
    _git(wt2, "add", "two.txt")
    _git(wt2, "commit", "-qm", "land two\n\nReview: none — text")

    env1 = dict(os.environ)
    env1.update({"SYNC_ROLE": "first", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@e"})
    env2 = dict(os.environ)
    env2.update({"SYNC_ROLE": "second", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@e"})

    p1 = subprocess.Popen(
        [str(TOOLS_SRC / "land"), "--repo", str(wt1)],
        cwd=str(wt1),
        env=env1,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    # Wait deterministically (via FIFO, no sleep) until p1 holds flock and enters its gate.
    with entered_fifo.open("r", encoding="utf-8") as fh:
        assert fh.read().strip() == "entered"

    # Verify non-inheritable flock: gate process did NOT inherit agentic-ci-land.lock FD.
    assert fd_check_file.read_text(encoding="utf-8") == "CLEAN"

    # Confirm lock is genuinely held right now, then launch p2 which must queue on flock.
    lock_path = ci_lib.git_common_dir(wt1) / "agentic-ci-land.lock"
    probe_lock = ci_lib.NonInheritableFileLock(lock_path, shared=False, blocking=False)
    assert probe_lock.acquire() is False

    p2 = subprocess.Popen(
        [str(TOOLS_SRC / "land"), "--repo", str(wt2)],
        cwd=str(wt2),
        env=env2,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    # Release p1 so p1 finishes and releases flock, unblocking p2 cleanly.
    with release_fifo.open("w", encoding="utf-8") as fh:
        fh.write("go\n")

    out1, err1 = p1.communicate(timeout=30)
    out2, err2 = p2.communicate(timeout=30)
    assert p1.returncode == ci_lib.EXIT_PASS, f"p1 failed:\n{out1}\n{err1}"
    assert p2.returncode == ci_lib.EXIT_PASS, f"p2 failed:\n{out2}\n{err2}"
    assert "lock_wait_s=" in out2 and "gate_s=" in out2

    # Both commits landed sequentially onto main.
    final_tip = _git(remote, "rev-parse", "main")
    tree_files = _git(wt1, "ls-tree", "-r", "--name-only", final_tip)
    assert "one.txt" in tree_files and "two.txt" in tree_files


# --- Push retries, immediate non-move push failure, and branch moving during landing ---


def test_req_agentic_ci_004_retries_when_main_advances_and_stops_after_5_moves(
    tmp_path: Path,
) -> None:
    # Case A: remote advances ONCE during gate -> attempt 2 combines and pushes cleanly.
    counter_a = tmp_path / "count_a.txt"
    peer_path_placeholder = tmp_path / "case_a" / "peer"
    advance_once_body = (
        f"    cfile = Path({str(counter_a)!r})\n"
        "    n = int(cfile.read_text()) if cfile.exists() else 0\n"
        "    cfile.write_text(str(n + 1))\n"
        "    if n == 0:\n"
        f"        peer_dir = Path({str(peer_path_placeholder)!r})\n"
        "        (peer_dir / 'peer_once.txt').write_text('from peer\\n')\n"
        "        ci_lib.run_git(peer_dir, ['add', 'peer_once.txt'])\n"
        "        ci_lib.run_git(peer_dir, ['commit', '-qm', 'peer move'], "
        "env_extra={'GIT_AUTHOR_NAME':'p','GIT_AUTHOR_EMAIL':'p@e',"
        "'GIT_COMMITTER_NAME':'p','GIT_COMMITTER_EMAIL':'p@e'})\n"
        "        ci_lib.run_git(peer_dir, ['push', '-q', 'origin', 'main'])\n"
    )
    case_a = tmp_path / "case_a"
    case_a.mkdir()
    remote_a, work_a, _peer_a = _setup_remote_and_clone(case_a)
    _git(work_a, "checkout", "-q", "main")
    (work_a / "tools" / "gate").write_text(
        _fast_passing_gate_script(advance_once_body), encoding="utf-8"
    )
    os.chmod(work_a / "tools" / "gate", 0o755)
    _git(work_a, "add", "tools/gate")
    _git(work_a, "commit", "-qm", "advance-once gate\n\nReview: 1 round — fixture")
    _git(work_a, "push", "-q", "origin", "main")
    _git(peer_path_placeholder, "pull", "-q", "origin", "main")
    _git(work_a, "checkout", "-qB", "feat/a", "main")

    (work_a / "mine_a.txt").write_text("mine\n", encoding="utf-8")
    _git(work_a, "add", "mine_a.txt")
    _git(work_a, "commit", "-qm", "my change\n\nReview: none — text")

    ra = _run_land(work_a)
    assert ra.returncode == ci_lib.EXIT_PASS, f"{ra.stdout}\n{ra.stderr}"
    assert "attempts=2" in ra.stdout
    tip_a = _git(remote_a, "rev-parse", "main")
    files_a = _git(work_a, "ls-tree", "-r", "--name-only", tip_a)
    assert "mine_a.txt" in files_a and "peer_once.txt" in files_a

    # Case B: remote advances on EVERY attempt -> stops cleanly after 5 attempts.
    counter_b = tmp_path / "count_b.txt"
    peer_b_path = tmp_path / "case_b" / "peer"
    advance_always_body = (
        f"    cfile = Path({str(counter_b)!r})\n"
        "    n = int(cfile.read_text()) if cfile.exists() else 0\n"
        "    cfile.write_text(str(n + 1))\n"
        f"    peer_dir = Path({str(peer_b_path)!r})\n"
        "    (peer_dir / f'peer_{n}.txt').write_text(str(n))\n"
        "    ci_lib.run_git(peer_dir, ['add', f'peer_{n}.txt'])\n"
        "    ci_lib.run_git(peer_dir, ['commit', '-qm', f'peer {n}'], "
        "env_extra={'GIT_AUTHOR_NAME':'p','GIT_AUTHOR_EMAIL':'p@e',"
        "'GIT_COMMITTER_NAME':'p','GIT_COMMITTER_EMAIL':'p@e'})\n"
        "    ci_lib.run_git(peer_dir, ['push', '-q', 'origin', 'main'])\n"
    )
    case_b = tmp_path / "case_b"
    case_b.mkdir()
    _remote_b, work_b, _peer_b = _setup_remote_and_clone(case_b)
    _git(work_b, "checkout", "-q", "main")
    (work_b / "tools" / "gate").write_text(
        _fast_passing_gate_script(advance_always_body), encoding="utf-8"
    )
    os.chmod(work_b / "tools" / "gate", 0o755)
    _git(work_b, "add", "tools/gate")
    _git(work_b, "commit", "-qm", "advance-always gate\n\nReview: 1 round — fixture")
    _git(work_b, "push", "-q", "origin", "main")
    _git(peer_b_path, "pull", "-q", "origin", "main")
    _git(work_b, "checkout", "-qB", "feat/b", "main")

    (work_b / "mine_b.txt").write_text("mine\n", encoding="utf-8")
    _git(work_b, "add", "mine_b.txt")
    _git(work_b, "commit", "-qm", "my change\n\nReview: none — text")
    mine_b = _git(work_b, "rev-parse", "HEAD")

    rb = _run_land(work_b)
    assert rb.returncode == ci_lib.EXIT_FAIL
    assert "moved 5 times" in rb.stderr
    assert int(counter_b.read_text(encoding="utf-8")) == 5
    assert _git(work_b, "rev-parse", "HEAD") == mine_b


def test_req_agentic_ci_004_push_rejection_without_remote_move_fails_immediately(
    tmp_path: Path,
) -> None:
    counter = tmp_path / "attempts.txt"
    count_body = (
        f"    cfile = Path({str(counter)!r})\n"
        "    n = int(cfile.read_text()) if cfile.exists() else 0\n"
        "    cfile.write_text(str(n + 1))\n"
    )
    remote, work, _peer = _setup_remote_and_clone(tmp_path)
    _git(work, "checkout", "-q", "main")
    (work / "tools" / "gate").write_text(_fast_passing_gate_script(count_body), encoding="utf-8")
    os.chmod(work / "tools" / "gate", 0o755)
    _git(work, "add", "tools/gate")
    _git(work, "commit", "-qm", "count gate\n\nReview: 1 round — fixture")
    _git(work, "push", "-q", "origin", "main")
    _git(work, "checkout", "-qB", "feat/reject", "main")

    # Install a pre-receive hook on bare remote that always rejects pushes.
    hook = remote / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho 'policy denied push' >&2\nexit 1\n", encoding="utf-8")
    os.chmod(hook, 0o755)

    (work / "x.txt").write_text("x\n", encoding="utf-8")
    _git(work, "add", "x.txt")
    _git(work, "commit", "-qm", "change\n\nReview: none — text")

    r = _run_land(work)
    assert r.returncode == ci_lib.EXIT_FAIL
    assert "did not move" in r.stderr
    assert "policy denied push" in r.stderr
    # Must fail immediately on attempt 1 without retrying!
    assert int(counter.read_text(encoding="utf-8")) == 1


def test_req_agentic_ci_004_caller_branch_gaining_commit_prints_rebase_onto_command(
    tmp_path: Path,
) -> None:
    remote, work, _peer = _setup_remote_and_clone(tmp_path)

    # During gate execution, simulate the caller adding another commit on feat/moving.
    add_commit_body = (
        "    if not (a.repo / 'extra_during_land.txt').exists():\n"
        "        (a.repo / 'extra_during_land.txt').write_text('newer commit\\n')\n"
        "        ci_lib.run_git(a.repo, ['add', 'extra_during_land.txt'])\n"
        "        ci_lib.run_git(a.repo, ['commit', '-qm', 'newer local commit'], "
        "env_extra={'GIT_AUTHOR_NAME':'u','GIT_AUTHOR_EMAIL':'u@e',"
        "'GIT_COMMITTER_NAME':'u','GIT_COMMITTER_EMAIL':'u@e'})\n"
    )
    _git(work, "checkout", "-q", "main")
    (work / "tools" / "gate").write_text(
        _fast_passing_gate_script(add_commit_body), encoding="utf-8"
    )
    os.chmod(work / "tools" / "gate", 0o755)
    _git(work, "add", "tools/gate")
    _git(work, "commit", "-qm", "moving branch gate\n\nReview: 1 round — fixture")
    _git(work, "push", "-q", "origin", "main")
    _git(work, "checkout", "-qB", "feat/moving", "main")

    (work / "landed.txt").write_text("v1\n", encoding="utf-8")
    _git(work, "add", "landed.txt")
    _git(work, "commit", "-qm", "initial change\n\nReview: none — text")
    mine_sha = _git(work, "rev-parse", "HEAD")

    r = _run_land(work)
    assert r.returncode == ci_lib.EXIT_PASS, f"{r.stdout}\n{r.stderr}"
    landed_sha = _git(remote, "rev-parse", "main")
    # Local branch must remain untouched at the newer commit, NOT reset to landed_sha.
    local_head = _git(work, "rev-parse", "HEAD")
    assert local_head != landed_sha
    assert (work / "extra_during_land.txt").is_file()
    # Output must print the exact `git rebase --onto <landed> <mine> <branch>` command.
    expected_cmd = f"git rebase --onto {landed_sha} {mine_sha} feat/moving"
    assert re.search(re.escape(expected_cmd), r.stdout), f"missing rebase guidance:\n{r.stdout}"


def test_req_agentic_ci_004_worktree_switched_branch_during_gate_is_never_clobbered(
    tmp_path: Path,
) -> None:
    """Verify Finding #5: switching HEAD to another branch during gate never runs reset --hard."""
    remote, work, _peer = _setup_remote_and_clone(tmp_path)

    switch_body = (
        "    if ci_lib.git_text(a.repo, ['symbolic-ref', '--short', 'HEAD']) == 'feat/orig':\n"
        "        ci_lib.run_git(a.repo, ['checkout', '-q', 'other/branch'])\n"
    )
    _git(work, "checkout", "-q", "main")
    (work / "tools" / "gate").write_text(_fast_passing_gate_script(switch_body), encoding="utf-8")
    os.chmod(work / "tools" / "gate", 0o755)
    _git(work, "add", "tools/gate")
    _git(work, "commit", "-qm", "switch branch gate\n\nReview: 1 round — fixture")
    _git(work, "push", "-q", "origin", "main")

    # Create unrelated branch with distinct content.
    _git(work, "checkout", "-qB", "other/branch", "main")
    (work / "other_work.txt").write_text("precious other branch\n", encoding="utf-8")
    _git(work, "add", "other_work.txt")
    _git(work, "commit", "-qm", "other branch work\n\nReview: none — text")
    other_sha = _git(work, "rev-parse", "HEAD")

    # Now create feat/orig from main and land it while gate switches checkout to other/branch.
    _git(work, "checkout", "-qB", "feat/orig", "main")
    (work / "orig.txt").write_text("orig\n", encoding="utf-8")
    _git(work, "add", "orig.txt")
    _git(work, "commit", "-qm", "orig change\n\nReview: none — text")

    r = _run_land(work)
    assert r.returncode == ci_lib.EXIT_PASS, f"{r.stdout}\n{r.stderr}"
    landed_sha = _git(remote, "rev-parse", "main")
    # HEAD MUST remain on other/branch at other_sha, untouched!
    assert _git(work, "symbolic-ref", "--short", "HEAD") == "other/branch"
    assert _git(work, "rev-parse", "HEAD") == other_sha
    assert (work / "other_work.txt").read_text(encoding="utf-8") == "precious other branch\n"
    # Meanwhile refs/heads/feat/orig was cleanly updated to landed_sha.
    assert _git(work, "rev-parse", "refs/heads/feat/orig") == landed_sha
    assert "without touching current checkout" in r.stdout


def test_req_agentic_ci_004_rejects_fake_summary_fast_scope_and_missing_manifest(
    tmp_path: Path,
) -> None:
    """Verify Finding #7: fake PASS summary without marker, fast-scope marker, missing manifest."""
    # 1. Fake gate prints valid GATE_SUMMARY: status=PASS WITHOUT writing gate-pass marker.
    fake_summary_gate = (
        "#!/usr/bin/env python3\n"
        "import argparse, sys\n"
        "sys.dont_write_bytecode = True\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, str(Path(__file__).resolve().parent.parent))\n"
        "from tools import ci_lib\n"
        "p = argparse.ArgumentParser()\n"
        "p.add_argument('--repo', type=Path, required=True)\n"
        "p.add_argument('--venv', type=Path, default=None)\n"
        "p.add_argument('--web-node-modules', type=Path, default=None)\n"
        "p.add_argument('commit')\n"
        "a = p.parse_args()\n"
        "sha = ci_lib.git_text(a.repo, ['rev-parse', '--verify', f'{a.commit}^{{commit}}'])\n"
        "tree = ci_lib.git_text(a.repo, ['rev-parse', '--verify', f'{sha}^{{tree}}'])\n"
        "print(ci_lib.format_gate_summary(status='PASS', commit=sha, tree=tree, "
        "checks=1, tests=1, failed=0, cached=0, duration_s=0.01))\n"
    )
    c1 = tmp_path / "c1"
    c1.mkdir()
    remote1, work1, _ = _setup_remote_and_clone(c1)
    base1 = _git(remote1, "rev-parse", "main")
    (work1 / "tools" / "gate").write_text(fake_summary_gate, encoding="utf-8")
    os.chmod(work1 / "tools" / "gate", 0o755)
    _git(work1, "add", "tools/gate")
    _git(work1, "commit", "-qm", "fake summary\n\nReview: 1 round — test")
    r1 = _run_land(work1)
    assert r1.returncode == ci_lib.EXIT_FAIL
    assert "full-scope gate-pass marker" in r1.stderr
    assert _git(remote1, "rev-parse", "main") == base1

    # 2. Gate writes a fast-scope marker (scope='fast') -> rejected by land!
    fast_scope_gate = _fast_passing_gate_script().replace("'scope': 'all'", "'scope': 'fast'")
    c2 = tmp_path / "c2"
    c2.mkdir()
    remote2, work2, _ = _setup_remote_and_clone(c2)
    base2 = _git(remote2, "rev-parse", "main")
    (work2 / "tools" / "gate").write_text(fast_scope_gate, encoding="utf-8")
    os.chmod(work2 / "tools" / "gate", 0o755)
    _git(work2, "add", "tools/gate")
    _git(work2, "commit", "-qm", "fast scope\n\nReview: 1 round — test")
    r2 = _run_land(work2)
    assert r2.returncode == ci_lib.EXIT_FAIL
    assert "full-scope gate-pass marker" in r2.stderr
    assert _git(remote2, "rev-parse", "main") == base2

    # 3. Removing tools/host-tools.json fails closed inside land!
    c3 = tmp_path / "c3"
    c3.mkdir()
    remote3, work3, _ = _setup_remote_and_clone(c3)
    base3 = _git(remote3, "rev-parse", "main")
    _git(work3, "rm", "-q", "tools/host-tools.json")
    _git(work3, "commit", "-qm", "drop manifest\n\nReview: 1 round — test")
    r3 = _run_land(work3)
    assert r3.returncode == ci_lib.EXIT_FAIL
    assert "tools/host-tools.json" in r3.stderr
    assert _git(remote3, "rev-parse", "main") == base3


def test_req_agentic_ci_004_deleted_test_colocated_test_high_risk_folded_trailers_and_post_rebase(
    tmp_path: Path,
) -> None:
    """Verify Findings #10, #11, #15: deleted/co-located tests, high-risk, folded trailers."""
    remote, work, peer = _setup_remote_and_clone(
        tmp_path,
        {
            "tests/test_extra.py": "def test_extra():\n    assert True\n",
            "web/src/widget.test.ts": "export const t = 1;\n",
        },
    )

    # 1. Review: none refused when deleting a test file.
    _git(work, "rm", "-q", "tests/test_extra.py")
    _git(work, "commit", "-qm", "delete test\n\nReview: none — cleanup")
    r_del = _run_land(work)
    assert r_del.returncode == ci_lib.EXIT_FAIL
    assert "deleting, moving, or renaming test file" in r_del.stderr
    _git(work, "reset", "--hard", "-q", "main")

    # 2. Review: none refused when deleting a co-located web test file.
    _git(work, "rm", "-q", "web/src/widget.test.ts")
    _git(work, "commit", "-qm", "delete colocated\n\nReview: none — cleanup")
    r_coloc = _run_land(work)
    assert r_coloc.returncode == ci_lib.EXIT_FAIL
    assert "deleting, moving, or renaming test file" in r_coloc.stderr
    _git(work, "reset", "--hard", "-q", "main")

    # 3. Review: none refused on expanded high-risk paths (scripts/, src/main/ outside
    #    home_products, docker/postgres/Dockerfile, config/dependency_policy.json).
    for hr_path in (
        "scripts/foo.py",
        "src/main/public_export/service.py",
        "src/main/services/foo.py",
        "src/main/alembic/env.py",
        "docker/postgres/Dockerfile",
        "config/dependency_policy.json",
    ):
        _write_files(work, {hr_path: "X = 1\n"})
        _git(work, "add", hr_path)
        _git(work, "commit", "-qm", f"edit {hr_path}\n\nReview: none — minor")
        r_hr = _run_land(work)
        assert r_hr.returncode == ci_lib.EXIT_FAIL
        assert "high-risk paths" in r_hr.stderr
        _git(work, "reset", "--hard", "-q", "main")

    # 4. Folded multi-line trailers stay at the end of squashed message (after Earlier commits:).
    folded_tip = (
        "feat: folded trailer tip\n\n"
        "Body paragraph.\n\n"
        "Review: 1 round — checked\n"
        "  continued on folded line\n"
        "Scope-Review: verified scope\n"
        "  with details\n"
    )
    squashed = ci_lib.build_squashed_message(folded_tip, ["step one", "step two"])
    idx_earlier = squashed.index("Earlier commits:")
    idx_review = squashed.index("Review: 1 round")
    assert idx_earlier < idx_review
    parsed = ci_lib.parse_trailers(squashed)
    assert "continued on folded line" in parsed["Review"][0]
    assert "with details" in parsed["Scope-Review"][0]

    # 5. Post-rebase trailer check fires even when pre-rebase passed cleanly!
    # M0 has demo_req_1 in spec.md. Branch copies demo_req_1 into copy.md with no Scope-Review
    # (pre-rebase M0..mine sees added=set(), so pre-rebase PASSES). Meanwhile peer removes
    # demo_req_1 on main (M1). After rebase onto M1, candidate adds demo_req_1 relative to M1,
    # so the POST-REBASE check MUST fail requiring Scope-Review!
    demo_req_1 = "REQ" + "-demo-001"
    _git(work, "checkout", "-qB", "feat/post-rebase-req", "main")
    (work / "openspec" / "specs" / "demo" / "copy.md").write_text(
        "# Copy\n\n### Requirement: Copied\nMust hold.\n\n"
        f"ID: {demo_req_1}\nSource: README.md\nScope: v1-mandatory\n",
        encoding="utf-8",
    )
    _git(work, "add", "openspec/specs/demo/copy.md")
    _git(work, "commit", "-qm", "copy req without scope review\n\nReview: 1 round — copy")

    # Peer removes demo_req_1 from spec.md on main.
    (peer / "openspec" / "specs" / "demo" / "spec.md").write_text(
        "# Demo\n\n## Purpose\nEmpty.\n\n## Requirements\n", encoding="utf-8"
    )
    _git(peer, "add", "openspec/specs/demo/spec.md")
    _git(
        peer,
        "commit",
        "-qm",
        f"remove req1 on main\n\nReview: 1 round — peer\nRemoves-Requirements: {demo_req_1}",
    )
    _git(peer, "push", "-q", "origin", "main")

    r_post = _run_land(work)
    assert r_post.returncode == ci_lib.EXIT_FAIL
    assert "failed after rebase" in r_post.stderr
    assert "Scope-Review:" in r_post.stderr
    assert demo_req_1 in r_post.stderr
    assert _git(remote, "rev-parse", "main") == _git(peer, "rev-parse", "HEAD")
