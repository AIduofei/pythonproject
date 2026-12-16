"""运行事件流：所有模块每次动作都追加一条 JSON 事件，是白盒回放的数据底座。

单个文件超过 MAX_BYTES 时轮转为 events.jsonl.1 / .2 / .3（最多保留 BACKUPS 个），
读取时按「旧分片 → 当前文件」的顺序合并，回放仍能看到轮转前的历史。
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
    """追加一行 JSON；写入前若当前文件已达 max_bytes，先轮转。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if max_bytes > 0 and path.exists() and path.stat().st_size >= max_bytes:
        _rotate(path, backups)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def _rotate(path: Path, backups: int) -> None:
    """events.jsonl -> .1，原 .1 -> .2 …… 超出 backups 的最旧分片直接删除。"""
    if backups <= 0:
        path.unlink(missing_ok=True)
        return
    for i in range(backups, 1, -1):
        src = path.with_name(f"{path.name}.{i - 1}")
        if src.exists():
            dst = path.with_name(f"{path.name}.{i}")
            dst.unlink(missing_ok=True)
            src.rename(dst)
    first = path.with_name(f"{path.name}.1")
    first.unlink(missing_ok=True)
    path.rename(first)


def rotated_files(path: Path, backups: int = BACKUPS) -> Iterator[Path]:
    """按时间从旧到新列出：.3 → .2 → .1 → 当前文件。"""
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
    """写入一条事件。level 取值：info / ok / warn / error。"""
    record = {
        "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "run_id": run_id,
        "module": module,
        "level": level,
        "message": message,
        "payload": payload or {},
    }
    with _LOCK:
        append_jsonl(_EVENTS_FILE, record)


def read_events(run_id: Optional[str] = None, limit: int = 200) -> list:
    """读取最近事件，可按 run_id 过滤；轮转后的历史分片一并读取。"""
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
                    continue
                if run_id and item.get("run_id") != run_id:
                    continue
                rows.append(item)
    return rows[-limit:]
