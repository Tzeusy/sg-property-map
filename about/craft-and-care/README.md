# Craft and Care

**Trigger:** Source-safety regressions, static-publication parity drift, secret-handling risks, and local-gate integrity failures required project-specific execution, testing, and review rules beyond the default engineering bar.

This pillar records only Property Agent's project-specific additions and overrides to the
canonical `/th-engineering` engineering bar, adopted by reference. If an explicit rule here
conflicts with the default bar, this pillar wins.

## Reading Order

1. Apply `/th-engineering` (`subskills/engineering-bar/SKILL.md`) for canonical defaults.
2. Read [`engineering-bar.md`](engineering-bar.md) for domain-specific invariants and the `main` production-sensitivity verdict.
3. Read [`testing-and-verification.md`](testing-and-verification.md) for `agentic-ci` local gating, landing, test-suite integrity, and risk-scaled evidence.
4. Read [`review-and-documentation.md`](review-and-documentation.md) before review, landing, or contract-sensitive changes.

## Scope

This pillar governs how changes are implemented, verified, reviewed, and landed. Purpose
belongs in [`about/heart-and-soul/`](../heart-and-soul/README.md), design contracts in
[`about/legends-and-lore/`](../legends-and-lore/README.md), normative behavior in `openspec/`,
and component placement in [`about/lay-and-land/`](../lay-and-land/README.md).
