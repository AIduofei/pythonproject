"""核心路径测试：上传数据 → 运行挖掘 → 查看结果。

只用标准库 + pytest，不依赖 Streamlit 前端；每个用例自带清理，不污染 data/ 与 runs/。
运行：python -m pytest tests -q
"""
from __future__ import annotations

import io
import shutil
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import compute_guard  # noqa: E402,F401  必须最先导入
from core.paths import DATA_DIR, RUN_DIR  # noqa: E402
from datahub import datahub  # noqa: E402
from observability import run_record  # noqa: E402

SAMPLE = pd.DataFrame({
    "f1": [0.1, 0.4, 0.35, 0.8, 0.75, 1.2, 1.05, 1.6, 1.5, 2.0, 1.9, 2.4],
    "f2": [2.4, 2.0, 2.2, 1.5, 1.7, 1.0, 1.2, 0.4, 0.6, 0.1, 0.3, 0.0],
    "label": [0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1],
})


@pytest.fixture()
def uploaded():
    """上传一份 CSV 并设好目标列，用例结束后删除数据集。

    用 fixture + finally 清理，保证即使断言失败也不留下测试数据。
    """
    buf = io.BytesIO()
    SAMPLE.to_csv(buf, index=False)
    meta = datahub.import_csv("pytest_e2e.csv", buf.getvalue())
    datahub.set_target(meta["name"], "label")
    try:
        yield meta["name"]
    finally:
        shutil.rmtree(DATA_DIR / meta["name"], ignore_errors=True)


def test_upload_registers_metadata(uploaded):
    """上传后应能从仓里读回，元数据与目标列正确。"""
    ds = datahub.get_dataset(uploaded)
    assert ds.meta["n_rows"] == 12
    assert ds.meta["n_cols"] == 3
    assert ds.meta["target_col"] == "label"
    assert any(d["name"] == uploaded for d in datahub.list_datasets())


def test_empty_csv_rejected():
    """空文件必须给出明确错误，而不是静默入库。"""
    with pytest.raises(ValueError):
        datahub.import_csv("empty.csv", b"")


def test_run_produces_record_with_metrics(uploaded):
    """核心路径：规划 → 执行 → 落盘 record.json，指标与混淆矩阵都在。"""
    from agent import rules
    from pipeline.engine import run_nodes

    ds = datahub.get_dataset(uploaded)
    plan = rules.build_plan("用决策树做二分类并画混淆矩阵", ds)
    assert plan["nodes"], "规划失败：没有产出任何步骤"

    outcome = run_nodes(ds, plan["nodes"], source="pytest", route="A", question="pytest 核心路径")
    run_id = outcome.run_id
    try:
        record = outcome.record
        assert record["success"] is True
        assert record["metrics"]["accuracy"] > 0.5

        # 二分类必须写出混淆矩阵四格，供看板直接渲染
        for key in ("cm_tn", "cm_fp", "cm_fn", "cm_tp"):
            assert isinstance(record["metrics"].get(key), int), f"缺少 {key}"

        # 整存矩阵与类名，任意类别数都能直接画
        cm = record["metrics"].get("cm")
        labels = record["metrics"].get("cm_labels")
        assert isinstance(cm, list) and len(cm) == 2 and len(cm[0]) == 2
        assert isinstance(labels, list) and len(labels) == 2

        # 落盘与读回
        assert (RUN_DIR / run_id / "record.json").exists()
        loaded = run_record.load_run(run_id)
        assert loaded and loaded["run_id"] == run_id
        assert any(r["run_id"] == run_id for r in run_record.list_runs(limit=50))
        assert loaded["dataset_meta"]["n_rows"] == 12
    finally:
        shutil.rmtree(RUN_DIR / run_id, ignore_errors=True)


def test_multiclass_matrix_is_persisted():
    """多分类（鸢尾花 3 类）也应整存 3×3 矩阵与三个类名。"""
    from agent import rules
    from pipeline.engine import run_nodes

    ds = datahub.get_dataset("iris")
    plan = rules.build_plan("对鸢尾花数据集用决策树分类，给出准确率并画混淆矩阵", ds)
    outcome = run_nodes(ds, plan["nodes"], source="pytest", route="A")
    run_id = outcome.run_id
    try:
        metrics = outcome.record["metrics"]
        cm = metrics.get("cm")
        labels = metrics.get("cm_labels")
        assert isinstance(cm, list) and len(cm) == 3
        assert all(len(row) == 3 for row in cm)
        assert isinstance(labels, list) and len(labels) == 3
        assert sum(sum(row) for row in cm) > 0
        # 二分类专用字段不应出现在多分类里
        assert "cm_tn" not in metrics
    finally:
        shutil.rmtree(RUN_DIR / run_id, ignore_errors=True)


def test_failed_step_is_recorded(uploaded):
    """错误必须进档案：给一个不存在的列，步骤应记 ok=False 且不中断落盘。"""
    from pipeline.engine import run_nodes

    ds = datahub.get_dataset(uploaded)
    nodes = [{"tool": "plot_scatter", "params": {"x": "no_such_col", "y": "f2"}}]
    outcome = run_nodes(ds, nodes, source="pytest", route="A")
    run_id = outcome.run_id
    try:
        assert outcome.record["success"] is False
        assert outcome.steps[0].ok is False
        assert outcome.steps[0].message, "失败步骤必须留下可读原因"
    finally:
        shutil.rmtree(RUN_DIR / run_id, ignore_errors=True)
