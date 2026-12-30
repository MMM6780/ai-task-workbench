# 通用电子设计案例库索引

- `catalog.json`：本地 D94 案例库（802 个编号案例）的离线索引，由 `scripts/case-library-scan.py` 生成。
- 使用：`python scripts/case-library.py search|show|extract|stats`（见 `references/case-library.md`）。
- 字段：`id` 编号、`title` 标题、`keywords` 标题关键词、`archive` 相对 `sourceRoot` 的压缩包路径、
  `bytes`、`tags`（schematic/pcb/code/doc/image/other）、`extensions` 内部扩展名统计、
  `fileCount`、`files`（前 60 个成员名样本）。
- 源目录默认在索引的 `sourceRoot`，可用 `EASYEDA_CASE_LIBRARY` 环境变量覆盖。
- 内容为第三方下载资料：只读/解压查看，不执行压缩包内程序；器件与封装必须用现场 EasyEDA 库核实。
