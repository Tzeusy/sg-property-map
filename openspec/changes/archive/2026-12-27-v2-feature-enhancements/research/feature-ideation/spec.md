# V2 Feature Ideation: High-Value Features for SG House Hunters

> **Non-normative historical research.** F01-F20 are evidence and discarded or
> reframed ideas, not a roadmap, specification, priority order, or approval to
> implement. The authoritative retain/reframe/reject classification and
> separate-change gate are in the [package proposal](../../proposal.md).

## Context

This document records the original brainstorm and ranking for features intended to help someone research property in Singapore. Each feature was assessed through the lens of Singapore-specific lease structures, government regulations, market dynamics, and buyer/renter decision frameworks.

At the time, the private/operator system provided multi-portal collection, cross-portal deduplication, PSF scoring, requirement matching, delta detection, Telegram alerts, and a React PWA. Those facts do not define the current anonymous public product. Listing-first candidates below are retained only so their evidence and failure modes are not lost.

---

## Feature Candidates

### F01: Lease Decay Valuation Model

**Problem:** Singapore's property market is dominated by 99-year leasehold condos. Lease decay is the single largest hidden risk for buyers -- a condo with 60 years remaining is worth dramatically less per square foot than one with 95 years remaining, even if they are physically identical and in the same location. Current PSF comparisons in V1 do not account for remaining lease, making cross-development comparisons misleading.

**SG-specific context:** Bala's Curve (the industry standard lease decay model) describes five phases: initial stability (99-95 years, minimal depreciation), slow decay (95-85 years, 2-3% annually), moderate decay (85-65 years, 5-8% annually), rapid decay (65-30 years, 10%+ per year), terminal phase (under 30 years, value collapses to 20-30% of freehold equivalent). Banks impose tighter LTV limits when the remaining lease falls below 60 years, and loans become nearly impossible below 30 years.

**What it does:**
- Compute "lease-adjusted PSF" for every buy listing by normalizing to a common remaining-lease baseline (e.g., 99-year equivalent)
- Show remaining lease years prominently on map pins and listing cards
- Color-code or badge listings approaching the critical 60-year financing threshold
- Provide a lease decay projection chart per listing: "If you hold for 10/15/20 years, your remaining lease and estimated value will be..."
- Compare freehold vs leasehold developments on a lease-adjusted basis

**Data sources:** URA REALIS (lease commencement dates are public), condo TOP (Temporary Occupation Permit) year from shortlist registry, OneMap planning data.

**User impact:** Very High -- prevents potentially catastrophic buying decisions where a "cheap" unit is cheap only because the lease is short. This is the single most common mistake foreign buyers and first-time buyers make in Singapore.

