"""运行事件流：所有模块的每次动作都追加一条 JSON 事件，是白盒回放的数据底座。

选 JSONL 而非数据库或单个大 JSON：追加写只加一行、进程中途被杀也不会损坏已有内容，
还能直接用 grep 或逐行解析，零依赖且可读；单文件超过 MAX_BYTES 时轮转为
events.jsonl.1 / .2 / .3（最多保留 BACKUPS 个），避免日志无限膨胀拖慢读取。
读取时按"旧分片 → 当前文件"合并，所以轮转前后的事件在回放里仍然连续。

契约：上层统一调用 emit(run_id, module, level, message, payload)；
产物固定落在 core.paths.LOG_DIR/events.jsonl，由 observability 与界面回放页消费。
"""
from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterator, Optional

from core.paths import LOG_DIR

MAX_BYTES = 5 * 1024 * 1024
BACKUPS = 3

_LOCK = threading.Lock()
_EVENTS_FILE = LOG_DIR / "events.jsonl"


def append_jsonl(
    path: Path,
    record: Dict[str, Any],
    *,
    max_bytes: int = MAX_BYTES,
    backups: int = BACKUPS,
) -> None:
    """追加一行 JSON；写入前若当前文件已达 max_bytes，先轮转。

    先判大小再写，让单个分片最多超出约一行，而不会因一次追加就无限膨胀。
    """
    path = Path(path)
    # 目录可能在运行期被外部清理，这里每次兜底重建，避免写入时报路径不存在。
    path.parent.mkdir(parents=True, exist_ok=True)
    if max_bytes > 0 and path.exists() and path.stat().st_size >= max_bytes:
        _rotate(path, backups)
    with open(path, "a", encoding="utf-8") as f:
        # ensure_ascii=False 保留中文原文，事件文件可直接人工查看。
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def _rotate(path: Path, backups: int) -> None:
    """events.jsonl -> .1，原 .1 -> .2 …… 超出 backups 的最旧分片直接删除。"""
    if backups <= 0:
        path.unlink(missing_ok=True)
        return
    # 从最旧的分片往前挪：先把 .N 的位置腾空，才不会覆盖掉即将被移动的那个文件。
    for i in range(backups, 1, -1):
        src = path.with_name(f"{path.name}.{i - 1}")
        if src.exists():
            dst = path.with_name(f"{path.name}.{i}")
            dst.unlink(missing_ok=True)
            src.rename(dst)
    # 当前文件最终落到 .1，成为最新分片。
    first = path.with_name(f"{path.name}.1")
    first.unlink(missing_ok=True)
    path.rename(first)


def rotated_files(path: Path, backups: int = BACKUPS) -> Iterator[Path]:
    """按时间从旧到新列出：.3 → .2 → .1 → 当前文件。

    顺序即合并顺序，read_events 依赖它把轮转前后的历史拼回时间线。
    """
    path = Path(path)
    for i in range(backups, 0, -1):
        part = path.with_name(f"{path.name}.{i}")
        if part.exists():
            yield part
    if path.exists():
        yield path


def emit(
    run_id: str,
    module: str,
    level: str,
    message: str,
    payload: Optional[Dict[str, Any]] = None,
) -> None:
    """写入一条事件。level 取值：info / ok / warn / error。

    level 用固定四档而非自由文本，界面才能直接映射成配色与图标。
    """
    record = {
        "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "run_id": run_id,
        "module": module,
        "level": level,
        "message": message,
        "payload": payload or {},
    }
    # 进程内线程锁：Streamlit 多会话会并发写同一文件，锁保证每次追加是完整的一行。
    with _LOCK:
        append_jsonl(_EVENTS_FILE, record)


def read_events(run_id: Optional[str] = None, limit: int = 200) -> list:
    """读取最近事件，可按 run_id 过滤；轮转后的历史分片一并读取。

    过滤在读取时做而不是靠分文件存放，这样按 run_id 回溯时能跨轮转拿到完整链路。
    """
    rows = []
    for path in rotated_files(_EVENTS_FILE):
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    # 中断可能留下半行，跳过坏行而不是让整个回放报错。
                    continue
                if run_id and item.get("run_id") != run_id:
                    continue
                rows.append(item)
    # 只回传最新的 limit 条：界面一次展示不了全部，全量返回只会拖慢渲染。
    return rows[-limit:]
