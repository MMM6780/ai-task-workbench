"""Check nearby numeric qualifiers, never infer equivalence of complete prompts."""
import json
import re
import sys
import unicodedata
from collections import Counter

GROUPS = {
    "≤": "不超过 不得超过 不能超过 别超过 不高于 不多于 最多 至多 ≤ <=",
    "≥": "不低于 不得低于 不少于 不得少于 至少 最少 ≥ >=",
    "<": "小于 低于 少于 不到 <",
    ">": "超过 多于 高于 大于 >",
    "=": "等于 恰好 正好 正好是 =",
    "一般": "一般 原则上 无正当理由 没有正当理由",
    "尽量": "尽量 尽可能 最好",
    "约": "约 约为 大约 大概 大概为",
    "强制": "必须 应当 务必",
    "每": "每 每人 每段 每项 每次 每组 每份 每页 每条 每个 每天",
    "合计": "总共 一共 共 总计 合计 全文 总量",
}
ALIASES = {s: k if k != "每" else s for k, words in GROUPS.items() for s in words.split()}
UNITS = """
年 月 日 天 工作日 自然日 个工作日 个自然日 个月 周 个星期 小时 个小时 分钟 分 秒 毫秒 次 个 人 人次 件 项 份 篇 行 组 条 页
字 字符 字节 行代码 元 美元 块 万 亿 折 吨 千克 克 斤 公斤 公里 千米 米 厘米 毫米
毫升 升 % ‰ °C ° KB kB MB GB TB KiB MiB GiB kHz MHz GHz Hz px mm cm km
ms min s h kg g mg mL L W kW V mAh Mbps MB/s Gb/s
""".split()
SUFFIXES = {"以内": "≤", "以下": "≤", "以上": "≥", "左右": "约", "上下": "约"}
def choices(items):
    return "(?:" + "|".join(map(re.escape, sorted(items, key=len, reverse=True))) + ")"

PREFIX = re.compile(choices(ALIASES) + r"$")
# Only attach explicit writing labels next to the bound. Never infer a subject across clauses.
SUBJECT = re.compile(
    r"(主标题|副标题|小标题|标题|正文|摘要|引言|导语|结论|附件|附录|段落|图注)"
    r"(?:长度|字数)?[ \t]*:?$"
)
VERB = re.compile(r"(?:交|提交|给|给我|提供|列|列出|选|抽|写|写出|保留|写到|控制在|选出)$")
UNIT = r"(?:[万亿]?" + choices(UNITS) + ")"
ARABIC = r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
HAN = r"[零〇一二两三四五六七八九十百千万亿半]+(?:点[零〇一二三四五六七八九]+)?"
VALUE = re.compile(
    r"(?P<n>" + ARABIC + "|(?<![零〇一二两三四五六七八九十百千万亿半])" + HAN + r"(?=[ \t]*" + UNIT + "))"
    r"[ \t]*(?P<u>" + UNIT + r")?[ \t]*(?P<s>" + choices(SUFFIXES) + ")?"
)

def features(text):
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"((?:无|没有)正当理由)\s*,\s*", r"\1", text)
    found = Counter()
    for m in VALUE.finditer(text):
        left = text[max(0, m.start() - 40):m.start()].rstrip(" \t")
        labels = []
        skipped_verb = False
        while left:
            match = PREFIX.search(left)
            if not match:
                verb = VERB.search(left)
                if verb and not skipped_verb:
                    skipped_verb = True
                    left = left[:verb.start()].rstrip(" \t")
                    continue
                break
            labels.insert(0, ALIASES[match.group()])
            left = left[:match.start()].rstrip(" \t")
        subject = SUBJECT.search(left)
        if subject:
            labels.insert(0, subject.group(1))
        if m["s"]:
            labels.append(SUFFIXES[m["s"]])
        number = m["n"].replace(",", "")
        found["".join(labels) + number + (m["u"] or "")] += 1
    return found

def compare(source, draft):
    if any(not isinstance(x, str) or not x.strip() for x in (source, draft)):
        raise ValueError
    a, b = features(source), features(draft)
    status = "数字特征有差异，需复核" if a != b else (
        "已提取的数字特征相同" if a else "未提取到数字特征，未覆盖"
    )
    return {"结果": status, "仅原话": dict(a-b), "仅成稿": dict(b-a),
            "范围": "仍须核对数字属于谁、例外和整体原意。"}, int(a != b)

def test():
    examples = [
        ("一般不超过 80 字", "无正当理由不得超过80字", 0),
        ("应当至少交 3 份", "必须至少交3份", 0),
        ("每组至少２份，合计不超过10份", "总共至多10份，每组≥2份", 0),
        ("预算 1,000 元以内", "预算≤1000元", 0),
        ("一般不超过80字", "不得超过80字", 1),
        ("尽量不超过3天", "不得超过3天", 1),
        ("不超过20字", "少于20字", 1),
        ("每次 2.5 小时", "每次 2.5 分钟", 1),
        ("至少2组", "最多2组", 1),
        ("3项、3项", "3项", 1),
        ("约5%", "5%", 1),
        ("每人3次", "合计3次", 1),
        ("交草稿", "交3份草稿", 1),
        ("每页不少于90字", "每页不少于99字", 1),
        ("3个工作日", "3天", 1),
        ("3个工作日", "3个自然日", 1),
        ("至少交3份", "至多交3份", 1),
        ("约给我3个例子", "给我3个例子", 1),
        ("2万字", "2万行", 1),
        ("每段一般不超过三百字", "每段无正当理由，不得超过三百字", 0),
        ("每段一般不超过三百字", "每段不得超过三百字", 1),
        ("每组至少选两人", "每组至多选两人", 1),
        ("限三天", "限两天", 1),
        ("最多写600字", "不超过600字", 0),
        ("标题20字、正文80字", "标题80字、正文20字", 1),
        ("标题不超过20字，正文不超过80字", "正文至多80字，标题最多20字", 0),
        ("标题：20字，副标题：40字", "副标题20字，标题40字", 1),
        ("摘要一般不超过三百字", "摘要字数无正当理由不得超过三百字", 0),
        ("标题至多20字，正文至少20字", "正文至多20字，标题至少20字", 1),
        ("摘要尽量不超过100字", "摘要不超过100字", 1),
    ]
    for src, dst, expected in examples:
        report, actual = compare(src, dst)
        if expected != actual:
            raise AssertionError((src, dst, report))
    print(f"{len(examples)} 组数字特征测试通过。")
    return 0

def main():
    if sys.argv[1:] == ["--self-test"]:
        return test()
    try:
        if len(sys.argv) != 1:
            raise ValueError
        data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
        report, code = compare(data["source"], data["draft"])
    except (ValueError, KeyError, TypeError, RecursionError):
        print('请从标准输入传入 UTF-8 JSON，包含非空字符串 source 和 draft。', file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False))
    return code

if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())
