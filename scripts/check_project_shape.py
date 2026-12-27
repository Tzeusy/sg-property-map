#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Check the repository's five-pillar shape, doctrine superskill, triggers, and links."""

from __future__ import annotations

import argparse
import os
import re
from pathlib import Path
from urllib.parse import unquote

REQUIRED_PILLARS = (
    "about/heart-and-soul",
    "about/legends-and-lore",
    "openspec",
    "about/lay-and-land",
    "about/craft-and-care",
)
ON_DEMAND_PILLAR_READMES = (
    "about/legends-and-lore/README.md",
    "about/lay-and-land/README.md",
    "about/craft-and-care/README.md",
)
ROOT_INSTRUCTION_FILES = ("AGENTS.md", "CLAUDE.md", "GEMINI.md")
DOCTRINE_SKILL = "doctrine"
REQUIRED_SKILLS = (
    "heart-and-soul",
    "legends-and-lore",
    "spec-and-spine",
    "lay-and-land",
    "craft-and-care",
)
TOOL_DIRS = (".claude", ".codex", ".gemini", ".opencode")

EXPECTED_FRONTMATTER_KEYS = frozenset({"name", "description"})
MAX_SKILL_NAME_LENGTH = 64
MAX_SKILL_DESCRIPTION_LENGTH = 1024
SKILL_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
FRONTMATTER_RE = re.compile(r"\A---\n(.*?)\n---(?:\n|\Z)", re.DOTALL)
TOP_LEVEL_KEY_RE = re.compile(r"^([A-Za-z0-9_.-]+):(?:[ \t]+(.*)|[ \t]*)$")
BLOCK_SCALAR_HEADER_RE = re.compile(r"^[>|][+-]?[0-9]?(?:[ \t]+#.*)?$")
NESTED_YAML_RE = re.compile(r"^(?:-[ \t]+|[A-Za-z0-9_.-]+:(?:[ \t]|$))")

FENCE_RE = re.compile(r"^(```|~~~)[^\n]*\n.*?^\1[ \t]*$", re.MULTILINE | re.DOTALL)
INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
MARKDOWN_LINK = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
TRIGGER_LINE_RE = re.compile(r"^[-* \t]*Trigger:\**[ \t]*[^\s<]", re.IGNORECASE | re.MULTILINE)


def _safe_resolve(path: Path) -> Path | None:
    try:
        return path.resolve(strict=False)
    except (OSError, RuntimeError):
        return None


def _strip_code(text: str) -> str:
    return INLINE_CODE_RE.sub("", FENCE_RE.sub("", text))


def _unquote_scalar(raw: str) -> tuple[str | None, str | None]:
    stripped = raw.strip()
    if not stripped:
        return "", None
    if stripped[0] == '"':
        chars: list[str] = []
        escaped = False
        idx = 1
        while idx < len(stripped):
            ch = stripped[idx]
            if escaped:
                chars.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\"}.get(ch, ch))
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                rest = stripped[idx + 1 :].strip()
                if rest and not rest.startswith("#"):
                    return None, "unexpected trailing characters after double-quoted scalar"
                return "".join(chars), None
            else:
                chars.append(ch)
            idx += 1
        return None, "unterminated double-quoted scalar"
    if stripped[0] == "'":
        chars = []
        idx = 1
        while idx < len(stripped):
            ch = stripped[idx]
            if ch == "'":
                if idx + 1 < len(stripped) and stripped[idx + 1] == "'":
                    chars.append("'")
                    idx += 2
                    continue
                rest = stripped[idx + 1 :].strip()
                if rest and not rest.startswith("#"):
                    return None, "unexpected trailing characters after single-quoted scalar"
                return "".join(chars), None
            chars.append(ch)
            idx += 1
        return None, "unterminated single-quoted scalar"
    # Plain scalar: drop trailing YAML comment (` #...`).
    comment_match = re.search(r"[ \t]+#.*$", stripped)
    if comment_match:
        stripped = stripped[: comment_match.start()].rstrip()
    return stripped, None


