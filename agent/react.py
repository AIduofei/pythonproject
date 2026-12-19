"""路线 B：ReAct 单智能体。Thought → Action(JSON) → Observation 循环，直到输出 final。

职责：把用户需求直接交给大模型，由它逐轮选择 load_dataset / run_tool / final，
本模块负责发消息、解析动作、执行工具、把 Observation 回灌上下文，并落运行档案。

设计：循环上限固定 7 轮——既够走完"填缺失→编码→切分→训练→评估→画图→final"的典型链路，
又能兜住模型死循环或反复失败的失控情况；同时容忍一次 JSON 解析失败（parse_errors ≤ 1），
因为云端模型偶发会在 JSON 外加解释文字，给一次明确纠正比立刻放弃更划算，但绝不允许无限重试。

契约：上游依赖 agent/prompts.REACT_SYSTEM、agent/rules.datasets_text、tools.registry.execute、
pipeline.engine.StepResult、observability.run_record；下游由 agent/runner.run_agent 在 route=B
时调用，返回 {"steps","trace","summary","record","ctx","dataset"}，summary 缺省时回退模板结论。
"""
from __future__ import annotations

import time
from typing import Dict

from agent.common import extract_json
from agent.explain import template_summary
from agent.prompts import REACT_SYSTEM
from agent.rules import datasets_text
from core.contracts import Context
from core.events import emit
from datahub import datahub
from observability.run_record import finalize_run, new_run_id
from pipeline.engine import StepResult
from tools.registry import execute, schemas_text


def run(question: str, dataset, client, max_steps: int = 7) -> Dict:
    """按 ReAct 循环驱动大模型调用工具，返回本次运行的步骤、轨迹与运行档案。

    返回字典：steps 为工具步骤列表（StepResult），trace 为每轮的 thought/action/observation，
    summary 为自然语言结论，record 为落盘后的运行档案，ctx 为最终上下文（可能已切换数据集），
    dataset 为最终使用的数据集名。
    """
    rid = new_run_id()
    ctx = Context(dataset=dataset)
    dataset_name = dataset.meta.get("name", "")
    steps = []
    trace = []
    summary = ""
    parse_errors = 0

    system = REACT_SYSTEM.format(
        datasets=datasets_text(),
        current=f"{dataset_name}（{dataset.meta.get('display', dataset_name)}）",
        tools=schemas_text(),
    )
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": question},
    ]
    emit(rid, "agent", "info", "ReAct 智能体启动", {"max_steps": max_steps})

    for round_no in range(max_steps):
        resp = client.chat(messages, route="B", max_tokens=800)
        text = resp.get("text", "")

        try:
            action = extract_json(text)
            # 解析成功即清零：计数的是「连续」解析失败次数，偶发一次不应累计到后续轮次
            parse_errors = 0
        except ValueError:
            parse_errors += 1
            trace.append({
                "thought": "模型输出无法解析为 JSON",
                "action": "解析失败",
                "observation": text[:120],
            })
            # 第二次连续失败才终止：第一次只纠正提示词，避免因模型的格式马虎直接损失整条链路
            if parse_errors >= 2:
                break
            messages.append({"role": "assistant", "content": text})
            # 把错误输出也留在上下文里，再用明确的纠正提示要求「只输出 JSON」，模型才可能自我修正
            messages.append({"role": "user", "content": "你的输出不是合法 JSON。请只输出一个 JSON 对象。"})
            continue

        thought = action.get("thought", "")
        act = action.get("action")
        observation = ""

        if act == "final":
            summary = action.get("summary", "") or ""
            trace.append({"thought": thought, "action": "final", "observation": "任务结束"})
            break

        if act == "load_dataset":
            name = action.get("dataset", "")
            try:
                # 切换失败时保留原 ctx 与 dataset_name，让后续工具仍能基于旧数据集继续跑
                ctx = Context(dataset=datahub.get_dataset(name))
                dataset_name = name
                observation = f"已切换数据集 {name}，共 {ctx.dataset.meta.get('n_rows')} 行"
            except Exception as e:  # noqa: BLE001
                observation = f"切换数据集失败：{e}"
            trace.append({"thought": thought, "action": f"load_dataset({name})", "observation": observation})

        elif act == "run_tool":
            tool_name = action.get("tool", "")
            params = action.get("params") or {}
            t0 = time.perf_counter()
            res = execute(tool_name, ctx, params)
            duration = round((time.perf_counter() - t0) * 1000, 2)
            steps.append(StepResult(
                index=len(steps), tool=tool_name, params=params, ok=res.ok,
                message=res.message, metrics=res.metrics, figures=res.figures,
                duration_ms=duration, log=res.log, data=res.data,
            ))
            observation = f"{'成功' if res.ok else '失败'}：{res.message}"
            if res.metrics:
                observation += f"；指标={res.metrics}"
            trace.append({
                "thought": thought,
                "action": f"{tool_name} {params}",
                "observation": observation,
            })
            emit(rid, "agent", "ok" if res.ok else "error", f"ReAct 第 {round_no + 1} 轮：{observation}")

        else:
            # 未知动作只回灌提示、不中断循环，给模型一次按规则改正的机会
            observation = "未知 action。只允许 load_dataset / run_tool / final。"
            trace.append({"thought": thought, "action": str(act), "observation": observation})

        messages.append({"role": "assistant", "content": text})
        messages.append({
            "role": "user",
            "content": f"Observation: {observation}\n请继续下一步；任务完成时输出 final。",
        })
    else:
        # for-else：循环走满 max_steps 仍未 break，说明模型没给出 final，补一条终止记录便于回放排查
        trace.append({"thought": "达到最大步数限制", "action": "终止", "observation": "流程结束"})

    if not summary:
        # 模型没给 final 或 summary 为空时用模板兜底，保证任何环境下都有可读结论
        summary = template_summary(question, dataset_name, steps)
    if not steps:
        summary = "智能体未能执行任何工具步骤。" + summary

    record = finalize_run(
        rid, source="agent", route="B", question=question, dataset_name=dataset_name,
        steps=steps, trace=trace, dataset_meta=ctx.dataset.meta, summary=summary,
    )
    return {
        "steps": steps, "trace": trace, "summary": summary, "record": record,
        "ctx": ctx, "dataset": dataset_name,
    }
