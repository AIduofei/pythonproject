"""导出功能的纯逻辑测试：不依赖前端，只验证产物内容。

手工构造一份最小 record（而不是跑一次真实挖掘），是为了让断言聚焦"导出格式"
本身；真实运行产生的档案字段更全，但格式契约由这份固定样本守住。
"""
from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from observability import export  # noqa: E402

RECORD = {
    "run_id": "20260101_000000_abcd",
    "created_at": "2026-01-01 00:00:00",
    "dataset": "iris",
    "route": "A",
    "source": "pytest",
    "success": True,
    "total_ms": 1234,
    "dataset_meta": {"n_rows": 150, "n_cols": 5, "target_col": "target"},
    "metrics": {
        "accuracy": 0.96, "precision": 0.95, "recall": 0.94,
        "cm_tn": 40, "cm_fp": 2, "cm_fn": 2, "cm_tp": 70,
    },
    "steps": [
        {"tool": "load_dataset", "ok": True, "duration_ms": 3, "message": "150 行", "params": {}},
        {"tool": "evaluate", "ok": True, "duration_ms": 12,
         "message": "准确率 0.960 · 精确率 0.950", "figures": ["runs/x/step2_fig1.png"]},
    ],
}


def test_metrics_csv_single_row():
    data = export.metrics_csv([RECORD]).decode("utf-8-sig")
    header, row = data.strip().splitlines()[:2]
    assert "run_id" in header and "accuracy" in header
    assert "20260101_000000_abcd" in row
    assert "0.96" in row


def test_steps_csv_lists_each_step():
    data = export.steps_csv(RECORD).decode("utf-8-sig")
    lines = data.strip().splitlines()
    assert lines[0].startswith("step,tool,ok")
    assert len(lines) == 3  # 表头 + 2 步


def test_report_md_contains_claim_and_matrix():
    md = export.report_md(RECORD)
    assert "20260101_000000_abcd" in md
    assert "准确率 0.960" in md          # 结论句取评估步骤
    assert "| 真实 0 | 40 | 2 |" in md    # 混淆矩阵真实存在
    assert "python scripts/reproduce.py 20260101_000000_abcd" in md


def test_bundle_zip_has_all_parts():
    raw = export.bundle_zip(RECORD)
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        names = zf.namelist()
    for expected in ("record.json", "metrics.csv", "steps.csv", "report.md"):
        assert any(n.endswith(expected) for n in names), f"缺少 {expected}"
