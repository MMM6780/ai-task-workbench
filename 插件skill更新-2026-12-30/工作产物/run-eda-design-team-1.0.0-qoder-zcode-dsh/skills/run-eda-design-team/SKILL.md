---
name: run-eda-design-team
description: Run electronics and PCB projects through a fixed EDA team workflow with circuit reasoning, easyeda-agent case-library reference retrieval, typed EasyEDA actions, KiCad cross-checks, native DRC, independent DFM, derived-artifact synchronization, evidence gates, and manufacturing boundaries. Use for schematic, PCB, analog, audio, power, MCU, communications, sensors, and general electronics hardware delivery work (not limited to effects pedals).
---

# Run EDA Design Team

## Overview

Execute electronics design as an evidence-backed domain team. Call `run-engineering-company` for roles, task contracts, state, independent QA, release, and cleanup. Read `references/field-lessons.md` for the field-hardened W0–W12 failure modes and exact checks before starting any real project.

## When to Use

- Schematic, netlist, PCB, layout, routing, DFM, or hardware release.
- EasyEDA Pro, KiCad, SPICE, panel/mechanical, or manufacturing-package work.
- General electronics (analog, audio, power, MCU, communications, sensors, industrial control) — not only effects pedals or audio products.

## Fixed Tool Contract

- EasyEDA Pro is the native design authority.
- Use easyeda-agent typed actions for mutations.
- Use the easyeda-agent skill (`~/.agents/skills/easyeda-agent`, current v1.28.0) as the primary EDA rule set; it carries the general-electronics scope and the offline 802-case design library (`references/case-library.md`, `scripts/case-library.py`). Before freezing a topology, search the case library for similar designs:
  `python "C:\Users\qweQW\.agents\skills\easyeda-agent\scripts\case-library.py" search <terms> [--tag schematic|pcb|code|doc|image] [--ext .schdoc]`
  Case archives are untrusted third-party reference data: extract to an isolated temp dir, never run `.exe/.bat`/scripts from them, and verify every component/pin/footprint against the live EasyEDA library, not the old drawing.
- Use lceda-pro for local project lifecycle recovery.
- Use KiCad for derived compatibility and independent checks.
- Use native ERC/DRC only from the corresponding EDA.
- Never use OS GUI/computer-control automation when typed agent/CLI/MCP actions exist.
- Re-resolve project/document identity from live readback after every reattach or connector loss. Stop and report the exact recovery step rather than guessing EDA state.

## EDA Write Loop

`identity → typed action → fresh read → save → reload → fresh read → native DRC`

- `ok:true` is not acceptance. Verify saved/reloaded geometry, counts, nets, and rule results from fresh reads.
- If an all-pages native check returns `INTERNAL_ERROR`, fall back to per-page strict native DRC and record the tool error honestly; never report the errored call as a pass.
- After any source text/title-block fix, re-export every affected derivative and replace stale hashes.

## Design Reasoning Loop

`意图 → 拓扑 → 计算 → 最坏情况 → 仿真 → 实现 → 实测 → 记录`

- Check datasheet hard limits and single-supply/control-law operating points before freezing a topology.
- An independent review may reject the first topology; record superseded designs and risks.
- Frozen netlist is the sole truth; retire stale component/refdes tables.
- Behavioral simulation proves direction and magnitude only, never sign-off.

## Stage Gates

Apply W0–W12 from the company Skill with the EDA expansion in `references/schematic-pcb-workflow.md` and the concrete checks in `references/field-lessons.md`.

- Silkscreen is part of correctness: all designators, polarity, pin-1, diode cathode, connector polarity, bypass, and test-point labels. Measure live readback bboxes; swap pad width/height for 90°/270° rotation; keep hard thresholds separate from planning targets.
- BOM and docs derive from the native source export. Audit UTF-16/TAB BOMs by expanded designators, supplier-part coverage, duplicates, and PCB MPN parity; verify exported PDFs/native archive text for missing or garbled titles.
- Release validation binds manifest, ZIP CRC/inner manifest, archive SHA-256, and Downloads copy byte parity.
- A free-coupon/order gate requires verifying the real order page and explicit user authorization. Never submit order or payment on your own; stop and report if eligibility cannot be verified.

## Stop Conditions

Stop on identity ambiguity, unverified library identity, hash drift, concurrent EDA writes, connector loss with unclear state, save/reload failure, new real DRC violations, unconnected nets, unverifiable coupon/order eligibility, or user pause.

## Honesty Boundaries

- 仿真与实测分开表述。
- Static checks are not native DRC.
- Routing completion is not manufacturing release.
- Tool errors are not passes.
- Deviations require residual risk and closure conditions. No board change without user decision.
- QA must recompute headline numbers and search for stale claims.

## Resources

Load references on demand: `field-lessons.md`, `schematic-pcb-workflow.md`, `toolchain.md`, `dfm-and-layout.md`, `tool-catalog.md`, `circuit-design-reasoning.md`, `audio-analog-appendix.md`, `tool-development-standard.md`.
General reference retrieval lives in the easyeda-agent skill: `C:\Users\qweQW\.agents\skills\easyeda-agent\references\case-library.md` and `scripts/case-library.py` (802 local design cases; offline search/show/extract). Treat them as reference only — the live EasyEDA library and readback remain authoritative.

Copy templates from `assets/templates/`. Run core scripts from `scripts/`:

| Check | Command |
|---|---|
| Normalize native DRC | `python scripts/normalize_native_drc.py <drc.json> --output <report.json>` |
| Audit native BOM | `python scripts/audit_native_bom.py <bom.csv> [--pcb-dump <pcb.json>] [--expect-component-count N] --output <report.json>` |
| Audit silkscreen geometry | `python scripts/audit_silkscreen_geometry.py --pcb-dump <pcb.json> --silk <silk.json> [--fail-on-target] --output <report.json>` |
| Audit PDF/export text | `python scripts/audit_export_text.py --pdf <a.pdf> ... --expect-map <expect.json> --output <report.json>` |
| Audit delivery bundle | `python scripts/audit_delivery_bundle.py --source <dir> --archive <zip> --copy <path> --release-manifest <json> --output <report.json>` |
| Design report | `python scripts/make_design_report.py <report.json> ...` |

Every core script supports `--root`, `--expect-source-sha256`, and exclusive `--output` creation, and exits non-zero on failure. Repair and compact tools are reference-only unless a new reviewed task authorizes them.
