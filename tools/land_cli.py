#!/usr/bin/env python3
"""Single-route landing command for property-agent.

Enforces pre-flight hygiene, governance trailers, clone-local non-inheritable
OS file locking, private-ref integration with squash, committed-object
full-scope gate execution + pass-marker verification, bounded fast-forward push
retries, and safe post-push branch updates. Never publishes the public site.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from tools.ci_lib import (  # noqa: E402
    DEFAULT_PER_FILE_TIMEOUT_S,
    EXIT_FAIL,
    EXIT_PASS,
    EXIT_PREREQ,
    CacheStore,
    GateFailureError,
    HostPrereqError,
    NonInheritableFileLock,
    build_curated_tool_path,
    build_squashed_message,
    clean_git_env,
    compute_gate_cache_digest,
    compute_runtime_tools_digest,
    extract_git_subdir,
    find_chromium_binaries,
    git_common_dir,
    git_repo_root,
    git_status_dirty,
    git_text,
    git_worktrees,
    parse_and_verify_gate_summary,
    run_git,
    validate_governance_trailers,
)

MAX_LAND_ATTEMPTS = 5


def _sanitize_ref_component(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._") or "default"


def _locate_venv(repo: Path, explicit_venv: Path | None) -> Path | None:
    candidates: list[Path] = []
    if explicit_venv is not None:
        candidates.append(explicit_venv.resolve())
    else:
        candidates.append((repo / ".venv").resolve())
        for wt in git_worktrees(repo):
            cand = (wt / ".venv").resolve()
            if cand not in candidates:
                candidates.append(cand)
    for cand in candidates:
        if (cand / "bin" / "python").is_file():
            return cand
    return None


def _resolve_playwright_browsers_path() -> Path | None:
    explicit = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if explicit:
        candidate = Path(explicit).expanduser().resolve()
        return candidate if candidate.is_dir() else None
    default = Path(os.environ.get("HOME") or Path.home()).resolve() / ".cache" / "ms-playwright"
    return default if default.is_dir() else None


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Single-route landing command")
    parser.add_argument("--remote", default="origin", help="Remote name (default: origin)")
    parser.add_argument("--branch", default="main", help="Landing branch (default: main)")
    parser.add_argument(
        "--no-push",
        action="store_true",
        help="Integrate and gate without pushing or updating local branch",
    )
    parser.add_argument(
        "--repo",
        type=Path,
        default=None,
        help="Repository root (default: resolved from current working directory)",
    )
    parser.add_argument(
        "--venv",
        type=Path,
        default=None,
        help="Optional explicit Python virtualenv path passed through to gate",
    )
    parser.add_argument(
        "--web-node-modules",
        type=Path,
        default=None,
        help="Optional explicit web/node_modules path passed through to gate",
    )
    return parser.parse_args(argv)


def _fetch_private_base(repo: Path, remote: str, branch: str, private_ref: str) -> str:
    run_git(
        repo,
        [
            "fetch",
            "--quiet",
            "--no-write-fetch-head",
            remote,
            f"+refs/heads/{branch}:{private_ref}",
        ],
    )
    return git_text(repo, ["rev-parse", "--verify", private_ref])


def _integrate_and_squash(repo: Path, base_sha: str, mine: str) -> tuple[str, str]:
    """Rebase ``mine`` onto ``base_sha`` in a detached worktree and squash to one commit."""
    work = Path(tempfile.mkdtemp(prefix="agentic-ci-land-work-")).resolve()
    wt_dir = work / "tree"
    try:
        run_git(repo, ["worktree", "add", "--detach", "--quiet", str(wt_dir), mine])
        rebase_proc = run_git(wt_dir, ["rebase", "--quiet", base_sha], check=False)
        if rebase_proc.returncode != 0:
            run_git(wt_dir, ["rebase", "--abort"], check=False)
            detail = (
                rebase_proc.stderr.decode("utf-8", errors="replace").strip()
                or rebase_proc.stdout.decode("utf-8", errors="replace").strip()
                or "rebase conflict"
            )
            raise GateFailureError(f"rebase onto {base_sha[:12]} failed: {detail}")

        rebased_tip = git_text(wt_dir, ["rev-parse", "--verify", "HEAD"])
        rebased_tree = git_text(wt_dir, ["rev-parse", "--verify", "HEAD^{tree}"])
        rev_list_raw = git_text(wt_dir, ["rev-list", "--reverse", f"{base_sha}..{rebased_tip}"])
        commits = [c for c in rev_list_raw.splitlines() if c.strip()]
        if not commits:
            raise GateFailureError("nothing to land after rebasing onto landing branch")

        if len(commits) == 1:
            return rebased_tip, rebased_tree

        earlier = commits[:-1]
        tip = commits[-1]
        earlier_subjects = [
            git_text(wt_dir, ["log", "-1", "--format=%s", commit_sha]) for commit_sha in earlier
        ]
        tip_message = run_git(wt_dir, ["log", "-1", "--format=%B", tip]).stdout.decode(
            "utf-8", errors="replace"
        )
        author_name = git_text(wt_dir, ["log", "-1", "--format=%an", tip])
        author_email = git_text(wt_dir, ["log", "-1", "--format=%ae", tip])
        author_date = git_text(wt_dir, ["log", "-1", "--format=%aI", tip])
        squashed_msg = build_squashed_message(tip_message, earlier_subjects)

        squashed_sha = (
            run_git(
                wt_dir,
                ["commit-tree", rebased_tree, "-p", base_sha],
                input_bytes=squashed_msg.encode("utf-8"),
                env_extra={
                    "GIT_AUTHOR_NAME": author_name,
                    "GIT_AUTHOR_EMAIL": author_email,
                    "GIT_AUTHOR_DATE": author_date,
                },
            )
            .stdout.decode("utf-8", errors="replace")
            .strip()
        )
        return squashed_sha, rebased_tree
    finally:
        run_git(repo, ["worktree", "remove", "--force", str(wt_dir)], check=False)
        shutil.rmtree(work, ignore_errors=True)


def _run_committed_gate(
    repo: Path,
    common_dir: Path,
    candidate_sha: str,
    candidate_tree: str,
    *,
    venv: Path | None,
    web_node_modules: Path | None,
) -> tuple[int, float, str]:
    """Extract ``tools/`` from ``candidate_sha``'s git objects, run gate, verify summary+marker."""
    extract_root = Path(tempfile.mkdtemp(prefix="agentic-ci-land-gate-")).resolve()
    try:
        try:
            extract_git_subdir(repo, candidate_sha, "tools", extract_root)
        except (GateFailureError, subprocess.CalledProcessError) as exc:
            raise GateFailureError(
                f"candidate commit {candidate_sha[:12]} does not contain tools/: {exc}"
            ) from exc

        gate_script = extract_root / "tools" / "gate"
        if not gate_script.is_file():
            raise GateFailureError(
                f"candidate commit {candidate_sha[:12]} is missing tools/gate"
            )
        if not os.access(gate_script, os.X_OK):
            raise GateFailureError(
                f"committed tools/gate in {candidate_sha[:12]} is not executable"
            )

        manifest_file = extract_root / "tools" / "host-tools.json"
        if not manifest_file.is_file():
            raise GateFailureError(
                f"candidate commit {candidate_sha[:12]} is missing required tools/host-tools.json"
            )

        probe_dir = extract_root / "_probe_bin"
        try:
            curated = build_curated_tool_path(manifest_file, probe_dir)
        except HostPrereqError as exc:
            return EXIT_PREREQ, 0.0, f"PREREQ: {exc}"

        has_web = (
            run_git(
                repo, ["cat-file", "-e", f"{candidate_sha}:web/package.json"], check=False
            ).returncode
            == 0
        )
        located_venv = _locate_venv(repo, venv)
        pw_path: Path | None = None
        if has_web:
            pw_path = _resolve_playwright_browsers_path()
            if pw_path is None or not find_chromium_binaries(pw_path):
                return (
                    EXIT_PREREQ,
                    0.0,
                    "PREREQ: missing local Playwright Chromium browser cache",
                )

        _, expected_manifest_digest = compute_runtime_tools_digest(
            curated,
            venv_dir=located_venv,
            playwright_browsers_path=pw_path,
        )
        expected_full_digest = compute_gate_cache_digest(
            expected_manifest_digest,
            cutover=False,
            scope="all",
            effective_timeout=DEFAULT_PER_FILE_TIMEOUT_S,
        )

        cmd: list[str] = [str(gate_script), "--repo", str(repo)]
        if venv is not None:
            cmd.extend(["--venv", str(venv.resolve())])
        if web_node_modules is not None:
            cmd.extend(["--web-node-modules", str(web_node_modules.resolve())])
        cmd.append(candidate_sha)

        t0 = time.monotonic()
        proc = subprocess.run(
            cmd,
            cwd=str(repo),
            env=clean_git_env(),
            capture_output=True,
            text=True,
            check=False,
            close_fds=True,
        )
        gate_s = time.monotonic() - t0
        combined_out = f"{proc.stdout}\n{proc.stderr}".strip()

        if proc.returncode == EXIT_PREREQ:
            return EXIT_PREREQ, gate_s, combined_out

        if proc.returncode != EXIT_PASS:
            return EXIT_FAIL, gate_s, combined_out

        parse_and_verify_gate_summary(
            proc.stdout,
            proc.returncode,
            expected_commit=candidate_sha,
            expected_tree=candidate_tree,
        )

        # Require a valid full-scope (scope="all") Layer 1 gate-pass marker matching exact digest.
        cache_store = CacheStore(common_dir)
        marker = cache_store.find_valid_gate_pass_for_tree(
            candidate_tree,
            expected_digest=expected_full_digest,
            expected_manifest_digest=expected_manifest_digest,
            required_scope="all",
        )
        if marker is None:
            raise GateFailureError(
                f"gate exited 0 without recording a valid full-scope gate-pass marker for tree "
                f"{candidate_tree[:12]} (refusing truncated, fast-scope, or no-op gate)"
            )

        return EXIT_PASS, gate_s, combined_out
    finally:
        shutil.rmtree(extract_root, ignore_errors=True)


