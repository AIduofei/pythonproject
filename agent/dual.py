"""路线 C：规划-执行双智能体。

规划智能体输出完整 DAG → 执行智能体逐步调用工具 → 失败时请求修复并重跑 → 解读智能体生成结论。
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
    if not dag:
        return None
    return {
        "reason": data.get("reason", ""),
        "nodes": [{"tool": d.get("tool"), "params": d.get("params") or {}} for d in dag],
    }


def _interpret(client, question: str, outcome) -> str:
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
        return text or base
    except Exception:  # noqa: BLE001
        return base


def run(question: str, dataset, client) -> Dict:
    meta = dataset.meta
    plan = _plan(client, question, dataset)

    ds_name = plan.get("dataset") or meta.get("name")
    if ds_name != meta.get("name"):
        try:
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
            fix = _ask_fix(client, question, nodes, failed[0])
            if fix:
                trace.append({
                    "thought": fix.get("reason", ""),
                    "action": "执行失败，按修复建议重跑流程",
                    "observation": f"原失败步骤：{failed[0].tool}",
                })
                outcome = run_nodes(
                    dataset, fix["nodes"], source="agent", route="C",
                    question=question, trace=trace,
                )
        except Exception as e:  # noqa: BLE001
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
