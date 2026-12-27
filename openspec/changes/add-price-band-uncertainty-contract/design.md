# Design: Price-Band Evidence and Uncertainty Contract (`B1`)

## Context

`about/heart-and-soul/v1.md` explicitly defers *"production forecasting, automated valuation, or price prediction without a separately adopted evidence and uncertainty contract."* `about/heart-and-soul/vision.md` Non-Negotiable Rule 2 adds that *"Observed transaction evidence, derived interpretation, and any separately approved forecast or valuation must be labeled distinctly rather than presented as interchangeable facts."*

This design defines the concrete, falsifiable statistical, architectural, and UI contract that any offline transaction price-band estimator MUST satisfy before it may be built, verified, or rendered in the public `web/` map (`rev-e723fdadb32b5369`, ~13,430 canonical homes, ~978,014 persisted HDB resale and URA private transactions).

### Architectural Alignment

- **RFC 0001 (System Runtime Topology):** Static-map-only architecture with no live HTTP API server or runtime model inference endpoints; all modelling runs offline during build.
- **RFC 0003 (Static-Public Publication Contract):** Price bands publish as optional, immutable, content-hashed revision artifacts validated by `src/main/home_products/publish.py` prior to revision activation.
- **DB-free `home_products` boundary (`about/lay-and-land/components.md` Boundary Notes, `about/lay-and-land/dependencies.md` Boundary Constraints):** `src/main/home_products/` never opens a database connection or imports database/HTTP server modules; it derives all products deterministically from the verified `public_export` directory (whose lineage traces to PostgreSQL under `vision.md` Rule 1).
- **Bundle & transfer constraints (`web/budgets.json`, `web/tools/budgets.mjs:21-24`):** `shell` (`<= 100 KiB`, currently `98.6 KiB`) eagerly imports `web/src/core/load.ts` via `web/src/core/app.ts:4`, `startupHomes` (`<= 400 KiB`) includes `home_index` + `manifest.json`, and `firstMap` (`<= 1280 KiB`) includes `shell` + `engine` + `startupHomes` + `transit`.

---

## Decisions

### Decision 1: Offline-Only DB-Free Builder Consuming Verified Export Snapshots and `Built.homes`

The offline price-band trainer, walk-forward backtester, and exporter SHALL live inside DB-free `src/main/home_products/` (or a sibling DB-free offline module) and consume strictly the verified `public_export` snapshot (`Source`, `src/main/home_products/source.py`) together with `Built.homes` produced by `products.build()` (after `split_blocks` and `split_projects` resolve canonical homes). No runtime model serving exists in `web/` or any server process. Every run pins fixed PRNG seeds, model-family version, feature-schema hash, and per-source cutoffs so re-running against the exact same verified snapshot yields bit-identical outputs.

**Rationale:** Consuming `Built.homes` guarantees exact 1:1 `home_index.homes.id` array alignment across split HDB blocks and split private projects (preventing orphan IDs or broken joins), preserves the repository's hard DB-free boundary for `src/main/home_products/`, and retains full PostgreSQL provenance through the verified `public_export` revision (`vision.md` Rule 1).

**Alternative Considered:** Querying PostgreSQL `transactions`/`properties` directly from a separate ML service or introducing a live inference server. Rejected because direct DB access duplicates canonical `split_blocks`/`split_projects` identity logic (causing ID drift against `home_index`), violates `components.md` / `dependencies.md`, and breaks the static-only public architecture (RFC 0001 / RFC 0003).

### Decision 2: Home-Level Conditioning on Observable Exported Aggregates Only (No Future-Transaction or Static-2026 Proximity Leakage)

Because the published product serves **per-home** (and where supported, **per-home×HDB-flat-type**) reference price bands rather than per-unit appraisals, all training, calibration, and test-time predictors MUST condition **strictly on home-level (or home×flat-type) aggregates observable at or before the prediction cutoff**, NEVER on the held-out test transaction's own realized `size_sqft` or `floor_level`.

**Admitted exported fields (`Source` / `Built.homes`):**

