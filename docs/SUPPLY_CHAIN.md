# Dependency and Supply-Chain Policy

This repository treats dependency updates as reviewed code changes. Python, `web/` npm,
GitHub Actions, and PostgreSQL container bases are locked, checked by the authoritative local
quality runner, and updated manually on the operator's schedule.
The policy source is `config/dependency_policy.json`; `scripts/check_supply_chain_policy.py`
validates that configuration and the generated reports.

## Manual dependency updates

Automated Dependabot PRs are intentionally disabled to avoid recurring bot churn on a
personal-homelab static map repository. Update locked dependencies intentionally in batches:

| Ecosystem | Scope | Update command |
| --- | --- | --- |
| uv | `/pyproject.toml` + `/uv.lock` | `uv lock --upgrade && uv sync --frozen` |
| npm | `/web/package.json` + `/web/package-lock.json` | `npm --prefix web update` |
| GitHub Actions | `/.github/workflows` | Pin updated full commit SHAs with release comment |
| Docker | `/docker/postgres/Dockerfile` | Pin updated tag + multi-platform digest |

GitHub Actions use full commit SHAs with a release comment. Docker bases in
`docker/postgres/Dockerfile` use a readable tag plus an immutable multi-platform digest. Tool
versions such as Node, `uv`, and OpenSpec are exact. Keep the tag/version when updating a
digest or SHA so reviewers can identify the intended release.

## Vulnerability policy

The mandatory `supply-chain-policy` local gate creates JSON reports and then enforces them:

- **Python**: any known advisory in the frozen runtime graph blocks the change. `pip-audit`
  does not expose one normalized severity scale across all advisory sources, so silently
  accepting an unscored advisory would be ambiguous.
- **npm (`web/`)**: `high` and `critical` advisories block. `moderate`, `low`, and `info`
  remain visible in the retained report and should be cleared in normal update work.
- **Audit-tool failures are blocking**: only the documented advisory-found exit code is
  deferred to the report evaluator; network, resolver, and malformed-report failures fail
  immediately.

`build/supply-chain/` contains the exact frozen requirements export, Python and npm audit
JSON, and Python and `web/node_modules` license inventories used by the gate. The optional
advisory Actions run also uploads this directory with its exact-head report.

## License policy

The local gate reports the complete installed Python (`pip-licenses`) and `web/node_modules`
license inventories. Empty, `UNKNOWN`, and `UNLICENSED` declarations block. Licenses
containing `AGPL`, `SSPL`, `BUSL`, `Commons Clause`, or `PolyForm` markers also block pending
explicit legal/product review.

Changing this deny/review policy is a security/legal posture change. Update
`config/dependency_policy.json` in a separately reviewed change with rationale and evidence;
do not suppress a package from the generated inventory.

## Overrides and compatibility constraints

Prefer upgrading or replacing the parent dependency. Every unavoidable npm override in
`web/package.json` must have an exact matching entry in `config/dependency_policy.json` with
ecosystem, package, exact version, introduction and review-by dates, concrete reason, and
`removal_test: true`. There are currently no active npm overrides.

Python has one dated compatibility tuple in `config/dependency_policy.json`
(`python-typing-toolchain`, reviewed by `2027-03-31`): `ty==0.0.15`, `pyshp==3.0.3`, and
`sqlalchemy==2.0.46`. This is not a vulnerability hold: it preserves the mandatory `uv run ty check`
type gate while carrying zero known advisories. The local runner tests removal in an isolated
environment so the hold fails policy once an unpinned resolution passes `uv run ty check`.

## Local reproduction

Recreate dependency trees without changing lockfiles:

```bash
uv sync --frozen
npm --prefix web ci --ignore-scripts
```

Run the policy contract and focused regression tests:

```bash
uv run python scripts/check_supply_chain_policy.py
uv run pytest -q src/test/test_supply_chain_policy.py src/test/test_ci_quality_gates.py
```

Generate and evaluate the same reports produced by the authoritative runner:

```bash
uv run python scripts/check_supply_chain_policy.py \
  --generate-reports --reports-dir build/supply-chain
uv run python scripts/check_supply_chain_policy.py --test-override-removal
```

Dependency changes still require the normal risk-scaled lint, type, test, build, OpenSpec,
shape, and `web/` gates in [`docs/CI_QUALITY_GATES.md`](CI_QUALITY_GATES.md).
