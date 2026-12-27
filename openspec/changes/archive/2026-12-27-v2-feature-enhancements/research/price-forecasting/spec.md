# Price Trend and Forecasting Research Spec

> **Non-normative historical research.** This document cannot authorize a
> forecast or valuation feature. Any prediction must have a separately adopted
> evidence, backtesting, uncertainty, provenance, and user-language contract;
> listing-history recommendations are superseded. See the
> [package proposal](../../proposal.md).

**Issue**: property-agent-nebd
**Status**: Research / Ideation
**Last Updated**: 2026-02-07

## 1. Executive Summary

This document investigates approaches for Singapore property price trend analysis and
forecasting, evaluating data sources, models, accuracy expectations, and integration
paths for the Property Agent system. The goal is to determine what is feasible for V2:
predicting short-term price movements per development, computing rental yield trends,
and accounting for lease decay on 99-year leasehold properties.

**Key findings:**

- URA provides free quarterly transaction data via data.gov.sg APIs and the paid REALIS
  system; the free tier is sufficient for project-level trend analysis.
- Hedonic pricing models (OLS regression) achieve R-squared of 0.85-0.91 on Singapore
  private residential data with ~6 core attributes.
- Time-series forecasting (SARIMA, Prophet) is viable for quarterly index-level trends
  but requires 50+ quarterly observations; per-development granularity is limited by
  transaction volume.
