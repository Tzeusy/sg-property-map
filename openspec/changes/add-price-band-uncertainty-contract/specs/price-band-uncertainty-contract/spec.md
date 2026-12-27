## ADDED Requirements

### Requirement: Owner contract sign-off precedes implementation
No transaction price-band model, export product, or public UI surface SHALL be implemented, trained for publication, or activated until `proposal.md` carries an explicit owner sign-off line and every quantitative gate in this contract is satisfied.

ID: REQ-price-band-uncertainty-contract-001
Source: about/heart-and-soul/v1.md #V1 Explicitly Defers; REQ-price-forecasting-001; proposal.md #Owner Contract Sign-off Gate
Scope: v1-reserved

#### Scenario: Unsigned contract blocks implementation and publication
- **WHEN** `openspec/changes/add-price-band-uncertainty-contract/proposal.md` lacks an explicit owner `Sign-off:` record
- **THEN** no `home_price_bands` artifact is exported or referenced in the published site manifest
- **AND** public observed transaction evidence continues operating unaffected

#### Scenario: Signed contract enables gated offline build
- **WHEN** the owner records an explicit `Sign-off:` line in `proposal.md` and promotes applicable requirements to `v1-mandatory`
- **THEN** offline training, walk-forward verification, and lazy static product publication may proceed subject to every gate in this contract

### Requirement: Durable exported home-level inputs only
The offline DB-free price-band builder SHALL consume only verified `public_export` snapshots and canonical `Built.homes` (tracing to durable official PostgreSQL records) without opening a database connection, SHALL condition predictors strictly on home-level (or home×HDB-flat-type) aggregates observable at or before the causal cutoff rather than held-out transaction attributes, and MUST exclude live portal listings, asking prices, unsourced heuristics, non-dated static proximity layers, open-ended floor-area targets, unverified locations, and browser-local visitor state.

ID: REQ-price-band-uncertainty-contract-002
Source: about/heart-and-soul/vision.md rule 1; about/heart-and-soul/vision.md rule 2; design.md Decision 1; design.md Decision 2
Scope: v1-reserved

