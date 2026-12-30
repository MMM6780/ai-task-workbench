"""案例库检索：easyeda-agent 802 套 EDA 案例目录的本地关键词检索。

用途：planner 拆解 EDA 任务时，把检索到的相似案例作为「参考输入」放进方案，
并在方案与界面中明确标注「参考非证据」——案例只能启发思路，不能当作已核实的事实。

约束：
- 只用标准库；目录文件缺失/损坏时优雅降级为「无参考案例」，不阻断拆解；
- 目录默认随包分发（workbench/data/cases_catalog.json），也可用 settings.cases.catalog_path 覆盖；
- 只读目录元数据（标题/关键词/标签），不读取压缩包内文件。
"""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path

from ..config import resource_path

#: 随包分发的案例目录（由 802 套案例清单裁剪而来：id/title/keywords/tags/extensions/archive/fileCount）
BUNDLED_CATALOG = "workbench/data/cases_catalog.json"
#: 默认返回条数与上限
DEFAULT_LIMIT = 5
MAX_LIMIT = 10

#: 泛化词不参与打分（避免「设计」「系统」之类命中噪声）
_STOP_TERMS = {
    "一个", "我们", "需要", "可以", "以及", "使用", "进行", "要求", "交付", "验收", "输出", "输入",
    "设计", "实现", "系统", "基于", "资料", "完成", "提供", "包括", "制作", "功能", "模块", "尺寸",
    "方案", "任务", "需求", "项目", "支持", "不能", "不要", "时间", "问题", "内容", "情况", "方式",
    "方法", "目标", "说明", "包含", "两个", "三个",
}

#: 判定为 EDA 任务的关键词（任务标题/描述/规格里出现即视为 EDA 任务）
EDA_TEXT_KEYWORDS = (
    "pcb", "原理图", "电路板", "电路图", "电源板", "开发板", "核心板", "控制板", "pcba",
    "gerber", "bom", "原理图设计", "布线", "铺铜", "封装", "器件选型", "easyeda", "eda",
)

_CACHE: dict[str, tuple[float, dict]] = {}
_CACHE_LOCK = threading.Lock()


def _candidate_paths(db) -> list[Path]:
    """候选目录文件：显式配置 > 数据目录 > 随包分发 > 仓库父目录。"""
    paths: list[Path] = []
    try:
        cfg = db.setting_get("cases", {}) or {}
        explicit = str(cfg.get("catalog_path") or "").strip()
        if explicit:
            paths.append(Path(explicit))
    except Exception:
        pass
    try:
        paths.append(Path(db.path).parent / "cases-catalog.json")
    except Exception:
        pass
    try:
        paths.append(resource_path(*BUNDLED_CATALOG.split("/")))
    except Exception:
        pass
    try:
        paths.append(Path(__file__).resolve().parents[2] / "cases-catalog.json")
    except Exception:
        pass
    # 去重保持顺序
    seen: set[str] = set()
    out: list[Path] = []
    for p in paths:
        key = str(p)
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def _load(path: Path) -> dict | None:
    """读取并缓存目录（按路径 + mtime 失效）。"""
    try:
        st = path.stat()
    except OSError:
        return None
    key = str(path)
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
        if hit and hit[0] == st.st_mtime:
            return hit[1]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
        return None
    with _CACHE_LOCK:
        _CACHE[key] = (st.st_mtime, data)
    return data


def load_catalog(db) -> tuple[dict | None, Path | None, str]:
    """返回 (目录数据, 命中路径, 错误说明)。目录文件缺失/损坏时数据为 None。"""
    for path in _candidate_paths(db):
        if not path.exists():
            continue
        data = _load(path)
        if data is not None:
            return data, path, ""
        return None, path, f"案例目录格式无效：{path}"
    return None, None, "未找到案例目录（cases_catalog.json）"


def catalog_info(db) -> dict:
    """案例库概况：是否可用、条数、路径。"""
    data, path, error = load_catalog(db)
    if data is None:
        return {"available": False, "path": str(path) if path else "", "count": 0, "error": error}
    return {
        "available": True,
        "path": str(path or ""),
        "count": len(data.get("cases") or []),
        "error": "",
    }


def _tokenize(text: str) -> list[str]:
    """把文本切成检索词：ASCII 词（长度≥2）+ 中文 2~3 字 n-gram。"""
    text = (text or "").lower()
    terms: list[str] = []
    for w in re.findall(r"[a-z0-9][a-z0-9._+#-]{1,}", text):
        terms.append(w)
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", text):
        for n in (2, 3):
            for i in range(0, len(run) - n + 1):
                terms.append(run[i:i + n])
    out: list[str] = []
    seen: set[str] = set()
    for t in terms:
        if len(t) < 2 or t in _STOP_TERMS or t in seen:
            continue
        seen.add(t)
        out.append(t)
    return out


