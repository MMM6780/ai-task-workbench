"""轻量知识库：任务挂载的本地文件，抽取文本后作为上下文注入子任务（不做向量库）。"""
from __future__ import annotations

import re
import zlib
from pathlib import Path

from ..util import new_id, now_iso

MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_CHARS = 20000
MD_EXTS = {".md", ".markdown"}
TEXT_EXTS = {".txt", ".log", ".csv", ".json", ".yaml", ".yml"}


def _pdf_text(raw: bytes) -> str:
    chunks: list[str] = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.S):
        data = m.group(1)
        try:
            data = zlib.decompress(data)
        except zlib.error:
            pass
        for tm in re.finditer(rb"\((?:\\.|[^\\()])*\)\s*Tj|\[(?:[^\]\\]|\\.)*\]\s*TJ", data):
            seg = tm.group(0)
            for s in re.finditer(rb"\((?:\\.|[^\\()])*\)", seg):
                txt = s.group(0)[1:-1]
                txt = txt.replace(b"\\(", b"(").replace(b"\\)", b")").replace(b"\\\\", b"\\")
                chunks.append(txt.decode("latin-1", errors="ignore"))
    return "".join(chunks)


def extract_text(path: str) -> dict:
    """按扩展名抽取文本，返回 {kind, content, char_count, truncated, error}；异常不抛出。"""
    p = Path(path)
    ext = p.suffix.lower()
    out = {"kind": "text", "content": "", "char_count": 0, "truncated": 0, "error": None}
    if ext in MD_EXTS:
        out["kind"] = "markdown"
    elif ext in TEXT_EXTS:
        out["kind"] = "text"
    elif ext == ".pdf":
        out["kind"] = "pdf"
    else:
        out["error"] = "不支持的文件类型"
        return out
    try:
        if not p.is_file():
            out["error"] = "文件不存在"
            return out
        if p.stat().st_size > MAX_FILE_BYTES:
            out["error"] = "文件超过 2MB 上限"
            return out
        raw = p.read_bytes()
    except OSError as exc:
        out["error"] = f"读取失败：{exc}"
        return out

    if ext == ".pdf":
        text = _pdf_text(raw)
        if not text.strip():
            out["error"] = "PDF 文本抽取失败（可能为扫描件）"
            return out
    else:
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("utf-8", errors="replace")
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    out["char_count"] = len(text)
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS]
        out["truncated"] = 1
    out["content"] = text
    return out


def add_knowledge(db, task_id: str, path: str, name: str | None = None) -> dict:
    """挂载一个本地文件到任务；抽取失败也入库（带 error），返回记录（含 content 状态）。"""
    p = Path(path)
    extracted = extract_text(str(p))
    item = {
        "id": new_id("know"),
        "task_id": task_id,
        "name": name or p.name or str(p),
        "source_path": str(p),
        "kind": extracted["kind"],
        "content": extracted["content"],
        "char_count": extracted["char_count"],
        "truncated": extracted["truncated"],
        "error": extracted["error"],
        "created_at": now_iso(),
    }
    db.execute(
        "INSERT INTO knowledge_items (id, task_id, name, source_path, kind, content, char_count, truncated, error, created_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,?)",
        (item["id"], item["task_id"], item["name"], item["source_path"], item["kind"], item["content"],
         item["char_count"], item["truncated"], item["error"], item["created_at"]),
    )
    return item


def list_knowledge(db, task_id: str) -> list[dict]:
    """列出任务的参考资料（不返回 content 正文，避免列表过大）。"""
    rows = db.query(
        "SELECT id, task_id, name, source_path, kind, char_count, truncated, error, created_at"
        " FROM knowledge_items WHERE task_id = ? ORDER BY created_at, id",
        (task_id,),
    )
    return rows


def delete_knowledge(db, task_id: str, item_id: str) -> bool:
    row = db.query_one("SELECT id FROM knowledge_items WHERE id = ? AND task_id = ?", (item_id, task_id))
    if not row:
        return False
    db.execute("DELETE FROM knowledge_items WHERE id = ?", (item_id,))
    return True


def knowledge_context(db, task_id: str, max_total: int = MAX_CHARS) -> str:
    """把任务挂载的知识条目拼成提示词块；无可用条目返回空串。"""
    rows = db.query(
        "SELECT name, content, truncated FROM knowledge_items WHERE task_id = ? AND error IS NULL AND content != ''"
        " ORDER BY created_at, id",
        (task_id,),
    )
    if not rows:
        return ""
    parts: list[str] = []
    used = 0
    for r in rows:
        remaining = max_total - used
        if remaining <= 0:
            break
        text = r["content"]
        if len(text) > remaining:
            text = text[:remaining]
        used += len(text)
        suffix = "（已截断）" if r.get("truncated") else ""
        parts.append(f"### 参考资料：{r['name']}{suffix}\n{text}")
    if not parts:
        return ""
    return "参考资料（知识库，仅作上下文，与需求冲突时以需求为准）：\n" + "\n\n".join(parts)
