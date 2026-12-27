# Conversational Property Search UX Patterns

> **Non-normative historical research.** This survey is not a specification or
> approval for public live-listing search, alerts, scheduling, saved searches,
> or server-owned conversation state. The only in-scope reconsideration is
> grounded research Q&A and comparison over published evidence, through a
> separate signed-off change; see the [package proposal](../../proposal.md).

## Research Context

This document surveys how conversational AI was being applied to property search as of early 2026. It examines production systems (Redfin, Zillow, Homes.com, Realtor.com, MAIA Singapore, AskPropSG), identifies recurring query patterns and tool-use workflows, analyzes failure modes, and preserves patterns and anti-patterns that may be useful in a future doctrine-compatible research interface.

The intended audience is a future proposal author evaluating grounded conversational research. There is no approved `conversational-search` implementation in this package.

---

## 1. Industry Landscape

### 1.1 Major Implementations

| Platform | Launch | Approach | Technology |
|----------|--------|----------|------------|
| **Zillow ChatGPT App** | Oct 2025 | ChatGPT plugin with immersive pane (maps, listings, filters). Users invoke Zillow explicitly or implicitly within ChatGPT. | OpenAI ChatGPT Actions API |
| **Redfin Conversational Search** | Nov 2025 | Integrated conversational search bar on Redfin.com. Multi-turn dialogue with follow-up refinement. Multilingual. | Sierra AI platform (Bret Taylor, Clay Bavor) |
| **Redfin Ask** | Earlier 2025 | Per-listing Q&A. Users ask questions about a specific listing ("Does this house have air conditioning?"). LLM reads listing data and public records. | LLM + listing data + public records |
| **Homes.com Smart Search** | Oct 2025 | Natural language search bar. Accepts spoken or typed queries like "ranch-style house with a pool in Austin." Single-turn, not conversational. | Proprietary NLP |
| **Realtor.com AI Search** | Oct 2025 | Natural language with 300+ recognized terms. Analyzes listing photos to match queries. Learns from user behavior. | Proprietary NLP + computer vision |
| **MAIA (MOGUL.sg)** | Feb 2025 | Singapore-specific. Searches 100,000+ listings across PropertyGuru, 99.co, MOGUL.sg. Tinder-like swipe UI. Auto-schedules viewings via WhatsApp. Understands Singlish. | Google Vertex AI, Gemini models |
| **AskPropSG** | 2024-2025 | Singapore-specific. Answers regulatory and market questions. Sources from Straits Times, Business Times, HDB, IRAS, URA. Multilingual (EN, Malay, Mandarin, Tamil). | GPT-4 |

### 1.2 Key Trends

1. **Convergence on natural language entry points.** Every major portal now accepts free-text queries instead of (or alongside) structured filter dropdowns. The search bar is evolving from keyword-in to conversation-start.

2. **Multi-turn vs. single-turn.** Redfin is the only major platform offering true multi-turn conversational refinement. Zillow achieves multi-turn through ChatGPT's native conversation loop. Homes.com and Realtor.com are single-turn (natural language in, structured results out).

3. **Platform-native vs. ChatGPT offloading.** Zillow and Redfin both launched ChatGPT integrations in addition to their own in-app experiences. This dual-channel strategy captures users where they already are.

4. **Singapore-specific context matters.** MAIA handles Singlish and emoji-based responses. AskPropSG integrates local regulatory data (HDB rules, IRAS stamp duty, URA caveats). Any Singapore property conversational tool must handle local language, regulations, and geographic references.

---

## 2. User Query Taxonomy

Analysis of publicly documented query examples across all surveyed platforms reveals five primary query categories.

### 2.1 Discovery Queries (Search)

Users describe what they want and expect matching listings.

**Examples observed in production:**
- "Show me 2BR units near Tanjong Pagar under $4k with gym" (natural language filter)
- "Ranch-style house with a pool in Austin" (Homes.com)
- "$300k home in or near Baltimore County with a fireplace, wood floors, a cottage-like feel and at least three bedrooms" (Redfin)
- "2-bed condos in Arlington and Alexandria near metro stations" (Homes.com)
- "3-bedroom ranch with a pool in Austin under five years old" (Realtor.com)

