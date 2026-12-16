"""Pipeline 流程引擎：顺序执行节点、记录每一步、生成运行档案。"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import List, Optional

from core.contracts import Context, DatasetObj
from core.events import emit
from observability.run_record import finalize_run, new_run_id, update_run_summary
from tools.registry import execute


@dataclass
class StepResult:
    index: int
    tool: str
    params: dict
    ok: bool
    message: str
    metrics: dict = field(default_factory=dict)
    figures: list = field(default_factory=list)
    duration_ms: float = 0.0
    log: list = field(default_factory=list)
    data: object = None


@dataclass
class RunOutcome:
    run_id: str
    steps: List[StepResult]
    ctx: Context
    record: dict


def run_nodes(
    dataset: DatasetObj,
    nodes: List[dict],
    *,
    source: str = "manual",
    route: str = "",
    question: str = "",
    trace: Optional[list] = None,
    run_id: Optional[str] = None,
) -> RunOutcome:
    """按节点列表顺序执行。

    node 结构：{"tool": "工具名", "params": {...}, "stop_on_error": True}
    """
    rid = run_id or new_run_id()
    ctx = Context(dataset=dataset)
    steps: List[StepResult] = []

    emit(rid, "engine", "info", f"流程开始：共 {len(nodes)} 个节点，来源={source}，路线={route or '-'}")

    for i, node in enumerate(nodes):
        name = node.get("tool")
        params = node.get("params") or {}
        emit(rid, "engine", "info", f"[步骤 {i + 1}] 开始执行 {name}", {"params": params})

        t0 = time.perf_counter()
        res = execute(name, ctx, params)
        duration = (time.perf_counter() - t0) * 1000

        steps.append(StepResult(
            index=i, tool=name, params=params, ok=res.ok, message=res.message,
            metrics=res.metrics, figures=res.figures, duration_ms=round(duration, 2),
            log=res.log, data=res.data,
        ))
        emit(
            rid, "engine", "ok" if res.ok else "error",
            f"[步骤 {i + 1}] {name}：{res.message}",
            {"metrics": res.metrics, "duration_ms": round(duration, 2)},
        )

        if not res.ok and node.get("stop_on_error", True):
            emit(rid, "engine", "error", f"流程在第 {i + 1} 步中断")
            break

    record = finalize_run(
        rid,
        source=source,
        route=route,
        question=question,
        dataset_name=dataset.meta.get("name", ""),
        steps=steps,
        trace=trace or [],
        dataset_meta=ctx.dataset.meta,
    )
    return RunOutcome(run_id=rid, steps=steps, ctx=ctx, record=record)


def attach_summary(outcome: RunOutcome, summary: str) -> None:
    """把自然语言解读写回运行档案（回放页可见）。"""
    outcome.record["summary"] = summary
    update_run_summary(outcome.run_id, summary)
