# Tasks: Price-Band Evidence and Uncertainty Contract

> **HARD GATE:** All implementation tasks below (`1.1`–`4.4`) are **blocked** until Step 0 (`0.1`–`0.3`) is completed and `proposal.md` carries an explicit owner `Sign-off: <identity> <YYYY-MM-DD>` line.

## 0. Contract Sign-off Gate (HARD PREREQUISITE)

- [ ] 0.1 Complete independent Coherence + Adversarial review of `proposal.md`, `design.md`, and `specs/price-band-uncertainty-contract/spec.md`
- [ ] 0.2 Obtain explicit owner `Sign-off: <identity> <YYYY-MM-DD>` in `proposal.md` (including explicit decision on Open Questions 1–3; zero model training, artifact export, or UI implementation before sign-off is recorded)
- [ ] 0.3 Upon owner sign-off, promote `REQ-price-band-uncertainty-contract-001` through `007` from `v1-reserved` to `v1-mandatory` in the implementation slice and attach behavior-test citations

## 1. Offline DB-Free Feature Pipeline and Walk-Forward Backtest Harness

- [ ] 1.1 Build deterministic DB-free offline feature extractor under `src/main/home_products/` consuming strictly verified `Source` (`public_export`) and `Built.homes` (post `split_blocks`/`split_projects`), conditioning strictly on home-level (or home×flat-type) aggregates observable `<= cutoff`, computing point-in-time `remaining_lease_at_cutoff` (with `lease_end is None` Freehold-safe handling), and excluding non-dated static proximity layers, portal listings, unsourced heuristics, `loc == 2`, and open-ended floor-area targets
- [ ] 1.2 Implement expanding-window walk-forward backtest runner with per-source cutoffs (`end_month.sale_hdb`, `end_month.sale_private`), row-level horizon-matched causal lags (`<= m_i - H`), horizon-aligned rolling-origin conformal calibration inside `(T - C, T]`, and the deterministic naive rolling-median empirical-IQR baseline evaluated on the identical pre-prediction data-eligibility mask
- [ ] 1.3 Add deterministic leakage sentinel tests verifying: (a) future-window `(T, T + H]` mutation yields bit-identical predictions and calibration offsets at origin `T`, (b) within-training `>= m_i` mutation yields bit-identical row-`i` lagged features, and (c) build `as_of` mutation leaves historical `<= T` lease features bit-identical
- [ ] 1.4 Compute and emit `price-band-backtest-report.json.gz` covering global, per-segment (`HDB Resale`, `Private Non-Landed`, `Private Landed`), liquidity-stratum (`thin`, `medium`, `liquid`), and 2020–2026 Singapore regime-shift stress slices with held-out `N`, coverage, both tail error rates, pinball loss vs baseline, `MAE`, `MdAPE`, interval width, and abstention counts

## 2. Calibration Gate and Fail-Closed Abstention Verifier

- [ ] 2.1 Implement calibration gate verifier enforcing `N_min >= 200` per segment and `>= 50` per regime slice, P10–P90 coverage `80.0% ± 4.0pp` globally and per segment, one-sided tail symmetry `10.0% ± 3.0pp` globally and per segment, worst-regime coverage `>= 65.0%` (no waivers), strict pinball-loss improvement over naive baseline on the shared pre-prediction eligibility mask, `<= 15.0%` max `excessive_uncertainty` abstention ceiling, and hard `0 < P10 <= P50 <= P90` positivity/monotonicity validation
- [ ] 2.2 Implement per-home/per-slice fail-closed abstention classifier (`segment_abstained`, `unverified_location`, `open_area_only`, `unknown_tenure_or_lease` with `lease_end == 0` Freehold-safe check, `insufficient_history`, `excessive_uncertainty`) and unit-test every abstention branch and edge case (`P50 <= 0`, `lease_end == 0`)
- [ ] 2.3 Integrate pre-activation checks into `src/main/home_products/publish.py` so failing segments abstain fail-closed and invalid, non-positive, non-monotonic, or uncalibrated bands can never activate a revision

## 3. Separate Lazy Static Product Export and Budget Enforcement

- [ ] 3.1 Export optional lazy products `home-price-bands.json.gz` (`<= 256 KiB` compressed) and `price-band-backtest-report.json.gz` (`<= 64 KiB` compressed) aligned 1:1 with `home_index.homes.id` and bound to immutable revision manifest metadata (`<= 1 KiB` total manifest overhead)
- [ ] 3.2 Verify via `web/tools/budgets.mjs` and product byte assertions that `home-index.json.gz` adds `0 bytes`, band/report payload transferred before first map interaction is `0 bytes`, `manifest.json` overhead is `<= 1 KiB`, and all `web/budgets.json` caps (`shell <= 100 KiB`, `startupHomes <= 400 KiB`, `firstMap <= 1280 KiB`) hold
- [ ] 3.3 Register `price_band_backtest_report` in the Data Catalog with field definitions, provenance, and calibration methodology summary

## 4. Lazy UI Disclosure and Observed-vs-Modelled Separation

- [ ] 4.1 Add dedicated lazy client module (e.g., `web/src/core/priceBands.ts`, NOT imported by eager `app.ts` or `load.ts`) for on-demand fetching and validation of optional `home_price_bands` with safe degradation when absent, failed, or version-mismatched
- [ ] 4.2 Render visually distinct `Modelled reference band (P10–P90)` range-first section in `HomePanel` (and optional distinct row in `Compare`) with inline per-source `train_as_of`, horizon, empirical walk-forward coverage, segment MdAPE, catalog report link, explicit non-valuation disclaimer, and HDB flat-type scope withholding when a matching flat-type band slice is unavailable
- [ ] 4.3 Render human-readable abstention messages for every abstention reason code without bare dashes or fallback guesses, ensuring zero map measures, filters, rankings, or residual/deal-score badges consume modelled bands
- [ ] 4.4 Add Vitest unit tests and Playwright journeys (desktop + phone + keyboard/screen-reader accessibility) verifying lazy module isolation (`0` startup band requests), Observed-vs-Modelled copy/visual/interaction separation, flat-type scope withholding, safe degradation, and zero contamination of observed CSV exports
