# Field Lessons: Native EDA Full Chain

Hard-won rules from the DUALSHIFT analog compressor project (EasyEDA Pro 4.1.105, easyeda-agent 1.21.0, 7 schematic pages, 136 components, 74 nets, 100×56 mm 2-layer PCB). Numbers are case evidence, not universal limits.

## W0 Requirements and assumptions

- Freeze every assumption that changes cost, enclosure, finish, or manufacturing eligibility in the requirement record. Unfrozen assumptions (silkscreen color, enclosure series, oil color) reopen later as change requests.
- Read promo/free-coupon rules before architecture freeze, not at release. Record eligibility parameters and the exact real-order-page check as a gate.
- Validate evidence schema with the real validator on first write. A missing `sourceSha256` field blocked W0 until fixed; do not hand-wave schema failures.
- Separate user-authorized decisions from agent proposals. No order, payment, upload, or shared-system change without explicit authorization.

## W1–W2 Baseline and toolchain

- Treat disconnected connectors, daemon restarts, and windowId changes as normal states to verify, not obstacles to guess around. Re-resolve project/document identity from live readback after every reattach.
- Launch detached helpers (for example daemon processes) so agent tool calls do not hang. Record health/version evidence and a restorable checkpoint before mutations.
- No desktop GUI automation when typed agent/CLI/MCP design actions exist. If the connector is disconnected, stop or report the exact recovery step; never guess that a write succeeded.
- Read live state before every mutation batch and again after it. Stale dumps, cached window IDs, and old tab IDs are not evidence.

## W3–W4 Architecture and calculation

- Check datasheet hard limits before freezing topology. Example: LM13700 total supply needs 10–36 V, so direct 9 V operation fails; the design kept external 9 V center-negative input and added an internal 12 V boost + 11 V LDO rail, accepting switching-noise and startup risks that must be tracked.
- Independent review may reject the first topology. A single-OTA dynamic EQ could not satisfy light-pick flat and heavy-pick bright/tight; redesign used a second LM13700 plus dual V/I current sinks. Record superseded designs and decision dates.
- Verify control-law and output-stage operating points at the actual single-supply rails. An early law saturated negative and produced ~0.49 V instead of the intended window; redesign used a positive reference inverting attenuator + NPN current sink and fixed a shared-NET error where op-amp +IN/-IN/OUT were tied together.
- Behavioral Python simulation proves direction and magnitude under assumptions only. Without vendor PSpice/ngspice models, tolerance corners, or hardware, it is not sign-off. Keep risk IDs (simulation, model, startup, noise) open until bench tests close them.

## W5–W6 Schematic and netlist

- The frozen netlist is the sole truth. Retire stale planning tables (`PLANNED_COMPONENTS`, `MOVED_REFS`) and derive pages, connections, BOM, and checks from the frozen structure; otherwise page ownership conflicts appear late.
- Typed schematic builders must handle geometry: 10-unit pin spacing makes label boxes overlap adjacent pins; stagger/destagger labels, raise left-region anchors into bounds, and keep marker boxes off devices. Re-read bounding boxes and connections after apply/repair.
- Preserve every physical pin; explicit NC list is a design decision, not "unknown". Verify page ownership, pin numbers, net names, and true no-connects independently.
- Native `schematic.check {allPages:true}` may return `INTERNAL_ERROR (Check pin API did not return an array)`. Fall back to per-page strict native DRC, report the tool error honestly, and do not call an errored all-pages call a pass.
- Free-text page titles and drawing-frame (`Drawing-Symbol_A4`) title blocks are separate objects. Fix frame fields with typed `modifySchematicPageTitleBlock(..., {Name:{showTitle:false, showValue:true, value:"<Chinese>"}})`, then save → reload → fresh readback on every page.

## W7–W8 PCB layout, routing, and pours

- Plan return-path continuity before routing density. Dense placement fragmented the ground pour; recovery took repeated rescue plans to reconnect stranded components and pour islands (44 stranded components / 48 fragments in one case). Do not assume a pour is continuous just because it was generated.
- Route long interface nets first, then power, then local/short nets; keep a blocker table. When a route fails, identify the blocking geometry or net instead of blindly densifying the grid.
- The router's physical model must match actual geometry. A* v1 used wrong via/gap dimensions for 7 hops and was replaced by A* v2; verify every planned segment/via against live pad, hole, and copper obstacles before applying.
- Apply explicit native DRC rules, iterate real violations to zero, then confirm ratlines = 0. Record component move deltas and every rule source. Routing completion is not DFM or manufacturing release.

