#!/usr/bin/env python3
"""Merge one reviewed observation into a local Markdown skill reference. Python 3.9+."""
import argparse
import datetime
import os
from pathlib import Path
import re
import tempfile
import time

BASE = Path(__file__).resolve().parents[2]
FILES = {
    "product-selector": "product-selector/references/selection-lessons.md",
    "shopping-cart": "shopping-cart/references/lessons.md",
    "xianyu-scout": "xianyu-scout/references/lessons.md",
    "skill-platform-builder": "skill-platform-builder/references/lessons.md",
    **{k: f"skill-review/references/{k}.md" for k in ("sessions", "wording", "devices", "release", "review")},
}
START = "<!-- skill-review v1 -->"
END = "<!-- /skill-review -->"
RESULT = {"验证": "+", "撤回": "-", "待验": "?"}
PRIVATE = re.compile(
    r"(?i)https?://|file:|[a-z]:[\\/]|/users/|/home/|\\\\|[0-9]{7,}|[\w.-]+@[\w.-]+\."
    r"|(?:token|secret|password|api[_-]?key|cookie|口令|密码)\s*[:=：]|bearer\s+\S+"
    r"|gh[pousr]_|github[_]pat[_]|sk-[A-Za-z0-9_-]{12,}|[0-9a-f]{8}-[0-9a-f]{4}-"
    r"|(?:^|[\s（(])(?:~|\.\.)?/[^\s]+|/(?:tmp|opt|var|etc|mnt|root|private|usr)/|\]\(|www\."
)
ITEM = re.compile(
    r"### (?P<case>[^\n]+)\n- (?P<summary>[^\n]+)\n- 依据　(?P<evidence>[^\n]+)\n"
    r"- 下次　(?P<action>[^\n]+)\n(?:- 最近待验　(?P<pending>[^\n]+)\n)?<!-- (?P<events>[a-f0-9?+ -]+) -->"
)


def checked(text, limit):
    text = re.sub(" +", " ", text.strip())
    if (not text or len(text) > limit or not text.isprintable() or PRIVATE.search(text)
            or any(c in text for c in "<>" + chr(96))):
        raise ValueError(f"需用长度 1 至 {limit} 的单行脱敏短句，不含路径、标识、网址或命令。")
    return text


def locate(topic):
    path = BASE / FILES[topic]
    for node in (path.parent.parent, path.parent, path):
        if node.is_symlink() or getattr(node.lstat(), "st_file_attributes", 0) & 0x400:
            raise ValueError("经验路径含链接，请核对本地安装。")
    if not path.is_file() or path.resolve().parent.parent.parent != BASE:
        raise ValueError("请使用同一技能目录中的本地安装。")
    return path


def parse(raw):
    text = raw.decode("utf-8")
    if START not in text and END not in text:
        return text + ("" if text.endswith("\n\n") else "\n\n"), {}, "\n"
    if text.count(START) != 1 or text.count(END) != 1 or text.index(START) > text.index(END):
        raise ValueError("经验区标记异常，保留原文件。")
    before, rest = text.split(START)
    body, after = rest.split(END)
    items = {}
    for block in body.replace("\r\n", "\n").strip().split("\n\n"):
        if not block:
            continue
        row = ITEM.fullmatch(block)
        if not row or row["case"] in items:
            raise ValueError("经验区结构异常，保留原文件。")
        samples = row["events"].split()
        if (not all(re.fullmatch(r"[a-f0-9]{8}[+?-]", x) for x in samples)
                or len(set(x[:-1] for x in samples)) != len(samples) or not samples):
            raise ValueError("复核记录异常，保留原文件。")
        items[row["case"]] = block
    return before, items, after


