"""自动化对比页：同一批问题分别走 A/B/C 三条路线，量化对比耗时、步数与效果。

可见区域：页头 → 10 条验证问题折叠表 → 开始按钮 → 明细结果表 → 按路线汇总表 →
平均耗时 / 平均步骤数两张柱图；未跑过时只有引导文案。
问题固定为同一批 10 条，是为了三条路线跑的是同一组输入，耗时与步数才有可比性；
换题、增减题都会让历史结论失效，所以这里不提供自定义题目。
依赖 agent.runner（逐题执行）、agent.llm_client（可用性与 ping 探测）、
core.paths / core.plotting（落盘对比图与绘图后端）、ui.common / ui.theme（配置与版式）。
"""
from __future__ import annotations

from datetime import datetime

import pandas as pd
import streamlit as st

from agent.llm_client import LLMClient
from agent.runner import run_agent
from core.paths import RUN_DIR
from core.plotting import plt
from ui import common, theme

QUESTIONS = [
    "对鸢尾花数据集，用朴素贝叶斯进行分类，并给出分类结果的精确率和召回率。",
    "用 KNN 对鸢尾花数据集做分类，输出准确率。",
    "对葡萄酒数据集用决策树分类，输出 F1。",
    "对乳腺癌数据集用逻辑回归分类，给出精确率和召回率。",
    "把手写数字数据集用 KMeans 聚成 10 类，并可视化聚类结果。",
    "对鸢尾花数据集做 KMeans 聚类，聚成 3 类并评估轮廓系数。",
    "画出乳腺癌数据集的相关系数热力图。",
    "对鸢尾花数据集做标准化后画出散点图。",
    "对葡萄酒数据集先 PCA 降维到 2 维，再画散点图。",
    "对鸢尾花数据集用决策树分类并画出混淆矩阵。",
]
# 十条覆盖分类 / 聚类 / 相关性 / 降维四类意图，且固定不变：只有输入一致，路线的耗时与步数才可横向比较


def _run_all(client: LLMClient) -> list:
    """逐题逐路线跑完整批任务，返回明细行列表。

    单题单路线失败不中断整批：异常也落一行（成功=False 并记备注），
    这样成功率统计的是真实分母，而不是“只统计跑成功的那些”。
    """
    ds = common.current_dataset()
    dataset_name = ds.meta.get("name") if ds else None
    rows = []
    progress = st.progress(0.0, text="准备开始...")
    # 总数按 10 题 × 3 路线算，进度条才与实际调用次数对得上
    total = len(QUESTIONS) * 3
    done = 0

    for i, question in enumerate(QUESTIONS, start=1):
        for route in ("A", "B", "C"):
            progress.progress(done / total, text=f"正在执行：问题 {i} · 路线 {route}")
            try:
                result = run_agent(question, route, dataset_name, client=client)
                record = result["record"]
                metrics = record.get("metrics", {})
                rows.append({
                    "问题编号": i,
                    "问题": question[:26] + "…",
                    "路线": route,
                    "步骤数": len(result["steps"]),
                    "耗时ms": record.get("total_ms"),
                    "成功": bool(record.get("success")),
                    "准确率": metrics.get("accuracy"),
                    "精确率": metrics.get("precision"),
                    "召回率": metrics.get("recall"),
                    "轮廓系数": metrics.get("silhouette"),
                    "降级": "是" if result.get("degraded") else "否",
                })
            except Exception as e:  # noqa: BLE001
                # 失败也留一行，否则汇总里的成功率会被“成功样本”撑高，对比失真
                rows.append({
                    "问题编号": i, "问题": question[:26] + "…", "路线": route,
                    "步骤数": 0, "耗时ms": None, "成功": False,
                    "准确率": None, "精确率": None, "召回率": None,
                    "轮廓系数": None, "降级": "-", "备注": str(e)[:60],
                })
            done += 1
    progress.progress(1.0, text="对比实验完成")
    return rows


