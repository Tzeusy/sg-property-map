#!/usr/bin/env bash
# Assembles the property map: the web build plus its home products, checked, in one directory.
# It publishes nothing and needs no database.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SOURCE="" OUT="${ROOT}/build/map-site" ASSETS="${ROOT}/build/map-assets" BASE="/"

usage() {
  cat <<'EOF'
Usage: scripts/build_map_site.sh --source DIR [--assets DIR] [--base /path/] [--out DIR]

  --source  Verified public-map export, or its datasets/ directory
  --assets  Basemap and fonts from map-assets-refresh (default build/map-assets)
  --base    Public path the site is served from (default /)
  --out     Output directory; it keeps the previous data revision (default build/map-site)
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --source) SOURCE="$2"; shift 2 ;;
    --assets) ASSETS="$2"; shift 2 ;;
    --base) BASE="$2"; shift 2 ;;
    --out) OUT="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done
[[ -n "${SOURCE}" ]] || { echo "Missing --source" >&2; exit 2; }

mkdir -p "${OUT}"
OUT="$(cd "${OUT}" && pwd)"
STAGED_HOMES="$(mktemp -d "${OUT}/.homes-staging.XXXXXX")"
CURRENT_STEP="initializing"
PROMOTED=0
cleanup() {
  rm -rf "${STAGED_HOMES}"
}
on_err() {
  if [[ "${PROMOTED}" -eq 1 ]]; then
    echo "Failed while: ${CURRENT_STEP}. Note: manifest.json was already promoted." >&2
  else
    echo "Failed while: ${CURRENT_STEP}. The active data revision is unchanged." >&2
  fi
}
trap cleanup EXIT
trap on_err ERR
step() { CURRENT_STEP="$1"; echo "==> $1"; }

step "building the home products"
if [[ -d "${OUT}/homes" ]]; then
  rsync -a --link-dest="${OUT}/homes" "${OUT}/homes/" "${STAGED_HOMES}/"
  if [[ -f "${OUT}/homes/manifest.json" ]]; then
    rm -f "${STAGED_HOMES}/manifest.json"
    cp "${OUT}/homes/manifest.json" "${STAGED_HOMES}/manifest.json"
  fi
fi
(cd "${ROOT}" && uv run --frozen home-products-build --source "${SOURCE}" --assets "${ASSETS}" --out "${STAGED_HOMES}")

step "building the application"
(cd "${ROOT}/web" && SITE_BASE="${BASE}" ./node_modules/.bin/vite build --outDir "${ROOT}/web/dist" --emptyOutDir >/dev/null)

step "checking size limits"
node "${ROOT}/web/tools/budgets.mjs" "${ROOT}/web/dist" "${STAGED_HOMES}"

step "promoting the home products"
mkdir -p "${OUT}/homes"
rsync -a --exclude /manifest.json "${STAGED_HOMES}/" "${OUT}/homes/"
cp "${STAGED_HOMES}/manifest.json" "${OUT}/homes/manifest.json.partial"
mv -f "${OUT}/homes/manifest.json.partial" "${OUT}/homes/manifest.json"
PROMOTED=1
rsync -a --delete --exclude /manifest.json "${STAGED_HOMES}/" "${OUT}/homes/"

step "assembling the site"
rsync -a --delete --exclude /homes --exclude /.vite --exclude '/.homes-staging.*' "${ROOT}/web/dist/" "${OUT}/"
touch "${OUT}/.nojekyll"
echo "Ready in ${OUT}. Nothing was published."