| Feature Group | Exact Exported Fields (`products.py` / `rules.Tx`) | Strict Conditioning & Eligibility Rules |
| --- | --- | --- |
| **Canonical identity & segment** | `Home.id`, `Home.cls` (`CLASS_HDB`, `CLASS_CONDO`, `CLASS_LANDED`, `CLASS_MIXED`), `Home.area` (HDB town or URA district), `Tx.unit_type` (normalized `hdb_flat_type` for HDB sales) | HDB and Private segments modelled or stratified cleanly without cross-segment leakage. |
| **Point-in-time tenure & lease** | `Home.lease_end` (`0` = Freehold, `9999` = 999y long lease, integer expiry year, or `None`) | Point-in-time `remaining_lease_at_cutoff = max(0, lease_end - cutoff_year)` for finite leases; Freehold (`lease_end == 0`) and `>= 9999` handled explicitly via `lease_end is None` checks (never falsiness!). |
| **Historical home-level physical distributions** | Historical medians and IQRs of `Tx.area` (sqft) and parsed `Tx.floor` across prior valid sales of that home/slice strictly before cutoff | **Train/backtest-vs-serve parity:** Held-out transaction `size_sqft` and `floor_level` are NEVER passed as model inputs. Rows with `AREA_OPEN_BAND` (`2`), `AREA_OPEN_LOW` (`3`), or null/zero `area` are excluded from PSF targets and area aggregates. Unexported DB columns (e.g., `hdb_flat_model`, `hdb_storey_range`) are NOT assumed unless separately added to `public_export`. |
| **Strictly causal historical price & liquidity lags** | Same-home, same-area (`Home.area`), and same-segment lagged rolling PSF medians, dispersions (IQR), and volumes (`3m`, `12m`, `36m` windows) | Computed strictly from prior closed sales before each row's causal cutoff (Decision 3). |

**Static-2026 spatial proximity exclusion rule:** Static basemap/transit extracts (`geodata/transit-overlay.json`, `geodata/amenities.json`) reflect build-date infrastructure (including post-2020 openings such as Thomson-East Coast Line Stages 2–4) and lack verified opening dates across all historical origins. Therefore, **non-dated static proximity covariates (`station_m`, `pri1`, `pri2`, amenity distances) MUST be excluded from Phase 1 model features** (relying on home/area/segment historical lags and tenure/size distributions instead), unless a future revision builds and verifies a date-effective historical infrastructure table recomputed strictly `<= T` for every origin AND passes an ablation audit proving zero reliance on post-`T` stations/amenities.

**Explicitly prohibited inputs:** Live portal listings or asking prices, unsourced heuristic tables (`config/school_quality.yaml`), town-level annual BTO benchmark ranges, unverified coordinates (`Home.loc == 2`), open-ended floor-area targets, and any browser-local visitor state.

**Rationale:** Conditioning on held-out transaction size/floor during backtesting while serving a home-level band creates an invalid train-vs-serve mismatch (artificially narrowing backtest intervals relative to real serving variance). Excluding non-dated 2026 transit/amenity snapshots prevents silent look-ahead leakage into 2020–2024 historical folds.

**Alternative Considered:** Including `Tx.area`/`Tx.floor` of each target transaction as covariates and querying static 2026 `station_m`/`pri1` across 2020–2026 folds. Rejected because a static per-home JSON artifact cannot condition on an arbitrary future unit's floor/size without live inference, and feeding 2026 TEL stations into 2020 folds invalidates zero-leakage claims.

### Decision 3: Strictly Causal Walk-Forward Backtest with Horizon-Aligned Rolling-Origin Calibration and Per-Source Cutoffs

Every candidate price-band release MUST pass an expanding-window walk-forward temporal backtest across quarterly historical origins spanning at least `2020-Q1` through the latest complete quarter `<= (train_as_of_source - H)` (default horizon `H = 3` months).

1. **Per-source `train_as_of` alignment:** Cutoffs are pinned **per source** — `end_month.sale_hdb` for HDB Resale and `end_month.sale_private` for Private Sales — rather than one global build date, so HDB vs URA publication-lag differences never silently truncate the tail evaluation window or distort forecast horizon `H`.
2. **Row-level causal lag alignment (no intra-fold leakage):**
   - For held-out test transactions in `(T, T + H]`, all lagged features freeze at origin `T`.
   - For every training and calibration row closing in month `m_i <= T`, its lagged home/area/segment features MUST be computed strictly from transactions closing at or before `m_i - H` (strictly `< m_i` and horizon-matched to `H`), NEVER from contemporaneous month `m_i` or later months inside `<= T`.
3. **Horizon-aligned rolling-origin conformal / quantile calibration:**
   - Calibration residuals inside `(T - C, T]` (e.g., rolling `C = 12` months of calibration sub-origins) MUST be genuine out-of-sample predictions at the **exact forecast horizon `H`** (sub-origin `T_k` fit on `<= T_k` predicting `(T_k, T_k + H]`), NOT in-sample residuals or mismatched `0–6m` errors used to calibrate a `6–9m` forecast.
   - Final production bands at `T = train_as_of_source` apply the exact same horizon-`H` rolling-origin calibration procedure evaluated in the backtest.