def merge(raw, case, event, result, evidence, action, revise=False):
    case = checked(case, 55)
    evidence = checked(evidence, 150)
    action = checked(action, 150)
    if not re.fullmatch(r"[0-9a-f]{8}", event):
        raise ValueError("事件代号为 8 位小写十六进制随机数。")
    before, items, after = parse(raw)
    row = ITEM.fullmatch(items[case]) if case in items else None
    samples = {v[:-1]: v[-1] for v in row["events"].split()} if row else {}
    prior = samples.get(event)
    if event in samples:
        if not revise:
            if samples[event] != RESULT[result]:
                raise ValueError("更正同一任务时请核对记录并使用 --revise。")
            if event == next(reversed(samples)):
                changed = (row["evidence"], row["action"]) != (evidence, action)
                if row["pending"]:
                    changed = row["pending"] != f"{evidence} · {action}"
                if changed:
                    raise ValueError("修改依据或动作时请核对原文并使用 --revise。")
            return raw
        del samples[event]
    elif revise:
        raise ValueError("未找到要修订的记录，未增加样本。")
    samples[event] = RESULT[result]
    recent = list(samples.items())[-32:]
    signs = "".join(s for _, s in recent)
    pending = ""
    effective = signs[-1]
    # An unverified new observation cannot replace a known outcome.
    if (effective == "?" and row and signs.rstrip("?") and prior in (None, "?")
            and not row["summary"].startswith("待验证")):
        effective = signs.rstrip("?")[-1]
        pending = f"- 最近待验　{evidence} · {action}\n"
        evidence, action = row["evidence"], row["action"]
    rating = {"-": "已撤回", "?": "待验证", "+": "已验证"}[effective]
    if rating == "已验证" and signs.rsplit("-", 1)[-1].count("+") >= 2:
        rating = "重复验证"
    today = datetime.date.today().isoformat()
    counts = f"支持 {signs.count('+')}，反例 {signs.count('-')}，待验 {signs.count('?')}"
    ids = " ".join(k + v for k, v in recent)
    items[case] = (f"### {case}\n- {rating} · {today} · {counts}\n- 依据　{evidence}\n"
                   f"- 下次　{action}\n{pending}<!-- {ids} -->")
    body = "\n\n".join(items.values())
    return f"{before}{START}\n{body}\n{END}{after}".encode("utf-8")


def replace_checked(tmp, path, original):
    # A Windows reader can briefly block replacement even with our writer lock.
    # Re-check the content on every attempt so an intervening edit is preserved.
    delays = (0, 0.02, 0.04, 0.08, 0.16, 0.32)
    for attempt, delay in enumerate(delays, start=1):
        if delay:
            time.sleep(delay)
        try:
            if path.read_bytes() != original:
                raise ValueError("文件已有其他修改，请重新读取。")
            os.replace(tmp, path)
            return
        except OSError as exc:
            if getattr(exc, "winerror", None) not in (5, 32, 33) or attempt == len(delays):
                raise


def update(path, **args):
    lock = path.with_suffix(".review-lock")
    for _ in range(80):
        try:
            lock.mkdir()
            break
        except FileExistsError:
            time.sleep(0.05)
    else:
        raise ValueError("其他写入尚未完成，请先检查锁和现有内容。")
    try:
        raw = path.read_bytes()
        new = merge(raw, **args)
        if new == raw:
            return "已复核，同一任务不重复计次。"
        parse(new)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            try:
                f.write(new)
                f.flush()
                os.fsync(f.fileno())
            except OSError:
                f.close()
                tmp.unlink(missing_ok=True)
                raise
        try:
            replace_checked(tmp, path, raw)
        finally:
            tmp.unlink(missing_ok=True)
        if path.read_bytes() != new:
            raise ValueError("回读不一致，请检查当前版本。")
        return "已更新并回读。"
    finally:
        lock.rmdir()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("topic", choices=FILES)
    parser.add_argument("--case")
    parser.add_argument("--event")
    parser.add_argument("--result", choices=RESULT)
    parser.add_argument("--evidence")
    parser.add_argument("--next", dest="action")
    parser.add_argument("--revise", action="store_true")
    args = vars(parser.parse_args())
    try:
        path = locate(args.pop("topic"))
        fields = [v for k, v in args.items() if k != "revise"]
        if not any(v is not None for v in fields) and not args["revise"]:
            print(path.read_text(encoding="utf-8"))
            return
        if not all(fields):
            parser.error("写入时需要 --case --event --result --evidence --next。")
        print(update(path, **args))
    except (OSError, ValueError) as error:
        parser.exit(1, f"复盘未完成。{error}\n")


if __name__ == "__main__":
    main()
