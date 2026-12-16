"""结果导出：指标 CSV、步骤 CSV、Markdown 报告与整包 ZIP。

只读取 record.json 与它指向的图片，不重新计算任何指标。
"""
from __future__ import annotations

import csv
import io
import json
import zipfile
from pathlib import Path
from typing import Dict, List

from core.paths import BASE_DIR

METRIC_KEYS = ["accuracy", "precision", "recall", "f1", "silhouette", "rmse", "r2"]


def _flat_row(record: Dict) -> Dict[str, object]:
    meta = record.get("dataset_meta") or {}
    metrics = record.get("metrics") or {}
    row: Dict[str, object] = {
        "run_id": record.get("run_id"),
        "created_at": record.get("created_at"),
        "dataset": record.get("dataset"),
        "route": record.get("route"),
        "source": record.get("source"),
        "success": record.get("success"),
        "n_rows": meta.get("n_rows"),
        "n_cols": meta.get("n_cols"),
        "target_col": meta.get("target_col"),
        "n_steps": len(record.get("steps") or []),
        "total_ms": record.get("total_ms"),
    }
    for key in METRIC_KEYS:
        if key in metrics:
            row[key] = metrics[key]
    return row


def metrics_csv(records: List[Dict]) -> bytes:
    """一次运行或多次运行的一行摘要；utf-8-sig 便于 Excel 直接打开。"""
    rows = [_flat_row(r) for r in records]
    fields: List[str] = []
    for row in rows:
        for k in row:
            if k not in fields:
                fields.append(k)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fields)
    writer.writeheader()
    for row in rows:
        writer.writerow({k: row.get(k, "") for k in fields})
    return buf.getvalue().encode("utf-8-sig")


def steps_csv(record: Dict) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["step", "tool", "ok", "duration_ms", "message", "params", "figures"])
    for i, step in enumerate(record.get("steps") or [], start=1):
        writer.writerow([
            i,
            step.get("tool"),
            step.get("ok"),
            step.get("duration_ms"),
            step.get("message"),
            json.dumps(step.get("params") or {}, ensure_ascii=False),
            ";".join(step.get("figures") or []),
        ])
    return buf.getvalue().encode("utf-8-sig")


def _claim(record: Dict) -> str:
    steps = record.get("steps") or []
    for step in reversed(steps):
        msg = (step.get("message") or "").strip()
        if step.get("tool") == "evaluate" and any(ch.isdigit() for ch in msg):
            return msg
    return (record.get("summary") or "").strip() or "本次运行没有留下结论句。"


def report_md(record: Dict) -> str:
    meta = record.get("dataset_meta") or {}
    metrics = record.get("metrics") or {}
    steps = record.get("steps") or []
    run_id = record.get("run_id", "—")

    lines = [
        f"# 运行报告 · {run_id}",
        "",
        f"> {_claim(record)}",
        "",
        "## 基本信息",
        "",
        "| 项 | 值 |",
        "| --- | --- |",
        f"| 数据集 | {record.get('dataset', '—')} |",
        f"| 数据规模 | {meta.get('n_rows', '—')} 行 × {meta.get('n_cols', '—')} 列 |",
        f"| 目标列 | {meta.get('target_col') or '—'} |",
        f"| 路线 / 来源 | {record.get('route', '—')} / {record.get('source', '—')} |",
        f"| 开始时间 | {record.get('created_at', '—')} |",
        f"| 总耗时 | {(record.get('total_ms') or 0) / 1000:.2f}s |",
        f"| 结果 | {'成功' if record.get('success') else '失败'} |",
        "",
        "## 指标",
        "",
    ]
    shown = [(k, metrics[k]) for k in METRIC_KEYS if k in metrics]
    if shown:
        lines += ["| 指标 | 值 |", "| --- | --- |"]
        lines += [f"| {k} | {v} |" for k, v in shown]
    else:
        lines.append("本次运行没有产出评估指标（可能只做了可视化或预处理）。")

    cm = metrics.get("cm")
    cm_labels = [str(x) for x in (metrics.get("cm_labels") or [])]
    if isinstance(cm, list) and cm and len(cm_labels) == len(cm):
        lines += ["", "混淆矩阵（行=真实，列=预测）：", ""]
        lines.append("| 真实 \\ 预测 | " + " | ".join(cm_labels) + " |")
        lines.append("| --- | " + " | ".join("---" for _ in cm_labels) + " |")
        for label, row in zip(cm_labels, cm):
            lines.append(f"| {label} | " + " | ".join(str(v) for v in row) + " |")
    elif "cm_tn" in metrics:
        lines += [
            "",
            "混淆矩阵（行=真实，列=预测）：",
            "",
            "| | 预测 0 | 预测 1 |",
            "| --- | --- | --- |",
            f"| 真实 0 | {metrics.get('cm_tn')} | {metrics.get('cm_fp')} |",
            f"| 真实 1 | {metrics.get('cm_fn')} | {metrics.get('cm_tp')} |",
        ]

    lines += ["", "## 步骤", "", "| # | 工具 | 结果 | 耗时 | 说明 |", "| --- | --- | --- | --- | --- |"]
    for i, step in enumerate(steps, start=1):
        ok = "通过" if step.get("ok") else "失败"
        msg = (step.get("message") or "").replace("|", "\\|")
        lines.append(
            f"| {i} | `{step.get('tool')}` | {ok} | {step.get('duration_ms')} ms | {msg} |"
        )

    figs = [f for s in steps for f in (s.get("figures") or [])]
    if figs:
        lines += ["", "## 图", ""]
        lines += [f"- `{f}`" for f in figs]

    lines += [
        "",
        "## 复现",
        "",
        "```bash",
        f"python scripts/reproduce.py {run_id}",
        "```",
        "",
        "档案与图片位于 `runs/" + str(run_id) + "/`，同目录下的 `record.json` 是唯一事实来源。",
        "",
    ]
    return "\n".join(lines)


def bundle_zip(record: Dict) -> bytes:
    """record.json + 两个 CSV + 报告 + 所有图片，一次性打包。"""
    run_id = str(record.get("run_id") or "run")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{run_id}/record.json", json.dumps(record, ensure_ascii=False, indent=2))
        zf.writestr(f"{run_id}/metrics.csv", metrics_csv([record]))
        zf.writestr(f"{run_id}/steps.csv", steps_csv(record))
        zf.writestr(f"{run_id}/report.md", report_md(record))
        for step in record.get("steps") or []:
            for figure in step.get("figures") or []:
                path = Path(BASE_DIR) / figure
                if path.exists():
                    zf.write(path, f"{run_id}/{Path(figure).name}")
    return buf.getvalue()
