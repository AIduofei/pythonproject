"""智能体统一入口：按路线执行，并在云端不可用时自动降级为规则引擎。

职责：解析目标数据集、构造云端客户端、按 route 分发到 A / B / C 三条路线，并统一返回结构，
让 UI 只依赖一份结果契约，不必关心本次走的是哪条路线。

设计：统一降级而不是让 B/C 直接报错——现场演示常遇断网或无 Key，若三条路线返回结构不一致，
页面就要到处写容错；把降级收敛在入口一处，并用 degraded / notices 如实标注（绝不伪装成大模型输出），
评审时既能看到完整流程，也能看出这次确实没调到大模型。

契约：上游依赖 agent.rules / agent.react / agent.dual / agent.llm_client 与 pipeline.engine
（run_nodes、attach_summary、RunOutcome）；下游由 ui/agent_page.py 与 ui/compare_page.py 调用，
返回 route / degraded / notices / steps / trace / summary / record / outcome / dataset 九个键。
"""
from __future__ import annotations

from typing import Dict, Optional

from agent import dual, react, rules
from agent.explain import template_summary
from agent.llm_client import LLMClient
from datahub import datahub
from pipeline.engine import RunOutcome, attach_summary, run_nodes


def _rules_run(question: str, dataset, degraded: bool, notices: list) -> Dict:
    """执行路线 A，并把降级标记与提示原样带进统一返回结构。"""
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
    """route 取值：A / B / C / auto。

    返回字典：route 为实际执行的路线（可能是降级后的 A），degraded 表示是否发生降级，
    notices 为给用户看的降级原因提示，steps 为工具步骤列表，trace 为决策轨迹，
    summary 为自然语言结论，record 为落盘运行档案，outcome 为 RunOutcome（含 run_id 与 ctx），
    dataset 为最终使用的数据集名。B/C 结果字段与路线 A 完全一致。
    """
    if not question or not question.strip():
        raise ValueError("请先输入数据挖掘需求")

    # 问题里点名了数据集就覆盖下拉框的选择，未点名才沿用调用方传入的默认值
    dataset_name = rules.detect_dataset(question, default=dataset_name)
    if not dataset_name:
        raise ValueError("数据集仓为空，请先载入内置数据集")

    dataset = datahub.get_dataset(dataset_name)
    client = client or LLMClient(**(llm_config or {}))
    notices = []
    degraded = False

    if route == "auto":
        # auto 的判定只看「是否配置了云端」：有云端用规划-执行（能力最强），没云端直接走规则引擎，
        # 不选 B 是因为 B 与 C 都依赖大模型，能力却弱于 C
        route = "C" if client.available() else "A"

    if route in ("B", "C") and not client.available():
        # 显式选了 B/C 但云端没配好：不抛错，降级到 A 并如实说明，任务仍可完成
        notices.append("未配置云端大模型 API，已自动降级为规则引擎（路线 A），结果不受影响。")
        return _rules_run(question, dataset, degraded=True, notices=notices)

    if route == "A":
        return _rules_run(question, dataset, degraded=degraded, notices=notices)

    try:
        result = react.run(question, dataset, client) if route == "B" else dual.run(question, dataset, client)
    except Exception as e:  # noqa: BLE001
        # 云端调用异常（网络、HTTP 错误、JSON 解析不出 DAG 等）同样降级，并把原因写进 notices，
        # 保证 UI 拿到的永远是同一套字段，也让用户知道这次不是大模型的结果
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