**Key patterns:**
- Users mix structured attributes (bedrooms, price) with subjective qualities ("cottage-like feel," "modern kitchen")
- Multi-area queries are common ("Arlington and Alexandria")
- Proximity constraints are frequent ("near metro stations," "near my office")

### 2.2 Refinement Queries (Filter)

Users narrow results based on feedback from initial results.

**Examples observed in production:**
- "The kitchen should be more modern" (Redfin -- commenting on a suggested listing)
- "Try a broader search" (Redfin)
- "Relax on the number of bedrooms" (Redfin)
- "Show me something cheaper" (general pattern)
- "Only show units with a study" (Property Agent context)

**Key patterns:**
- Refinement is relative ("cheaper," "broader," "more modern") rather than absolute
- Users reference attributes of previously shown listings
- Users may want to relax or tighten specific constraints independently

### 2.3 Comparison Queries (Compare)

Users ask for side-by-side analysis of developments, listings, or areas.

**Examples observed in V1 Property Agent bot spec:**
- "Compare Marina One vs V on Shenton"
- "Which development has better PSF right now?"
- "How does One Bernam compare to One Shenton for 2BR rental?"

**Key patterns:**
- Users compare named entities (developments, neighborhoods)
- They want quantitative metrics (PSF, listing counts) and qualitative insight
- Comparison results should be structured (table or side-by-side) not prose-only

### 2.4 Factual Queries (Ask)

Users ask specific questions about a listing, development, or market.

**Examples from Redfin Ask and AskPropSG:**
- "Does this house have air conditioning?"
- "What do homes in this area typically sell for?"
- "Can I build an ADU?"
- "What is the stamp duty for a second property?"
- "What's the cheapest 2-bedroom at One Shenton?"
- "Show me today's best deals"

**Key patterns:**
- Some questions are answerable from listing data alone
- Some require external knowledge (regulations, zoning, market data)
- Users expect grounded answers, not speculation

### 2.5 Action Queries (Alert / Schedule / Save)

Users want to trigger an action, not just retrieve information.

**Examples:**
- "Alert me when a 2BR under $3.50 PSF appears at Marina One"
- "Save this search"
- "Schedule a viewing" (MAIA)
- "Run the pipeline now" (Property Agent /run command)

**Key patterns:**
- Action queries create persistent state (alerts, saved searches, appointments)
- They require confirmation before execution
- They blur the line between conversational and command interfaces

---

## 3. Tool-Use Workflow Patterns

### 3.1 The Core Loop: Search, Filter, Compare, Alert

The dominant workflow across all surveyed platforms follows a four-phase loop:

```
[1] SEARCH          [2] FILTER           [3] COMPARE         [4] ALERT
User describes  --> AI returns       --> User asks for    --> User sets up
what they want      matching results     side-by-side        ongoing monitoring
                    with summaries       analysis
     ^                                                          |
     |                                                          |
     +------ User refines / starts new search <-----------------+
```

**Phase 1 -- Search:** The LLM parses natural language into structured search parameters (location, price range, bedrooms, property type, amenities) and calls a listing search tool. This is the most common entry point.

**Phase 2 -- Filter:** After initial results, the user provides feedback. The LLM modifies the search parameters based on relative instructions ("cheaper," "bigger," "near MRT") and re-queries. This phase requires conversation memory.

**Phase 3 -- Compare:** The user selects two or more options and asks for comparison. The LLM calls comparison tools (PSF stats, listing counts, transaction history) and renders structured output.

**Phase 4 -- Alert:** The user likes the current search criteria enough to monitor them. The LLM calls an alert-creation tool with the finalized parameters. This creates a persistent requirement or alert rule.

### 3.2 Tool Decomposition for Property Agent V2

