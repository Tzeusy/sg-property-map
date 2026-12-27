# Review and Documentation

The canonical `/th-engineering` review posture applies by reference. These rules add Property
Agent's blocking findings, landing-trailer duties, and documentation synchronization checks.

## Blocking Review Findings

Block a change that:

- introduces live backend API dependencies, third-party scripts, credentials, or server-owned
  user state into the anonymous static map (`web/` or published bundles)
- weakens source-safety guardrails or omits the collector rate/retry/cache impact note required
  by [`AGENTS.md`](../../AGENTS.md)
- changes an analytical, `home_products`, or `public_export` contract without matching parity,
  provenance, budget, and consumer evidence
- introduces skipped tests, `xfail` masks, retry wrappers, fixed ports, or wall-clock timing
  assertions inside the hermetic gate
- changes observable behavior without updating its governing `openspec/` requirement and
  traceability citation in the same change
- leaves `about/`, `.claude/skills/doctrine/` (and `.codex/` / `.gemini/` mirrors), or
  operational runbooks pointing at retired paths or obsolete runtime ownership

## Landing, Governance Trailers, and Second Look

- **Exact-head local evidence**: commits land through `just land` (`tools/land`) with passing
  exact-head `just gate` (`tools/gate`) evidence (or a verified exact-head report from
  [`scripts/run_local_quality_gates.py`](../../scripts/run_local_quality_gates.py)) and
  required governance trailers (`Review: ...`, plus `Scope-Review:` / `Removes-Requirements:`
  when adding or removing OpenSpec `REQ-` IDs). Missing, stale, or failed local gate evidence
  is blocking.
- **Independent review and cold watcher**: local landing defends against accident, not
  deliberate tampering. High-risk or cross-boundary changes require independent exact-head
  review before landing, and independent cold `tools/watch-main` runs serve as the
  post-landing second look on `main`.
- **Advisory CI**: GitHub Actions pending, skipped, failed, queue, billing, or capacity state
  is advisory only and is never a merge blocker.

## Same-Change Documentation Duties

Authors identify the governing doctrine ([`about/heart-and-soul/`](../heart-and-soul/README.md)),
RFC ([`about/legends-and-lore/`](../legends-and-lore/README.md)), OpenSpec requirement,
topology map ([`about/lay-and-land/`](../lay-and-land/README.md)), and verification row; supply
real observed command output; and update affected pillar docs and `doctrine` subskill indexes
in the same change. Operational procedures belong in [`docs/SETUP_GUIDE.md`](../../docs/SETUP_GUIDE.md),
[`docs/OPERATOR_RUNBOOK.md`](../../docs/OPERATOR_RUNBOOK.md), and
[`docs/CI_QUALITY_GATES.md`](../../docs/CI_QUALITY_GATES.md) — link to them rather than
duplicating volatile commands here.
