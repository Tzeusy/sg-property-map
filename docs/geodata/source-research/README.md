# Geodata Source Research Workflow

This directory defines the recurring workflow and artifacts for selecting amenity geodata
sources using a free-first scorecard model.

## Artifact Structure

- Template: `docs/geodata/source-research/scorecard-template.yaml`
- Point-in-time scorecards: `docs/geodata/source-research/scorecards/<scorecard_id>.yaml`
- Probe evidence bundles: `docs/geodata/source-research/probes/<probe_id>/`
- Active source mapping config: `config/amenity_sources.yaml`

## Recurring Cadence and Ownership

- Cadence: quarterly review (Q1/Q2/Q3/Q4), with update committed in the first week.
- Accountable owner: `geo-data-platform`.
- Required reviewer roles:
  - `backend-platform`
  - `product-research`

## Unscheduled Review Triggers

Run an unscheduled scorecard review when any of the following occurs:

- Primary source fails freshness SLO twice in 14 days.
- Source licensing, terms, or usage restrictions change.
- Source coverage drops below 95% for target geography.
- Source endpoint deprecation/breaking contract notice is published.
- A newly discovered free source materially improves quality or reliability.

## Paid Source Policy (Free-First)

Paid sources are allowed only when all viable free options are insufficient for the
target amenity family. The selected decision entry must include
`free_option_insufficiency_rationale` with explicit evidence covering:

- coverage gap,
- update-cadence gap,
- operational-reliability gap,
- and cost/benefit justification.

## data.gov.sg Rate-Limit Compliance Plan

The active scorecard must include a `data_gov_sg_rate_limit_plan` section that is
testable and kept in sync with implementation defaults. The plan must explicitly
cover:

- throttling limits (per-host request cap, low concurrency, scheduler jitter),
- bounded exponential backoff with jitter for transient failures only,
- caching/conditional request behavior, and
- safe cadence behavior (bulk snapshots + local diffing instead of tight polling).

Validation probes are required in `validation_probes` and must:

- declare `requires_env_var: DATA_GOV_SG_API_KEY`,
- use commands that consume the key from local `.env`/environment without printing it,
- and produce deterministic pass/fail outcomes in CI/local runs.

## Required Update Steps

1. Copy and fill `scorecard-template.yaml` into `scorecards/<new_id>.yaml`.
2. Update `config/amenity_sources.yaml` with chosen primary/fallback mappings.
3. Verify `data_gov_sg_rate_limit_plan` + `validation_probes` are present in the scorecard.
4. Run:
   - `uv run pytest src/test/test_amenity_source_research.py`
5. Keep both the scorecard and config changes in the same commit.
