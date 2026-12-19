"""归档 runs/ 下的历史运行，避免 archives 无限增长。

用法：
    python scripts/archive_runs.py --keep 20 --dry-run   # 先看会动哪些
    python scripts/archive_runs.py --keep 20             # 只保留最新 20 次
    python scripts/archive_runs.py --before 2026-12-01   # 归档该日期之前的全部
    python scripts/archive_runs.py --keep 20 --before 2026-12-01   # 取交集
    python scripts/archive_runs.py --restore 20261216_141739_7f8e # 拿回一次运行

归档去向：runs/_archive/<YYYY-MM>/<run_id>/，record.json 与图原样保留，
列表页不会把 _archive 当成运行，需要时可原样还原。
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.paths import RUN_DIR  # noqa: E402

ARCHIVE_DIR = RUN_DIR / "_archive"


def scan_runs() -> List[Dict[str, str]]:
    """列出 runs/ 下的真实运行（跳过 _archive），按创建时间从新到旧。

    创建时间优先取 record.json 里的 created_at；档案损坏或缺失时退回目录 mtime，
    保证"按时间归档"在数据不完整时仍能工作，而不是把这次运行漏掉。
    """
    runs = []
    if not RUN_DIR.exists():
        return runs
    for d in RUN_DIR.iterdir():
        if not d.is_dir() or d.name.startswith("_"):
            continue
        created = ""
        record = d / "record.json"
        if record.exists():
            try:
                created = json.loads(record.read_text(encoding="utf-8")).get("created_at", "")
            except (json.JSONDecodeError, OSError):
                created = ""
        if not created:
            created = datetime.fromtimestamp(d.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        runs.append({"run_id": d.name, "created_at": created})
    runs.sort(key=lambda r: r["created_at"], reverse=True)
    return runs


def select_runs(
    runs: List[Dict[str, str]],
    *,
    keep: Optional[int] = None,
    before: Optional[str] = None,
) -> List[Dict[str, str]]:
    """keep 保留最新 N 次；before 只归档该日期之前的；同时给出时取交集。

    入参 runs 已按"新 → 旧"排序，因此 runs[keep:] 正好是"最新 N 次之外"的部分；
    先切片再过日期，是为了让 --keep 与 --before 同时给出时自然落到交集上。
    """
    selected = runs if keep is None else runs[keep:]
    if before:
        selected = [r for r in selected if r["created_at"][:10] < before]
    return selected


def archive(runs: List[Dict[str, str]], *, dry_run: bool = False) -> List[Path]:
    """把选中的运行整体移动到 runs/_archive/<YYYY-MM>/ 下。

    按 created_at 的月份分目录，避免单目录里堆几千个文件夹；
    dry_run=True 只打印计划不移动，便于先核对再执行。
    """
    moved = []
    for r in runs:
        src = RUN_DIR / r["run_id"]
        dst_dir = ARCHIVE_DIR / r["created_at"][:7]
        dst = dst_dir / r["run_id"]
        print(f"{'[预演] ' if dry_run else ''}归档 {r['run_id']}（{r['created_at']}）→ {dst.relative_to(RUN_DIR)}")
        if not dry_run:
            dst_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
        moved.append(dst)
    return moved


def restore(run_id: str) -> Path:
    """把一次运行从归档目录搬回 runs/，返回新路径。

    目标已存在时直接报错退出，不覆盖现有运行——宁可让人手动处理，也不静默替换档案。
    """
    matches = sorted(ARCHIVE_DIR.glob(f"*/{run_id}"))
    if not matches:
        raise SystemExit(f"归档里找不到 {run_id}。")
    src = matches[-1]
    dst = RUN_DIR / run_id
    if dst.exists():
        raise SystemExit(f"runs/{run_id} 已存在，先手动处理再还原。")
    shutil.move(str(src), str(dst))
    return dst


def main() -> None:
    parser = argparse.ArgumentParser(description="归档或还原 runs/ 下的历史运行")
    parser.add_argument("--keep", type=int, default=None, help="保留最新 N 次运行，其余归档")
    parser.add_argument("--before", default=None, help="归档该日期（YYYY-MM-DD）之前的运行")
    parser.add_argument("--restore", default=None, metavar="RUN_ID", help="把某次运行从归档还原回 runs/")
    parser.add_argument("--dry-run", action="store_true", help="只打印计划，不实际移动")
    args = parser.parse_args()

    if args.restore:
        path = restore(args.restore.strip())
        print(f"已还原到 {path.relative_to(ROOT)}")
        return

    if args.keep is None and not args.before:
        raise SystemExit("至少给出 --keep N 或 --before YYYY-MM-DD（可加 --dry-run 预演）。")
    if args.keep is not None and args.keep < 0:
        raise SystemExit("--keep 不能为负数。")

    runs = scan_runs()
    selected = select_runs(runs, keep=args.keep, before=args.before)
    if not selected:
        print(f"共 {len(runs)} 次运行，没有需要归档的。")
        return
    archive(selected, dry_run=args.dry_run)
    tail = "（预演，未移动）" if args.dry_run else ""
    print(f"共 {len(runs)} 次运行，归档 {len(selected)} 次，保留 {len(runs) - len(selected)} 次{tail}。")


if __name__ == "__main__":
    main()
