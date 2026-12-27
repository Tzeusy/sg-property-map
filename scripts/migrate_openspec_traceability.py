#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""Backfill stable trace metadata across the active OpenSpec corpus.

This is an idempotent repository migration helper for pa-j7no.3. It deliberately
ignores openspec/changes/archive and preserves requirement/scenario prose.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
OPENSPEC_ROOT = REPO_ROOT / "openspec"
MIGRATION_MAP = REPO_ROOT / "docs" / "openspec" / "requirement-id-migration.md"
TRACE_TEST = REPO_ROOT / "src" / "test" / "test_openspec_traceability.py"
MIGRATION_BASE = "f1b975ad52fc7da6e3735a1e55b3056415487f68"
CHANGE_PRECEDENCE = (
    "align-housing-price-north-star",
    "retire-listing-first-product-contracts",
    "add-singapore-change-atlas",
)

REQUIREMENT_RE = re.compile(r"^### Requirement:\s*(.+)$")
H2_RE = re.compile(r"^## (.+)$")
ID_RE = re.compile(r"^ID:\s*(REQ-([a-z0-9-]+)-(\d{3}))\s*$")
SOURCE_RE = re.compile(r"^Source:\s*(\S.*)$")
SCOPE_RE = re.compile(r"^Scope:\s*(v1-mandatory|v1-reserved|post-v1)\s*$")


@dataclass
class RequirementBlock:
    path: Path
    spec_name: str
    title: str
    op: str
    start: int
    end: int
    is_main: bool
    change_name: str | None
    req_id: str | None = None
    id_index: int | None = None
    source: str | None = None
    source_index: int | None = None
    scope: str | None = None
    assigned_id: str | None = None

    @property
    def relative_path(self) -> Path:
        return self.path.relative_to(REPO_ROOT)

    @property
    def source_default(self) -> str:
        if self.is_main:
            return f"[Observed] {MIGRATION_BASE}:{self.relative_path}#{self.title}"
        assert self.change_name is not None
        return f"openspec/changes/{self.change_name}/proposal.md #What Changes"

    @property
    def legacy_source_default(self) -> str:
        return f"[Observed] pre-migration requirement in {self.relative_path}#{self.title}"


def active_spec_paths() -> list[tuple[Path, bool, str | None]]:
    paths: list[tuple[Path, bool, str | None]] = [
        (path, True, None) for path in sorted((OPENSPEC_ROOT / "specs").glob("*/spec.md"))
    ]
    active_changes = {
        path.name: path
        for path in (OPENSPEC_ROOT / "changes").iterdir()
        if path.is_dir() and path.name != "archive"
    }
    ordered_names = [name for name in CHANGE_PRECEDENCE if name in active_changes]
    ordered_names.extend(sorted(set(active_changes) - set(ordered_names)))
    for name in ordered_names:
        paths.extend(
            (path, False, name)
            for path in sorted((active_changes[name] / "specs").glob("*/spec.md"))
        )
    return paths


