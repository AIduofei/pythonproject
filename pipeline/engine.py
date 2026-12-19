"""流程引擎：顺序执行节点、逐步记录、生成运行档案。

刻意保持"顺序、单线程、无隐式重试"：每步的输入输出都能在档案里一一对上，
出错时停在哪一步、原因是什么一目了然，这比并行加速更重要；
每个节点执行前后都 emit 事件，且全部 emit 完成后才 finalize 写汇总档案，
因此即便收尾阶段失败，前面步骤的现场也早已逐条落盘。

契约：输入 datahub 的 DatasetObj 与节点列表（tool / params / stop_on_error），
经 tools.registry.execute 调度工具，最后交给 observability.run_record 落 record.json。
"""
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
    """单个节点的执行快照：入参、结果、耗时与图表，逐字段对应档案里的一条 step。"""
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
    """一次运行的完整结果：run_id、各步骤快照、执行上下文与已落盘的档案内容。"""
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

    stop_on_error 只有显式写成 False 才继续跑后续节点，默认从严中断：一个失败步骤留下的
    残缺产物若被后续节点继续消费，容易产出"看起来成功、实则错位"的结果。
    """
    # 允许外部传入 run_id（如智能体已先建好档案），缺省才新生成，保证事件流与档案同号。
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
        # 每步结束立刻落事件，而不是攒到最后一次性写，中途异常时现场不会丢。
        emit(
            rid, "engine", "ok" if res.ok else "error",
            f"[步骤 {i + 1}] {name}：{res.message}",
            {"metrics": res.metrics, "duration_ms": round(duration, 2)},
        )

        if not res.ok and node.get("stop_on_error", True):
            emit(rid, "engine", "error", f"流程在第 {i + 1} 步中断")
            break

    # 全部步骤 emit 完毕才 finalize：事件是增量落盘的，档案是本次运行的汇总快照。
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
    """把自然语言解读写回运行档案（回放页可见）。

    内存里的 record 与磁盘上的档案同步更新，保证界面读到的与落盘的一致。
    """
    outcome.record["summary"] = summary
    update_run_summary(outcome.run_id, summary)
