#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

TARGET_REPO="https://github.com/Tzeusy/sg-property-map.git"
TARGET_BRANCH="gh-pages"
TARGET_PATH="."
BASE_PATH=""
SITE="build/map-site"

usage() {
  cat <<'EOF'
Publish a verified static map site built by scripts/build_map_site.sh to GitHub Pages (default: gh-pages on Tzeusy/sg-property-map).

Usage:
  scripts/publish_static_public_to_repo.sh [options]

Options:
  --site <dir>               Map site directory to verify and publish (default: build/map-site)
  --target-repo <git-url>    Target repository URL
                             (default: https://github.com/Tzeusy/sg-property-map.git)
  --target-branch <branch>   Target branch in destination repository (default: gh-pages)
  --target-path <path>       Destination subdirectory in target repository (default: .)
  --base-path <path>         Public base path override (default: inferred from target repo)
  -h, --help                 Show this help

Examples:
  scripts/publish_static_public_to_repo.sh
  scripts/publish_static_public_to_repo.sh --site build/map-site --target-repo https://github.com/Tzeusy/sg-property-map.git --target-branch gh-pages
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --site)
      SITE="${2:?--site needs a directory}"
      shift 2
      ;;
    --target-repo)
      TARGET_REPO="${2:?--target-repo needs a URL}"
      shift 2
      ;;
    --target-branch)
      TARGET_BRANCH="${2:?--target-branch needs a branch}"
      shift 2
      ;;
    --target-path)
      TARGET_PATH="${2:?--target-path needs a path}"
      shift 2
      ;;
    --base-path)
      BASE_PATH="${2:?--base-path needs a path}"
      shift 2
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

TARGET_PATH="${TARGET_PATH#/}"
TARGET_PATH="${TARGET_PATH%/}"
if [[ -z "${TARGET_PATH}" ]]; then
  TARGET_PATH="."
fi

infer_repo_name() {
  local url="${1%/}"
  local name
  name="$(printf '%s' "${url}" | sed -E 's#.*[:/]([^/]+)\.git$#\1#;t;s#.*[:/]([^/]+)$#\1#')"
  printf '%s' "${name}"
}

if [[ -z "${BASE_PATH}" ]]; then
  repo_name="$(infer_repo_name "${TARGET_REPO}")"
  if [[ "${repo_name}" == *.github.io ]]; then
    BASE_PATH="/"
  else
    BASE_PATH="/${repo_name}/"
  fi
fi

if [[ "${BASE_PATH}" != /* ]]; then
  BASE_PATH="/${BASE_PATH}"
fi
if [[ "${BASE_PATH}" != */ ]]; then
  BASE_PATH="${BASE_PATH}/"
fi

cd "${REPO_ROOT}"

BUNDLE="${SITE%/}"
if [[ ! -d "${BUNDLE}" ]]; then
  echo "Missing map site directory: ${BUNDLE}" >&2
  echo "Run scripts/build_map_site.sh first." >&2
  exit 2
fi

echo "Verifying the map site in ${BUNDLE}..."
uv run --frozen map-site-check "${BUNDLE}" --base "${BASE_PATH}"

echo "Pushing bundle to target repository..."
target_repo_dir="$(mktemp -d "${TMPDIR:-/tmp}/static-public-target.XXXXXX")"
cleanup() {
  rm -rf "${target_repo_dir}"
}
trap cleanup EXIT

git init "${target_repo_dir}" >/dev/null
git -C "${target_repo_dir}" remote add origin "${TARGET_REPO}"

if git -C "${target_repo_dir}" ls-remote --exit-code --heads origin "${TARGET_BRANCH}" >/dev/null 2>&1; then
  git -C "${target_repo_dir}" fetch --depth=1 origin "${TARGET_BRANCH}" >/dev/null
  git -C "${target_repo_dir}" checkout -B "${TARGET_BRANCH}" "origin/${TARGET_BRANCH}" >/dev/null
else
  git -C "${target_repo_dir}" checkout --orphan "${TARGET_BRANCH}" >/dev/null
fi

if [[ "${TARGET_PATH}" == "." ]]; then
  rsync -a --delete --exclude ".git/" "${BUNDLE}/" "${target_repo_dir}/"
else
  mkdir -p "${target_repo_dir}/${TARGET_PATH}"
  rsync -a --delete --exclude ".git/" "${BUNDLE}/" "${target_repo_dir}/${TARGET_PATH}/"
fi

touch "${target_repo_dir}/.nojekyll"
cp "${REPO_ROOT}/static-public/README.md" "${target_repo_dir}/README.md"
cp "${REPO_ROOT}/LICENSE" "${target_repo_dir}/LICENSE"
if [[ -d "${REPO_ROOT}/static-public/docs" ]]; then
  rsync -a "${REPO_ROOT}/static-public/docs/" "${target_repo_dir}/docs/"
fi

git -C "${target_repo_dir}" add -A
if git -C "${target_repo_dir}" diff --cached --quiet; then
  echo "No changes to publish."
  exit 0
fi

source_sha="$(git -C "${REPO_ROOT}" rev-parse --short=7 HEAD 2>/dev/null || printf '%s' "${SOURCE_COMMIT:-unknown}")"
source_repo="Tzeusy/sg-property-map"
git -C "${target_repo_dir}" commit \
  -m "Publish static map bundle from ${source_repo}@${source_sha}" \
  >/dev/null
git -C "${target_repo_dir}" push origin "HEAD:${TARGET_BRANCH}"

echo "Published static map bundle to ${TARGET_REPO} (${TARGET_BRANCH}, path=${TARGET_PATH})."
