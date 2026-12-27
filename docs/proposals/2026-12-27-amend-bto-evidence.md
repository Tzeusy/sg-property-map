# Doctrine Amendment Proposal: Official HDB BTO Launch Evidence (`B2` / Item #11)

- **Status:** **Draft (Step 1 — Revised after Step 2 Round 1 Review `33532db3`)** — ready for Step 2 Round 2 verification and Step 3 owner adoption decision.
- **Authorization boundary:** **NO edits have been made to `about/heart-and-soul/v1.md`, `about/heart-and-soul/vision.md`, `src/`, or `web/`.**
- **Procedure:** Drafted under the Doctrine Amendment Procedure (Step 1 delta proposal) paired with a verified read-only HDB BTO source-feasibility and licensing report.
- **Originating proposal:** `B2` — *Official HDB BTO Launch-Price & Historical Application-Rate Evidence Layer* (owner routing Item #11).
- **Date:** 2026-12-27

---

## Step 1 Amendment Delta (`about/heart-and-soul/v1.md`)

`about/heart-and-soul/vision.md` requires **no change**: Non-Negotiable Rules 1 (PostgreSQL durable analytical source of truth), 2 (reproducible analysis with source, effective period, basis, assumptions, and limitations), 4 (source safety as part of correctness), 6 (one core fact model across surfaces), and 7 (spec-driven evolution) already govern official HDB BTO launch datasets cleanly without weakening.

The conflict is strictly in the V1 product scope boundary in `about/heart-and-soul/v1.md`, which currently scopes public price ingestion solely to Sale/Rent resale and rental transactions.

### Current Text (`about/heart-and-soul/v1.md`)

Verbatim from `about/heart-and-soul/v1.md` lines 5–22:

```markdown
## V1 Ships

- official URA and HDB Sale/Rent transaction ingestion, canonical-property resolution, and historical persistence in PostgreSQL
- OneMap, LTA DataMall, data.gov.sg, and OpenStreetMap/Protomaps geodata, amenity, accessibility, and provenance publication suitable for place exploration
- browser-local priorities, saved places, and comparison state that produce explainable match context without a public account or backend API
- property and area comparison using consistent transaction-price, PSF, yield, trend, and contextual evidence
- a static MapLibre GL and PMTiles map application (`web/`) backed by offline columnar home products (`home_products`), self-hosted basemap/font assets, revisioned static exports (`public_export`), and parity verification
- operator-owned offline refresh, export, verification, and GitHub Pages publication workflows alongside local hermetic `agentic-ci` gating and landing

## V1 Explicitly Defers

- live listing search, portal scraping, listing-change alerts, and marketplace search exits
- server-owned accounts, authenticated APIs, chat bots, profiles, favorites, or preference state
- production forecasting, automated valuation, or price prediction without a separately adopted evidence and uncertainty contract
- negotiation support or automated deal execution
- legal, financing, or document workflow automation
- fully autonomous agents making irreversible user or publication decisions
- real-time streaming requirements that bypass the durable database model
```

Specifically affected clauses:
- `about/heart-and-soul/v1.md:7` — `- official URA and HDB Sale/Rent transaction ingestion, canonical-property resolution, and historical persistence in PostgreSQL`
- `about/heart-and-soul/v1.md:10` — `- property and area comparison using consistent transaction-price, PSF, yield, trend, and contextual evidence`
- `about/heart-and-soul/v1.md:16` — `- live listing search, portal scraping, listing-change alerts, and marketplace search exits`

### Proposed Text (`about/heart-and-soul/v1.md`)

Narrow, present-tense replacement for `about/heart-and-soul/v1.md` lines 7, 10, and 16 (all other bullets in `V1 Ships`, `V1 Explicitly Defers`, `Platform Targets`, and `Success Criteria` remain unchanged):

In `## V1 Ships` (line 7):

```markdown
- official URA and HDB Sale/Rent transaction ingestion, canonical-property resolution, and historical persistence in PostgreSQL, plus official published HDB Build-To-Order (BTO) launch-price benchmark datasets sourced strictly from stable, openly licensed government archives with explicit granularity, effective-period, and grant-basis disclosure
```

In `## V1 Ships` (line 10):

```markdown
- property and area comparison using consistent transaction-price, PSF, yield, trend, official BTO town-benchmark, and contextual evidence
```

In `## V1 Explicitly Defers` (line 16):

```markdown
- live listing search, portal scraping, listing-change alerts, live BTO ballot monitoring, unofficial BTO trackers or forum tables, and marketplace search exits
```

> **Boundary note for Step 2 / Step 3 review:** The proposed `v1.md:7` text strictly restricts V1 admission to **stable, openly licensed government archives** (removing any escape hatch for scraping rotating `hdb.gov.sg` exercise pages or PDF annexes). In practice, this scopes Phase 1 strictly to the verified `data.gov.sg` Collection `177` town/room-type annual archive. Any future addition of per-project launch coordinates, waiting times / Probable Completion Dates (PCD), or exercise application rates requires both a newly verified stable openly licensed official archive AND a separate OpenSpec source-admission change.

---

## Motivation

- **[Observed]** Public HDB housing decisions in Singapore routinely weigh immediate HDB resale prices against subsidized HDB Build-To-Order (BTO) launch prices in the same town and flat type. Today the public product publishes 978,014 resale and rental transactions across 13,430 homes (`rev-e723fdadb32b5369`, as of 2026-12-24), but offers zero official BTO launch price benchmarks (proposal `B2`, `owner_value: 5`, `build_cost: 4`).
- **[Observed]** Live probe verification on 2026-12-27 confirmed that an official, stable, openly licensed government bulk dataset **already exists** on `data.gov.sg` (Collection `177`, `d_2d493bdcc1d9a44828b6e71cb095b88d`, 389 records across FY 2008–FY 2025, last updated 2026-12-15) for annual town- and room-type-level HDB flat launch price ranges (both excluding and including grants).
- **[Inferred]** Showing official historical town/room-type BTO launch price ranges alongside HDB resale town/area summaries and block detail panels lets anonymous visitors see the empirical resale-vs-BTO price gap without leaving the product for unofficial spreadsheets, Telegram channels, or blog tables.
- **[Observed — Honest Granularity, Classification & Footnote Limitations]** The verified Phase 1 `data.gov.sg` archive is **annual, financial-year, town + room-type min/max selling-price ranges only**. It carries four material limitations that MUST be disclosed transparently to visitors and weighed at Step 3:
  1. **No project-level metadata:** It does NOT provide per-project BTO names, street blocks, map coordinates, waiting times / Probable Completion Dates (PCD), unit counts, floor-area / PSF figures, or per-exercise application rates.
  2. **Post-October 2024 Prime / Plus / Standard resale-restriction asymmetry:** Under HDB's October 2024 flat classification framework (and earlier PLH flats), Prime and Plus BTO launches carry 10-year Minimum Occupation Periods (MOP), resale subsidy clawback, and buyer income ceilings on resale, whereas most historical resale transactions represent Standard 5-year-MOP flats without clawback. Raw town-level BTO-vs-resale price spreads are therefore **not apples-to-apples** without disclosing MOP/subsidy-recovery differences.
  3. **Legacy `*_less_ahg_shg` column & stale footnotes PDF gap:** The sibling footnotes PDF (`d_6f3c2c819680fb139b66869d7aa4bd6e`) stopped coverage at `2016-03-31` (`[Observed]`), whereas HDB replaced the Additional CPF Housing Grant (AHG) and Special CPF Housing Grant (SHG) with the Enhanced CPF Housing Grant (EHG) in September 2019 — yet the CSV columns retain legacy headers (`min_selling_price_less_ahg_shg`, `max_selling_price_less_ahg_shg`). Post-2019 grant-adjusted columns MUST NOT be relabeled as EHG by guesswork; any Phase 1 UI MUST default to `min_selling_price` / `max_selling_price` (excluding grants) and verify or explicitly caveat legacy `*_less_ahg_shg` semantics against current HDB Annual Report footnotes.
  4. **Distinct from block-level resale medians:** Under `vision.md` Rule 2, Phase 1 BTO evidence MUST be presented strictly as a **town-level annual reference range**, never conflated with block-level resale medians.
- **[Unknown]** Whether HDB will publish a stable, openly licensed structured bulk archive for per-project BTO coordinates, PCD waiting times, Prime/Plus/Standard classification, and exercise application rates on `data.gov.sg`, or whether those fields remain confined to rotating `hdb.gov.sg` exercise pages and PDF annexes.

---

## Verified Read-Only HDB BTO Source-Feasibility & Licensing Report (2026-12-27)

All findings below are `[Observed]` from read-only live probes collected on 2026-12-27 against public Singapore government endpoints in compliance with `AGENTS.md` Scraping Safety.

### 1. Verified Official Bulk Archive (Phase 1 Eligible)

| Field | Verified Observation (`[Observed]` 2026-12-27) |
| --- | --- |
| **Portal & Collection** | `data.gov.sg` Collection `177` — *Price Range of HDB Flats Offered* |
| **Managing Agency** | Housing & Development Board (HDB) |
| **Licence** | Singapore Open Data Licence v1.0 (permits republication and derived static-public datasets with attribution) |
| **Update Cadence** | Annual |
| **Primary Dataset ID** | `d_2d493bdcc1d9a44828b6e71cb095b88d` (`CSV`, `18,978` bytes, `isDeprecated: false`) |
| **Freshness & Coverage** | `lastUpdatedAt: 2026-12-15T14:22:03+08:00`; `coverageStart: 2008-04-01`; `coverageEnd: 2025-03-31` |
| **Record Count & Sample Towns** | `389` records through `financial_year: "2025"`, covering towns including Bedok, Bukit Panjang, Jurong East, Jurong West, Pasir Ris, Sembawang, Sengkang, Tampines, Woodlands, and Yishun |
| **Verified Endpoint & Schema** | `https://data.gov.sg/api/action/datastore_search?resource_id=d_2d493bdcc1d9a44828b6e71cb095b88d` — fields: `financial_year`, `town`, `room_type`, `min_selling_price`, `max_selling_price`, `min_selling_price_less_ahg_shg`, `max_selling_price_less_ahg_shg` |
| **Sibling Footnotes Artifact** | `d_6f3c2c819680fb139b66869d7aa4bd6e` — *Footnotes in Annual Report for Price Range of HDB Flats Offered* (`PDF`, `251,862` bytes, `coverageStart: 2008-04-01`, `coverageEnd: 2016-03-31`, `lastUpdatedAt: 2024-06-06`). Footnotes coverage ends `2016-03-31`, predating the September 2019 replacement of AHG/SHG by EHG and the October 2024 Prime/Plus/Standard framework (`[Observed]`). |

### 2. Verified Source Gaps (`[Observed]` / `[Unknown]`)

- **Per-project BTO launch coordinates, unit mix, Prime/Plus/Standard class, and waiting times / Probable Completion Dates (PCD):** `[Observed]` No single stable `data.gov.sg` structured bulk archive exists for per-project BTO launch metadata. Project-level launch brochures, pricing tables, and PCD notices live on rotating `hdb.gov.sg` exercise pages and PDF annexes (excluded by the tightened `v1.md:7` rule above).
- **Per-exercise BTO application rates:** `[Observed]` *Flat Supply and Applications Received for the Build-To-Order Exercise* is published on rotating `hdb.gov.sg` launch pages / PDF annexes rather than a stable `data.gov.sg` datastore table.
- **Prohibited unofficial sources:** Unofficial BTO trackers, crowdsourced spreadsheets, Telegram channels, and forum tables are **explicitly prohibited** under `about/heart-and-soul/vision.md` Rule 4 (Source safety is part of correctness), Rule 2 (authoritative reproducible provenance), and Item #11's Authorization Boundary.

### 3. Collection Safety, Caching & Maintenance Assessment (`AGENTS.md` Guardrails)

If adopted and routed through an OpenSpec change, Phase 1 ingestion of `d_2d493bdcc1d9a44828b6e71cb095b88d` is safe and low-cost:
- **Bulk + local diff:** Single ~19 KB CSV / datastore snapshot pull (`<= 1 req/sec`, concurrency `1`), persisted into PostgreSQL with `source_dataset_id`, `lastUpdatedAt`, and content hash; no-op short-circuit when upstream hash is unchanged.
- **Bounded retries:** Transient failures (`408`, `429`, `5xx`, timeouts) use jittered exponential backoff `[1s, 60s]`, max 5 attempts, honest `PropertyAgent/1.0` User-Agent, and host cooldown on repeated `429`/`403`. Never retry non-transient `4xx`.
- **Static export impact:** Negligible (~3–5 KB compressed JSON for all 389 FY×town×room-type rows as an optional lazy or catalog/area-comparison product; `0 bytes` required in eager `home_index`).
- **Rotating-page exclusion:** Parsing rotating `hdb.gov.sg` PDFs/HTML annexes for per-project application rates or PCDs is explicitly outside this amendment and remains prohibited unless a future stable, openly licensed government archive is published and separately admitted.

---

## Blast Radius

Full repository scan executed on 2026-12-27 across `about/heart-and-soul/`, `about/lay-and-land/`, `about/legends-and-lore/`, `openspec/` (live non-archived files), `scripts/`, and `.{claude,codex,gemini}/skills/` for `v1.md`, `Sale/Rent`, `transaction ingestion`, HDB `data.gov.sg` specs, and `BTO`/`Build-To-Order`.

*(Note: `.codex/skills/doctrine` and `.gemini/skills/doctrine` are symlinks to `.claude/skills/doctrine`; both mirrors are noted explicitly below. Archived changes under `openspec/changes/archive/` are historical snapshots and not live specifications.)*

| Artifact (file) | Matched citation / phrase | One-line impact judgment |
| --- | --- | --- |
| `about/heart-and-soul/architecture.md` | `Sale/Rent price exploration` | **Minor sweep:** Clarify persisted analytical facts also support official published HDB BTO town-level benchmark datasets alongside Sale/Rent evidence if adopted. |
| `about/lay-and-land/deployment.md` | `Anonymous static Sale/Rent research map` | **No impact (or minor wording note):** Static publication target remains `Tzeusy/sg-property-map` (`gh-pages`); optional BTO benchmark files ship inside the existing revisioned bundle. |
| `about/legends-and-lore/rfcs/0002-data-collection-and-normalization.md` | `v1.md` | **Sweep required:** Add official published HDB BTO launch-price benchmark archives alongside official transaction/property/geodata public outputs while keeping rotating scrapes and unofficial trackers excluded. |
| `about/legends-and-lore/rfcs/0003-static-public-publication-contract.md` | `Sale and Rent`, `v1.md` | **Minor sweep:** Clarify that static-public exports may include official town-level BTO launch-price benchmarks with explicit granularity, MOP/classification, and grant-basis provenance. |
| `about/legends-and-lore/rfcs/0005-modular-boundaries-and-change-safety.md` | `Sale/Rent` | **No impact:** Describes static-map module boundaries and change-safety gates; adding an optional BTO benchmark dataset does not alter Sale/Rent semantics. |
| `.claude/skills/doctrine/subskills/heart-and-soul/SKILL.md` *(mirrored by `.codex/skills/doctrine/...` and `.gemini/skills/doctrine/...`)* | `v1.md`, `Sale/Rent` | **Minor sweep:** Update anchor summary if BTO town benchmarks become an adopted V1 public evidence source; keep `v1.md` table row intact. |
| `scripts/refresh_and_publish.sh` | `transaction ingestion` | **Downstream implementation only (not doctrine sweep):** Update canonical `scripts/refresh_and_publish.sh` only when a signed BTO OpenSpec change implements Phase 1 ingestion. |
| `openspec/config.yaml` | `Sale/Rent` | **Minor sweep:** Optionally note official BTO town benchmarks in the `context` summary after adoption so future changeset prompts see the expanded scope. |
| `openspec/specs/data-sources/spec.md` | `HDB public-housing datasets are authoritative transaction sources` (`REQ-data-sources-004`, `005`, `010`) | **Downstream OpenSpec delta (if adopted):** Currently registers only HDB rental (`d_c9f57187485a850908655db0e8cfe651`) and resale (`d_8b84c4ee58e3cfc0ece0d773c8ca6abc`); a future signed BTO change MUST extend source-policy, schema-drift validation, and `data.gov.sg` rate-limit/retry compliance (`REQ-data-sources-010`) to register Collection `177` (`d_2d493bdcc1d9a44828b6e71cb095b88d`) distinctly as a non-transaction benchmark source. |
| `openspec/specs/transaction-data/spec.md` | `transaction ingestion` | **No impact:** Governs individual URA/HDB resale/rental transaction ingestion; BTO annual town price ranges are not individual transactions and MUST stay out of `transactions`. |
| `openspec/changes/add-price-band-uncertainty-contract/` | Sibling contract draft (`B1`) | **No conflict / explicit isolation:** `REQ-price-band-uncertainty-contract-002` restricts price-band covariates to verified durable property/transaction inputs; town-level annual BTO benchmark ranges MUST NOT enter price-band modelling unless separately contracted. |
| `openspec/specs/property-map-data-catalog/spec.md` | `v1.md` | **No impact now:** `Source:` citations to `v1.md #Success Criteria` remain valid; a future BTO change will add a catalog dataset entry. |
| `openspec/specs/property-map-explorer/spec.md` | `v1.md`, `Sale/Rent` | **No impact now:** `Source:` citations to `v1.md #V1 Ships` and `#Success Criteria` remain valid because headings do not change, and Sale/Rent URL carry-over stays untouched. |
| `openspec/specs/property-map-responsiveness/spec.md` | `v1.md` | **No impact:** Grounding reference to `v1.md` remains valid; any future BTO product must remain lazy or within `web/budgets.json`. |
| `openspec/specs/housing-price-research/spec.md` | `v1.md`, `Sale/Rent`, `transaction ingestion` | **No impact now:** Governs the Sale/Rent housing-price research north star; official BTO town benchmarks remain additive and distinct from individual transaction records. |
| `openspec/changes/archive/2026-12-27-{rebuild-property-map-v2,v2-feature-enhancements}/` | `Sale/Rent`, `BTO`, `Build-To-Order` | **No impact (archived historical changes):** Historical records only; notably `v2-feature-enhancements` assumed an unaudited "HDB BTO launch schedule", which this proposal explicitly rejects. |

---

## Step 2 Independent Review Status

- **Round 1 & Round 2 independent Coherence + Adversarial review (`33532db3`):** Round 1 returned `REVISE` on draft precision; all three Round 1 draft findings were incorporated and verified **`CLEAN`** in Round 2 (`6a94c437`):
  1. Fixed the replacement range (`v1.md:7, 10, 19`, leaving line 18 untouched).
  2. Removed the `"or official HDB exercise releases"` constitutional escape hatch so proposed `v1.md:7` strictly admits stable, openly licensed government archives only, and added explicit disclosure of post-Oct-2024 Prime/Plus/Standard MOP/clawback caveats and the legacy `*_less_ahg_shg` / 2016 footnotes gap.
  3. Completed the blast-radius table (later re-aligned with the post-Decision-A1 static-map repo after `rebuild-property-map-v2` promoted to `openspec/specs/` and legacy specs retired).
- **Unvarnished Step 2 Adversarial Recommendation for Step 3 Owner Decision (`33532db3`):** Even with the cleaned draft, the independent adversarial reviewer recommends **`REJECT / DEFER`** (or at most strictly scoping any adoption to `data.gov.sg` Collection `177` town benchmarks only): the original `B2` pursuit value (`owner_value: 5`) hinged on per-project launch prices, waiting times, and oversubscription rates, whereas the only verified clean government archive supplies coarse annual FY town min/max ranges with pre-2016 footnotes and no Prime/Plus/Standard split. The owner should weigh whether town-level annual ranges alone justify expanding `v1.md`.

---

## Next Steps (Doctrine Amendment Procedure)

1. **Step 2 Round 2 Check:** Independent reviewer confirms Findings #1–#3 are closed cleanly.
2. **Step 3 — Owner Adoption Decision:** Present this revised proposal, Step 2 review findings (including the adversarial `REJECT / DEFER` vs Collection-177-only critique), and blast radius to the owner for **Adopt**, **Rework**, or **Reject**.
3. **Step 4 — Same-Session Downstream Sweep (only if adopted):** Edit `about/heart-and-soul/v1.md` in place in present tense, sweep `architecture.md`, `RFC 0002`, `RFC 0003`, `.claude/skills/doctrine/subskills/heart-and-soul/SKILL.md`, and `openspec/config.yaml`, run `scripts/spec_trace_check.py . --strict` and `scripts/check_project_shape.py .`, and only then open a dedicated OpenSpec change updating `data-sources` and `property-map-data-products` for Collection `177`.
