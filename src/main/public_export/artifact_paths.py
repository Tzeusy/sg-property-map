from __future__ import annotations

from pathlib import Path


def resolve_publication_artifact_path(*, base_dir: Path, relative_path: str) -> Path:
    candidate = (base_dir / relative_path).resolve()
    base_resolved = base_dir.resolve()
    try:
        candidate.relative_to(base_resolved)
    except ValueError as exc:
        msg = f"Artifact path escapes publication root: {relative_path}"
        raise ValueError(msg) from exc
    return candidate
