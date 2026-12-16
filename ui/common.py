"""界面公共组件：当前数据集、大模型配置、步骤与决策轨迹渲染。"""
from __future__ import annotations

import html as html_lib
import json

import pandas as pd
import streamlit as st

from datahub import datahub

METRIC_LABELS = {
    "accuracy": "准确率",
    "precision": "精确率",
    "recall": "召回率",
    "f1": "F1",
    "silhouette": "轮廓系数",
    "inertia": "惯性",
    "explained_variance": "累计解释方差",
}


def current_dataset():
    name = st.session_state.get("dataset_name")
    if not name:
        return None
    try:
        return datahub.get_dataset(name)
    except Exception:  # noqa: BLE001
        return None


def llm_config() -> dict:
    return {
        "base_url": st.session_state.get("llm_base", ""),
        "api_key": st.session_state.get("llm_key", ""),
        "model": st.session_state.get("llm_model", ""),
        "timeout": int(st.session_state.get("llm_timeout", 30)),
    }


def render_metrics(metrics: dict, label: str = "指标") -> None:
    if not metrics:
        return
    rows = [{"指标": METRIC_LABELS.get(k, k), "数值": v} for k, v in metrics.items()]
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)


def render_data(data) -> None:
    if data is None:
        return
    if isinstance(data, pd.DataFrame):
        st.dataframe(data, hide_index=True, use_container_width=True)
    elif isinstance(data, pd.Series):
        st.dataframe(data.to_frame(), use_container_width=True)
    elif isinstance(data, str):
        st.code(data, language="text")
    else:
        st.write(data)


def render_steps(steps) -> None:
    if not steps:
        st.info("没有执行步骤。")
        return
    for step in steps:
        mark = "成功" if step.ok else "失败"
        title = f"步骤 {step.index + 1} · {step.tool} · {mark} · {step.duration_ms:.0f} ms"
        with st.expander(title, expanded=not step.ok):
            st.markdown(f"**执行说明**：{step.message}")
            if step.params:
                st.code(json.dumps(step.params, ensure_ascii=False), language="json")
            if step.metrics:
                render_metrics(step.metrics)
            render_data(step.data)
            for fig in step.figures:
                st.pyplot(fig)
            if step.log:
                st.caption("运行日志：")
                st.text("\n".join(step.log))


def render_trace(trace) -> None:
    if not trace:
        st.info("本次运行没有决策轨迹。")
        return

    items = []
    for i, item in enumerate(trace, start=1):
        thought = html_lib.escape(str(item.get("thought", "")))
        action = html_lib.escape(str(item.get("action", "")))
        observation = html_lib.escape(str(item.get("observation", "")))

        parts = ['<div class="am-rail-item">', f'<div class="am-rail-node">{i}</div>']
        if thought:
            parts.append(f'<p class="am-rail-thought">{thought}</p>')
        parts.append(f'<div class="am-rail-action">{action}</div>')
        if observation:
            parts.append(f'<p class="am-rail-obs">{observation}</p>')
        parts.append("</div>")
        items.append("".join(parts))

    st.markdown(f'<div class="am-rail">{"".join(items)}</div>', unsafe_allow_html=True)
