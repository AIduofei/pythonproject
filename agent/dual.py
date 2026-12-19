"""路线 C：规划-执行双智能体。

规划智能体输出完整 DAG → 执行智能体逐步调用工具 → 失败时请求修复并重跑 → 解读智能体生成结论。

职责：三个角色各发一次（或共两次）云端请求，规划只出计划不执行，执行交给 pipeline.run_nodes，
解读只读指标不产数，避免单一模型既当裁判又当运动员。

设计：失败后要再问一次修复，是因为规划阶段看不到真实数据分布与参数冲突，一次成功的概率有限；
把「失败步骤 + 原始报错 + 原 DAG」回灌，让模型给修正后的完整流程重跑，比直接报错给用户更实用，
而修复本身再失败也只记录到 trace、保留原始结果，不退化为异常。

契约：上游依赖 agent/prompts 的四段模板、tools.registry.schemas_text、pipeline.engine
（run_nodes / attach_summary / StepResult）；下游由 agent/runner.run_agent 在 route=C 时调用，
返回 {"steps","trace","summary","record","ctx","dataset"}，字段含义与路线 B 保持一致。
"""
from __future__ import annotations

import json
from typing import Dict, Optional

from agent.common import extract_json
from agent.explain import template_summary
from agent.prompts import FIX_SYSTEM, INTERPRETER_SYSTEM, PLANNER_SYSTEM
from agent.rules import datasets_text
from datahub import datahub
from pipeline.engine import StepResult, attach_summary, run_nodes
from tools.registry import schemas_text


def _plan(client, question: str, dataset) -> Dict:
    # 把数据集元信息一并塞进 system，规划才能判断要不要编码类别列、k 取多少
    meta = dataset.meta
    system = PLANNER_SYSTEM.format(
        datasets=datasets_text(),
        current=f"{meta.get('name')}（{meta.get('display', meta.get('name'))}）",
        dataset_meta=json.dumps({
            "n_rows": meta.get("n_rows"), "n_cols": meta.get("n_cols"),
            "target_col": meta.get("target_col"),
            "numeric_cols": (meta.get("numeric_cols") or [])[:12],
            "categorical_cols": meta.get("categorical_cols") or [],
            "missing_rate": meta.get("missing_rate"),
        }, ensure_ascii=False),
        tools=schemas_text(),
    )
    resp = client.chat(
        [{"role": "system", "content": system}, {"role": "user", "content": question}],
        route="C", max_tokens=1200,
    )
    return extract_json(resp.get("text", ""))


def _ask_fix(client, question: str, nodes: list, failed: StepResult) -> Optional[Dict]:
    system = FIX_SYSTEM.format(tools=schemas_text())
    payload = json.dumps({
        "question": question,
        "dag": nodes,
        "failed_step": {
            "tool": failed.tool,
            "params": failed.params,
            "error": failed.message,
        },
    }, ensure_ascii=False)
    resp = client.chat(
        [{"role": "system", "content": system}, {"role": "user", "content": payload}],
        route="C", max_tokens=1000,
    )
    data = extract_json(resp.get("text", ""))
    dag = data.get("dag") or []
    # 没有 dag 就当修复失败返回 None，调用方会保留第一次的执行结果，而不是拿空流程覆盖
    if not dag:
        return None
    return {
        "reason": data.get("reason", ""),
        "nodes": [{"tool": d.get("tool"), "params": d.get("params") or {}} for d in dag],
    }


def _interpret(client, question: str, outcome) -> str:
    # 先算好模板结论，后面无论是无云端、模型返回空还是调用异常，都能退回它
    base = template_summary(question, outcome.record.get("dataset", ""), outcome.steps)
    if not client.available():
        return base
    try:
        payload = json.dumps({
            "question": question,
            "metrics": outcome.record.get("metrics", {}),
            "steps": [
                {"tool": s.tool, "ok": s.ok, "message": s.message}
                for s in outcome.steps
            ],
        }, ensure_ascii=False)
        resp = client.chat(
            [{"role": "system", "content": INTERPRETER_SYSTEM}, {"role": "user", "content": payload}],
            route="C", max_tokens=300,
        )
        text = (resp.get("text") or "").strip()
        # 模型返回空串时同样退回模板结论，避免结论区出现空白
        return text or base
    except Exception:  # noqa: BLE001
        return base


def run(question: str, dataset, client) -> Dict:
    """跑完整条「规划 → 执行 → 失败修复 → 解读」链路，返回与路线 B 同构的结果字典。

    返回字典：steps 为最终执行结果的步骤列表（修复重跑成功后即为新一轮步骤），
    trace 记录规划理由、每步动作与修复过程，summary 为自然语言结论，record 为运行档案，
    ctx 为执行后的上下文，dataset 为实际使用的数据集名。
    """
    meta = dataset.meta
    plan = _plan(client, question, dataset)

    ds_name = plan.get("dataset") or meta.get("name")
    if ds_name != meta.get("name"):
        try:
            # 规划可能挑中另一个数据集；取不到时回退到调用方传入的那个，不能让整条路线因此崩掉
            dataset = datahub.get_dataset(ds_name)
        except Exception:  # noqa: BLE001
            ds_name = meta.get("name")
            dataset = datahub.get_dataset(ds_name)

    dag = plan.get("dag") or []
    if not dag:
        raise ValueError("规划智能体未返回有效 DAG")

    nodes = [{"tool": d.get("tool"), "params": d.get("params") or {}} for d in dag]
    trace = [{
        "thought": plan.get("goal", ""),
        "action": "规划完成",
        "observation": f"共 {len(dag)} 步，预期：{plan.get('expected', '')}",
    }]
    trace += [{
        "thought": d.get("reason", ""),
        "action": f"规划：{d.get('tool')} {d.get('params') or {}}",
        "observation": "待执行",
    } for d in dag]

    outcome = run_nodes(dataset, nodes, source="agent", route="C", question=question, trace=trace)

    failed = [s for s in outcome.steps if not s.ok]
    if failed:
        try:
            # 只用第一个失败步骤去问修复：流程是顺序执行且默认遇错即停，后面的步骤根本没跑
            fix = _ask_fix(client, question, nodes, failed[0])
            if fix:
                trace.append({
                    "thought": fix.get("reason", ""),
                    "action": "执行失败，按修复建议重跑流程",
                    "observation": f"原失败步骤：{failed[0].tool}",
                })
                # 重跑是「整条流程重来」而非只补失败步：前面的步骤依赖上下文（如切分结果），
                # 单步重放容易拿到不一致的状态
                outcome = run_nodes(
                    dataset, fix["nodes"], source="agent", route="C",
                    question=question, trace=trace,
                )
        except Exception as e:  # noqa: BLE001
            # 修复请求本身失败（解析不出 JSON、网络抖动等）不升级为异常，保留原执行结果照常解读
            trace.append({
                "thought": f"修复请求失败：{e}",
                "action": "保留原始执行结果",
                "observation": "",
            })

    summary = _interpret(client, question, outcome)
    attach_summary(outcome, summary)

    return {
        "steps": outcome.steps,
        "trace": trace,
        "summary": summary,
        "record": outcome.record,
        "ctx": outcome.ctx,
        "dataset": ds_name,
    }
