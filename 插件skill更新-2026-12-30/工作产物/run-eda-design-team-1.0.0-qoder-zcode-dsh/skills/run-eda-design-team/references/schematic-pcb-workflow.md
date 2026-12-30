# Schematic and PCB Workflow

## W0–W12 EDA Expansion

| Gate | EDA task | Required artifact | Pass condition |
|---|---|---|---|
| W0 | Freeze requirements, red lines, coupon/order eligibility assumptions | Requirement record | No ambiguity; sensitive actions need user authorization |
| W1 | Freeze baseline and authority source | Hash manifest and checkpoint | Traceable, schema-valid, restorable |
| W2 | Verify toolchain identity | Health and identity evidence | Unique, live, readable; reattach re-resolves identity |
| W3 | Define architecture | Signal chain, power tree, module boundaries | Datasheet limits and independent review closed |
| W4 | Calculate and analyze | Design intent and calculation records | Every choice justified; operating points checked at real rails |
| W5 | Implement schematic | Source data, symbols, pins, nets, NC | Matches frozen netlist; stale planning tables retired |
| W6 | Verify schematic | Native ERC/DRC, pin netlist, bridge checks | Zero fatal/error; per-page fallback if all-pages errors |
| W7 | Lay out and freeze mechanics | Board, holes, interfaces, keepouts | Geometry passes; return path planned |
| W8 | Route power and signals | Tracks, vias, pours, return paths | Connected, 0 ratlines, no real violation |
| W9 | Verify PCB and DFM | Native DRC, independent DFM, silkscreen audit, deviations | Errors closed or user-accepted with residual risk |
| W10 | Synchronize derivatives | KiCad, BOM, netlist, panel, PDFs, native archive, import ZIP | Same source and fresh hashes; text/charset audited |
| W11 | Independent QA | Regression, recomputed numbers, render, evidence matrix | Zero failures/errors; no stale claims |
| W12 | Release and archive | Manifest, ZIP, delivery copy, rollback archive | CRC/hash/byte identity; real coupon/order gate verified |

## Schematic Gate

- Freeze the netlist once; derive pages, connections, BOM, and checks from it. Retire stale `PLANNED_COMPONENTS`/`MOVED_REFS`-style tables.
- Preserve every physical pin; unknown is not NC; list explicit no-connects.
- Verify net name, pin number, and functional ownership separately.
- Read every schematic page deeply. Check label boxes on 10-unit pin spacing, anchors inside bounds, marker boxes off devices, floating pins, wire contact, bridges, crossings, wire-over-pin.
- New parts require verified library identity. Stop when custom-library identity cannot be resolved.
- Native `schematic.check {allPages:true}` may return `INTERNAL_ERROR`; fall back to per-page strict native DRC and record the error. Never call an errored check a pass.
- Drawing-frame title blocks and free text are separate objects. Fix frame fields with typed actions, then save → reload → fresh readback on every page; a clean free-text title is not evidence the frame is clean.

## PCB Gate

- Freeze outline, mounting holes, and interface pinout.
- Plan return-path continuity before routing. A generated pour may be fragmented; audit connectivity and rescue stranded pads/islands when found.
- Verify explicit power width, return paths, and via geometry.
- Route long interface nets, then power, then short/local nets; record blockers when a route fails. Do not densify blindly.
- The router's physical model must match real pad/via/hole geometry. Validate planned segments and vias against live geometry; replace a wrong model (v1 → v2) rather than patching symptoms.
- Review high-impedance nodes, sensitive nets, and long parallel coupling.
- Classify decoupling capacitors by function before moving them.
- Base power pours on current, voltage-drop, thermal, and return-path analysis.
- Iterate real native DRC to zero and confirm ratlines = 0; record moved components and rule source.
- Report native DRC and independent DFM separately.

## Silkscreen Gate

- Required coverage: every designator, capacitor polarity, pin-1 dots, diode cathode `K`, connector supply polarity, bypass/function labels, test-point function labels, and build notes such as MLCC voltage/derating.
- Measure live readback bboxes; never trust font-size multipliers or estimates. Use `pad_bbox` rotation swap (90°/270°) for pad AABB.
- Keep hard and planning thresholds separate (case: hard 0.15 mm silk-to-pad/text, planning 0.20/0.25 mm; hard edge audit 0.60 mm, planning 0.30 mm). Report pairs between them as deviations.
- Document residual risk and closure condition. Get an explicit user decision before changing the board; if the user chooses no board change, do not quietly move silkscreen.

## Derivative and QA Gate

- Re-export all derivatives after any source text/title fix; old hashes are stale.
- Audit native BOMs by encoding/delimiter, expanded designator count, quantity agreement, Supplier Part coverage, duplicates, and PCB dump MPN parity. Retire outdated component lists.
- Audit PDF/native archive text for expected Chinese titles and replacement characters, not only layout.
- Independent QA recomputes headline numbers (minimum gaps, counts, hashes), searches for stale sentences, and owns its findings; the implementer updates evidence files and reruns QA.

## Release Gate

- Release manifest binds archive bytes/SHA-256, member count, inner manifest, and all checks. Verify ZIP CRC, inner-vs-source byte parity, and Downloads copy hash.
- Coupon/order parameters stay locked unless the user orders a board change. Verify the real order page; if coupon settlement cannot be verified or is unusable, stop and report. Never order or pay without explicit user authorization.
