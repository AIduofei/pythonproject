"""结果导出：指标 CSV、步骤 CSV、Markdown 报告与整包 ZIP。

只读取 record.json 与它指向的图片，不重新计算任何指标。

职责：把一份运行档案摊平成几种给人看的交付物——一行指标摘要、逐步清单、可粘贴的报告、整包附件。
设计原因：导出只做格式转换、不做重算，指标一律取自 record.json 的 metrics，
这样导出的数字必然与看板、回放页一致，也不会因为环境里缺某个模型库就导不出来。
契约：上游是 ui/result_page 的下载按钮，传入 run_record.load_run / list_runs 读到的档案字典；
产物是 bytes，由 Streamlit 直接作为下载内容，不落盘、也不改动 runs/ 目录。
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
    """把一条档案压成一行摘要：标识信息 + 关键指标，供 CSV 自动推导表头。"""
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
    # 表头按各行字段的并集推导而不是写死：分类运行有 f1、聚类运行只有 silhouette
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
    """把一次运行的步骤清单导成 CSV，便于逐节点核对耗时与结果。"""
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
            # params 是嵌套字典，转成 JSON 字符串塞进单元格，保证每行列数固定
            json.dumps(step.get("params") or {}, ensure_ascii=False),
            ";".join(step.get("figures") or []),
        ])
    return buf.getvalue().encode("utf-8-sig")


def _claim(record: Dict) -> str:
    """挑一句结论：优先取最后一次 evaluate 的消息，其次用运行档案里的 summary。"""
    steps = record.get("steps") or []
    # 倒序找：同一份档案里可能跑过多次评估，最后一次才代表最终模型的表现
    for step in reversed(steps):
        msg = (step.get("message") or "").strip()
        # 要求消息里含数字，过滤掉"评估失败"这类没有信息量的句子
        if step.get("tool") == "evaluate" and any(ch.isdigit() for ch in msg):
            return msg
    return (record.get("summary") or "").strip() or "本次运行没有留下结论句。"


def report_md(record: Dict) -> str:
    """生成 Markdown 运行报告：基本信息、指标、混淆矩阵、步骤表、图清单与复现命令。"""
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
    # 只展示已知口径的指标，避免把工具自定义的中间量混进结论表
    shown = [(k, metrics[k]) for k in METRIC_KEYS if k in metrics]
    if shown:
        lines += ["| 指标 | 值 |", "| --- | --- |"]
        lines += [f"| {k} | {v} |" for k, v in shown]
    else:
        lines.append("本次运行没有产出评估指标（可能只做了可视化或预处理）。")

    cm = metrics.get("cm")
    cm_labels = [str(x) for x in (metrics.get("cm_labels") or [])]
    # 优先渲染完整混淆矩阵；早期档案只有 tn/fp/fn/tp 四格时退化成 2×2 表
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
        # 竖线会截断 Markdown 表格的单元格，先把消息里的 | 转义掉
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
        # 统一以 <run_id>/ 为顶层目录：解压后文件不会散落一地，多次导出也能并存
        zf.writestr(f"{run_id}/record.json", json.dumps(record, ensure_ascii=False, indent=2))
        zf.writestr(f"{run_id}/metrics.csv", metrics_csv([record]))
        zf.writestr(f"{run_id}/steps.csv", steps_csv(record))
        zf.writestr(f"{run_id}/report.md", report_md(record))
        for step in record.get("steps") or []:
            for figure in step.get("figures") or []:
                path = Path(BASE_DIR) / figure
                # 档案里是 runs/<run_id>/xxx.png 的相对路径，压缩包已按 run_id 建好目录，
                # 因此只取文件名落到 <run_id>/ 下，正好与档案内的层级对齐
                if path.exists():
                    zf.write(path, f"{run_id}/{Path(figure).name}")
    return buf.getvalue()
