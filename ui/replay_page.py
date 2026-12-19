"""运行回放页：选择任意历史运行，重演决策轨迹、步骤结果与图表，并查看原始事件流。

可见区域：页头 → 运行选择框 → 四个概要数字 → 问题 / 数据集 / 指标 / 解读 →
决策轨迹折叠区 → 逐步回放（参数、指标、图、日志）→ 原始事件流表。
回放只读 runs/<run_id>/record.json，不重新执行任何工具：档案是当时的事实，重跑会得到另一份结果；
事件流则补上档案之外的细节，便于核对“当时到底发生了什么”。
依赖 observability.run_record（列档案、读单次档案、图片路径）、core.events（读并合并事件分片）、
ui.common / ui.errors / ui.theme（指标与轨迹渲染、失败提示、版式）。
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from core.events import read_events
from observability import run_record
from ui import common, errors, theme


def render() -> None:
    """渲染运行回放页。

    分区顺序：页头 → 运行选择 → 概要指标 → 问题 / 数据集 → 关键指标 → 结果解读
    → 决策轨迹 → 逐步回放 → 原始事件流。
    数据来源：runs/<run_id>/record.json 与 logs/events.jsonl（按 run_id 过滤，读取时合并轮转分片）；
    没有任何档案时给提示并返回，档案损坏或缺失走 ui.errors 说明原因。
    本页只读，不写 session_state（选哪次运行由选择框自身维护）。
    """
    theme.section(
        "运行回放（全流程可查）",
        "每一次运行都会固化为 runs/<run_id>/record.json 与步骤图片，可随时重演当时的决策和结果。",
    )

    # 回放页要能翻到较早的运行，窗口放大到 200 条；仍按创建时间倒序
    runs = run_record.list_runs(200)
    if not runs:
        st.info("还没有运行记录，请先到【手动流程】或【智能体】页执行一次任务。")
        return

    labels = {}
    # 标签带上时间、来源 / 路线与任务摘要，几百次运行里也能一眼认出是哪一次
    for rec in runs:
        summary = rec.get("question") or rec.get("summary") or ""
        labels[rec["run_id"]] = (
            f"{rec.get('created_at', '')} · {rec.get('source')}/{rec.get('route') or '-'} · "
            f"{summary[:30]}"
        )

    selected = st.selectbox("选择一次运行", list(labels), format_func=labels.get)
    record = run_record.load_run(selected)
    # 目录被手工删改或 JSON 写坏时 load_run 返回 None，这里说明原因而不是抛异常白屏
    if not record:
        errors.show(
            "read",
            f"runs/{selected}/record.json 不存在或不是合法 JSON，这一帧无法回放。",
            hint="确认该目录没有被手动删除或改名；也可以换一次运行查看。",
            actions=("换一次运行",),
        )
        return

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("来源", record.get("source", "-"))
    c2.metric("路线", record.get("route") or "-")
    c3.metric("步骤数", record.get("node_count", 0))
    c4.metric("总耗时 (ms)", record.get("total_ms", 0))

    st.markdown(f"**问题 / 任务**：{record.get('question') or '（手动流程）'}")
    st.markdown(f"**数据集**：{record.get('dataset')} · 成功：{record.get('success')}")

    if record.get("metrics"):
        st.markdown("**关键指标**")
        common.render_metrics(record["metrics"])

    if record.get("summary"):
        st.markdown("**结果解读**")
        st.info(record["summary"])

    if record.get("trace"):
        with st.expander("决策轨迹（白盒）", expanded=False):
            common.render_trace(record["trace"])

    st.markdown("**逐步回放**")
    # 参数、指标、图、日志都从档案原样重放，不重新调用任何工具，回放才是“当时的现场”
    for step in record.get("steps", []):
        mark = "成功" if step.get("ok") else "失败"
        with st.expander(
            f"步骤 {step.get('index', 0) + 1} · {step.get('tool')} · {mark} · "
            f"{step.get('duration_ms', 0)} ms",
            expanded=False,
        ):
            st.markdown(f"**执行说明**：{step.get('message', '')}")
            if step.get("params"):
                st.code(str(step["params"]), language="json")
            if step.get("metrics"):
                common.render_metrics(step["metrics"])
            for fig_path in step.get("figures", []):
                # 图片可能被清理过，缺失就跳过这张，不让整步回放失败
                abs_path = run_record.figure_abs_path(fig_path)
                if abs_path.exists():
                    st.image(str(abs_path), use_container_width=True)
            if step.get("log"):
                st.text("\n".join(step["log"]))

    with st.expander("原始事件流（events.jsonl）", expanded=False):
        # read_events 会按「旧分片 → 当前文件」合并 events.jsonl.1/.2/.3，
        # 所以轮转之前的历史仍然读得到；limit 只截尾部，避免整表过大拖慢页面
        events = read_events(record["run_id"], limit=500)
        if events:
            st.dataframe(pd.DataFrame(events), hide_index=True, use_container_width=True)
        else:
            st.caption("没有事件记录")