## W9 Silkscreen and DFM

- Silkscreen is part of correctness, not decoration. User-reported missing capacitor polarity and unclear resistor/amplifier locations required: every designator visible, capacitor polarity, pin-1 dots, diode cathode `K`, 9 V DC center-negative polarity, TRUE BYPASS, functional test-point labels, and MLCC notes.
- Measure rendered readback bboxes; do not trust font-size multipliers. A 0.62× font estimate under-measured actual glyphs (~0.72×), and TP pad/string sizes differed from estimates. Apply moves only after live bbox readback and re-audit.
- AABB checks must swap pad width/height for 90°/270° rotation. Without the swap, three false overlaps appeared (C13↔RV4.4, R48↔RV1.4, U6↔J2.3).
- Keep hard thresholds and planning targets separate. The hard silk-to-pad/text threshold was 0.15 mm (5.906 mil) and edge audit 0.60 mm (23.6 mil); planning targets were 0.20 mm refdes / 0.25 mm functional. 36 pairs in 0.161–0.25 mm were documented deviations, not hard failures and not silently rounded away. Real global minimum was 6.339 mil (K/D5↔R61.1) while refdes minimum was 6.549 mil (J1↔J1.b); a QA round caught the earlier misstatement.
- Present deviations to the user for a board-change decision. If the user accepts no board change, record residual risk and closure condition; do not quietly edit the board.

## W10–W11 Source exports, derivatives, and QA

- Retire old component lists. A 123-item list still carried obsolete refdes/values after the final design reached 136 components. Derive BOM and docs from native source export; verify all designators and unique supplier parts, not just totals.
- Native BOM CSV from EasyEDA Pro can be UTF-16LE + TAB with a blank `Value` column and grouped designator rows. Audit expanded designator count, quantity agreement, Supplier Part coverage, duplicates, and MPN parity against the live PCB dump.
- After any source text/title fix, re-export all derivatives (PDFs, native project archive, previews, Gerber/assembly files as applicable) and store new hashes. Old derivative hashes are stale by definition.
- `schematic.export.image` can wedge with `DISPATCH_FAILED` / context deadline and leave a stuck progress toast. Clear the current document with `doc reload`, then use CLI fallback `easyeda sch export-image --format pdf --scope page --page <uuid>`. Verify the newly exported PDFs actually contain the expected Chinese strings.
- Audit every artifact layer: live readback, PDF text, native archive text, preview image, BOM, manifest. A clean free-text title does not prove the frame title is clean; a clean live view does not prove exports are fresh.
- Independent QA must recompute headline numbers and search for stale sentences. Fix false claims immediately, update the evidence file that carried them, and re-run QA; never edit QA-owned findings.

## W12 Release, coupon gate, and handoff

- Release manifest should bind archive path, bytes, SHA-256, member count, inner manifest verification, and all checks. Verify CRC and byte parity between delivered source and archive; copying to Downloads is not complete until the copy hash is re-read.
- Coupon/order gate: lock board parameters first, then verify the real order page reduces payable amount to zero. easyeda-agent exposes order placement, not coupon/settlement queries. If the real page cannot be verified or coupon is unusable, stop and report; never submit order or payment without explicit user authorization.
- When delivering a new version, remove only your earlier copy of that same deliverable in Downloads after verifying the new one. Never delete unrelated user files.
- Final report states absolute paths, real counts/tests, verified evidence level, and every unfinished native/manufacturing/hardware item. No "production ready", "better than commercial", or measured-performance claims from simulation or static checks.

## Tool mapping used for this project

| Field problem | Shipped generic tool |
|---|---|
| Parse native DRC with log prefix, nested nativeResult, tool errors | `scripts/normalize_native_drc.py` |
| Native UTF-16 BOM coverage/duplicates/PCB MPN parity | `scripts/audit_native_bom.py` |
| Rotation-aware silkscreen/pad gap and edge audit from live readback | `scripts/audit_silkscreen_geometry.py` |
| Missing/garbled Chinese title-block and PDF text audit | `scripts/audit_export_text.py` |
| SHA256SUMS + release ZIP + copy + outer manifest parity | `scripts/audit_delivery_bundle.py` |

Project-specific routing, rescue, and EPRO2 pickle parsers remain reference-only: they encode one board's geometry. Reuse their method (live geometry, hash-bound inputs, fresh readback) rather than hardcoded values.
