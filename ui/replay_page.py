"""运行回放页：选择任意历史运行，重演决策轨迹、步骤结果与图表，并查看原始事件流。"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from core.events import read_events
from observability import run_record
from ui import common, errors, theme


def render() -> None:
    theme.section(
        "运行回放（全流程可查）",
        "每一次运行都会固化为 runs/<run_id>/record.json 与步骤图片，可随时重演当时的决策和结果。",
    )

    runs = run_record.list_runs(200)
    if not runs:
        st.info("还没有运行记录，请先到【手动流程】或【智能体】页执行一次任务。")
        return

    labels = {}
    for rec in runs:
        summary = rec.get("question") or rec.get("summary") or ""
        labels[rec["run_id"]] = (
            f"{rec.get('created_at', '')} · {rec.get('source')}/{rec.get('route') or '-'} · "
            f"{summary[:30]}"
        )

    selected = st.selectbox("选择一次运行", list(labels), format_func=labels.get)
    record = run_record.load_run(selected)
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
                abs_path = run_record.figure_abs_path(fig_path)
                if abs_path.exists():
                    st.image(str(abs_path), use_container_width=True)
            if step.get("log"):
                st.text("\n".join(step["log"]))

    with st.expander("原始事件流（events.jsonl）", expanded=False):
        events = read_events(record["run_id"], limit=500)
        if events:
            st.dataframe(pd.DataFrame(events), hide_index=True, use_container_width=True)
        else:
            st.caption("没有事件记录")
