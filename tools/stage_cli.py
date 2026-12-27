#!/usr/bin/env python3
"""Deterministic one-file local staging runner (``tools/stage`` / ``just stage``).

Boots an isolated ephemeral staging environment from ``staging/smoke.scenario.json``,
builds the synthetic city products via ``main.home_products``, serves the site and
``/homes/`` on an OS-assigned ephemeral loopback port (``127.0.0.1:0``), drives
every declared scenario step end-to-end, and tears down cleanly with zero leaked
processes or files.
"""

from __future__ import annotations

import argparse
import gzip
import http.client
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from urllib.parse import unquote

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from tools.ci_lib import (  # noqa: E402
    EXIT_FAIL,
    EXIT_PASS,
    EXIT_PREREQ,
    clean_git_env,
    git_worktrees,
)


def _locate_python(repo: Path, explicit_venv: Path | None) -> Path:
    candidates: list[Path] = []
    if explicit_venv is not None:
        candidates.append(explicit_venv.resolve() / "bin" / "python")
    uv_env = os.environ.get("UV_PROJECT_ENVIRONMENT")
    if uv_env:
        candidates.append(Path(uv_env).expanduser().resolve() / "bin" / "python")
    if sys.prefix != sys.base_prefix:
        candidates.append(Path(sys.executable))
    candidates.append((repo / ".venv" / "bin" / "python").resolve())
    try:
        for wt in git_worktrees(repo):
            candidates.append((wt / ".venv" / "bin" / "python").resolve())
    except Exception:
        pass
    for cand in candidates:
        if cand.is_file():
            return cand
    return Path(sys.executable)


def _make_handler(site_root: Path, homes_root: Path) -> type[http.server.BaseHTTPRequestHandler]:
    site_resolved = site_root.resolve()
    homes_resolved = homes_root.resolve()

    class _StagingHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def do_GET(self) -> None:
            raw_path = unquote(self.path.split("?", 1)[0])
            if ".." in Path(raw_path).parts:
                self.send_response(403)
                self.end_headers()
                return
            if raw_path.startswith("/homes/"):
                base = homes_resolved
                rel = raw_path.removeprefix("/homes/")
            else:
                base = site_resolved
                rel = raw_path.lstrip("/") or "index.html"
            target = (base / rel).resolve(strict=False)
            try:
                target.relative_to(base)
            except ValueError:
                self.send_response(403)
                self.end_headers()
                return
            if target.is_dir():
                target = target / "index.html"
            if not target.is_file():
                self.send_response(404)
                self.end_headers()
                return
            body = target.read_bytes()
            ctype = "application/octet-stream"
            if target.suffix == ".html":
                ctype = "text/html; charset=utf-8"
            elif target.suffix == ".json":
                ctype = "application/json"
            elif target.suffix == ".gz":
                ctype = "application/gzip"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return _StagingHandler


def _http_get(port: int, path: str) -> tuple[int, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15.0)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


def _decode_json_maybe_gz(body: bytes) -> Any:
    if body[:2] == b"\x1f\x8b":
        return json.loads(gzip.decompress(body).decode("utf-8"))
    return json.loads(body.decode("utf-8"))


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Deterministic one-file local staging runner")
    parser.add_argument(
        "scenario",
        nargs="?",
        default="staging/smoke.scenario.json",
        help="Path to staging scenario JSON (default: staging/smoke.scenario.json)",
    )
    parser.add_argument(
        "--replay",
        action="store_true",
        help="Gate replay mode (runs scenario strictly offline against repo tree)",
    )
    parser.add_argument("--repo", type=Path, default=None, help="Repository root")
    parser.add_argument("--venv", type=Path, default=None, help="Explicit Python virtualenv")
    parser.add_argument(
        "--site-dir",
        type=Path,
        default=None,
        help="Optional prebuilt web/dist directory to serve at /",
    )
    return parser.parse_args(argv)


