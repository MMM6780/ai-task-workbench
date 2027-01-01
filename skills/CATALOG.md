# 全部技能目录

**[下载完整版 · 27 项](all-skills.zip?raw=true)**　**[下载常用版 · 7 项](shopping-skills.zip?raw=true)**　[免安装用法](README.md)　[文件校验值](SHA256SUMS)

只想在 Codex 里直接使用，选常用版。想一次保存全部可分发内容，选完整版。两个包都包含相同的七项常用技能和安装器。

- Windows 完整解压后双击 `Install-Windows.cmd`。macOS / Linux 在解压目录执行 `sh install.sh`。重新打开 Codex，再新建会话。
- 安装器跳过已有同名目录。升级时先备份并比较新旧内容，再迁移自己的经验。两个包都不会安装插件、桌面按钮、模型或浏览器扩展。
- 完整版的 `optional/` 另含 20 项。先看依赖，按需复制包含 `SKILL.md` 的单个目录。保留对应许可和来源说明。已有宿主管理的同名技能时优先使用原件，避免重复加载。

## 七项常用技能

| 技能 | 调用示例 |
| --- | --- |
| [精准提示词翻译器](precise-prompt/README.md) | `$precise-prompt 把原话改成可执行指令，再回译给我看。` |
| [产品选型与兼容性验证](product-selector/SKILL.md) | `$product-selector 确认哪些接口能同时满足需求，给一套配齐的方案。` |
| [闲鱼选购与核价](xianyu-scout/SKILL.md) | `$xianyu-scout 对比这几件的成色、验货宝、到手价和风险。` |
| [采购清单与合并结算](shopping-cart/SKILL.md) | `$shopping-cart 扣掉已买的，按平台整理清单和小计。` |
| [中文消息助手](chat-ime/README.md) | `$chat-ime 写一句问客服的话，先给草稿，不发送。` |
| [技能与平台搭建模板](skill-platform-builder/SKILL.md) | `$skill-platform-builder 把这套流程做成技能和离线工具。` |
| [任务复盘与技能更新](skill-review/SKILL.md) | `$skill-review 根据这次验收结果更新本地经验，保留反例。` |

[Windows 翻译按钮](precise-prompt/windows/README.md)和[合单采购台](../shopping-desk/README.md)另行下载。个人订单、聊天记录、账号配置和本地复盘内容均不随包提供。

## 两项公开适配版

| 完整包中的目录 | 用途和依赖 |
| --- | --- |
| [optional/page-api-data-reading](page-api-data-reading/SKILL.md) | 在获准使用的界面、导出文件或官方接口上核对费用。已移除个人案例和站点私有请求细节。 |
| [optional/bili-video](bili-video/SKILL.md) | 为有权处理的教程做口播转写。附通用路径的脚本。需另备 Python、NumPy、sherpa-onnx、FFmpeg 和 SenseVoice 模型。仅在处理允许下载的公开视频时另需 yt-dlp。 |

## 十八项第三方技能

| 完整包中 optional 下的目录 | 数量与技能名 | 来源、许可和使用条件 |
| --- | --- | --- |
| dsh-memory-evolve | 5 项 · `codex-cli-calling`、`grok-cli-calling`、`hermes-cli-calling`、`kimi-cli-calling`、`memory-consolidate` | [来源及许可](https://github.com/csyangwen/dsh-memory-evolve/tree/44b6b3eb65a1d50ceba0afb2c13acdd4a8b81423) · MIT。前四项各依赖相应 CLI。记忆整理项采用本地 v3 说明，较上游 v2 补充归档功能限制，随附原扫描脚本。 |
| dsh-harness-together | 2 项 · `dsh-federated-notes`、`dsh-team-members` | [上游](https://github.com/shkzhang/dsh-together) · [npm 0.1.28](https://registry.npmjs.org/dsh-harness-together/0.1.28) · MIT。与包内生成模板核对一致。需要配套 DSH 工具。 |
| dsh-maoying | 6 项 · `maoying-beat-pacing`、`maoying-foreshadow-discipline`、`maoying-golden-opening`、`maoying-review-checklist`、`maoying-suspense-craft`、`maoying-volume-craft` | [毛颖 0.4.0](https://github.com/lifangjin/dsh-maoying/tree/5ed94f52c8ed63380325a5a356e434ed158ae108) · [npm 来源](https://registry.npmjs.org/dsh-maoying/0.4.0) · MIT。用于小说节奏、伏笔、开篇、审稿、悬念和分卷。 |
| easyeda-api | 1 项 · `easyeda-api` | [JLCEDA 1.1.68](https://github.com/easyeda/easyeda-api-skill/blob/13d68f109617643101de519ef3f34e213e658d69/SKILL.md#L14-L18) 标注 MIT。475 个上游文件逐一核对，另附打包者补充的 MIT 条款说明。需要 Node.js 18+ 和支持扩展的嘉立创 EDA 专业版。运行环境和依赖按上游说明另备。 |
| openai | 4 项 · `imagegen`、`openai-docs`、`skill-creator`、`skill-installer` | Codex 随附技能快照，各目录保留原始 Apache-2.0 许可。适合查阅和迁移，不覆盖客户端内置版本。实际功能仍依赖对应工具和服务。 |

## 其他技能在哪里

- [客户端和插件的 47 项技能](MANAGED.md)按名称和提供方列出。缺少明确的独立分发许可，保留恢复说明。这些条目不计入 27 项。
- [工程与历史版本索引](REFERENCE.md)汇总库内另外 84 个已有的 SKILL.md 路径，包含不同版本、参考工程和示例，未纳入安装器。

## 核验下载

下载后对照仓库中的 [SHA256SUMS](SHA256SUMS)。Windows 在压缩包所在目录运行 `Get-FileHash .\all-skills.zip -Algorithm SHA256`。macOS 使用 `shasum -a 256 all-skills.zip`，Linux 使用 `sha256sum all-skills.zip`。

如需逐文件核验，在解压目录运行 `python verify.py ../all-skills.zip`，按实际位置修改压缩包路径。校验工具使用 Python 3.9 及以上版本的标准库，只读取压缩包和包内的 `CONTENTS.sha256`。包内校验能检出文件差异，核对下载来源仍需比对仓库公布的包摘要。