4. **Dual automated leakage sentinel tests:**
   - **Future-window sentinel:** Arbitrarily mutating or deleting rows in `(T, T + H]` MUST produce bit-identical predictions and calibration offsets at origin `T`.
   - **Within-training causal sentinel:** Arbitrarily mutating rows with `contract_date >= m_i` inside `<= T` MUST leave the constructed feature vector for row `i` bit-identical.
   - **Point-in-time lease sentinel:** Advancing build `as_of` without changing rows `<= T` MUST produce bit-identical historical lease covariates for all rows `<= T`.

**Rationale:** Naive train/test splits and single-cutoff feature construction leak contemporaneous monthly medians into training targets and misalign calibration residual horizons, causing overconfident bands that break on live data.

**Alternative Considered:** Random k-fold cross-validation or single-split `(T - C, T]` residual calibration without matching horizon `H`. Rejected because property markets are strongly autocorrelated and non-stationary across policy regimes.

### Decision 4: Anti-Gaming Calibration, Tail-Symmetry, Minimum-N, and Fail-Closed Abstention Gates

Every candidate model and the deterministic **Naive Baseline** (same-home/slice rolling `12m`/`36m` observed median PSF as `P50`, paired with segment+area historical empirical 10th/90th residual quantiles computed strictly `<= T`) MUST be evaluated on the **exact same pre-prediction data-eligibility mask** (homes passing all deterministic data-eligibility checks *before* any model-dependent `excessive_uncertainty` abstention is applied).

**Mandatory quantitative release gates:**

| Metric | Gate Requirement | Failure Behavior |
| --- | --- | --- |
| **Minimum held-out evaluation volume (`N_min`)** | `>= 200` held-out transactions per published segment overall AND `>= 50` per 2020–2026 regime-shift stress slice | Failing segment withheld fail-closed (`segment_abstained`) |
| **Empirical P10–P90 coverage (global & per published segment)** | `80.0% ± 4.0pp` (`[76.0%, 84.0%]`) | Global failure blocks artifact; segment failure withholds segment fail-closed |
| **One-sided tail symmetry (global & per published segment)** | `P(y < P10)` in `[7.0%, 13.0%]` AND `P(y > P90)` in `[7.0%, 13.0%]` | Global failure blocks artifact; segment failure withholds segment fail-closed |
| **Worst-regime coverage floor (2020–2026 stress slices)** | `>= 65.0%` across every defined regime slice (`2020-Q2..Q4` COVID, `2021–2022` surge/cooling, `2023–2024` higher-rate/ABSD, `2025–latest`) | Failing segment withheld fail-closed (no soft waiver) |
| **Mean Pinball Loss across `{0.10, 0.50, 0.90}`** | Strictly `<` Naive Baseline within each published segment over the identical pre-prediction data-eligibility mask | Failing segment withheld fail-closed |
| **Max `excessive_uncertainty` abstention rate** | `<= 15.0%` of pre-prediction data-eligible homes within each published segment | Failing segment withheld fail-closed (prevents gaming metrics by dropping hard homes) |
| **Strict positivity & quantile monotonicity** | `0 < P10 <= P50 <= P90` for `100%` of emitted non-null records | Hard pre-activation build error (blocks price-band activation) |

**Per-home / per-slice fail-closed abstention codes (in evaluation order):**
1. `segment_abstained` — housing segment failed any calibration, tail, `N_min`, regime-floor, pinball-loss, or abstention-ceiling gate.
2. `unverified_location` — `Home.loc == 2` (`LOCATION_FAILED`).
3. `open_area_only` — all recent sales carry open-ended (`AREA_OPEN_BAND`, `AREA_OPEN_LOW`) or missing floor area so PSF cannot be defined.
4. `unknown_tenure_or_lease` — `Home.lease_end is None` (explicit `None` check; `lease_end == 0` is Freehold and MUST NOT be treated as unknown).
5. `insufficient_history` — fewer than `3` valid exact/closed-area sales for that home/slice in the preceding `36` months (`rules.MIN_SAMPLE = 3`, `rules.LONG_WINDOW = 36`), OR fewer than `10` valid comparable sales in the same `Home.area` + segment in the preceding `12` months.
6. `excessive_uncertainty` — calibrated relative interval width `(P90 - P10) / P50 > 0.60` (evaluated only after `0 < P10 <= P50 <= P90` is verified).