Based on the V1 bot tools and industry patterns, the following tool set covers the observed query taxonomy:

| Tool | Purpose | Maps to Query Type |
|------|---------|-------------------|
| `search_listings` | Full-text + structured search across listings | Discovery, Filter |
| `query_deals` | Retrieve scored deals for a requirement | Discovery, Factual |
| `compare_developments` | Side-by-side metrics for 2+ developments | Compare |
| `get_stats` | Per-development summary stats (median PSF, counts) | Factual |
| `get_transactions` | URA transaction history for a development | Factual, Compare |
| `get_listing_detail` | Full details for a single listing | Factual |
| `create_alert` | Set up a persistent alert rule | Alert |
| `create_requirement` | Create a new search requirement | Alert |
| `update_requirement` | Modify an existing requirement | Filter (persistent) |
| `get_user_profile` | Retrieve user preferences and saved locations | Context resolution |

### 3.3 Multi-Step Reasoning Chains

Complex user queries require the LLM to chain multiple tool calls. Examples:

**"What's the best deal near my office right now?"**
1. `get_user_profile` -- resolve "my office" to a lat/lon
2. `search_listings` -- filter by proximity to that location
3. `query_deals` -- score and rank results
4. Format and return top deals

**"How has PSF at Marina One changed over the last 3 months?"**
1. `get_transactions` -- fetch recent URA transactions for Marina One
2. `get_stats` -- get current listing-based PSF
3. Compute trend and format response

**"Compare One Shenton and V on Shenton for 2BR rental, then alert me if either drops below $4 PSF"**
1. `compare_developments` -- get comparison data
2. Format comparison response
3. `create_alert` -- create alert rule with PSF threshold
4. Confirm alert creation

---

## 4. Handling Ambiguous Location References in Singapore

### 4.1 The Problem

Singapore has unique location disambiguation challenges:

- **"Near my office"** -- requires a user profile with a saved work location.
- **"Near Tanjong Pagar"** -- could mean the MRT station, the general neighborhood, or the Tanjong Pagar Centre development.
- **"CBD area"** -- ambiguous boundary. Does it include Marina Bay? Shenton Way? Tanjong Pagar?
- **"Near an MRT"** -- which MRT line? How close is "near"? (500m walking? 1km straight-line?)
- **"Downtown"** -- colloquially could mean Orchard, CBD, or Marina Bay depending on the speaker.
- **Singlish shortcuts** -- "TP" for Tanjong Pagar, "MBS area" for Marina Bay Sands vicinity.

### 4.2 Resolution Strategy

A layered approach is recommended:

**Layer 1: User Profile Context**

Users should be able to save named locations in their profile:
- `home`: lat/lon and display name
- `office`: lat/lon and display name
- `custom_locations`: user-defined named points (e.g., "kid's school")

When the user says "near my office," the agent resolves it via `get_user_profile` before querying listings. If the location is not set, the agent asks: "I don't have your office location saved. Could you tell me the building name or postal code?"

**Layer 2: Singapore Place Name Registry**

Maintain a local registry mapping common Singapore references to geographic areas:

```
"CBD" -> polygon covering Raffles Place, Shenton Way, Tanjong Pagar, Marina Bay
"Tanjong Pagar" -> {
    "mrt": (1.2764, 103.8468),
    "area": polygon,
    "developments": ["One Shenton", "V on Shenton", "Tanjong Pagar Centre", ...]
}
"MBS area" -> polygon around Marina Bay Sands
"TP" -> alias for "Tanjong Pagar"
```

This registry handles Singlish abbreviations and colloquial names that OneMap may not recognize.

**Layer 3: OneMap API Geocoding**

For addresses, postal codes, and building names not in the local registry, fall back to the OneMap API (`https://www.onemap.gov.sg/api/common/elastic/search`). This is already implemented in the V1 GeocodingService with a 4-tier lookup (registry, geocode_cache, OneMap, Nominatim).

**Layer 4: Clarification Dialogue**

