#!/usr/bin/env python3
"""Independent post-landing cold watcher for property-agent.

Fetches the landing branch into an independent unshared clone using
branch-scoped private refs, serializes per clone via ``O_CLOEXEC`` ``flock``,
detects force-pushes / history rewrites via ancestry checks, runs the head
commit's own gate fully cold (``--no-reuse --no-dep-cache``), and optionally
invokes ``--issue-cmd`` on repository regressions.

Exit status contract:
  0 — PASS (advances branch-scoped ``last-seen`` ref)
  1 — REGRESSION (gate failure or history rewrite; writes immutable log + JSON report)
  2 — PREREQ (host/fetch/log-I/O/prereq error; writes no failure report; leaves head pending)
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from tools.ci_lib import (  # noqa: E402
    EXIT_FAIL,
    EXIT_PASS,
    EXIT_PREREQ,
    GateFailureError,
    NonInheritableFileLock,
    clean_git_env,
    extract_git_subdir,
    git_text,
    parse_and_verify_gate_summary,
    run_git,
    utc_now_iso,
)


def _sanitize_ref_component(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._") or "default"


def _watch_refs(branch: str) -> tuple[str, str, str]:
    slug = _sanitize_ref_component(branch)
    prefix = f"refs/agentic-ci/watch/{slug}"
    return f"{prefix}/head", f"{prefix}/last-seen", f"{prefix}/observed"


def _is_url_or_path(raw: str) -> bool:
    if "://" in raw or raw.startswith(("git@", "ssh:", "file:")):
        return True
    if "/" in raw or "\\" in raw or raw.startswith("."):
        return True
    return Path(raw).exists()


def _resolve_remote_spec(raw_remote: str) -> str:
    """Resolve a remote URL/path, or look up a named git remote from current repo."""
    if _is_url_or_path(raw_remote):
        return raw_remote
    proc = run_git(Path.cwd(), ["remote", "get-url", raw_remote], check=False)
    if proc.returncode == 0:
        resolved = proc.stdout.decode("utf-8", errors="replace").strip()
        if resolved:
            return resolved
    raise OSError(
        f"remote {raw_remote!r} is neither an existing path/URL nor a configured git remote "
        "in the current repository; pass an explicit repository path or URL to --remote"
    )


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Independent post-landing cold watcher")
    parser.add_argument(
        "--remote",
        required=True,
        help="Remote URL, filesystem path, or git remote name resolvable from cwd",
    )
    parser.add_argument("--branch", default="main", help="Landing branch to watch (default: main)")
    parser.add_argument(
        "--clone-dir",
        type=Path,
        required=True,
        help="Path to the independent unshared clone directory",
    )
    parser.add_argument(
        "--log-dir",
        type=Path,
        required=True,
        help="Directory where immutable per-run logs and reports are written",
    )
    parser.add_argument(
        "--report-json",
        type=Path,
        default=None,
        help="Optional path to write the structured JSON outcome report (never written on exit 2)",
    )
    parser.add_argument(
        "--issue-cmd",
        default=None,
        help="Optional command invoked on exit-1 regression with the report JSON path appended",
    )
    parser.add_argument(
        "--venv",
        type=Path,
        default=None,
        help="Optional explicit Python virtualenv path forwarded to the cold gate",
    )
    parser.add_argument(
        "--web-node-modules",
        type=Path,
        default=None,
        help="Optional explicit web/node_modules path forwarded to the cold gate",
    )
    return parser.parse_args(argv)


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{time.monotonic_ns()}.tmp")
    data = json.dumps(payload, indent=2, sort_keys=True).encode("utf-8") + b"\n"
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            with contextlib.suppress(OSError):
                tmp.unlink()


def _write_immutable_log(log_dir: Path, head_sha: str, body: str) -> tuple[str, Path]:
    log_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{stamp}-{head_sha[:12]}-{os.getpid()}-{time.monotonic_ns()}"
    log_path = log_dir / f"{run_id}.log"
    with log_path.open("x", encoding="utf-8") as handle:
        handle.write(body)
        if not body.endswith("\n"):
            handle.write("\n")
    return run_id, log_path


def _resolve_ref_optional(repo: Path, ref: str) -> str | None:
    proc = run_git(repo, ["rev-parse", "--verify", "--quiet", ref], check=False)
    if proc.returncode != 0:
        return None
    val = proc.stdout.decode("utf-8", errors="replace").strip()
    return val or None


def _is_ancestor(repo: Path, older: str, newer: str) -> bool:
    proc = run_git(repo, ["merge-base", "--is-ancestor", older, newer], check=False)
    return proc.returncode == 0


def _ensure_independent_clone(clone_dir: Path, remote: str) -> None:
    clone_dir.mkdir(parents=True, exist_ok=True)
    if not (clone_dir / ".git").exists():
        run_git(clone_dir, ["init", "--quiet"])
        run_git(clone_dir, ["remote", "add", "origin", remote])
    else:
        proc = run_git(clone_dir, ["remote", "get-url", "origin"], check=False)
        if proc.returncode != 0:
            run_git(clone_dir, ["remote", "add", "origin", remote])
        elif proc.stdout.decode("utf-8", errors="replace").strip() != remote:
            run_git(clone_dir, ["remote", "set-url", "origin", remote])


def _extract_failure_lines(stdout: str, stderr: str) -> list[str]:
    lines: list[str] = []
    for raw in f"{stderr}\n{stdout}".splitlines():
        s = raw.strip()
        if s.startswith(("FAILURE:", "FAIL ", "FLAKY ", "FAIL:")):
            lines.append(s)
    if not lines:
        tail = [ln.strip() for ln in f"{stderr}\n{stdout}".splitlines() if ln.strip()][-10:]
        lines = tail or ["cold gate failed without diagnostic output"]
    return lines[:30]


def _invoke_issue_hook(
    issue_cmd: str | None,
    report_path: Path,
    report: Mapping[str, Any],
) -> None:
    if not issue_cmd:
        return
    argv = [*shlex.split(issue_cmd), str(report_path)]
    env = clean_git_env(
        {
            "WATCH_REPORT_JSON": str(report_path),
            "WATCH_COMMIT": str(report.get("commit", "")),
            "WATCH_REASON": str(report.get("reason", "")),
            "WATCH_BRANCH": str(report.get("branch", "")),
            "WATCH_LOG_PATH": str(report.get("log_path", "")),
        }
    )
    try:
        proc = subprocess.run(
            argv,
            env=env,
            capture_output=True,
            text=True,
            timeout=30.0,
            check=False,
            close_fds=True,
        )
        if proc.returncode != 0:
            print(
                f"WARN: --issue-cmd exited {proc.returncode}: "
                f"{(proc.stderr or proc.stdout).strip()}",
                file=sys.stderr,
            )
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"WARN: --issue-cmd failed to run: {exc}", file=sys.stderr)


def _persist_report_and_log(
    log_dir: Path,
    report_json: Path | None,
    head_sha: str,
    log_body: str,
    report_builder: Any,
) -> tuple[Path, Path, dict[str, Any]]:
    run_id, log_path = _write_immutable_log(log_dir, head_sha, log_body)
    report: dict[str, Any] = report_builder(log_path)
    run_report_path = log_dir / f"{run_id}.report.json"
    _write_json_atomic(run_report_path, report)
    primary_report = run_report_path
    if report_json is not None:
        resolved_report = report_json.resolve()
        _write_json_atomic(resolved_report, report)
        primary_report = resolved_report
    return log_path, primary_report, report


def run_watch(args: argparse.Namespace) -> int:
    clone_dir = args.clone_dir.resolve()
    log_dir = args.log_dir.resolve()
    watch_head_ref, watch_last_seen_ref, watch_observed_ref = _watch_refs(args.branch)

    try:
        resolved_remote = _resolve_remote_spec(args.remote)
        clone_dir.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(f"PREREQ: {exc}", file=sys.stderr)
        return EXIT_PREREQ

    lock_path = clone_dir.parent / f".{clone_dir.name}.agentic-ci-watch.lock"
    try:
        lock = NonInheritableFileLock(lock_path, shared=False, blocking=True)
        lock.acquire()
    except OSError as exc:
        print(f"PREREQ: unable to acquire clone lock at {lock_path}: {exc}", file=sys.stderr)
        return EXIT_PREREQ

    try:
        return _run_watch_locked(
            args,
            resolved_remote=resolved_remote,
            clone_dir=clone_dir,
            log_dir=log_dir,
            watch_head_ref=watch_head_ref,
            watch_last_seen_ref=watch_last_seen_ref,
            watch_observed_ref=watch_observed_ref,
        )
    finally:
        lock.release()


def _run_watch_locked(
    args: argparse.Namespace,
    *,
    resolved_remote: str,
    clone_dir: Path,
    log_dir: Path,
    watch_head_ref: str,
    watch_last_seen_ref: str,
    watch_observed_ref: str,
) -> int:
    # Step 1: Prepare unshared clone and fetch into branch-scoped private ref.
    try:
        _ensure_independent_clone(clone_dir, resolved_remote)
        run_git(
            clone_dir,
            [
                "fetch",
                "--quiet",
                "--no-write-fetch-head",
                "origin",
                f"+refs/heads/{args.branch}:{watch_head_ref}",
            ],
        )
        head_sha = git_text(clone_dir, ["rev-parse", "--verify", watch_head_ref])
        tree_sha = git_text(clone_dir, ["rev-parse", "--verify", f"{head_sha}^{{tree}}"])
    except (OSError, subprocess.CalledProcessError) as exc:
        print(
            f"PREREQ: unable to initialize unshared clone or fetch {resolved_remote} "
            f"{args.branch}: {exc}",
            file=sys.stderr,
        )
        return EXIT_PREREQ

    last_seen = _resolve_ref_optional(clone_dir, watch_last_seen_ref)
    last_observed = _resolve_ref_optional(clone_dir, watch_observed_ref)

    # Step 2: Detect force-push / history rewrite before gating.
    for ref_label, prior_sha in (
        ("last-seen", last_seen),
        ("observed", last_observed),
    ):
        if prior_sha is not None and not _is_ancestor(clone_dir, prior_sha, head_sha):
            msg = (
                f"HISTORY_REWRITE: {ref_label} ({prior_sha}) is not an ancestor of "
                f"{args.branch} head ({head_sha})"
            )
            try:
                log_path, primary_report, report = _persist_report_and_log(
                    log_dir,
                    args.report_json,
                    head_sha,
                    f"{msg}\nremote={resolved_remote}\nbranch={args.branch}\ntree={tree_sha}\n",
                    lambda lp, p=prior_sha, m=msg: {
                        "status": "REGRESSION",
                        "reason": "HISTORY_REWRITE",
                        "branch": args.branch,
                        "commit": head_sha,
                        "tree": tree_sha,
                        "last_seen": last_seen,
                        "previous_observed": p,
                        "failures": [m],
                        "log_path": str(lp),
                        "recorded_at": utc_now_iso(),
                    },
                )
            except OSError as exc:
                print(
                    f"PREREQ: failed writing immutable watcher log/report: {exc}",
                    file=sys.stderr,
                )
                return EXIT_PREREQ
            _invoke_issue_hook(args.issue_cmd, primary_report, report)
            print(msg, file=sys.stderr)
            print(
                f"WATCH_SUMMARY: status=REGRESSION reason=HISTORY_REWRITE "
                f"commit={head_sha} tree={tree_sha} log={log_path}"
            )
            return EXIT_FAIL

    if last_seen == head_sha:
        print(f"WATCH_SUMMARY: status=PASS commit={head_sha} tree={tree_sha} note=already-verified")
        return EXIT_PASS

    # Step 3: Extract head_sha's own tools/ directly from git objects and run gate cold.
    extract_root = Path(tempfile.mkdtemp(prefix="agentic-ci-watch-gate-")).resolve()
    try:
        try:
            extract_git_subdir(clone_dir, head_sha, "tools", extract_root)
        except (GateFailureError, subprocess.CalledProcessError) as exc:
            detail = f"head {head_sha} missing tools/ directory: {exc}"
            try:
                log_path, primary_report, report = _persist_report_and_log(
                    log_dir,
                    args.report_json,
                    head_sha,
                    detail,
                    lambda lp, d=detail: {
                        "status": "REGRESSION",
                        "reason": "MISSING_GATE",
                        "branch": args.branch,
                        "commit": head_sha,
                        "tree": tree_sha,
                        "last_seen": last_seen,
                        "failures": [d],
                        "log_path": str(lp),
                        "recorded_at": utc_now_iso(),
                    },
                )
            except OSError as io_exc:
                print(f"PREREQ: failed writing watcher log/report: {io_exc}", file=sys.stderr)
                return EXIT_PREREQ
            run_git(clone_dir, ["update-ref", watch_observed_ref, head_sha])
            _invoke_issue_hook(args.issue_cmd, primary_report, report)
            print(
                f"WATCH_SUMMARY: status=REGRESSION commit={head_sha} "
                f"tree={tree_sha} log={log_path}"
            )
            return EXIT_FAIL

        gate_script = extract_root / "tools" / "gate"
        if not gate_script.is_file() or not os.access(gate_script, os.X_OK):
            detail = f"head {head_sha} has missing or non-executable tools/gate"
            try:
                log_path, primary_report, report = _persist_report_and_log(
                    log_dir,
                    args.report_json,
                    head_sha,
                    detail,
                    lambda lp, d=detail: {
                        "status": "REGRESSION",
                        "reason": "MISSING_GATE",
                        "branch": args.branch,
                        "commit": head_sha,
                        "tree": tree_sha,
                        "last_seen": last_seen,
                        "failures": [d],
                        "log_path": str(lp),
                        "recorded_at": utc_now_iso(),
                    },
                )
            except OSError as io_exc:
                print(f"PREREQ: failed writing watcher log/report: {io_exc}", file=sys.stderr)
                return EXIT_PREREQ
            run_git(clone_dir, ["update-ref", watch_observed_ref, head_sha])
            _invoke_issue_hook(args.issue_cmd, primary_report, report)
            print(
                f"WATCH_SUMMARY: status=REGRESSION commit={head_sha} "
                f"tree={tree_sha} log={log_path}"
            )
            return EXIT_FAIL

        cmd: list[str] = [
            str(gate_script),
            "--no-reuse",
            "--no-dep-cache",
            "--repo",
            str(clone_dir),
        ]
        if args.venv is not None:
            cmd.extend(["--venv", str(args.venv.resolve())])
        if args.web_node_modules is not None:
            cmd.extend(["--web-node-modules", str(args.web_node_modules.resolve())])
        cmd.append(head_sha)

        try:
            proc = subprocess.run(
                cmd,
                cwd=str(clone_dir),
                env=clean_git_env(),
                capture_output=True,
                text=True,
                check=False,
                close_fds=True,
            )
        except OSError as exc:
            print(f"PREREQ: unable to invoke cold gate: {exc}", file=sys.stderr)
            return EXIT_PREREQ
    finally:
        shutil.rmtree(extract_root, ignore_errors=True)

    # Step 4: Exit-status contract (2=host prereq pending, 0=pass, 1=repo regression).
    if proc.returncode == EXIT_PREREQ:
        print(
            f"PREREQ: cold gate exited 2 for {head_sha[:12]}; leaving head pending:\n"
            f"{proc.stderr.strip() or proc.stdout.strip()}",
            file=sys.stderr,
        )
        return EXIT_PREREQ

    combined_log = (
        f"commit={head_sha}\ntree={tree_sha}\nbranch={args.branch}\n"
        f"exit_code={proc.returncode}\n\n--- STDOUT ---\n{proc.stdout}\n\n"
        f"--- STDERR ---\n{proc.stderr}\n"
    )

    if proc.returncode == EXIT_PASS:
        try:
            summary_fields = parse_and_verify_gate_summary(
                proc.stdout,
                proc.returncode,
                expected_commit=head_sha,
                expected_tree=tree_sha,
            )
        except GateFailureError as exc:
            combined_log += f"\n--- SUMMARY CHECK ERROR ---\n{exc}\n"
            try:
                log_path, primary_report, report = _persist_report_and_log(
                    log_dir,
                    args.report_json,
                    head_sha,
                    combined_log,
                    lambda lp, e=str(exc): {
                        "status": "REGRESSION",
                        "reason": "INVALID_GATE_SUMMARY",
                        "branch": args.branch,
                        "commit": head_sha,
                        "tree": tree_sha,
                        "last_seen": last_seen,
                        "failures": [e],
                        "log_path": str(lp),
                        "recorded_at": utc_now_iso(),
                    },
                )
            except OSError as io_exc:
                print(f"PREREQ: failed writing watcher log/report: {io_exc}", file=sys.stderr)
                return EXIT_PREREQ
            run_git(clone_dir, ["update-ref", watch_observed_ref, head_sha])
            _invoke_issue_hook(args.issue_cmd, primary_report, report)
            print(
                f"WATCH_SUMMARY: status=REGRESSION commit={head_sha} "
                f"tree={tree_sha} log={log_path}"
            )
            return EXIT_FAIL

        try:
            log_path, _, _ = _persist_report_and_log(
                log_dir,
                args.report_json,
                head_sha,
                combined_log,
                lambda lp, sf=summary_fields: {
                    "status": "PASS",
                    "reason": "VERIFIED",
                    "branch": args.branch,
                    "commit": head_sha,
                    "tree": tree_sha,
                    "summary": sf,
                    "failures": [],
                    "log_path": str(lp),
                    "recorded_at": utc_now_iso(),
                },
            )
        except OSError as io_exc:
            print(f"PREREQ: failed writing watcher pass log/report: {io_exc}", file=sys.stderr)
            return EXIT_PREREQ
        run_git(clone_dir, ["update-ref", watch_last_seen_ref, head_sha])
        run_git(clone_dir, ["update-ref", watch_observed_ref, head_sha])
        print(f"WATCH_SUMMARY: status=PASS commit={head_sha} tree={tree_sha} log={log_path}")
        return EXIT_PASS

    # Repository regression (exit 1 or unexpected non-zero).
    failure_lines = _extract_failure_lines(proc.stdout, proc.stderr)
    try:
        log_path, primary_report, report = _persist_report_and_log(
            log_dir,
            args.report_json,
            head_sha,
            combined_log,
            lambda lp: {
                "status": "REGRESSION",
                "reason": "GATE_FAILURE",
                "branch": args.branch,
                "commit": head_sha,
                "tree": tree_sha,
                "last_seen": last_seen,
                "failures": failure_lines,
                "log_path": str(lp),
                "recorded_at": utc_now_iso(),
            },
        )
    except OSError as io_exc:
        print(f"PREREQ: failed writing watcher regression log/report: {io_exc}", file=sys.stderr)
        return EXIT_PREREQ
    run_git(clone_dir, ["update-ref", watch_observed_ref, head_sha])
    _invoke_issue_hook(args.issue_cmd, primary_report, report)
    print(f"WATCH_SUMMARY: status=REGRESSION commit={head_sha} tree={tree_sha} log={log_path}")
    return EXIT_FAIL


def main(argv: Sequence[str] | None = None) -> int:
    os.environ["GIT_NO_REPLACE_OBJECTS"] = "1"
    return run_watch(parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