**Diagnostic stratifications published in `price-band-backtest-report.json.gz`:** `MAE` (SGD/psf), `MdAPE` (%), `Winkler / Interval Score`, empirical coverage, lower/upper tail error rates, median relative width `(P90 - P10) / P50`, `N`, and abstention counts by reason, stratified by: (a) housing segment (`HDB Resale`, `Private Non-Landed`, `Private Landed`), (b) liquidity stratum (`thin: 3–5`, `medium: 6–19`, `liquid: 20+` sales in prior 24m), and (c) the four 2020–2026 Singapore regime-shift stress windows.

**Rationale:** Evaluating both candidate and baseline on the identical pre-prediction data-eligibility mask, capping model-dependent `excessive_uncertainty` abstention at `<= 15%`, requiring per-segment tail symmetry and `N_min`, and enforcing `0 < P10 <= P50 <= P90` eliminate every known statistical loophole for cherry-picking easy homes or shipping skewed/degenerate bands.

**Alternative Considered:** Evaluating candidate models only on non-abstained homes after `excessive_uncertainty` filtering, or applying tail symmetry globally only. Rejected because a weak model could achieve artificially low pinball loss by abstaining on 40% of hard homes, or hide opposing HDB vs Private skew inside a cancelled-out global tail rate.

### Decision 5: Separate Lazy Static Artifacts, Manifest Cap, and Lazy Client Module Isolation

Price bands publish as two separate, optional, lazy-loaded immutable products bound to the revision manifest:
- `home-price-bands.json.gz` (manifest key `home_price_bands`): **`<= 256 KiB`** compressed (columnar integer PSF arrays `p10`, `p50`, `p90`, compact indexed `reason` codes, aligned 1:1 with `home_index.homes.id`, plus optional per-HDB-flat-type slice table if within budget).
- `price-band-backtest-report.json.gz` (manifest key `price_band_backtest_report`): **`<= 64 KiB`** compressed (model metadata, per-source `train_as_of`, `horizon_months`, feature-schema hash, per-segment/stratum/regime calibration tables, naive-baseline comparison, and abstention counts by reason).

**Exact transfer & bundle budget contract (aligned with `web/tools/budgets.mjs:21-24` and `web/budgets.json`):**
- **`0 bytes` added to `home-index.json.gz`:** `home_index` MUST carry zero modelled fields.
- **`0 bytes` of band or backtest-report payload fetched before first map interaction:** Neither artifact is requested during island startup; both load lazily only when a visitor opens `HomePanel`, `Compare`, or the `Data Catalog` report entry.
- **Manifest metadata cap:** Adding manifest entries (`version`, `path`, `bytes`, `sha256`, `model_version`, `train_as_of` per source, `horizon_months`, summary `backtest_coverage_p10_p90`) MUST add **`<= 1 KiB`** total to `manifest.json`.
- **Lazy client code isolation (`shell` protection):** Because `web/src/core/app.ts:4` eagerly imports `web/src/core/load.ts` into the `shell` chunk (currently `98.6 / 100 KiB`), band fetching, schema validation, and formatting MUST reside in a **dedicated lazy module** (e.g., `web/src/core/priceBands.ts`) imported ONLY by lazy-loaded `HomePanel`/`Compare`/`Catalog` UI chunks — NEVER imported by eager `app.ts` or `load.ts`. All five `web/budgets.json` caps (`shell <= 100 KiB`, `engine <= 450 KiB`, `startupHomes <= 400 KiB`, `firstMap <= 1280 KiB`, `homeTransactions <= 64 KiB`) MUST remain green.
- **Pre-activation verification & safe degradation:** `publish.py` verifies SHA-256 hashes, array lengths against `home_index`, `0 < P10 <= P50 <= P90`, relative width `<= 0.60`, valid abstention codes, byte caps, and `PASS` gate status before activation. If `home_price_bands` is absent, fails to fetch, or has an unsupported `version`, `web/` omits only the modelled-band disclosure while keeping all observed features intact.

**Rationale:** Acknowledging that `manifest.json` is counted in `startupHomes` and `load.ts` is bundled into `shell` prevents an unimplementable `0 bytes` spec claim and protects the tight `1.4 KiB` remaining `shell` headroom.

**Alternative Considered:** Adding `p10`/`p50`/`p90` columns to `home-index.json.gz` or adding band validation inside eager `web/src/core/load.ts`. Rejected because it would inflate startup transfer for visitors who never inspect modelled bands and blow the `100 KiB` `shell` budget.

### Decision 6: Strict Observed-vs-Modelled Visual, Copy, Interaction, and Flat-Type Scope Separation

