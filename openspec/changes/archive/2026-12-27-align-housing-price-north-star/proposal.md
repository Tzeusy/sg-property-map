## Why

The current doctrine and capability spine still describe continuous live-listing search, matching, and alerts as the product center, while the public product already derives its strongest value from durable Singapore transaction prices, place context, comparison, and explainable static publication. The project needs one owner-adopted north star before later work can safely retire listing-first public surfaces or expand decision intelligence without preserving two incompatible product definitions.

## What Changes

- **BREAKING** Reframe the public product around Sale/Rent transaction-price research, preference/priority match, place exploration, and property comparison.
- **BREAKING** Explicitly remove live listing search, portal monitoring, listing-change alerts, marketplace search exits, and listing-first vocabulary from the public product contract.
- Require public decisions and scores to expose their source, effective period or freshness, transformation or aggregation basis, and known limitations.
- Keep anonymous public preference, comparison, and exploration state browser-local; do not require accounts or server-owned public profiles.
- Preserve PostgreSQL as the durable analytical source of truth, source-safe ingestion, static-public contract governance, and operator-owned refresh/publish workflows.
- Classify conflicting listing-oriented capabilities as retained operator/private behavior, retired behavior, or target-state replacement rather than silently ignoring them.
- Record explicit owner adoption and complete the downstream doctrine/spec/documentation sweep before dependent implementation.

## Capabilities

### New Capabilities

- `housing-price-research`: Defines the public housing-price decision experience, its user journeys, provenance expectations, local-state boundary, and explicit listing-first exclusions.

### Modified Capabilities

- `static-public-mode`: Narrows the public static runtime to the housing-price research contract and makes its browser-local preference boundary explicit.

## Impact

- Adopted doctrine: `about/heart-and-soul/vision.md` and `about/heart-and-soul/v1.md` incorporate the owner-approved amendment.
- Capability spine: `housing-price-research`, `static-public-mode`, and per-capability audience-boundary deltas establish the target state while leaving implementation to dependent work.
- Public UX: later work will replace listing-first terminology and surfaces across the app shell, web UI, listing actions, search requirements, shortlist matching, alerts, and marketplace exits.
- Private/operator runtime: portal collection, Telegram delivery, and operational APIs may remain only where the capability disposition explicitly retains them outside the anonymous public contract.
- Data and operations: PostgreSQL persistence, transaction/geodata ingestion, provenance, source-safety controls, revisioned static export, parity verification, and operator-controlled refresh/publish ownership remain load-bearing contracts.
- No implementation behavior changes are part of this change; dependent implementation starts only from the adopted, verified `v1-mandatory` contract.
