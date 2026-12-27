# Decision-intelligence source feasibility

Status: approved by repository owner for commit `037cff0dc9ba251d32826f1fd78e75c98da208d3` on 2026-07-15.
Evidence observed: 2026-07-12.
Machine-readable contract: `config/decision_intelligence_sources.json`.
Sanitized shapes: `src/test/fixtures/decision_intelligence/source_shapes.json`.
Synthetic metric cases: `src/test/fixtures/decision_intelligence/metric_cases.json`.

## Admission boundary

This gate admits only sources that can support reproducible Singapore housing-price research. It does not authorize collectors, paid access, account changes, legal or financing advice, forecasts, or public UI behavior. Every accepted source must preserve release/as-of context and provenance; a missing or stale source suppresses the affected result instead of silently substituting a different measure.

Exact official bytes are reusable only when a reviewed open-data licence grants that right. For URA PMI and IRAS web pages, the default is metadata, content hash, normalized facts, and official URL only. No page/PDF/XLSX redistribution is authorized until the owner signs the retention posture.

## Authoritative evidence

- [Observed] data.gov.sg publishes no-key rate limits of 4 Datastore calls or 2 dataset downloads per 10 seconds, returning `429` above the tier; production policies in this gate are materially lower at one weekly bulk check per dataset: <https://guide.data.gov.sg/developer-guide/api-overview/api-rate-limits>.
- [Observed] the Singapore Open Data Licence permits download, copy, distribution, modification, and derived analysis with its stated attribution and limitations: <https://data.gov.sg/open-data-licence>.
- [Observed] URA publishes a quarterly release calendar for private residential indices and pipeline supply: <https://www.ura.gov.sg/property-data/data-release-calendar/>.
- [Observed] URA's aggregate pipeline table identifies reference quarter, market segment, development status, expected completion, and units: <https://eservice.ura.gov.sg/property-market-information/pmiResidentialPipelinePrivateUnits>.
- [Observed] URA site terms allow personal/non-commercial viewing, downloading, and printing but prohibit broader reproduction/distribution without consent, supporting the metadata/normalized-facts-only default: <https://www.ura.gov.sg/terms-of-use/>.
- [Observed] URA describes REALIS as a paid subscription service. It was not accessed: <https://www.ura.gov.sg/property-data/>.
- [Observed] IRAS states that BSD uses the higher of purchase price or market value and publishes effective-dated residential bands: <https://www.iras.gov.sg/taxes/stamp-duty/for-property/buying-or-acquiring-property/buyer%27s-stamp-duty-%28bsd%29>.
- [Observed] IRAS publishes effective-dated ABSD matrices and states that the highest applicable rate among joint buyers applies to the entire value: <https://www.iras.gov.sg/taxes/stamp-duty/for-property/buying-or-acquiring-property/additional-buyer%27s-stamp-duty-%28absd%29>.
- [Observed] IRAS requires both BSD and ABSD to be rounded down to the nearest dollar, subject to a minimum duty of S$1; the signed rule version preserves that final-stage rule with the effective bands or matrix.
- [Observed] LTA DataMall describes Bus Routes, Bus Services, and Bus Stops as operational-network datasets and requires an Account Key for dynamic APIs: <https://datamall.lta.gov.sg/content/datamall/en/dynamic-data.html>.
- [Observed] LTA API terms apply the Singapore Open Data Licence, currently state a 10-million-call daily threshold subject to change/additional per-API conditions, and require issued credentials where applicable; repository limits remain far lower: <https://datamall.lta.gov.sg/content/datamall/en/api-terms-of-service.html>.
- [Observed] OneMap routing requires a token, request date/time, origin/destination, and can return `429`; it is suitable only for bounded validation, not durable static truth: <https://www.onemap.gov.sg/apidocs/routing>.

## Sanitized probe record

Four public data.gov.sg Datastore probes were run sequentially at one request per three seconds without credentials. Only field names, types, row counts, and two public rows were inspected; committed fixtures are synthetic rather than copied source rows.

Rejected authenticated, paid, or multi-host candidates were not probed. Their registry records carry an explicit `sample_unavailable_reason` instead of fabricating a payload or exercising access that this gate does not authorize.

