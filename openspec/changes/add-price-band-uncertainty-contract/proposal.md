# Proposal: Price-Band Evidence and Uncertainty Contract (`B1` / Option B)

- **Status:** Draft (Contract-First Proposal — Revised after Step 2 Round 1 Review `33532db3`; Unsigned — **NO** model training, artifact export, or UI implementation is authorized until an explicit owner `Sign-off:` line is recorded below).
- **Routing:** Owner Option B on `pa-2026-12-27-price-bands-contract` (Item #15 / `B1`).
- **Doctrine posture:** Uses the existing escape hatch in `about/heart-and-soul/v1.md` (*"production forecasting, automated valuation, or price prediction without a separately adopted evidence and uncertainty contract"*) and `about/heart-and-soul/vision.md` Non-Negotiable Rule 2 (*"Observed transaction evidence, derived interpretation, and any separately approved forecast or valuation must be labeled distinctly rather than presented as interchangeable facts"*), fulfilling `REQ-price-forecasting-001`. **Zero edits to `about/heart-and-soul/v1.md` or `about/heart-and-soul/vision.md` are required or made.**

## Why

Visitors comparing Singapore homes frequently inspect blocks or projects with heterogeneous sizes, storeys, lease profiles, or thin recent sales where a single 12- or 36-month historical median hides real price dispersion.

- `[Observed]` The public map (`web/`, `rev-e723fdadb32b5369`, 13,430 homes, 978,014 transactions) already publishes observed historical medians, sample counts, windows, and individual transaction rows — and rightly abstains from unverified guesses.
- `[Observed]` `about/heart-and-soul/v1.md` explicitly defers production forecasting, automated valuation, or price prediction *unless governed by a separately adopted evidence and uncertainty contract*.
- `[Observed]` `openspec/specs/price-forecasting/spec.md` (`REQ-price-forecasting-001`) establishes only a research baseline and requires a dedicated OpenSpec change before any production forecasting behavior is implemented.
- `[Inferred]` A calibrated **P10–P90 modelled reference price band** (80% empirical prediction interval) trained strictly offline from verified `public_export` snapshots derived from PostgreSQL can help visitors gauge realistic dispersion and contextualize outlier asking prices elsewhere — **only if** home-level conditioning parity, zero-leakage temporal validation, horizon-aligned calibration, anti-gaming abstention, startup-budget isolation, and strict visual/interaction separation from observed facts are locked into an owner-signed contract *before* a single line of modelling or UI code is written.

## What Changes

- Defines a standalone, contract-first OpenSpec capability (`price-band-uncertainty-contract`) specifying the evidence, backtest, calibration, abstention, static-artifact, and UI disclosure rules for offline per-home (and per-home×HDB-flat-type) P10–P90 transaction PSF reference bands.
- Locks an offline-only, DB-free architecture inside `src/main/home_products/` (or sibling DB-free offline consumer) reading strictly the verified `public_export` snapshot and `Built.homes` (exact `home_index.homes.id` alignment after `split_blocks`/`split_projects`) with fixed deterministic seeds and zero runtime model serving.
- Locks strict train/backtest-vs-serve parity: predictors condition exclusively on home-level (or home×flat-type) aggregates observable at origin `T`, never on held-out transaction attributes or non-dated static proximity layers.
- Specifies strict expanding-window walk-forward backtesting with row-level causal lags, both future-window and within-training leakage sentinels, horizon-aligned rolling-origin conformal calibration residuals, per-source cutoffs (`end_month.sale_hdb` / `end_month.sale_private`), regime-shift stress checks across 2020–2026 Singapore cycles, global and per-segment coverage (`80% ± 4pp`) and tail symmetry (`10% ± 3pp`), strict positivity/monotonicity (`0 < P10 <= P50 <= P90`), minimum sample counts (`N_min`), pre-prediction baseline eligibility parity, and a `<= 15%` excessive-uncertainty abstention ceiling.
- Specifies separate, optional, lazy-loaded static products (`home_price_bands <= 256 KiB`, `price_band_backtest_report <= 64 KiB`) adding `0 bytes` to `home-index.json.gz`, `0 bytes` of band/report transfer before first map interaction, `<= 1 KiB` total manifest metadata overhead, and lazy client module isolation so all existing `web/budgets.json` caps (`shell <= 100 KiB`, `startupHomes <= 400 KiB`, `firstMap <= 1280 KiB`) hold.
- Specifies strict Rule 2 UI visual, copy, interaction, and flat-type scope separation (`Modelled reference band (P10–P90)`, range-first display, inline provenance and non-valuation disclaimer; zero map measures, filters, rankings, or residual/deal-score badges derived from modelled bands).
- **No implementation code, trained models, static artifacts, or UI components are shipped in this contract-draft slice.**

## Success Criteria

1. No model training, export, or UI implementation begins until the owner signs the contract in `#Owner Contract Sign-off Gate` below.
2. Backtest conditioning matches served granularity (home-level or home×flat-type aggregates observable `<= T` only), passes both future-`(T, T+H]` and within-training leakage sentinels, uses horizon-aligned rolling-origin calibration residuals, aligns `train_as_of` per source, and excludes non-dated static-2026 proximity covariates unless date-effective historical proximity is verified.
3. Every published housing segment passes minimum held-out sample gates (`N_min >= 200` overall, `>= 50` per 2020–2026 regime slice), achieves out-of-sample P10–P90 coverage within `80% ± 4pp` (`76.0%`–`84.0%`), keeps both one-sided tail rates within `10% ± 3pp` (`7.0%`–`13.0%`) globally and per segment, holds worst-regime coverage `>= 65.0%`, enforces `0 < P10 <= P50 <= P90`, caps `excessive_uncertainty` abstention at `<= 15%` of data-eligible homes, and beats the naive baseline on mean pinball loss over the exact same pre-prediction data-eligibility mask; any failing segment is withheld fail-closed.
4. Homes failing data-eligibility or relative-width (`<= 60%`) criteria emit explicit abstention reason codes (`lease_end is None` checked without treating Freehold `0` as missing) instead of fallback estimates.
5. Published artifacts add `0 bytes` to `home-index.json.gz`, transfer `0 bytes` of band/report payload before first map interaction, add `<= 1 KiB` to `manifest.json`, keep bands `<= 256 KiB` and report `<= 64 KiB` compressed, and isolate band parsing/validation inside lazy UI chunks so `web/budgets.json` caps (`shell <= 100 KiB`, `startupHomes <= 400 KiB`, `firstMap <= 1280 KiB`) hold.
6. Every public UI rendering separates `Modelled reference band (P10–P90)` from observed facts, forbids any map measure/filter/rank/residual badge derived from bands, withholds mixed-block bands under active HDB flat-type filters when no flat-type band slice exists, and displays inline backtest coverage and non-valuation caveats.

## Capabilities

### New Capabilities

- `price-band-uncertainty-contract`: Evidence, zero-leakage walk-forward backtesting, horizon-aligned calibration, fail-closed abstention, separate offline static artifact packaging, and Observed-vs-Modelled UI separation for P10–P90 reference price bands.

### Modified Capabilities

None in this contract-only draft. After explicit owner sign-off and passing offline backtest evidence, follow-up implementation slices will wire `home_price_bands` as an optional product alongside `property-map-data-products` and lazy disclosure inside `property-map-explorer` without altering observed transaction contracts.

## Impact

- **This draft slice:** Adds `openspec/changes/add-price-band-uncertainty-contract/` policy, design, task gate, and `v1-reserved` specification files only. Zero edits to `about/heart-and-soul/`, `src/`, or `web/`.
- **Post-sign-off implementation (gated):** Offline DB-free Python training/backtest/verification module under `src/main/home_products/` (or sibling DB-free offline consumer), optional revisioned static artifacts (`home-price-bands.json.gz` and `price-band-backtest-report.json.gz`), Data Catalog report entry, and lazy-loaded disclosure module/card in `web/src/ui/`.
- **Zero collector or runtime API changes:** Consumes only verified `public_export` snapshots derived from PostgreSQL; introduces zero live inference servers (preserving the static-map-only topology in RFC 0001) and zero database imports in `src/main/home_products/` (preserving `about/lay-and-land/components.md` Boundary Notes and `about/lay-and-land/dependencies.md` Boundary Constraints).

## Out of Scope

- Amending `about/heart-and-soul/v1.md` or `about/heart-and-soul/vision.md`.
- Live runtime valuation APIs, browser-side model training, or interactive per-unit appraisal calculators.
- Single-point "Automated Valuation Model (AVM)", "Fair Value", "Bank Valuation", residual "deal scores", "undervalued/overpriced" badges, or bidding/negotiation advice (`vision.md` Rule 3).
- Any map colour measure (default or optional), filter, or ranking/sorting driven by modelled price bands or observed-minus-modelled residuals.
- Ingesting portal asking prices, live listings, crowdsourced renovation ratings, BTO town-level annual ranges, or unsourced heuristics (`config/school_quality.yaml`) as model features.
- Rental price-band modelling in Phase 1 (deferred unless separately contracted and backtested on official rental datasets, noting URA banded rental area uncertainty and absent HDB rental floor areas).

## Owner Contract Sign-off Gate

> **Hard gate:** Per `about/heart-and-soul/v1.md` and `REQ-price-band-uncertainty-contract-001`, agents MUST NOT begin model training, static artifact export, or UI implementation until this proposal passes independent review and carries an explicit owner sign-off line below.

Sign-off: *(pending explicit owner approval — do not implement before signed)*