def parse_requirements(
    path: Path, is_main: bool, change_name: str | None
) -> tuple[list[str], list[RequirementBlock]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    starts: list[tuple[int, str, str]] = []
    current_op = "Requirements" if is_main else "?"
    for index, line in enumerate(lines):
        h2 = H2_RE.match(line)
        if h2:
            current_op = h2.group(1)
            continue
        requirement = REQUIREMENT_RE.match(line)
        if requirement:
            starts.append((index, requirement.group(1).strip(), current_op))

    blocks: list[RequirementBlock] = []
    for position, (start, title, op) in enumerate(starts):
        end = starts[position + 1][0] if position + 1 < len(starts) else len(lines)
        for index in range(start + 1, end):
            if H2_RE.match(lines[index]):
                end = index
                break
        block = RequirementBlock(
            path=path,
            spec_name=path.parent.name,
            title=title,
            op=op,
            start=start,
            end=end,
            is_main=is_main,
            change_name=change_name,
        )
        for index in range(start + 1, end):
            id_match = ID_RE.match(lines[index])
            source_match = SOURCE_RE.match(lines[index])
            scope_match = SCOPE_RE.match(lines[index])
            if id_match:
                if block.req_id is not None:
                    raise ValueError(f"duplicate ID lines in {block.relative_path}:{start + 1}")
                if id_match.group(2) != block.spec_name:
                    raise ValueError(f"ID capability mismatch in {block.relative_path}:{index + 1}")
                block.req_id = id_match.group(1)
                block.id_index = index
            elif source_match:
                block.source = source_match.group(1)
                block.source_index = index
            elif lines[index].startswith("Source:"):
                raise ValueError(f"empty Source in {block.relative_path}:{index + 1}")
            elif scope_match:
                block.scope = scope_match.group(1)
            elif lines[index].startswith("Scope:"):
                raise ValueError(f"invalid Scope in {block.relative_path}:{index + 1}")
        present = (block.req_id is not None, block.source is not None, block.scope is not None)
        if any(present) and not all(present):
            raise ValueError(f"partial trace metadata in {block.relative_path}:{start + 1}")
        blocks.append(block)
    return lines, blocks


def id_number(req_id: str) -> int:
    match = ID_RE.match(f"ID: {req_id}")
    assert match is not None
    return int(match.group(3))


def assign_ids(blocks: list[RequirementBlock]) -> None:
    by_spec: dict[str, list[RequirementBlock]] = {}
    for block in blocks:
        by_spec.setdefault(block.spec_name, []).append(block)

    for spec_name, spec_blocks in by_spec.items():
        next_number = (
            max((id_number(block.req_id) for block in spec_blocks if block.req_id), default=0) + 1
        )
        existing_by_title: dict[str, str] = {}
        for block in spec_blocks:
            if block.req_id and block.title not in existing_by_title:
                existing_by_title[block.title] = block.req_id

        assigned_occurrences: dict[str, list[RequirementBlock]] = {}

        def allocate(capability: str = spec_name) -> str:
            nonlocal next_number
            req_id = f"REQ-{capability}-{next_number:03d}"
            next_number += 1
            return req_id

        for block in spec_blocks:
            candidate = block.req_id
            if block.is_main and candidate is None:
                candidate = existing_by_title.get(block.title)
            if (
                not block.is_main
                and candidate is None
                and block.op
                in {
                    "MODIFIED Requirements",
                    "REMOVED Requirements",
                }
            ):
                main_match = next(
                    (
                        item.assigned_id
                        for item in spec_blocks
                        if item.is_main and item.title == block.title
                    ),
                    None,
                )
                candidate = main_match
            if candidate is None:
                candidate = allocate()

            prior = assigned_occurrences.get(candidate, [])
            can_restate_main = (
                len(prior) == 1
                and prior[0].title == block.title
                and prior[0].is_main != block.is_main
            )
            if prior and not can_restate_main:
                candidate = allocate()
            block.assigned_id = candidate
            assigned_occurrences.setdefault(candidate, []).append(block)


def rewrite_specs(parsed: dict[Path, tuple[list[str], list[RequirementBlock]]]) -> None:
    for path, (lines, blocks) in parsed.items():
        for block in reversed(blocks):
            assert block.assigned_id is not None
            if block.req_id is not None:
                if block.req_id != block.assigned_id:
                    assert block.id_index is not None
                    lines[block.id_index] = f"ID: {block.assigned_id}"
                if block.source == block.legacy_source_default:
                    assert block.source_index is not None
                    block.source = block.source_default
                    lines[block.source_index] = f"Source: {block.source}"
                continue
            metadata = [
                f"ID: {block.assigned_id}",
                f"Source: {block.source_default}",
                "Scope: v1-mandatory",
                "",
            ]
            lines[block.start + 1 : block.start + 1] = metadata
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def normalize_metadata_layout(path: Path) -> None:
    """Keep the normative paragraph first for OpenSpec CLI compatibility."""
    lines = path.read_text(encoding="utf-8").splitlines()
    requirement_starts = [index for index, line in enumerate(lines) if REQUIREMENT_RE.match(line)]
    for position in range(len(requirement_starts) - 1, -1, -1):
        start = requirement_starts[position]
        end = (
            requirement_starts[position + 1]
            if position + 1 < len(requirement_starts)
            else len(lines)
        )
        for index in range(start + 1, end):
            if H2_RE.match(lines[index]):
                end = index
                break
        block = lines[start:end]
        if len(block) < 5 or not ID_RE.match(block[1]):
            continue
        if not SOURCE_RE.match(block[2]) or not SCOPE_RE.match(block[3]):
            continue

        remainder = block[4:]
        while remainder and not remainder[0]:
            remainder.pop(0)
        paragraph_end = next(
            (index for index, line in enumerate(remainder) if not line), len(remainder)
        )
        paragraph = remainder[:paragraph_end]
        if not any("SHALL" in line or "MUST" in line for line in paragraph):
            continue
        tail = remainder[paragraph_end:]
        while tail and not tail[0]:
            tail.pop(0)
        replacement = [block[0], *paragraph, "", *block[1:4], "", *tail]
        lines[start:end] = replacement
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def escape_table_cell(value: str) -> str:
    return value.replace("|", "\\|").replace("`", "\\`")


def write_migration_map(blocks: list[RequirementBlock]) -> None:
    rows = []
    for block in sorted(blocks, key=lambda item: (str(item.relative_path), item.start)):
        assert block.assigned_id is not None
        source = block.source or block.source_default
        scope = block.scope or "v1-mandatory"
        rows.append(
            f"| `{block.relative_path}` | `{escape_table_cell(block.title)}` | "
            f"`{block.assigned_id}` | `{escape_table_cell(source)}` | `{scope}` |"
        )

    content = "\n".join(
        [
            "# Active OpenSpec Requirement ID Migration",
            "",
            "This map records the requirement headings that existed when `pa-j7no.3` "
            "migrated the active OpenSpec corpus to stable trace metadata. Archived "
            "changes are intentionally excluded. Existing IDs, sources, and scopes "
            "were preserved unless a later active delta reused an ID that the strict "
            "checker had already claimed; those later collisions received the next "
            "unused ordinal without changing requirement prose.",
            "",
            f"Migration baseline: **{len(blocks)} active requirement blocks**.",
            "",
            "| Active artifact | Pre-migration requirement heading | Stable requirement "
            "ID | Source | Scope |",
            "| --- | --- | --- | --- | --- |",
            *rows,
            "",
        ]
    )
    MIGRATION_MAP.parent.mkdir(parents=True, exist_ok=True)
    MIGRATION_MAP.write_text(content, encoding="utf-8")


def write_test_citations(blocks: list[RequirementBlock]) -> None:
    unique_ids = sorted({block.assigned_id for block in blocks if block.assigned_id})
    text = TRACE_TEST.read_text(encoding="utf-8")
    marker_start = "# BEGIN GENERATED MIGRATION REQUIREMENT IDS"
    marker_end = "# END GENERATED MIGRATION REQUIREMENT IDS"
    generated = "\n".join(
        [
            marker_start,
            "# spec-trace: mechanical-inventory",
            "MIGRATED_REQUIREMENT_IDS = {",
            *(f'    "{req_id}",' for req_id in unique_ids),
            "}",
            marker_end,
        ]
    )
    if marker_start in text:
        pattern = re.compile(rf"{re.escape(marker_start)}.*?{re.escape(marker_end)}", re.DOTALL)
        text = pattern.sub(generated, text)
    else:
        insertion = text.index("\n\n\ndef test_active_openspec_corpus")
        text = text[:insertion] + "\n\n" + generated + text[insertion:]
    TRACE_TEST.write_text(text, encoding="utf-8")


def main() -> None:
    parsed: dict[Path, tuple[list[str], list[RequirementBlock]]] = {}
    blocks: list[RequirementBlock] = []
    for path, is_main, change_name in active_spec_paths():
        file_lines, file_blocks = parse_requirements(path, is_main, change_name)
        parsed[path] = (file_lines, file_blocks)
        blocks.extend(file_blocks)

    assign_ids(blocks)
    rewrite_specs(parsed)
    for path in parsed:
        normalize_metadata_layout(path)
    write_migration_map(blocks)
    write_test_citations(blocks)
    print(f"migrated {len(blocks)} active requirement blocks across {len(parsed)} spec files")


if __name__ == "__main__":
    main()