def _parse_frontmatter_mapping(raw_frontmatter: str) -> tuple[dict[str, str] | None, str | None]:
    """Parse flat YAML skill frontmatter using stdlib only."""

    lines = raw_frontmatter.splitlines()
    mapping: dict[str, str] = {}
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        if not line.strip() or line.lstrip().startswith("#"):
            idx += 1
            continue
        if line[0] in (" ", "\t"):
            return None, "unexpected leading indentation in frontmatter"
        match = TOP_LEVEL_KEY_RE.match(line)
        if not match:
            return None, "frontmatter must be a YAML key: value mapping"
        key = match.group(1)
        raw_value = match.group(2) if match.group(2) is not None else ""
        if key in mapping:
            return None, f"duplicate {key} key"
        idx += 1

        if BLOCK_SCALAR_HEADER_RE.match(raw_value.strip()):
            is_folded = raw_value.strip().startswith(">")
            block_lines: list[str] = []
            while idx < len(lines):
                nxt = lines[idx]
                if nxt.strip() == "":
                    block_lines.append("")
                    idx += 1
                elif nxt.startswith(" "):
                    block_lines.append(nxt)
                    idx += 1
                else:
                    break
            non_blank = [entry for entry in block_lines if entry.strip()]
            min_indent = min(
                (len(entry) - len(entry.lstrip(" ")) for entry in non_blank),
                default=0,
            )
            dedented = [entry[min_indent:] if entry.strip() else "" for entry in block_lines]
            if is_folded:
                paragraphs: list[str] = []
                current: list[str] = []
                for entry in dedented:
                    if entry == "":
                        if current:
                            paragraphs.append(" ".join(current))
                            current = []
                    else:
                        current.append(entry.strip())
                if current:
                    paragraphs.append(" ".join(current))
                mapping[key] = "\n".join(paragraphs).strip()
            else:
                mapping[key] = "\n".join(dedented).strip()
            continue

        if raw_value.strip() == "":
            sub_lines: list[str] = []
            while idx < len(lines):
                nxt = lines[idx]
                if nxt.strip() == "":
                    sub_lines.append("")
                    idx += 1
                elif nxt.startswith(" "):
                    sub_lines.append(nxt)
                    idx += 1
                else:
                    break
            non_blank_sub = [entry.strip() for entry in sub_lines if entry.strip()]
            if not non_blank_sub:
                mapping[key] = ""
            elif any(NESTED_YAML_RE.match(entry) for entry in non_blank_sub):
                if key in EXPECTED_FRONTMATTER_KEYS:
                    return None, f"{key} must be a YAML string scalar"
                mapping[key] = "<nested>"
            else:
                mapping[key] = " ".join(non_blank_sub)
            continue

        stripped_val = raw_value.strip()
        if stripped_val[0] in ("[", "{"):
            if key in EXPECTED_FRONTMATTER_KEYS:
                return None, f"{key} must be a YAML string scalar"
            mapping[key] = stripped_val
            continue

        scalar, scalar_error = _unquote_scalar(raw_value)
        if scalar_error is not None or scalar is None:
            return None, scalar_error or "invalid YAML scalar"
        if stripped_val[0] not in ('"', "'"):
            continuations = [scalar]
            while idx < len(lines):
                nxt = lines[idx]
                if nxt.strip() == "":
                    idx += 1
                elif nxt.startswith(" "):
                    cont, cont_err = _unquote_scalar(nxt)
                    if cont_err is not None or cont is None:
                        return None, cont_err or "invalid YAML continuation"
                    continuations.append(cont)
                    idx += 1
                else:
                    break
            mapping[key] = " ".join(part for part in continuations if part).strip()
        else:
            mapping[key] = scalar

    return mapping, None


