---
name: run-engineering-company
description: Run complex engineering work as a stage-gated company with explicit roles, one-issue agents, serialized writes, independent QA, evidence contracts, rollback, release, and cleanup. Use for multi-agent engineering projects that require auditable delivery rather than ad hoc execution.
---

# Run Engineering Company

## Overview

Coordinate complex engineering work through a parent-company decision chain and evidence-backed stage gates.
For EDA-specific work, invoke `run-eda-design-team` under this company's governance; this Skill remains independently usable.
For EDA work, the `easyeda-agent` skill (`C:\Users\qweQW\.agents\skills\easyeda-agent`) is the general-electronics authority (not limited to audio/effects pedals) and exposes the offline 802-case reference library (`references/case-library.md`, `scripts/case-library.py`); reference lookups are inputs, not evidence or verified data.

## When to Use

- Multi-stage engineering delivery.
- Multiple agents or file owners.
- Independent review and release gates.
- Projects requiring rollback and traceable evidence.

## Required Inputs

- Goal, scope, constraints, non-goals.
- Workspace and file ownership.
- Deliverables and acceptance criteria.
- Authorization boundaries.
- Risk level and mitigation triggers.
- External dependencies and their owners, interfaces, and availability assumptions.

## Outputs

- Task graph — Approved tasks, owners, dependencies, and file ownership.
- Status file — Current W0–W12 states, active work, blockers, and pause/resume data.
- Evidence index — Inputs, actions, outputs, timestamps, hashes, and real results.
- Independent QA conclusion — Pass/fail verdict, findings, and residual risks.
- Final delivery — Accepted artifacts, release manifest, and archive hashes.
- Unfinished items — Explicit external gates, measurements, and remaining work.

## Company Flow

1. Parent freezes scope and approves the task graph.
2. Chief engineer integrates architecture and resolves conflicts.
3. Analysis agents investigate one issue each in parallel.
4. One assigned writer executes each file or EDA document serially.
5. Independent QA verifies fresh evidence.
6. Parent accepts or rejects.
7. Release manager packages and archives accepted outputs.

## State Machine

`proposed → approved → ready → running → returned → verifying → accepted`
Auxiliary states: `blocked`, `rejected`, `paused`.

- `approved` requires Parent Company approval.
- `ready` requires frozen inputs, an available environment, and one assigned writer.
- `running` begins only after the assigned writer starts the approved contract.
- `returned` requires the implementer to submit actual results and evidence.
- `verifying` begins when independent QA starts.
- `accepted` requires passing fresh QA evidence, no open blockers, and a Parent Company decision.
- `paused` records a checkpoint, preserves files, and states the resume condition.

## Non-Negotiable Rules

- 同一文件同一时间只有一个写入者。
- 没有证据不切换阶段。
- Complex judgment stays in the main thread; simple independent tasks may be delegated.
- A task contract contains ID, owner, input, action, output, acceptance, and rollback.
- Tests run only when all writers are idle.

## Stop Conditions

Stop on identity ambiguity, hash drift, concurrent writes, real functional violations, failed tests, or user pause.

## Resources

Load `references/roles.md`, `references/stage-gates.md`, `references/evidence-contracts.md`, and `references/safety-and-cleanup.md` as needed.
Copy templates from `assets/templates/`.
Run `scripts/validate_evidence.py` for evidence checks.
