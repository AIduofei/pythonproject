"""运行档案：把一次运行的全过程（步骤、图、指标、决策轨迹）固化成可回放的文件。

runs/<run_id>/record.json
runs/<run_id>/step1_fig1.png ...

职责：为每次运行建一个目录，把步骤明细、指标、图与决策轨迹写进 record.json，
并提供建档、补写解读、列举与读取能力。
设计原因：图必须落盘——Streamlit 每次交互都会重跑脚本，内存里的图对象活不过一次 rerun；
档案里统一存相对 BASE_DIR 的路径，整个项目目录可整体搬迁、打包导出，绝对路径换台机器就失效。
契约：pipeline.engine 用 new_run_id 与 finalize_run 建档、attach_summary 调 update_run_summary 补解读；
record.json 是唯一事实来源，首页/回放页/结果页与 observability.export 都只读它、不重算指标。
"""
from __future__ import annotations

import json
import random
import string
from datetime import datetime
from typing import Dict, List, Optional

from core.paths import BASE_DIR, RUN_DIR
from core.events import emit


def new_run_id() -> str:
    """生成 run_id：时间戳保证可排序，4 位随机十六进制后缀避免同一秒内并发撞名。"""
    # 只靠到秒的时间戳，同一秒跑两次就会落到同一个目录里，随机后缀用来消歧
    suffix = "".join(random.choices(string.hexdigits.lower()[:16], k=4))
    return datetime.now().strftime("%Y%m%d_%H%M%S_") + suffix


def _save_figures(run_id: str, steps) -> List[dict]:
    """把每一步的图存成 runs/<run_id>/stepN_figM.png，并把相对路径回填进步骤字典。"""
    run_dir = RUN_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    step_dicts = []

    for step in steps:
        fig_paths = []
        for j, fig in enumerate(step.figures):
            path = run_dir / f"step{step.index + 1}_fig{j + 1}.png"
            try:
                # dpi=130 是清晰度与文件体积的折中；bbox_inches="tight" 去掉多余留白
                fig.savefig(path, dpi=130, bbox_inches="tight")
                # 存相对路径：项目目录整体搬走或打包后仍然能定位到这张图
                fig_paths.append(str(path.relative_to(BASE_DIR)))
            except Exception:  # noqa: BLE001
                # 单张图存不下不该让整份档案写不出去，跳过即可，步骤里就少记一条路径
                continue
        step_dicts.append({
            "index": step.index,
            "tool": step.tool,
            "params": step.params,
            "ok": step.ok,
            "message": step.message,
            "metrics": step.metrics,
            "duration_ms": step.duration_ms,
            "figures": fig_paths,
            "log": step.log,
        })
    return step_dicts


def finalize_run(
    run_id: str,
    *,
    source: str,
    route: str,
    question: str,
    dataset_name: str,
    steps,
    trace: Optional[list] = None,
    dataset_meta: Optional[dict] = None,
    summary: str = "",
) -> dict:
    """汇总所有步骤并写出 record.json，返回写入磁盘的档案字典。"""
    step_dicts = _save_figures(run_id, steps)

    metrics: Dict[str, float] = {}
    for step in steps:
        # 指标按步骤顺序合并：后一步的评估值覆盖面更全，会覆盖前一步的同名指标
        metrics.update(step.metrics or {})

    # 成功率按"所有步骤都 ok"判定，任一节点失败即视为本次运行失败
    failed = [s for s in steps if not s.ok]
    record = {
        "run_id": run_id,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "source": source,
        "route": route,
        "question": question,
        "dataset": dataset_name,
        "dataset_meta": {
            "name": dataset_name,
            "n_rows": (dataset_meta or {}).get("n_rows"),
            "n_cols": (dataset_meta or {}).get("n_cols"),
            "target_col": (dataset_meta or {}).get("target_col"),
        },
        "node_count": len(steps),
        "success": len(failed) == 0,
        "metrics": metrics,
        "steps": step_dicts,
        "trace": trace or [],
        "summary": summary,
        "total_ms": round(sum(s.duration_ms for s in steps), 2),
    }

    run_dir = RUN_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    with open(run_dir / "record.json", "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2)

    emit(run_id, "record", "info", f"运行档案已保存：{run_id}", {"success": record["success"]})
    return record


def update_run_summary(run_id: str, summary: str) -> None:
    """补写自然语言解读：解读在运行结束后才生成，所以单独回写档案而不是在建档时传入。"""
    path = RUN_DIR / run_id / "record.json"
    if not path.exists():
        return
    try:
        with open(path, "r", encoding="utf-8") as f:
            record = json.load(f)
        record["summary"] = summary
        with open(path, "w", encoding="utf-8") as f:
            json.dump(record, f, ensure_ascii=False, indent=2)
    except (json.JSONDecodeError, OSError):
        # 档案损坏或写入失败都不抛错：摘要只是锦上添花，不能反过来打断主流程
        pass


def list_runs(limit: int = 100) -> List[dict]:
    """按创建时间倒序列出运行档案，limit 限制条数（首页与回放页只关心最近若干条）。"""
    rows = []
    if not RUN_DIR.exists():
        return rows
    for d in RUN_DIR.iterdir():
        path = d / "record.json"
        # 下划线开头的是归档目录（runs/_archive），不算一次运行
        if d.is_dir() and not d.name.startswith("_") and path.exists():
            try:
                with open(path, "r", encoding="utf-8") as f:
                    rec = json.load(f)
                rows.append(rec)
            except (json.JSONDecodeError, OSError):
                # 单个档案坏掉就跳过，不能因为一个坏文件让整个列表页打不开
                continue
    rows.sort(key=lambda r: r.get("created_at", ""), reverse=True)
    return rows[:limit]


def load_run(run_id: str) -> Optional[dict]:
    """按 run_id 读一份档案；不存在时返回 None，由调用方决定如何提示。"""
    path = RUN_DIR / run_id / "record.json"
    if not path.exists():
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def figure_abs_path(relative_path: str):
    """把档案里的相对路径还原成绝对路径，供界面直接打开图片。"""
    return BASE_DIR / relative_path