To uphold `vision.md` Rule 2 and Rule 3 unambiguously across every public surface:
1. **No modelled map measures, filters, rankings, or residual/deal scores:** Modelled `P10`/`P50`/`P90` values and `observed - P50` residuals MUST NEVER power **any** map colour measure (default OR optional), map/list filter, ranking/sorting criterion, or "deal score" / "undervalued" / "overpriced" badge. Observed transaction medians, trends, transaction tables, and CSV exports MUST remain 100% free of modelled values.
2. **Distinct labelled disclosure surface:** Rendered exclusively on demand inside a visually separated secondary card in `HomePanel` (and optional distinctly styled row in `Compare`) titled **`Modelled reference band (P10–P90)`** with a visible `Modelled` badge. Prohibited vocabulary: *"Valuation"*, *"Appraisal"*, *"Fair Value"*, *"Bank Estimate"*, *"Market Worth"*, *"Deal Score"*, *"Undervalued"*, or *"Predicted Price"*.
3. **Range-first presentation:** Leads with the interval (e.g., **`$1,420 – $1,710 psf (80% modelled band)`**). `P50` may appear only as a secondary center reference inside the interval, never alone without `P10` and `P90`.
4. **HDB flat-type scope alignment:** When an active HDB flat-type filter (e.g., `4-room`) is selected on a mixed-type HDB block and a matching per-flat-type band slice is unavailable, `HomePanel` and `Compare` MUST withhold the whole-block band and display an explicit scope notice (*"Modelled reference band not available for 4-room flats separately in this block"*) rather than displaying mismatched whole-block bands under a `4-room` heading.
5. **Inline provenance, abstention copy, and non-valuation disclaimer:** Every band renders per-source `train_as_of`, `horizon_months`, empirical walk-forward coverage, segment MdAPE, Data Catalog backtest report link, and explicit non-valuation caveat (*"Statistical reference range from past official transactions — not an appraisal, bank valuation, or guarantee of future price. Unobserved unit renovation, facing, and seller terms can fall outside this band."*). Abstained homes display the mapped human-readable abstention reason rather than a bare dash.

**Rationale:** Preventing secondary map layers, residual deal-scores, and mixed-block flat-type leaks ensures Rule 2's Observed-vs-Modelled boundary holds under real user interaction, not merely on initial load.

**Alternative Considered:** Exposing a secondary "Undervalued vs P50" map layer or falling back to a mixed-block band under an HDB flat-type filter. Rejected because residual deal-scoring implies authoritative valuation (violating Rule 2/Rule 3) and mixed-block fallback reproduces the exact flat-type honesty defect fixed in Wave 1.

---

## Risks / Trade-offs

- **Irreducible unobserved variance (unit condition & facing):** Official HDB and URA records exclude interior renovation condition, unblock views, and seller distress/COV dynamics. Honesty requires wide calibrated bands where dispersion is high and explicit abstention when `(P90 - P10) / P50 > 0.60`.
- **Cooling-measure regime shocks:** Abrupt Singapore cooling measures (Dec 2021, Sep 2022, Apr 2023 ABSD hikes) shift market clearing prices suddenly. The mandatory `>= 65.0%` worst-regime coverage floor forces any candidate model to handle regime shifts honestly or abstain fail-closed.
- **Maintenance cost vs personal-homelab tier:** Offline quantile modelling and walk-forward backtest audits carry higher ongoing maintenance complexity than descriptive observed medians. Requiring strict pinball-loss superiority over the naive rolling-median + IQR baseline on the identical data-eligibility mask guarantees the build rejects models that fail to earn their complexity.
- **Sales-only Phase 1 boundary:** Rental bands remain out of scope because URA rental floor areas are banded (including open-ended bands) and HDB rentals omit floor area entirely.

---

## Open Questions

1. **Zero-ML empirical dispersion benchmark before Step 0 sign-off:** Before committing engineering effort to an offline quantile model, should the owner first evaluate a purely descriptive **observed recent P10–P90 / IQR transaction dispersion** summary (computed directly from already-published `home_transactions` with zero ML, zero backtest maintenance, and zero doctrinal complexity) as a simpler alternative?
2. **`Private Landed` Phase 1 inclusion:** Given heterogeneous land plots, rebuild states, and thinner per-street sample density in Singapore landed housing, should `Private Landed` be excluded up front in Phase 1 (scoping Phase 1 to `HDB Resale` and `Private Non-Landed` only) rather than relying on the `N_min` / calibration gate to abstain it?
3. **Per-HDB-flat-type band budget fit:** Including both whole-block bands and per-flat-type HDB slices may approach the `256 KiB` compressed budget on 13,430+ homes; should Phase 1 prioritize per-flat-type bands for mixed HDB blocks (withholding whole-block mixed bands) to keep payload compact and eliminate mixed-type ambiguity?
