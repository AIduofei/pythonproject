"""AutoMiner 入口：white-box automated data mining workbench.

启动：streamlit run app.py
"""
from core import compute_guard  # noqa: F401  必须在其它科学计算库之前导入（单线程约束）

import os

import streamlit as st

st.set_page_config(
    page_title="AutoMiner · 白盒自动化数据挖掘",
    layout="wide",
    initial_sidebar_state="expanded",
)

from datahub import datahub  # noqa: E402
from ui import (  # noqa: E402
    agent_page,
    compare_page,
    data_page,
    home_page,
    manual_page,
    replay_page,
    result_page,
    theme,
)

datahub.ensure_seed()
theme.inject()

PRESETS = {
    "DeepSeek 云端": ("https://api.deepseek.com/v1", "deepseek-chat"),
    "阿里百炼云端": ("https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-plus"),
    "自定义 / 本地网关": None,
}

for _key, _env in (("llm_base", "LLM_BASE_URL"), ("llm_key", "LLM_API_KEY"), ("llm_model", "LLM_MODEL")):
    st.session_state.setdefault(_key, os.getenv(_env, ""))
st.session_state.setdefault("llm_timeout", 30)
st.session_state.setdefault("llm_preset", "自定义 / 本地网关")


def _apply_preset() -> None:
    preset = st.session_state.get("llm_preset")
    if PRESETS.get(preset):
        base, model = PRESETS[preset]
        st.session_state["llm_base"] = base
        st.session_state["llm_model"] = model


with st.sidebar:
    st.title("AutoMiner")
    st.caption("看得懂每一步的自动化数据挖掘工作台")
    st.divider()

    st.markdown("**云端算力（大模型）**")
    st.selectbox("服务预设", list(PRESETS), key="llm_preset", on_change=_apply_preset)
    st.text_input("Base URL（OpenAI 兼容）", key="llm_base", placeholder="https://api.deepseek.com/v1")
    st.text_input("API Key", key="llm_key", type="password", placeholder="sk-...")
    st.text_input("模型名称", key="llm_model", placeholder="deepseek-chat")
    st.number_input("请求超时（秒）", min_value=5, max_value=180, key="llm_timeout")

    if st.button("测试连接", use_container_width=True):
        from agent.llm_client import LLMClient

        probe = LLMClient(
            base_url=st.session_state["llm_base"],
            api_key=st.session_state["llm_key"],
            model=st.session_state["llm_model"],
            timeout=min(15, int(st.session_state["llm_timeout"])),
        )
        ok, err = probe.ping()
        if ok:
            st.success("云端模型连接正常")
        else:
            st.error(f"连接失败：{err}")
    st.caption("未配置或断网时，自动化任务自动降级为规则引擎，全流程仍可演示。")

    st.divider()
    st.markdown("**算力策略**")
    st.markdown(
        "- 本地：单线程 sklearn，仅跑小样本数据集，规避锁频 CPU 瓶颈\n"
        "- 大模型：云端 API 推理，不在本机跑模型\n"
        "- 断网：规则引擎兜底，全流程仍可演示"
    )
    st.divider()
    st.caption(f"当前数据集：{st.session_state.get('dataset_name') or '未选择'}")

home_page.render()

# 只渲染当前页：每个页面都带着自己的数据读取与控件，全部渲染会让首屏慢好几倍
PAGES = {
    "数据集": data_page.render,
    "手动流程": manual_page.render,
    "智能体": agent_page.render,
    "自动化对比": compare_page.render,
    "结果看板": result_page.render,
    "运行回放": replay_page.render,
}

with st.container(key="am_nav"):
    active = st.radio(
        "页面",
        list(PAGES),
        horizontal=True,
        label_visibility="collapsed",
        key="nav_page",
    )

PAGES[active]()
