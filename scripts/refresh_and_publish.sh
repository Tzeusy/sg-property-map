#!/usr/bin/env bash
# End-to-end data refresh and static map site publish.
#
# Phases:
#   1. Ingest government transactions (URA sale/rental + HDB resale/rental)
#   2. Fetch the basemap and fonts if they changed, then ingest geodata (amenities, transit, roads)
#   3. Export all static datasets (transactions, accessibility, geodata)
#   4. Build the static map site in build/map-site
#   5. Verify and push build/map-site to GitHub Pages (gh-pages)
#
# Usage:
#   DATABASE_URL='postgresql+asyncpg://...' scripts/refresh_and_publish.sh [options]
#
# Options:
#   --skip-ingest             Skip phases 1-2 (use existing DB data)
#   --skip-transactions       Skip phase 1 only (URA/HDB transaction ingestion)
#   --skip-geodata            Skip phase 2 only (geodata ingestion)
#   --skip-export             Skip phase 3 (use existing export in build/)
#   --skip-assets             Use the basemap and fonts already in build/map-assets
#   --skip-npm-ci             Skip npm ci
#   --allow-stale-ura         Allow Phase 1 to continue without URA_API_ACCESS_KEY (stale URA data)
#   --target-repo <url>       Override target git repo (default: https://github.com/Tzeusy/sg-property-map.git)
#   --target-branch <branch>  Override target publish branch (default: gh-pages)
#   --dry-run                 Run through phases 1-4 and verify build/map-site without pushing
#   -h, --help                Show this help

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

SKIP_TRANSACTIONS=0
SKIP_GEODATA=0
SKIP_EXPORT=0
SKIP_NPM_CI=0
SKIP_ASSETS=0
ALLOW_STALE_URA=0
TARGET_REPO="https://github.com/Tzeusy/sg-property-map.git"
TARGET_BRANCH="gh-pages"
DRY_RUN=0

usage() {
  sed -n '2,/^$/s/^# //p' "$0"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --skip-ingest)
      SKIP_TRANSACTIONS=1
      SKIP_GEODATA=1
      shift
      ;;
    --skip-transactions)
      SKIP_TRANSACTIONS=1
      shift
      ;;
    --skip-geodata)
      SKIP_GEODATA=1
      shift
      ;;
    --skip-export)
      SKIP_EXPORT=1
      shift
      ;;
    --skip-npm-ci)
      SKIP_NPM_CI=1
      shift
      ;;
    --skip-assets)
      SKIP_ASSETS=1
      shift
      ;;
    --allow-stale-ura)
      ALLOW_STALE_URA=1
      shift
      ;;
    --target-repo)
      TARGET_REPO="${2:?--target-repo needs a URL}"
      shift 2
      ;;
    --target-branch)
      TARGET_BRANCH="${2:?--target-branch needs a branch}"
      shift 2
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      usage
      exit 2
      ;;
  esac
done

cd "${REPO_ROOT}"

if [[ -z "${DATABASE_URL:-}" ]]; then
  echo "ERROR: DATABASE_URL is required." >&2
  echo "Example: DATABASE_URL='postgresql+asyncpg://property_agent:property_agent@localhost:54321/property_agent'" >&2
  exit 2
fi

started_at=$(date +%s)

# ─── Phase 1: Government transaction ingestion (URA + HDB only) ──────────
if [[ "${SKIP_TRANSACTIONS}" -eq 0 ]]; then
  echo ""
  echo "═══════════════════════════════════════════════════════════════"
  echo "  Phase 1/5: Transaction ingestion (URA + HDB)"
  echo "═══════════════════════════════════════════════════════════════"
  echo ""
  ALLOW_STALE_URA="${ALLOW_STALE_URA}" uv run python -c "
import asyncio
import os
import sys
from main.config.logging import setup_logging

setup_logging()

from main.collectors.hdb import HdbRunContext, HdbSnapshotCollector
from main.collectors.hdb_transactions import HdbTransactionCollector
from main.collectors.ura import UraApiCollector
from main.config.settings import get_settings
from main.db.init import init_db
from main.db.session import _get_session_factory
from main.services.hdb_source_registry import load_hdb_source_definitions

async def main():
    settings = get_settings()
    allow_stale_ura = os.environ.get('ALLOW_STALE_URA') == '1'
    if not settings.ura_api_access_key and not allow_stale_ura:
        print(
            '  ERROR: URA_API_ACCESS_KEY is required for transaction ingestion. '
            'Set URA_API_ACCESS_KEY or pass --allow-stale-ura to continue with stale URA data.',
            file=sys.stderr,
        )
        raise SystemExit(2)

    factory = _get_session_factory()
    await init_db(factory.kw['bind'])

    if settings.ura_api_access_key:
        for scope in ('sale', 'rental'):
            print(f'  Syncing URA {scope} transactions...')
            collector = UraApiCollector(access_key=settings.ura_api_access_key)
            try:
                async with factory() as session:
                    await collector.collect_and_persist(
                        session,
                        dataset=scope,
                        timeout_seconds=settings.ura_sync_timeout_seconds,
                    )
                    await session.commit()
            except Exception as exc:
                if allow_stale_ura:
                    print(
                        f'  WARNING: URA {scope} sync failed ({exc}); '
                        'continuing with stale URA data (--allow-stale-ura).',
                        file=sys.stderr,
                    )
                else:
                    print(f'  ERROR: URA {scope} sync failed: {exc}', file=sys.stderr)
                    raise SystemExit(1) from exc
    else:
        print('  WARNING: URA_API_ACCESS_KEY not set; continuing with stale URA data (--allow-stale-ura).')

    source_defs = load_hdb_source_definitions(settings.sources_config)
    snapshot_collector = HdbSnapshotCollector(
        sources_config=settings.sources_config,
        api_key=settings.data_gov_sg_api_key,
    )
    txn_collector = HdbTransactionCollector()
    try:
        for scope in ('resale', 'rental'):
            print(f'  Syncing HDB {scope} transactions...')
            snapshot_result = await snapshot_collector.collect(
                dataset=scope,
                run_context=HdbRunContext(),
            )
            async with factory() as session:
                for snap in snapshot_result.dataset_results:
                    source = source_defs[snap.source_key]
                    await txn_collector.collect_and_persist(
                        session,
                        source=source,
                        rows=[record.row for record in snap.records],
                    )
                await session.commit()
    finally:
        await txn_collector.close()

    print('  Transaction ingestion complete.')

