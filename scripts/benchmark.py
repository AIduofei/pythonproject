"""性能基线：固定一条流程多轮计时，结果落 logs/benchmark.json，便于改动前后对比。

用法：
    python scripts/benchmark.py
    python scripts/benchmark.py --rounds 10 --dataset breast_cancer

流程固定为 标准化 → 切分 → 决策树 → 评估（不含绘图，避免把出图时间混进来）。
每轮产生的临时运行档案会被清理，不会污染 runs/。

为什么固定这一条流程：性能基线只在"流程完全一致"时才有可比性，
多一步少一步都会让改动前后的数字失去意义；绘图单独排除是因为它受采样点数影响最大。
"""
from __future__ import annotations

import argparse
import json
import platform
import shutil
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import compute_guard  # noqa: E402,F401  必须早于 sklearn/matplotlib
from core.paths import LOG_DIR, RUN_DIR  # noqa: E402
from datahub import datahub  # noqa: E402
from pipeline.engine import run_nodes  # noqa: E402

NODES = [
    {"tool": "standardize"},
    {"tool": "split_data", "params": {"test_size": 0.2, "random_state": 42}},
    # max_depth=0 表示不限制深度，保证每轮模型结构完全一致、可比
    {"tool": "train_decision_tree", "params": {"max_depth": 0}},
    {"tool": "evaluate"},
]


def _stats(values):
    """返回 min / median / max 三个数：中位数抗抖动，极值反映最坏情况。"""
    return {
        "min": round(min(values), 2),
        "median": round(statistics.median(values), 2),
        "max": round(max(values), 2),
    }


def main() -> None:
    """跑多轮固定流程，打印每步耗时并把结果写入 logs/benchmark.json。"""
    parser = argparse.ArgumentParser(description="跑固定流程的性能基线")
    parser.add_argument("--rounds", type=int, default=5, help="重复轮数（默认 5）")
    parser.add_argument("--dataset", default="breast_cancer", help="数据集名（默认 breast_cancer）")
    parser.add_argument("--out", default=str(LOG_DIR / "benchmark.json"), help="结果写入的文件")
    args = parser.parse_args()

    rounds = max(1, int(args.rounds))
    ds = datahub.get_dataset(args.dataset)
    if ds is None:
        raise SystemExit(f"数据集仓里没有 {args.dataset}。")

    print(f"数据集：{args.dataset}  {ds.meta.get('n_rows')} 行 × {ds.meta.get('n_cols')} 列")
    print(f"流程：{' → '.join(n['tool'] for n in NODES)}")
    print(f"轮数：{rounds}\n")

    totals, per_step = [], {}
    for i in range(rounds):
        t0 = time.perf_counter()
        outcome = run_nodes(ds, NODES, source="benchmark", route="A", question="性能基线")
        wall = (time.perf_counter() - t0) * 1000
        totals.append(wall)
        for step in outcome.steps:
            per_step.setdefault(step.tool, []).append(step.duration_ms)
        print(f"  第 {i + 1} 轮：{wall:.0f} ms，准确率 {(outcome.record.get('metrics') or {}).get('accuracy')}")
        # 基准只看耗时，临时档案立即删除，避免几十个 run 污染列表页
        shutil.rmtree(RUN_DIR / outcome.run_id, ignore_errors=True)

    print("\n每步耗时（ms）")
    rows = []
    for tool in [n["tool"] for n in NODES]:
        values = per_step.get(tool)
        if not values:
            continue
        st = _stats(values)
        rows.append({"tool": tool, **st})
        print(f"  {tool:<22} min {st['min']:>7}  median {st['median']:>7}  max {st['max']:>7}")
    total = _stats(totals)
    print(f"  {'整条流程':<20} min {total['min']:>7}  median {total['median']:>7}  max {total['max']:>7}")

    payload = {
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "dataset": args.dataset,
        "n_rows": ds.meta.get("n_rows"),
        "n_cols": ds.meta.get("n_cols"),
        "rounds": rounds,
        "nodes": [n["tool"] for n in NODES],
        "total_ms": total,
        "steps": rows,
        "env": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "max_plot_points": compute_guard.MAX_PLOT_POINTS,
        },
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n基线已写入 {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
