#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""spec-trace-check.py — mechanical traceability validator for OpenSpec trees.

Validates the spec side of the doctrine -> RFC -> spec -> test chain defined
in th-projects references/spec-format.md:

  ERRORS (always fail):
    - main spec using delta headings, or delta spec using main headings
    - requirement with no scenario (main specs; delta ADDED/MODIFIED)
    - scenario without exactly 1 WHEN and 1 THEN bullet
    - duplicate or malformed requirement IDs (ID spec-name must match dir)
    - stale test citations: REQ- IDs cited in tests but absent from specs

  WARNINGS (errors under --strict):
    - requirement missing ID / Source / Scope lines (legacy specs)
    - v1-mandatory requirement with no behavior-test citation (when a test tree exists),
      except IDs recorded in the one-time migration baseline

Usage:
  uv run spec-trace-check.py <repo-root> [--tests-dir DIR ...] [--strict]

Exit 0 = clean (warnings allowed unless --strict). Exit 1 = findings.
Exit 2 = no openspec/ tree found.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

MAIN_H2 = {"Purpose", "Requirements"}
DELTA_H2 = {
    "ADDED Requirements",
    "MODIFIED Requirements",
    "REMOVED Requirements",
    "RENAMED Requirements",
}
SCENARIO_FREE_OPS = {"REMOVED Requirements", "RENAMED Requirements"}
ID_LINE_RE = re.compile(r"^ID:\s*(\S+)\s*$")
ID_FORMAT_RE = re.compile(r"^REQ-([a-z0-9-]+)-(\d{3})$")
SOURCE_LINE_RE = re.compile(r"^Source:\s*(\S.*)$")
FILE_SOURCE_TARGET_RE = re.compile(
    r"(?:(?P<revision>[0-9a-f]{7,40}):)?"
    r"(?P<path>[A-Za-z0-9_./-]+\.[A-Za-z0-9]+)(?P<locator>.*)$"
)
SCOPE_LINE_RE = re.compile(r"^Scope:\s*(v1-mandatory|v1-reserved|post-v1)\s*$")
TEST_ID_RE = re.compile(r"REQ[-_][a-z0-9]+(?:[-_][a-z0-9]+)*[-_]\d{3}", re.IGNORECASE)
TEST_FILE_HINT = re.compile(r"(^|[._-])(test|spec)s?([._-]|$)", re.IGNORECASE)
MECHANICAL_INVENTORY_MARKER = "spec-trace: mechanical-inventory"
MIGRATION_BASELINE_PATH = Path("docs/openspec/requirement-id-migration.md")
MIGRATION_BASELINE_ID_COUNT = 145
MIGRATION_BASELINE_ID_SHA256 = "8fcc3be526000cbc9fa8b04d5538e0781589f8e0b6379ba478cf1cb576219684"
MIGRATION_ROW_ID_RE = re.compile(
    r"^\| `[^`]+/spec\.md` \| `[^`]+` \| `(REQ-[a-z0-9-]+-\d{3})` \|",
    re.MULTILINE,
)
TEST_SUFFIXES = {
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".mjs",
    ".jsx",
    ".go",
    ".rs",
    ".java",
    ".kt",
    ".rb",
    ".sh",
    ".ex",
    ".exs",
    ".cs",
    ".swift",
}


@dataclass
class Requirement:
    title: str
    spec_name: str
    file: Path
    line: int
    op: str  # "Requirements", "ADDED Requirements", ...
    req_id: str | None = None
    id_line: int | None = None
    source: str | None = None
    source_line: int | None = None
    scope: str | None = None
    scenarios: int = 0


@dataclass(frozen=True)
class FinalWriterRule:
    capability: str
    requirement: str
    change: str
    after: tuple[str, ...]
    source: str


@dataclass
class Findings:
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    def error(self, path, line, msg):
        self.errors.append(f"ERROR  {path}:{line}: {msg}")

    def warn(self, path, line, msg):
        self.warnings.append(f"WARN   {path}:{line}: {msg}")