When the location reference is genuinely ambiguous and cannot be resolved by layers 1-3, the agent should ask a clarifying question:

- "When you say 'near Tanjong Pagar,' do you mean near the MRT station or the general neighborhood?"
- "How far is 'near' for you? Walking distance (under 500m) or a short drive (under 2km)?"

The agent should NOT guess silently. Incorrect location resolution is a high-severity failure mode.

### 4.3 Proximity Semantics

Define standard proximity bands for Singapore context:

| Term | Distance | Implementation |
|------|----------|----------------|
| "Walking distance" / "walkable" | Under 500m straight-line (~8 min walk) | Haversine filter |
| "Near" / "nearby" | Under 1km straight-line | Haversine filter |
| "Close to" | Under 2km straight-line | Haversine filter |
| "In the area" / "around" | Under 3km straight-line or within the same URA planning area | Planning area membership |
| "Near an MRT" | Under 500m from any MRT station entrance | Precomputed MRT station list + Haversine |

These defaults should be adjustable per user profile and overridable in conversation ("near, like within a 10-minute walk").

---

## 5. Failure Modes

### 5.1 Hallucinated Listings

**Problem:** The LLM fabricates listing details (wrong price, wrong unit number, non-existent listing) when it does not have grounded data.

**Observed in industry:** General LLM hallucination is well-documented. In property contexts, AI-generated staging images have added non-existent features (staircases, windows, room layouts). Textual hallucination of listing attributes is analogous.

**Mitigation for Property Agent:**
- All listing data MUST come from tool calls to the database. The LLM should NEVER generate listing details from its parametric knowledge.
- The system prompt should include: "Only reference listings returned by your tools. Never invent or guess listing details."
- Tool results should include listing IDs that the LLM must cite in its response for traceability.
- If no results match, the agent must say "I don't have data matching that criteria" rather than synthesizing plausible-sounding results.

### 5.2 Stale Data Presentation

**Problem:** The conversational agent presents data from the last pipeline run as if it were live. Users may not realize the data is hours or days old.

**Mitigation:**
- Every response referencing listing data should include a "Data as of [timestamp]" footer.
- If the last pipeline run is older than 24 hours, the agent should proactively note: "Note: This data is from [date]. I can trigger a fresh collection run if you'd like."

### 5.3 Incorrect Location Resolution

**Problem:** The agent silently resolves an ambiguous location to the wrong place. For example, interpreting "near TP" as "near Tampines" instead of "near Tanjong Pagar."

**Mitigation:**
- Use the layered resolution strategy (Section 4.2).
- When the confidence in location resolution is below a threshold (e.g., multiple candidate matches), always ask for clarification.
- Log resolved locations for user review: "I'm searching near Tanjong Pagar MRT. Is that right?"

### 5.4 Over-Filtering / Under-Filtering

