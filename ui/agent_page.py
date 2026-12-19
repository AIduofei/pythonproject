"""智能体页（模块 A 界面）：自然语言输入、三条自动化路线、决策轨迹与结果解读。

可见区域：需求输入与示例 → 云端状态 → 路线单选 → 执行按钮 → 执行摘要（路线 / 步数 /
耗时 / 是否降级）→ 决策轨迹 → 执行步骤 → 结果解读。
未配云端时 B/C 会自动降级为规则引擎，页面必须显式标注「已降级」，否则读者会把规则引擎的
结果当成智能体效果；摘要与轨迹全部取自本次 run_agent 的返回值，不在页面里二次解释。
依赖 agent.runner（统一入口与降级）、agent.llm_client（探测云端可用性）、
ui.common（大模型配置、轨迹与步骤渲染）、ui.errors / ui.theme（错误分类与版式）。
"""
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
# 示例刻意覆盖分类、聚类、相关性、降维四类意图，首次上手不用自己想说法

ROUTE_OPTIONS = {
    "A · 规则引擎（零大模型）": "A",
    "B · ReAct 单智能体": "B",
    "C · 规划-执行双智能体": "C",
    "自动选择（有云端走 C，否则 A）": "auto",
}
# 展示文案 → 内部路线代号；auto 由 runner 按云端是否可用决定走 C 还是 A


def _set_question(text: str) -> None:
    """示例按钮的回调：改写需求框对应的 session 键。

    放在 on_click 里改，而不是按钮返回值里改，避免与带同名 key 的 text_area 同轮写入冲突。
    """
    st.session_state["agent_question"] = text


def render() -> None:
    """渲染智能体页。

    分区顺序：页头 → 需求输入与示例 → 云端状态与路线选择 → 执行按钮 → 降级提示
    → 执行摘要 → 决策轨迹 → 执行步骤 → 结果解读。
    数据来源：需求与路线取自控件，结果来自 agent.runner.run_agent；空需求或异常都走
    ui.errors 提示后返回（异常时保留上一次结果），从未执行过则只给引导文案。
    写入 session_state：agent_question（输入框自身维护、示例回调改写）、
    agent_result（最近一次执行结果，成功后写入）。
    """
    theme.section(
        "自然语言自动化",
        "用一句话描述需求，智能体自动完成：意图解析 → 数据集选择 → 工具编排 → 执行 → 结果解读。",
    )

    # 仅在首次访问时铺默认问题；不能覆盖用户已经编辑过的输入
    st.session_state.setdefault("agent_question", EXAMPLES[0])
    st.text_area("数据挖掘需求", key="agent_question", height=100)

    st.markdown("**示例问题**")
    cols = st.columns(len(EXAMPLES))
    for i, example in enumerate(EXAMPLES):
        cols[i].button(
            f"示例 {i + 1}", key=f"example_{i}", use_container_width=True,
            on_click=_set_question, args=(example,),
        )

    # 每次渲染按侧边栏当前配置重建客户端：改了 Base URL / Key 能立刻生效
    client = LLMClient(**common.llm_config())
    # 状态必须说实话：云端不通却显示“已配置”，后面的“已降级”就没人会当回事
    status = "已配置云端大模型" if client.available() else "未配置云端大模型（将自动降级为规则引擎）"
    st.caption(f"云端算力状态：{status}")

    route_label = st.radio("自动化路线", list(ROUTE_OPTIONS), horizontal=True)
    route = ROUTE_OPTIONS[route_label]

    if st.button("执行自动化任务", type="primary", use_container_width=True):
        question = st.session_state.get("agent_question", "").strip()
        # 未选数据集时把 None 交给 runner，由它按问题关键词自动识别，避免这里重复实现匹配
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
                # 失败也给可操作的去处：换规则引擎重试，或先回去把目标列设置好
                errors.show(
                    errors.classify(e),
                    f"这次任务没能跑完：{e}",
                    detail=repr(e),
                    actions=("换成路线 A（规则引擎）重试", "先在数据集页确认目标列"),
                )
                return
        # 结果写进 session_state：任何控件交互都会重跑脚本，不存住就等于丢掉结果或重跑一次智能体
        st.session_state["agent_result"] = result

    result = st.session_state.get("agent_result")
    if not result:
        st.info("选择路线并点击「执行自动化任务」，结果会连同决策轨迹一起展示在这里。")
        return

    st.divider()
    # 降级、重试等说明由 runner 收集，这里原样展示，不替它改写措辞
    for notice in result.get("notices", []):
        st.warning(notice)

    theme.section("执行摘要", "本次任务实际使用的路线、步骤规模与耗时。")
    c1, c2, c3, c4 = st.columns(4)
    # 展示“实际路线”而不是单选值：降级后两者不同，读者需要知道真正跑的是哪条
    c1.metric("实际路线", result["route"])
    c2.metric("步骤数", len(result["steps"]))
    c3.metric("总耗时 (ms)", result["record"].get("total_ms", 0))
    c4.metric("是否降级", "是" if result.get("degraded") else "否")

    theme.section("决策轨迹（白盒）", "智能体的每次思考、动作与观察都在这里留痕。")
    common.render_trace(result["trace"])

    theme.section("执行步骤", "每一步的输入参数、指标、图表与日志。")
    common.render_steps(result["steps"])

    theme.section("结果解读")
    # 解读文本由执行链路生成（云端解释或规则模板），页面只负责展示
    st.info(result["summary"])

    st.caption(f"run_id：{result['record'].get('run_id')} · 数据集：{result.get('dataset')} · "
               f"可在【运行回放】页重演本次全过程")
