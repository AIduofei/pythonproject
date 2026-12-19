"""按运行档案复现一次运行。

用法：
    python scripts/reproduce.py <run_id>

只读取 runs/<run_id>/record.json 中的 steps[].tool 与 steps[].params，
按同样的顺序重新执行一遍，产出一个新的 run_id 供比对。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import compute_guard  # noqa: E402,F401  必须早于 sklearn/matplotlib
from core.paths import RUN_DIR  # noqa: E402
from datahub import datahub  # noqa: E402
from pipeline.engine import run_nodes  # noqa: E402


def load_record(run_id: str) -> dict:
    """读取指定运行的 record.json；找不到就退出，并明确告诉用户缺哪个文件。"""
    path = RUN_DIR / run_id / "record.json"
    if not path.exists():
        raise SystemExit(f"找不到 {path}，无法复现。")
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    """按档案重放一遍，并把新旧指标逐项打印成对照。"""
    if len(sys.argv) != 2:
        raise SystemExit("用法：python scripts/reproduce.py <run_id>")

    run_id = sys.argv[1].strip()
    record = load_record(run_id)

    dataset = record.get("dataset")
    ds = datahub.get_dataset(dataset)
    nodes = [
        {"tool": step.get("tool"), "params": step.get("params") or {}}
        for step in record.get("steps") or []
        if step.get("tool")
    ]
    if not nodes:
        raise SystemExit("档案里没有可执行的步骤。")

    print(f"原运行：{run_id}")
    print(f"数据集：{dataset}  {ds.meta.get('n_rows')} 行 × {ds.meta.get('n_cols')} 列")
    print("步骤：" + " → ".join(n["tool"] for n in nodes))

    outcome = run_nodes(ds, nodes, source="reproduce", route=record.get("route") or "A",
                        question=f"reproduce {run_id}")
    new_metrics = outcome.record.get("metrics") or {}
    old_metrics = record.get("metrics") or {}

    print(f"新运行：{outcome.run_id}")
    for key in sorted(set(old_metrics) | set(new_metrics)):
        # 混淆矩阵是嵌套列表，逐项打印会刷屏；这里只对照标量指标，矩阵留在档案里看
        if key.startswith("cm_"):
            continue
        print(f"  {key}: {old_metrics.get(key)} -> {new_metrics.get(key)}")
    print("成功" if outcome.record.get("success") else "失败（详见新运行档案）")


if __name__ == "__main__":
    main()