def validate_skill_frontmatter(skill_path: Path, expected_name: str) -> str | None:
    """Return an error string if SKILL.md violates local skill frontmatter rules."""

    try:
        content = skill_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return f"cannot read UTF-8 SKILL.md: {exc}"

    if not content.strip():
        return "SKILL.md is empty"

    match = FRONTMATTER_RE.match(content)
    if not match:
        return "frontmatter must use exact opening and closing --- lines"

    frontmatter, parse_error = _parse_frontmatter_mapping(match.group(1))
    if parse_error is not None or frontmatter is None:
        return parse_error or "invalid YAML frontmatter"

    keys = set(frontmatter)
    missing = sorted(EXPECTED_FRONTMATTER_KEYS - keys)
    if missing:
        return f"missing required frontmatter key(s): {', '.join(missing)}"
    unsupported = sorted(keys - EXPECTED_FRONTMATTER_KEYS)
    if unsupported:
        return f"unsupported frontmatter key(s): {', '.join(unsupported)}"

    name = frontmatter["name"].strip()
    if not name:
        return "name must be non-empty"
    if not SKILL_NAME_RE.fullmatch(name):
        return "name must use lowercase letters, numbers, and single hyphens only"
    if len(name) > MAX_SKILL_NAME_LENGTH:
        return f"name exceeds {MAX_SKILL_NAME_LENGTH} characters"
    if "anthropic" in name or "claude" in name:
        return "name uses a reserved word"
    if name != expected_name:
        return f"name must match expected local skill '{expected_name}'"

    description = frontmatter["description"].strip()
    if not description:
        return "description must be non-empty"
    if "<" in description or ">" in description:
        return "description cannot contain angle brackets"
    if len(description) > MAX_SKILL_DESCRIPTION_LENGTH:
        return f"description exceeds {MAX_SKILL_DESCRIPTION_LENGTH} characters"

    return None


def _link_target(raw_target: str) -> str:
    target = raw_target.strip()
    if target.startswith("<") and ">" in target:
        target = target[1 : target.index(">")]
    elif " " in target:
        target = target.split(" ", 1)[0]
    return unquote(target).split("#", 1)[0].split("?", 1)[0]


def _extract_local_links(source: Path, root: Path) -> list[tuple[str, Path]]:
    text = _strip_code(source.read_text(encoding="utf-8"))
    results: list[tuple[str, Path]] = []
    for match in MARKDOWN_LINK.finditer(text):
        target = _link_target(match.group(1))
        if not target or target.startswith(("#", "http://", "https://", "mailto:", "data:")):
            continue
        raw_path = root / target.lstrip("/") if target.startswith("/") else source.parent / target
        results.append((target, raw_path))
    return results


def _iter_skill_markdown_files(root: Path) -> tuple[list[Path], list[str]]:
    markdown_files: list[Path] = []
    errors: list[str] = []
    seen_files: set[Path] = set()
    for tool in TOOL_DIRS:
        skills_dir = root / tool / "skills"
        if not skills_dir.is_dir():
            continue
        resolved_skills = _safe_resolve(skills_dir)
        if resolved_skills is None:
            errors.append(f"broken directory symlink: {skills_dir.relative_to(root)}")
            continue
        seen_dirs: set[Path] = {resolved_skills}
        for dirpath, dirnames, filenames in os.walk(skills_dir, followlinks=True):
            kept_dirs: list[str] = []
            for dirname in sorted(dirnames):
                candidate_dir = Path(dirpath) / dirname
                if candidate_dir.is_symlink() and not candidate_dir.is_dir():
                    if not (
                        Path(dirpath) == skills_dir and dirname == DOCTRINE_SKILL
                    ):
                        errors.append(
                            f"broken directory symlink: {candidate_dir.relative_to(root)}"
                        )
                    continue
                resolved_dir = _safe_resolve(candidate_dir)
                if resolved_dir is None:
                    errors.append(f"broken directory symlink: {candidate_dir.relative_to(root)}")
                    continue
                if resolved_dir in seen_dirs:
                    continue
                seen_dirs.add(resolved_dir)
                kept_dirs.append(dirname)
            dirnames[:] = kept_dirs
            for filename in sorted(filenames):
                if not filename.endswith(".md"):
                    continue
                candidate = Path(dirpath) / filename
                if candidate.is_symlink() and not candidate.is_file():
                    errors.append(f"broken markdown symlink: {candidate.relative_to(root)}")
                    continue
                resolved_file = _safe_resolve(candidate)
                if resolved_file is None:
                    errors.append(f"broken markdown symlink: {candidate.relative_to(root)}")
                    continue
                if resolved_file in seen_files:
                    continue
                seen_files.add(resolved_file)
                markdown_files.append(candidate)
    return markdown_files, errors


