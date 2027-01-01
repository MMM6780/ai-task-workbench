# 可复用成果分类目录

想直接用，先从[免安装提示词](skills/README.md)里选一段复制给 AI。常用 Codex 时可以[下载七项常用技能](skills/shopping-skills.zip?raw=true)。独立工具按需下载，无需克隆整个仓库。

[全部技能目录](skills/CATALOG.md) · [完整版下载](skills/all-skills.zip?raw=true) · [中文消息助手](skills/chat-ime/README.md) · [页面数据核对](skills/page-api-data-reading/SKILL.md) · [教程视频笔记](skills/bili-video/SKILL.md)

| 类别 | 能帮你完成什么 | 从哪里开始 |
| --- | --- | --- |
| 01 精准用词 | 把口语需求写成有明确结果和边界的指令 | [在线手册](prompt-guide/README.md) · [31 页 PDF](prompt-guide/guide.pdf?raw=true) · [离线检索包](prompt-guide/guide.zip?raw=true) |
| 02 购物决策 | 先确定型号和配件，再核实二手商品、卖家与验货条件 | [产品选型与兼容性验证](skills/product-selector/SKILL.md) · [闲鱼选购与核价](skills/xianyu-scout/SKILL.md) |
| 03 采购执行 | 将已选商品导入同一张清单，核对数量、预算并按平台分组 | [采购清单与合并结算](skills/shopping-cart/SKILL.md) · [合单采购台](shopping-desk/README.md) · [下载采购台](shopping-desk/shopping-desk.zip?raw=true) |
| 04 技能与平台搭建 | 将一套做法做成技能、本地平台或两者组合 | [搭建标准](skills/skill-platform-builder/SKILL.md) · [模板及生成器用法](templates/README.md) |
| 05 桌面与设备工具 | 快速定位对话，检查显示器实际接收的信号 | [悬停关键词](hover-keyword/README.md) · [下载源码包](hover-keyword/hover-keyword.zip?raw=true) · [4K 信号检查](display-check/README.md) |
| 06 测试与发布 | 重跑测试，排除私人资料，核对源码、下载包和发布状态 | [采购台测试](shopping-desk/tests/) · [归档与发布清单](templates/PUBLISHING.md) |

## 01 如何让指令更准确

用 `$precise-prompt` 把日常说法译成 AI 指令，再用大白话回译，检查有没有遗漏或改变原意。[精准提示词翻译器](skills/precise-prompt/README.md) · [免安装提示词](skills/precise-prompt/PROMPT.md) · [下载独立技能包](skills/precise-prompt.zip?raw=true) · [Windows 翻译按钮](skills/precise-prompt/windows/README.md) · [下载按钮源码包](skills/precise-prompt-windows.zip?raw=true)

手册收录 25 类、300 个词条，另有 12 条常用短句、24 组易混词和 6 组改写。解压离线包后打开 `guide.html`，可搜索口语说法、组合条件并复制。优先保留对象、动作、约束、交付物和停止条件。

> 对比这两款显示器。按我的接口核对实际可用的刷新率，给一个首选，标出仍需实测的部分。先别下单。

## 02 如何从选型接到验收

可以单独启动任一技能，也可以把上一步确认的规格交给下一步。跨会话使用时，带上已确认的型号、预算和硬条件。

| 可以直接说 | 处理方式 |
| --- | --- |
| 帮我选型，去验证 | 核对型号和版本，区分标称参数、实测结果与推断，给出首选及改选条件 |
| 一次配齐 | 核对接口、方向、线长、随附配件与已有物品，分开列必需品和备用件 |
| 去闲鱼找，哪个更合适 | 承接选型条件，比较总价、成色、来源与售后，明确支持验货宝时适当加分 |
| 我买了 | 仅停止该项找货，保留验收依据，列出收货时的核对项 |

## 03 如何减少逐件购买的操作

用 `$shopping-cart` 生成四列清单，导入采购台，核对勾选、规格和总需求量。打开 `index.html` 可离线整理。需要浏览器协助时见[启动说明](shopping-desk/README.md)和[可选 CDP 模式](shopping-desk/CDP.md)。

- 京东可尝试核对已有数量并补差。读不到购物车明细或遇到验证时停止。
- 淘宝和天猫共用一组，自动加购为实验功能。规格不明确时逐件核对。
- 拼多多和闲鱼提供商品页及二维码，由使用者逐件确认。商品码并非付款码。

跨平台合计仅作预算。能否一次付款由各平台的结算页面决定。登录、提交订单和支付由使用者完成。离线测试未覆盖真实账号的完整结算流程。

## 04 如何让新会话接手另一项工作

> 用 $skill-platform-builder 把【任务】做成技能和本地平台。保留中文名称、免安装用法和示例，补齐真实业务逻辑，用虚构数据测试正常、异常和重复执行，交付源码、启动入口和验证结果。

按需把“技能和本地平台”改成其中一项。生成器提供起点，具体任务仍需实现并验收。

需要持续改进时，可用[任务复盘与技能更新](skills/README.md#任务复盘与技能更新)。每次交付前对照目标和结果，支持的做法按场景复用，遇反例撤回，未验证的结论单独标注。新生成的技能自带独立的经验页。

## 05 如何使用两项 Windows 工具

- 解压悬停关键词包，按说明运行 `Start-Windows.cmd`。鼠标停在 Codex 对话刻度时，独立托盘程序在原预览旁显示一个短词。关键词由本地规则提取，可能有偏差。
- 在连接外屏的电脑上运行 [Check-4K.cmd](display-check/Check-4K.cmd)，核对当前信号、刷新率、输出格式和位深。脚本只读，无法单独证明线材性能、是否跳帧或长期稳定性。

## 06 如何持续归档

按[发布清单](templates/PUBLISHING.md)核对新增和变更文件。用虚构数据验证，按允许的文件范围打包，排除个人清单、账号、会话和截图。在授权范围内发布后，从公开入口重新下载比对，分别记录公开版本与上游合并状态。后续更新可沿用同一清单，需要明确触发。
