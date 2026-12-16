"""智能体统一入口：按路线执行，并在云端不可用时自动降级为规则引擎。"""
from __future__ import annotations

from typing import Dict, Optional

from agent import dual, react, rules
from agent.explain import template_summary
from agent.llm_client import LLMClient
from datahub import datahub
from pipeline.engine import RunOutcome, attach_summary, run_nodes


def _rules_run(question: str, dataset, degraded: bool, notices: list) -> Dict:
    plan = rules.build_plan(question, dataset)
    trace = [{
        "thought": reason,
        "action": f"规则加入：{node['tool']}",
        "observation": "等待执行",
    } for node, reason in zip(plan["nodes"], plan["reasons"])]

    outcome = run_nodes(
        dataset, plan["nodes"], source="agent", route="A", question=question, trace=trace,
    )
    summary = template_summary(question, dataset.meta.get("display", dataset.meta.get("name", "")), outcome.steps)
    attach_summary(outcome, summary)

    return {
        "route": "A",
        "degraded": degraded,
        "notices": notices,
        "steps": outcome.steps,
        "trace": trace,
        "summary": summary,
        "record": outcome.record,
        "outcome": outcome,
        "dataset": dataset.meta.get("name", ""),
    }


def run_agent(
    question: str,
    route: str,
    dataset_name: Optional[str],
    llm_config: Optional[dict] = None,
    client: Optional[LLMClient] = None,
) -> Dict:
    """route 取值：A / B / C / auto。"""
    if not question or not question.strip():
        raise ValueError("请先输入数据挖掘需求")

    dataset_name = rules.detect_dataset(question, default=dataset_name)
    if not dataset_name:
        raise ValueError("数据集仓为空，请先载入内置数据集")

    dataset = datahub.get_dataset(dataset_name)
    client = client or LLMClient(**(llm_config or {}))
    notices = []
    degraded = False

    if route == "auto":
        route = "C" if client.available() else "A"

    if route in ("B", "C") and not client.available():
        notices.append("未配置云端大模型 API，已自动降级为规则引擎（路线 A），结果不受影响。")
        return _rules_run(question, dataset, degraded=True, notices=notices)

    if route == "A":
        return _rules_run(question, dataset, degraded=degraded, notices=notices)

    try:
        result = react.run(question, dataset, client) if route == "B" else dual.run(question, dataset, client)
    except Exception as e:  # noqa: BLE001
        notices.append(f"云端自动化执行失败（{e}），已自动降级为规则引擎。")
        return _rules_run(question, dataset, degraded=True, notices=notices)

    outcome = RunOutcome(
        run_id=result["record"]["run_id"],
        steps=result["steps"],
        ctx=result["ctx"],
        record=result["record"],
    )
    return {
        "route": route,
        "degraded": False,
        "notices": notices,
        "steps": result["steps"],
        "trace": result["trace"],
        "summary": result["summary"],
        "record": result["record"],
        "outcome": outcome,
        "dataset": result.get("dataset", dataset_name),
    }
