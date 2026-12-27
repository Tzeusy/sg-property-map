# Doctrine Amendment Proposal: Browser-Local Buyer-Age-to-95 Remaining-Lease Filter (`P7` / Item #12)

- **Status:** **Draft (Step 1 — Revised after Step 2 Round 1 Review `33532db3`)** — ready for Step 2 Round 2 verification and Step 3 owner adoption decision.
- **Authorization boundary:** **NO edits have been made to `about/heart-and-soul/v1.md`, `about/heart-and-soul/vision.md`, `src/`, or `web/`.**
- **Procedure:** Drafted under the Doctrine Amendment Procedure (Step 1 delta proposal).
- **Originating proposal:** `P7` — *Browser-Local Buyer-Age-to-95 Remaining-Lease Statutory Threshold Filter* (owner routing Item #12).
- **Date:** 2026-12-27

---

## Verified Statutory Facts (`[Observed]` 2026-12-27)

1. **MOM / MND / CPF Board remaining-lease framework (effective 10 May 2019)** (source: [CPF Board announcement — *More Flexibility to Buy a Home for Life While Safeguarding Retirement Adequacy*](https://www.cpf.gov.sg/member/infohub/news/cpf-related-announcements/more-flexibility-to-buy-a-home-for-life-while-safeguarding-retirement-adequacy)):
   - **Remaining lease `<= 20` years:** No CPF Ordinary Account (OA) usage is permitted, and an HDB housing loan is generally not granted.
   - **Remaining lease covering the youngest buyer to age `>= 95` (`youngest_buyer_age + remaining_lease >= 95`):** Full CPF OA usage up to the Valuation Limit (VL) is permitted (subject to Basic/Full Retirement Sum rules), and standard HDB housing loan maximum LTV ceilings apply for HDB flats (subject to borrower eligibility and credit assessment).
   - **Remaining lease `> 20` years but NOT covering the youngest buyer to age `95` (`remaining_lease > 20` and `youngest_buyer_age + remaining_lease < 95`):** CPF OA usage and HDB housing loan LTV are **pro-rated** — **not** a binary "ineligible" cliff — based on the fraction of the remaining lease covering the youngest buyer to age 95.
2. **Distinct HDB vs Private Property & Loan Scope (Separate from the 10 May 2019 Framework):**
   - **CPF OA remaining-lease rules** apply to **both HDB flats and private leasehold properties**.
   - **HDB housing loan LTV rules** apply to **HDB flats only** — and the HDB housing loan maximum LTV ceiling is a separately adjusted parameter (most recently lowered from `80%` to **`75%` effective 20 August 2024** under MND/HDB cooling measures, after prior steps from `90% -> 85% -> 80%`). Filter logic MUST NOT hardcode mutable LTV percentages as pass/fail rules.
   - **Private bank housing loans** (for either private residential properties or HDB flats financed via bank loan) are governed by MAS LTV limits and **separate, lender-specific remaining-lease floors and tenure caps**, NOT by HDB loan rules.

### Mapping to Existing Static Product Data (`home_index.homes.lease_end`)

`[Observed]` In `web/src/core/evidence.ts:148` (landed in `f0dd7dd9`), `home_index.homes.lease_end` encodes:
- `0` -> Freehold (always satisfies any finite lease-horizon threshold);
- `>= 9999` -> 999-year / long lease (always satisfies any finite lease-horizon threshold);
- `null` -> Unknown lease (MUST remain visibly unclassified as *"Unknown lease"*, never coerced to pass or fail);
- Integer expiry year `e` -> `remaining_lease_years = max(0, e - asOfYear)` (year-granularity approximation — actual CPF/HDB pro-ration uses exact months of remaining lease and buyer birth month, introducing up to ~11 months of boundary error that MUST be disclosed alongside the filter).

---

## Step 1 Amendment Delta (`about/heart-and-soul/v1.md` — and `vision.md` Rule 3 Assessment)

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
- `about/heart-and-soul/v1.md:9` — `- browser-local priorities, saved places, and comparison state that produce explainable match context without a public account or backend API`
- `about/heart-and-soul/v1.md:20` — `- legal, financing, or document workflow automation`

### Current Text & Explicit Check of `about/heart-and-soul/vision.md` (Rule 3)

Verbatim from `about/heart-and-soul/vision.md` line 26 (`What This Project Is Not`) and lines 40–41 (`Non-Negotiable Rules`):

```markdown
- a substitute for legal, financing, or negotiation judgment
```

```markdown
3. Human responsibility stays with the human.
   The system automates data refresh, verification, and analysis, not negotiation, legal advice, financing advice, or final transaction execution.
```

#### Why `about/heart-and-soul/vision.md` Rule 3 Does **NOT** Require Amendment (With One Explicit Escalation Flag)

- **Recommended position: Keep `vision.md` Rule 3 completely unchanged.** Under Rule 3, the project must never give financing advice, determine borrower eligibility, or automate financing/loan workflows. A strictly client-side arithmetic lease-horizon filter (`youngest_buyer_age + remaining_lease >= 95` with the `<= 20`-year floor and intermediate pro-ration band) does **not** weaken Rule 3 **if and only if** all five hard guardrails hold:
  1. **Pure arithmetic over published `lease_end`:** It evaluates only deterministic lease-coverage thresholds against published remaining-lease years — zero income, MSR/TDSR, CPF OA balance, retirement-sum, or loan-amount calculation.
  2. **Effective-dated official rule citation & property-scope clarity:** Every UI surface using the filter cites *"MOM/MND/CPF Board remaining-lease rule (effective 10 May 2019)"*, clarifies CPF OA (HDB + private leasehold) vs HDB loan (HDB only) vs private bank lender rules, and discloses year-granularity approximation (`lease_end - asOfYear`) vs exact month-level assessment.
  3. **Three-band honesty (no false cliff):** Distinguishes (a) covers to age `>= 95`, (b) `> 20` years remaining but `< 95` coverage (**pro-rated** CPF/HDB LTV — NOT ineligible), (c) `<= 20` years remaining (no CPF OA / HDB loan floor), and (d) unknown lease.
  4. **Strict non-transmission & non-inversion URL privacy:** Youngest buyer age stays strictly in browser-local storage and MUST NEVER be transmitted to any server or encoded into shared URLs — neither directly (e.g., `?age=`) nor invertibly (e.g., translating the age filter into a shared `?lease=[95-age, null]` range that reveals the sender's age!). Note that unlike saved `places=` — where `web/src/ui/Frame.tsx:164` and `web/src/core/address.ts:44` allow opt-in `includePlaces: true` on share (only `web/src/core/shortlist.ts:49` strips `places=` unconditionally) — buyer age has **zero opt-in share path** and is unconditionally omitted from every shared link, accompanied by a recipient notice when an omitted browser-local age filter affected the shared view.
  5. **Explicit non-advice framing:** Displays adjacent non-advice copy (*"Informational lease-horizon filter only — not CPF, HDB loan, or financing eligibility advice; confirm actual limits with CPF Board, HDB, or your lender."*).
- **Explicit escalation flag for Step 2 / Step 3 review:** If independent reviewers or the owner judge that surfacing *any* CPF/HDB statutory threshold label inside the public explorer creates an unacceptable perception of financing advice under Rule 3 (or opens a slippery slope toward mortgage/stamp-duty calculators), **do NOT weaken Rule 3**. Instead, **reject this amendment** and rely solely on the neutral numeric remaining-lease filter (`by=lease`, already shipped in `f0dd7dd9`). Rule 3 should not be watered down to accommodate a convenience filter.

### Proposed Text (`about/heart-and-soul/v1.md`)

Narrow, rule-agnostic, present-tense replacement for `about/heart-and-soul/v1.md` lines 9 and 20 (mutable statutory constants such as the 20-year floor and age-95 formula stay in the downstream OpenSpec delta rather than constitutional doctrine; all other bullets in `about/heart-and-soul/v1.md` and all of `about/heart-and-soul/vision.md` remain unchanged):

In `## V1 Ships` (line 9):

```markdown
- browser-local priorities, saved places, comparison state, and strictly client-only informational remaining-lease horizon filters over published lease fields (citing effective-dated official rules, never transmitting or sharing personal age inputs, and framed explicitly as non-advice) that produce explainable research context without a public account or backend API
```

In `## V1 Explicitly Defers` (line 20):

```markdown
- legal, financing, mortgage, tax, or document workflow automation and eligibility or financing advice
```

---

## Motivation

- **[Observed]** Plain Remaining Lease mapping and numeric filtering (`by=lease`, derived from `home_index.homes.lease_end`) already shipped in commit `f0dd7dd9` (`web/src/core/evidence.ts:148`, `web/src/core/measures.ts:22`, `web/src/ui/Histogram.tsx`), letting visitors filter by a raw number of remaining lease years and separate Freehold/999-year homes from finite leases.
- **[Inferred]** Why a youngest-buyer-age-to-95 filter adds concrete Singapore buyer value beyond a raw numeric remaining-lease slider:
  - Under Singapore's 10 May 2019 CPF/HDB rule, the financing-relevant lease threshold is buyer-age-dependent (`95 - youngest_buyer_age`), not a fixed universal number (such as the obsolete pre-2019 60-year threshold).
  - A 32-year-old buyer and a 52-year-old buyer evaluating the exact same 58-year remaining-lease Queenstown HDB block face materially different regimes: `32 + 58 = 90` (pro-rated CPF/LTV band) vs `52 + 58 = 110` (covers to age `>= 95`, full VL ceiling subject to retirement sum and eligibility).
  - Visitors using only a raw remaining-lease range slider still have to mentally compute `95 - age`, easily forget the `<= 20`-year hard floor, or mistakenly treat `< 95` coverage as a binary "cannot use CPF" cliff instead of a pro-rated band.
- **[Observed / Unknown — Honest Policy-Drift & Precision Risks]**
  1. **Statutory policy-drift maintenance risk:** MOM, MND, CPF Board, and HDB revise housing-financing parameters periodically (for example, the HDB loan maximum LTV ceiling moved `90% -> 85% -> 80% -> 75%` between 2021 and August 2024). Embedding statutory policy labels in static client code creates a recurring maintenance obligation: if rules change and the static site is not updated, stale rule text becomes actively misleading (violating `vision.md` Rule 2). Any implementation therefore requires an effective-dated rule definition with a visible rule date (`effective 10 May 2019`) and a documented periodic verification check, and must avoid hardcoding transient percentages like LTV ratios inside filter pass/fail logic.
  2. **Year-granularity boundary approximation:** `home_index.homes.lease_end` stores an integer year, not a lease commencement month, and the browser should not ask for an exact date of birth. Integer `lease_end - asOfYear` can differ by up to ~11 months from CPF Board's exact month-level calculation, so borderline blocks (`age + remaining_lease` within `±1` year of `95` or `remaining_lease` near `20`) must carry an explicit boundary-approximation caveat.
  3. **Constitutional minimalism tension (key Adversarial Review test):** Because numeric `by=lease` filtering already exists (`f0dd7dd9`), Step 2 reviewers and the owner must honestly weigh whether saving buyers one subtraction (`95 - age`) plus showing the three statutory bands justifies adding statutory-rule semantics to V1 doctrine.

---

## Blast Radius

Full repository scan executed on 2026-12-27 across `about/legends-and-lore/`, `openspec/` (live non-archived files), and `.{claude,codex,gemini}/skills/` for `v1.md`, `Rule 3`/`rule 3`, `financing`, and `lease`/`lease_end`/`leasehold`.

*(Note: `.codex/skills/doctrine` and `.gemini/skills/doctrine` are symlinks to `.claude/skills/doctrine`; both mirrors are noted explicitly below.)*

| Artifact (file) | Matched citation / phrase | One-line impact judgment |
| --- | --- | --- |
| `about/legends-and-lore/rfcs/0001-system-runtime-topology.md` | `financing`, `rule 3` | **No impact:** Prohibits runtime roles from automating or claiming authority over financing advice; a client-only informational lease-horizon filter preserves this invariant verbatim. |
| `about/legends-and-lore/rfcs/0002-data-collection-and-normalization.md` | `v1.md` | **No impact:** Governs backend collection/normalization; `P7` adds zero collectors and consumes existing `lease_end`. |
| `about/legends-and-lore/rfcs/0003-static-public-publication-contract.md` | `financing`, `rule 3`, `v1.md` | **Minor sweep:** Note that browser-local personal age inputs used by informational lease-horizon filters stay strictly in the browser and never enter static artifacts or shared URLs (directly or invertibly). |
| `.claude/skills/doctrine/subskills/heart-and-soul/SKILL.md` *(mirrored by `.codex/skills/doctrine/...` and `.gemini/skills/doctrine/...`)* | `v1.md` | **No impact:** Points contributors to `about/heart-and-soul/v1.md` for V1 scope and deferrals without hardcoding the financing bullet. |
| `openspec/specs/property-map-data-products/spec.md` | `Remaining lease` | **No impact:** Already guarantees `lease_end` is derived from lease start and length at the revision date rather than past transaction text. |
| `openspec/specs/property-map-explorer/spec.md` (`REQ-property-map-explorer-005`) | `v1.md`, `remaining lease` | **Downstream OpenSpec delta (if adopted):** `REQ-property-map-explorer-005` already covers remaining-lease filtering; adding buyer-age-to-95 requires a dedicated OpenSpec delta specifying the 3-band display, effective-date citation, property/loan-scope clarity, and non-advice copy. |
| `openspec/specs/property-map-explorer/spec.md` (`REQ-property-map-explorer-013`) | `The address reproduces the view` | **Downstream OpenSpec delta (if adopted):** Introduces an explicit URL-reproducibility exception for personal age privacy — shared links MUST NOT serialize youngest buyer age directly (`?age=`) OR invertibly (e.g., `?lease=[95-age, null]`), and MUST show a recipient notice when an omitted browser-local age filter affected the shared view. |
| `openspec/specs/property-map-explorer/spec.md` (`REQ-property-map-explorer-014`) | `Existing browser data carries over` | **Downstream OpenSpec delta (if adopted):** Governs browser-local persistence of youngest buyer age across reloads without polluting the URL, with graceful degradation when browser storage is blocked or unreadable. |
| `openspec/specs/property-map-data-catalog/spec.md` | `v1.md` | **No impact:** `Source:` citations to `v1.md #Success Criteria` remain valid. |
| `openspec/specs/property-map-responsiveness/spec.md` | `v1.md` | **No impact:** Grounding reference to `v1.md` remains valid; any client filter must keep `shell <= 100 KiB`. |
| `openspec/specs/housing-price-research/spec.md` | `v1.md`, `financing` | **No impact:** `housing-price-research` forbids financing advice, which remains fully preserved; historical 2026-07-11 amendment doc is archived and not retroactively edited. |
| `openspec/specs/decision-intelligence-sources/spec.md` | `financing` | **Review alignment:** Articulates the pattern of effective-dated official rules + browser-local non-authoritative inputs excluding financing advice; this amendment explicitly limits V1 admission strictly to arithmetic lease-horizon filtering (NOT BSD/ABSD or mortgage payment calculators, which remain deferred). |
| `openspec/changes/archive/2026-12-27-{rebuild-property-map-v2,v2-feature-enhancements}/` | `financing`, `lease` | **No impact (archived historical changes):** Historical records only; `v2-feature-enhancements` rejects mortgage/affordability calculators (`F12`, aligned with our deferral) and contains an obsolete pre-2019 "60-year financing threshold" reference superseded by the verified 10 May 2019 age-to-95 rule documented here. |
| `openspec/specs/accessibility-heatmap-weight-profiles/spec.md` | `lease` | **No impact:** Defines lease-normalized sale PSF scoring (`value_for_money`), independent of buyer-age filtering. |
| `openspec/specs/price-forecasting/spec.md` | `Lease Decay` | **No impact:** Research baseline for Bala's Curve lease decay, distinct from CPF/HDB age-to-95 thresholds. |
| `openspec/specs/transaction-data/spec.md` | `lease` | **No impact:** Preserves raw tenure and lease metadata from URA/HDB ingestion; unchanged by client-side filtering. |

---

## Step 2 Independent Review Status

- **Round 1 & Round 2 independent Coherence + Adversarial review (`33532db3`):** Round 1 returned `REVISE` on draft precision; both Round 1 draft findings were incorporated and verified **`CLEAN`** in Round 2 (`6a94c437`):
  1. Corrected exact line citations (`vision.md:38-39`, `web/src/core/evidence.ts:148`, `web/src/core/measures.ts:22`) and separated the 10 May 2019 MOM/MND/CPF Board framework from the August 2024 `75%` HDB loan LTV ceiling and HDB-vs-private/bank-loan scope boundaries.
  2. Tightened proposed `v1.md:9` to rule-agnostic constitutional language (removing mutable statutory constants like `"20-year-floor"`), corrected the `places=` URL-sharing analogy (`Frame.tsx:164` / `address.ts:44` vs `shortlist.ts:49`), and added `REQ-property-map-explorer-013` and `REQ-property-map-explorer-014` to the blast radius with the non-inversion privacy invariant.
- **Unvarnished Step 2 Adversarial Recommendation for Step 3 Owner Decision (`33532db3`):** The independent adversarial reviewer recommends **`REJECT`** (tail wagging the dog): numeric remaining-lease mapping and filtering (`by=lease`) already shipped in `f0dd7dd9`, so adding buyer-age-to-95 bends V1 doctrine for one arithmetic convenience helper while introducing recurring statutory policy-drift maintenance, year-granularity boundary error, and a URL-reproducibility exception. The owner should decide whether that narrow convenience justifies amending `v1.md`.

---

## Next Steps (Doctrine Amendment Procedure)

1. **Step 2 Round 2 Check:** Independent reviewer confirms Findings #4–#5 are closed cleanly.
2. **Step 3 — Owner Adoption Decision:** Present this revised proposal, Step 2 review findings (including the adversarial `REJECT` recommendation), and blast radius to the owner for **Adopt**, **Rework**, or **Reject**.
3. **Step 4 — Same-Session Downstream Sweep (only if adopted):** Edit `about/heart-and-soul/v1.md` in place in present tense (leaving `about/heart-and-soul/vision.md` Rule 3 intact), update `RFC 0003` with the browser-local age non-sharing / non-inversion rule, run `scripts/spec_trace_check.py . --strict` and `scripts/check_project_shape.py .`, and only then open a dedicated OpenSpec change updating `property-map-explorer` (`005`, `013`, `014`) before editing `web/`.
