# EDA Design Team

A cross-platform plugin (Qoder / ZCode / DeepSeek Harness) containing the `run-eda-design-team` Skill.

## Included

- Circuit design reasoning and W0–W12 EDA gates, including the field-hardened lessons from a full EasyEDA Pro analog compressor delivery (`references/field-lessons.md`).
- EasyEDA, easyeda-agent, lceda-pro, and KiCad tool contracts with live-state, connector-loss, native API fallback, and no-GUI rules.
- General electronics scope (analog, audio, power, MCU, communications, sensors — not only effects pedals) with easyeda-agent's offline 802-case reference library for similar-design retrieval.
- Schematic, PCB, routing, silkscreen, DFM, deviation, derivative, QA, coupon/order, and release workflows.
- Generic validators, KiCad checker/renderer, evidence aggregator, release packager, and design report generator.
- Five field-proven audit tools with contracts and tests: native DRC normalizer, native BOM auditor, silkscreen geometry auditor, PDF/export text auditor, and delivery bundle auditor.
- Tool contracts and reusable JSON templates.

## Usage

Invoke `/run-eda-design-team` for schematic, PCB, analog, audio, power, or hardware delivery work. The Skill calls `run-engineering-company` for company governance; install both plugins for the full workflow.

## 跨平台安装

本 ZIP 保留完整 Qoder 插件内容，并额外包含 ZCode 清单、ZCode 本地市场元数据和 DeepSeek Harness 原生 bundle。先解压，再按目标平台选择一种方式。

### Qoder

直接导入本 ZIP，或在 Qoder 的扩展管理中选择本地插件 ZIP。安装后启用 `run-eda-design-team`。

### ZCode

1. 解压本 ZIP。
2. 在 ZCode 插件市场中选择“添加本地市场”。
3. 选择包含 `marketplace.json` 的解压目录。
4. 安装 `run-eda-design-team`。

### DeepSeek Harness

需要 Node.js 和已配置的 DeepSeek Harness。进入解压后的插件根目录，执行：

```bash
dsh plugin --profile <配置名> add .
```

首次使用会自动创建该 profile；之后用 `dsh --profile <配置名>` 启动。

该目录包含 `package.json`、`cordis.patch.yml` 和 `index.js`，DSH 会通过 Skill provider 注册 `run-eda-design-team`，同时保留 `references/`、`scripts/` 和 `assets/` 等支撑文件。

如果只需要 Skill 而不安装 DSH bundle，可把 `skills/run-eda-design-team` 复制到 `~/.dsh/skills/`（用户级）或项目的 `.dsh/skills/`（项目级）。

## Tools

Run core scripts from `skills/run-eda-design-team/scripts/`:

```sh
python scripts/normalize_native_drc.py drc.json --output drc_report.json
python scripts/audit_native_bom.py bom.csv --pcb-dump pcb_dump.json --expect-component-count 136 --output bom_report.json
python scripts/audit_silkscreen_geometry.py --pcb-dump pcb_dump.json --silk live_silk.json --output silk_report.json
python scripts/audit_export_text.py --pdf a.pdf b.pdf --expect-map expect.json --output text_report.json
python scripts/audit_delivery_bundle.py --source delivery --archive release.zip --copy copy.zip --release-manifest release.json --output bundle_report.json
```

All five exit non-zero on failure, bind input hashes with `--expect-*-sha256`, confine paths with `--root`, and refuse to overwrite with `--output`.

## Dependencies

Python 3 is required. PyMuPDF (`pymupdf` or `fitz`) is required only for PDF text extraction in `audit_export_text.py`. Pillow, Matplotlib, and ReportLab are optional for rendering and report generation.

## Validation

All 11 tool contracts pass `validate_eda_contract.py`; the Skill test suite runs 17 focused tests (`python -m unittest discover -s tests -v`), covering contract validation and success, invalid input, hash mismatch, path escape, and overwrite refusal for every new tool. The DeepSeek Harness adapter has 1 additional test (`npm test`).