def run_land(args: argparse.Namespace) -> int:
    # Step 1: Pre-flight hygiene (clean git env, no landing branch, no detached/dirty/untracked).
    try:
        start_dir = args.repo.resolve() if args.repo is not None else Path.cwd().resolve()
        repo = git_repo_root(start_dir)
        common_dir = git_common_dir(repo)
    except Exception as exc:
        print(f"FAIL: cannot resolve git repository: {exc}", file=sys.stderr)
        return EXIT_FAIL

    branch_proc = run_git(repo, ["symbolic-ref", "--quiet", "--short", "HEAD"], check=False)
    if branch_proc.returncode != 0:
        print(
            "FAIL: refusing to land from a detached HEAD; checkout a work branch",
            file=sys.stderr,
        )
        return EXIT_FAIL
    current_branch = branch_proc.stdout.decode("utf-8", errors="replace").strip()
    if current_branch == args.branch:
        print(
            f"FAIL: refusing to land directly from the landing branch '{args.branch}'; "
            "work on a feature branch instead",
            file=sys.stderr,
        )
        return EXIT_FAIL

    dirty = git_status_dirty(repo)
    if dirty:
        preview = "\n  ".join(dirty[:20])
        print(
            f"FAIL: working tree has uncommitted or untracked file(s) ({len(dirty)}):\n  {preview}",
            file=sys.stderr,
        )
        return EXIT_FAIL

    mine = git_text(repo, ["rev-parse", "--verify", "HEAD"])
    private_ref = (
        f"refs/agentic-ci/landing-base/"
        f"{_sanitize_ref_component(args.remote)}-{_sanitize_ref_component(args.branch)}"
    )

    # Step 3: Clone-local non-inheritable OS flock shared across all worktrees.
    lock_path = common_dir / "agentic-ci-land.lock"
    lock = NonInheritableFileLock(lock_path, shared=False, blocking=True)
    with lock:
        lock_wait_s = lock.wait_seconds
        print(f"land: lock_wait_s={lock_wait_s:.3f}")

        total_gate_s = 0.0
        for attempt in range(1, MAX_LAND_ATTEMPTS + 1):
            try:
                base_sha = _fetch_private_base(repo, args.remote, args.branch, private_ref)
            except subprocess.CalledProcessError as exc:
                print(
                    f"FAIL: could not fetch {args.remote}/{args.branch}: "
                    f"{exc.stderr.decode('utf-8', errors='replace').strip()}",
                    file=sys.stderr,
                )
                return EXIT_FAIL

            ahead_count = int(git_text(repo, ["rev-list", "--count", f"{base_sha}..{mine}"]))
            diff_empty = (
                run_git(repo, ["diff", "--quiet", base_sha, mine], check=False).returncode == 0
            )
            if ahead_count == 0 or diff_empty:
                print(f"FAIL: nothing to land onto {args.remote}/{args.branch}", file=sys.stderr)
                return EXIT_FAIL

            # Step 2a: Pre-rebase governance trailer check against branch merge-base.
            merge_base = git_text(repo, ["merge-base", base_sha, mine])
            pre_errors = validate_governance_trailers(repo, merge_base, mine)
            if pre_errors:
                print("FAIL: governance trailer check failed before rebase:", file=sys.stderr)
                for err in pre_errors:
                    print(f"  - {err}", file=sys.stderr)
                return EXIT_FAIL

            # Step 4: Integrate and squash in detached ephemeral worktree.
            try:
                candidate_sha, candidate_tree = _integrate_and_squash(repo, base_sha, mine)
            except GateFailureError as exc:
                print(f"FAIL: {exc}", file=sys.stderr)
                return EXIT_FAIL

            # Step 2b: Post-rebase governance trailer check on squashed commit.
            post_errors = validate_governance_trailers(repo, base_sha, candidate_sha)
            if post_errors:
                print("FAIL: governance trailer check failed after rebase:", file=sys.stderr)
                for err in post_errors:
                    print(f"  - {err}", file=sys.stderr)
                return EXIT_FAIL

            # Step 5: Extract gate from candidate_sha's own git objects and verify verdict + marker.
            try:
                gate_rc, gate_s, gate_out = _run_committed_gate(
                    repo,
                    common_dir,
                    candidate_sha,
                    candidate_tree,
                    venv=args.venv,
                    web_node_modules=args.web_node_modules,
                )
            except GateFailureError as exc:
                print(f"FAIL: {exc}", file=sys.stderr)
                return EXIT_FAIL

            total_gate_s += gate_s
            print(
                f"land: attempt={attempt}/{MAX_LAND_ATTEMPTS} "
                f"candidate={candidate_sha[:12]} gate_rc={gate_rc} gate_s={gate_s:.3f}"
            )
            if gate_rc != EXIT_PASS:
                if gate_out:
                    print(gate_out, file=sys.stderr)
                return gate_rc

            if args.no_push:
                print(
                    f"LAND_SUMMARY: status=GATED commit={candidate_sha} branch={args.branch} "
                    f"attempts={attempt} lock_wait_s={lock_wait_s:.3f} gate_s={total_gate_s:.3f}"
                )
                return EXIT_PASS

            # Step 6: Plain fast-forward push with bounded retry only if remote moved.
            push_proc = run_git(
                repo,
                ["push", "--quiet", args.remote, f"{candidate_sha}:refs/heads/{args.branch}"],
                check=False,
            )
            if push_proc.returncode == 0:
                current_ref_sha = git_text(
                    repo, ["rev-parse", "--verify", f"refs/heads/{current_branch}"]
                )
                head_branch_proc = run_git(
                    repo, ["symbolic-ref", "--quiet", "--short", "HEAD"], check=False
                )
                head_branch = (
                    head_branch_proc.stdout.decode("utf-8", errors="replace").strip()
                    if head_branch_proc.returncode == 0
                    else None
                )
                head_sha_now = git_text(repo, ["rev-parse", "--verify", "HEAD"])
                dirty_now = git_status_dirty(repo)

                if (
                    current_ref_sha == mine
                    and head_branch == current_branch
                    and head_sha_now == mine
                    and not dirty_now
                ):
                    run_git(
                        repo,
                        ["update-ref", f"refs/heads/{current_branch}", candidate_sha, mine],
                    )
                    run_git(repo, ["reset", "--hard", "--quiet", candidate_sha])
                elif current_ref_sha == mine:
                    # Never reset --hard if HEAD switched to another branch or worktree is dirty.
                    run_git(
                        repo,
                        ["update-ref", f"refs/heads/{current_branch}", candidate_sha, mine],
                    )
                    print(
                        f"NOTE: updated refs/heads/{current_branch} to {candidate_sha[:12]} "
                        f"without touching current checkout ({head_branch or 'detached'})."
                    )
                else:
                    print(
                        f"NOTE: local branch '{current_branch}' changed during landing; "
                        "leaving it untouched. Rebase newer commits with:"
                    )
                    print(f"  git rebase --onto {candidate_sha} {mine} {current_branch}")

                print(
                    f"LAND_SUMMARY: status=LANDED commit={candidate_sha} branch={args.branch} "
                    f"attempts={attempt} lock_wait_s={lock_wait_s:.3f} gate_s={total_gate_s:.3f}"
                )
                return EXIT_PASS

            push_err = (
                push_proc.stderr.decode("utf-8", errors="replace").strip()
                or push_proc.stdout.decode("utf-8", errors="replace").strip()
                or f"exit {push_proc.returncode}"
            )
            try:
                new_base = _fetch_private_base(repo, args.remote, args.branch, private_ref)
            except subprocess.CalledProcessError:
                print(f"FAIL: push rejected and re-fetch failed: {push_err}", file=sys.stderr)
                return EXIT_FAIL

            if new_base == base_sha:
                print(
                    f"FAIL: push to {args.remote}/{args.branch} was rejected while remote tip "
                    f"did not move ({base_sha[:12]}): {push_err}",
                    file=sys.stderr,
                )
                return EXIT_FAIL

            if attempt < MAX_LAND_ATTEMPTS:
                print(
                    f"land: {args.remote}/{args.branch} moved during gate "
                    f"({base_sha[:10]} -> {new_base[:10]}); re-integrating "
                    f"(attempt {attempt + 1}/{MAX_LAND_ATTEMPTS})"
                )

        print(
            f"FAIL: landing branch {args.remote}/{args.branch} moved "
            f"{MAX_LAND_ATTEMPTS} times; stopping",
            file=sys.stderr,
        )
        return EXIT_FAIL


def main(argv: Sequence[str] | None = None) -> int:
    os.environ["GIT_NO_REPLACE_OBJECTS"] = "1"
    return run_land(parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
