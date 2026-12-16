"""运行档案：把一次运行的全过程（步骤、图、指标、决策轨迹）固化成可回放的文件。

runs/<run_id>/record.json
runs/<run_id>/step1_fig1.png ...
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
    suffix = "".join(random.choices(string.hexdigits.lower()[:16], k=4))
    return datetime.now().strftime("%Y%m%d_%H%M%S_") + suffix


def _save_figures(run_id: str, steps) -> List[dict]:
    run_dir = RUN_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    step_dicts = []

    for step in steps:
        fig_paths = []
        for j, fig in enumerate(step.figures):
            path = run_dir / f"step{step.index + 1}_fig{j + 1}.png"
            try:
                fig.savefig(path, dpi=130, bbox_inches="tight")
                fig_paths.append(str(path.relative_to(BASE_DIR)))
            except Exception:  # noqa: BLE001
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
    step_dicts = _save_figures(run_id, steps)

    metrics: Dict[str, float] = {}
    for step in steps:
        metrics.update(step.metrics or {})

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
        pass


def list_runs(limit: int = 100) -> List[dict]:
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
                continue
    rows.sort(key=lambda r: r.get("created_at", ""), reverse=True)
    return rows[:limit]


def load_run(run_id: str) -> Optional[dict]:
    path = RUN_DIR / run_id / "record.json"
    if not path.exists():
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def figure_abs_path(relative_path: str):
    return BASE_DIR / relative_path
