"""Generate the searchable offline manual and the editable Markdown from TSV files."""
import csv, json, html
from pathlib import Path
from collections import defaultdict
root=Path(__file__).resolve().parent
def read(name,n):
    with (root/(name+'.tsv')).open(encoding='utf-8-sig',newline='') as f:
        rows=[r for r in csv.reader(f,delimiter='\t') if r]
    assert all(len(r)==n and all(s.strip() and '|' not in s for s in r) for r in rows),name
    return rows
topics=defaultdict(list)
for slug in ['method','skill','extra','ops','technical','dev']:
    for g,t,d,p,q in read('terms-'+slug,5):
        topics[g].append([t,d,p,q])
assert len(topics)==25 and all(len(v)==12 for v in topics.values())
assert len({r[0] for group in topics.values() for r in group})==300
short=read('shortcuts',4)
compare=read('distinctions',3)
assert len(short)==12 and len(compare)==24
titles={
 '交付物与复用':'先决定要交付什么。只做一次可用脚本，需要别人操作就说明入口和使用环境。',
 '需求与边界':'把必须满足的条件和可妥协的偏好分开。确定哪些动作要停下来等你。',
 '上下文与交接':'先保留决定和证据，再删过程。换项目时说清哪些做法沿用、哪些数据重置。',
 '提示策略与输出':'同一句话可以规定答案怎么组织，也可以指定助手要执行到哪一步。',
 '研究与核实':'问清证据来自哪里、测了什么、能支持多强的结论。没有证据时保留未知。',
 'Skill 设计与联动':'启用条件决定何时开始，输入输出决定怎样交接，停止条件决定何时结束。',
 '决策与权衡':'先排除不合格项，再比较剩下的方案。分数必须能追溯到依据和权重。',
 '计划与执行':'先确认截止时间和前置依赖。能并行的拆开做，有依赖的排顺序。',
 '学习与讲解':'告诉助手你已会什么、卡在哪里，以及学完后想独立完成什么。',
 '创意与视觉':'先说画面用途和必须保留的部分，再限定构图、光线与允许修改的区域。',
 '隐私与授权':'区分读取、修改、对外发送和公开发布。给出对象、范围和有效期限。',
 '产品选型与采购':'按需求定型号，按具体商品核价，再扣掉已有物品。把报价与实付分开。',
 '验货与售后':'先把商家承诺转成可检查的条目。每一项附检测方法、通过条件和证据。',
 '数据与表格':'给出字段含义、单位和重复判断规则。处理后核对总量，并保留原始记录。',
 '写作与文档':'先指定读者和用途，再指定改动深度。要求保留事实、数字和责任边界。',
 '界面与交互':'写清触发动作、显示位置、持续时间和退出方式，再补一个失败场景。',
 '网络与设备':'分别核实设备、链路、路由和应用表现。看清测的是哪一段及使用什么单位。',
 '性能与稳定性':'量出时间花在哪里，再选优化办法。控制触发频率和防止重复写入要分别验证。',
 '文件与格式':'先说明原件如何保留、输出放在哪里、重名怎么处理，再执行批量操作。',
 '版本与归档':'能找到、能校验、能恢复才便于接手。归档时把个人输入和公开示例分开。',
 '代码与架构':'区分修复行为、调整内部结构和新增能力。提前说明兼容范围。',
 '工具与自动化':'写清由谁启动、运行几次、成功如何判断、失败何时停止。',
 '调试与排障':'先稳定复现，再逐一排除变量。临时规避和根因修复应分开记录。',
 '测试与验收':'说明用的是真实系统、模拟环境还是样本数据。通过范围要和实际覆盖相符。',
 'Git 与发布':'明确目标仓库、分支和允许执行的最后一步。上传分支、提 PR、合并各有不同结果。'
}
assert set(topics)==set(titles)
sources=[
['OpenAI 的 Token 说明','https://help.openai.com/en/articles/4936856-understanding-and-counting-tokens'],
['OpenAI 的 Skill 指南','https://developers.openai.com/codex/skills/'],
['Git 推送文档','https://git-scm.com/docs/git-push'],
['GitHub 的 PR 说明','https://docs.github.com/en/pull-requests/reference/pull-requests'],
['MDN 的幂等说明','https://developer.mozilla.org/en-US/docs/Glossary/Idempotent']]
recipes=[
 ['对话太长，想无损接手','整理一下上下文','写一页交接。只留目标、已确认决定、证据位置、未决事项和下一步。旧结论被替换时注明原因。','下一位接手者知道从哪一步开始，避免再跑已完成的任务。'],
 ['查某个承诺到底能否实现','帮我查一下这玩意能不能用','按准确型号核对整条连接。分列标称、同款实测、本机实测与未知项，给达标判据。','限定了核查对象和证据强度，可防止把宣传参数当成实测。'],
 ['整理一批要交付的文件','都整理好发上去','只打包可复用源码、测试、样例和说明。剔除个人数据，推到指定分支并提 PR，回传免登录下载结果。','说明哪些文件可以公开，明确停在 PR 阶段。'],
 ['判断页面究竟慢在哪里','加载很慢，优化一下','分开计时页面响应、列表可见、数量可读和可操作四个节点。先报最慢阶段，再改等待条件并复测。','把主观卡顿变成可比较的耗时，避免只改动画。'],
 ['希望对方按原来的规矩做','以后都照这个做','将判断规则写成可复用 Skill。附触发与排除条件、交接字段和测试例。清空本次人名、型号和预算。','说明跨任务保留什么，避免个人资料或一次性条件被长期套用。'],
 ['只需要一个核心词','把重点显示出来','鼠标停在刻度上时，在原预览旁显示一个二至六字的主题词，移开隐藏，不改变点击跳转。','动作、位置、长度和原有行为都可验证。']
]
playbook=[
 ['快速回答','用一行给结论，再列两个决定性依据。证据不足就标明缺口。'],
 ['只改一处','只改导出乱码，保留列顺序和公式。用含中文、空值、长编号的样本回归。'],
 ['长任务接续','沿用已确认的约束，从最后成功步骤继续。只报新增结果、阻塞和下一步。'],
 ['从个人版到公开版','从允许公开的文件重新打包。清空默认数据，补使用说明和虚构例子，在新目录解压复测。'],
 ['找最合适的一件','把硬要求当筛选条件，按可靠性、验货条件和到手价排序，只给一个首选及改选条件。'],
 ['看清是否真的完成','逐项列已完成、已验证、未验证和受阻。每项给可打开的文件、链接或复现步骤。']
]
skills=[
 ['$product-selector','产品选型与兼容性验证','定型号、整套配齐、验证能否同时达标。'],
 ['$xianyu-scout','闲鱼选购与核价','核对在售、成色、证据、验货方式和到手价。'],
 ['$shopping-cart','采购清单与合并结算','去重、扣减、分组并生成四列导入文本。'],
 ['$skill-platform-builder','技能与平台搭建模板','生成技能、工具或两者组合，再实现业务和验收。']]