#### Scenario: Home-level aggregates condition without held-out transaction leakage
- **WHEN** features are constructed for a historical transaction or served home band at cutoff `T`
- **THEN** predictors use only exported canonical home/slice attributes and historical aggregates strictly observable `<= T` (never the held-out transaction's own realized `size_sqft` or `floor_level`)
- **AND** remaining lease is computed at each cutoff's point-in-time date while checking `lease_end is None` so Freehold (`lease_end == 0`) is preserved

#### Scenario: Prohibited feature sources and non-dated static proximity are rejected
- **WHEN** a candidate pipeline attempts to read portal listings, asking prices, unsourced school heuristics, BTO town ranges, visitor-local state, or non-dated build-time proximity snapshots
- **THEN** feature validation rejects the configuration and refuses to build a publishable band artifact

#### Scenario: Open-ended floor area rows are excluded from PSF targets
- **WHEN** exported transactions carry open-ended (`AREA_OPEN_BAND`, `AREA_OPEN_LOW`) or missing floor areas
- **THEN** those rows are excluded from PSF training, area-distribution aggregates, and backtest evaluation targets

### Requirement: Zero-leakage walk-forward backtest with horizon-aligned calibration
Every candidate price-band release SHALL pass an expanding-window walk-forward temporal backtest pinned to per-source cutoffs (`end_month.sale_hdb` and `end_month.sale_private`) across quarterly origins spanning at least 2020 through the latest complete quarter minus horizon `H`, enforcing row-level causal lags (`<= m_i - H`), horizon-aligned rolling-origin calibration residuals within `(T - C, T]`, and automated future-window and within-training leakage sentinels.

ID: REQ-price-band-uncertainty-contract-003
Source: about/heart-and-soul/vision.md rule 2; design.md Decision 2; design.md Decision 3
Scope: v1-reserved

#### Scenario: Horizon-aligned rolling-origin calibration matches forecast horizon
- **WHEN** the walk-forward backtest evaluates origin `T` for forecast horizon `H`
- **THEN** every training/calibration row closing in month `m_i <= T` uses only lagged covariates from `<= m_i - H`, calibration residuals inside `(T - C, T]` are computed out-of-sample at exact horizon `H`, and evaluation scores strictly held-out rows in `(T, T + H]`

#### Scenario: Dual leakage sentinels prove zero future and intra-fold leakage
- **WHEN** the leakage sentinel tests mutate rows strictly after origin `T` or mutate rows `>= m_i` inside `<= T`
- **THEN** predictions and calibration offsets at origin `T` and row-`i` lagged feature vectors remain bit-identical to the unmutated run

#### Scenario: Per-source cutoffs and 2020–2026 regime-shift stress slices are reported
- **WHEN** the walk-forward backtest completes across 2020–2026 historical origins
- **THEN** `train_as_of` is aligned independently to `end_month.sale_hdb` and `end_month.sale_private`
- **AND** the backtest report publishes separate `N`, coverage, tail error rates, `MAE`, `MdAPE`, and interval-width metrics for 2020 COVID shock, 2021–2022 surge/cooling, 2023–2024 higher-rate/ABSD, and 2025–latest regimes

### Requirement: Anti-gaming calibration coverage, tail symmetry, and baseline superiority gate
Published P10–P90 price bands SHALL satisfy minimum held-out evaluation volume (`N_min >= 200` per published segment overall and `>= 50` per regime slice), achieve empirical coverage within `80.0% ± 4.0pp` (`76.0%`–`84.0%`) globally and per published segment, keep one-sided tail error rates (`actual < P10` and `actual > P90`) within `10.0% ± 3.0pp` globally and per published segment, hold worst-regime coverage `>= 65.0%` with no soft waivers, enforce strict positivity and monotonicity (`0 < P10 <= P50 <= P90`), cap `excessive_uncertainty` abstention at `<= 15.0%` of pre-prediction data-eligible homes, and strictly beat the naive rolling-median empirical-IQR baseline on mean pinball loss over the exact same pre-prediction data-eligibility mask; any failing segment MUST be withheld fail-closed.

ID: REQ-price-band-uncertainty-contract-004
Source: about/heart-and-soul/vision.md rule 2; design.md Decision 4
Scope: v1-reserved

#### Scenario: Calibrated segment passes anti-gaming release gate
- **WHEN** a housing segment meets `N_min`, achieves walk-forward P10–P90 coverage in `[76.0%, 84.0%]`, per-segment and global tail rates in `[7.0%, 13.0%]`, worst-regime coverage `>= 65.0%`, `<= 15.0%` `excessive_uncertainty` abstention, `0 < P10 <= P50 <= P90`, and strictly lower mean pinball loss than the naive baseline on the shared pre-prediction data-eligibility mask
- **THEN** the segment is marked `PASS` in the backtest report and admitted for static publication

#### Scenario: Miscalibrated, skewed, low-N, or over-abstaining segment fails closed
- **WHEN** a housing segment violates `N_min`, coverage `[76.0%, 84.0%]`, per-segment tail symmetry `[7.0%, 13.0%]`, worst-regime coverage `>= 65.0%`, or exceeds `15.0%` `excessive_uncertainty` abstention
- **THEN** that entire segment is marked `abstained` with reason `segment_abstained` and zero bands are published for its homes

#### Scenario: Model failing to beat naive baseline on shared mask is rejected
- **WHEN** candidate mean pinball loss across `{0.10, 0.50, 0.90}` is greater than or equal to the naive rolling-median empirical-IQR baseline evaluated on the identical pre-prediction data-eligibility mask
- **THEN** the segment fails the release gate and is withheld rather than published

#### Scenario: Non-positive or non-monotonic quantiles block build activation
- **WHEN** pre-activation verification encounters any emitted non-null record with `P10 <= 0`, `P50 <= 0`, `P10 > P50`, or `P50 > P90`
- **THEN** verification raises a hard failure and refuses to activate the price-band product

### Requirement: Fail-closed per-home abstention
The export SHALL emit `null` quantiles paired with a machine-readable abstention reason code rather than a fallback estimate whenever a home or slice belongs to an abstained segment, has unverified location (`loc == 2`), has only open-ended or missing floor areas, has `lease_end is None` (preserving Freehold `lease_end == 0`), lacks sufficient sales history (`< 3` valid sales in `36` months or `< 10` comparable `area`+segment sales in `12` months), or has calibrated relative interval width `(P90 - P10) / P50 > 0.60`.

ID: REQ-price-band-uncertainty-contract-005
Source: about/heart-and-soul/vision.md rule 2; design.md Decision 4
Scope: v1-reserved

#### Scenario: Thin-history home abstains with explicit reason
- **WHEN** a home has fewer than three valid exact/closed-area sales in the preceding 36 months
- **THEN** its price-band entry stores `null` for `p10`, `p50`, and `p90` and sets `reason` to `insufficient_history`
- **AND** no town-wide or island-wide fallback band is substituted

#### Scenario: Unknown lease abstains without misclassifying Freehold
- **WHEN** a home has `lease_end is None` versus `lease_end == 0` (Freehold)
- **THEN** `lease_end is None` abstains with `unknown_tenure_or_lease` while Freehold (`0`) remains eligible for estimation

#### Scenario: Excessive relative interval width triggers abstention
- **WHEN** a home's calibrated interval satisfies `0 < P10 <= P50 <= P90` and `(P90 - P10) / P50 > 0.60`
- **THEN** its price-band entry abstains with reason `excessive_uncertainty`

### Requirement: Separate lazy offline static artifacts, manifest cap, and lazy client isolation
Price bands SHALL be generated offline with fixed deterministic seeds and published as separate, optional, lazy-loaded immutable artifacts (`home_price_bands <= 256 KiB` compressed and `price_band_backtest_report <= 64 KiB` compressed) aligned 1:1 with `home_index.homes.id`, adding `0 bytes` to `home-index.json.gz`, transferring `0 bytes` of band/report payload before first map interaction, adding `<= 1 KiB` total to `manifest.json`, isolating client parsing inside lazy UI chunks outside eager `app.ts`/`load.ts` so all `web/budgets.json` caps hold, and degrading safely when absent or version-mismatched.

ID: REQ-price-band-uncertainty-contract-006
Source: about/legends-and-lore/rfcs/0003-static-public-publication-contract.md #Publication model; design.md Decision 1; design.md Decision 5
Scope: v1-reserved

#### Scenario: Startup payloads and shell budget stay protected
- **WHEN** a revision includes `home_price_bands` and `price_band_backtest_report`
- **THEN** `home-index.json.gz` adds `0 bytes`, initial map load fetches `0 bytes` of band/report payloads, `manifest.json` overhead is `<= 1 KiB`, `home-price-bands.json.gz <= 256 KiB`, `price-band-backtest-report.json.gz <= 64 KiB`, and `web/tools/budgets.mjs` passes all caps (`shell <= 100 KiB`, `startupHomes <= 400 KiB`, `firstMap <= 1280 KiB`)

#### Scenario: Pre-activation verification validates integrity and calibration gates
- **WHEN** `publish.py` verifies a revision containing `home_price_bands`
- **THEN** it checks file SHA-256 hashes, 1:1 array lengths against `home_index`, `0 < P10 <= P50 <= P90`, relative width `<= 0.60`, valid abstention codes, byte caps, and `PASS` gate status in `price_band_backtest_report` before revision activation

#### Scenario: Missing or incompatible artifact degrades cleanly
- **WHEN** the web client encounters a missing, failed, or unsupported-version `home_price_bands` product
- **THEN** the lazy UI chunk omits only the modelled-band disclosure while keeping all observed prices, trends, transactions, and comparisons operational

### Requirement: Strict observed-vs-modelled visual, interaction, and flat-type scope separation
The public UI SHALL display calibrated price bands exclusively inside a visually distinct, range-first **`Modelled reference band (P10–P90)`** surface separated from observed transaction facts, MUST NOT power any map colour measure (default or optional), filter, ranking/sorting, single-point valuation/appraisal label, or observed-minus-modelled residual/deal-score badge, SHALL withhold mixed-block bands under active HDB flat-type filters when no matching per-flat-type band exists, and SHALL disclose per-source `train_as_of`, horizon, empirical walk-forward coverage, segment error metrics, abstention reasons, and a non-valuation disclaimer alongside every band.

ID: REQ-price-band-uncertainty-contract-007
Source: about/heart-and-soul/vision.md rule 2; about/heart-and-soul/vision.md rule 3; design.md Decision 6
Scope: v1-reserved

#### Scenario: Calibrated band renders distinctly from observed medians
- **WHEN** a visitor opens a home with an admitted `home_price_bands` entry
- **THEN** the UI shows the range-first `Modelled reference band (P10–P90)` in a visually separated section with per-source `train_as_of`, horizon, walk-forward empirical coverage, catalog backtest link, and non-valuation disclaimer
- **AND** it never labels the output as a valuation, appraisal, bank estimate, or deal score and never overwrites observed headline medians

#### Scenario: Active HDB flat-type filter withholds mismatched whole-block band
- **WHEN** a visitor selects an active HDB flat-type filter (such as `4-room`) on a mixed-type HDB block that lacks a matching per-flat-type band slice
- **THEN** `HomePanel` and `Compare` withhold the whole-block band and display an explicit flat-type scope notice instead of mixing evidence granularities

#### Scenario: Abstained home displays human-readable abstention reason
- **WHEN** a visitor opens a home whose price-band entry is abstained
- **THEN** the modelled-band section states plainly that the band is withheld and explains the mapped abstention reason instead of showing a bare dash or fallback estimate

#### Scenario: Map measures, filters, rankings, and observed exports remain uncontaminated
- **WHEN** a visitor uses map colour measures, filters, ranked lists, observed transaction tables, or catalog CSV exports
- **THEN** zero map measures, filters, rankings, residual badges, or observed CSV columns derive from `P10`, `P50`, or `P90`
