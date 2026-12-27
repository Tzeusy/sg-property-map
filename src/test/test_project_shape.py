"""Unit tests for the five-pillar project-shape validator."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from scripts.check_project_shape import (  # noqa: E402
    ON_DEMAND_PILLAR_READMES,
    REQUIRED_PILLARS,
    REQUIRED_SKILLS,
    check_project_shape,
)


def _build_valid_shape(root: Path) -> None:
    for pillar in REQUIRED_PILLARS:
        (root / pillar).mkdir(parents=True, exist_ok=True)

    (root / "about" / "heart-and-soul" / "README.md").write_text(
        "# Heart and Soul\n\nSee [vision](vision.md).\n",
        encoding="utf-8",
    )
    (root / "about" / "heart-and-soul" / "vision.md").write_text(
        "# Vision\n",
        encoding="utf-8",
    )

    for readme in ON_DEMAND_PILLAR_READMES:
        (root / readme).write_text(
            f"# {Path(readme).parent.name}\n\n"
            "**Trigger:** Drift in this pillar required a dedicated contract.\n",
            encoding="utf-8",
        )

    doctrine_dir = root / ".claude" / "skills" / "doctrine"
    subskills_dir = doctrine_dir / "subskills"
    router_rows = []
    for pillar in REQUIRED_SKILLS:
        sub_dir = subskills_dir / pillar
        sub_dir.mkdir(parents=True, exist_ok=True)
        (sub_dir / "SKILL.md").write_text(
            f"---\nname: {pillar}\ndescription: >\n  Load {pillar} index.\n---\n\n# {pillar}\n",
            encoding="utf-8",
        )
        router_rows.append(f"| {pillar} | [{pillar}](subskills/{pillar}/SKILL.md) |")

    (doctrine_dir / "SKILL.md").write_text(
        "---\nname: doctrine\ndescription: >\n  Route project knowledge.\n---\n\n"
        "# Doctrine\n\n"
        "| Pillar | Load |\n|---|---|\n" + "\n".join(router_rows) + "\n",
        encoding="utf-8",
    )

    for mirror in (".codex", ".gemini"):
        mirror_skills = root / mirror / "skills"
        mirror_skills.mkdir(parents=True, exist_ok=True)
        (mirror_skills / "doctrine").symlink_to("../../.claude/skills/doctrine")

    (root / "GEMINI.md").write_text(
        "# GEMINI\n\nSee [vision](about/heart-and-soul/vision.md).\n",
        encoding="utf-8",
    )


def test_valid_project_shape_passes(tmp_path: Path) -> None:
    _build_valid_shape(tmp_path)
    # Archived documents are excluded from live relative-link checks.
    archived = tmp_path / "about" / "archive" / "old.md"
    archived.parent.mkdir(parents=True, exist_ok=True)
    archived.write_text("See [gone](../does-not-exist.md).\n", encoding="utf-8")

    assert check_project_shape(tmp_path) == []


def test_repository_passes_project_shape_check() -> None:
    assert check_project_shape(REPO_ROOT) == []


def test_missing_pillar_fails(tmp_path: Path) -> None:
    _build_valid_shape(tmp_path)
    (tmp_path / "openspec").rmdir()

    errors = check_project_shape(tmp_path)

    assert "missing project-shape pillar: openspec/" in errors


def test_missing_doctrine_router_fails(tmp_path: Path) -> None:
    _build_valid_shape(tmp_path)
    (tmp_path / ".claude" / "skills" / "doctrine" / "SKILL.md").unlink()

    errors = check_project_shape(tmp_path)

    assert "missing doctrine superskill router: skills/doctrine/SKILL.md" in errors
    assert "missing doctrine superskill router in .claude/skills/doctrine/: SKILL.md" in errors


def test_missing_mirror_in_existing_tool_skills_dir_fails(tmp_path: Path) -> None:
    _build_valid_shape(tmp_path)
    (tmp_path / ".codex" / "skills" / "doctrine").unlink()

    errors = check_project_shape(tmp_path)

    assert "missing doctrine superskill mirror: .codex/skills/doctrine/SKILL.md" in errors


def test_empty_doctrine_dir_in_mirror_fails(tmp_path: Path) -> None:
    _build_valid_shape(tmp_path)
    codex_doctrine = tmp_path / ".codex" / "skills" / "doctrine"
    codex_doctrine.unlink()
    codex_doctrine.mkdir()

    errors = check_project_shape(tmp_path)

    assert "missing doctrine superskill router in .codex/skills/doctrine/: SKILL.md" in errors


def test_symlink_to_dir_without_skill_md_fails(tmp_path: Path) -> None:
    _build_valid_shape(tmp_path)
    empty_target = tmp_path / ".claude" / "skills" / "empty-dir"
    empty_target.mkdir()
    gemini_doctrine = tmp_path / ".gemini" / "skills" / "doctrine"
    gemini_doctrine.unlink()
    gemini_doctrine.symlink_to("../../.claude/skills/empty-dir")

    errors = check_project_shape(tmp_path)

    assert "missing doctrine superskill router in .gemini/skills/doctrine/: SKILL.md" in errors


def test_missing_subskill_link_fails(tmp_path: Path) -> None:
    _build_valid_shape(tmp_path)
    router = tmp_path / ".claude" / "skills" / "doctrine" / "SKILL.md"
    # Inline code does not satisfy the Markdown link requirement.
    router.write_text(
        router.read_text(encoding="utf-8").replace(
            "[lay-and-land](subskills/lay-and-land/SKILL.md)",
            "`subskills/lay-and-land/SKILL.md`",
        ),
        encoding="utf-8",
    )

    errors = check_project_shape(tmp_path)

    assert any(
        "doctrine router missing link to subskills/lay-and-land/SKILL.md" in error
        for error in errors
    )


def test_missing_subskill_file_fails(tmp_path: Path) -> None:
    _build_valid_shape(tmp_path)
    (
        tmp_path / ".claude" / "skills" / "doctrine" / "subskills" / "craft-and-care" / "SKILL.md"
    ).unlink()

    errors = check_project_shape(tmp_path)

    assert any(
        "missing doctrine subskill: .claude/skills/doctrine/subskills/craft-and-care/SKILL.md"
        in error
        for error in errors
    )


def test_frontmatter_missing_or_invalid_fails(tmp_path: Path) -> None:
    _build_valid_shape(tmp_path)
    router = tmp_path / ".claude" / "skills" / "doctrine" / "SKILL.md"
    router.write_text(
        "# No Frontmatter\n\n"
        + "\n".join(f"[{p}](subskills/{p}/SKILL.md)" for p in REQUIRED_SKILLS)
        + "\n",
        encoding="utf-8",
    )

    errors = check_project_shape(tmp_path)

    assert any(
        "invalid skill frontmatter in .claude/skills/doctrine/SKILL.md: "
        "frontmatter must use exact opening and closing --- lines" in error
        for error in errors
    )


def test_frontmatter_extra_key_fails(tmp_path: Path) -> None:
    _build_valid_shape(tmp_path)
    subskill = (
        tmp_path / ".claude" / "skills" / "doctrine" / "subskills" / "heart-and-soul" / "SKILL.md"
    )
    subskill.write_text(
        "---\nname: heart-and-soul\ndescription: Doctrine index.\nmetadata:\n  owner: team\n---\n",
        encoding="utf-8",
    )

    errors = check_project_shape(tmp_path)

    assert any(
        "invalid skill frontmatter in "
        ".claude/skills/doctrine/subskills/heart-and-soul/SKILL.md: "
        "unsupported frontmatter key(s): metadata" in error
        for error in errors
    )


def test_frontmatter_wrong_name_fails(tmp_path: Path) -> None:
    _build_valid_shape(tmp_path)
    subskill = (
        tmp_path / ".claude" / "skills" / "doctrine" / "subskills" / "legends-and-lore" / "SKILL.md"
    )
    subskill.write_text(
        "---\nname: wrong-name\ndescription: RFC index.\n---\n",
        encoding="utf-8",
    )

    errors = check_project_shape(tmp_path)

    assert any(
        "invalid skill frontmatter in "
        ".claude/skills/doctrine/subskills/legends-and-lore/SKILL.md: "
        "name must match expected local skill 'legends-and-lore'" in error
        for error in errors
    )


def test_frontmatter_description_angle_brackets_and_length_fail(tmp_path: Path) -> None:
    _build_valid_shape(tmp_path)
    subskill_a = (
        tmp_path / ".claude" / "skills" / "doctrine" / "subskills" / "lay-and-land" / "SKILL.md"
    )
    subskill_a.write_text(
        "---\nname: lay-and-land\ndescription: Load <placeholder> maps.\n---\n",
        encoding="utf-8",
    )
    subskill_b = (
        tmp_path / ".claude" / "skills" / "doctrine" / "subskills" / "spec-and-spine" / "SKILL.md"
    )
    subskill_b.write_text(
        f"---\nname: spec-and-spine\ndescription: {'x' * 1025}\n---\n",
        encoding="utf-8",
    )

    errors = check_project_shape(tmp_path)

    assert any("description cannot contain angle brackets" in error for error in errors)
    assert any("description exceeds 1024 characters" in error for error in errors)


def test_empty_subskill_file_fails(tmp_path: Path) -> None:
    _build_valid_shape(tmp_path)
    subskill = (
        tmp_path / ".claude" / "skills" / "doctrine" / "subskills" / "craft-and-care" / "SKILL.md"
    )
    subskill.write_text("", encoding="utf-8")

    errors = check_project_shape(tmp_path)

    assert any(
        "invalid skill frontmatter in "
        ".claude/skills/doctrine/subskills/craft-and-care/SKILL.md: SKILL.md is empty" in error
        for error in errors
    )


def test_legacy_top_level_pillar_skill_is_rejected(tmp_path: Path) -> None:
    _build_valid_shape(tmp_path)
    legacy = tmp_path / ".codex" / "skills" / "heart-and-soul" / "SKILL.md"
    legacy.parent.mkdir(parents=True, exist_ok=True)
    legacy.write_text("---\nname: heart-and-soul\ndescription: legacy.\n---\n", encoding="utf-8")

    errors = check_project_shape(tmp_path)

    assert "legacy top-level pillar skill must be removed: .codex/skills/heart-and-soul/" in errors


def test_missing_or_fenced_on_demand_trigger_fails(tmp_path: Path) -> None:
    _build_valid_shape(tmp_path)
    (tmp_path / "about" / "lay-and-land" / "README.md").write_text(
        "# Lay and Land\n\nNo trigger declared here.\n",
        encoding="utf-8",
    )
    (tmp_path / "about" / "craft-and-care" / "README.md").write_text(
        "# Craft and Care\n\nTrigger: <placeholder>\n",
        encoding="utf-8",
    )
    (tmp_path / "about" / "legends-and-lore" / "README.md").write_text(
        "# Legends and Lore\n\n```markdown\n**Trigger:** Example inside fence only.\n```\n",
        encoding="utf-8",
    )

    errors = check_project_shape(tmp_path)

    assert "missing Trigger: declaration in about/lay-and-land/README.md" in errors
    assert "missing Trigger: declaration in about/craft-and-care/README.md" in errors
    assert "missing Trigger: declaration in about/legends-and-lore/README.md" in errors


def test_broken_relative_link_in_about_skill_and_gemini_fails(tmp_path: Path) -> None:
    _build_valid_shape(tmp_path)
    (tmp_path / "about" / "lay-and-land" / "components.md").write_text(
        "# Components\n\n"
        "Valid code example `[ignored](does-not-exist.md)`.\n\n"
        "Broken [missing target](../missing.md).\n",
        encoding="utf-8",
    )
    subskill = (
        tmp_path / ".claude" / "skills" / "doctrine" / "subskills" / "spec-and-spine" / "SKILL.md"
    )
    subskill.write_text(
        subskill.read_text(encoding="utf-8") + "\nSee [broken](../nonexistent/SKILL.md).\n",
        encoding="utf-8",
    )
    (tmp_path / "GEMINI.md").write_text(
        "# GEMINI\n\nSee [missing](about/does-not-exist.md).\n",
        encoding="utf-8",
    )

    errors = check_project_shape(tmp_path)

    assert "broken relative link: about/lay-and-land/components.md -> ../missing.md" in errors
    assert (
        "broken relative link: .claude/skills/doctrine/subskills/spec-and-spine/SKILL.md "
        "-> ../nonexistent/SKILL.md"
    ) in errors
    assert "broken relative link: GEMINI.md -> about/does-not-exist.md" in errors
    assert not any("does-not-exist.md" in error and "components.md" in error for error in errors)


def test_relative_link_escaping_repo_root_fails(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("outside\n", encoding="utf-8")
    _build_valid_shape(repo)
    (repo / "about" / "lay-and-land" / "components.md").write_text(
        "# Components\n\nSee [escape](../../../outside.txt).\n",
        encoding="utf-8",
    )

    errors = check_project_shape(repo)

    assert (
        "relative link escapes repository root: about/lay-and-land/components.md "
        "-> ../../../outside.txt"
    ) in errors


def test_dangling_and_circular_markdown_symlinks_fail_gracefully(tmp_path: Path) -> None:
    _build_valid_shape(tmp_path)
    dangling = tmp_path / "about" / "lay-and-land" / "dangling.md"
    dangling.symlink_to("missing-target.md")

    loop_a = tmp_path / ".claude" / "skills" / "doctrine" / "loop-a.md"
    loop_b = tmp_path / ".claude" / "skills" / "doctrine" / "loop-b.md"
    loop_a.symlink_to("loop-b.md")
    loop_b.symlink_to("loop-a.md")

    errors = check_project_shape(tmp_path)

    assert "broken markdown symlink: about/lay-and-land/dangling.md" in errors
    assert "broken markdown symlink: .claude/skills/doctrine/loop-a.md" in errors
    assert "broken markdown symlink: .claude/skills/doctrine/loop-b.md" in errors


def test_broken_doctrine_symlink_fails(tmp_path: Path) -> None:
    _build_valid_shape(tmp_path)
    gemini_link = tmp_path / ".gemini" / "skills" / "doctrine"
    gemini_link.unlink()
    gemini_link.symlink_to("../../.claude/skills/does-not-exist")

    errors = check_project_shape(tmp_path)

    assert "broken doctrine superskill symlink: .gemini/skills/doctrine" in errors