def _score(case: dict, terms: list[str]) -> int:
    title = str(case.get("title") or "").lower()
    keywords = [str(k).lower() for k in (case.get("keywords") or [])]
    tags = [str(t).lower() for t in (case.get("tags") or [])]
    archive = str(case.get("archive") or "").lower()
    score = 0
    for term in terms:
        if term in title:
            score += 10
        if any(term == k or term in k for k in keywords):
            score += 8
        if any(term in t for t in tags):
            score += 4
        if term in archive:
            score += 3
    if score and ("schematic" in tags or "pcb" in tags):
        score += 1  # 同分时优先带原理图/PCB 文件的案例
    return score


def search_cases(db, query: str, limit: int = DEFAULT_LIMIT) -> list[dict]:
    """按关键词检索案例，返回按相关度排序的案例摘要列表（无匹配返回空列表）。"""
    data, _path, _err = load_catalog(db)
    if not data:
        return []
    try:
        limit = max(1, min(int(limit or DEFAULT_LIMIT), MAX_LIMIT))
    except (TypeError, ValueError):
        limit = DEFAULT_LIMIT
    terms = _tokenize(query)
    if not terms:
        return []
    scored: list[tuple[int, dict]] = []
    for case in data.get("cases") or []:
        if not isinstance(case, dict):
            continue
        s = _score(case, terms)
        if s > 0:
            scored.append((s, case))
    scored.sort(key=lambda item: (-item[0], str(item[1].get("id") or "")))
    out: list[dict] = []
    for s, case in scored[:limit]:
        out.append({
            "id": str(case.get("id") or ""),
            "title": str(case.get("title") or ""),
            "archive": str(case.get("archive") or ""),
            "keywords": list(case.get("keywords") or []),
            "tags": list(case.get("tags") or []),
            "score": s,
        })
    return out


def _is_eda_team(db, team_id) -> bool:
    if not team_id:
        return False
    try:
        team = db.query_one("SELECT name FROM teams WHERE id = ?", (team_id,))
        if team and any(k in str(team.get("name") or "").lower() for k in ("eda", "pcb", "电子", "硬件")):
            return True
        roles = db.query("SELECT capability FROM team_roles WHERE team_id = ?", (team_id,))
        return any((r.get("capability") or "") == "eda" for r in roles)
    except Exception:
        return False


def is_eda_task(db, task: dict, spec: dict | None = None) -> bool:
    """判断是否 EDA 任务：团队含 eda 能力/名称，或文本中出现 PCB/原理图等关键词。"""
    if _is_eda_team(db, (task or {}).get("team_id")):
        return True
    spec = spec or {}
    parts = [
        str((task or {}).get("title") or ""),
        str((task or {}).get("description") or ""),
        str(spec.get("goal") or ""),
    ]
    text = " ".join(parts).lower()
    return any(k in text for k in EDA_TEXT_KEYWORDS)


def references_for_task(db, task: dict, spec: dict | None = None, limit: int = DEFAULT_LIMIT) -> list[dict]:
    """为任务检索参考案例；非 EDA 任务或无案例库时返回空列表。所有条目带「参考非证据」标注。"""
    if not is_eda_task(db, task, spec):
        return []
    spec = spec or {}
    query = " ".join([
        str((task or {}).get("title") or ""),
        str(spec.get("goal") or ""),
        str((task or {}).get("description") or ""),
    ])
    refs: list[dict] = []
    for item in search_cases(db, query, limit=limit):
        refs.append({
            "id": item["id"],
            "title": item["title"],
            "archive": item["archive"],
            "tags": item["tags"],
            "note": "参考非证据",
        })
    return refs


def reference_prompt(refs: list[dict]) -> str:
    """把参考案例拼成给规划模型的提示词片段（明确标注「参考非证据」）。"""
    if not refs:
        return ""
    lines = [
        "参考案例（来自 easyeda-agent 案例库的关键词检索结果，仅供启发思路，标注「参考非证据」："
        "不得当作已核实事实、不得直接引用其中参数或引脚，器件与封装必须现场核实）：",
    ]
    for i, r in enumerate(refs, 1):
        tags = "、".join(r.get("tags") or [])
        lines.append(f"{i}. [{r.get('id') or '-'}] {r.get('title')}（标签：{tags or '无'}）")
    return "\n".join(lines)
