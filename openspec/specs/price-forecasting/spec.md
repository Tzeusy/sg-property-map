# Price Forecasting

## Purpose

Research specification investigating approaches for Singapore property price trend analysis and forecasting. Evaluates data sources, models, accuracy expectations, and integration paths.

## Key Findings

- URA provides free quarterly transaction data; the free tier is sufficient for project-level trend analysis
- Hedonic pricing models (OLS regression) achieve R-squared of 0.85-0.91 on Singapore private residential data
- XGBoost/LightGBM regression models outperform classical time-series methods (MAPE 5-12%)
- Lease decay (Bala's Curve) is deterministic, not a prediction problem
- Rental yield trend analysis is achievable with existing data

## Recommended Approach

### Hybrid Strategy

| Level | Method | Data Source | Forecast Horizon |
|---|---|---|---|
| National / Regional | SARIMA on URA index | data.gov.sg index series | 1-4 quarters |
| District | XGBoost regression | URA transactions | Point-in-time PSF estimate |
| Per-development | XGBoost + rolling median | URA txns + our listings | Current fair value |
| Individual listing | Hedonic residual scoring | Model prediction vs ask | Deal score |

## Lease Decay (Bala's Curve)

Deterministic function: `LH_ratio = 1 - (1 / (1 + r)^n)` where r ~= 0.035, n = remaining lease years.

| Remaining Lease | % of Freehold Value |
|---|---|
| 99 (fresh) | 96% |
| 80 | 88% |
| 60 | 80% |
| 40 | 62% |
| 20 | 37% |

## Implementation Phases

### Phase 1: Foundation (Low effort, high value)
1. Lease decay function (pure function)
2. Rental yield computation
3. Project metadata table (TOP year, tenure)
4. URA transaction ingest enhancement

### Phase 2: Trend Analysis (Medium effort)
5. Rolling statistics service (30/60/90-day medians)
6. Enhanced price change detection
7. Trend API endpoints
8. Frontend charts

### Phase 3: Predictive Models (Higher effort)
9. XGBoost fair-value model
10. Model serving
11. Enhanced deal scoring (model-predicted vs ask)
12. Forecast reporting (SARIMA)

## Accuracy Expectations

| Task | Method | Expected Accuracy |
|---|---|---|
| National price trend (1-4Q) | SARIMA | MAPE 2-5% |
| District-level fair PSF | XGBoost | MAPE 5-10% |
| Per-development fair PSF | Hedonic + rolling median | MAPE 8-15% |
| Lease-adjusted comparison | Bala's Curve | Deterministic (exact) |
| Deal score | Model residual | Top decile captures 60-70% of actual deals |

## Requirements

### Requirement: Price forecasting research baseline
The project SHALL maintain price-forecasting research as an ideation input for future valuation and trend-analysis changes.

ID: REQ-price-forecasting-001
Source: [Observed] f1b975a:openspec/specs/price-forecasting/spec.md#Price forecasting research baseline
Scope: v1-mandatory

#### Scenario: Forecasting approach remains research-scoped
- **WHEN** price forecasting work is considered
- **THEN** the research baseline identifies candidate data sources, modeling approaches, lease-decay considerations, and accuracy expectations
- **AND** production forecasting behavior must be introduced through a dedicated OpenSpec change before implementation