**Implementation effort:** Medium -- the math is straightforward (Bala's Curve is well-documented), but requires enriching the listing model with lease commencement date and tenure type (freehold/999-year/99-year), sourcing that data per development, and adding lease-adjusted PSF as a parallel scoring dimension.

**Priority score:** 9/10

---

### F02: ABSD / Stamp Duty Calculator

**Problem:** Singapore's Additional Buyer's Stamp Duty (ABSD) adds 0-60% to the purchase price depending on buyer profile (citizen vs PR vs foreigner, number of existing properties). TDSR (Total Debt Servicing Ratio) caps mortgage at 55% of gross income. These costs are invisible in listing prices but dramatically change the true cost of acquisition. A unit listed at $1.5M might cost a PR second-property buyer $1.95M after ABSD.

**SG-specific context:** Current ABSD rates (effective July 2025): Citizens 0%/20%/30% (1st/2nd/3rd+), PRs 5%/30%/35%, Foreigners 60%. SSD (Seller's Stamp Duty) applies if sold within 4 years, at rates of 12%/8%/4%/4% for years 1-4. BSD (Buyer's Stamp Duty) is tiered: 1%/2%/3%/4%/5%/6% on progressive price bands.

**What it does:**
- Allow user to set their buyer profile (citizen/PR/foreigner, number of existing properties, monthly income)
- For every buy listing, compute and display: BSD, ABSD, total stamp duty, estimated monthly mortgage payment, TDSR headroom
- Show "all-in cost" (purchase price + stamp duties + legal fees) alongside the listing price
- Flag listings that would breach the user's TDSR limit at current interest rates
- Compute break-even holding period (factoring SSD if selling within 4 years)

**Data sources:** MAS (Monetary Authority of Singapore) published rates, user profile input, current mortgage benchmark rates (SORA + spread).

**User impact:** Very High -- every serious buyer in Singapore must do these calculations. Having them integrated into listing comparison saves hours and prevents nasty surprises at point of purchase.

**Implementation effort:** Low-Medium -- the calculation logic is deterministic (lookup tables + arithmetic). The main work is UI integration (adding a "buyer profile" to the user/requirement model and rendering cost breakdowns on listing detail views).

**Priority score:** 9/10

---

### F03: Rental Yield vs Buy Calculator

**Problem:** Many SG property searches involve a rent-or-buy decision, or an investment decision where rental yield is the key metric. V1 computes rental PSF but does not connect rental data with purchase prices for the same development to compute gross/net rental yield.

**SG-specific context:** Singapore gross rental yields for CBD condos typically range 3-4.5%. Net yield (after property tax, maintenance, agent fees, vacancy) is 1.5-2.5%. Investors compare this against Singapore savings bonds (2-3%), REITs (5-7%), and CPF SA (4%). The rent-vs-buy crossover depends heavily on ABSD (which effectively penalizes buying for investment) and interest rates.

**What it does:**
- For developments where both rental and buy listings exist, compute gross rental yield: (annual rent / purchase price) as a percentage
- Show development-level yield statistics: median yield, yield range, number of data points
- Rent-vs-buy comparison tool: given a purchase price, stamp duties, mortgage rate, and expected rental income, compute whether buying + renting out is positive-carry or negative-carry
- Historical yield trend per development (using URA transaction + rental data)

**Data sources:** V1 already collects both rental and buy listings. URA provides historical rental and transaction data. The system just needs to cross-reference them per development.

**User impact:** High -- directly answers the #1 investor question ("Is this a good rental investment?") and the #1 upgrader question ("Should I rent or buy?").

**Implementation effort:** Medium -- requires joining rental and buy datasets per development, handling the case where only one type exists, and building a comparison UI. The Analyst agent would gain a new "yield computation" step.

**Priority score:** 8/10

---

### F04: En Bloc Potential Scoring

**Problem:** En bloc (collective sale) is a uniquely Singaporean phenomenon where all owners in a development agree to sell to a developer, often at a significant premium. Properties with high en bloc potential can be worth 20-40% more than their market value if a successful sale occurs. Conversely, failed en bloc attempts create uncertainty and price depression.

**SG-specific context:** Key en bloc potential factors: (1) Plot ratio differential -- if the current development is underbuilt relative to the URA Master Plan's allowed plot ratio, a developer can build more units, making the land more valuable. (2) Remaining lease -- freehold/999-year sites are more attractive; short-lease sites require expensive lease top-up. (3) Development age -- older buildings (20+ years) are more likely candidates. (4) Unit count -- smaller developments (under 200 units) are easier to achieve 80% consensus. (5) Land price trends in the district. (6) Recent en bloc activity nearby.

**What it does:**
- Compute an en bloc potential score for each development based on: tenure, age, plot ratio utilization vs Master Plan allowance, site area, unit count, district land value trends
- Flag developments with active or recent en bloc attempts
- Show "en bloc premium estimate": if this development went en bloc, what might each unit receive vs current market value?
- Alert users when a tracked development enters the collective sale process

**Data sources:** URA Master Plan (plot ratio allocations are public), URA REALIS (land transaction data), STRATA records (unit counts, share values), news feeds (en bloc announcements).

**User impact:** High for investors and speculators, moderate for renters (en bloc can force tenants out). Very SG-specific and not available on any major portal as an integrated score.

**Implementation effort:** High -- requires sourcing and maintaining Master Plan plot ratio data, computing utilization ratios, tracking en bloc news. The scoring model involves several judgment calls. However, even a simplified version (tenure + age + size heuristic) would be valuable.

**Priority score:** 7/10

---

### F05: Neighborhood Amenity & Accessibility Scoring

**Problem:** SG property decisions are heavily influenced by proximity to MRT stations, schools (especially primary schools for ballot priority), hawker centres, supermarkets, clinics, and the buyer's workplace. V1 shows map pins but does not compute or display proximity to any amenities.

**SG-specific context:** Primary school registration in Singapore uses a distance-based priority system: living within 1km of a target school gives Phase 2B/2C ballot priority. This single factor drives millions of dollars in property premiums. MRT proximity commands a 10-15% price premium. The Thomson-East Coast Line and Cross Island Line extensions (2025-2032) are creating new accessibility corridors. Hawker centres and wet markets are culturally important amenities that influence livability scores.

**What it does:**
- For each listing, compute and display walking distance (not straight-line) to: nearest MRT station(s), target school(s) specified by user, nearest hawker centre, nearest supermarket/mall, user's workplace (if specified)
- Show 1km radius overlay on the map for school proximity analysis
- Compute a composite "accessibility score" weighting MRT distance, amenity density, and walkability
- Highlight upcoming MRT stations (under construction) that will improve accessibility within 1-3 years
- Support "commute time to workplace" using OneMap routing API

**Data sources:** OneMap API (has endpoints for nearby transportation, POI search, routing), data.gov.sg (school locations, hawker centres), user-specified workplace coordinates.

**User impact:** Very High -- proximity data is the #1 thing house hunters manually research on Google Maps after finding a listing. Automating this saves significant time and enables systematic comparison.

**Implementation effort:** Medium -- OneMap already provides the data and routing APIs. The V1 system already integrates with OneMap for geocoding. Main work is batch-computing proximity metrics, caching results, and building the UI overlays.

**Priority score:** 9/10

---

### F06: Government Land Sales (GLS) & Upcoming Supply Pipeline

**Problem:** New condo supply directly affects resale/rental prices in surrounding areas. A GLS site awarded near a tracked development can depress prices for 3-5 years (construction period supply overhang) or boost them (area gentrification). Buyers and investors need forward-looking supply data, not just current listings.

**SG-specific context:** URA publishes the Government Land Sales programme twice yearly (confirmed and reserve lists). Each site specifies location, tenure, maximum GFA, estimated unit yield, and tender timeline. BTO (Build-To-Order HDB) and EC (Executive Condominium) launches in nearby areas also affect private condo demand -- ECs in particular compete directly with mass-market private condos once they reach their 10-year privatization mark.

**What it does:**
- Ingest and display GLS confirmed/reserve list sites on the map, near tracked developments
- Show estimated unit yield and expected TOP date for each GLS site
- Compute "supply impact score" for each development: how much new supply is coming within a 1km/2km radius over the next 3-5 years?
- Track upcoming BTO and EC launches and their potential impact on demand for private condos in the same area
- Alert users when a new GLS site is announced near their tracked developments

**Data sources:** URA GLS programme (published on ura.gov.sg, structured data available), HDB BTO launch schedule, EC launch calendar. All publicly available.

**User impact:** High -- supply pipeline is a critical factor in investment timing that most retail buyers ignore. Professional investors track this carefully.

**Implementation effort:** Medium-High -- GLS data is published in PDF/HTML format requiring parsing, and the impact modeling involves assumptions about timing and absorption rates. A simplified version (just showing nearby GLS sites on the map with unit counts) would be much easier.

**Priority score:** 7/10

---

### F07: Conversational Property Search (LLM Agent)

**Problem:** V1 requires users to set up structured requirements (development list, budget, bedrooms, property type) and browse results. Users often have fuzzy, evolving preferences: "I want something walkable to Raffles Place, 2BR with study, under $5k/month, preferably high floor with sea view." Translating this into structured filters is tedious.

**SG-specific context:** SG property jargon includes terms like "D1/D2" (districts), "CCR/RCR/OCR" (core central/rest of central/outside central region), "resale levy," "MOP" (minimum occupancy period), "MCST" (management fee). A useful conversational agent must understand these terms and map them to data fields.

**What it does:**
- Natural language query interface via Telegram and web: "show me 2BR units near Tanjong Pagar MRT under $4k rent with pool and gym"
- LLM parses intent, maps to requirement filters and ad-hoc queries
- Supports follow-up refinement: "also include One Bernam," "what about buying instead of renting?"
- Agent explains its reasoning: "I found 12 rental listings across 3 developments near Tanjong Pagar MRT. The median rent is $4,200/month. Here are the 4 that are under your $4k budget..."
- Multi-step reasoning: search -> compare -> score -> recommend with narrative explanation

**Data sources:** All V1 data, plus the LLM's knowledge of SG property terminology and geography.

**User impact:** Very High -- dramatically lowers the barrier to entry and enables exploratory search that structured filters cannot support.

**Implementation effort:** High -- the LangGraph orchestration layer is already in V1, but wiring it to handle freeform queries, maintain conversation context, and generate coherent natural-language responses requires significant prompt engineering, tool definitions, and testing.

**Priority score:** 8/10

---

### F08: Price Trend Forecasting

**Problem:** V1 scores listings against the current rolling median benchmark but does not project where prices are heading. A listing that is 10% below today's benchmark might be a poor deal if the benchmark is falling (market correction) or an excellent deal if the benchmark is rising (development appreciating).

**SG-specific context:** SG property prices move in well-documented cycles, influenced by cooling measures, interest rates, government land supply, and macroeconomic conditions. The URA Private Residential Property Price Index (PPI) is published quarterly. Micro-level trends per development can diverge significantly from the macro index.

**What it does:**
- Compute rolling PSF trend (3-month, 6-month, 12-month) per development using listing history and URA transaction data
- Show trend direction (rising/stable/falling) with magnitude as a badge on each development
- Plot historical PSF trend chart per development with annotated events (cooling measures, new MRT station, nearby GLS award)
- Project short-term trend (next 3-6 months) using simple statistical models (linear regression, exponential smoothing) on the development's historical PSF series
- Flag divergences: "Marina One rental PSF is falling 5% while the CBD average is rising 2% -- investigate"

**Data sources:** V1 listing history (already stored per run), URA transaction data (already integrated), URA PPI (publicly available quarterly).

**User impact:** High -- trend context transforms PSF scores from static snapshots into forward-looking intelligence. Even simple trend arrows (up/down/flat) add significant value.

**Implementation effort:** Medium -- the data is already in V1. Simple trend computation (rolling averages, percentage change) is straightforward. ML-based forecasting would be higher effort but is not needed for the initial version.

**Priority score:** 7/10

---

### F09: Comparative Market Analysis (CMA) Reports

**Problem:** When a user shortlists 3-5 listings, they need to compare them systematically across multiple dimensions -- not just PSF, but size, layout, floor level, facing, age, facilities, lease remaining, proximity to amenities, and value trajectory. V1 shows listings side-by-side in a table, but does not generate narrative insights or highlight trade-offs.

**SG-specific context:** Professional property agents in Singapore provide CMA reports as a key value-add. These reports compare a target unit against recent transactions for similar units in the same and nearby developments. Automating this for the user's shortlisted units democratizes a service that currently requires paying an agent.

**What it does:**
- One-click "Compare" action on 2-5 shortlisted listings
- Generate an AI-written comparison report covering: PSF value, lease-adjusted value, size efficiency, location/accessibility, facility quality, price trend, and a summary recommendation
- Include supporting data: recent comparable transactions, development-level statistics, neighborhood scores
- Exportable as PDF or shareable link
- Periodic auto-comparison of user's shortlisted listings with narrative changes summary ("Since your last comparison, Unit 12-05 at One Shenton had a price drop of 3%")

**Data sources:** V1 listing data, URA transactions, amenity scores (from F05), lease data (from F01).

**User impact:** High -- directly supports the decision-making moment. This is the feature that converts the system from a "search tool" to a "decision assistant."

**Implementation effort:** Medium-High -- requires orchestrating multiple data sources into a coherent prompt, generating well-structured reports, and handling edge cases (missing data, incomparable units). LLM integration is already in V1 via LiteLLM.

**Priority score:** 7/10

---

### F10: Condo Facilities & Quality Comparison

**Problem:** Two condos with identical PSF can have vastly different living experiences based on facilities (pool, gym, tennis court, function room, BBQ, concierge, EV charging), maintenance fees (MCST), security level, and building quality. V1 does not track or compare facilities.

**SG-specific context:** SG condo facilities vary enormously. A $4/psf rental at a full-facility condo (pool, gym, tennis, function room, 24h concierge, shuttle to MRT) with $400/month MCST is very different from $4/psf at a boutique condo with minimal facilities and $200/month MCST. Facilities also affect rental attractiveness for investment properties.

**What it does:**
- Maintain a facilities registry per development: pool, gym, tennis, function room, BBQ, playground, concierge, shuttle, EV charging, co-working space, etc.
- Display MCST (maintenance) fees per development where available
- Allow filtering by facility requirements: "must have pool and gym"
- Compute a "facility density" score (number of facilities / total units) for comparison
- Show facilities comparison table in CMA reports

**Data sources:** Portal listing descriptions (facilities are often mentioned), development websites, manually curated for shortlisted developments. This could be LLM-extracted from listing text.

**User impact:** Medium-High -- facilities are a real differentiator, especially for renters and families. However, the data is less structured and harder to source systematically.

**Implementation effort:** Medium -- the hardest part is sourcing reliable facility data. An LLM could extract facilities from listing descriptions with moderate accuracy. A curated registry for the target shortlist developments would be manageable.

**Priority score:** 6/10

---

### F11: School Proximity & Ballot Priority Analyzer

**Problem:** For families with or planning children, primary school proximity is often the single most important factor in a property purchase. Singapore's primary school registration system (Phase 2B/2C) gives ballot priority to families living within 1km of the school. The 1km boundary creates sharp price discontinuities.

**SG-specific context:** MOE (Ministry of Education) publishes school locations and historical ballot results. Some schools are massively oversubscribed (e.g., Nanyang Primary, Raffles Girls Primary, Henry Park Primary). Living within 1km of a popular school can add $100-200K to a property's value. The 1km is measured as straight-line distance from the school to the applicant's home, not walking distance.

**What it does:**
- Allow user to specify target schools (or auto-suggest popular schools near tracked developments)
- For each listing, compute straight-line distance to target school(s) and flag whether it falls within the 1km priority zone
- Show 1km radius circles on the map centered on target schools
- Display historical ballot statistics for the target school: how oversubscribed is Phase 2B/2C?
- Rank listings by school proximity: "3 of your shortlisted listings are within 1km of Cantonment Primary"

**Data sources:** MOE school directory (public, available on data.gov.sg), V1 listing coordinates, OneMap for distance calculations.

**User impact:** Very High for families, negligible for singles/investors without children. Given the SG demographic (many family buyers), this is broadly valuable.

**Implementation effort:** Low-Medium -- school locations are publicly available, distance calculation is simple geometry, and the map overlay is straightforward with Leaflet. The main complexity is UX for specifying target schools and displaying the analysis.

**Priority score:** 8/10

---

### F12: Mortgage & Affordability Calculator

**Problem:** Beyond ABSD (covered in F02), buyers need to understand monthly mortgage payments, CPF usage eligibility, and cash-vs-CPF split. The Singapore system is uniquely complex: CPF Ordinary Account can be used for property purchases but with withdrawal limits tied to the Valuation Limit (VL) and subject to accrued interest repayment on sale.

**SG-specific context:** CPF housing rules: can use CPF OA for private property purchase up to Valuation Limit, but must refund accrued interest (2.5% p.a.) when selling. LTV limit is 75% for bank loans, 55% for second loan. TDSR 55% cap. MSR (Mortgage Servicing Ratio) 30% cap for HDB/EC. Current SORA benchmark ~3.5%. Banks typically add 0.75-1.5% spread.

**What it does:**
- For each buy listing, compute: estimated monthly mortgage payment at current rates, minimum downpayment (cash + CPF split), estimated CPF OA needed, TDSR/MSR compliance check
- Allow user to input their financial profile: income, existing loans, CPF OA balance
- Show "can I afford this?" traffic light per listing
- Model different scenarios: 25 vs 30 year tenure, interest rate sensitivity (what if rates rise to 5%?)
- Compute total cost of ownership over a holding period: mortgage + stamp duties + MCST + property tax - rental income (if applicable)

**Data sources:** User financial profile input, listing prices, current SORA rates (from MAS), CPF rules (deterministic lookup tables).

**User impact:** High -- affordability analysis is the most common calculation property buyers do, and getting it wrong has severe consequences. Integrating it into listing comparison eliminates the need for external calculators.

**Implementation effort:** Medium -- the calculations are deterministic but numerous (many edge cases in CPF rules, different rules for HDB vs private, first-time vs second-time buyer). A simplified version covering the most common cases would be achievable.

**Priority score:** 7/10

---

### F13: Portfolio Tracker & Net Worth Impact

**Problem:** Users who already own or rent property need to understand how a new purchase or rental fits into their overall financial picture. What happens to their ABSD exposure, TDSR headroom, and CPF position if they buy this unit?

**SG-specific context:** Singaporeans often own one HDB plus one or more private properties. ABSD is cumulative: buying a second property triggers 20% ABSD for citizens. Understanding the financial cascade of a purchase requires modeling the entire portfolio, not just the individual listing.

**What it does:**
- Allow users to register their current property portfolio (owned HDB, owned condos, rented properties)
- Track estimated market value of owned properties using URA transaction data and current listing benchmarks
- Model the financial impact of a new purchase: additional ABSD, total stamp duties, revised TDSR, cash/CPF deployment
- Show "what if I sell my HDB first?" scenario analysis (eliminates ABSD for second property)
- Track rental income and expenses for investment properties

**Data sources:** User-input portfolio data, V1 listing and transaction data for current valuation estimates.

**User impact:** High for property owners considering upgrades or investments. This moves the system from "listing search" to "property wealth management."

**Implementation effort:** High -- requires a new data model for portfolios, financial modeling with many regulatory edge cases, and a dedicated UI. The regulatory rules are complex and change periodically.

**Priority score:** 6/10

---

### F14: Proactive Market Intelligence Alerts

**Problem:** V1 sends alerts for deal-threshold listings and price drops. But SG property buyers also care about macro events: cooling measure changes, interest rate movements, nearby en bloc announcements, GLS tender results, new MRT station openings, URA Master Plan amendments. These events are currently not tracked.

**SG-specific context:** Singapore's property market is heavily policy-driven. A single cooling measure change (like the July 2025 ABSD increase) can shift market dynamics overnight. URA Master Plan reviews happen every 5 years and can rezone areas, dramatically affecting property values.

**What it does:**
- Monitor key sources for market-moving events: MAS (interest rates), URA (GLS results, Master Plan updates), government gazettes (cooling measures), news feeds (en bloc announcements)
- Classify events by impact area (geographic, property type, buyer profile)
- Send targeted alerts to users whose requirements or portfolio would be affected
- Generate event impact summaries: "New GLS site at Marina South with 800 units -- estimated 5-8% increase in nearby supply. This may affect your Marina One requirement."

**Data sources:** Government publications (structured data where available, LLM-parsed summaries for news), RSS feeds, curated source list.

**User impact:** High -- being first to know about market-moving events is extremely valuable. This differentiates the system from passive listing aggregators.

**Implementation effort:** High -- requires building and maintaining a news/event monitoring pipeline, classification system, and impact modeling. However, a simplified version (curated RSS feeds + keyword alerts) would be much lower effort.

**Priority score:** 6/10

---

### F15: Multi-Property-Type Support (HDB Resale, EC, Landed)

**Problem:** V1 focuses exclusively on private condos in the CBD. Many SG property searches span multiple property types: comparing private condos vs resale ECs vs HDB resale flats in different locations, each with different rules, pricing dynamics, and eligibility criteria.

**SG-specific context:** Singapore's housing market has strict segmentation: HDB (public housing, 80% of population), EC (hybrid public-private), private condo, and landed. Each has different purchase eligibility rules, financing rules (HDB loan vs bank loan), and price dynamics. A comprehensive property search tool must at least acknowledge these segments.

**What it does:**
- Add HDB resale portal as a data source (data.gov.sg publishes all HDB resale transactions)
- Support EC listing collection from existing portals
- Compute PSF and scoring for each property type using appropriate benchmarks (HDB resale median by town, EC resale median, private condo median)
- Cross-type comparison: "For your budget of $1.5M, here is what you can get in each segment: HDB 5-room in Queenstown, EC in Sengkang, 2BR condo in CBD"
- Handle property-type-specific rules in the affordability calculator (HDB loan 75% LTV at 2.6%, bank loan 75% LTV at SORA+spread)

**Data sources:** data.gov.sg (HDB resale transactions), existing portals (already list ECs and HDBs alongside private condos).

**User impact:** High -- many buyers do cross-segment comparison as part of their search. Currently this requires visiting different portals and manually comparing.

**Implementation effort:** High -- HDB and EC have fundamentally different data structures, rules, and pricing dynamics. The data model, scoring, and UI all need property-type-aware logic. However, HDB resale data from data.gov.sg is clean and well-structured, making ingestion straightforward.

**Priority score:** 6/10

---

### F16: Preference Learning & Personalized Ranking

**Problem:** V1 ranks listings by PSF deal score, which is purely quantitative. Users have qualitative preferences (floor level, facing, view, specific blocks, furnishing) that are not captured in structured fields. Over time, a user's shortlist/ignore/bookmark actions reveal these latent preferences.

**SG-specific context:** In SG condos, the same development can have units with vastly different desirability: sea-facing vs road-facing, high floor vs low floor, near pool vs far from pool, stack facing MRT tracks (noise) vs stack facing park. These factors command 5-20% price premiums but are rarely structured in listing data.

**What it does:**
- Track user actions (shortlist, ignore, click, dwell time) as implicit feedback signals
- Build a per-user preference profile using embedding-based similarity: "This user tends to prefer high-floor units in larger developments with pool views"
- Re-rank listings within each requirement using a blend of deal score and preference score
- Explain preferences: "Ranked higher because you tend to prefer units above 20th floor in developments with full facilities"
- Allow explicit preference input: "I prefer sea-facing units," "I avoid units near MRT tracks"

**Data sources:** User interaction data (new), listing attributes (V1), development metadata (new).

**User impact:** Medium-High -- personalized ranking improves relevance, but the cold-start problem means it only helps after the user has interacted with enough listings.

**Implementation effort:** High -- requires an interaction tracking pipeline, embedding model for listings, preference inference logic, and blended ranking. Also raises data privacy considerations.

**Priority score:** 5/10

---

### F17: Shareable Market Snapshot Reports

**Problem:** Users often discuss property decisions with family, financial advisors, or friends. Currently, sharing a listing comparison or market analysis requires screenshots or manual copy-paste.

**SG-specific context:** Property decisions in SG are often family decisions (parents contributing to downpayment, spouse weighing in). Having a professional, shareable report increases trust and facilitates discussion.

**What it does:**
- Generate shareable links for: current market snapshot for a development, comparison of shortlisted listings, deal analysis with supporting data
- Reports render as read-only web pages with the same styling as the PWA
- Optional PDF export for offline sharing
- Reports include a "generated at" timestamp and data freshness indicator
- Reports do not expose the user's personal preferences or financial profile

**Data sources:** V1 data, rendered through existing frontend components.

**User impact:** Medium -- useful for collaboration but not core to the search workflow.

**Implementation effort:** Low-Medium -- mostly frontend work (render existing components as read-only shareable pages) plus a simple link-generation backend.

**Priority score:** 5/10

---

### F18: Push Notifications (Web Push)

**Problem:** V1 delivers alerts exclusively via Telegram, requiring users to have Telegram installed and configured. Some users prefer browser-based notifications or want alerts even when the Telegram bot is not running.

**SG-specific context:** Not specifically SG-related, but Telegram is widely used in SG. However, not all users want to set up a bot. Web push provides an alternative channel.

**What it does:**
- Implement Service Worker-based web push notifications in the PWA
- Users can opt in to push notifications for: deal alerts, price drops, market events
- Push notifications deep-link to the relevant listing or report in the PWA
- Notifications respect the same per-requirement alert configuration as Telegram

**Data sources:** Same alert pipeline as V1 Telegram alerts, with web push as an additional delivery channel.

**User impact:** Medium -- useful for users who do not use Telegram, but Telegram coverage is already broad in SG.

**Implementation effort:** Medium -- requires Service Worker setup, push notification API integration, subscription management, and a notification delivery service.

**Priority score:** 4/10

---

### F19: Geographic Expansion Beyond CBD

**Problem:** V1 is hardcoded to five CBD developments. Users searching in other popular areas (Queenstown, Bukit Timah, East Coast, Woodlands) cannot use the system.

**SG-specific context:** While CBD is the initial focus, property searches span all of Singapore. Popular non-CBD areas include: District 5 (Clementi, Bukit Timah -- school proximity), District 10 (Bukit Timah, Holland -- luxury), District 15 (East Coast -- lifestyle), District 19-20 (Serangoon, Hougang -- family), Punggol/Sengkang (new towns, younger demographics).

**What it does:**
- Allow users to add any development to their requirements (not just the five shortlisted ones)
- Support area-based search: "All condos in District 5" or "All condos within 1km of Clementi MRT"
- Auto-discover developments in a target area from portal search results
- Maintain canonical name registries per area (scale the existing shortlist.yaml approach)

**Data sources:** Same portals as V1, broader search queries. OneMap for area boundaries and district data.

**User impact:** Very High -- removes the most significant limitation of V1. Most users search across multiple areas.

**Implementation effort:** Medium -- the architecture already supports multiple developments per requirement. The main work is making the shortlist registry dynamic rather than hardcoded, and handling the data volume increase from broader searches.

**Priority score:** 8/10

---

### F20: Email Digest Delivery

**Problem:** Some users prefer receiving a daily or weekly email summary rather than real-time Telegram alerts. Email also serves as a permanent record of market activity.

**SG-specific context:** Corporate users searching for investment properties often prefer email over Telegram for documentation and archival purposes.

**What it does:**
- Send scheduled HTML email digests (daily or weekly, user-configurable)
- Email includes: new listings matched to requirements, price changes, deal highlights, market trend summary
- Rich HTML formatting with embedded charts and tables
- Unsubscribe / frequency management
- Complements (does not replace) Telegram alerts

**Data sources:** Same reporting pipeline as V1, with HTML email as an additional renderer.

**User impact:** Medium -- useful for a subset of users, but Telegram already covers real-time alerting well.

**Implementation effort:** Low-Medium -- the V1 Reporter agent already generates HTML summaries. Main work is email delivery infrastructure (SMTP integration, template design, subscription management).

**Priority score:** 4/10

---

## Historical Priority Ranking (Superseded)

The original ranking below is preserved as research provenance. It is not the
current backlog order and cannot select or authorize a candidate.

Features were ranked by (User Impact x SG Relevance) / Implementation Effort:

| Rank | ID  | Feature                              | Impact | Effort | SG Relevance | Priority |
|------|-----|--------------------------------------|--------|--------|--------------|----------|
| 1    | F01 | Lease Decay Valuation Model          | 10     | 5      | 10           | 9/10     |
| 2    | F02 | ABSD / Stamp Duty Calculator         | 10     | 3      | 10           | 9/10     |
| 3    | F05 | Neighborhood Amenity & Accessibility | 9      | 5      | 9            | 9/10     |
| 4    | F11 | School Proximity Analyzer            | 9      | 3      | 10           | 8/10     |
| 5    | F19 | Geographic Expansion Beyond CBD      | 9      | 5      | 8            | 8/10     |
| 6    | F03 | Rental Yield vs Buy Calculator       | 8      | 5      | 8            | 8/10     |
| 7    | F07 | Conversational Property Search       | 9      | 7      | 7            | 8/10     |
| 8    | F08 | Price Trend Forecasting              | 7      | 5      | 7            | 7/10     |
| 9    | F04 | En Bloc Potential Scoring            | 8      | 7      | 10           | 7/10     |
| 10   | F12 | Mortgage & Affordability Calculator  | 7      | 5      | 9            | 7/10     |
| 11   | F09 | Comparative Market Analysis Reports  | 7      | 6      | 7            | 7/10     |
| 12   | F06 | GLS & Supply Pipeline                | 7      | 6      | 9            | 7/10     |
| 13   | F10 | Condo Facilities Comparison          | 6      | 5      | 6            | 6/10     |
| 14   | F13 | Portfolio Tracker                    | 7      | 7      | 8            | 6/10     |
| 15   | F15 | Multi-Property-Type Support          | 7      | 7      | 8            | 6/10     |
| 16   | F14 | Proactive Market Intelligence        | 7      | 7      | 8            | 6/10     |
| 17   | F17 | Shareable Reports                    | 5      | 3      | 5            | 5/10     |
| 18   | F16 | Preference Learning                  | 6      | 8      | 5            | 5/10     |
| 19   | F18 | Push Notifications                   | 4      | 5      | 3            | 4/10     |
| 20   | F20 | Email Digest Delivery                | 4      | 3      | 3            | 4/10     |

---

## Historical Implementation Waves (Superseded)

These waves are preserved as ideation history only. They do not rank current
work, select candidates, or authorize implementation.

### Wave 1: "Know What You Are Buying" (Core Decision Support)

These features address the most dangerous knowledge gaps for SG property buyers and have the highest impact-to-effort ratio.

1. **F02: ABSD / Stamp Duty Calculator** -- Low effort, immediately useful, prevents costly surprises
2. **F01: Lease Decay Valuation Model** -- Medium effort, addresses the single biggest hidden risk in SG property
3. **F11: School Proximity Analyzer** -- Low effort, leverages existing OneMap integration, high value for families
4. **F19: Geographic Expansion** -- Medium effort, removes V1's biggest limitation

**Estimated total effort:** 4-6 weeks for a single developer.

### Wave 2: "Smarter Analysis" (Competitive Intelligence)

These features transform the system from a data aggregator into an analytical assistant.

5. **F05: Neighborhood Amenity Scoring** -- Builds on F11's OneMap integration, adds commute and walkability
6. **F03: Rental Yield Calculator** -- Cross-references existing rental and buy data
7. **F08: Price Trend Forecasting** -- Leverages V1's longitudinal listing history
8. **F12: Mortgage & Affordability Calculator** -- Pairs with F02 for complete financial picture

**Estimated total effort:** 6-8 weeks.

### Wave 3: "Intelligent Agent" (Autonomous Research)

These features require more complex infrastructure but deliver the vision of an AI property research assistant.

9. **F07: Conversational Search** -- LangGraph orchestration already in V1
10. **F09: Comparative Market Analysis** -- LLM-generated reports using data from Waves 1-2
11. **F04: En Bloc Potential Scoring** -- Requires new data sources but uniquely valuable
12. **F06: GLS & Supply Pipeline** -- Forward-looking supply analysis

**Estimated total effort:** 8-12 weeks.

### Wave 4: "Platform Features" (Breadth & Retention)

These features broaden the user base and increase engagement but are not core differentiators.

13. **F10: Condo Facilities Comparison**
14. **F13: Portfolio Tracker**
15. **F14: Proactive Market Intelligence**
16. **F15: Multi-Property-Type Support**
17. **F17: Shareable Reports**

**Estimated total effort:** 10-14 weeks.

### Deferred / Optional

18. **F16: Preference Learning** -- High effort, needs significant interaction data first
19. **F18: Push Notifications** -- Nice to have, Telegram covers most cases
20. **F20: Email Digest** -- Nice to have, low differentiation

---

## Data Source Summary

The following external data sources are referenced across the feature candidates:

| Source | Features | Access Method | Cost |
|--------|----------|---------------|------|
| URA REALIS | F01, F03, F04, F06, F08 | API / Web scrape | Subscription (basic data free) |
| URA Master Plan | F04, F06, F14 | ura.gov.sg (public) | Free |
| URA GLS Programme | F06, F14 | ura.gov.sg (PDF/HTML) | Free |
| OneMap API | F05, F11 | REST API (free, auth required) | Free |
| data.gov.sg | F11, F15 | REST API (open data) | Free |
| MOE School Directory | F11 | data.gov.sg | Free |
| MAS Statistics | F02, F12, F14 | REST API / CSV | Free |
| HDB Resale Portal | F15 | data.gov.sg | Free |
| Existing V1 Portals | All | Already integrated | Already integrated |

---

## Historical Architecture Sketch (Not Approved)

These notes record cross-candidate design assumptions from the listing-first
brainstorm. They are not accepted architecture. In particular, listing-model,
server-profile, report-delivery, and financial-engine proposals must not be reused
without the candidate disposition and dedicated-change gate in the package proposal.

1. **Listing model expansion:** Features F01, F04, F10, and F15 require adding fields to the listing and/or development model (tenure, lease_commencement, facilities, property_subtype). This should be planned as a single schema migration.

2. **Development registry:** Multiple features (F01, F04, F06, F10) need a richer development registry beyond the current shortlist.yaml. Consider a `developments` table with: canonical_name, aliases, address, coordinates, tenure, lease_commencement_year, top_year, total_units, plot_ratio, site_area, facilities, mcst_per_sqft.

3. **User profile model:** Features F02, F12, F13 require storing user financial/buyer profile information. This should be a separate model from the existing `users` table, with appropriate data sensitivity handling.

4. **Amenity/POI cache:** Features F05 and F11 will query OneMap frequently. A local cache of POI data (MRT stations, schools, hawker centres) with periodic refresh would reduce API load and improve response times.

5. **Report generation pipeline:** Features F09, F17, and F20 all involve generating formatted documents from listing data. A shared report generation service (templates + data + renderer) would avoid duplication.

6. **Financial calculation engine:** Features F02, F03, F12, and F13 all involve financial calculations with SG-specific rules. A shared `FinancialService` with methods for BSD, ABSD, SSD, TDSR, MSR, mortgage, CPF, and yield calculations would keep the logic centralized and testable.
