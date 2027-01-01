# 语境 01–22 · 按用途选择写法

另见[语境 23–33 与十一项专项复核](dimensions.md)，涵盖空管复诵、专利指代、软件本地化、调查问卷等。

选用时先想三个问题。**谈什么事？谁在对谁说？通过什么形式说？** 再确认这段话最终要让人知道什么或做什么。这个思路参考了 [PETAA 的语域介绍](https://petaa.edu.au/w/English/Functional_Grammar.aspx)及[澳大利亚政府写作手册的语气指南](https://www.stylemanual.gov.au/writing-and-designing-content/clear-language-and-writing-style/voice-and-tone)。

下面是为翻译器整理的实用分类。它们可以重叠，也可以继续扩充。各行链接说明借鉴出处，例句为自拟，迁移到 AI 任务中的处理方式是本技能的设计。来源中的行业权限、法定程序、概率区间、固定格式和附加义务不会自动适用。参考页供查证，平时无需联网。

## 先弄清原话的意思

| 语境与参考 | 借鉴的属性 | 译前判断与用例 |
| --- | --- | --- |
| 01 日常对话与公众说明 · [GOV.UK 清晰用语](https://guidance.publishing.service.gov.uk/writing-to-gov-uk-standards/writing-guidelines/clear-language/) | 可读性与读者意识 | 用读者熟悉的词。给家人解释“缓存”，可以说“把下次可能用到的内容先存一份”。要教会术语时保留“缓存”并解释。 |
| 02 GPT“龙语”与审慎论证 · [社区风格样本](https://github.com/2909603024qwj-spec/gpt-dragon-speak) | 限定范围，主动找反例 | 只在内部检验结论是否说得过满。“两台样机通过”最多支持这两台，不能替全系列背书。对用户直接交代范围，不堆叠免责话。该项目是风格样本，不代表模型运行原理。 |
| 03 法律及制度起草 · [全国人大常委会法工委《立法技术规范（试行）（一）》第14、17、24、25项](https://www.samr.gov.cn/fgs/zfjd/art/2023/art_6e7ad21c6e9243e69b41dee1108d4f73.html) | 权责、适用范围与端点精确 | 义务不能降为建议。注意“除附件外，还交正文”要求两者都交。“三日”和“三个工作日”分别保留。解释任务时可明示义务，直接引文保持原样。 |
| 04 形式逻辑 · [得克萨斯大学奥斯汀分校，必要与充分条件](https://www.cs.utexas.edu/~dnp/frege/subsection-163.html) | 条件方向与反例 | “只有审核通过才可发布”规定必要条件。审核通过后尚未发布，仍符合这句话。别把它写成自动触发。 |
| 05 技术标准与协议 · [RFC 2119 §§1–5](https://www.rfc-editor.org/rfc/rfc2119.html) · [RFC 8174 §2](https://www.rfc-editor.org/rfc/rfc8174.html) | 可辨的约束强度 | 明确采用 BCP 14 时，保留 MUST、SHOULD、MAY 的差别及大小写。SHOULD 有条件可偏离，需要权衡影响。普通英文中的 should 另看语境。 |

## 再分清观点、事实和承诺

| 语境与参考 | 借鉴的属性 | 译前判断与用例 |
| --- | --- | --- |
| 06 公文 · [《党政机关公文处理工作条例》第八、十五条](https://www.miit.gov.cn/xwdt/szyw/art/2020/art_6afb8ee6d07540dcacccbeb47dbc0fd4.html) | 行文目的明确 | 区分汇报、请求批准与通知执行。“把进度报上去”不能自动加上“请批准下阶段计划”。日常沟通不必套用正式文种。 |
| 07 会议纪要 · [会议记录指南](https://www.west-dunbarton.gov.uk/housing/council-housing/tenant-participation/tenants-residents-groups/taking-a-minute-of-your-meeting) | 讨论、决定、待办分开 | “会上有人提议周五上线”保留为提议，不写成“团队决定周五上线”。保留不同意见，没人认领就不指定责任人。 |
| 08 项目管理 · [北爱尔兰财政部，问题管理](https://www.finance-ni.gov.uk/articles/programme-and-project-issues-management) | 区分风险与现状 | “可能延期”仍是风险。“已错过交付日”才是已经发生的情况。不能在汇报中互换。 |
| 09 商务与采购 · [新西兰消费者保护部门，估价与报价](https://www.consumerprotection.govt.nz/general-help/guide-to-buying-smart/quotes-and-estimates) | 保留价格性质与承诺程度 | “估计八百左右”不能变成“报价八百”“预算上限八百”或“已付八百”。只借概念区别，不移用当地规则。 |
| 10 营销与社交媒体 · [英国 CAP 守则第 3.9、3.10 条](https://www.asa.org.uk/type/non_broadcast/code_section/03.html) | 关键信息与限制放在一起 | 写短标题也要保留“新客首单”“指定款”“最高”等真正决定优惠范围的词。不能把“最高减 50 元”改成“立减 50 元”。 |
| 11 新闻与引述 · [美联社，Quotations 与 Providing Attribution](https://www.ap.org/about/news-values-and-principles/telling-the-story/) | 来源可追溯，原话与转述分开 | “厂商称可用十小时”要保留来源，不写成实测结果。引号内保留原句，改述时清楚标明谁说的。 |
| 12 科研与证据 · [宾州州立大学统计课第 5 课](https://online.stat.psu.edu/stat100/Lesson05) · [IPCC 第六次评估报告第一工作组第 1 章](https://www.ipcc.ch/report/ar6/wg1/chapter/chapter-1/) | 推断有边界，不确定性有依据 | “同时增长”不能拔高为“前者导致后者”。区分对证据的信心与事件概率，不把“较有把握”编成百分比。 |
| 13 统计与数据报告 · 国家统计局[百分数与百分点](https://www.stats.gov.cn/zs/tjws/tjbk/202301/t20230101_1912934.html) · [同比与环比](https://www.stats.gov.cn/zs/tjws/tjbk/202301/t20230101_1912960.html) | 数字、分母与基期可复核 | 20% 到 25% 提高 5 个百分点，相对增长 25%。月度同比看上年同月，环比看上月。用户没让计算时只保留原口径。 |

## 让指令可以执行和验收

| 语境与参考 | 借鉴的属性 | 译前判断与用例 |
| --- | --- | --- |
| 14 工程需求 · [NASA 系统工程手册附录 C](https://www.nasa.gov/reference/appendix-c-how-to-write-a-good-requirement/) | 主体明确、要求单一、结果可验证 | “导入失败时保留原表并提示哪行错了”可分两项验收。未给性能阈值就别把“快一点”写成“两秒内”。 |
| 15 行为验收 · [Cucumber 的 Given、When、Then](https://cucumber.io/docs/gherkin/reference/) | 前提、事件、可观察结果分开 | “断网时点保存，草稿还在”已给出三个要素。不能附加数据库实现或自动重试。没有要求写测试时用一句自然话即可。 |
| 16 故障排查 · [Mozilla 缺陷报告指南](https://bugzilla.mozilla.org/page.cgi?id=bug-writing.html) | 复现步骤、观察与假设分开 | “更新后闪退，怀疑插件冲突”只能说两件事有先后且原因待查。预期行为未知时不要编。 |
| 17 操作规程 · [Google 技术写作，步骤与可选操作](https://developers.google.com/style/procedures) | 动作有顺序，可选项可辨 | “先预览，有冲突就停，否则再改名”保留两条分支。可选步骤不写成必做，未要求实施就停在预览。 |
| 18 界面与无障碍 · [W3C WCAG 2.2 错误识别 3.3.1](https://www.w3.org/WAI/WCAG22/Understanding/error-identification.html) | 定位错误，告诉读者发生了什么 | 已知是邮编格式错，就写“邮编格式不正确”。不知道具体原因时不能臆测为位数错误。 |

## 让读者听得懂，接手的人知道下一步

| 语境与参考 | 借鉴的属性 | 译前判断与用例 |
| --- | --- | --- |
| 19 突发事件通报 · [CDC 危机沟通导论，第 3 页](https://www.cdc.gov/cerc/media/pdfs/CERC_Introduction.pdf#page=3) | 已知、未知与核实进度分明 | “正在排查，恢复时间未定”不承诺“即将恢复”。只传达原文有的行动和时间，不补事故原因。 |
| 20 教学与科普 · [AHRQ Teach-Back](https://www.ahrq.gov/teamstepps-program/curriculum/communication/tools/teachback.html) | 用自己的话检验是否听懂 | 迁移到回译时，说出下一步和限制。比如“今天只拟稿，不发出去”。不能只复读术语，也不强加学生测验。 |
| 21 工作交接 · [AHRQ I-PASS](https://www.ahrq.gov/teamstepps-program/curriculum/communication/tools/ipass.html) | 交接后可继续，异常有去向 | 借用临床交接中待办与应变分开的做法。“晚班核数，少了就联系仓库”保留值班方和触发条件。普通摘要不用加待办。 |
| 22 创作与叙事 · [英国开放大学，叙事视角 §2.3](https://www.open.edu/openlearn/history-the-arts/literature/approaching-prose-fiction/content-section-2.3) | 视角、声音、信息范围一致 | “让读者跟着孩子猜”不能提前揭底。“他以为门锁了”保留人物判断，不能替叙述者确认门已锁。 |

## 混合语境怎么选

- 写给外行的技术说明，技术规范决定哪些含义不能丢，读者决定哪些术语需要解释。
- 把会议纪要写成对外公告，先查哪些事项真正确定，再把已确定的部分说清楚。没说要发送，就停在起草。
- 把科研结论改成短视频口播，保留研究对象和不确定性，压缩背景和重复句。字数与事实边界冲突时，先保真并指出冲突。
- 碰到表外的新领域，沿用“用途、角色、媒介、约束、证据”五个问题。用户提供的专用定义优先。没有依据时保留原词，别假造行业规则。