**Problem:** The LLM translates natural language too aggressively (adds constraints the user didn't mention) or too loosely (ignores stated constraints).

**Examples:**
- User says "2BR near Shenton Way." Agent adds study_required=true because the user's existing requirement has it, even though the conversational query didn't mention it.
- User says "under $4k." Agent applies budget_max=4000 but user meant total monthly cost including maintenance.

**Mitigation:**
- The agent should echo back its interpreted search parameters before returning results: "Searching for 2-bedroom rentals near Shenton Way, any budget. Let me know if you want to add more filters."
- Distinguish between "requirement context" (persistent) and "ad-hoc query context" (ephemeral). Ad-hoc queries should not inherit all requirement constraints unless the user explicitly asks to search within a requirement.

### 5.5 Context Window Overflow

**Problem:** Long conversations with many listing results exceed the LLM context window, causing the agent to "forget" earlier constraints or listings.

**Mitigation:**
- Summarize conversation history periodically rather than retaining raw messages.
- Keep a structured "active search state" (current filters, shown listings, user feedback) separate from conversation history.
- Limit the number of listings shown per response (e.g., top 5) with pagination ("Show me more").

### 5.6 Mode Confusion: Command vs. Conversation

**Problem:** The V1 Property Agent uses slash commands (`/deals`, `/run`, `/status`) alongside free-form LLM queries. Users may not know which mode they're in, or may type a command-like instruction in natural language ("run the pipeline") and get unexpected behavior.

**Mitigation:**
- Treat anything starting with `/` as a structured command (existing V1 behavior).
- Route all other text to the conversational agent.
- The conversational agent should be able to invoke the same actions as commands (e.g., "run the pipeline now" triggers the same logic as `/run`), creating a superset relationship: commands are shortcuts for common conversational intents.

### 5.7 Inconsistent Recommendations Across Channels

**Problem:** Users receive different recommendations when querying via the conversational agent vs. the web UI filter vs. the daily summary. This undermines trust.

**Mitigation:**
- All channels should query the same scoring engine and data layer.
- The conversational agent's search tools should call the same service layer as the API endpoints.
- Document any intentional differences (e.g., daily summary only shows new listings since last run, while conversational search shows all active listings).

---

## 6. Historical Candidate Patterns (Not Recommended as a Package)

Grounding, clarification, freshness, and structured-response principles remain useful
evidence. Listing search, alert creation, server memory, Telegram delivery, and the
specific V1/V2 implementation instructions below are rejected historical examples.

### Pattern 1: Grounded Tool-Use with Citation

Every factual claim in the agent's response must be traceable to a specific tool call result. The agent cites listing IDs, development names, and data timestamps. This is the single most important pattern for property search, where incorrect information has financial consequences.

**Implementation:** Include `listing_id`, `source_url`, and `data_timestamp` in every tool response. Instruct the LLM to reference these in its output.

### Pattern 2: Echo-Back Before Execution

Before executing a search or creating an alert, the agent echoes its interpretation of the user's intent: "I'll search for 2-bedroom rentals at Marina One and V on Shenton, under $4,000/month. Sound right?" This catches misinterpretations before they waste time.

**Implementation:** Add a confirmation step in the LangGraph workflow for searches with 3+ inferred parameters. Skip for simple, unambiguous queries.

### Pattern 3: Progressive Disclosure

Show top 3-5 results first with a summary line per listing (development, bedrooms, PSF, price). Offer to expand any listing or show more results. This avoids information overload, especially on Telegram where screen space is limited.

**Implementation:** Tool responses should include both `summary` and `detail` formats. The agent selects summary by default and detail on request.

### Pattern 4: Structured + Conversational Hybrid

Maintain slash commands as fast shortcuts while supporting the same actions conversationally. Users who know what they want use `/deals`. Users exploring use natural language. Both paths converge on the same tools and data.

**Implementation:** The LangGraph router already classifies input as command vs. free-form (V1 design). V2 extends the free-form handler with richer tool access.

### Pattern 5: Session Memory with Structured State

Maintain a structured search state object alongside the conversation:

```python
class SearchState:
    location: Optional[GeoReference]
    property_type: Optional[str]        # "rent" | "buy"
    bedrooms_min: Optional[int]
    budget_max: Optional[float]
    target_developments: list[str]
    amenity_requirements: list[str]
    shown_listing_ids: list[str]
    user_feedback: list[FeedbackEntry]   # (listing_id, sentiment, reason)
```

This state persists across conversation turns and is passed to tool calls. It allows the agent to correctly interpret relative refinements ("show me something cheaper" = budget_max < current budget_max).

**Implementation:** Store as ephemeral session state in the LangGraph graph state. Do not persist beyond the session unless the user explicitly saves it as a requirement.

### Pattern 6: Multilingual and Singlish Support

For Singapore context, the agent must handle:
- Standard English
- Singlish constructions ("can show me the one near TP or not?")
- Code-switching (English-Mandarin mix in Telegram messages)
- Common abbreviations (TP, MBS, TPG, CCK, AMK)

**Implementation:** Include a Singapore abbreviation/alias dictionary in the system prompt or as a lookup tool. Modern LLMs handle Singlish natively; the main risk is in location resolution, not language understanding.

### Pattern 7: Graceful Degradation with Human Handoff

When the agent cannot answer (regulatory questions, subjective advice, negotiation strategy), it should say so clearly and suggest alternatives:
- "I don't have data on that. You might want to check the URA website."
- "That's a question best answered by a property agent. Would you like me to note this for follow-up?"

**Implementation:** Define a clear capability boundary in the system prompt. The agent handles data queries and listing search. It does not provide financial advice, legal interpretation, or negotiation guidance.

---

## 7. Historical Anti-Pattern Evidence

The failure modes remain useful evidence, but listing-first examples and prescribed
surfaces do not define the current product or its implementation.

### Anti-Pattern 1: Silent Guessing

The agent resolves an ambiguous query silently and returns results without explaining its interpretation. The user never knows the agent searched the wrong area or applied the wrong constraints.

**Example:** User says "near TP." Agent searches near Tampines Park, returns irrelevant results. User loses trust.

**Fix:** Always echo back the resolved interpretation (Pattern 2).

### Anti-Pattern 2: Competing Input Surfaces

Having both a search bar and a chat input that accept similar queries but route differently. Users do not understand which one to use. Recommendations may differ between the two, further confusing the user.

**Fix:** For Property Agent, the Telegram interface has a single input. The web UI should have a single conversational search bar that handles both structured and natural language input, not two separate interfaces.

### Anti-Pattern 3: Over-Personalization Without Transparency

The agent applies learned preferences (from past searches, requirement constraints) without telling the user. Results seem biased or limited but the user does not know why.

**Example:** User asks "show me rentals near Tanjong Pagar." Agent filters to only 2BR+study because the user's active requirement has those constraints. User expected to see all unit types.

**Fix:** Distinguish ad-hoc queries from requirement-scoped queries. If applying requirement filters to a conversational query, say so: "Showing results matching your 'CBD Rental' requirement (2BR+study, under $4k). Want me to search without those filters?"

### Anti-Pattern 4: Prose-Only Responses for Structured Data

The agent returns listing data as flowing paragraphs instead of structured tables or cards. This makes comparison impossible and wastes screen space.

**Fix:** Use tables for multi-listing results, structured cards for single-listing details, and prose only for analysis/insight. On Telegram, use monospace-formatted tables or image snapshots for complex data.

### Anti-Pattern 5: Unbounded Result Sets

The agent returns 50+ listings in a single response. The user is overwhelmed and cannot process the information.

**Fix:** Progressive disclosure (Pattern 3). Show top 5, offer pagination.

### Anti-Pattern 6: No Data Freshness Indicator

The agent presents data without indicating when it was last updated. The user assumes it is live.

**Fix:** Include data timestamps in every response (Section 5.2).

### Anti-Pattern 7: Hallucination as Default

The agent tries to answer every question, even those outside its data coverage. It generates plausible-sounding but fabricated responses about developments it has no data for, or market trends it has no time-series data to support.

**Fix:** The agent should admit knowledge gaps. "I don't have listing data for Queenstown developments yet. My coverage currently includes One Shenton, V on Shenton, One Bernam, Marina One, and Marina View."

---

## 8. Historical Candidate Patterns and Reusable Evidence

Only grounding, clarification, provenance, freshness, ambiguity handling, and
structured-response evidence may be reusable. The listing/action architecture,
tool names, server profile, alert, and scheduling material below is preserved as a
rejected historical candidate, not as a reusable pattern. Any doctrine-compatible
reuse must pass through a dedicated signed-off OpenSpec change.

### 8.1 Historical Architecture Candidate (Listing and Action Flows Rejected)

1. **Keep the V1 structured command layer.** Slash commands are faster for power users. The conversational layer sits on top, not instead of.

2. **Extend the V1 bot agent tool set.** Add `search_listings` (full-text search), `create_alert`, `get_user_profile`, and `update_requirement` to the existing tools (query_listings, query_deals, get_stats, compare_developments, get_transactions).

3. **Use LangGraph for conversation orchestration.** The V1 bot agent already uses LangGraph. V2 adds a `SearchState` to the graph state and extends the tool set. No architectural overhaul needed.

4. **Implement the 4-layer location resolution** (user profile, SG place registry, OneMap, clarification dialogue) as a dedicated tool or pre-processing step before search tools.

5. **Maintain strict grounding.** All listing data comes from tools. The LLM never generates listing details from memory. This is non-negotiable for a financial decision-support tool.

### 8.2 Historical Interaction Priorities (Listing and Alert Metrics Rejected)

1. **Echo-back on all multi-parameter searches.** Before returning results, confirm the interpreted parameters.

2. **Progressive disclosure everywhere.** Top 5 results per response, with "show more" option.

3. **Structured output for listings.** Tables on web, formatted cards on Telegram.

4. **Data freshness in every response.** "Data as of 2025-01-15 06:00 SGT."

5. **Clear capability boundaries.** The agent searches, compares, and alerts. It does not advise, negotiate, or predict prices (until the price-forecasting capability is built in a future V2 iteration).

### 8.3 Historical Singapore-Specific Candidate Requirements

1. **Singlish and abbreviation handling** via a local dictionary integrated into location resolution.

2. **MRT proximity as a first-class filter.** "Near MRT" is one of the most common Singapore property search constraints. Pre-compute MRT station locations and support proximity filtering.

3. **URA planning area awareness.** Users think in terms of planning areas (Outram, Downtown Core, Marina South). Map these to geographic polygons for area-based search.

4. **Regulatory knowledge boundary.** The agent should know what data it has (listings, PSF, transactions) but should not attempt to answer HDB eligibility, stamp duty calculations, or loan-to-value questions without a dedicated knowledge base. If AskPropSG-style regulatory knowledge is desired, it must be a separate grounded data source, not LLM parametric knowledge.

### 8.4 Historical Candidate Metrics (Not Approved)

Based on Redfin's early results (2x listing views, 47% higher tour requests from conversational search users), the following metrics are relevant:

1. **Listings viewed per session** -- measures discovery effectiveness
2. **Search-to-alert conversion rate** -- measures whether users find what they want enough to monitor it
3. **Clarification rate** -- how often the agent asks for clarification (too low = silent guessing; too high = friction)
4. **Tool call accuracy** -- percentage of tool calls that return non-empty relevant results
5. **Hallucination rate** -- percentage of responses containing information not sourced from tool results (target: 0%)
6. **Session length** -- number of turns per conversation (indicates engagement, but also possible frustration if too long without resolution)

---

## 9. References

### Production Systems Surveyed

- Redfin Conversational Search (Nov 2025) -- multi-turn dialogue, Sierra AI platform
- Redfin Ask (2025) -- per-listing Q&A with LLM + public records
- Zillow ChatGPT App (Oct 2025) -- ChatGPT Actions integration with immersive pane
- Zillow AI Assist for Renters (2025) -- rental-specific conversational assistant (EliseAI)
- Homes.com Smart Search (Oct 2025) -- natural language single-turn search
- Realtor.com AI Search (Oct 2025) -- 300+ terms, photo analysis, behavioral learning
- MAIA / MOGUL.sg (Feb 2025) -- Singapore cross-portal search, Singlish, WhatsApp scheduling
- AskPropSG (2024-2025) -- Singapore regulatory and market Q&A, multilingual

### Agentic Design Patterns

- Anthropic, "Building Effective Agents" (2024)
- Andrew Ng / DeepLearning.AI, "Agentic Design Patterns Part 3: Tool Use"
- Eugene Yan, "Patterns for Building LLM-based Systems & Products"
- LangChain, "Workflows and Agents" documentation

### Singapore Geospatial

- OneMap API (Singapore Land Authority) -- address/postal code geocoding
- URA planning area boundaries -- area-based location resolution
- LTA MRT station data -- proximity filtering
