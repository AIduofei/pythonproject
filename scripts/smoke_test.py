"""端到端冒烟测试（无需前端）：数据仓、规则引擎、手动流程、降级路线、CSV 导入。"""
from __future__ import annotations

import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import compute_guard  # noqa: E402,F401

import pandas as pd  # noqa: E402

from agent import rules, runner  # noqa: E402
from datahub import datahub  # noqa: E402
from pipeline.engine import run_nodes  # noqa: E402


def _report(title: str, outcome) -> dict:
    """统一打印一次运行的摘要，并返回指标字典供后续断言使用。"""
    metrics = outcome.record.get("metrics", {})
    print(f"[{title}] run_id={outcome.run_id} steps={len(outcome.steps)} success={outcome.record['success']}")
    for step in outcome.steps:
        print(f"  - {step.tool}: {'OK' if step.ok else 'FAIL'} | {step.message}")
    print(f"  metrics={metrics}")
    return metrics


def main() -> None:
    """六段断言 = 六条验收契约：数据仓、分类、聚类、可视化、降级、CSV 导入。

    刻意不依赖 Streamlit 前端：只要这个脚本通过，就说明"后端能力完整"，
    界面出问题时可据此快速区分是前端还是后端的问题。
    """
    print("== 1. 初始化数据集仓 ==")
    datahub.ensure_seed()
    metas = datahub.list_datasets()
    print(f"数据集数量：{len(metas)} -> {[m['name'] for m in metas]}")
    assert len(metas) >= 4

    print("\n== 2. 任务书示例问题：鸢尾花 + 朴素贝叶斯 ==")
    ds = datahub.get_dataset("iris")
    question = "对鸢尾花数据集，用朴素贝叶斯进行分类，并给出分类结果的精确率和召回率。"
    plan = rules.build_plan(question, ds)
    print(f"意图={plan['intent']} 节点={[n['tool'] for n in plan['nodes']]}")
    assert plan["intent"] == "classification"
    assert any(n["tool"] == "train_naive_bayes" for n in plan["nodes"])

    outcome = run_nodes(ds, plan["nodes"], source="smoke", route="A", question=question)
    metrics = _report("分类", outcome)
    assert metrics.get("accuracy", 0) > 0.85, metrics
    assert "precision" in metrics and "recall" in metrics

    print("\n== 3. 聚类：葡萄酒 KMeans 3 类 ==")
    ds_wine = datahub.get_dataset("wine")
    plan_cluster = rules.build_plan("对葡萄酒数据集做 KMeans 聚类，聚成 3 类并评估轮廓系数", ds_wine)
    assert plan_cluster["intent"] == "clustering"
    outcome_cluster = run_nodes(ds_wine, plan_cluster["nodes"], source="smoke", route="A")
    metrics_cluster = _report("聚类", outcome_cluster)
    assert "silhouette" in metrics_cluster
    assert len(outcome_cluster.steps[-1].figures) == 1, "聚类应生成一张散点图"

    print("\n== 4. 可视化：乳腺癌相关系数热力图 ==")
    ds_bc = datahub.get_dataset("breast_cancer")
    plan_viz = rules.build_plan("画出乳腺癌数据集的相关系数热力图", ds_bc)
    assert plan_viz["intent"] == "visualization"
    outcome_viz = run_nodes(ds_bc, plan_viz["nodes"], source="smoke", route="A")
    _report("可视化", outcome_viz)
    assert outcome_viz.steps[-1].ok and outcome_viz.steps[-1].figures

    print("\n== 5. 无云端配置时的自动降级 ==")
    degraded = runner.run_agent(
        question, "B", "iris",
        llm_config={"base_url": "", "api_key": "", "model": ""},
    )
    print(f"route={degraded['route']} degraded={degraded['degraded']} notices={degraded['notices']}")
    assert degraded["degraded"] and degraded["route"] == "A"
    assert degraded["record"]["success"]

    print("\n== 6. CSV 导入 / 目标列设置 / 删除 ==")
    sample = pd.DataFrame({
        "x1": [1, 2, 3, 4, 5, 6, 7, 8],
        "x2": [8, 7, 6, 5, 4, 3, 2, 1],
        "label": [0, 1, 0, 1, 0, 1, 0, 1],
    })
    buffer = io.BytesIO()
    sample.to_csv(buffer, index=False)
    meta = datahub.import_csv("smoke_sample.csv", buffer.getvalue())
    datahub.set_target(meta["name"], "label")
    loaded = datahub.get_dataset(meta["name"])
    print(f"导入={meta['name']} 行={loaded.meta['n_rows']} 目标列={loaded.meta['target_col']}")
    assert loaded.meta["target_col"] == "label"
    assert loaded.meta["n_rows"] == 8
    datahub.delete_dataset(meta["name"])
    assert meta["name"] not in [m["name"] for m in datahub.list_datasets()]

    print("\n所有冒烟测试通过。")


if __name__ == "__main__":
    main()