def _iter_about_markdown_files(root: Path) -> tuple[list[Path], list[str]]:
    about_dir = root / "about"
    if not about_dir.is_dir():
        return [], []
    markdown_files: list[Path] = []
    errors: list[str] = []
    for dirpath, dirnames, filenames in os.walk(about_dir, followlinks=False):
        current = Path(dirpath)
        kept_dirs: list[str] = []
        for dirname in sorted(dirnames):
            if current == about_dir and dirname == "archive":
                continue
            candidate_dir = current / dirname
            if candidate_dir.is_symlink() and not candidate_dir.is_dir():
                errors.append(f"broken directory symlink: {candidate_dir.relative_to(root)}")
                continue
            kept_dirs.append(dirname)
        dirnames[:] = kept_dirs
        for filename in sorted(filenames):
            if not filename.endswith(".md"):
                continue
            candidate = current / filename
            if candidate.is_symlink() and not candidate.is_file():
                errors.append(f"broken markdown symlink: {candidate.relative_to(root)}")
                continue
            if _safe_resolve(candidate) is None:
                errors.append(f"broken markdown symlink: {candidate.relative_to(root)}")
                continue
            markdown_files.append(candidate)
    return markdown_files, errors


def _iter_root_instruction_files(root: Path) -> tuple[list[Path], list[str]]:
    files: list[Path] = []
    errors: list[str] = []
    for filename in ROOT_INSTRUCTION_FILES:
        candidate = root / filename
        if candidate.is_symlink() and not candidate.is_file():
            errors.append(f"broken markdown symlink: {filename}")
            continue
        if candidate.is_file():
            if _safe_resolve(candidate) is None:
                errors.append(f"broken markdown symlink: {filename}")
                continue
            files.append(candidate)
    return files, errors


