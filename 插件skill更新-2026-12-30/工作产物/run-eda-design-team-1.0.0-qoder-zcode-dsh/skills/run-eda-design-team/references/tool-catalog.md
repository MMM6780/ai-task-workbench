# Tool Catalog

## 核心 Core

| Original tool | Generic replacement | Reason |
|---|---|---|
| `pcb_layout.py` | `check_kicad_pcb.py` | High reuse; remove project defaults |
| `render_pcb.py` | `render_kicad_pcb.py` | High reuse; explicit title/output |
| `generate_verification_results.py` | `aggregate_evidence.py` | Manifest-driven evidence checks |
| `package_release.py` | `package_release.py` | Generic whitelist and safe packaging |
| `make_pdf.py` | `make_design_report.py` | Generic JSON-driven report with aspect-preserving images |
| DUALSHIFT `parse_drc_native.py` / `parse_drc_after_import.py` | `normalize_native_drc.py` | Contract tests; log prefix, nested `nativeResult`, error status, mil normalization |
| DUALSHIFT `w10_epru_bom.py` (BOM checks) | `audit_native_bom.py` | Contract tests; UTF-16/TAB, grouped designators, LCSC coverage, PCB MPN parity |
| DUALSHIFT inline silk bbox audit | `audit_silkscreen_geometry.py` | Contract tests; live bboxes, rotation-aware pad AABB, hard vs planning thresholds, edge audit |
| DUALSHIFT PDF title audit | `audit_export_text.py` | Contract tests; PyMuPDF extraction, frozen Chinese/glob expectations, forbidden regex, U+FFFD |
| DUALSHIFT release ZIP parity | `audit_delivery_bundle.py` | Contract tests; SHA256SUMS, ZIP CRC/inner manifest, source/ZIP/copy byte parity, outer manifest |
| `design_values.py` | Future pure-function module | No project coupling |

Core scripts live in `scripts/` with matching `*.contract.json` and tests in `tests/test_eda_tools.py`.

## 可选 Optional

| Original tool | Use |
|---|---|
| `pcb_router.py` | Two-layer routing with explicit rules |
| `generate_kicad_modern.py` | Modern schematic and import package |
| `make_spice.py` | SPICE generation and execution |
| `simulate_design.py` | AC and clipping analysis |
| `touch_air_analysis.py` | JFET and control-envelope analysis |
| `generate_perfboard.py` | Perfboard layout and wiring |
| `compare_live_frozen.py` | Live/frozen project comparison |

## 参考 Reference-only

| Original tool | Reason |
|---|---|
| `repair_pcb.py` | Hash- and geometry-specific repair |
| `repair_eprj2.py` | Project-specific archive repair |
| `compact_schematic.py` | Fixed module and page topology |
| `analyze_tone.py` | Fixed circuit values |
| `generate_kicad.py` | Hardcoded legacy circuit |
| `validate_design.py` | Fixed counts and part-specific checks |
| DUALSHIFT `build_*`, `plan_*`, `astar_route_v2.py`, `generic_route.py`, `analyze_gnd_graph_v16.py`, `rescue_*.py`, `query_library.py` | Encode one board's geometry/library; reuse method only |
| DUALSHIFT `.epru` pickle parsers | Native archive internals are version-specific; prefer native exports/live dumps |

Reference-only tools may be adapted only through a new reviewed task with fresh tests and hash-pinned inputs.

## Tool Command Reference

| Script | Required args | Optional |
|---|---|---|
| `normalize_native_drc.py` | `input` JSON | `--max-violations`, `--root`, `--expect-source-sha256`, `--output` |
| `audit_native_bom.py` | `bom` CSV | `--pcb-dump`, `--expect-component-count`, `--root`, `--expect-source-sha256`, `--output` |
| `audit_silkscreen_geometry.py` | `--pcb-dump`, `--silk` | `--hard-mil`, `--target-mil`, `--edge-min-mil`, `--fail-on-target`, `--root`, `--expect-source-sha256`, `--expect-silk-sha256`, `--output` |
| `audit_export_text.py` | `--pdf ...` or `--text-json` | `--expect-map`, `--forbid-map`, `--ignore-case`, `--include-text`, `--root`, `--expect-source-sha256`, `--output` |
| `audit_delivery_bundle.py` | `--source` | `--manifest-name`, `--archive`, `--zip-root`, `--copy`, `--release-manifest`, `--expect-archive-sha256`, `--root`, `--output` |

All five scripts exit `0` on pass, `2` on failure/invalid input, refuse overwrite via exclusive `--output`, reject path escape via `--root`, and verify `--expect-*-sha256` bindings.
