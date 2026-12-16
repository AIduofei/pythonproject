"""自动化对比页：同一批问题分别走 A/B/C 三条路线，量化对比耗时、步数与效果。"""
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


def _run_all(client: LLMClient) -> list:
    ds = common.current_dataset()
    dataset_name = ds.meta.get("name") if ds else None
    rows = []
    progress = st.progress(0.0, text="准备开始...")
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
            ok, err = client.ping()
            if not ok:
                usable = False
                st.warning(f"云端模型不可用（{err}），B/C 路线将自动降级。")
        if not usable:
            st.info("当前未接通云端大模型，B/C 将降级为规则引擎，结果用于验证流程可用性。")
            client = LLMClient(base_url="", api_key="", model="")

        with st.spinner("正在批量执行 30 次挖掘任务..."):
            rows = _run_all(client)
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
        fig.savefig(out_path, dpi=130, bbox_inches="tight")
        st.caption(f"对比图已保存：{out_path.relative_to(RUN_DIR.parent)}")
    except Exception:  # noqa: BLE001
        pass
