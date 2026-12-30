# Evidence Contracts

## Task Record

Create one task record before work starts. Use `assets/templates/task-contract.json` and require:

- `schemaVersion`, `id`, and `owner`.
- `input`: authorized relative paths or input identifiers.
- `action`: the typed action or exact command.
- `output`: expected relative paths.
- `acceptance`: observable pass conditions.
- `rollback`: checkpoint or reversal procedure.
- `dependencies`, `fileOwnership`, and `status`.

The Parent Company approves the contract before it becomes `ready`. A writer may modify only paths listed in `fileOwnership`.

## Evidence Record

Record one evidence object for each execution or verification. It must contain:

- `taskId` and `owner`.
- `input` and `sourceSha256`: relative input paths mapped to their SHA-256 values.
- `action`: exact command, API action, or documented typed operation.
- `startedAt` and `completedAt`: timezone-aware ISO-8601 timestamps.
- `generatedAt`: timezone-aware ISO-8601 evidence generation timestamp.
- `result`: observed outcome and real counts, measurements, or exit codes.
- `output` and `outputSha256`: relative output paths mapped to their SHA-256 values.
- `status`, `blockers`, and `rollback`.

A passing record has `status: "pass"` and an empty `blockers` array. A failed or blocked record preserves the failing output and states the recovery action.

## Hash Binding

- Compute SHA-256 from file bytes, not timestamps or filenames.
- Bind every consumed input and produced output to the evidence record.
- Recompute hashes after the final write and before independent QA.
- Treat any unexplained input hash change as drift and stop.
- Store hashes in a manifest separate from the files it describes.
- Never hash the evidence record itself or create a circular hash dependency.

## Freshness

Evidence is fresh only when it was generated after the relevant input freeze and latest source change, uses the current tool and configuration versions, and still matches the candidate's hashes.
Rerun affected checks after any source, tool, configuration, or acceptance-criteria change. Do not reuse cached summaries as fresh proof.

## Acceptance Record

Use `assets/templates/acceptance.json`. Require `taskId`, an independent `reviewer`, evidence paths, `decision`, `blockers`, and `acceptedAt`.

- `decision: "accepted"` requires fresh passing evidence, no open blockers, and a Parent Company decision.
- `acceptedAt` is null until acceptance and is a timezone-aware ISO-8601 timestamp afterward.
- The implementer cannot review their own task.
- Rejection or return keeps the candidate unchanged and identifies the blocking evidence.

## Deviation Record

A deviation must contain `findingId`, `sourceEvidence`, `technicalBasis`, `residualRisk`, `closureCondition`, `owner`, `status`, and `reopenTrigger`.
A deviation without a closure condition is not closed. Record any required approval separately; a deviation never substitutes for a missing physical test or native tool result.

## Prohibited Evidence Patterns

- A bare “pass” without the command, action, output, or real numbers.
- Old cache output presented as fresh evidence.
- A subagent report treated as verified fact without independent reproduction.
- Self-referential evidence or circular hashes.
- Static checks presented as native DRC/ERC, simulation presented as measurement, or engineering deviation presented as physical acceptance.
- Missing rollback, hidden blockers, edited logs, or screenshots without underlying machine-readable results.
- Credentials, tokens, cookies, or secret values in evidence.
