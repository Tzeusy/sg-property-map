# Structural Philosophy

This document describes the architectural posture of the project. It is intentionally about structure and boundaries, not low-level implementation details.

## 1. Durable Core, Anonymous Public Surface

The project is organized around a durable PostgreSQL analytical core and a single anonymous static-map product (`web/`). Persisted official facts support:

- revisioned static-public dataset exports (`public_export`)
- database-free columnar home products and pinned map assets (`home_products`)
- interactive Sale/Rent price exploration, place signals, priority match, comparison, and dataset catalog browsing in the static browser bundle

No live application server, authenticated API, or user-account database sits behind the public site.

## 2. Collection Is a Bounded Input Layer

Collectors exist to acquire external official and open facts under source-specific constraints. They do not quietly become business-logic owners. Their job is to:

- fetch data safely within declared rate, concurrency, retry, and cooldown limits
- normalize source-specific formats
- preserve provenance and freshness metadata
- hand off to shared persistence and service layers

The anti-pattern is upstream payload quirks leaking upward until downstream analytics or map rendering become coupled to source API formats.

## 3. The Database Is the Integration Backbone

Because multiple offline stages depend on the same truths, the system uses PostgreSQL (PostGIS + pgvector) as its analytical backbone. That gives the project:

- durable transaction, canonical-property, geodata, provenance, and operational records
- a shared substrate for reproducible analytics, accessibility precomputation, and typed read queries (`src/main/application/`)
- explicit schema evolution through Alembic migrations without implicit runtime table creation

Offline build and export stages orchestrate around persisted facts rather than replacing the database. Anonymous priorities, saved places, comparison context, and shareable view state remain browser-local rather than becoming analytical truth.

## 4. Separate Offline Pipeline Stages

The repository separates concerns into explicit offline stages:

- official transaction and geodata ingestion (`collectors/`, `geodata/`)
- analytical derivation and typed read queries (`services/`, `application/`)
- revisioned static dataset export and contract verification (`public_export/`)
- database-free columnar product compilation and pinned basemap/font assembly (`home_products/`, `web/`)
- explicit operator publication to GitHub Pages (`scripts/refresh_and_publish.sh`, `scripts/publish_static_public_to_repo.sh`)

Each stage produces verifiable artifacts before the next stage consumes them, and publication never happens as a hidden side effect of landing code on `main`.

## 5. The Public Product Is Derived and Traceable

The static housing-research map is a derivative publication. It publishes revisioned columnar products, pinned basemap/font assets, and manifest contract metadata that trace back to PostgreSQL-exported artifacts rather than inventing a second truth model in the browser. Every public price, match, and comparison exposes its source, period or freshness, sample size, derivation basis, and limitations.

## 6. Fail Safe, Then Explain

This project degrades visibly rather than silently bluffing. When a source rate-limits, a dataset shrinks unexpectedly, a contract drifts, or an optional map resource fails to load, the pipeline or application refuses unsafe promotion, reduces work, exposes degraded state, and leaves concrete diagnostics for the operator or visitor.

## 7. Strong Boundaries Around Secrets

The repository treats operator API keys as owned runtime inputs loaded from environment variables or local secret files (`~/secrets/.{ENVIRONMENT}.env`, `.env`), never as source text or prompt context. Secret values never enter code, logs, fixtures, agent prompts, or published static artifacts.