def parse_spec(path: Path, spec_name: str, is_delta: bool, f: Findings) -> list:
    """Parse one spec.md; emit structural findings; return requirements."""
    rel = path
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    reqs: list[Requirement] = []
    cur: Requirement | None = None
    cur_op = None
    scen_line = None
    when_count = then_count = 0

    def close_scenario():
        nonlocal scen_line, when_count, then_count
        if scen_line is not None and (when_count != 1 or then_count != 1):
            f.error(
                rel,
                scen_line,
                "scenario needs exactly 1 WHEN and 1 THEN bullet "
                f"(found {when_count} WHEN, {then_count} THEN)",
            )
        scen_line, when_count, then_count = None, 0, 0

    for i, raw in enumerate(lines, 1):
        line = raw.rstrip()
        m2 = re.match(r"^## (.+)$", line)
        if m2:
            close_scenario()
            cur = None
            h2 = m2.group(1).strip()
            cur_op = h2
            if is_delta and h2 in MAIN_H2:
                f.error(
                    rel,
                    i,
                    f"delta spec uses main-spec heading '## {h2}' — use "
                    "ADDED/MODIFIED/REMOVED/RENAMED Requirements",
                )
            elif not is_delta and h2 in DELTA_H2:
                f.error(
                    rel,
                    i,
                    f"main spec uses delta heading '## {h2}' — main specs use '## Requirements'",
                )
            continue
        m3 = re.match(r"^### Requirement:\s*(.+)$", line)
        if m3:
            close_scenario()
            cur = Requirement(
                title=m3.group(1).strip(), spec_name=spec_name, file=path, line=i, op=cur_op or "?"
            )
            reqs.append(cur)
            continue
        m4 = re.match(r"^#### Scenario:", line)
        if m4:
            close_scenario()
            scen_line = i
            if cur:
                cur.scenarios += 1
            continue
        if scen_line is not None:
            if re.match(r"^-\s+\*\*WHEN\*\*", line):
                when_count += 1
            elif re.match(r"^-\s+\*\*THEN\*\*", line):
                then_count += 1
            continue
        if cur and cur.scenarios == 0:
            mid = ID_LINE_RE.match(line)
            if mid:
                cur.req_id, cur.id_line = mid.group(1), i
            elif source_match := SOURCE_LINE_RE.match(line):
                cur.source = source_match.group(1)
                cur.source_line = i
            else:
                msc = SCOPE_LINE_RE.match(line)
                if msc:
                    cur.scope = msc.group(1)
                elif line.startswith("Scope:"):
                    f.error(
                        rel,
                        i,
                        f"invalid Scope value: {line!r} (use v1-mandatory | v1-reserved | post-v1)",
                    )
    close_scenario()
    return reqs


def check_requirements(reqs, f: Findings, strict_missing_fields: bool):
    seen_ids: dict[str, Requirement] = {}
    restated_ids: set[str] = set()
    for r in reqs:
        rel, needs_scenarios = r.file, r.op not in SCENARIO_FREE_OPS
        if needs_scenarios and r.scenarios == 0:
            f.error(rel, r.line, f"requirement '{r.title}' has no scenarios")
        if r.req_id:
            m = ID_FORMAT_RE.match(r.req_id)
            if not m:
                f.error(
                    rel, r.id_line, f"malformed ID '{r.req_id}' (expected REQ-{r.spec_name}-NNN)"
                )
            elif m.group(1) != r.spec_name:
                f.error(
                    rel,
                    r.id_line,
                    f"ID '{r.req_id}' names spec '{m.group(1)}' but lives in spec '{r.spec_name}'",
                )
            elif r.req_id in seen_ids:
                prev = seen_ids[r.req_id]
                if (
                    prev.op == "Requirements"
                    and r.op in {"MODIFIED Requirements", "REMOVED Requirements"}
                    and normalize_heading(prev.title) == normalize_heading(r.title)
                    and r.req_id not in restated_ids
                ):
                    restated_ids.add(r.req_id)
                else:
                    f.error(
                        rel,
                        r.id_line,
                        f"duplicate ID '{r.req_id}' (also at {prev.file}:{prev.line})",
                    )
            else:
                seen_ids[r.req_id] = r
        report = f.error if strict_missing_fields else f.warn
        missing = [
            name
            for name, ok in (("ID", r.req_id), ("Source", r.source), ("Scope", r.scope))
            if not ok
        ]
        if missing:
            report(rel, r.line, f"requirement '{r.title}' missing {'/'.join(missing)} line(s)")
    return seen_ids


