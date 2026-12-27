"""Shared standard-library primitives for repository-wide Agentic CI tooling.

Uses Python 3.12+ standard library only so ``tools/*`` execute with bare
``python3`` before any virtual environment is resolved.
"""

from __future__ import annotations

import ast
import concurrent.futures
import contextlib
import dataclasses
import fcntl
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_PREREQ = 2

DEFAULT_PER_FILE_TIMEOUT_S = 150.0
DEFAULT_BUDGET_SECONDS = 60.0

STRIPPED_ENV_VARS = frozenset(
    {
        "AGENTIC_CI_SANDBOX_ACTIVE",
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_COMMON_DIR",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_NAMESPACE",
        "GIT_SUPER_PREFIX",
        "GIT_PREFIX",
        "GIT_CONFIG",
        "GIT_CONFIG_PARAMETERS",
        "GIT_CONFIG_COUNT",
        "GIT_CONFIG_GLOBAL",
        "GIT_CONFIG_SYSTEM",
        "GIT_CONFIG_NOSYSTEM",
        "GIT_ATTR_NOSYSTEM",
        "GIT_EXTERNAL_DIFF",
        "GIT_DIFF_OPTS",
        "CDPATH",
        "BASH_ENV",
        "ENV",
        "PROMPT_COMMAND",
        "PYTHONSTARTUP",
        "PYTHONPATH",
        "PYTHONUSERBASE",
        "NODE_OPTIONS",
        "NPM_CONFIG_USERCONFIG",
    }
)

HIGH_RISK_PREFIXES = (
    "tools/",
    "web/tools/",
    ".github/workflows/",
    "scripts/",
    "openspec/",
    "about/heart-and-soul/",
    "src/main/db/",
    "src/main/alembic/",
    "src/main/public_export/",
    "src/main/geodata/",
    "src/main/collectors/",
)
HIGH_RISK_EXACT = frozenset(
    {
        "justfile",
        "docker/postgres/Dockerfile",
        "config/dependency_policy.json",
        "web/landing.json",
        "web/budgets.json",
        "web/requirements.json",
        "web/package.json",
        "web/package-lock.json",
        "web/tsconfig.json",
        "web/vite.config.ts",
        "web/vitest.config.ts",
        "web/eslint.config.js",
        "pyproject.toml",
        "uv.lock",
    }
)
TEST_DIR_PREFIXES = (
    "src/test/",
    "web/test/",
    "web/journeys/",
    "tests/",
)
COLOCATED_TEST_RE = re.compile(
    r"^web/src/.+\.(?:test|spec)\.[A-Za-z0-9]+$"
)
GATED_PY_TEST_BASES = (
    "test_agentic_ci_",
    "test_home_products",
    "test_map_assets",
    "test_ci_quality_gates",
    "test_project_shape",
    "test_openspec_traceability",
)


class HostPrereqError(RuntimeError):
    """Raised when a host tool, sandbox, or offline dependency cache is missing or drifted."""


class FlakyDetectedError(RuntimeError):
    """Raised when a previously failing test key passes without input changes."""


class GateFailureError(RuntimeError):
    """Raised when a repository check, suite invariant, or summary cross-check fails."""


class TrailerValidationError(RuntimeError):
    """Raised when governance trailers fail pre- or post-rebase checks."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(65536):
            digest.update(chunk)
    return digest.hexdigest()


def utc_now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def clean_git_env(
    extra: Mapping[str, str] | None = None,
    *,
    base_env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Return an environment stripped of repository-selecting git and shell overrides."""
    source = os.environ if base_env is None else base_env
    cleaned = {k: v for k, v in source.items() if k not in STRIPPED_ENV_VARS}
    cleaned["GIT_NO_REPLACE_OBJECTS"] = "1"
    cleaned["GIT_TERMINAL_PROMPT"] = "0"
    cleaned["LC_ALL"] = "C.UTF-8"
    cleaned["LANG"] = "C.UTF-8"
    if extra:
        cleaned.update(extra)
    return cleaned