def run_stage(args: argparse.Namespace) -> int:
    repo = args.repo.resolve() if args.repo is not None else Path.cwd().resolve()
    scenario_path = Path(args.scenario)
    if not scenario_path.is_absolute():
        scenario_path = (repo / scenario_path).resolve()
    if not scenario_path.is_file():
        print(f"FAIL: staging scenario not found: {scenario_path}", file=sys.stderr)
        print("STAGE_SUMMARY: status=FAIL steps=0 failed=1")
        return EXIT_FAIL

    try:
        scenario = json.loads(scenario_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"FAIL: invalid staging scenario JSON: {exc}", file=sys.stderr)
        print("STAGE_SUMMARY: status=FAIL steps=0 failed=1")
        return EXIT_FAIL

    if not isinstance(scenario, dict) or scenario.get("schema_version") != 1:
        print("FAIL: staging scenario requires schema_version=1", file=sys.stderr)
        print("STAGE_SUMMARY: status=FAIL steps=0 failed=1")
        return EXIT_FAIL

    source_dir = repo / str(scenario.get("source", "web/fixtures/city"))
    buildings_path = repo / str(scenario.get("buildings", "web/fixtures/city/buildings.geojson"))
    as_of = str(scenario.get("as_of", "2026-07-21"))
    expectations = scenario.get("expectations", {})
    steps = scenario.get("steps", [])
    if not isinstance(steps, list) or not steps:
        print("FAIL: staging scenario defines zero steps", file=sys.stderr)
        print("STAGE_SUMMARY: status=FAIL steps=0 failed=1")
        return EXIT_FAIL

    work = Path(tempfile.mkdtemp(prefix="agentic-ci-stage-")).resolve()
    homes_dir = work / "homes"
    server: http.server.ThreadingHTTPServer | None = None
    thread: threading.Thread | None = None

    try:
        py_bin = _locate_python(repo, args.venv)
        build_cmd = [
            str(py_bin),
            "-m",
            "main.home_products",
            "--source",
            str(source_dir),
            "--buildings",
            str(buildings_path),
            "--out",
            str(homes_dir),
            "--as-of",
            as_of,
        ]
        env = clean_git_env(
            {
                "PYTHONPATH": str(repo / "src"),
                "PYTHONDONTWRITEBYTECODE": "1",
            }
        )
        proc = subprocess.run(
            build_cmd,
            cwd=str(repo),
            env=env,
            capture_output=True,
            text=True,
            timeout=60.0,
            check=False,
            close_fds=True,
        )
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip()
            print(f"FAIL: staging synthetic city build failed:\n{detail}", file=sys.stderr)
            print("STAGE_SUMMARY: status=FAIL steps=0 failed=1")
            return EXIT_FAIL

        # Serve prebuilt web/dist when available, else synthesize a minimal staging shell.
        if args.site_dir is not None and (args.site_dir / "index.html").is_file():
            site_dir = args.site_dir.resolve()
        elif (repo / "web" / "dist" / "index.html").is_file():
            site_dir = (repo / "web" / "dist").resolve()
        else:
            site_dir = work / "site"
            site_dir.mkdir(parents=True, exist_ok=True)
            (site_dir / "index.html").write_text(
                "<!doctype html><html><head><title>Staging</title></head><body>ok</body></html>\n",
                encoding="utf-8",
            )

        manifest_data = json.loads((homes_dir / "manifest.json").read_text(encoding="utf-8"))
        revision = str(manifest_data["revision"])

        handler = _make_handler(site_dir, homes_dir)
        try:
            server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        except OSError as exc:
            print(f"PREREQ: unable to bind loopback staging port: {exc}", file=sys.stderr)
            return EXIT_PREREQ

        port = int(server.server_address[1])
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        failures: list[str] = []
        executed_steps = 0
        for step in steps:
            executed_steps += 1
            name = str(step.get("name", f"step-{executed_steps}"))
            req_path = str(step.get("path", "/")).replace("{revision}", revision)
            status, body = _http_get(port, req_path)

            if "expect_status" in step and status != int(step["expect_status"]):
                failures.append(f"{name}: expected HTTP {step['expect_status']}, got {status}")
                continue
            if "expect_status_in" in step and status not in [
                int(x) for x in step["expect_status_in"]
            ]:
                failures.append(
                    f"{name}: expected HTTP in {step['expect_status_in']}, got {status}"
                )
                continue
            if "expect_content_contains" in step:
                needle = str(step["expect_content_contains"]).lower()
                if needle not in body.decode("utf-8", errors="replace").lower():
                    failures.append(f"{name}: response body missing {needle!r}")
                    continue

            assertion = step.get("assert")
            if assertion == "manifest":
                parsed = _decode_json_maybe_gz(body)
                if parsed.get("schema") != expectations.get("manifest_schema", 1):
                    failures.append(f"{name}: unexpected manifest schema {parsed.get('schema')!r}")
                products = parsed.get("products", {})
                for req_prod in expectations.get("required_products", []):
                    if req_prod not in products:
                        failures.append(f"{name}: manifest missing required product {req_prod!r}")
            elif assertion == "home_index":
                parsed = _decode_json_maybe_gz(body)
                names = parsed.get("homes", {}).get("name", [])
                min_homes = int(expectations.get("min_homes", 1))
                if not isinstance(names, list) or len(names) < min_homes:
                    got_homes = len(names) if isinstance(names, list) else 0
                    failures.append(f"{name}: expected >= {min_homes} homes, got {got_homes}")
            elif assertion == "catalog":
                parsed = _decode_json_maybe_gz(body)
                datasets = parsed.get("datasets", [])
                min_ds = int(expectations.get("min_catalog_datasets", 1))
                if not isinstance(datasets, list) or len(datasets) < min_ds:
                    got_ds = len(datasets) if isinstance(datasets, list) else 0
                    failures.append(
                        f"{name}: expected >= {min_ds} catalog datasets, got {got_ds}"
                    )
            elif assertion == "tx_shard":
                parsed = _decode_json_maybe_gz(body)
                if not isinstance(parsed, dict) or not parsed:
                    failures.append(f"{name}: transaction shard is empty or not a JSON object")
                else:
                    for key, cols in parsed.items():
                        if not isinstance(cols, dict) or any(c not in cols for c in "mkazbft"):
                            failures.append(
                                f"{name}: transaction shard entry {key!r} missing columns"
                            )
                            break
            elif assertion is not None:
                failures.append(f"{name}: unrecognized stage assertion {assertion!r}")

        if failures:
            for msg in failures:
                print(f"FAILURE: {msg}", file=sys.stderr)
            print(
                f"STAGE_SUMMARY: status=FAIL steps={executed_steps} failed={len(failures)}"
            )
            return EXIT_FAIL

        print(f"STAGE_SUMMARY: status=PASS steps={executed_steps} failed=0")
        return EXIT_PASS
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None:
            thread.join(timeout=5.0)
        shutil.rmtree(work, ignore_errors=True)


def main(argv: Sequence[str] | None = None) -> int:
    os.environ["GIT_NO_REPLACE_OBJECTS"] = "1"
    return run_stage(parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
