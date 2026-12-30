# DFM and Layout Rules

## Geometry

- Check courtyard overlap, pad-to-edge, track width, track clearance, track/via-to-pad, via spacing, and hole clearance.
- Use exact pad and segment geometry; AABB is a fast precheck only and must swap width/height for 90°/270° pads.
- Recheck after every component move or routing group.
- Verify the router's via/gap/pad model against live geometry before applying routes; a wrong physical model falsely fails close hops.
- Confirm ratlines = 0 and real native DRC = 0; record moved components and rule source.

## Power and Return

- Keep supply branches explicit and adequately wide.
- Provide continuous return paths and local GND access.
- Size power copper from current, voltage drop, temperature rise, and transient load.
- Avoid splitting return planes; audit generated pours for fragmentation and stranded pads/islands and rescue them. Do not assume a pour is connected because generation succeeded.

## Decoupling

- Distinguish bulk, entrance, local high-frequency, and bias capacitors.
- Do not move a bulk capacitor merely to silence a distance warning.
- Add or relocate local bypass only when its function and return path are verified.

## Coupling

- Review long parallel runs, high-impedance nodes, input/output paths, control lines, LED lines, and switch nodes.
- Prefer layer changes, spacing, or continuous ground barriers over endpoint-only edits.
- Record retained coupling as an engineering deviation with closure conditions.

## Copper and Silkscreen

- Remove duplicate copper and unexplained stubs.
- Avoid acute copper corners where practical.
- Silkscreen coverage: all designators, capacitor polarity, pin-1 dots, diode cathode `K`, connector supply polarity, true bypass, functional test-point labels, and MLCC/build notes.
- Measure live readback bounding boxes; do not estimate from font size. Glyph metrics, pad sizes, and string sizes can differ from the nominal font.
- Audit with `scripts/audit_silkscreen_geometry.py`: rotation-aware pad AABB, same-side pad filtering, live text/attribute bboxes, Euclidean gaps, and board-edge margin.
- Keep hard limits and planning targets distinct. Example case: hard 0.15 mm silk-to-pad/text (5.906 mil) and edge audit 0.60 mm (23.6 mil); planning 0.20–0.25 mm silk and 0.30 mm edge. Pairs between planning and hard are documented deviations, not failures and not silently rounded away.
- Report global minimum, designator-class minimum, and minimum edge margin separately with the exact items; QA must reproduce them.
- After any move, save → reload → fresh bbox readback → re-audit. Document residual risk and closure conditions; do not change the board after user sign-off without an explicit decision.

## Deviation Contract

Every deviation records finding ID, evidence, technical basis, residual risk, closure condition, owner, status, and reopen trigger.

## Manufacturing Boundary

Local DFM is not board-house DFM. Gerber, drill, placement, enclosure, and physical tests remain separate gates. Coupon/order eligibility is verified on the real order page, never assumed from build parameters.
