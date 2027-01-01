"""Compare placeholder counts and explicitly protected substrings, without echoing them.

Read UTF-8 JSON with source, draft and optional keep (a list of literal strings).
Exit 0 for no detected difference (including no coverage), 1 for review, 2 for bad input.
"""
import json
import re
import sys
from collections import Counter


# Consume escaped percent pairs first. Do not count the inner {name} twice.
NAME = r"[^\W\d]\w*"
TOKEN = re.compile(
    r"%%"
    r"|(?<!\{)(?P<双花括号>\{\{" + NAME + r"\}\})(?!\})"
    r"|(?P<美元花括号>\$\{" + NAME + r"\})(?!\})"
    r"|(?<![\{$])(?P<单花括号>\{" + NAME + r"\})(?!\})"
    r"|(?P<编号参数>%[1-9][0-9]*\$[diuoxXfFeEgGaAcCsSp])"
)


def markers(text):
    return Counter((m.lastgroup, m[0]) for m in TOKEN.finditer(text) if m.lastgroup)


def compare(source, draft, keep=()):
    if any(not isinstance(s, str) or not s.strip() for s in (source, draft)):
        raise ValueError
    if not isinstance(keep, (list, tuple)) or any(not isinstance(s, str) or not s for s in keep):
        raise ValueError

    changes = []

    def check(kind, index, before, after):
        if before != after:
            changes.append({"类别": kind, "编号": index, "原话次数": before, "成稿次数": after})

    for index, literal in enumerate(keep, 1):
        count = source.count(literal)
        if not count:
            return {"错误": "原话中没有该指定片段", "类别": "指定片段", "编号": index}, 2
        check("指定片段", index, count, draft.count(literal))

    a, b = markers(source), markers(draft)
    # Number distinct tokens within each category, source first, then additions.
    indexes = Counter()
    for key in a | b:
        kind = key[0]
        indexes[kind] += 1
        check(kind, indexes[kind], a[key], b[key])
    status = "标记或指定片段有差异，需复核" if changes else (
        "已识别部分未见差异" if a or keep else "未识别到标记，也未指定片段，未覆盖"
    )
    return {"结果": status, "原话标记数": sum(a.values()), "成稿标记数": sum(b.values()),
            "指定片段数": len(keep), "差异": changes,
            "范围": "仅比对已识别标记和指定片段的非重叠次数。位置、用途和其他格式仍须复核。"}, int(bool(changes))


def parse(raw):
    try:
        return compare(**json.loads(raw.decode("utf-8-sig")))
    except (ValueError, TypeError, RecursionError):
        return {"错误": "请传入 UTF-8 JSON，source 和 draft 为非空字符串，keep 可选，须为非空字符串组成的列表。"}, 2


def test():
    cases = [
        ("{name} {{name}} ${name}", "${name} {{name}} {name}", [], 0),
        ("{用户_2} {a}", "{a}{用户_2}", [], 0),
        ("%1$s %2$d", "%2$d %1$s", [], 0),
        ("{x}{x}", "{x}", [], 1),
        ("{x}", "{x}{x}", [], 1),
        ("{x}", "{X}", [], 1),
        ("{{name}}", "{name}", [], 1),
        ("${name}", "{{name}}", [], 1),
        ("{name}", "${name}", [], 1),
        ("%1$s", "%1$d", [], 1),
        ("%1$s", "%2$s", [], 1),
        ("%1$s %2$d", "%2$s %1$d", [], 1),
        ("%1$s", "%%1$s", [], 1),
        ("新增", "新增{x}", [], 1),
        ("标题 A 正文", "正文 标题 A", ["标题 A"], 0),
        ("标题 A", "标题Ａ", ["标题 A"], 1),
        ("甲甲", "甲", ["甲"], 1),
        ("甲", "甲甲", ["甲"], 1),
        ("甲  乙", "甲 乙", ["  "], 1),
        ("甲", "乙", ["甲", "乙"], 2),
        ("甲", "乙", [""], 2),
        ("甲", "乙", "甲", 2),
        ("甲", "乙", None, 2),
        ("甲", "乙", [1], 2),
        ("甲", " ", [], 2),
        ("甲", 3, [], 2),
    ]
    for index, (src, dst, keep, expected) in enumerate(cases, 1):
        raw = json.dumps({"source": src, "draft": dst, "keep": keep}).encode()
        if parse(raw)[1] != expected:
            raise AssertionError(index)
    invalid = [b"\xff", b"{", b"[]", b'{"source":"x"}']
    if any(parse(raw)[1] != 2 for raw in invalid):
        raise AssertionError("输入校验")
    report, code = compare("%%1$s %s", "普通文本")
    if code or "未覆盖" not in report["结果"]:
        raise AssertionError("未覆盖提示")
    report, code = compare("{{private_A}}{{private_A}} private_B", "{{private_A}}", ["private_B"])
    if (code != 1 or report["原话标记数"] != 2 or len(report["差异"]) != 2
            or report["差异"][1]["原话次数"] != 2 or "private_" in str(report)):
        raise AssertionError("计数或脱敏")
    print(f"{len(cases) + len(invalid) + 2} 组标记与指定片段测试通过。")
    return 0


def main():
    if sys.argv[1:] == ["--self-test"]:
        return test()
    if len(sys.argv) != 1:
        print("请从标准输入传入 JSON，或单独使用 --self-test。", file=sys.stderr)
        return 2
    report, code = parse(sys.stdin.buffer.read())
    print(json.dumps(report, ensure_ascii=False), file=sys.stderr if code == 2 else sys.stdout)
    return code


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())
