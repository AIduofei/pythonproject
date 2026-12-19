"""手动流程页（模块 P 界面）：自由选择工具、编排节点、逐步执行、查看白盒日志。

可见区域：快速模板 → 左栏工具选择与动态参数表单 → 右栏当前流程表与删除 / 运行 →
下方执行结果（指标 + 逐步明细）；它是「人做一遍」的对照组。
控件必须由 registry 里的参数说明动态生成而非常写死：新增工具或改参数时页面不用跟着改，
人手编排与智能体编排才能共用同一份工具清单和参数口径，两边结果才可对比。
依赖 tools.registry（工具清单与参数说明）、pipeline.engine.run_nodes（执行并落盘档案）、
agent.rules（模板生成节点）、ui.common / ui.theme（当前数据集、指标与步骤渲染）。
"""
from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from agent import rules
from pipeline.engine import run_nodes
from tools import registry
from ui import common, theme


def _param_widgets(spec: dict) -> dict:
    """按工具的 params 说明生成控件，返回 {参数名: 值}。

    有 choices 的走下拉，int / float 分别用数字与文本框，其余按文本处理；
    控件 key 带上工具名，切换工具时同名列不会互相串值。
    """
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
            # 浮点用文本 + try 解析：number_input 的步进对比例这类小数不友好
            raw = st.text_input(label, value=str(p.get("default", 0.0)), key=key)
            try:
                params[p["name"]] = float(raw)
            except ValueError:
                # 解析失败回退默认值并提示，不让一个手滑的数字卡住整条流程
                params[p["name"]] = float(p.get("default", 0.0))
                st.warning(f"{p['name']} 不是合法数字，已回退为默认值")
        else:
            params[p["name"]] = st.text_input(label, value=str(p.get("default", "")), key=key)
    return params


def _load_template(question: str) -> None:
    # 模板复用智能体的规则引擎生成节点，人做与智能体做从同一份计划出发，才好对照
    ds = common.current_dataset()
    if ds is None:
        st.warning("请先选择数据集")
        return
    plan = rules.build_plan(question, ds)
    st.session_state["manual_nodes"] = plan["nodes"]


def render() -> None:
    """渲染手动流程页。

    分区顺序：页头 → 四个快速模板 → 左栏工具 / 参数表单 → 右栏流程表与删除、运行 →
    执行结果（指标 + 逐步明细）与流程 JSON。
    数据来源是 tools.registry（可选工具与参数）、session_state 里的节点列表，
    执行时用当前数据集与节点调 run_nodes 生成新档案；未选数据集时提示后直接返回，
    空流程给引导文案，参数不合法由各控件就地回退。
    写入 session_state：manual_nodes（节点列表，模板 / 清空 / 增删节点时写入），
    last_manual（最近一次执行结果，运行成功后写入）。
    """
    # 没有数据集连 X/y 都构不出来，先统一提示，比让每个工具各自报错清楚
    ds = common.current_dataset()
    if ds is None:
        st.warning("请先在【数据集】页选择（或载入）一个数据集。")
        return

    theme.section(
        "手动编排流程",
        # 页头直接摊开目标列：分类与评估都靠它取 y，未设置时下游会报错，先让人看见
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
                # 用 setdefault 兼容首访用户：会话里还没有 manual_nodes 时先建空列表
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
                    # 与智能体共用 run_nodes：同样计时、emit 事件、落盘 record.json，
                    # 这样手动跑的每一步也能在【运行回放】里重演
                    outcome = run_nodes(
                        ds, nodes, source="manual", question="手动编排流程",
                    )
                # 结果留在 session，切到别的页再回来仍能看到上一次的白盒明细
                st.session_state["last_manual"] = outcome
                st.success(f"运行完成：{outcome.run_id}（可在【运行回放】查看全过程）")

        if nodes:
            # 节点 JSON 与执行链路用的是同一结构，可直接交给智能体原样复用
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
