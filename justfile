# Agentic CI task runner recipes for property-agent.
# See docs/CI_QUALITY_GATES.md and openspec/specs/agentic-ci/spec.md.

set positional-arguments

# List available recipes
default:
    @just --list

# Run the hermetic committed-tree gate on HEAD (or COMMIT)
gate *ARGS:
    ./tools/gate "$@"

# Run the gate cold without reusing any cache layers (still detects FLAKY)
gate-cold *ARGS:
    ./tools/gate --no-reuse --no-dep-cache "$@"

# Single-route landing onto origin/main
land *ARGS:
    ./tools/land "$@"

# Independent cold post-landing watcher from an unshared clone
watch-main *ARGS:
    ./tools/watch-main "$@"

# Fast targeted edit-loop test runner
test *ARGS:
    ./tools/test "$@"

# Graph-based affected test runner
test-affected *ARGS:
    ./tools/test-affected "$@"

# Deterministic one-file local staging runner
stage *ARGS:
    ./tools/stage "$@"

# Offline reproducible release packaging from committed HEAD
package *ARGS:
    ./tools/package "$@"

# Independent non-executing release receipt verifier
verify-release *ARGS:
    ./tools/verify-release "$@"

# Verify repository project shape and strict OpenSpec traceability
shape-scan:
    python3 scripts/check_project_shape.py .
    python3 scripts/spec_trace_check.py . --strict