def render() -> None:
    """渲染对比页。

    分区顺序：页头 → 验证问题折叠表 → 开始按钮（先探测云端）→ 明细结果表 →
    按路线汇总表 → 平均耗时与平均步骤数柱图 → 落盘提示。
    数据来源：每题每路线调 agent.runner.run_agent，指标取各自 record.metrics；
    未跑过时只给引导文案；云端不可用或 ping 失败时先提示再降级，不中断实验。
    写入 session_state：compare_rows（明细行）、compare_time（实验时间）。
    """
    theme.section(
        "三种自动化路线对比实验",
        "同一批问题分别用三条路线执行：A 规则引擎（零大模型调用）、B ReAct 单智能体、C 规划-执行双智能体。"
        "开启云端大模型后，对比数据才反映真实差异；未配置时 B/C 会标注“降级”。",
    )

    with st.expander("查看 10 条验证问题", expanded=False):
        st.dataframe(
            pd.DataFrame({"#": list(range(1, len(QUESTIONS) + 1)), "问题": QUESTIONS}),
            hide_index=True, use_container_width=True,
        )

    if st.button("开始对比实验（10 问题 × 3 路线）", type="primary", use_container_width=True):
        client = LLMClient(**common.llm_config())
        usable = client.available()
        if usable:
            # available() 只说明配置齐全，还要真连一次：否则 B/C 会在 30 次任务里逐个超时失败，
            # 既浪费时间，也会把“网络不通”误读成“智能体效果差”
            ok, err = client.ping()
            if not ok:
                usable = False
                st.warning(f"云端模型不可用（{err}），B/C 路线将自动降级。")
        if not usable:
            st.info("当前未接通云端大模型，B/C 将降级为规则引擎，结果用于验证流程可用性。")
            # 换成空配置客户端，让 run_agent 直接走降级分支，而不是每道题都重试云端
            client = LLMClient(base_url="", api_key="", model="")

        with st.spinner("正在批量执行 30 次挖掘任务..."):
            rows = _run_all(client)
        # 整批要跑几十秒到几分钟，存进 session：展开折叠区等重跑不会重新调用 30 次
        st.session_state["compare_rows"] = rows
        st.session_state["compare_time"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    rows = st.session_state.get("compare_rows")
    if not rows:
        st.info("点击上方按钮开始对比实验，结果会以明细表和汇总图展示。")
        return

    df = pd.DataFrame(rows)
    st.markdown(f"**明细结果**（实验时间：{st.session_state.get('compare_time', '-')}）")
    st.dataframe(df, hide_index=True, use_container_width=True)

    agg = df.groupby("路线", as_index=False).agg(
        # 成功本身是布尔，求均值即成功率；耗时与步数用均值，避免单次抖动主导结论
        平均步骤数=("步骤数", "mean"),
        平均耗时ms=("耗时ms", "mean"),
        成功率=("成功", "mean"),
    )
    for col in ("平均步骤数", "平均耗时ms", "成功率"):
        agg[col] = agg[col].round(3)
    st.markdown("**汇总对比**")
    st.dataframe(agg, hide_index=True, use_container_width=True)

    fig, axes = plt.subplots(1, 2, figsize=(10, 3.6))
    axes[0].bar(agg["路线"], agg["平均耗时ms"], color="#C79A5C")
    axes[0].set_title("各路线平均耗时 (ms)")
    axes[0].set_xlabel("路线")
    axes[1].bar(agg["路线"], agg["平均步骤数"], color="#A79A84")
    axes[1].set_title("各路线平均步骤数")
    axes[1].set_xlabel("路线")
    fig.tight_layout()
    st.pyplot(fig)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = RUN_DIR / f"comparison_{stamp}.png"
    try:
        # 图另存一份到 runs/，方便脱离本页传播；保存失败不影响已经渲染出来的结果
        fig.savefig(out_path, dpi=130, bbox_inches="tight")
        st.caption(f"对比图已保存：{out_path.relative_to(RUN_DIR.parent)}")
    except Exception:  # noqa: BLE001
        pass