long_text='我想让你帮我把刚才发给你的这张表格处理一下，你先把原来的那一张给我留着别改动，然后按照商品编号去掉重复的行。如果同一个编号有好几行的话，就给我留更新时间最晚的那一行，做完以后再把处理前后分别有多少行告诉我。'
short_text='保留原表。副本按商品编号去重，每组保留更新时间最晚的一行，报告处理前后行数。'
trim_note=f'示例从 {len(long_text)} 字符缩到 {len(short_text)} 字符，含标点。保留了原件、去重键、保留规则和核对方式。若更新时间相同且内容冲突，再加一句“并列冲突单列”。这里统计字符，未测 Token。'
title='AI 协作精准用词手册'
subtitle='先说清要什么，再删掉不改变执行结果的话。'
tip='一句话里优先保留对象、动作、硬条件和交付结果。涉及账号、文件覆盖或对外发布时，再写明停在哪一步。已在当前会话确认的条件可以引用，新会话要给可读取的依据。'
tokens='把重复要求收进模板，每次只补本次变化。Token 数会随模型、语言和编码变化。评估节省时要看完整任务的输入、回答和返工，不能直接把字符降幅当作 Token 降幅。'
example='按上次确认的规格，核实两件在售商品。含运费和验货费，给一个首选及改选条件，暂不联系卖家。'
intro='同一条短指令只有在对象和上下文明确时才可靠。下列说法是使用示例，能否自动调用取决于当前会话是否加载对应技能。无法加载时直接复制完整提示。'
links='　'.join(f'[{k}]({url})' for k,url in sources)
def table(names,rows):
    return '\n'.join(['| '+' | '.join(names)+' |','|'+' --- |'*len(names),*['| '+' | '.join(row)+' |' for row in rows]])
def write(filename,s):
    (root/filename).write_bytes((s.rstrip()+'\n').encode())
md=['# '+title,'[离线检索版](guide.html?raw=true)　[打印 PDF](guide.pdf?raw=true)　[完整源文件](guide.zip?raw=true)',subtitle,tip,'> '+example,tokens,links,
    '## 直接套用',table(['想做什么','可以这样说'],playbook),
    '## 熟悉的短句与 Skill',intro,table(['技能','名称','用途'],skills),table(['简写','动作','执行边界','完整指令'],short),
    '## 六种改写',table(['目标','笼统说法','更准确的说法','为什么'],recipes),
    '## 24 组易混词',table(['词组','区别','可以这样说'],compare),'## 300 条指令索引']
for i,(section,rows) in enumerate(topics.items(),1):
    md+=['### %02d　%s'%(i,section),titles[section],table(['常用说法','用词','何时用','可复制的指令'],[[q,t,d,p] for t,d,p,q in rows])]
md[md.index('## 24 组易混词'):md.index('## 24 组易混词')]=['## 删字不丢条件',long_text,'> '+short_text,trim_note]
md+=['## 维护方式','在此目录用 Python 3 运行 '+chr(96)+'python build.py'+chr(96)+' 重建本页和离线网页。编辑对应 TSV 文件时保持 UTF-8 和制表符分列。使用浏览器打开网页并打印成 PDF，选择 A4、关闭浏览器页眉页脚、开启背景图形。离线版不访问外部服务，点击参考链接时才会联网。']
write('README.md','\n\n'.join(md))
data=dict(title=title,subtitle=subtitle,tip=tip,tokens=tokens,example=example,intro=intro,topics=topics,titles=titles,short=short,compare=compare,recipes=recipes,skills=skills,sources=sources,playbook=playbook)
data.update(longText=long_text,shortText=short_text,trimNote=trim_note)
write('guide.html',(root/'layout.html').read_text(encoding='utf8').replace('/*DATA*/',json.dumps(data,ensure_ascii=False).replace('<',r'\u003c')))
print(len(topics),'categories, 300 unique terms, 12 shortcuts, 24 comparisons')
