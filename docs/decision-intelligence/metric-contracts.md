# Decision-intelligence metric contracts

These contracts define research questions and derivations, not implementation authorization. Every result carries `source_id`, `source_release`, `observed_at`, `period_start`, `period_end`, `segment`, `geography`, `formula_revision`, `confidence`, `freshness`, and `limitations`.

## Market regime

### User questions

- How did the official private residential price or rental index move in the latest quarter and over one year for the selected compatible segment?
- How did the HDB resale index move, and how does that broad movement differ from this property's observed transactions?
- What is the latest HDB median rent for this town and flat type, and how did that segmented median change?

### Keys and formulas

- Private price: `(quarter, property_type)`; private rent: `(quarter, property_type, locality)`; HDB resale: `(quarter, all_hdb)`; HDB rent: `(quarter, town, flat_type)`.
- Quarter-over-quarter change: `100 * (value_t / value_{t-1} - 1)` only when periods are adjacent and series/base/segment/geography keys match.
- Year-over-year change: `100 * (value_t / value_{t-4} - 1)` only when all compatibility keys match.
- Direction band: `rising` above `+0.25%`, `falling` below `-0.25%`, otherwise `broadly_flat`; this is a display classification, not a forecast.
- HDB median-rent change uses numeric non-missing medians. `na`, `-`, null, absent segment, or non-adjacent quarters yield `unavailable`, never zero.

### Caveats and confidence

Indices are broad official measures, not property values. HDB median rent is a segmented median, not an index. Base changes, methodology changes, or missing adjacent periods block change calculation until a reviewed compatibility mapping exists. Confidence is `official_observed` for a source value, `derived_high` for a compatible arithmetic change, `derived_limited` when the source flags methodology/revision caveats, and `unavailable` otherwise.

## Future supply and planning context

### User questions

- How many official private/EC pipeline units are recorded for the selected market segment and expected completion band as of the latest quarter?
- Which versioned GLS or planning changes overlap the selected place, what is their lifecycle state, and how precise is the timing/geometry?

### Keys and formulas

- Aggregate pipeline key: `(reference_quarter, market_segment, development_status, expected_completion_band)`.
- Aggregate units: `sum(units)` only over identical source release, compatible segment/status definitions, and disjoint source rows.
- Near-place Atlas context: spatial intersection or configured distance against one immutable Atlas revision; no price-effect coefficient is computed.
- Supply is never added across overlapping aggregate PMI and site-level Atlas records. They are displayed as separate aggregate and place-context evidence.

### Caveats and confidence

Expected completion can move and does not guarantee delivery. Reserve-list, confirmed-list, awarded, planning-approved, under-construction, completed, delayed, cancelled, and superseded states remain distinct. Date precision (`date`, `quarter`, `year`, `unknown`) and geometry method travel with each result. Missing compatible Atlas output suppresses place context; it does not trigger duplicate source collection.

## Educational purchase-cost estimate

### User questions

- Given an instrument date, simple buyer profile, residential-property count, and the higher of purchase price or user-entered market value, what signed BSD/ABSD rule rows apply?
- Given a user-entered down payment, annual interest-rate assumption, and tenure, what is the deterministic monthly-payment estimate and interest-rate sensitivity?
- Which costs are included, excluded, official, or user-entered?

### Keys and formulas

- Rule key: `(rule_type, effective_from, effective_to, property_class, buyer_profile_or_band, property_count_band)`.
- Dutiable value: `max(user_purchase_price, user_market_value)`. If either required value is unknown, the estimate is unavailable; the system does not infer market value.
- Progressive BSD: `sum(max(0, min(V, upper_i) - lower_i) * rate_i)` across the one signed version covering the instrument date, treating an open upper bound as infinity. Floor the summed duty to the nearest whole dollar once, then apply the official minimum duty of S$1.
- Simple-profile ABSD: `V * applicable_rate` from the one signed matrix version covering the date and complete buyer facts. A matrix entry that explicitly says ABSD is not applicable yields `not_applicable` and S$0; otherwise floor the positive result to the nearest whole dollar once, then apply the official minimum duty of S$1.
- Principal assumption: `max(0, purchase_price - down_payment)`.
- Monthly annuity when `r > 0`: `P * r * (1+r)^n / ((1+r)^n - 1)`, where `r = annual_interest_rate / 12`, `n = tenure_months`; when `r = 0`, `P / n`.
- Sensitivity recomputes the same formula at explicit user-selected rates; it never labels one rate likely or recommended.
- Purchase price, market value, and down payment must be non-negative; down payment cannot exceed purchase price; annual interest rate must be non-negative; and tenure must be a positive whole number of months. Invalid assumptions make the dependent result `unavailable` rather than being clamped or inferred.

### Caveats, suppression, and privacy

This is an educational arithmetic estimate, not tax, legal, credit, or financing advice. Joint buyers with conflicting profiles, treaties, remissions, trusts, entities, decoupling, uncertain property counts, mixed-use valuation, missing dates, or unsigned rule versions return `needs_professional_review` without a total. No eligibility, TDSR, MSR, LTV, CPF availability, lender approval, or bank offer is inferred in this revision. Financing assumptions stay browser-local and are excluded from sharing by default.

Confidence is `official_rule_derived` only for a complete simple case using a signed exact-date rule version; annuity results are `user_assumption_derived`; incomplete or complex cases are `unavailable`.

## Comparative commute accessibility

### User questions

- Which current static-network path connects a browser-local landmark and selected property, and what walk, in-vehicle proxy, and transfer contributors make up the comparative estimate?
- Is a path current, future/Atlas-backed, disconnected, or unavailable?
- How does one property's estimate compare with another under the exact same graph and penalty revision?

### Keys and formula

- Graph key: `(lta_snapshot_revision, atlas_revision_or_none, service_state, algorithm_revision)`.
- Landmark key is browser-local coordinates plus a user label; raw landmarks are excluded from sharing by default.
- Path cost minutes: `sum(walk_distance_m / walk_speed_m_per_min) + sum(in_vehicle_distance_km / mode_speed_km_per_min) + transfer_count * transfer_penalty_min + sum(boarding_wait_proxy_min)`.
- Defaults are explicit configuration assumptions, not observed journey times: walk speed `80 m/min`, transfer penalty `8 min`, and each boarding wait proxy is `0.5 * midpoint(published_frequency_range)` when a compatible service frequency exists. Missing frequency contributes no wait value, records that contributor as missing, and lowers confidence to `topology_only`.
- The result is the least-cost path over a bounded current or separately selected future graph. Current and future results are never blended.

### Caveats, confidence, and bounds

The result is a comparative static-network estimate, not an ETA, timetable, service guarantee, accessibility audit, or route recommendation. It excludes live disruption, platform walking details, crowding, traffic, and user mobility needs unless separately modeled. `network_supported` requires complete topology and frequency proxy; `topology_only` omits wait truth; `future_context` additionally carries Atlas lifecycle/date precision; `disconnected` and `unavailable` are distinct. A bounded signed OneMap corpus may validate relative ordering offline but never overwrites the product result.

Citywide publication precomputes reusable graph structures and computes only requested landmark/property pairs in-browser or against bounded static matrices. It must not perform per-property live API calls.
