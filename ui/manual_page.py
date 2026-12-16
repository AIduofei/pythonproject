"""手动流程页（模块 P 界面）：自由选择工具、编排节点、逐步执行、查看白盒日志。"""
from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from agent import rules
from pipeline.engine import run_nodes
from tools import registry
from ui import common, theme


def _param_widgets(spec: dict) -> dict:
    params = {}
    for p in spec["params"]:
        key = f"param_{spec['name']}_{p['name']}"
        label = f"{p['name']} · {p.get('desc', '')}"
        if p.get("choices"):
            choices = p["choices"]
            default = p.get("default")
            index = choices.index(default) if default in choices else 0
            params[p["name"]] = st.selectbox(label, choices, index=index, key=key)
        elif p.get("type") == "int":
            params[p["name"]] = int(st.number_input(
                label, value=int(p.get("default", 1)), step=1, key=key,
            ))
        elif p.get("type") == "float":
            raw = st.text_input(label, value=str(p.get("default", 0.0)), key=key)
            try:
                params[p["name"]] = float(raw)
            except ValueError:
                params[p["name"]] = float(p.get("default", 0.0))
                st.warning(f"{p['name']} 不是合法数字，已回退为默认值")
        else:
            params[p["name"]] = st.text_input(label, value=str(p.get("default", "")), key=key)
    return params


def _load_template(question: str) -> None:
    ds = common.current_dataset()
    if ds is None:
        st.warning("请先选择数据集")
        return
    plan = rules.build_plan(question, ds)
    st.session_state["manual_nodes"] = plan["nodes"]


def render() -> None:
    ds = common.current_dataset()
    if ds is None:
        st.warning("请先在【数据集】页选择（或载入）一个数据集。")
        return

    theme.section(
        "手动编排流程",
        f"当前数据集：{ds.meta.get('display', ds.meta.get('name'))} · "
        f"{ds.meta.get('n_rows')} 行 × {ds.meta.get('n_cols')} 列 · "
        f"目标列：{ds.meta.get('target_col') or '未设置'}。"
        "按 预处理 → 分类/聚类 → 评估 → 可视化 的顺序添加节点，逐步执行。",
    )

    st.markdown("**快速模板**")
    t1, t2, t3, t4 = st.columns(4)
    if t1.button("分类模板", use_container_width=True):
        _load_template("对当前数据集进行分类，输出准确率、精确率和召回率")
        st.rerun()
    if t2.button("聚类模板", use_container_width=True):
        _load_template("对当前数据集做聚类")
        st.rerun()
    if t3.button("可视化模板", use_container_width=True):
        _load_template("对当前数据集做可视化")
        st.rerun()
    if t4.button("清空流程", use_container_width=True):
        st.session_state["manual_nodes"] = []
        st.rerun()

    st.divider()
    left, right = st.columns([1, 2])

    with left:
        st.markdown("**工具选择**")
        category = st.selectbox("工具类别", registry.CATEGORIES)
        specs = registry.list_tools(category)
        tool_name = st.selectbox(
            "工具", [s["name"] for s in specs],
            format_func=lambda n: f"{n} · {registry.get(n)['description'][:22]}",
        )
        spec = registry.get(tool_name)
        st.caption(spec["description"])
        with st.form("add_tool_form"):
            params = _param_widgets(spec)
            if st.form_submit_button("添加到流程", use_container_width=True):
                st.session_state.setdefault("manual_nodes", []).append(
                    {"tool": tool_name, "params": params}
                )
                st.success(f"已添加：{tool_name}")
                st.rerun()

    with right:
        st.markdown("**当前流程**")
        nodes = st.session_state.setdefault("manual_nodes", [])
        if not nodes:
            st.info("流程为空，请从左侧添加工具节点（推荐顺序：预处理 → 分类/聚类 → 评估 → 可视化）。")
        else:
            table = pd.DataFrame([{
                "步骤": i + 1,
                "工具": n["tool"],
                "参数": json.dumps(n["params"], ensure_ascii=False),
            } for i, n in enumerate(nodes)])
            st.dataframe(table, hide_index=True, use_container_width=True)

            c1, c2, c3 = st.columns([1, 1, 1])
            remove_index = c1.number_input(
                "删除第几个节点", min_value=1, max_value=len(nodes), value=len(nodes), step=1,
            )
            if c2.button("删除节点", use_container_width=True):
                nodes.pop(int(remove_index) - 1)
                st.session_state["manual_nodes"] = nodes
                st.rerun()
            if c3.button("运行流程", type="primary", use_container_width=True):
                with st.spinner("正在执行流程..."):
                    outcome = run_nodes(
                        ds, nodes, source="manual", question="手动编排流程",
                    )
                st.session_state["last_manual"] = outcome
                st.success(f"运行完成：{outcome.run_id}（可在【运行回放】查看全过程）")

        if nodes:
            with st.expander("查看流程 JSON（可直接交给智能体复用）"):
                st.code(json.dumps(nodes, ensure_ascii=False, indent=2), language="json")

    if "last_manual" in st.session_state:
        st.divider()
        theme.section("执行结果（白盒逐步）", "每一步的工具、参数、指标与图表都完整保留，可展开核对。")
        outcome = st.session_state["last_manual"]
        st.caption(f"run_id：{outcome.run_id} · 成功：{outcome.record.get('success')} · "
                   f"总耗时：{outcome.record.get('total_ms')} ms")
        common.render_metrics(outcome.record.get("metrics", {}))
        common.render_steps(outcome.steps)