- Lease decay (Bala's Curve) is a deterministic adjustment, not a prediction problem,
  and can be implemented immediately as a pure function.
- Rental yield trend analysis is achievable today using our existing `listing_history`
  and `transactions` tables with minimal new code.
- XGBoost/LightGBM regression models outperform classical time-series methods for
  cross-sectional price prediction (MAPE 5-12%).

---

## 2. Data Sources

### 2.1 URA Transaction Data (Free Tier)

**Endpoint**: `https://eservice.ura.gov.sg/uraDataService/invokeUraDS/v1?service=PMI_Resi_Transaction&batch={1..4}`

- Returns past 5 years of private residential property transactions in JSON.
- Updated every Tuesday and Friday.
- Requires an AccessKey (free registration) and a daily Token.
- Fields: project name, street, area (sqm), type of area, price, number of units,
  contract date, property type, tenure, type of sale, floor level, district.

**data.gov.sg Datasets** (CSV + API):

| Dataset | ID | Granularity |
|---|---|---|
| Transactions - Whole of SG | `d_7c69c943d5f0d89d6a9a773d2b51f337` | Quarterly |
| Transactions - Core Central Region | `d_c287c8be114bfa7d055b27ab2c87de83` | Quarterly |
| Transactions - Rest of Central | `d_5785799d63a9da091f4e0b456291eeb8` | Quarterly |
| Transactions - Outside Central | `d_1a7823f3d31e7db4b426833833762bab` | Quarterly |
| Price Index by Type | Collection 1676 | Quarterly, 1975-present |

**Our existing model**: The `Transaction` table in `src/main/models/transaction.py`
already stores project, address, size_sqft, property_type, price_sgd, rent_sgd, psf,
contract_date, tenure, floor_level, district, and source. This is well-aligned with
URA data fields. No schema changes needed for ingesting URA transaction data.

### 2.2 URA REALIS (Paid Subscription)

- ~SGD 250/year for individual researchers.
- Full historical transaction records (not just 5 years), rental data, supply pipeline.
- Over 500 time series covering price indices, rental indices, stock, vacancy, and
  pipeline data.
- **Recommendation**: Not needed for V2 MVP. The free 5-year API data combined with
  our own collected listing history provides sufficient depth for initial trend models.

### 2.3 Our Own Data (listing_history + transactions)

The Property Agent already collects rental and sale listing snapshots per run:

- `listing_history` tracks rent_sgd, price_sgd, size_sqft per listing per run.
- `listings` stores first_seen_at, last_seen_at, psf, is_complete.
- `transactions` stores URA transaction data with contract_date and psf.

For the five shortlisted developments (One Shenton, V on Shenton, One Bernam, Marina
One, Marina View), we accumulate listing observations over time. After 3-6 months of
daily scraping, we will have enough per-development listing price history to compute
meaningful rolling statistics. Transaction data from URA supplements this with
historical sale prices going back 5 years.

### 2.4 SRX Property Price Index

SRX publishes its own property price index at `srx.com.sg/price-index`. This is
computed independently from URA and can serve as a cross-validation signal. SRX data
is available through web scraping (no public API).

### 2.5 HDB Resale Data

For future expansion to HDB resale analysis, data.gov.sg provides complete HDB resale
transaction records from 1990 to present. This is free, CSV-downloadable, and has over
900,000 records -- excellent for ML model training.

---

## 3. URA Property Price Index Methodology

### 3.1 How URA Computes the Index

Since Q1 2015, URA uses a **stratified hedonic regression methodology**:

1. **Hedonic regression** controls for variations in property attributes (age, unit
   size, floor level, tenure, district).
2. **Stratification** by property type (landed / non-landed) and region (CCR, RCR, OCR).
3. **Price movements aggregated** using 5-quarter rolling fixed weights, revised every
   3 years.
4. **Base period**: Q1 2009 = 100.
5. **Data sources**: Caveats lodged at Singapore Land Authority (SLA), supplemented
   with Stamp Duty data from IRAS and developer-reported new sale data.

### 3.2 Hedonic Model Variables

URA's hedonic model and academic studies on Singapore private residential property use
these key regression variables:

| Variable | Type | Coefficient Direction | Significance |
|---|---|---|---|
| Size (sqft) | Continuous | Positive (larger = higher total price, lower PSF) | 99% |
| Age (years since TOP) | Continuous | Negative (~-SGD 11/PSF per year) | 99% |
| Floor level | Ordinal/Continuous | Positive (higher = premium) | 95% |
| Tenure (freehold/99yr) | Categorical | Freehold premium ~20-25% | 99% |
| District | Categorical | Varies by district | 99% |
| Construction status | Binary (new/resale) | New launch premium ~SGD 75/PSF | 99% |
| Bedrooms | Ordinal | Varies (smaller units have higher PSF) | 90% |
| Latitude/Longitude | Continuous | Spatial fixed effects | Varies |

An empirical evaluation using 8,870 Singapore private residential transactions tested
40 model specifications and found that OLS hedonic regression with 6 core attributes
achieves **R-squared of 0.85-0.91** depending on specification, with RMSE in the range
of SGD 80-150/PSF.

### 3.3 Applicability to Our System

Our `Transaction` model already captures most hedonic variables (size, property_type,
floor_level, district, tenure). Missing attributes that would improve model accuracy:

- **Age / TOP year**: Not currently stored. Derivable from project metadata or URA data.
- **Freehold vs. 99-year**: Partially captured in `tenure` field.
- **Latitude/Longitude**: Available on `Listing` but not `Transaction`. Can be joined
  via project name + geocode cache.

**Recommendation**: Add a `top_year` (Temporary Occupation Permit year) column to
`Transaction` or maintain a project-level metadata table. This single addition
significantly improves hedonic model accuracy.

---

## 4. Time-Series Forecasting Approaches

### 4.1 ARIMA / SARIMA

**What it is**: AutoRegressive Integrated Moving Average. SARIMA adds seasonal
components. Models the autocorrelation structure of a univariate time series.

**Application to SG property**:

- URA publishes a quarterly property price index from 1975 to present (~200 quarterly
  observations). This is sufficient for SARIMA modeling.
- Per-development transaction data from URA API covers 5 years (~20 quarterly
  observations) -- **not enough** for reliable ARIMA (minimum ~50 recommended).
- Our own listing_history will take 1-2 years to accumulate enough observations per
  development.

**Accuracy expectations**:

- On the aggregate URA price index: MAPE of 2-5% for 1-4 quarter ahead forecasts.
- On per-development prices: Unreliable with <50 observations. Better suited for
  district-level or region-level aggregation.

**Data volume requirements**:

| Granularity | Observations Available | Sufficient for ARIMA? |
|---|---|---|
| National index (quarterly) | ~200 (1975-present) | Yes |
| Regional index (CCR/RCR/OCR) | ~40 (2015-present) | Borderline |
| Per-district | Varies (20-100/quarter) | Cross-sectional only |
| Per-development | 5-30 transactions/year | No (use regression instead) |

**Python libraries**: `statsmodels.tsa.statespace.SARIMAX`, `pmdarima.auto_arima`

### 4.2 Facebook Prophet

**What it is**: Additive regression model decomposing time series into trend +
seasonality + holidays. Designed for business forecasting with daily/weekly/yearly
patterns.

**Application to SG property**:

- Prophet excels with daily or weekly data with strong seasonal patterns. Quarterly
  property data has weak seasonality (slight Q4 buying surge) and low frequency.
- Prophet's automatic methodology has known limitations with low-frequency data
  (fewer than ~100 observations).
- Better suited for: daily listing count forecasting, weekly rental inquiry volume,
  or daily PSF tracking from our own scraping pipeline.

**Accuracy expectations**:

- On quarterly property indices: Comparable to or slightly worse than SARIMA (MAPE
  3-7%). SARIMA typically outperforms Prophet on low-frequency economic data.
- On daily listing price tracking (from our pipeline): Potentially useful after 6+
  months of daily collection.

**Python libraries**: `prophet` (formerly `fbprophet`)

### 4.3 Gradient Boosted Trees (XGBoost / LightGBM)

**What it is**: Ensemble tree models for cross-sectional regression. Not strictly
time-series, but can incorporate temporal features (quarter, year, months_since_TOP,
remaining_lease) as input features.

**Application to SG property**:

This is the **most practical approach** for per-development price prediction:

1. Train on historical URA transactions (100,000+ records over 5 years).
2. Features: size, floor, tenure, district, age, remaining_lease, quarter, year,
   bedrooms, property_type.
3. Target: PSF (price per square foot).
4. Predict expected PSF for a new listing, compare to asking price to score deals.

**Accuracy expectations**:

| Model | R-squared | MAPE | Notes |
|---|---|---|---|
| Linear (hedonic) | 0.85-0.91 | 8-15% | Baseline, interpretable |
| Random Forest | 0.88-0.93 | 6-12% | Good, low overfitting risk |
| XGBoost | 0.90-0.95 | 5-10% | Best overall, needs tuning |
| LightGBM | 0.90-0.94 | 5-11% | Fast, comparable to XGBoost |
| CatBoost | 0.89-0.93 | 6-12% | Good with categoricals |
| MLP Neural Net | 0.82-0.90 | 8-15% | Generally worse for tabular |

**Data volume requirements**: Minimum ~1,000 transactions for a district-level model;
5,000+ for an island-wide model. The URA 5-year API provides ~100,000 transactions,
which is more than sufficient.

**Python libraries**: `xgboost`, `lightgbm`, `scikit-learn`

### 4.4 Historical Approach Considered for V2 (Superseded)

A **hybrid strategy** combining multiple methods at different granularities:

| Level | Method | Data Source | Forecast Horizon |
|---|---|---|---|
| National / Regional | SARIMA on URA index | data.gov.sg index series | 1-4 quarters |
| District | XGBoost regression | URA transactions | Point-in-time PSF estimate |
| Per-development | XGBoost + rolling median | URA txns + our listings | Current fair value |
| Individual listing | Hedonic residual scoring | Model prediction vs ask | Deal score |

The "deal score" (already partially implemented in our Analyst Agent) would be enhanced
from a simple rolling-median comparison to a model-based expected-PSF comparison.

---

## 5. Lease Decay Curves for 99-Year Properties

### 5.1 Bala's Curve / Bala's Table

Bala's Table (published by Singapore Land Authority since 1947, made public in 2000)
defines leasehold property value as a percentage of freehold value based on remaining
lease tenure.

**Key values from Bala's Table**:

| Remaining Lease (years) | % of Freehold Value | Annual Depreciation Rate |
|---|---|---|
| 99 (fresh) | 96% | ~0.04%/yr |
| 90 | 93% | ~0.3%/yr |
| 80 | 88% | ~0.5%/yr |
| 70 | 83% | ~0.7%/yr |
| 60 | 80% | ~1.0%/yr |
| 50 | 72% | ~1.5%/yr |
| 40 | 62% | ~2.0%/yr |
| 30 | 51% | ~3.0%/yr |
| 20 | 37% | ~4.5%/yr |
| 10 | 18% | ~7.0%/yr |

**Underlying formula**: Bala's Table approximates a discount rate of ~3.5%, with the
leasehold-to-freehold ratio expressed as:

```
LH_ratio = 1 - (1 / (1 + r)^n)
```

where `r` is the discount rate (~0.035) and `n` is the remaining lease in years.

### 5.2 Three Phases of Leasehold Property Value

Academic research and market analysis identify three phases for 99-year leasehold
Singapore condos:

1. **Growth phase (years 0-30 of ownership, ~99-69 years remaining)**: Price
   appreciation typically outpaces lease decay. Market-driven. New-launch premium.
2. **Stagnation phase (years 30-55, ~69-44 years remaining)**: Lease decay begins
   to offset market appreciation. Price flattens. Resale becomes harder.
3. **Decline phase (years 55+, <44 years remaining)**: Banks restrict loan quantum
   (LTV drops). CPF usage restricted below 30 years remaining. Rapid depreciation
   dominates.

### 5.3 Hedonic Evidence

A hedonic model study on Singapore 99-year leasehold properties found that a **1%
increase in remaining lease increases transaction prices by 1.46%** (log-log
specification), confirming the non-linear Bala's Curve shape empirically.

### 5.4 Historical Implementation Sketch (Not Approved)

The original research proposed the following deterministic function. It is evidence,
not implementation authorization or a claim that the model is an accepted valuation
contract:

```python
def bala_leasehold_ratio(remaining_years: int, discount_rate: float = 0.035) -> float:
    """Bala's curve approximation: leasehold value as fraction of freehold."""
    if remaining_years <= 0:
        return 0.0
    if remaining_years >= 999:  # freehold
        return 1.0
    return 1.0 - (1.0 / (1.0 + discount_rate) ** remaining_years)

def lease_adjusted_psf(
    psf: float,
    remaining_lease_years: int,
    benchmark_remaining_years: int = 99,
) -> float:
    """Normalize PSF to a common lease basis for fair comparison."""
    current_ratio = bala_leasehold_ratio(remaining_lease_years)
    benchmark_ratio = bala_leasehold_ratio(benchmark_remaining_years)
    if current_ratio <= 0:
        return 0.0
    return psf * (benchmark_ratio / current_ratio)
```

**Data requirement**: We need `tenure` and `top_year` (or `lease_start_year`) per
listing/transaction to compute remaining lease. For our five shortlisted CBD condos:

| Development | Tenure | TOP Year | Remaining Lease (2026) |
|---|---|---|---|
| One Shenton | 99-year from 2007 | 2011 | 80 years |
| V on Shenton | 99-year from 2007 | 2012 | 80 years |
| One Bernam | 99-year from 2019 | 2025 | 92 years |
| Marina One | 99-year from 2011 | 2018 | 84 years |
| Marina View (Residences) | 99-year from 2021 | ~2028 | 94 years |

For our five developments, all are relatively young (80-94 years remaining), so lease
decay is minimal (~4-12% off freehold equivalent). But the function is essential for
fair cross-development comparison and for future expansion to older properties.

---

## 6. Rental Yield Trend Analysis

### 6.1 Current Market Context

Singapore private residential rental yields as of 2025:

- National average: ~3.3-3.4% gross.
- Core Central Region (CCR / CBD): ~2.5-3.0% (lower yields due to higher prices).
- Outside Central Region (OCR): ~3.5-4.0% (higher yields, lower entry cost).

Rental yields have been on a slow downward trend since 2020 (~3.4% to ~3.3%), driven
by capital appreciation outpacing rental growth.

### 6.2 Calculation

```
Gross Rental Yield = (Annual Rent / Purchase Price) * 100
                   = (Monthly Rent * 12 / Purchase Price) * 100
```

For PSF-based calculation:
```
Rental Yield = (Rental PSF * 12 / Sale PSF) * 100
```

### 6.3 What We Can Compute Today

Using our existing data:

1. **Per-listing rental PSF trend**: Track `listing_history.rent_sgd / listing.size_sqft`
   over time for each listing.
2. **Per-development median rental PSF**: Already implemented in
   `psf.get_project_median_psf()` with a configurable rolling window.
3. **Cross-portal rental comparison**: Compare asking rents across PropertyGuru, 99.co,
   SRX for the same development.

### 6.4 What Requires URA Transaction Data

To compute true rental yields, we need both rental AND sale transaction data:

1. **Sale PSF from URA transactions** (already stored in `Transaction.psf`).
2. **Rental transactions from URA** (available via REALIS or URA API rental endpoint).
3. **Derived rental yield** = median rental PSF from listings / median sale PSF from
   transactions * 12 * 100.

### 6.5 Trend Analysis Approach

For rental yield trend reporting:

1. Compute monthly or quarterly rental yield per development using rolling medians.
2. Compare against CCR / national benchmarks.
3. Flag developments where yield is compressing (price rising faster than rent) or
   expanding (rent rising faster than price).
4. Surface in the PWA as a time-series chart per development.

**Implementation complexity**: Low. This is primarily a service function + API endpoint
+ frontend chart. The data infrastructure already exists.

---

## 7. Open-Source SG Property Analytics Projects

### 7.1 Stacked Homes / Stacked Pro

**URL**: https://stackedhomes.com / https://pricing.stackedhomes.com

**Methodology**: Stacked Homes performs transaction-level analysis of Singapore
properties. Their Stacked Pro subscription product provides:

- District and project-level data breakdowns.
- Entry timing analysis: how purchase timing affects long-term returns.
- Entry price analysis: how initial price relative to peers impacts gains.
- Unit-type post-TOP performance comparison.
- New launch vs. resale pricing comparison by bedroom type and location.

**What we can learn**: Their focus on entry timing and relative pricing is directly
applicable to our "deal scoring" feature. We should compute how a listing's asking
price compares to historical transaction prices for the same unit type in the same
development.

### 7.2 StackProperty.sg

**URL**: https://stackproperty.sg

**Methodology**: Free property price research tool that curates URA and HDB transaction
data into visualizations and datatables. Focuses on resale and rental transaction
trends per project. Data sourced directly from URA and HDB portals.

**What we can learn**: Their data curation approach (pulling from official sources,
organizing by project) mirrors our pipeline architecture. Good reference for
presentation formats.

### 7.3 GitHub Projects

| Project | Description | Relevance |
|---|---|---|
| [SG-Property-Price-Prediction](https://github.com/RoydonTay/SG-Property-Price-Prediction) | End-to-end DS project using URA API: EDA, processing, modeling | High -- demonstrates full pipeline |
| [URA_API_GETrequest](https://github.com/jamieqianhui/URA_API_GETrequest) | Retrieve URA median rental data via API | Medium -- API integration reference |
| [Real-Estate-Price-Analysis-Singapore](https://github.com/Theob0t/Real-Estate-Price-Analysis-Singapore) | Data mining and ML for SG house price drivers | Medium -- feature engineering ideas |
| [access-data-gov-sg](https://github.com/grandey/access-data-gov-sg) | Python tool for data.gov.sg exploration | Low -- utility reference |
| [time-series-model-for-forecasting](https://github.com/fcamuz/time-series-model-for-forecasting) | ARIMA + Prophet for real estate price forecasting | Medium -- methodology reference |

### 7.4 Academic References

- **"Lease Decay and the Prices of Private Residential Properties in Singapore"**
  (International Real Estate Review, 2022, Vol 25 No 3) -- empirical hedonic analysis
  of lease decay effects.
- **"An Empirical Evaluation of OLS Hedonic Pricing Regression on Singapore Private
  Housing Market"** -- 8,870-transaction study with 40 model specifications.
- **"Singapore's Leasehold Relativity Table"** (IRER, 2025, Vol 28 No 3) -- updated
  analysis of Bala's Table against empirical transaction data.

---

## 8. Accuracy Expectations Summary

| Task | Method | Expected Accuracy | Data Requirement |
|---|---|---|---|
| National price trend (1-4Q ahead) | SARIMA | MAPE 2-5% | URA quarterly index (200+ obs) |
| District-level fair PSF | XGBoost regression | MAPE 5-10% | 5,000+ URA transactions |
| Per-development fair PSF | Hedonic regression + rolling median | MAPE 8-15% | 100+ transactions per development |
| Lease-adjusted comparison | Bala's Curve formula | Deterministic (exact) | Tenure + TOP year |
| Rental yield | Median rental PSF / median sale PSF | Within 0.3% of actual | 20+ rental listings + 20+ sale transactions |
| Deal score | Model residual (ask vs expected) | Relative ranking; top decile captures 60-70% of actual deals | 1,000+ training transactions |

---

## 9. Historical V2 Implementation Phases (Not Approved)

These phases are preserved as research history, not a delivery plan. The
adopted doctrine explicitly defers production forecasting until a separate
evidence and uncertainty contract is approved.

### Phase 1: Foundation (Low effort, high value)

1. **Lease decay function**: Implement `bala_leasehold_ratio()` as a pure function in
   `src/main/services/`. Add `remaining_lease_years` as a derived field.
2. **Rental yield computation**: Add a `rental_yield_service.py` that computes
   per-development yield using existing listing + transaction data.
3. **Project metadata table**: Store TOP year, tenure start year, total units, and
   other static attributes per development.
4. **URA transaction ingest enhancement**: Ensure the existing URA collector fetches
   all 4 batches of the transaction API and populates the `Transaction` table
   comprehensively.

### Phase 2: Trend Analysis (Medium effort)

5. **Rolling statistics service**: Compute 30/60/90-day rolling median, mean, min, max
   PSF per development. Store as time-series snapshots.
6. **Price change detection**: Extend the existing `delta.py` service to compute
   percentage change from rolling median (not just previous observation).
7. **Trend API endpoints**: Add `/api/trends/{project}` returning historical PSF and
   yield time-series data.
8. **Frontend charts**: Add Recharts or Chart.js time-series visualization to the PWA.

### Phase 3: Predictive Models (Higher effort)

9. **XGBoost fair-value model**: Train on URA 5-year transaction data. Features: size,
   floor, tenure, district, age, quarter, property_type. Target: PSF.
10. **Model serving**: Store trained model artifacts, serve predictions via API endpoint.
11. **Enhanced deal scoring**: Replace simple median-based scoring with model-predicted
    fair PSF. Score = (predicted_psf - asking_psf) / predicted_psf.
12. **Forecast reporting**: Integrate national/regional SARIMA forecasts into the daily
    summary report (market context section).

### Phase 4: Advanced (Future)

13. **Ensemble model**: Combine XGBoost + hedonic + SARIMA trend for improved accuracy.
14. **Automated retraining**: Retrain models monthly as new URA data arrives.
15. **Confidence intervals**: Report prediction intervals, not just point estimates.
16. **HDB expansion**: Adapt models for HDB resale using data.gov.sg historical data.

---

## 10. Historical Dependency Candidates (Not Approved)

| Library | Purpose | License | Size |
|---|---|---|---|
| `scikit-learn` | Feature engineering, train/test split, metrics | BSD-3 | ~30MB |
| `xgboost` | Gradient boosted tree regression | Apache 2.0 | ~150MB |
| `statsmodels` | SARIMA time-series models | BSD-3 | ~40MB |
| `pmdarima` | Auto-ARIMA parameter selection | MIT | ~5MB |
| `prophet` | Facebook Prophet forecasting (optional) | MIT | ~200MB (heavy) |

**Recommendation**: Start with `scikit-learn` + `xgboost` for Phase 3. Add
`statsmodels` + `pmdarima` for SARIMA. Defer `prophet` -- it is heavyweight and
offers marginal benefit over SARIMA for quarterly property data.

---

## 11. Historical Data-Volume Assumptions (Not Delivery Requirements)

| Milestone | When | What Becomes Possible |
|---|---|---|
| Day 1 (now) | Existing data | Lease decay functions, rental PSF trends, rolling medians |
| Month 1 | 30 days of listing history | Listing price trend for shortlisted developments |
| Month 3 | URA 5-year transaction ingest | XGBoost fair-value model training |
| Month 6 | 6 months of daily listing data | Per-development Prophet/ARIMA on listing prices |
| Year 1 | 12 months of history + quarterly retraining | Reliable per-development trend forecasting |

---

## 12. Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Low transaction volume per development | Poor per-development model accuracy | Aggregate to district level; use hierarchical models |
| URA API changes or rate limits | Data pipeline breaks | Cache responses; implement retry logic; monitor API health |
| Model overfitting on small datasets | Misleading predictions | Use cross-validation; regularization; ensemble methods |
| Stale model after market shock | Predictions diverge from reality | Automated retraining trigger when prediction error exceeds threshold |
| User trust in predictions | Adoption risk | Always show confidence intervals; label as "estimated"; backtest visibly |

---

## 13. Historical Conclusion (Superseded)

The research originally concluded that price trend and forecasting was feasible and
high-value for Property Agent V2. That product recommendation is superseded; any
prediction requires the separate evidence and uncertainty contract named above. The
historical recommended sequence was:

1. Start with deterministic improvements (lease decay, rental yield) that require no
   ML and deliver immediate value.
2. Build trend visualization using rolling statistics on existing data.
3. Train an XGBoost fair-value model on URA transaction data for model-based deal
   scoring.
4. Add SARIMA national/regional trend forecasting for market context.
5. Defer per-development time-series forecasting until sufficient observation depth
   accumulates (6-12 months).

The existing data model (`Transaction`, `Listing`, `ListingHistory`) provides a strong
foundation. The primary gaps are project metadata (TOP year, lease start) and a
time-series snapshot table for storing computed rolling statistics.
