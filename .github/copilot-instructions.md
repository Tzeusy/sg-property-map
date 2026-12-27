## Repository Conventions

Read `AGENTS.md` before making changes to `Tzeusy/sg-property-map` (Property Agent).

- **Local quality gates**: `just gate` and `npm --prefix web run gate` are the authoritative merge checks; GitHub Actions is manual and advisory only.
- **API key security**: never print, log, commit, or place API keys or secrets into prompts, code, fixtures, or static bundles.
- **Static site publication**: `main` holds the source repository; `gh-pages` holds the published static map built and pushed explicitly via `scripts/refresh_and_publish.sh`.
- **Issue tracking**: track work in GitHub Issues (or an optional gitignored local `.beads/` workspace); never commit `.beads/` state or markdown TODO lists.