def sanitized_gate_env(
    curated_path: Path,
    ephemeral_home: Path,
    tmp_dir: Path,
    extra: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Build a fixed-allowlist environment rooted at an empty ephemeral HOME."""
    env = {
        "PATH": str(curated_path),
        "HOME": str(ephemeral_home),
        "USERPROFILE": str(ephemeral_home),
        "XDG_CONFIG_HOME": str(ephemeral_home / ".config"),
        "XDG_CACHE_HOME": str(ephemeral_home / ".cache"),
        "XDG_DATA_HOME": str(ephemeral_home / ".local" / "share"),
        "TMPDIR": str(tmp_dir),
        "TMP": str(tmp_dir),
        "TEMP": str(tmp_dir),
        "LC_ALL": "C.UTF-8",
        "LANG": "C.UTF-8",
        "TZ": "UTC",
        "CI": "1",
        "GIT_NO_REPLACE_OBJECTS": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_SYSTEM": "/dev/null",
        "GIT_TERMINAL_PROMPT": "0",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONNOUSERSITE": "1",
    }
    if extra:
        env.update(extra)
    return env


def proc_no_new_privs() -> bool:
    """Return True when the Linux kernel reports NoNewPrivs=1 for this process."""
    status_path = Path("/proc/self/status")
    if not status_path.is_file():
        return False
    try:
        text = status_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    for line in text.splitlines():
        if line.startswith("NoNewPrivs:"):
            return line.split(":", 1)[1].strip() == "1"
    return False


def _network_is_loopback_only() -> bool:
    """Verify via kernel /proc (and /sys if mounted) that only loopback networking exists."""
    net_dev = Path("/proc/net/dev")
    net_route = Path("/proc/net/route")
    if not net_dev.is_file() or not net_route.is_file():
        return False
    try:
        dev_lines = net_dev.read_text(encoding="utf-8", errors="replace").splitlines()[2:]
        ifaces = [line.split(":", 1)[0].strip() for line in dev_lines if ":" in line]
        if any(iface != "lo" for iface in ifaces):
            return False

        route_lines = net_route.read_text(encoding="utf-8", errors="replace").splitlines()[1:]
        for line in route_lines:
            parts = line.split()
            if parts and parts[0] != "lo":
                return False

        sys_net = Path("/sys/class/net")
        if sys_net.is_dir():
            for entry in sys_net.iterdir():
                if entry.name == "lo":
                    continue
                oper = entry / "operstate"
                if (
                    oper.is_file()
                    and oper.read_text(encoding="utf-8", errors="replace").strip() == "up"
                ):
                    return False
    except OSError:
        return False
    return True


def _root_mounts_are_read_only() -> bool:
    """Verify via /proc/self/mountinfo that ``/`` and ``/usr`` are mounted read-only."""
    mountinfo = Path("/proc/self/mountinfo")
    if not mountinfo.is_file():
        return False
    found: dict[str, set[str]] = {}
    try:
        for line in mountinfo.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split()
            if len(parts) < 6:
                continue
            mount_point = parts[4]
            opts = set(parts[5].split(","))
            if mount_point in {"/", "/usr"}:
                found[mount_point] = opts
    except OSError:
        return False
    return "ro" in found.get("/", set()) and "ro" in found.get("/usr", set())


def in_verified_sandbox() -> bool:
    """Return True ONLY when kernel state proves offline + read-only bwrap isolation.

    Consults kernel ``/proc`` state directly (never trusting ambient environment
    variables): ``NoNewPrivs=1``, loopback-only network namespace with zero
    routes, and read-only ``/`` + ``/usr`` mounts in ``/proc/self/mountinfo``.
    """
    return (
        proc_no_new_privs()
        and _network_is_loopback_only()
        and _root_mounts_are_read_only()
    )


def run_git(
    repo: Path,
    args: Sequence[str],
    *,
    check: bool = True,
    env_extra: Mapping[str, str] | None = None,
    input_bytes: bytes | None = None,
) -> subprocess.CompletedProcess[bytes]:
    """Run git in ``repo`` with a clean environment immune to ambient GIT_* vars."""
    env = clean_git_env(env_extra)
    proc = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        env=env,
        input=input_bytes,
        capture_output=True,
        check=False,
        close_fds=True,
    )
    if check and proc.returncode != 0:
        stderr = proc.stderr.decode("utf-8", errors="replace").strip()
        stdout = proc.stdout.decode("utf-8", errors="replace").strip()
        detail = stderr or stdout or f"exit {proc.returncode}"
        raise subprocess.CalledProcessError(
            proc.returncode,
            ["git", *args],
            output=proc.stdout,
            stderr=detail.encode("utf-8"),
        )
    return proc


def git_text(
    repo: Path,
    args: Sequence[str],
    *,
    env_extra: Mapping[str, str] | None = None,
) -> str:
    return run_git(repo, args, env_extra=env_extra).stdout.decode("utf-8", errors="replace").strip()


def git_repo_root(cwd: Path) -> Path:
    return Path(git_text(cwd, ["rev-parse", "--show-toplevel"])).resolve()


def git_common_dir(repo: Path) -> Path:
    raw = git_text(repo, ["rev-parse", "--git-common-dir"])
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = repo / candidate
    return candidate.resolve()


def git_status_dirty(repo: Path) -> list[str]:
    """Return dirty or untracked porcelain entries regardless of local git config."""
    out = run_git(
        repo,
        [
            "--no-optional-locks",
            "-c",
            "status.showUntrackedFiles=all",
            "status",
            "--porcelain=v1",
            "--untracked-files=all",
        ],
    ).stdout.decode("utf-8", errors="replace")
    return [line for line in out.splitlines() if line.strip()]


def git_worktrees(repo: Path) -> list[Path]:
    """Return existing worktree roots from ``git worktree list --porcelain``."""
    out = git_text(repo, ["worktree", "list", "--porcelain"])
    roots: list[Path] = []
    for line in out.splitlines():
        if line.startswith("worktree "):
            candidate = Path(line.removeprefix("worktree ").strip())
            if candidate.is_dir():
                roots.append(candidate.resolve())
    return roots


def _parse_ls_tree_entries(raw: bytes) -> list[tuple[str, str, str, str]]:
    """Parse ``git ls-tree -r -z`` output into ``(mode, obj_type, oid, rel_path)``."""
    entries: list[tuple[str, str, str, str]] = []
    for record in raw.split(b"\0"):
        if not record:
            continue
        header, sep, path_bytes = record.partition(b"\t")
        if not sep:
            raise GateFailureError(f"malformed git ls-tree record: {record!r}")
        parts = header.decode("utf-8", errors="replace").split()
        if len(parts) != 3:
            raise GateFailureError(f"malformed git ls-tree header: {header!r}")
        mode, obj_type, oid = parts
        rel_path = path_bytes.decode("utf-8", errors="surrogateescape")
        entries.append((mode, obj_type, oid, rel_path))
    return entries


def _batch_read_git_blobs(repo: Path, oids: Sequence[str]) -> dict[str, bytes]:
    """Fetch all ``oids`` in a single ``git cat-file --batch`` invocation."""
    unique_oids = list(dict.fromkeys(oids))
    if not unique_oids:
        return {}
    payload = ("\n".join(unique_oids) + "\n").encode("ascii")
    proc = run_git(
        repo,
        ["cat-file", "--batch"],
        input_bytes=payload,
        env_extra={
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_SYSTEM": "/dev/null",
            "GIT_ATTR_NOSYSTEM": "1",
        },
    )
    buf = proc.stdout
    pos = 0
    total = len(buf)
    blobs: dict[str, bytes] = {}
    for expected_oid in unique_oids:
        nl = buf.find(b"\n", pos)
        if nl == -1:
            raise GateFailureError(f"truncated git cat-file header for {expected_oid}")
        header = buf[pos:nl].decode("utf-8", errors="replace")
        pos = nl + 1
        parts = header.split()
        if len(parts) < 3 or parts[1] == "missing":
            raise GateFailureError(f"missing git object in cat-file batch: {header}")
        oid, _obj_type, size_str = parts[0], parts[1], parts[2]
        size = int(size_str)
        if pos + size > total:
            raise GateFailureError(f"truncated git blob body for {oid}")
        blobs[oid] = buf[pos : pos + size]
        pos += size
        if pos < total and buf[pos : pos + 1] == b"\n":
            pos += 1
    return blobs


def _materialize_tree_entries(
    repo: Path, entries: Sequence[tuple[str, str, str, str]], dest_dir: Path
) -> None:
    """Write ``entries`` directly from git blobs into ``dest_dir`` (immune to export-ignore)."""
    submodules = [path for mode, _, _, path in entries if mode == "160000"]
    if submodules:
        raise GateFailureError(
            "commit tree contains unsupported submodule(s): " + ", ".join(submodules)
        )

    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_resolved = dest_dir.resolve()

    blob_entries: list[tuple[str, str, Path]] = []
    for mode, _obj_type, oid, rel_path in entries:
        if mode not in {"100644", "100755", "120000"}:
            raise GateFailureError(f"unsupported git tree mode {mode} for {rel_path}")
        member = Path(rel_path)
        if member.is_absolute() or ".." in member.parts:
            raise GateFailureError(f"unsafe path in git tree: {rel_path}")
        target = dest_resolved / member
        try:
            target.parent.resolve(strict=False).relative_to(dest_resolved)
        except ValueError as exc:
            raise GateFailureError(f"git tree path escapes export dir: {rel_path}") from exc
        blob_entries.append((mode, oid, target))

    blobs = _batch_read_git_blobs(repo, [oid for _, oid, _ in blob_entries])

    # Write regular files first, then validated symlinks.
    symlinks: list[tuple[Path, str]] = []
    for mode, oid, target in blob_entries:
        raw = blobs[oid]
        target.parent.mkdir(parents=True, exist_ok=True)
        if mode == "120000":
            link_target = raw.decode("utf-8", errors="strict")
            symlinks.append((target, link_target))
        else:
            target.write_bytes(raw)
            os.chmod(target, 0o755 if mode == "100755" else 0o644)

    for target, link_target in symlinks:
        link_path = Path(link_target)
        if link_path.is_absolute():
            raise GateFailureError(f"absolute symlink in committed tree: {target.name}")
        resolved_link = (target.parent / link_path).resolve(strict=False)
        try:
            resolved_link.relative_to(dest_resolved)
        except ValueError as exc:
            raise GateFailureError(
                f"escaping symlink in committed tree: {target.relative_to(dest_resolved)} "
                f"-> {link_target}"
            ) from exc
        if target.exists() or target.is_symlink():
            target.unlink()
        os.symlink(link_target, target)

    # Second pass after all symlinks exist on disk: catch symlink loops and multi-hop chains
    # (e.g. `aaa -> zzz/../../../etc/passwd` combined with `zzz -> ../..`).
    for target, link_target in symlinks:
        try:
            final_resolved = target.resolve(strict=False)
        except RuntimeError as exc:
            raise GateFailureError(
                f"symlink loop in committed tree: {target.relative_to(dest_resolved)} "
                f"-> {link_target}"
            ) from exc
        try:
            final_resolved.relative_to(dest_resolved)
        except ValueError as exc:
            raise GateFailureError(
                f"escaping symlink chain in committed tree: {target.relative_to(dest_resolved)} "
                f"-> {link_target}"
            ) from exc


def find_submodules_in_commit(repo: Path, sha: str) -> list[str]:
    """Return paths of any gitlink (mode 160000) submodule entries in ``sha``."""
    raw = run_git(repo, ["ls-tree", "-r", "-z", sha]).stdout
    return [path for mode, _, _, path in _parse_ls_tree_entries(raw) if mode == "160000"]


def export_committed_tree(repo: Path, commit: str, dest_dir: Path) -> tuple[str, str]:
    """Export ``commit`` directly from git tree/blob objects into ``dest_dir``.

    Refuses trees containing submodules (mode 160000) and ignores ``export-ignore``,
    local git config, checkout filters, and replace refs. Returns ``(sha, tree)``.
    """
    try:
        sha = git_text(repo, ["rev-parse", "--verify", f"{commit}^{{commit}}"])
        tree = git_text(repo, ["rev-parse", "--verify", f"{sha}^{{tree}}"])
    except subprocess.CalledProcessError as exc:
        raise GateFailureError(f"invalid commit reference '{commit}': {exc}") from exc

    raw = run_git(repo, ["ls-tree", "-r", "-z", sha]).stdout
    entries = _parse_ls_tree_entries(raw)
    _materialize_tree_entries(repo, entries, dest_dir)
    return sha, tree


def extract_git_subdir(repo: Path, commit: str, subdir: str, dest_dir: Path) -> None:
    """Extract only ``subdir`` directly from ``commit``'s git objects into ``dest_dir``."""
    raw = run_git(repo, ["ls-tree", "-r", "-z", commit, "--", subdir]).stdout
    entries = _parse_ls_tree_entries(raw)
    if not entries:
        raise GateFailureError(f"commit {commit[:12]} does not contain '{subdir}/'")
    _materialize_tree_entries(repo, entries, dest_dir)


def parse_version_tuple(text: str) -> tuple[int, ...]:
    match = re.search(r"(\d+(?:\.\d+)+)", text)
    if not match:
        single = re.search(r"(\d+)", text)
        if not single:
            return ()
        return (int(single.group(1)),)
    return tuple(int(part) for part in match.group(1).split("."))


@dataclasses.dataclass(frozen=True)
class CuratedTools:
    dest_dir: Path
    resolved: dict[str, Path]
    probes: dict[str, str]
    host_tools_digest: str
    manifest_digest: str
    manifest_bytes: bytes


def _default_host_search_path() -> str:
    parts: list[str] = []
    current = os.environ.get("PATH", "")
    if current:
        parts.extend(p for p in current.split(os.pathsep) if p)
    home = os.environ.get("HOME", "")
    if home:
        local_bin = str(Path(home) / ".local" / "bin")
        if local_bin not in parts:
            parts.append(local_bin)
    for fallback in ("/usr/local/bin", "/usr/bin", "/bin"):
        if fallback not in parts:
            parts.append(fallback)
    return os.pathsep.join(parts)


def build_curated_tool_path(
    manifest_path: Path,
    dest_dir: Path,
    *,
    search_path: str | None = None,
    tool_overrides: Mapping[str, Path] | None = None,
) -> CuratedTools:
    """Resolve declared host tools, verify versions, hash binaries, and build curated PATH."""
    try:
        manifest_bytes = manifest_path.read_bytes()
        manifest = json.loads(manifest_bytes.decode("utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HostPrereqError(f"failed to read host-tools manifest {manifest_path}: {exc}") from exc

    tools_spec = manifest.get("tools")
    if not isinstance(tools_spec, list) or not tools_spec:
        raise HostPrereqError(f"host-tools manifest {manifest_path} has no tools list")

    dest_dir.mkdir(parents=True, exist_ok=True)
    effective_search = _default_host_search_path() if search_path is None else search_path
    overrides = tool_overrides or {}

    resolved: dict[str, Path] = {}
    tool_entries: list[dict[str, Any]] = []

    for entry in tools_spec:
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
            raise HostPrereqError(f"malformed tool entry in {manifest_path}: {entry!r}")
        name = entry["name"]
        required = bool(entry.get("required", True))
        found_path: Path | None = None
        if name in overrides:
            candidate = Path(overrides[name])
            if candidate.exists():
                found_path = candidate
        else:
            found = shutil.which(name, path=effective_search)
            if found:
                found_path = Path(found)

        if found_path is None:
            if required:
                raise HostPrereqError(
                    f"missing required host tool '{name}' declared in {manifest_path.name}"
                )
            tool_entries.append({"entry": entry, "canonical": None})
            continue

        try:
            canonical = found_path.resolve(strict=True)
        except OSError as exc:
            raise HostPrereqError(
                f"cannot resolve host tool '{name}' ({found_path}): {exc}"
            ) from exc

        if not canonical.is_file() or not os.access(canonical, os.X_OK):
            raise HostPrereqError(f"host tool '{name}' at {canonical} is not executable")

        link_path = dest_dir / name
        if link_path.exists() or link_path.is_symlink():
            link_path.unlink()
        os.symlink(canonical, link_path)
        resolved[name] = canonical
        tool_entries.append({"entry": entry, "canonical": canonical})

    probes: dict[str, str] = {}
    probe_env = {
        "PATH": str(dest_dir),
        "LC_ALL": "C.UTF-8",
        "LANG": "C.UTF-8",
    }

    def _probe_one(item: dict[str, Any]) -> tuple[str, str | None, dict[str, Any]]:
        entry = item["entry"]
        name = str(entry["name"])
        canonical: Path | None = item["canonical"]
        if canonical is None:
            return name, None, {"name": name, "present": False}

        version_args = entry.get("version_args", ["--version"])
        if not isinstance(version_args, list) or not all(isinstance(a, str) for a in version_args):
            raise HostPrereqError(f"invalid version_args for tool '{name}'")

        try:
            proc = subprocess.run(
                [name, *version_args],
                executable=str(dest_dir / name),
                env=probe_env,
                capture_output=True,
                text=True,
                timeout=15.0,
                check=False,
                close_fds=True,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise HostPrereqError(f"version probe failed for host tool '{name}': {exc}") from exc

        output = (proc.stdout or proc.stderr or "").strip()
        first_line = output.splitlines()[0].strip() if output else ""
        if proc.returncode != 0 or not first_line:
            raise HostPrereqError(
                f"host tool '{name}' version probe returned exit {proc.returncode}: {output!r}"
            )

        expected_prefix = str(entry.get("expected_prefix", ""))
        if expected_prefix and not first_line.startswith(expected_prefix):
            raise HostPrereqError(
                f"host tool '{name}' version probe output {first_line!r} "
                f"does not start with expected prefix {expected_prefix!r}"
            )

        min_version = entry.get("min_version")
        if isinstance(min_version, str) and min_version:
            got_tuple = parse_version_tuple(first_line)
            min_tuple = parse_version_tuple(min_version)
            if not got_tuple or got_tuple < min_tuple:
                raise HostPrereqError(
                    f"host tool '{name}' version {first_line!r} "
                    f"is below required minimum {min_version}"
                )

        binary_hash = sha256_file(canonical)
        record = {
            "name": name,
            "present": True,
            "binary_sha256": binary_hash,
            "version_probe": first_line,
        }
        return name, first_line, record

    digest_records: list[dict[str, Any]] = []
    max_workers = max(1, min(len(tool_entries), 8))
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        for name, probe_line, record in pool.map(_probe_one, tool_entries):
            if probe_line is not None:
                probes[name] = probe_line
            digest_records.append(record)

    host_tools_digest = sha256_bytes(
        json.dumps(digest_records, sort_keys=True, separators=(",", ":")).encode("utf-8")
    )
    manifest_digest = sha256_bytes(manifest_bytes + b"\n" + host_tools_digest.encode("utf-8"))
    return CuratedTools(
        dest_dir=dest_dir,
        resolved=resolved,
        probes=probes,
        host_tools_digest=host_tools_digest,
        manifest_digest=manifest_digest,
        manifest_bytes=manifest_bytes,
    )


def find_chromium_binaries(browsers_dir: Path) -> list[Path]:
    """Return sorted Chromium executable paths inside a Playwright browsers directory."""
    if not browsers_dir.is_dir():
        return []
    found: list[Path] = []
    for entry in sorted(browsers_dir.iterdir()):
        if not entry.is_dir() or not entry.name.startswith("chromium"):
            continue
        for candidate in (
            entry / "chrome-linux" / "chrome",
            entry / "chrome-linux" / "headless_shell",
            entry / "chrome-linux64" / "chrome",
            entry / "chrome-headless-shell-linux64" / "chrome-headless-shell",
        ):
            if candidate.is_file() and os.access(candidate, os.X_OK):
                found.append(candidate.resolve())
    return sorted(set(found))


def compute_runtime_tools_digest(
    curated: CuratedTools,
    *,
    venv_dir: Path | None = None,
    playwright_browsers_path: Path | None = None,
) -> tuple[str, str]:
    """Extend curated host-tool digest with venv python, ``ty``, and Playwright Chromium."""
    extra_records: list[dict[str, Any]] = [{"curated": curated.host_tools_digest}]

    def _probe_binary(label: str, path: Path, args: list[str]) -> dict[str, Any]:
        canonical = path.resolve(strict=True)
        proc = subprocess.run(
            [canonical.name, *args],
            executable=str(canonical),
            env={"LC_ALL": "C.UTF-8", "LANG": "C.UTF-8"},
            capture_output=True,
            text=True,
            timeout=15.0,
            check=False,
            close_fds=True,
        )
        ver = (proc.stdout or proc.stderr or "").strip().splitlines()
        return {
            "name": label,
            "sha256": sha256_file(canonical),
            "version": ver[0].strip() if ver else "",
        }

    if venv_dir is not None:
        vpy = venv_dir / "bin" / "python"
        if vpy.is_file():
            extra_records.append(_probe_binary("venv_python", vpy, ["--version"]))
        vty = venv_dir / "bin" / "ty"
        if vty.is_file():
            extra_records.append(_probe_binary("venv_ty", vty, ["--version"]))

    if playwright_browsers_path is not None and playwright_browsers_path.is_dir():
        for exe in find_chromium_binaries(playwright_browsers_path):
            rel = exe.relative_to(playwright_browsers_path.resolve()).as_posix()
            extra_records.append(
                {
                    "name": f"chromium:{rel}",
                    "sha256": sha256_file(exe),
                }
            )

    effective_host_digest = sha256_bytes(
        json.dumps(extra_records, sort_keys=True, separators=(",", ":")).encode("utf-8")
    )
    effective_manifest_digest = sha256_bytes(
        curated.manifest_bytes + b"\n" + effective_host_digest.encode("utf-8")
    )
    return effective_host_digest, effective_manifest_digest


def compute_gate_cache_digest(
    effective_manifest_digest: str,
    *,
    cutover: bool = False,
    scope: str = "all",
    effective_timeout: float = DEFAULT_PER_FILE_TIMEOUT_S,
) -> str:
    """Compute canonical Layer 1 ``gate-pass`` digest shared by ``gate`` and ``land``."""
    return sha256_bytes(
        json.dumps(
            {
                "manifest_digest": effective_manifest_digest,
                "cutover": cutover,
                "scope": scope,
                "timeout": round(effective_timeout, 3),
            },
            sort_keys=True,
        ).encode("utf-8")
    )


def web_dep_allowlist(lock_path: Path) -> set[str]:
    """Compute allowlisted third-party top-level entries inside ``web/node_modules``.

    Explicitly excludes workspace symlinks (``"link": true``) so workspace code can
    never enter Layer 2 ``dep-cache`` or be symlinked into the sandbox.
    """
    data = json.loads(lock_path.read_text(encoding="utf-8"))
    packages = data.get("packages", {})
    allow: set[str] = {".package-lock.json", ".bin"}
    for pkg_key, pkg_meta in packages.items():
        if not pkg_key or not pkg_key.startswith("node_modules/"):
            continue
        if isinstance(pkg_meta, dict) and pkg_meta.get("link") is True:
            continue
        remainder = pkg_key.removeprefix("node_modules/")
        parts = remainder.split("/")
        if parts[0].startswith("@") and len(parts) >= 2:
            allow.add(f"{parts[0]}/{parts[1]}")
        elif parts[0]:
            allow.add(parts[0])
    return allow


class NonInheritableFileLock:
    """OS ``flock`` wrapper opened with ``O_CLOEXEC`` and wait-time tracking.

    Lock files are intentionally never deleted so concurrent waiters always
    synchronize on the same inode.
    """

    def __init__(
        self,
        lock_path: Path,
        *,
        shared: bool = False,
        blocking: bool = True,
    ) -> None:
        self.lock_path = lock_path
        self.shared = shared
        self.blocking = blocking
        self._fd: int | None = None
        self.wait_seconds: float = 0.0
        self.acquired: bool = False

    def acquire(self) -> bool:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_CLOEXEC", 0)
        fd = os.open(str(self.lock_path), flags, 0o660)
        try:
            os.set_inheritable(fd, False)
            op = fcntl.LOCK_SH if self.shared else fcntl.LOCK_EX
            if not self.blocking:
                op |= fcntl.LOCK_NB
            start = time.monotonic()
            try:
                fcntl.flock(fd, op)
            except BlockingIOError:
                os.close(fd)
                self.wait_seconds = 0.0
                self.acquired = False
                return False
            self.wait_seconds = time.monotonic() - start
            self._fd = fd
            self.acquired = True
            return True
        except Exception:
            os.close(fd)
            raise

    def release(self) -> None:
        if self._fd is not None:
            fd = self._fd
            self._fd = None
            self.acquired = False
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)

    def __enter__(self) -> NonInheritableFileLock:
        if not self.acquire():
            raise BlockingIOError(f"lock busy: {self.lock_path}")
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.release()


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.{time.monotonic_ns()}.tmp")
    encoded = json.dumps(payload, indent=2, sort_keys=True).encode("utf-8") + b"\n"
    try:
        with tmp_path.open("wb") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            with contextlib.suppress(OSError):
                tmp_path.unlink()


def parse_test_reuse_declaration(test_file: Path) -> tuple[str, list[str]]:
    """Parse leading ``# test-reuse:`` directives from a test file.

    Returns ``("narrowed", [rel_paths...])`` or ``("whole-tree", [])``.
    Defaults to ``("whole-tree", [])`` when no directive is present.
    """
    lines = test_file.read_text(encoding="utf-8", errors="replace").splitlines()[:40]
    mode = "whole-tree"
    inputs: list[str] = []
    for raw in lines:
        stripped = raw.strip()
        if not stripped:
            continue
        if stripped.startswith("# test-reuse:"):
            directive = stripped.removeprefix("# test-reuse:").strip()
            if directive == "whole-tree":
                return ("whole-tree", [])
            if directive.startswith("inputs"):
                tokens = directive.removeprefix("inputs").strip().split()
                if not tokens:
                    raise GateFailureError(
                        f"empty '# test-reuse: inputs' directive in {test_file.name}"
                    )
                mode = "narrowed"
                inputs.extend(tokens)
            else:
                raise GateFailureError(
                    f"unknown '# test-reuse:' directive {directive!r} in {test_file.name}"
                )
    return (mode, inputs)


def expand_declared_inputs(tree_dir: Path, declared_entries: Sequence[str]) -> list[str]:
    """Expand relative file/directory paths against ``tree_dir`` into sorted rel paths."""
    tree_resolved = tree_dir.resolve()
    files: set[str] = set()
    for raw in declared_entries:
        rel = Path(raw)
        if rel.is_absolute() or ".." in rel.parts:
            raise GateFailureError(f"invalid test-reuse input path: {raw!r}")
        target = (tree_resolved / rel).resolve()
        try:
            target.relative_to(tree_resolved)
        except ValueError as exc:
            raise GateFailureError(f"test-reuse input escapes tree: {raw!r}") from exc
        if not target.exists():
            raise GateFailureError(f"declared test-reuse input does not exist: {raw!r}")
        if target.is_file():
            files.add(target.relative_to(tree_resolved).as_posix())
        elif target.is_dir():
            for child in sorted(target.rglob("*")):
                if child.is_file():
                    files.add(child.relative_to(tree_resolved).as_posix())
    return sorted(files)


class CacheStore:
    """Three-layer clone-local reuse store rooted strictly at ``<git-common-dir>/agentic-ci-cache``.

    Caller environment variables can never redirect or override the store location.
    """

    def __init__(self, git_common_dir_path: Path) -> None:
        self.root = git_common_dir_path.resolve() / "agentic-ci-cache"
        self.gate_pass_dir = self.root / "gate-pass"
        self.dep_cache_dir = self.root / "dep-cache"
        self.test_reuse_dir = self.root / "test-reuse"
        self.locks_dir = self.root / "locks"

    def _ensure_dirs(self) -> None:
        for directory in (
            self.gate_pass_dir,
            self.dep_cache_dir,
            self.test_reuse_dir,
            self.locks_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

    def _any_unit_has_sticky_fail(self, unit_keys: Sequence[str]) -> str | None:
        for ukey in unit_keys:
            if (self.test_reuse_dir / f"{ukey}.fail").is_file():
                return ukey
        return None

    # --- Layer 1: tree-level gate pass ---

    def gate_pass_path(self, tree_sha: str, digest: str) -> Path:
        return self.gate_pass_dir / f"{tree_sha}-{digest[:16]}.json"

    def has_valid_gate_pass(self, tree_sha: str, digest: str) -> dict[str, Any] | None:
        path = self.gate_pass_path(tree_sha, digest)
        if not path.is_file():
            return None
        lock = NonInheritableFileLock(
            self.locks_dir / f"gate-pass-{tree_sha[:16]}.lock", shared=False
        )
        with lock:
            if not path.is_file():
                return None
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return None
            if (
                not isinstance(payload, dict)
                or payload.get("status") != "PASS"
                or payload.get("tree") != tree_sha
                or payload.get("digest") != digest
                or payload.get("failed") != 0
                or not isinstance(payload.get("tests"), int)
                or payload["tests"] < 1
            ):
                return None
            unit_keys = payload.get("unit_keys", [])
            if not isinstance(unit_keys, list) or not all(isinstance(k, str) for k in unit_keys):
                return None
            if self._any_unit_has_sticky_fail(unit_keys) is not None:
                with contextlib.suppress(OSError):
                    path.unlink()
                return None
            return payload

    def find_valid_gate_pass_for_tree(
        self,
        tree_sha: str,
        *,
        expected_digest: str | None = None,
        expected_manifest_digest: str | None = None,
        required_scope: str | None = "all",
    ) -> dict[str, Any] | None:
        """Look up a recorded Layer 1 pass marker matching ``tree_sha`` and full-scope digest."""
        if not self.gate_pass_dir.is_dir():
            return None
        lock = NonInheritableFileLock(
            self.locks_dir / f"gate-pass-{tree_sha[:16]}.lock", shared=False
        )
        with lock:
            for candidate in sorted(self.gate_pass_dir.glob(f"{tree_sha}-*.json")):
                try:
                    payload = json.loads(candidate.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                if not isinstance(payload, dict):
                    continue
                if (
                    payload.get("status") != "PASS"
                    or payload.get("tree") != tree_sha
                    or payload.get("failed") != 0
                    or not isinstance(payload.get("tests"), int)
                    or payload["tests"] < 1
                ):
                    continue
                if expected_digest is not None and payload.get("digest") != expected_digest:
                    continue
                if (
                    expected_manifest_digest is not None
                    and payload.get("manifest_digest") != expected_manifest_digest
                ):
                    continue
                if required_scope is not None and payload.get("scope") != required_scope:
                    continue
                unit_keys = payload.get("unit_keys", [])
                if not isinstance(unit_keys, list) or not all(
                    isinstance(k, str) for k in unit_keys
                ):
                    continue
                if self._any_unit_has_sticky_fail(unit_keys) is not None:
                    with contextlib.suppress(OSError):
                        candidate.unlink()
                    continue
                return payload
        return None

    def write_gate_pass(self, tree_sha: str, digest: str, payload: Mapping[str, Any]) -> Path:
        self._ensure_dirs()
        path = self.gate_pass_path(tree_sha, digest)
        lock = NonInheritableFileLock(
            self.locks_dir / f"gate-pass-{tree_sha[:16]}.lock", shared=False
        )
        with lock:
            raw_keys = payload.get("unit_keys", [])
            unit_keys = [str(k) for k in raw_keys] if isinstance(raw_keys, Sequence) else []
            bad_unit = self._any_unit_has_sticky_fail(unit_keys)
            if bad_unit is not None:
                for stale in self.gate_pass_dir.glob(f"{tree_sha}-*.json"):
                    with contextlib.suppress(OSError):
                        stale.unlink()
                raise FlakyDetectedError(
                    f"FLAKY: refusing to write gate-pass for tree {tree_sha[:12]} "
                    f"because unit key {bad_unit[:12]} has a sticky .fail marker"
                )
            record = dict(payload)
            record["tree"] = tree_sha
            record["digest"] = digest
            record["unit_keys"] = sorted(set(unit_keys))
            record["status"] = "PASS"
            record["recorded_at"] = utc_now_iso()
            _atomic_write_json(path, record)
        return path

    def invalidate_tree_pass(self, tree_sha: str) -> None:
        if not self.gate_pass_dir.is_dir():
            return
        lock = NonInheritableFileLock(
            self.locks_dir / f"gate-pass-{tree_sha[:16]}.lock", shared=False
        )
        with lock:
            for path in self.gate_pass_dir.glob(f"{tree_sha}-*.json"):
                with contextlib.suppress(OSError):
                    path.unlink()

    # --- Layer 2: third-party dependency cache ---

    @staticmethod
    def compute_dep_cache_key(
        lockfiles: Mapping[str, bytes],
        manifest_bytes: bytes,
        host_tools_digest: str,
    ) -> str:
        hasher = hashlib.sha256()
        hasher.update(f"os={sys.platform}|arch={platform.machine()}\n".encode())
        hasher.update(b"manifest=" + sha256_bytes(manifest_bytes).encode() + b"\n")
        hasher.update(b"host_tools=" + host_tools_digest.encode() + b"\n")
        for name in sorted(lockfiles):
            hasher.update(f"lock:{name}={sha256_bytes(lockfiles[name])}\n".encode())
        return hasher.hexdigest()

    def _validate_dep_entry(self, entry_dir: Path, expected_key: str) -> bool:
        meta_path = entry_dir / "meta.json"
        data_dir = entry_dir / "data"
        if not meta_path.is_file() or not data_dir.is_dir():
            return False
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        if not isinstance(meta, dict) or meta.get("key") != expected_key:
            return False
        checksums = meta.get("checksums")
        if not isinstance(checksums, dict) or not checksums:
            return False
        for rel_path, expected_sha in checksums.items():
            target = data_dir / rel_path
            if not target.is_file() or sha256_file(target) != expected_sha:
                return False
        return True

    def invalidate_dep_cache_entry(self, key: str) -> bool:
        """Self-heal/delete a corrupt dep-cache entry under non-blocking exclusive lock."""
        self._ensure_dirs()
        entry_dir = self.dep_cache_dir / key
        if not entry_dir.exists():
            return False
        lock_path = self.locks_dir / f"dep-{key[:16]}.lock"
        heal_lock = NonInheritableFileLock(lock_path, shared=False, blocking=False)
        if not heal_lock.acquire():
            return False
        try:
            shutil.rmtree(entry_dir, ignore_errors=True)
            return True
        finally:
            heal_lock.release()

    @contextlib.contextmanager
    def acquire_dep_cache_read(self, key: str) -> Iterator[Path | None]:
        """Acquire a non-blocking shared read lock on a Layer 2 entry.

        Yields the cached ``data`` directory on a validated hit, or ``None``
        immediately on miss, lock contention, or corruption (releasing ``LOCK_SH``
        before self-healing under non-blocking ``LOCK_EX``).
        """
        self._ensure_dirs()
        entry_dir = self.dep_cache_dir / key
        if not entry_dir.is_dir():
            yield None
            return

        lock_path = self.locks_dir / f"dep-{key[:16]}.lock"
        lock = NonInheritableFileLock(lock_path, shared=True, blocking=False)
        if not lock.acquire():
            yield None
            return

        valid = False
        try:
            valid = self._validate_dep_entry(entry_dir, key)
            if valid:
                with contextlib.suppress(OSError):
                    (entry_dir / "last_used").write_text(str(time.time_ns()), encoding="utf-8")
                yield entry_dir / "data"
                return
        finally:
            lock.release()

        # LOCK_SH is now released; safe to self-heal under non-blocking LOCK_EX.
        if not valid:
            self.invalidate_dep_cache_entry(key)
            yield None

    def publish_dep_cache(
        self,
        key: str,
        source_dir: Path,
        allowlist: set[str],
        *,
        checksum_files: Sequence[str] = (),
        max_entries: int = 8,
    ) -> bool:
        """Publish allowlisted third-party dependency directories with non-blocking lock + LRU."""
        self._ensure_dirs()
        publish_lock = NonInheritableFileLock(
            self.locks_dir / "dep-cache-publish.lock", shared=False, blocking=False
        )
        if not publish_lock.acquire():
            return False

        try:
            entry_dir = self.dep_cache_dir / key
            key_lock = NonInheritableFileLock(
                self.locks_dir / f"dep-{key[:16]}.lock", shared=False, blocking=False
            )
            if not key_lock.acquire():
                return False
            try:
                if entry_dir.is_dir() and self._validate_dep_entry(entry_dir, key):
                    with contextlib.suppress(OSError):
                        (entry_dir / "last_used").write_text(str(time.time_ns()), encoding="utf-8")
                    return True

                staging = (
                    self.dep_cache_dir
                    / f".staging-{key[:16]}-{os.getpid()}-{time.monotonic_ns()}"
                )
                data_dir = staging / "data"
                data_dir.mkdir(parents=True, exist_ok=True)
                try:
                    copied_any = False
                    for rel_name in sorted(allowlist):
                        src = source_dir / rel_name
                        if not src.exists():
                            continue
                        dst = data_dir / rel_name
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        if src.is_symlink():
                            os.symlink(os.readlink(src), dst)
                        elif src.is_dir():
                            shutil.copytree(src, dst, symlinks=True)
                        else:
                            shutil.copy2(src, dst)
                        copied_any = True
                    if not copied_any:
                        shutil.rmtree(staging, ignore_errors=True)
                        return False

                    checksums: dict[str, str] = {}
                    for rel_file in checksum_files:
                        candidate = data_dir / rel_file
                        if candidate.is_file():
                            checksums[rel_file] = sha256_file(candidate)
                    if not checksums:
                        for file_path in sorted(data_dir.rglob("*")):
                            if file_path.is_file() and not file_path.is_symlink():
                                rel_posix = file_path.relative_to(data_dir).as_posix()
                                checksums[rel_posix] = sha256_file(file_path)
                                if len(checksums) >= 16:
                                    break

                    _atomic_write_json(
                        staging / "meta.json",
                        {
                            "key": key,
                            "allowlist": sorted(allowlist),
                            "checksums": checksums,
                            "published_at": utc_now_iso(),
                        },
                    )
                    (staging / "last_used").write_text(str(time.time_ns()), encoding="utf-8")
                    if entry_dir.exists():
                        shutil.rmtree(entry_dir, ignore_errors=True)
                    os.replace(staging, entry_dir)
                except Exception:
                    shutil.rmtree(staging, ignore_errors=True)
                    raise
            finally:
                key_lock.release()

            self._evict_dep_cache_lru(max_entries=max_entries, keep_key=key)
            return True
        finally:
            publish_lock.release()

    def _evict_dep_cache_lru(self, *, max_entries: int, keep_key: str) -> None:
        entries: list[tuple[int, Path]] = []
        for child in self.dep_cache_dir.iterdir():
            if not child.is_dir() or child.name.startswith("."):
                continue
            stamp_path = child / "last_used"
            try:
                stamp = int(stamp_path.read_text(encoding="utf-8").strip())
            except (OSError, ValueError):
                stamp = int(child.stat().st_mtime_ns)
            entries.append((stamp, child))
        if len(entries) <= max_entries:
            return
        entries.sort(key=lambda item: item[0])
        to_remove = len(entries) - max_entries
        removed = 0
        for _, candidate in entries:
            if removed >= to_remove:
                break
            if candidate.name == keep_key:
                continue
            key_lock = NonInheritableFileLock(
                self.locks_dir / f"dep-{candidate.name[:16]}.lock", shared=False, blocking=False
            )
            if not key_lock.acquire():
                continue
            try:
                shutil.rmtree(candidate, ignore_errors=True)
                removed += 1
            finally:
                key_lock.release()

    # --- Layer 3: per-check and per-test pass reuse ---

    @staticmethod
    def compute_test_reuse_key(
        tree_dir: Path,
        input_paths: Sequence[str],
        *,
        tools_digest: str,
        manifest_digest: str,
        host_tools_digest: str,
        timeout_s: float,
        fixed_env: Mapping[str, str],
        unit_id: str,
    ) -> str:
        """Compute complete Layer 3 cache key over committed inputs, tools, env, and limits."""
        hasher = hashlib.sha256()
        hasher.update(f"unit={unit_id}\n".encode())
        hasher.update(f"tools={tools_digest}\n".encode())
        hasher.update(f"manifest={manifest_digest}\n".encode())
        hasher.update(f"host_tools={host_tools_digest}\n".encode())
        hasher.update(f"timeout_s={timeout_s:.3f}\n".encode())
        for env_key in sorted(fixed_env):
            hasher.update(f"env:{env_key}={fixed_env[env_key]}\n".encode())
        for rel in sorted(set(input_paths)):
            full = tree_dir / rel
            st = full.lstat()
            mode = stat.S_IMODE(st.st_mode)
            if stat.S_ISLNK(st.st_mode):
                content_digest = sha256_bytes(os.readlink(full).encode("utf-8"))
            else:
                content_digest = sha256_file(full)
            hasher.update(f"file:{rel}|{mode:o}|{content_digest}\n".encode())
        return hasher.hexdigest()

    def _test_reuse_paths(self, key: str) -> tuple[Path, Path, Path]:
        pass_path = self.test_reuse_dir / f"{key}.pass"
        fail_path = self.test_reuse_dir / f"{key}.fail"
        lock_path = self.locks_dir / f"test-reuse-{key[:16]}.lock"
        return pass_path, fail_path, lock_path

    def lookup_test_reuse(self, key: str, *, allow_reuse: bool) -> dict[str, Any] | None:
        """Return verified Layer 3 pass evidence on a valid hit, else ``None``."""
        self._ensure_dirs()
        pass_path, fail_path, lock_path = self._test_reuse_paths(key)
        with NonInheritableFileLock(lock_path, shared=True):
            if fail_path.is_file():
                return None
            if not allow_reuse or not pass_path.is_file():
                return None
            try:
                payload = json.loads(pass_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return None
            if (
                not isinstance(payload, dict)
                or payload.get("key") != key
                or not isinstance(payload.get("tests_run"), int)
                or payload["tests_run"] < 1
                or payload.get("passed") != payload["tests_run"]
                or payload.get("failed") != 0
                or payload.get("skipped") != 0
                or not isinstance(payload.get("test_files"), list)
                or not payload["test_files"]
            ):
                return None
            return payload

    def record_test_failure(
        self,
        key: str,
        *,
        unit_id: str,
        summary: str,
        tree_sha: str,
        is_host_prereq: bool = False,
    ) -> None:
        """Record a sticky ``.fail`` marker unless classified as a host-prerequisite failure."""
        if is_host_prereq:
            return
        self._ensure_dirs()
        pass_path, fail_path, lock_path = self._test_reuse_paths(key)
        with NonInheritableFileLock(lock_path, shared=False):
            if pass_path.is_file():
                with contextlib.suppress(OSError):
                    pass_path.unlink()
            _atomic_write_json(
                fail_path,
                {
                    "key": key,
                    "unit_id": unit_id,
                    "summary": summary,
                    "tree": tree_sha,
                    "recorded_at": utc_now_iso(),
                },
            )
        self.invalidate_tree_pass(tree_sha)

    def record_test_pass_or_flaky(
        self,
        key: str,
        *,
        unit_id: str,
        evidence: Mapping[str, Any],
        tree_sha: str,
    ) -> None:
        """Re-check sticky ``.fail`` under exclusive lock; raise ``FlakyDetectedError`` on hit."""
        self._ensure_dirs()
        pass_path, fail_path, lock_path = self._test_reuse_paths(key)
        with NonInheritableFileLock(lock_path, shared=False):
            if fail_path.is_file():
                prior_summary = ""
                try:
                    prior = json.loads(fail_path.read_text(encoding="utf-8"))
                    prior_summary = str(prior.get("summary", ""))
                except (OSError, json.JSONDecodeError):
                    prior_summary = "previous failure"
                self.invalidate_tree_pass(tree_sha)
                raise FlakyDetectedError(
                    f"FLAKY: test key {key[:12]} ({unit_id}) previously failed "
                    f"({prior_summary}) and passed now under identical inputs"
                )
            record = dict(evidence)
            record["key"] = key
            record["unit_id"] = unit_id
            record["recorded_at"] = utc_now_iso()
            _atomic_write_json(pass_path, record)

    @staticmethod
    def materialize_isolated_view(
        tree_dir: Path,
        declared_inputs: Sequence[str],
        view_dir: Path,
    ) -> None:
        """Populate ``view_dir`` with ONLY ``declared_inputs`` from ``tree_dir``."""
        tree_resolved = tree_dir.resolve()
        view_dir.mkdir(parents=True, exist_ok=True)
        for rel in sorted(set(declared_inputs)):
            rel_path = Path(rel)
            if rel_path.is_absolute() or ".." in rel_path.parts:
                raise GateFailureError(f"unsafe declared input path: {rel!r}")
            src = (tree_resolved / rel_path).resolve()
            try:
                src.relative_to(tree_resolved)
            except ValueError as exc:
                raise GateFailureError(f"declared input escapes tree: {rel!r}") from exc
            if not src.exists():
                raise GateFailureError(f"missing declared input: {rel!r}")
            dst = view_dir / rel_path
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)


# --- Gate Summary & Suite Reconciliation ---

GATE_SUMMARY_PREFIX = "GATE_SUMMARY:"


def format_gate_summary(
    *,
    status: str,
    commit: str,
    tree: str,
    checks: int,
    tests: int,
    failed: int,
    cached: int,
    duration_s: float,
) -> str:
    return (
        f"{GATE_SUMMARY_PREFIX} status={status} commit={commit} tree={tree} "
        f"checks={checks} tests={tests} failed={failed} cached={cached} "
        f"duration_s={duration_s:.2f}"
    )


def parse_and_verify_gate_summary(
    output: str,
    exit_code: int,
    *,
    expected_commit: str | None = None,
    expected_tree: str | None = None,
) -> dict[str, str]:
    """Require exactly one strict ``GATE_SUMMARY:`` line agreeing with ``exit_code``."""
    matches = [
        line.removeprefix(GATE_SUMMARY_PREFIX).strip()
        for line in output.splitlines()
        if line.startswith(GATE_SUMMARY_PREFIX)
    ]
    if len(matches) == 0:
        raise GateFailureError("missing GATE_SUMMARY line from gate output")
    if len(matches) > 1:
        raise GateFailureError(f"duplicate GATE_SUMMARY lines ({len(matches)}) in gate output")

    fields: dict[str, str] = {}
    for token in matches[0].split():
        if "=" not in token:
            raise GateFailureError(f"malformed GATE_SUMMARY token: {token!r}")
        key, val = token.split("=", 1)
        fields[key] = val

    required_keys = (
        "status",
        "commit",
        "tree",
        "checks",
        "tests",
        "failed",
        "cached",
        "duration_s",
    )
    missing = [k for k in required_keys if k not in fields]
    if missing:
        raise GateFailureError(f"GATE_SUMMARY missing fields: {', '.join(missing)}")

    status = fields["status"]
    try:
        checks = int(fields["checks"])
        tests = int(fields["tests"])
        failed = int(fields["failed"])
        int(fields["cached"])
        float(fields["duration_s"])
    except ValueError as exc:
        raise GateFailureError(f"non-numeric count in GATE_SUMMARY: {matches[0]}") from exc

    if exit_code == EXIT_PASS:
        if status != "PASS" or failed != 0 or tests < 1 or checks < 1:
            raise GateFailureError(
                f"exit 0 disagrees with GATE_SUMMARY ({matches[0]}): "
                "PASS requires failed=0, tests>=1, checks>=1"
            )
    elif exit_code == EXIT_PREREQ:
        if status != "PREREQ":
            raise GateFailureError(f"exit 2 disagrees with GATE_SUMMARY status={status!r}")
    else:
        if status != "FAIL":
            raise GateFailureError(
                f"exit {exit_code} disagrees with GATE_SUMMARY status={status!r}"
            )

    if expected_commit and fields["commit"] != expected_commit:
        raise GateFailureError(
            f"GATE_SUMMARY commit {fields['commit']} != expected {expected_commit}"
        )
    if expected_tree and fields["tree"] != expected_tree:
        raise GateFailureError(f"GATE_SUMMARY tree {fields['tree']} != expected {expected_tree}")

    return fields


def judge_pytest_junit(
    xml_path: Path, expected_file: str, exit_code: int
) -> dict[str, Any]:
    """Strictly validate a pytest JUnit XML report against its exit code."""
    if not xml_path.is_file():
        raise GateFailureError(f"{expected_file}: missing JUnit XML report (truncated run)")
    raw = xml_path.read_text(encoding="utf-8", errors="replace").strip()
    if not raw:
        raise GateFailureError(f"{expected_file}: empty JUnit XML report (truncated run)")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise GateFailureError(f"{expected_file}: malformed JUnit XML: {exc}") from exc

    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    if not suites:
        raise GateFailureError(f"{expected_file}: JUnit XML contains no testsuite")

    tests = failures = errors = skipped = 0
    seen_names: set[tuple[str, str]] = set()
    testcase_count = 0
    for suite in suites:
        try:
            tests += int(suite.attrib.get("tests", "0"))
            failures += int(suite.attrib.get("failures", "0"))
            errors += int(suite.attrib.get("errors", "0"))
            skipped += int(suite.attrib.get("skipped", "0"))
        except ValueError as exc:
            raise GateFailureError(f"{expected_file}: invalid testsuite count: {exc}") from exc
        for case in suite.findall("testcase"):
            testcase_count += 1
            ident = (case.attrib.get("classname", ""), case.attrib.get("name", ""))
            if ident in seen_names:
                raise GateFailureError(f"{expected_file}: duplicate test case {ident!r}")
            seen_names.add(ident)
            if case.find("skipped") is not None:
                skipped = max(skipped, 1)

    if tests < 1 or testcase_count < 1:
        raise GateFailureError(f"{expected_file}: zero test cases executed")
    if tests != testcase_count:
        raise GateFailureError(
            f"{expected_file}: testsuite tests={tests} disagrees with "
            f"testcase count={testcase_count}"
        )
    if skipped > 0:
        raise GateFailureError(f"{expected_file}: {skipped} skipped test(s) forbidden")
    if failures > 0 or errors > 0 or exit_code != 0:
        raise GateFailureError(
            f"{expected_file}: tests={tests}, failures={failures}, "
            f"errors={errors}, exit={exit_code}"
        )
    return {
        "test_files": [expected_file],
        "tests_run": tests,
        "passed": tests,
        "failed": 0,
        "skipped": 0,
    }


def judge_vitest_json(
    json_path: Path, expected_files: Sequence[str], exit_code: int
) -> dict[str, Any]:
    """Strictly reconcile Vitest JSON output against every expected ``.test.ts`` file."""
    if not json_path.is_file():
        raise GateFailureError("vitest: missing JSON report (truncated run)")
    try:
        report = json.loads(json_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GateFailureError(f"vitest: invalid JSON report: {exc}") from exc

    test_results = report.get("testResults")
    if not isinstance(test_results, list):
        raise GateFailureError("vitest: report missing testResults list")

    ran_names = [str(item.get("name", "")) for item in test_results if isinstance(item, dict)]
    absent = [exp for exp in expected_files if not any(r.endswith(exp) for r in ran_names)]
    if absent:
        raise GateFailureError("vitest: test files did not run: " + ", ".join(absent))

    total = int(report.get("numTotalTests", 0))
    passed = int(report.get("numPassedTests", 0))
    if not report.get("success") or total < 1 or exit_code != 0:
        raise GateFailureError(
            f"vitest: failed or empty run ({passed} of {total} passed, exit={exit_code})"
        )

    zero_case_files: list[str] = []
    non_passing: list[str] = []
    for file_res in test_results:
        assertions = file_res.get("assertionResults", [])
        if not assertions:
            zero_case_files.append(str(file_res.get("name", "<unknown>")))
        for assertion in assertions:
            if assertion.get("status") != "passed":
                non_passing.append(str(assertion.get("fullName", "<unnamed>")))

    if zero_case_files:
        raise GateFailureError(
            "vitest: test file(s) executed zero cases: " + ", ".join(zero_case_files)
        )
    if non_passing or passed != total:
        raise GateFailureError(
            "vitest: not every test passed: " + "; ".join(non_passing or [f"{passed}/{total}"])
        )
    return {
        "test_files": list(expected_files),
        "tests_run": total,
        "passed": passed,
        "failed": 0,
        "skipped": 0,
    }


_JOURNEY_NAME_RE = re.compile(r"\bname\s*:\s*(['\"])([^'\"\n]+)\1")


def judge_journeys_json(
    json_path: Path,
    exit_code: int,
    *,
    expected_journey_files: Sequence[str] | None = None,
    tree_dir: Path | None = None,
) -> dict[str, Any]:
    """Strictly verify Playwright journeys completion JSON and per-file coverage."""
    if not json_path.is_file():
        raise GateFailureError("journeys: missing results.json (truncated run)")
    try:
        report = json.loads(json_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GateFailureError(f"journeys: invalid results.json: {exc}") from exc

    results = report.get("results", [])
    expected = int(report.get("expected", 0))
    failed = int(report.get("failed", 0))
    complete = bool(report.get("complete", False))
    if not complete or expected < 1 or not isinstance(results, list) or len(results) != expected:
        raise GateFailureError(
            f"journeys did not finish cleanly: complete={complete}, "
            f"ran={len(results)} of {expected}"
        )
    if failed != 0 or exit_code != 0:
        bad = [
            f"{item.get('name')}: {item.get('error')}"
            for item in results
            if not item.get("ok")
        ]
        raise GateFailureError("journeys failed: " + ("; ".join(bad) or f"exit={exit_code}"))

    ran_names = {str(item.get("name", "")) for item in results if isinstance(item, dict)}
    if expected_journey_files and tree_dir is not None:
        for rel in expected_journey_files:
            jpath = tree_dir / rel
            if not jpath.is_file():
                continue
            text = jpath.read_text(encoding="utf-8", errors="replace")
            declared = {m.group(2) for m in _JOURNEY_NAME_RE.finditer(text)}
            if not declared:
                raise GateFailureError(f"journeys: {rel} declares zero named journeys")
            if not (declared & ran_names):
                raise GateFailureError(
                    f"journeys: {rel} contributed zero executed journeys in results.json"
                )

    return {
        "test_files": list(expected_journey_files)
        if expected_journey_files
        else [str(item.get("name", "journey")) for item in results],
        "tests_run": len(results),
        "passed": len(results),
        "failed": 0,
        "skipped": 0,
    }


# --- Phase 2 Offline Structural Guards ---

_JS_HIDDEN_RE = re.compile(
    r"\b(?:it|test|describe)\s*\.\s*(?:skip|only|todo|fails|skipIf|runIf|concurrent\.skip)\b"
    r"|\b(?:xit|xdescribe|fit|fdescribe)\s*\("
    r"|\bretry\s*:\s*[1-9]"
)
_PY_HIDDEN_RE = re.compile(
    r"\bpytest\s*\.\s*(?:mark\s*\.\s*)?(?:skip|skipif|xfail|importorskip|flaky)\b"
    r"|\bunittest\s*\.\s*skip(?:If|Unless)?\b"
    r"|@\s*flaky\b"
)

ALLOWED_WEB_TEST_HELPERS = frozenset({"helpers.ts"})
_FORBIDDEN_PYTEST_ATTRS = frozenset({"skip", "skipif", "xfail", "importorskip", "flaky"})
_FORBIDDEN_UNITTEST_ATTRS = frozenset({"skip", "skipIf", "skipUnless", "expectedFailure"})


def _dotted_expr_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _dotted_expr_name(node.value)
        return f"{parent}.{node.attr}" if parent else None
    if isinstance(node, ast.Call):
        return _dotted_expr_name(node.func)
    return None


def _ast_scan_python_test_file(py_path: Path, rel: str) -> list[str]:
    """Detect duplicate test functions and aliased/imported skip/xfail/flaky directives."""
    problems: list[str] = []
    source = py_path.read_text(encoding="utf-8", errors="replace")
    try:
        tree = ast.parse(source, filename=rel)
    except SyntaxError as exc:
        return [f"syntax error in test file {rel}:{exc.lineno}: {exc.msg}"]

    # Track aliases to pytest / pytest.mark / unittest / direct forbidden imports.
    pytest_aliases: set[str] = {"pytest"}
    mark_aliases: set[str] = set()
    unittest_aliases: set[str] = {"unittest"}
    direct_forbidden: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                bound = alias.asname or alias.name
                if alias.name == "pytest":
                    pytest_aliases.add(bound)
                elif alias.name == "unittest":
                    unittest_aliases.add(bound)
                elif alias.name == "flaky":
                    direct_forbidden.add(bound)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            for alias in node.names:
                bound = alias.asname or alias.name
                if mod == "pytest":
                    if alias.name == "mark":
                        mark_aliases.add(bound)
                    elif alias.name in _FORBIDDEN_PYTEST_ATTRS:
                        direct_forbidden.add(bound)
                elif mod == "pytest.mark":
                    if alias.name in _FORBIDDEN_PYTEST_ATTRS:
                        direct_forbidden.add(bound)
                elif (
                    (mod == "unittest" and alias.name in _FORBIDDEN_UNITTEST_ATTRS)
                    or (mod == "flaky" and alias.name == "flaky")
                ):
                    direct_forbidden.add(bound)

    def _is_forbidden_dotted(dotted: str) -> bool:
        parts = dotted.split(".")
        if parts[0] in direct_forbidden:
            return True
        if parts[0] in pytest_aliases:
            if len(parts) >= 2 and parts[1] in _FORBIDDEN_PYTEST_ATTRS:
                return True
            if len(parts) >= 3 and parts[1] == "mark" and parts[2] in _FORBIDDEN_PYTEST_ATTRS:
                return True
        if parts[0] in mark_aliases and len(parts) >= 2 and parts[1] in _FORBIDDEN_PYTEST_ATTRS:
            return True
        return (
            parts[0] in unittest_aliases
            and len(parts) >= 2
            and parts[1] in _FORBIDDEN_UNITTEST_ATTRS
        )

    def _check_scope(body: Sequence[ast.stmt], scope_label: str) -> None:
        seen_tests: dict[str, int] = {}
        for stmt in body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if stmt.name.startswith("test_"):
                    if stmt.name in seen_tests:
                        problems.append(
                            f"duplicate test definition '{stmt.name}' in {rel}:{stmt.lineno} "
                            f"(first defined at line {seen_tests[stmt.name]} in {scope_label})"
                        )
                    else:
                        seen_tests[stmt.name] = stmt.lineno
                for dec in stmt.decorator_list:
                    dotted = _dotted_expr_name(dec)
                    if dotted and _is_forbidden_dotted(dotted):
                        problems.append(
                            f"hidden/skipped test decorator @{dotted} at {rel}:{dec.lineno}"
                        )
            elif isinstance(stmt, ast.ClassDef):
                for dec in stmt.decorator_list:
                    dotted = _dotted_expr_name(dec)
                    if dotted and _is_forbidden_dotted(dotted):
                        problems.append(
                            f"hidden/skipped class decorator @{dotted} at {rel}:{dec.lineno}"
                        )
                _check_scope(stmt.body, f"class {stmt.name}")

    _check_scope(tree.body, "module")

    # Also detect direct calls to aliased skip/xfail/importorskip anywhere in AST.
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            dotted = _dotted_expr_name(node.func)
            if dotted and _is_forbidden_dotted(dotted):
                problems.append(
                    f"hidden/skipped test call {dotted}() at {rel}:{node.lineno}"
                )

    return problems


def scan_hidden_tests(
    tree_dir: Path,
    *,
    gated_python_tests: Sequence[str] | None = None,
    is_full_repo: bool = True,
) -> list[str]:
    """Detect skip/only/xfail/flaky/duplicate directives and unrecognized files in test dirs."""
    problems: list[str] = []

    def _scan_dir_entries(
        rel_dir: str,
        *,
        is_valid_name: Any,
        pattern: re.Pattern[str],
        scan_exts: tuple[str, ...],
    ) -> None:
        base = tree_dir / rel_dir
        if not base.exists():
            return
        for entry in sorted(base.rglob("*")):
            if entry.is_dir() and not entry.is_symlink():
                continue
            rel = entry.relative_to(tree_dir).as_posix()
            if entry.is_symlink() or not entry.is_file():
                problems.append(f"unrecognized non-regular or symlink entry in test dir: {rel}")
                continue
            if not is_valid_name(entry.name):
                problems.append(f"unrecognized or disabled file in test dir: {rel}")
                continue
            if entry.name.endswith(scan_exts):
                for line_no, line in enumerate(
                    entry.read_text(encoding="utf-8", errors="replace").splitlines(), 1
                ):
                    if pattern.search(line):
                        problems.append(
                            f"hidden/skipped test directive at {rel}:{line_no}: {line.strip()}"
                        )

    _scan_dir_entries(
        "web/test",
        is_valid_name=lambda n: n.endswith(".test.ts") or n in ALLOWED_WEB_TEST_HELPERS,
        pattern=_JS_HIDDEN_RE,
        scan_exts=(".ts",),
    )
    _scan_dir_entries(
        "web/journeys",
        is_valid_name=lambda n: n.endswith(".mjs"),
        pattern=_JS_HIDDEN_RE,
        scan_exts=(".mjs",),
    )

    py_files: list[Path] = []
    if is_full_repo:
        # Catch disabled/renamed/symlink variants of gated Python suites inside src/test/.
        src_test_dir = tree_dir / "src" / "test"
        if src_test_dir.is_dir():
            for entry in sorted(src_test_dir.iterdir()):
                if entry.is_dir() and not entry.is_symlink():
                    continue
                name = entry.name
                rel = entry.relative_to(tree_dir).as_posix()
                if any(base in name for base in GATED_PY_TEST_BASES):
                    if entry.is_symlink() or not entry.is_file():
                        problems.append(f"unrecognized symlink gated Python test: {rel}")
                    elif not name.endswith(".py") or not name.startswith("test_"):
                        problems.append(
                            f"disabled or renamed gated Python test file: {rel}"
                        )

    if gated_python_tests is not None:
        py_files = [tree_dir / rel for rel in gated_python_tests]
    elif is_full_repo:
        py_files = sorted((tree_dir / "src/test").glob("test_agentic_ci_*.py"))
        for fixed in (
            "src/test/test_home_products.py",
            "src/test/test_map_assets.py",
            "src/test/test_ci_quality_gates.py",
            "src/test/test_project_shape.py",
            "src/test/test_openspec_traceability.py",
        ):
            candidate = tree_dir / fixed
            if candidate.exists():
                py_files.append(candidate)
    else:
        for test_root in ("src/test", "tests"):
            _scan_dir_entries(
                test_root,
                is_valid_name=lambda n: (
                    (n.startswith("test_") and n.endswith(".py"))
                    or n in {"conftest.py", "__init__.py"}
                ),
                pattern=_PY_HIDDEN_RE,
                scan_exts=(".py",),
            )
            root_path = tree_dir / test_root
            if root_path.is_dir():
                py_files.extend(sorted(root_path.rglob("test_*.py")))

    seen_py: set[Path] = set()
    for py_path in py_files:
        if py_path in seen_py or not py_path.exists():
            continue
        seen_py.add(py_path)
        rel = py_path.relative_to(tree_dir).as_posix()
        if py_path.is_symlink() or not py_path.is_file():
            problems.append(f"unrecognized non-regular or symlink Python test: {rel}")
            continue
        for line_no, line in enumerate(
            py_path.read_text(encoding="utf-8", errors="replace").splitlines(), 1
        ):
            if _PY_HIDDEN_RE.search(line):
                problems.append(
                    f"hidden/skipped test directive at {rel}:{line_no}: {line.strip()}"
                )
        problems.extend(_ast_scan_python_test_file(py_path, rel))

    return problems


_TS_IMPORT_RE = re.compile(
    r"""(?:import|export)\s+(?:[^'"]*?\s+from\s+)?['"]([^'"]+)['"]|import\s*\(\s*['"]([^'"]+)['"]\s*\)"""
)


def _package_parts_for_python_file(py_path: Path, tree_dir: Path) -> list[str]:
    """Return dotted package components for ``py_path`` relative to ``src/`` or ``tree_dir``."""
    src_root = tree_dir / "src"
    try:
        rel = py_path.relative_to(src_root)
    except ValueError:
        rel = py_path.relative_to(tree_dir)
    parts = list(rel.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        return parts[:-1]
    return parts[:-1]


def _python_imports_with_lines(py_path: Path, tree_dir: Path) -> list[tuple[int, str]]:
    """Extract absolute and resolved relative imports from ``py_path``."""
    source = py_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(py_path))
    pkg_parts = _package_parts_for_python_file(py_path, tree_dir)
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            if node.level > 0:
                up = node.level - 1
                base_parts = pkg_parts[: len(pkg_parts) - up] if up <= len(pkg_parts) else []
                mod_parts = [*base_parts, *(node.module.split(".") if node.module else [])]
                resolved_mod = ".".join(p for p in mod_parts if p)
            else:
                resolved_mod = node.module or ""
            if resolved_mod:
                found.append((node.lineno, resolved_mod))
            for alias in node.names:
                if resolved_mod:
                    found.append((node.lineno, f"{resolved_mod}.{alias.name}"))
                else:
                    found.append((node.lineno, alias.name))
    return found


def check_module_dependency_direction(tree_dir: Path) -> list[str]:
    """Enforce RFC 0005 and web core layer boundaries offline via AST and TS import scan."""
    violations: list[str] = []

    web_core = tree_dir / "web" / "src" / "core"
    if web_core.is_dir():
        for ts_file in sorted(web_core.rglob("*")):
            if not ts_file.is_file() or ts_file.suffix not in {".ts", ".tsx"}:
                continue
            rel = ts_file.relative_to(tree_dir).as_posix()
            text = ts_file.read_text(encoding="utf-8", errors="replace")
            for match in _TS_IMPORT_RE.finditer(text):
                spec = match.group(1) or match.group(2) or ""
                line_no = text[: match.start()].count("\n") + 1
                if (
                    spec in {"react", "react-dom", "maplibre-gl"}
                    or spec.startswith(("react/", "react-dom/", "maplibre-gl/"))
                    or re.search(r"(^|/)(ui|map|agent)(/|$)", spec)
                ):
                    violations.append(
                        f"forbidden dependency in {rel}:{line_no}: "
                        f"web/src/core cannot import {spec!r}"
                    )

    home_products = tree_dir / "src" / "main" / "home_products"
    if home_products.is_dir():
        forbidden_hp = ("sqlalchemy", "fastapi", "main.db", "main.webservice")
        for py_file in sorted(home_products.rglob("*.py")):
            rel = py_file.relative_to(tree_dir).as_posix()
            for line_no, mod in _python_imports_with_lines(py_file, tree_dir):
                if any(mod == bad or mod.startswith(f"{bad}.") for bad in forbidden_hp):
                    violations.append(
                        f"forbidden dependency in {rel}:{line_no}: "
                        f"src/main/home_products cannot import {mod!r}"
                    )

    public_export = tree_dir / "src" / "main" / "public_export"
    if public_export.is_dir():
        for py_file in sorted(public_export.rglob("*.py")):
            rel = py_file.relative_to(tree_dir).as_posix()
            for line_no, mod in _python_imports_with_lines(py_file, tree_dir):
                if mod == "main.webservice.routes" or mod.startswith("main.webservice.routes."):
                    violations.append(
                        f"forbidden dependency in {rel}:{line_no}: "
                        f"src/main/public_export cannot import {mod!r} (RFC 0005)"
                    )

    return violations


def _github_heading_slug(text: str) -> str:
    slug = text.strip().lower()
    slug = re.sub(r"`([^`]+)`", r"\1", slug)
    slug = re.sub(r"[^\w\s-]", "", slug)
    slug = re.sub(r"\s+", "-", slug)
    return slug


def _extract_markdown_anchors(path: Path) -> set[str]:
    anchors: set[str] = set()
    counts: dict[str, int] = {}
    in_fence = False
    fence_char = ""
    fence_len = 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        fm = re.match(r"^\s*(`{3,}|~{3,})", line)
        if fm:
            tok = fm.group(1)
            if not in_fence:
                in_fence, fence_char, fence_len = True, tok[0], len(tok)
            elif (
                tok[0] == fence_char
                and len(tok) >= fence_len
                and not line.strip()[len(tok) :].strip()
            ):
                in_fence = False
            continue
        if in_fence:
            continue
        heading_match = re.match(r"^#{1,6}\s+(.+?)\s*#*$", line)
        if heading_match:
            slug = _github_heading_slug(heading_match.group(1))
            if slug in counts:
                counts[slug] += 1
                anchors.add(f"{slug}-{counts[slug]}")
            else:
                counts[slug] = 0
                anchors.add(slug)
    return anchors


_MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")


def check_documentation_integrity(tree_dir: Path) -> tuple[list[str], list[str]]:
    """Verify opening H1, balanced fences, relative links, and local anchors in guarded docs."""
    errors: list[str] = []
    advisories: list[str] = []
    tree_resolved = tree_dir.resolve()

    targets: list[Path] = []
    about_dir = tree_dir / "about"
    if about_dir.is_dir():
        for md in sorted(about_dir.rglob("*.md")):
            rel_parts = md.relative_to(tree_dir).parts
            if "archive" not in rel_parts:
                targets.append(md)
    for extra_doc in ("docs/CI_QUALITY_GATES.md", "web/README.md"):
        candidate = tree_dir / extra_doc
        if candidate.is_file():
            targets.append(candidate)

    anchor_cache: dict[Path, set[str]] = {}

    def anchors_for(path: Path) -> set[str]:
        if path not in anchor_cache:
            anchor_cache[path] = _extract_markdown_anchors(path)
        return anchor_cache[path]

    for doc in targets:
        rel = doc.relative_to(tree_dir).as_posix()
        lines = doc.read_text(encoding="utf-8", errors="replace").splitlines()

        idx = 0
        if lines and lines[0].strip() == "---":
            idx = 1
            while idx < len(lines) and lines[idx].strip() != "---":
                idx += 1
            idx += 1
        first_non_empty = next((ln for ln in lines[idx:] if ln.strip()), "")
        if not re.match(r"^#\s+\S", first_non_empty):
            errors.append(f"missing opening H1 title in {rel}")

        in_fence = False
        fence_char = ""
        fence_len = 0
        for line_no, line in enumerate(lines, 1):
            fm = re.match(r"^\s*(`{3,}|~{3,})", line)
            if fm:
                tok = fm.group(1)
                if not in_fence:
                    in_fence, fence_char, fence_len = True, tok[0], len(tok)
                elif (
                    tok[0] == fence_char
                    and len(tok) >= fence_len
                    and not line.strip()[len(tok) :].strip()
                ):
                    in_fence = False
                continue
            if in_fence:
                continue

            cleaned = re.sub(r"`[^`]*`", "", line)
            for match in _MD_LINK_RE.finditer(cleaned):
                raw_target = match.group(1).strip()
                if raw_target.startswith("<") and ">" in raw_target:
                    raw_target = raw_target[1 : raw_target.index(">")]
                elif " " in raw_target:
                    raw_target = raw_target.split(" ", 1)[0]
                if not raw_target or raw_target.startswith(
                    ("http://", "https://", "mailto:", "data:")
                ):
                    continue

                path_part, _, fragment = raw_target.partition("#")
                path_part = unquote(path_part.split("?", 1)[0])
                fragment = unquote(fragment).strip()

                if not path_part:
                    resolved = doc.resolve()
                elif path_part.startswith("/"):
                    resolved = (tree_resolved / path_part.lstrip("/")).resolve()
                else:
                    resolved = (doc.parent / path_part).resolve()

                try:
                    resolved.relative_to(tree_resolved)
                except ValueError:
                    errors.append(f"link escapes repository in {rel}:{line_no} -> {raw_target}")
                    continue

                if not resolved.exists():
                    errors.append(f"broken relative link in {rel}:{line_no} -> {raw_target}")
                    continue

                if fragment and resolved.is_file() and resolved.suffix.lower() == ".md":
                    target_anchors = anchors_for(resolved)
                    if fragment not in target_anchors:
                        errors.append(
                            f"broken local heading anchor in {rel}:{line_no} -> {raw_target}"
                        )

        if in_fence:
            errors.append(f"unclosed code fence in {rel}")

    return errors, advisories


_REQ_ID_LINE_RE = re.compile(r"^ID:\s*(REQ-agentic-ci-\d{3})\s*$")
_SCOPE_LINE_RE = re.compile(r"^Scope:\s*(v1-mandatory|v1-reserved|post-v1)\s*$")
_AGENTIC_CI_CITE_RE = re.compile(r"REQ[-_]agentic[-_]ci[-_]\d{3}", re.IGNORECASE)


def check_agentic_ci_trace(tree_dir: Path) -> list[str]:
    """Verify every v1-mandatory REQ-agentic-ci-* ID has a citing test and no stale cites exist."""
    spec_path = tree_dir / "openspec" / "specs" / "agentic-ci" / "spec.md"
    if not spec_path.is_file():
        return []

    all_ids: set[str] = set()
    mandatory_ids: set[str] = set()
    current_id: str | None = None
    for line in spec_path.read_text(encoding="utf-8", errors="replace").splitlines():
        id_match = _REQ_ID_LINE_RE.match(line.strip())
        if id_match:
            current_id = id_match.group(1)
            all_ids.add(current_id)
            continue
        scope_match = _SCOPE_LINE_RE.match(line.strip())
        if scope_match and current_id is not None:
            if scope_match.group(1) == "v1-mandatory":
                mandatory_ids.add(current_id)
            current_id = None

    problems: list[str] = []
    if not all_ids:
        return ["openspec/specs/agentic-ci/spec.md defines no REQ-agentic-ci-* IDs"]

    cited: dict[str, list[str]] = {}
    for root_name in ("src/test", "tests", "web/test", "web/journeys"):
        root = tree_dir / root_name
        if not root.is_dir():
            continue
        for test_file in sorted(root.rglob("*")):
            if not test_file.is_file() or test_file.suffix not in {".py", ".ts", ".mjs"}:
                continue
            text = test_file.read_text(encoding="utf-8", errors="replace")
            for match in _AGENTIC_CI_CITE_RE.finditer(text):
                norm = "REQ-" + match.group(0)[4:].lower().replace("_", "-")
                cited.setdefault(norm, []).append(test_file.relative_to(tree_dir).as_posix())

    for req_id in sorted(mandatory_ids):
        if req_id not in cited:
            problems.append(f"v1-mandatory requirement {req_id} has no citing behavior test")

    for req_id, files in sorted(cited.items()):
        if req_id not in all_ids:
            problems.append(
                f"stale REQ-agentic-ci citation {req_id} in {', '.join(sorted(set(files)))}"
            )

    return problems


# --- Governance Trailers & Squash Formatting ---

_REVIEW_NONE_RE = re.compile(r"^none\s+(?:—|--)\s+\S", re.IGNORECASE)
_REVIEW_ROUNDS_RE = re.compile(r"^([1-9]\d*)\s+rounds?\s+(?:—|--)\s+\S", re.IGNORECASE)
_ANY_REQ_ID_RE = re.compile(r"^ID:\s*(REQ-[\w-]+)\s*$", re.MULTILINE)
_TRAILER_KEY_RE = re.compile(r"^([A-Za-z][A-Za-z0-9-]*):\s*(.*)$")


def _is_trailer_paragraph(lines: Sequence[str]) -> bool:
    if not lines:
        return False
    saw_key = False
    for line in lines:
        if _TRAILER_KEY_RE.match(line):
            saw_key = True
        elif saw_key and line.startswith((" ", "\t")) and line.strip():
            continue
        else:
            return False
    return saw_key


def parse_trailers(commit_message: str) -> dict[str, list[str]]:
    """Extract git trailers (including folded multi-line values) from ``commit_message``."""
    blocks = re.split(r"\n\s*\n", commit_message.strip())
    if not blocks:
        return {}
    last_block = blocks[-1].splitlines()
    trailers: dict[str, list[str]] = {}
    if _is_trailer_paragraph(last_block):
        last_key: str | None = None
        for line in last_block:
            match = _TRAILER_KEY_RE.match(line)
            if match:
                last_key = match.group(1)
                trailers.setdefault(last_key, []).append(match.group(2).strip())
            elif last_key is not None and line.startswith((" ", "\t")):
                trailers[last_key][-1] += " " + line.strip()
        return trailers

    # Scan consecutive trailing trailer lines (with optional folded continuations).
    tail_items: list[tuple[str, str]] = []
    continuations: list[str] = []
    for line in reversed(last_block):
        if line.startswith((" ", "\t")) and line.strip():
            continuations.append(line.strip())
            continue
        match = _TRAILER_KEY_RE.match(line)
        if match:
            val = match.group(2).strip()
            if continuations:
                val = (val + " " + " ".join(reversed(continuations))).strip()
                continuations = []
            tail_items.append((match.group(1), val))
        else:
            break
    for key, val in reversed(tail_items):
        trailers.setdefault(key, []).append(val)
    return trailers


def _is_high_risk_path(path: str) -> bool:
    if path in HIGH_RISK_EXACT or path.startswith(HIGH_RISK_PREFIXES):
        return True
    return path.startswith("src/main/") and not path.startswith("src/main/home_products/")


def _is_test_path(path: str) -> bool:
    return path.startswith(TEST_DIR_PREFIXES) or bool(COLOCATED_TEST_RE.match(path))


def _openspec_req_ids_at_commit(repo: Path, commit_sha: str) -> set[str]:
    """Read ``ID: REQ-...`` lines from non-archived OpenSpec Markdown files via one batch call."""
    raw = run_git(repo, ["ls-tree", "-r", "-z", commit_sha, "--", "openspec"]).stdout
    entries = _parse_ls_tree_entries(raw)
    oids = [
        oid
        for mode, _, oid, rel in entries
        if mode in {"100644", "100755"} and rel.endswith(".md") and "/archive/" not in rel
    ]
    blobs = _batch_read_git_blobs(repo, oids)
    req_ids: set[str] = set()
    for blob in blobs.values():
        text = blob.decode("utf-8", errors="replace")
        for match in _ANY_REQ_ID_RE.finditer(text):
            req_ids.add(match.group(1))
    return req_ids


def validate_governance_trailers(repo: Path, base_sha: str, candidate_sha: str) -> list[str]:
    """Validate Review, Scope-Review, and Removes-Requirements trailers against diff from base."""
    errors: list[str] = []
    message = run_git(repo, ["log", "-1", "--format=%B", candidate_sha]).stdout.decode(
        "utf-8", errors="replace"
    )
    trailers = parse_trailers(message)
    review_values = trailers.get("Review", [])

    review_is_none = False
    if not review_values:
        errors.append(
            "missing required 'Review:' trailer "
            "(use 'Review: none — <reason>' or 'Review: <N> round(s) — <summary>')"
        )
    else:
        review_val = review_values[-1]
        if _REVIEW_NONE_RE.match(review_val):
            review_is_none = True
        elif not _REVIEW_ROUNDS_RE.match(review_val):
            errors.append(
                f"invalid 'Review:' trailer {review_val!r} "
                "(expected 'none — <reason>' or '<N> round(s) — <summary>' with N >= 1)"
            )

    diff_renames = run_git(
        repo, ["diff", "--name-status", "-M", "-z", base_sha, candidate_sha]
    ).stdout
    tokens = [t.decode("utf-8", errors="replace") for t in diff_renames.split(b"\0") if t]
    touched_high_risk: list[str] = []
    deleted_or_moved_tests: list[str] = []

    idx = 0
    while idx < len(tokens):
        status = tokens[idx]
        idx += 1
        if status.startswith(("R", "C")):
            if idx + 1 >= len(tokens):
                break
            old_path, new_path = tokens[idx], tokens[idx + 1]
            idx += 2
            for p in (old_path, new_path):
                if _is_high_risk_path(p):
                    touched_high_risk.append(p)
            if status.startswith("R") and (_is_test_path(old_path) or _is_test_path(new_path)):
                deleted_or_moved_tests.append(f"{old_path} -> {new_path}")
        else:
            if idx >= len(tokens):
                break
            path = tokens[idx]
            idx += 1
            if _is_high_risk_path(path):
                touched_high_risk.append(path)
            if status == "D" and _is_test_path(path):
                deleted_or_moved_tests.append(path)

    if review_is_none and touched_high_risk:
        errors.append(
            "'Review: none' is forbidden when touching high-risk paths: "
            + ", ".join(sorted(set(touched_high_risk)))
        )
    if review_is_none and deleted_or_moved_tests:
        errors.append(
            "'Review: none' is forbidden when deleting, moving, or renaming test file(s): "
            + ", ".join(sorted(set(deleted_or_moved_tests)))
        )

    base_ids = _openspec_req_ids_at_commit(repo, base_sha)
    cand_ids = _openspec_req_ids_at_commit(repo, candidate_sha)
    added_ids = sorted(cand_ids - base_ids)
    removed_ids = sorted(base_ids - cand_ids)

    if added_ids:
        scope_reviews = [v for v in trailers.get("Scope-Review", []) if v.strip()]
        if not scope_reviews:
            errors.append(
                "new OpenSpec requirement ID(s) require a non-empty 'Scope-Review:' trailer: "
                + ", ".join(added_ids)
            )

    if removed_ids:
        removes_text = " ".join(trailers.get("Removes-Requirements", []))
        declared_removed = set(re.findall(r"REQ-[\w-]+", removes_text))
        missing_removed = [rid for rid in removed_ids if rid not in declared_removed]
        if missing_removed:
            errors.append(
                "removed OpenSpec requirement ID(s) must all be named in "
                "'Removes-Requirements:': " + ", ".join(missing_removed)
            )

    return errors


def build_squashed_message(tip_message: str, earlier_subjects: Sequence[str]) -> str:
    """Insert ``Earlier commits:`` before the trailer block, preserving folded trailers."""
    stripped = tip_message.strip()
    if not earlier_subjects:
        return stripped + "\n"

    earlier_block = "Earlier commits:\n" + "\n".join(f"- {subj}" for subj in earlier_subjects)
    blocks = re.split(r"\n\s*\n", stripped)
    if len(blocks) >= 2 and _is_trailer_paragraph(blocks[-1].splitlines()):
        head_body = "\n\n".join(blocks[:-1])
        trailer_block = blocks[-1]
        return f"{head_body}\n\n{earlier_block}\n\n{trailer_block}\n"

    lines = stripped.splitlines()
    trailer_start = len(lines)
    idx = len(lines) - 1
    pending_cont = False
    while idx >= 0:
        line = lines[idx]
        if line.startswith((" ", "\t")) and line.strip():
            pending_cont = True
            idx -= 1
            continue
        if _TRAILER_KEY_RE.match(line):
            trailer_start = idx
            pending_cont = False
            idx -= 1
        else:
            if pending_cont:
                trailer_start = len(lines)
            break
    if 0 < trailer_start < len(lines):
        head = "\n".join(lines[:trailer_start]).rstrip()
        tail = "\n".join(lines[trailer_start:])
        return f"{head}\n\n{earlier_block}\n\n{tail}\n"

    return f"{stripped}\n\n{earlier_block}\n"
