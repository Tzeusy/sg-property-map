# OpenSpec Traceability

The active OpenSpec corpus is the behavioral contract for this repository. Main specs under `openspec/specs/` and delta specs under active `openspec/changes/` must satisfy both OpenSpec grammar and the repository traceability contract. Archived changes are immutable history and are excluded from trace migration and trace validation.

Every active requirement carries:

- `ID: REQ-<capability>-NNN`, stable within the capability and never reused;
- `Source: ...`, citing the doctrine, design, proposal, requirement, or observed implementation that justifies it;
- `Scope: v1-mandatory | v1-reserved | post-v1`.

Put the normative SHALL/MUST paragraph immediately after the requirement heading. Put trace metadata after that paragraph and before the first scenario so both OpenSpec and the trace checker parse the same requirement. Each scenario has exactly one `WHEN` and one `THEN`; use `AND` for additional outcomes or split independent event/outcome pairs into separate scenarios.

For a new requirement, allocate the next unused ordinal across the capability's main spec and all active deltas. A MODIFIED or REMOVED delta keeps the main requirement's ID when it is the only active restatement. If parallel active deltas overlap, reconcile them before merge so the active corpus remains unambiguous. Cite each `v1-mandatory` ID in an adjacent behavior test name, comment, or docstring.

`Source:` entries are resolved by `scripts/spec_trace_check.py`. Separate multiple targets with semicolons. A target must be either an existing `REQ-...` identity or a repository file. Markdown targets must name a heading or requirement (`path.md#Heading`); change-local `design.md #Decision 2`, plural `Decisions 2 and 3`, and doctrine `rule 4` locators are also supported and verified. Non-Markdown targets resolve to the named file. Commit-prefixed observed paths such as `abc1234:path.md#Heading` retain provenance while resolving the repository path.

The checker also reports every active-delta writer collision by capability, normalized requirement title, path, and operation. A main requirement plus one matching `MODIFIED` or `REMOVED` delta remains valid. When an overlap has an accepted sync order, declare it in `openspec/delta-writer-order.json`. Each entry has exactly `capability`, `requirement`, `change`, `after`, and `source`: `change` names the final active writer, `after` names every other writer in the collision exactly once, and `source` resolves to the Markdown heading that authorizes the order. Invalid or stale declarations fail; declared overlaps name their final writer; undeclared overlaps remain visible as `unsafe sync order` warnings until reconciled. A warning is diagnostic rather than authorization: do not sync or archive a reported writer group until its changes are reconciled or an accepted final writer is declared.

Mechanical inventories are not behavior evidence. A test source containing the file-level marker `spec-trace: mechanical-inventory` may record IDs for migration or catalog integrity, but those tokens do not satisfy mandatory behavior coverage. The one-time [requirement ID migration baseline](requirement-id-migration.md) grandfathers the active IDs recorded by `pa-j7no.3` so the migration does not fabricate hundreds of behavior claims; the checker pins the baseline's canonical 145-ID set, rejects additions or replacements, diagnoses IDs no longer present in the active corpus, and reports the exemption count explicitly. New mandatory IDs are outside that immutable baseline and fail strict validation until an independent behavior test cites them. Reconciliation must not present a migration exemption as implementation evidence.

Run both mandatory gates before submitting any spec change:

```bash
openspec validate --all --strict
python3 scripts/spec_trace_check.py . --strict
```

The authoritative local runner in `scripts/run_local_quality_gates.py` runs the
full strict validator for every candidate head. It adds changed-spec trace
validation when OpenSpec or trace-governance paths change and records the
selection rationale otherwise. The runner pins the OpenSpec CLI version. The
one-time active-corpus heading-to-ID baseline is
[requirement-id-migration.md](requirement-id-migration.md); do not extend it
with archived history.