asyncio.run(main())
"
  echo ""
  echo "  Phase 1 complete."
else
  echo ""
  echo "  Phase 1/5: Skipping transaction ingestion (--skip-transactions)."
fi

# Parks and supermarkets are read from the basemap, so it comes before phase 2.
if [[ "${SKIP_ASSETS}" -eq 0 ]]; then
  uv run map-assets-refresh --out build/map-assets
fi

# ─── Phase 2: Geodata baseline ingestion ─────────────────────────────────
if [[ "${SKIP_GEODATA}" -eq 0 ]]; then
  echo ""
  echo "═══════════════════════════════════════════════════════════════"
  echo "  Phase 2/5: Geodata baseline ingestion"
  echo "═══════════════════════════════════════════════════════════════"
  echo ""
  uv run geo-baseline-load --dataset all
  echo ""
  echo "  Phase 2 complete."
else
  echo ""
  echo "  Phase 2/5: Skipping geodata ingestion (--skip-geodata)."
fi

# ─── Phase 3: Static data export ────────────────────────────────────────
if [[ "${SKIP_EXPORT}" -eq 0 ]]; then
  echo ""
  echo "═══════════════════════════════════════════════════════════════"
  echo "  Phase 3/5: Static dataset export (all datasets)"
  echo "═══════════════════════════════════════════════════════════════"
  echo ""
  STAGING_EXPORT="build/static-public-map.staging"
  PREV_EXPORT="build/static-public-map.prev"
  rm -rf "${STAGING_EXPORT}" "${PREV_EXPORT}"
  mkdir -p build
  if ! uv run public-map-export --output-dir "${STAGING_EXPORT}" --dataset all; then
    rm -rf "${STAGING_EXPORT}"
    echo "ERROR: Static dataset export failed; existing build/static-public-map is unchanged." >&2
    exit 1
  fi
  if [[ -e build/static-public-map ]]; then
    mv build/static-public-map "${PREV_EXPORT}"
  fi
  if ! mv "${STAGING_EXPORT}" build/static-public-map; then
    if [[ -e "${PREV_EXPORT}" ]]; then
      mv "${PREV_EXPORT}" build/static-public-map || true
    fi
    echo "ERROR: Failed to promote staged static export." >&2
    exit 1
  fi
  rm -rf "${PREV_EXPORT}"
  echo ""
  echo "  Phase 3 complete."
else
  echo ""
  echo "  Phase 3/5: Skipping export (--skip-export)."
fi

# ─── Phase 4: Build the static map site ─────────────────────────────────
echo ""
echo "═══════════════════════════════════════════════════════════════"
echo "  Phase 4/5: Static map build (home products, site)"
echo "═══════════════════════════════════════════════════════════════"
echo ""
if [[ "${SKIP_NPM_CI}" -eq 0 ]]; then
  (cd web && npm ci)
fi
infer_repo_name() {
  local url="${1%/}"
  local name
  name="$(printf '%s' "${url}" | sed -E 's#.*[:/]([^/]+)\.git$#\1#;t;s#.*[:/]([^/]+)$#\1#')"
  printf '%s' "${name}"
}
repo_name="$(infer_repo_name "${TARGET_REPO}")"
if [[ "${repo_name}" == *.github.io ]]; then
  base="/"
else
  base="/${repo_name}/"
fi
scripts/build_map_site.sh --source build/static-public-map --base "${base}"

# ─── Phase 5: Verify and publish ────────────────────────────────────────
echo ""
echo "═══════════════════════════════════════════════════════════════"
if [[ "${DRY_RUN}" -eq 1 ]]; then
  echo "  Phase 5/5: Verify only (--dry-run)"
  echo "═══════════════════════════════════════════════════════════════"
  echo ""
  uv run map-site-check build/map-site --base "${base}"
  echo "  The export is in build/static-public-map and the verified map in build/map-site."
else
  echo "  Phase 5/5: Verify and publish build/map-site"
  echo "═══════════════════════════════════════════════════════════════"
  echo ""
  scripts/publish_static_public_to_repo.sh \
    --site build/map-site \
    --target-repo "${TARGET_REPO}" \
    --target-branch "${TARGET_BRANCH}" \
    --base-path "${base}"
fi

elapsed=$(( $(date +%s) - started_at ))
minutes=$(( elapsed / 60 ))
seconds=$(( elapsed % 60 ))
echo ""
echo "═══════════════════════════════════════════════════════════════"
echo "  All phases complete in ${minutes}m ${seconds}s"
echo "═══════════════════════════════════════════════════════════════"
