# Lay and Land

**Trigger:** Contributors and agents mislocated offline ingestion, `public_export`, `home_products`, `web/`, and `agentic-ci` boundaries until explicit topology maps pinned where each subsystem lives.

This pillar maps where Property Agent components live, how data flows across offline build and
static publication boundaries, how local runtimes and GitHub Pages releases work, and which
integration contracts bind them. Purpose remains in [project doctrine](../heart-and-soul/README.md),
accepted design contracts in [Legends and Lore](../legends-and-lore/README.md), and normative
behavior in [OpenSpec](../../docs/openspec/README.md).

## Reading Order

1. [`components.md`](components.md) — component inventory, code ownership, and module boundaries
2. [`data-flow.md`](data-flow.md) — offline ingestion, static export, home-product build, publish, and local gate flows
3. [`deployment.md`](deployment.md) — local PostgreSQL runtime, operator build CLIs, and explicit GitHub Pages publication
4. [`dependencies.md`](dependencies.md) — internal layering and external library categories
5. [`integration.md`](integration.md) — PostgreSQL, `application/`, static export, home-product, `agentic-ci`, and OpenSpec contracts