def check_project_shape(root: Path) -> list[str]:
    """Return project-shape contract violations for pillars, skills, triggers, and links."""

    resolved_root = root.resolve()
    errors: list[str] = []

    # (a) All five pillars exist.
    for relative in REQUIRED_PILLARS:
        if not (root / relative).is_dir():
            errors.append(f"missing project-shape pillar: {relative}/")

    # (b) Doctrine superskill router + mirrors + subskills + frontmatter; reject legacy skills.
    for tool in TOOL_DIRS:
        for name in REQUIRED_SKILLS:
            legacy_dir = root / tool / "skills" / name
            if legacy_dir.exists() or legacy_dir.is_symlink():
                errors.append(
                    f"legacy top-level pillar skill must be removed: {tool}/skills/{name}/"
                )

    router_paths: list[Path] = []
    for tool in TOOL_DIRS:
        skills_dir = root / tool / "skills"
        doctrine_dir = skills_dir / DOCTRINE_SKILL
        router_path = doctrine_dir / "SKILL.md"
        if doctrine_dir.is_symlink() and not doctrine_dir.exists():
            errors.append(f"broken doctrine superskill symlink: {tool}/skills/{DOCTRINE_SKILL}")
            continue
        if doctrine_dir.exists() or doctrine_dir.is_symlink():
            if router_path.is_symlink() and not router_path.is_file():
                errors.append(f"broken markdown symlink: {router_path.relative_to(root)}")
                continue
            if not router_path.is_file():
                errors.append(
                    f"missing doctrine superskill router in {tool}/skills/{DOCTRINE_SKILL}/: "
                    "SKILL.md"
                )
                continue
            router_paths.append(router_path)
        elif skills_dir.is_dir():
            errors.append(
                f"missing doctrine superskill mirror: {tool}/skills/{DOCTRINE_SKILL}/SKILL.md"
            )

    if not router_paths:
        errors.append(f"missing doctrine superskill router: skills/{DOCTRINE_SKILL}/SKILL.md")
    else:
        checked_routers: set[Path] = set()
        for router_path in router_paths:
            resolved_router = _safe_resolve(router_path)
            if resolved_router is None:
                errors.append(f"broken markdown symlink: {router_path.relative_to(root)}")
                continue
            if resolved_router in checked_routers:
                continue
            checked_routers.add(resolved_router)
            router_rel = router_path.relative_to(root)

            router_fm_error = validate_skill_frontmatter(router_path, DOCTRINE_SKILL)
            if router_fm_error is not None:
                errors.append(f"invalid skill frontmatter in {router_rel}: {router_fm_error}")

            linked_targets: set[Path] = set()
            for _, target_path in _extract_local_links(router_path, root):
                resolved_target = _safe_resolve(target_path)
                if resolved_target is not None:
                    linked_targets.add(resolved_target)

            for name in REQUIRED_SKILLS:
                subskill_path = router_path.parent / "subskills" / name / "SKILL.md"
                subskill_rel = subskill_path.relative_to(root)
                if subskill_path.is_symlink() and not subskill_path.is_file():
                    errors.append(f"broken markdown symlink: {subskill_rel}")
                    continue
                if not subskill_path.is_file():
                    errors.append(f"missing doctrine subskill: {subskill_rel}")
                else:
                    subskill_fm_error = validate_skill_frontmatter(subskill_path, name)
                    if subskill_fm_error is not None:
                        errors.append(
                            f"invalid skill frontmatter in {subskill_rel}: {subskill_fm_error}"
                        )
                resolved_subskill = _safe_resolve(subskill_path)
                if resolved_subskill is None or resolved_subskill not in linked_targets:
                    errors.append(
                        f"doctrine router missing link to subskills/{name}/SKILL.md: {router_rel}"
                    )

    # (c) On-demand pillars declare an authored Trigger: line outside code blocks/spans.
    for relative in ON_DEMAND_PILLAR_READMES:
        readme_path = root / relative
        if readme_path.is_symlink() and not readme_path.is_file():
            errors.append(f"broken markdown symlink: {relative}")
            continue
        if not readme_path.is_file():
            errors.append(f"missing on-demand pillar README: {relative}")
            continue
        visible_text = _strip_code(readme_path.read_text(encoding="utf-8"))
        if not TRIGGER_LINE_RE.search(visible_text):
            errors.append(f"missing Trigger: declaration in {relative}")

    # (d) Relative Markdown links across live about/, local skills, and root instruction files.
    about_files, about_errors = _iter_about_markdown_files(root)
    skill_files, skill_errors = _iter_skill_markdown_files(root)
    instruction_files, instruction_errors = _iter_root_instruction_files(root)
    for err in (*about_errors, *skill_errors, *instruction_errors):
        if err not in errors:
            errors.append(err)

    markdown_files = [*about_files, *skill_files, *instruction_files]
    for source in markdown_files:
        for target, raw_resolved in _extract_local_links(source, root):
            resolved = _safe_resolve(raw_resolved)
            if resolved is None:
                errors.append(f"broken relative link: {source.relative_to(root)} -> {target}")
                continue
            if not resolved.is_relative_to(resolved_root):
                errors.append(
                    f"relative link escapes repository root: {source.relative_to(root)} -> {target}"
                )
                continue
            if not resolved.exists():
                errors.append(f"broken relative link: {source.relative_to(root)} -> {target}")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", type=Path, default=Path("."))
    args = parser.parse_args()
    root = args.root.resolve()
    errors = check_project_shape(root)
    if errors:
        print("Project-shape contract violations:")
        for error in errors:
            print(f"- {error}")
        return 1
    print("Project shape and relative links verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