| Dataset | Observed rows | Observed schema | Result |
| --- | ---: | --- | --- |
| URA private price index `d_97f8a2e995022d311c6c68cfda6d034c` | 615 | `quarter`, `property_type`, `index` | Accept |
| URA private rental index `d_8e4c50283fb7052a391dfb746a05c853` | 515 | `quarter`, `property_type`, `locality`, `index` | Accept |
| HDB resale price index `d_14f63e595975691e7c24a27ae4c07c79` | 145 | `quarter`, `index` | Accept |
| HDB median rent `d_23000a00c52996c55106084ed0339566` | 13,149 | `quarter`, `town`, `flat_type`, `median_rent` | Accept; literal `na`/`-` remain missing |

## Candidate disposition

| Domain | Candidate | Decision | Reason |
| --- | --- | --- | --- |
| Market | URA private price index | Accept | Official, quarterly, segmented, open licence, machine-readable |
| Market | URA private rental index | Accept | Official, quarterly, locality/property-type keys, open licence |
| Market | HDB resale price index | Accept | Official public-housing regime measure; methodology/rebase footnotes retained |
| Market | HDB median rent | Accept | Official town/flat-type rent context; missing values explicit |
| Supply | URA aggregate private pipeline | Accept normalized facts only | Official quarterly aggregate; reuse rights for exact site bytes remain unsigned |
| Supply | REALIS project-level data | Reject | Paid account/external change and unnecessary for initial aggregate questions |
| Costs | IRAS BSD | Accept normalized rules only | Official effective-dated bands; no timeless hardcoding |
| Costs | IRAS ABSD | Accept simple profiles only | Official matrix; complex joint/remission/treaty/trust/entity cases fail closed |
| Costs | User financing assumptions | Accept as input, not source fact | Browser-local and sensitivity-only |
| Costs | Commercial bank marketing rates | Reject | Unstable conditions, multi-host rights/safety burden, quasi-advice risk |
| Commute | Existing LTA bus/rail topology | Accept/reuse | Official bounded static graph inputs already owned by ingestion |
| Commute | LTA live Bus Arrival | Reject | High-volume ephemeral API does not support reproducible citywide static comparison |
| Commute | OneMap live routing | Reject as product dependency | Token/quota/time dependent; allow only a bounded signed validation corpus |

*(Note: Two prior Change Atlas internal-dependency candidates — Master Plan/GLS and planned rail — were retired under Owner Decision A1, leaving the 13 active source records above in `config/decision_intelligence_sources.json`.)*

## Collection impact

This change sends no production traffic and adds no scheduler. A later collector must:

- take one bulk snapshot per release/cadence, staggered with jitter;
- cap data.gov.sg checks at `0.1 req/s`, URA/IRAS HTML checks at `0.05 req/s` or less, LTA at the existing sequential `1 req/s` cap, and concurrency at one;
- retry only `408`, `429`, and `5xx`/transport failures, at most five times with exponential backoff, jitter, `Retry-After`, and a 60-second cap;
- enter a 900-second host cooldown after three repeated `403`/`429` responses;
- use validators where available, otherwise compare content hashes and avoid reprocessing unchanged bytes;
- preserve immutable source release, fetched-at, content hash, schema revision, row count, and fallback use;
- mark a source stale/degraded or unavailable rather than increasing traffic after failure.

## Human gate

Owner signoff confirmed, for commit `037cff0dc9ba251d32826f1fd78e75c98da208d3`:

1. the accepted/rejected source set and user-facing research questions (now 13 active sources after retiring the two Change Atlas internal-dependency entries under Owner Decision A1);
2. metadata-only retention for URA PMI and IRAS pages unless a separate rights review permits more;
3. the non-advisory affordability boundary and suppression of complex ABSD cases;
4. comparative static-network commute wording rather than travel-time truth.

The owner approved this accepted/rejected set, the metadata-only retention defaults, the non-advisory affordability boundary with complex ABSD suppression, and the comparative static-network commute wording (with the two Change Atlas internal-dependency entries subsequently retired under Owner Decision A1). The registry status is therefore `approved` across the 13 surviving source records; any later change to source decisions, retention posture, formulas, user questions, or caveats invalidates this approval and blocks dependent implementation pending renewed exact-head signoff.