def normalize_heading(value: str) -> str:
    """Normalize a Markdown heading or requirement title for exact lookup."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value.casefold()).split())


def source_target_path(
    repo: Path, requirement: Requirement | None, raw_path: str
) -> tuple[Path | None, bool]:
    """Resolve a Source path inside the repository and report attempted escapes."""
    candidates = [repo / raw_path]
    if requirement is not None:
        parts = requirement.file.relative_to(repo).parts
        if len(parts) >= 3 and parts[:2] == ("openspec", "changes"):
            candidates.append(repo.joinpath(*parts[:3], raw_path))

    repo = repo.resolve()
    escaped = False
    for candidate in candidates:
        resolved = candidate.resolve()
        try:
            resolved.relative_to(repo)
        except ValueError:
            escaped = True
            continue
        if resolved.is_file():
            return resolved, escaped
    return None, escaped


@cache
def parse_markdown_targets(path: Path) -> tuple[frozenset[str], tuple[tuple[str, int], ...]]:
    """Parse stable Markdown target identities once per checker invocation."""
    text = path.read_text(encoding="utf-8", errors="replace")
    headings: set[str] = set()
    numbered_item_counts: dict[str, int] = {}
    for line in text.splitlines():
        if match := re.match(r"^#{1,6}\s+(.+?)\s*$", line):
            heading = match.group(1)
            headings.add(normalize_heading(heading))
            if heading.casefold().startswith("requirement:"):
                headings.add(normalize_heading(heading.split(":", 1)[1].strip()))
        if match := re.match(r"^(\d+)\.\s+\S", line):
            number = match.group(1)
            numbered_item_counts[number] = numbered_item_counts.get(number, 0) + 1
    return frozenset(headings), tuple(sorted(numbered_item_counts.items()))


def markdown_locator_exists(path: Path, locator: str) -> bool:
    headings, numbered_item_counts_tuple = parse_markdown_targets(path)
    numbered_item_counts = dict(numbered_item_counts_tuple)
    target = locator.strip()
    if target.startswith("#"):
        return normalize_heading(target[1:]) in headings

    decision_match = re.fullmatch(r"Decisions?\s+(.+)", target, re.IGNORECASE)
    if decision_match:
        numbers = re.findall(r"\d+", decision_match.group(1))
        return bool(numbers) and all(
            any(
                heading == f"decision {number}" or heading.startswith(f"decision {number} ")
                for heading in headings
            )
            for number in numbers
        )

    rule_match = re.fullmatch(r"rules?\s+(.+)", target, re.IGNORECASE)
    if rule_match:
        numbers = re.findall(r"\d+", rule_match.group(1))
        return bool(numbers) and all(numbered_item_counts.get(number) == 1 for number in numbers)
    return False


def check_source_targets(
    repo: Path,
    requirements: list[Requirement],
    seen_ids: dict[str, Requirement],
    findings: Findings,
) -> None:
    """Resolve every Source entry to a requirement or a concrete repository artifact."""
    for requirement in requirements:
        if not requirement.source:
            continue
        for raw_target in requirement.source.split(";"):
            target = raw_target.strip()
            if target.startswith("[Observed] "):
                target = target.removeprefix("[Observed] ").strip()
            if ID_FORMAT_RE.fullmatch(target):
                if target not in seen_ids:
                    findings.error(
                        requirement.file,
                        requirement.source_line or requirement.line,
                        f"Source requirement does not exist: '{target}'",
                    )
                continue

            match = FILE_SOURCE_TARGET_RE.fullmatch(target)
            if not match:
                findings.error(
                    requirement.file,
                    requirement.source_line or requirement.line,
                    f"unresolvable Source target: '{target}'",
                )
                continue
            raw_path = match.group("path")
            path, escaped = source_target_path(repo, requirement, raw_path)
            if escaped and path is None:
                findings.error(
                    requirement.file,
                    requirement.source_line or requirement.line,
                    f"Source target escapes the repository: '{raw_path}'",
                )
                continue
            if path is None:
                findings.error(
                    requirement.file,
                    requirement.source_line or requirement.line,
                    f"Source target file does not exist: '{raw_path}'",
                )
                continue
            locator = match.group("locator").strip()
            if path.suffix.casefold() != ".md":
                if locator:
                    findings.error(
                        requirement.file,
                        requirement.source_line or requirement.line,
                        f"non-Markdown Source target has an unsupported locator: '{target}'",
                    )
                continue
            if not locator:
                findings.error(
                    requirement.file,
                    requirement.source_line or requirement.line,
                    f"Markdown Source target needs a named heading or requirement: '{raw_path}'",
                )
            elif not markdown_locator_exists(path, locator):
                findings.error(
                    requirement.file,
                    requirement.source_line or requirement.line,
                    f"Source heading or requirement does not exist: '{locator.lstrip('#')}' "
                    f"in '{raw_path}'",
                )


def load_final_writer_rules(
    repo: Path, findings: Findings
) -> dict[tuple[str, str], FinalWriterRule]:
    """Load explicit active-delta ordering; absent metadata leaves overlaps unsafe."""
    path = repo / "openspec" / "delta-writer-order.json"
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        findings.error(path, 1, f"invalid delta writer order metadata: {exc}")
        return {}
    if not isinstance(payload, dict):
        findings.error(path, 1, "delta writer order metadata must be an object")
        return {}
    if set(payload) != {"version", "final_writers"}:
        findings.error(path, 1, "delta writer order metadata has invalid schema")
        return {}
    if (
        type(payload.get("version")) is not int
        or payload["version"] != 1
        or not isinstance(payload.get("final_writers"), list)
    ):
        findings.error(path, 1, "delta writer order metadata needs version 1 and final_writers[]")
        return {}

    slug_re = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    expected_fields = {"capability", "requirement", "change", "after", "source"}
    rules: dict[tuple[str, str], FinalWriterRule] = {}
    for ordinal, rule in enumerate(payload["final_writers"], start=1):
        if not isinstance(rule, dict):
            findings.error(path, 1, f"delta writer order entry {ordinal} must be an object")
            continue
        if set(rule) != expected_fields:
            findings.error(path, 1, f"delta writer order entry {ordinal} has invalid schema")
            continue
        capability = rule.get("capability")
        requirement = rule.get("requirement")
        change = rule.get("change")
        after = rule.get("after")
        source = rule.get("source")
        if (
            not isinstance(capability, str)
            or not slug_re.fullmatch(capability)
            or not isinstance(requirement, str)
            or not normalize_heading(requirement)
            or not isinstance(change, str)
            or not slug_re.fullmatch(change)
            or not isinstance(source, str)
            or not source.strip()
        ):
            findings.error(
                path, 1, f"delta writer order entry {ordinal} has invalid identity fields"
            )
            continue
        if (
            not isinstance(after, list)
            or not all(isinstance(item, str) and slug_re.fullmatch(item) for item in after)
            or len(after) != len(set(after))
            or change in after
        ):
            findings.error(path, 1, f"delta writer order entry {ordinal} has invalid after[]")
            continue
        source_match = FILE_SOURCE_TARGET_RE.fullmatch(source.strip())
        if not source_match:
            findings.error(path, 1, f"delta writer order entry {ordinal} has invalid source")
            continue
        source_path, escaped = source_target_path(repo, None, source_match.group("path"))
        source_locator = source_match.group("locator").strip()
        if escaped or source_path is None or source_path.suffix.casefold() != ".md":
            findings.error(path, 1, f"delta writer order entry {ordinal} has invalid source")
            continue
        if not source_locator or not markdown_locator_exists(source_path, source_locator):
            findings.error(
                path, 1, f"delta writer order entry {ordinal} has invalid source locator"
            )
            continue
        key = (capability, normalize_heading(requirement))
        if key in rules:
            findings.error(path, 1, f"duplicate delta writer order entry {ordinal} for {key}")
            continue
        rules[key] = FinalWriterRule(
            capability=capability,
            requirement=requirement,
            change=change,
            after=tuple(after),
            source=source,
        )
    return rules


def check_active_delta_writers(
    repo: Path, requirements: list[Requirement], findings: Findings
) -> None:
    """Diagnose active deltas that write the same capability requirement identity."""
    writers: dict[tuple[str, str], list[Requirement]] = {}
    for requirement in requirements:
        relative = requirement.file.relative_to(repo)
        if relative.parts[:2] != ("openspec", "changes"):
            continue
        writers.setdefault(
            (requirement.spec_name, normalize_heading(requirement.title)), []
        ).append(requirement)

    rules = load_final_writer_rules(repo, findings)
    used_rules: set[tuple[str, str]] = set()
    for (capability, normalized_title), entries in sorted(writers.items()):
        if len(entries) < 2:
            continue
        changes = [entry.file.relative_to(repo).parts[2] for entry in entries]
        details = "; ".join(f"{entry.file.relative_to(repo)} ({entry.op})" for entry in entries)
        rule = rules.get((capability, normalized_title))
        resolution = "unsafe sync order: no declared final writer"
        if rule:
            used_rules.add((capability, normalized_title))
            final_writer = rule.change
            after = rule.after
            expected_predecessors = set(changes) - {final_writer}
            if final_writer not in changes or set(after) != expected_predecessors:
                findings.error(
                    repo / "openspec" / "delta-writer-order.json",
                    1,
                    f"invalid final-writer rule for {capability}/{entries[0].title}: "
                    f"writers={changes}, final={final_writer}, after={after}",
                )
                resolution = "unsafe sync order: invalid final-writer rule"
            else:
                resolution = f"final writer {final_writer} after {', '.join(after)}"
        findings.warn(
            entries[-1].file,
            entries[-1].line,
            f"active delta writer conflict for {capability}/{entries[0].title}: "
            f"{details}; {resolution}",
        )
    for key in sorted(set(rules) - used_rules):
        rule = rules[key]
        findings.error(
            repo / "openspec" / "delta-writer-order.json",
            1,
            f"stale delta writer order entry for {rule.capability}/{rule.requirement}",
        )


def find_test_files(repo: Path, tests_dirs):
    roots = (
        [repo / d for d in tests_dirs]
        if tests_dirs
        else [
            p
            for p in repo.rglob("*")
            if p.is_dir()
            and p.name in ("tests", "test", "journeys")
            and "node_modules" not in p.parts
            and ".git" not in p.parts
            and len(p.relative_to(repo).parts) <= 3
        ]
    )
    files = []
    for root in roots:
        if not root.is_dir():
            print(f"WARN   tests dir not found: {root}", file=sys.stderr)
            continue
        files.extend(
            p
            for p in root.rglob("*")
            if p.is_file()
            and p.suffix in TEST_SUFFIXES
            and (TEST_FILE_HINT.search(p.name) or root.name == "journeys")
        )
    return files


def normalize_test_id(raw: str) -> str:
    return (
        raw.upper().replace("_", "-").replace("REQ-", "REQ-", 1).lower().replace("req-", "REQ-", 1)
    )


def find_requirement_ids(text: str) -> dict[str, int]:
    """Return normalized requirement IDs and their first line in ``text``."""
    requirement_ids: dict[str, int] = {}
    for match in TEST_ID_RE.finditer(text):
        requirement_ids.setdefault(
            normalize_test_id(match.group(0)),
            text[: match.start()].count("\n") + 1,
        )
    return requirement_ids


def load_migration_baseline_ids(repo: Path, seen_ids: set[str], f: Findings) -> set[str]:
    """Load the pinned grandfathered ID set and diagnose baseline drift."""
    path = repo / MIGRATION_BASELINE_PATH
    if not path.is_file():
        return set()
    text = path.read_text(encoding="utf-8", errors="replace")
    baseline_ids: dict[str, int] = {}
    for match in MIGRATION_ROW_ID_RE.finditer(text):
        baseline_ids.setdefault(
            normalize_test_id(match.group(1)),
            text[: match.start(1)].count("\n") + 1,
        )

    canonical = "\n".join(sorted(baseline_ids)) + "\n"
    digest = hashlib.sha256(canonical.encode()).hexdigest()
    baseline_is_pinned = (
        len(baseline_ids) == MIGRATION_BASELINE_ID_COUNT and digest == MIGRATION_BASELINE_ID_SHA256
    )
    if not baseline_is_pinned:
        f.error(
            path,
            1,
            "immutable migration baseline ID set changed "
            f"(expected {MIGRATION_BASELINE_ID_COUNT} IDs with SHA-256 "
            f"{MIGRATION_BASELINE_ID_SHA256}, found {len(baseline_ids)} IDs with SHA-256 "
            f"{digest})",
        )

    for rid, line in sorted(baseline_ids.items()):
        if rid not in seen_ids:
            f.error(path, line, f"stale migration baseline ID: '{rid}' not found in any spec")

    return set(baseline_ids) if baseline_is_pinned else set()


def main() -> int:
    ap = argparse.ArgumentParser(
        description=(__doc__ or "OpenSpec traceability validator").splitlines()[0]
    )
    ap.add_argument("repo_root", type=Path)
    ap.add_argument(
        "--tests-dir",
        action="append",
        default=[],
        help=(
            "test directory relative to repo root (repeatable; default: auto-detect tests/ + test/)"
        ),
    )
    ap.add_argument(
        "--strict",
        action="store_true",
        help="treat missing ID/Source/Scope and uncovered v1-mandatory requirements as errors",
    )
    args = ap.parse_args()

    repo = args.repo_root.resolve()
    openspec = repo / "openspec"
    if not openspec.is_dir():
        print(f"no openspec/ tree at {repo}", file=sys.stderr)
        return 2

    f = Findings()
    reqs: list[Requirement] = []

    for spec in sorted(openspec.glob("specs/*/spec.md")):
        reqs += parse_spec(spec, spec.parent.name, is_delta=False, f=f)
    for spec in sorted(openspec.glob("changes/*/specs/*/spec.md")):
        if "archive" in spec.relative_to(openspec).parts:
            continue
        reqs += parse_spec(spec, spec.parent.name, is_delta=True, f=f)

    if not reqs and not f.errors:
        print("no requirements found under openspec/ — nothing to check")
        return 0

    seen_ids = check_requirements(reqs, f, strict_missing_fields=args.strict)
    check_source_targets(repo, reqs, seen_ids, f)
    check_active_delta_writers(repo, reqs, f)

    test_files = find_test_files(repo, args.tests_dir)
    behavior_cited: set[str] = set()
    citations: dict[str, tuple] = {}
    for tf in test_files:
        try:
            text = tf.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        is_mechanical_inventory = MECHANICAL_INVENTORY_MARKER in text
        for rid, line in find_requirement_ids(text).items():
            if not is_mechanical_inventory:
                behavior_cited.add(rid)
            citations.setdefault(rid, (tf, line))

    for rid, (tf, line) in sorted(citations.items()):
        if rid not in seen_ids:
            f.error(tf, line, f"stale test citation: '{rid}' not found in any spec")

    if test_files:
        report = f.error if args.strict else f.warn
        migration_baseline_ids = load_migration_baseline_ids(repo, set(seen_ids), f)
        migration_exemptions = 0
        for rid, r in sorted(seen_ids.items()):
            if r.scope != "v1-mandatory" or rid in behavior_cited:
                continue
            if rid in migration_baseline_ids:
                migration_exemptions += 1
                continue
            report(
                r.file,
                r.line,
                f"v1-mandatory requirement '{rid}' has no behavior test citation",
            )
        if migration_exemptions:
            print(
                f"note: {migration_exemptions} v1-mandatory ID(s) use the one-time "
                "migration-baseline exemption; this is not behavior evidence",
                file=sys.stderr,
            )
    else:
        print("note: no test tree found — skipping test-citation coverage", file=sys.stderr)

    for msg in f.errors + f.warnings:
        print(msg)
    ok = not f.errors
    print(
        f"\nspec-trace-check: {len(reqs)} requirements, {len(seen_ids)} IDs, "
        f"{len(f.errors)} error(s), {len(f.warnings)} warning(s) — {'PASS' if ok else 'FAIL'}"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
