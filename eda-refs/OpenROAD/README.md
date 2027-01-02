# OpenROAD（开源数字芯片 EDA 参考）

> 本目录仅作 **参考引用**，不是本工作台的运行依赖。源码遵循上游许可证。

## 项目信息

| 项 | 内容 |
|---|---|
| 项目 | The OpenROAD Project — `OpenROAD` |
| 仓库 | https://github.com/The-OpenROAD-Project/OpenROAD |
| 许可证 | BSD 3-Clause License（见上游 `LICENSE` / `AUTHORS`） |
| 主要语言 | C++（核心）、Tcl（命令接口）、Python（绑定/包装），另含少量 Scala/JS 构建资产 |
| 定位 | 开源、自动化的 RTL → GDSII **数字芯片** 实现流程（Synthesis → Floorplan → Placement → CTS → Routing → Finishing → GDSII） |
| 文档 | https://openroad.readthedocs.io/en/latest/ |
| 下载（zip） | https://codeload.github.com/The-OpenROAD-Project/OpenROAD/zip/refs/heads/master |
| 预编译安装 | `curl -fsSL https://packages.openroad.tools/install.sh \| bash` |
| 构建 | 以 Bazel 为主 |

## 为什么收录

它是与 KiCad / skidl / atopile / tscircuit 等并列的 EDA 参考项目之一，用于观察「AI + EDA」在数字芯片 / 物理实现方向的工程架构与流程编排方式。
**注意**：OpenROAD 面向的是数字集成电路（ASIC）从 RTL 到 GDSII 的流程，**不是 PCB 设计**；与本工作台的 PCB（easyeda-agent）主线属同一大类但不同层级，收录仅作参考与对照，不接入运行链路。

## 相关参考

- OpenROAD-flow-scripts：https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts
- 上游 README：https://github.com/The-OpenROAD-Project/OpenROAD/blob/master/README.md
- 本仓 `eda-refs/download-all.html` 与 `eda-refs/手机一键下载.html` 中已把 OpenROAD 列为第 7 个一键下载项。

## 许可证提示

BSD 3-Clause：允许使用、修改、分发，需保留版权声明与许可证文本；未经授权不得使用项目名称背书。二次分发时请连同上游 `LICENSE` 一起保留。

## 完整源码（Git LFS）

本目录通过 **Git LFS** 托管了 OpenROAD master 源码包：`OpenROAD-master.zip`（318,110,777 字节，sha256 `fcc3d61a871b63494eabb0d62b56d9988a655f3ec9462be6ea0283a735c70e83`）。
克隆本仓库后请先 `git lfs install`，再 `git lfs pull` 取回完整源码。
