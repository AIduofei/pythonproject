"""智能体页（模块 A 界面）：自然语言输入、三条自动化路线、决策轨迹与结果解读。"""
from __future__ import annotations

import streamlit as st

from agent.llm_client import LLMClient
from agent.runner import run_agent
from ui import common, errors, theme

EXAMPLES = [
    "对鸢尾花数据集，用朴素贝叶斯进行分类，并给出分类结果的精确率和召回率。",
    "把手写数字数据集用 KMeans 聚成 10 类，并可视化聚类结果。",
    "画出乳腺癌数据集的相关系数热力图。",
    "对葡萄酒数据集先做 PCA 降维到 2 维，再画散点图。",
]

ROUTE_OPTIONS = {
    "A · 规则引擎（零大模型）": "A",
    "B · ReAct 单智能体": "B",
    "C · 规划-执行双智能体": "C",
    "自动选择（有云端走 C，否则 A）": "auto",
}


def _set_question(text: str) -> None:
    st.session_state["agent_question"] = text


def render() -> None:
    theme.section(
        "自然语言自动化",
        "用一句话描述需求，智能体自动完成：意图解析 → 数据集选择 → 工具编排 → 执行 → 结果解读。",
    )

    st.session_state.setdefault("agent_question", EXAMPLES[0])
    st.text_area("数据挖掘需求", key="agent_question", height=100)

    st.markdown("**示例问题**")
    cols = st.columns(len(EXAMPLES))
    for i, example in enumerate(EXAMPLES):
        cols[i].button(
            f"示例 {i + 1}", key=f"example_{i}", use_container_width=True,
            on_click=_set_question, args=(example,),
        )

    client = LLMClient(**common.llm_config())
    status = "已配置云端大模型" if client.available() else "未配置云端大模型（将自动降级为规则引擎）"
    st.caption(f"云端算力状态：{status}")

    route_label = st.radio("自动化路线", list(ROUTE_OPTIONS), horizontal=True)
    route = ROUTE_OPTIONS[route_label]

    if st.button("执行自动化任务", type="primary", use_container_width=True):
        question = st.session_state.get("agent_question", "").strip()
        ds = common.current_dataset()
        if not question:
            errors.show(
                "input",
                "还没有输入数据挖掘需求，智能体不知道该做什么。",
                actions=("点上方示例问题",),
            )
            return
        with st.spinner("智能体执行中..."):
            try:
                result = run_agent(
                    question, route,
                    dataset_name=ds.meta.get("name") if ds else None,
                    llm_config=common.llm_config(),
                )
            except Exception as e:  # noqa: BLE001
                errors.show(
                    errors.classify(e),
                    f"这次任务没能跑完：{e}",
                    detail=repr(e),
                    actions=("换成路线 A（规则引擎）重试", "先在数据集页确认目标列"),
                )
                return
        st.session_state["agent_result"] = result

    result = st.session_state.get("agent_result")
    if not result:
        st.info("选择路线并点击「执行自动化任务」，结果会连同决策轨迹一起展示在这里。")
        return

    st.divider()
    for notice in result.get("notices", []):
        st.warning(notice)

    theme.section("执行摘要", "本次任务实际使用的路线、步骤规模与耗时。")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("实际路线", result["route"])
    c2.metric("步骤数", len(result["steps"]))
    c3.metric("总耗时 (ms)", result["record"].get("total_ms", 0))
    c4.metric("是否降级", "是" if result.get("degraded") else "否")

    theme.section("决策轨迹（白盒）", "智能体的每次思考、动作与观察都在这里留痕。")
    common.render_trace(result["trace"])

    theme.section("执行步骤", "每一步的输入参数、指标、图表与日志。")
    common.render_steps(result["steps"])

    theme.section("结果解读")
    st.info(result["summary"])

    st.caption(f"run_id：{result['record'].get('run_id')} · 数据集：{result.get('dataset')} · "
               f"可在【运行回放】页重演本次全过程")
