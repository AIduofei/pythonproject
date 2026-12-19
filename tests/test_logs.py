"""日志轮转与运行归档的纯逻辑测试：不依赖前端，也不动真实 runs/ 数据。

为什么用 tmp_path 而不是真实目录：轮转与归档都会移动/删除文件，
测试必须完全隔离，否则跑一次测试就毁掉本地历史运行。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.events import append_jsonl, rotated_files  # noqa: E402
from observability import run_record  # noqa: E402
from scripts.archive_runs import select_runs  # noqa: E402


def _read_ints(path: Path, backups: int = 2) -> list:
    """按轮转顺序（旧分片 → 当前文件）读出所有记录的 i 值，用于验证"连续尾部"。"""
    values = []
    for part in rotated_files(path, backups=backups):
        for line in part.read_text(encoding="utf-8").splitlines():
            if line.strip():
                values.append(json.loads(line)["i"])
    return values


def test_append_jsonl_rotates_and_keeps_newest(tmp_path):
    path = tmp_path / "events.jsonl"
    for i in range(40):
        append_jsonl(path, {"i": i}, max_bytes=120, backups=2)

    assert path.exists()
    assert path.with_name("events.jsonl.1").exists()
    assert path.with_name("events.jsonl.2").exists()
    assert not path.with_name("events.jsonl.3").exists(), "最多保留 backups 个分片"

    seen = _read_ints(path)
    assert seen, "轮转后不应读不到内容"
    assert seen[-1] == 39, "最新一条必须还在"
    # 保留的是连续的一段尾部记录：丢最旧，不丢中间
    assert seen == list(range(seen[0], 40))
    assert len(seen) < 40, "轮转后总量应小于全部 40 条"


def test_select_runs_keep_counts_from_newest():
    runs = [
        {"run_id": f"r{i:02d}", "created_at": f"2026-12-{i:02d} 10:00:00"}
        for i in range(1, 21)
    ]
    runs.sort(key=lambda r: r["created_at"], reverse=True)

    selected = select_runs(runs, keep=5)
    assert [r["run_id"] for r in selected] == [f"r{i:02d}" for i in range(15, 0, -1)]


def test_select_runs_before_and_keep_intersect():
    runs = [
        {"run_id": f"r{i:02d}", "created_at": f"2026-12-{i:02d} 10:00:00"}
        for i in range(1, 21)
    ]
    runs.sort(key=lambda r: r["created_at"], reverse=True)

    assert [r["run_id"] for r in select_runs(runs, before="2026-12-05")] == [
        "r04", "r03", "r02", "r01",
    ]
    # keep=15 先保留最新 15 次，再按日期过滤
    assert [r["run_id"] for r in select_runs(runs, keep=15, before="2026-12-05")] == [
        "r04", "r03", "r02", "r01",
    ]


def test_list_runs_skips_archive_dir(tmp_path, monkeypatch):
    live = tmp_path / "20260101_000000_aaaa"
    live.mkdir()
    (live / "record.json").write_text(
        json.dumps({"run_id": live.name, "created_at": "2026-01-01 00:00:00"}),
        encoding="utf-8",
    )
    archived = tmp_path / "_archive" / "2026-01" / "20251231_000000_bbbb"
    archived.mkdir(parents=True)
    (archived / "record.json").write_text(
        json.dumps({"run_id": archived.name, "created_at": "2025-12-31 00:00:00"}),
        encoding="utf-8",
    )

    monkeypatch.setattr(run_record, "RUN_DIR", tmp_path)
    assert [r["run_id"] for r in run_record.list_runs()] == [live.name]
