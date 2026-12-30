# EDA Toolchain Contract

## Tool Roles

| Tool | Role | Allowed use | Boundary |
|---|---|---|---|
| EasyEDA Pro | Native design authority | Schematic, PCB, native ERC/DRC | Typed writes plus save/reload |
| easyeda-agent | Typed EasyEDA interface | Identity, read, modify, DRC, snapshot | No guessed UUID or unsafe bypass |
| easyeda-agent case library | Offline reference retrieval (802 cases) | `scripts/case-library.py search/show/extract` for similar circuits, papers, code, schematics | Untrusted third-party reference only; never execute archive contents; verify parts/pins/footprints live |
| lceda-pro | Local project lifecycle | Open `.eprj2/.epro2`, session checks | Not a substitute for missing design APIs |
| KiCad | Derived and independent check | Compatibility export, static analysis | Never overwrite the authority source |
| Python checkers | Independent validation | Geometry, connectivity, DFM precheck | Not native DRC |
| Board-house tools | Manufacturing validation | Gerber, drill, placement, DFM | Not replaced by local checks |

## Preflight

1. Run health and verify daemon/connector versions. Detached helpers must not block agent tool calls.
2. Resolve exactly one project and document identity from live readback.
3. Read the current object inventory and rules.
4. Record source hashes, schema-validated baseline, and a rollback checkpoint.
5. Confirm the required typed actions exist.
6. No OS GUI/computer-control automation when typed agent/CLI/MCP actions exist. No guessing EDA state when disconnected.

## Case Library Reference (easyeda-agent skill)

The easyeda-agent skill (installed at `C:\Users\qweQW\.agents\skills\easyeda-agent`, current v1.28.0) ships an offline index of 802 electronics design cases (MCU, power, motor, communications, sensors, papers, schematics, PCB, code). Use it before freezing a topology; it covers general electronics, not just audio/effects pedals.

```bash
python "C:\Users\qweQW\.agents\skills\easyeda-agent\scripts\case-library.py" stats
python "C:\Users\qweQW\.agents\skills\easyeda-agent\scripts\case-library.py" search 单片机 温度 --tag schematic --ext .schdoc
python "C:\Users\qweQW\.agents\skills\easyeda-agent\scripts\case-library.py" show <id>
python "C:\Users\qweQW\.agents\skills\easyeda-agent\scripts\case-library.py" extract <id> --out "<isolated temp dir>"
```

Boundary: case archives are untrusted third-party material — read/extract only into an isolated temp directory, never run `.exe/.bat`/scripts from them, and never treat old schematics as verified data. Component identity, pins, footprints, and parameters must be confirmed against the live EasyEDA library and fresh readback. Full rules: `C:\Users\qweQW\.agents\skills\easyeda-agent\references\case-library.md`.

## Write Loop

`identity → typed action → fresh read → save → reload → fresh read → native DRC`

- `ok:true` is not acceptance.
- `saved` must be boolean `true`.
- Fresh readback must verify identity, geometry, nets, and counts.
- After connector loss, daemon restart, or windowId churn, re-resolve identity and inspect state before retrying. Never assume a write landed.
- Batch reads first; apply mutations in small verified groups; re-read after each group.

## Known Native Quirks and Fallbacks

- `schematic.check {allPages:true}` may return `INTERNAL_ERROR (Check pin API did not return an array)`. Fall back to per-page strict native DRC; report the tool error. Use `scripts/normalize_native_drc.py` to parse log-prefixed/nested responses and keep `INTERNAL_ERROR` out of pass.
- Free-text titles and drawing-frame title blocks are separate objects. Fix the frame with typed title-block actions, then save → reload → readback every page.
- `schematic.export.image` can wedge with `DISPATCH_FAILED`/context deadline and leave a stuck progress toast. Recover the current document with `doc reload`, then use CLI export fallback (e.g. `easyeda sch export-image --format pdf --scope page --page <uuid>`), and verify the exported PDF text.
- Native BOM CSV can be UTF-16LE + TAB with grouped designators and a blank `Value` column. Parse with `scripts/audit_native_bom.py`; do not assume UTF-8/comma or one row per component.
- Native `.epro2` is a ZIP of `IMAGE/`, `project2.json`, and `<project>.epru`; pickle-derived data is reference-only for one project. Prefer native exports and live dumps as evidence.
- Native DRC payloads may be top-level or under `result`, simplified or `nativeResult.violations`, with x/y at 1/10 scale in raw native leaves. Normalize before comparing or reporting.

## Forbidden

- Guessing library/device/project/document UUIDs or window IDs.
- GUI canvas editing instead of typed design actions.
- Raw document-source writes as a design substitute.
- `force-unsafe` on a real project.
- Treating autosave or command success as persistence evidence.
- Treating stale dumps, old file hashes, or tool errors as current evidence.
