"""AutoMiner 入口：white-box automated data mining workbench。

职责：设置 Streamlit 页面参数、注入主题、初始化会话状态与侧边栏云端配置，再按导航渲染当前页面。

设计：compute_guard 必须排在一切科学计算库之前导入，因为它在 import 时就锁定 BLAS/OpenMP 单线程，
本机 CPU 已锁频，晚一步导入就压不住线程争抢；导航只渲染当前页而不用 st.tabs，是因为每个页面
都带自己的数据读取与控件，全量渲染会让首屏慢好几倍，PAGES 字典让「导航名 → 渲染函数」一目了然。

契约：上游依赖 core.compute_guard、datahub.ensure_seed、ui.theme 与 ui 下六个页面模块、
agent.llm_client（测试连接）；页面间通过 st.session_state 共享 llm_base / llm_key / llm_model /
llm_timeout / dataset_name 等键。

启动：streamlit run app.py
"""
# 算力守卫前置于所有科学计算库：它靠环境变量在库初始化时生效，导入顺序一错就失效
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

# 预设只提供 Base URL 与模型名两项，API Key 需用户自填；「自定义 / 本地网关」用 None 表示不改写现有配置
PRESETS = {
    "DeepSeek 云端": ("https://api.deepseek.com/v1", "deepseek-chat"),
    "阿里百炼云端": ("https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-plus"),
    "自定义 / 本地网关": None,
}

# 侧边栏控件以 key 直接绑定 session_state，因此先按环境变量填默认值、再渲染控件；
# setdefault 只在首次运行时写入，之后用户手填的值不会在重跑时被覆盖
for _key, _env in (("llm_base", "LLM_BASE_URL"), ("llm_key", "LLM_API_KEY"), ("llm_model", "LLM_MODEL")):
    st.session_state.setdefault(_key, os.getenv(_env, ""))
st.session_state.setdefault("llm_timeout", 30)
st.session_state.setdefault("llm_preset", "自定义 / 本地网关")


def _apply_preset() -> None:
    # 预设仅在选中内置云端时覆盖 Base URL 与模型名；选「自定义」不动用户已填的内容，
    # API Key 任何情况下都不被预设改写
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
        # 延迟导入：requests 与日志写入只在真正点按钮时才需要，放在这里可减轻首屏导入负担
        from agent.llm_client import LLMClient

        probe = LLMClient(
            base_url=st.session_state["llm_base"],
            api_key=st.session_state["llm_key"],
            model=st.session_state["llm_model"],
            # 连通性测试限时 15 秒：用户点按钮要立即得到反馈，不必等满配置里的长超时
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

# 首页横幅常驻在导航之上，切页时也保留项目简介与算力说明
home_page.render()

# 只渲染当前页：每个页面都带着自己的数据读取与控件，全部渲染会让首屏慢好几倍
# 用 PAGES 字典 + 函数引用而非 st.tabs：tabs 会同时渲染全部页面，字典则只调用被选中的那一个，
# 且新增页面只需加一行映射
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

# 按导航结果取渲染函数并调用，未选中任何页时不会有多余执行
PAGES[active]()
