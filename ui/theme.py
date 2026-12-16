"""界面设计系统：烛照（Chiaroscuro）。

单光源：暖光只落在当前焦点、主操作与关键结论上，其余沉入暗场。
所有页面通过 inject() 注入样式，通过 section() 统一版式。
"""
from __future__ import annotations

import html

import streamlit as st

PAPER = "#14110D"
PAPER_2 = "#1E1A14"
INK = "#EFE7D7"
GREEN = "#C79A5C"  # 兼容旧引用：强调色改为烛光

CSS = """
<style>
:root {
  --paper: #14110D;
  --paper-2: #1E1A14;
  --panel-2: #241F18;
  --ink: #EFE7D7;
  --ink-soft: #C9C0AC;
  --muted: #A79A84;
  --faint: #6E6555;
  --line: #3A3226;
  --line-strong: #4A4132;
  --line-soft: #2A241C;
  --candle: #C79A5C;
  --candle-hi: #E3C08A;
  --olive: #8B9A72;
  --rust: #B0563D;
  --serif: "Source Han Serif SC", "Noto Serif SC", "Songti SC", SimSun, serif;
  --sans: "Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "Segoe UI", sans-serif;
  --mono: "Cascadia Mono", "JetBrains Mono", Consolas, monospace;
}

html, body, .stApp, [data-testid="stAppViewContainer"] {
  background: var(--paper);
  color: var(--ink);
  font-family: var(--sans);
  -webkit-font-smoothing: antialiased;
}

[data-testid="stMainBlockContainer"] {
  max-width: 1240px;
  padding-top: 2.6rem;
  padding-bottom: 4rem;
}

[data-testid="stHeader"] { background: transparent; }
[data-testid="stAppDeployButton"] { display: none; }
[data-testid="stToolbar"] { color: var(--faint); }

/* ---------- 侧边栏：暗部 ---------- */
[data-testid="stSidebar"] {
  background: #100E0A;
  border-right: 1px solid var(--line-soft);
}
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] { gap: 0.55rem; }
[data-testid="stSidebar"] h1 {
  font-family: var(--serif);
  font-size: 24px;
  font-weight: 400;
  letter-spacing: 0.06em;
  color: var(--ink);
}
[data-testid="stSidebar"] .stCaption,
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] p {
  color: var(--faint);
  font-size: 11.5px;
  letter-spacing: 0.02em;
}
[data-testid="stSidebar"] hr { border-color: var(--line-soft); }
[data-testid="stSidebar"] p, [data-testid="stSidebar"] li, [data-testid="stSidebar"] label {
  color: var(--muted);
  font-size: 12.5px;
}

/* ---------- 标题与段落 ---------- */
h1, h2, h3 {
  font-family: var(--serif);
  color: var(--ink);
  letter-spacing: 0.015em;
  font-weight: 400;
}
p, li, label, .stMarkdown { color: var(--ink-soft); }
[data-testid="stCaptionContainer"] p { color: var(--faint); font-size: 11.5px; }
strong, b { color: var(--ink); }
hr { border-color: var(--line-soft); }
code { color: var(--candle-hi); background: transparent; }

/* ---------- 首屏（保留 API，样式同意） ---------- */
.am-hero {
  background: linear-gradient(178deg, var(--panel-2), var(--paper-2) 60%);
  border: 1px solid var(--line);
  border-radius: 7px;
  padding: 26px 30px 20px;
  margin: 0 0 20px;
}
.am-hero h1 {
  margin: 0;
  font-family: var(--serif);
  font-size: 32px;
  line-height: 1.15;
  color: var(--ink);
}
.am-hero .am-hero-sub { margin: 8px 0 0; font-size: 13.5px; color: var(--muted); }
.am-hero .am-strip {
  display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px;
  margin-top: 18px; padding-top: 14px; border-top: 1px solid var(--line-soft);
}
.am-hero .am-strip span { font-size: 12px; letter-spacing: 0.02em; color: var(--ink-soft); }
.am-hero .am-strip i { font-style: normal; color: var(--faint); }

/* ---------- 区块标题 ---------- */
.am-section { margin: 4px 0 14px; }
.am-section h2 { margin: 0 0 5px; font-size: 21px; line-height: 1.3; color: var(--ink); }
.am-section p { margin: 0; max-width: 72ch; font-size: 12.5px; line-height: 1.75; color: var(--faint); }

/* ---------- 页面导航（用单选项做成标签条：只渲染当前页） ---------- */
.st-key-am_nav { margin: 4px 0 16px; }
.st-key-am_nav [data-testid="stRadio"] > label { display: none; }
.st-key-am_nav div[role="radiogroup"] {
  flex-direction: row;
  flex-wrap: wrap;
  gap: 22px;
  border-bottom: 1px solid var(--line-soft);
}
.st-key-am_nav div[role="radiogroup"] label {
  width: auto;
  margin: 0;
  padding: 6px 0 9px;
  background: transparent;
  border-bottom: 1px solid transparent;
}
.st-key-am_nav div[role="radiogroup"] label > div:first-child { display: none; }
.st-key-am_nav div[role="radiogroup"] label p {
  font-size: 13px;
  font-weight: 500;
  letter-spacing: 0.02em;
  color: var(--faint);
}
.st-key-am_nav div[role="radiogroup"] label:hover p { color: var(--ink-soft); }
.st-key-am_nav div[role="radiogroup"] label:has(input:checked) {
  border-bottom-color: var(--candle);
}
.st-key-am_nav div[role="radiogroup"] label:has(input:checked) p { color: var(--ink); }

/* ---------- 按钮 ---------- */
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {
  border-radius: 5px;
  border: 1px solid var(--line);
  background: var(--paper-2);
  color: var(--ink-soft);
  font-weight: 500;
  font-size: 13px;
  letter-spacing: 0.02em;
  padding: 0.4rem 0.9rem;
  transition: background-color 150ms cubic-bezier(.22,.61,.36,1),
              border-color 150ms cubic-bezier(.22,.61,.36,1),
              color 150ms cubic-bezier(.22,.61,.36,1);
}
.stButton > button:hover, .stDownloadButton > button:hover, .stFormSubmitButton > button:hover {
  border-color: var(--candle);
  color: var(--candle-hi);
  background: #241F18;
}
.stButton > button:active { transform: translateY(1px); }
.stButton > button[kind="primary"], [data-testid="stBaseButton-primary"], [data-testid="stBaseButton-formSubmit"] {
  background: var(--candle);
  border-color: var(--candle);
  color: #1A1408;
}
.stButton > button[kind="primary"] p, .stButton > button[kind="primary"] span,
.stButton > button[kind="primary"] div,
[data-testid="stBaseButton-primary"] p, [data-testid="stBaseButton-primary"] span,
[data-testid="stBaseButton-primary"] div,
[data-testid="stBaseButton-formSubmit"] p, [data-testid="stBaseButton-formSubmit"] span,
[data-testid="stBaseButton-formSubmit"] div {
  color: #1A1408 !important;
}
.stButton > button[kind="primary"]:hover, [data-testid="stBaseButton-primary"]:hover,
[data-testid="stBaseButton-formSubmit"]:hover {
  background: var(--candle-hi);
  border-color: var(--candle-hi);
}

/* ---------- 输入控件 ---------- */
[data-baseweb="input"], [data-baseweb="select"] > div,
.stTextArea textarea, [data-testid="stNumberInput"] input, [data-baseweb="textarea"] {
  background: #241F18 !important;
  border-color: var(--line) !important;
  border-radius: 5px !important;
  color: var(--ink) !important;
}
[data-baseweb="input"] input, [data-baseweb="select"] span,
[data-testid="stNumberInput"] input, .stTextArea textarea {
  color: var(--ink) !important;
  font-size: 12.5px !important;
}
[data-baseweb="input"] input::placeholder, .stTextArea textarea::placeholder {
  color: var(--faint) !important;
}
[data-baseweb="input"]:focus-within, [data-baseweb="select"]:focus-within,
.stTextArea textarea:focus, [data-testid="stNumberInput"] input:focus {
  border-color: var(--candle) !important;
  box-shadow: 0 0 0 1px rgba(199, 154, 92, 0.25) !important;
}
[data-baseweb="popover"], [data-baseweb="menu"], ul[role="listbox"] {
  background: #1E1A14 !important;
  border: 1px solid var(--line) !important;
}
ul[role="listbox"] li { color: var(--ink-soft) !important; }
ul[role="listbox"] li:hover { background: #2A241C !important; color: var(--ink) !important; }
[data-testid="stFileUploader"] section {
  background: var(--paper-2);
  border: 1px dashed var(--line);
  border-radius: 6px;
}
[data-testid="stFileUploader"] section:hover { border-color: var(--candle); }
[data-testid="stFileUploader"] span, [data-testid="stFileUploader"] small { color: var(--faint) !important; }
[data-testid="stSlider"] [role="slider"] { background-color: var(--candle) !important; }
[data-testid="stSlider"] [data-baseweb="slider"] div[style*="background"] { background: var(--line) !important; }
[data-testid="stCheckbox"] label span, [data-testid="stRadio"] label span { color: var(--ink-soft) !important; }

/* ---------- 进度 / 指标 ---------- */
[data-testid="stMetric"] {
  background: var(--paper-2);
  border: 1px solid var(--line-soft);
  border-radius: 6px;
  padding: 13px 15px;
}
[data-testid="stMetricLabel"] p {
  font-size: 10.5px;
  letter-spacing: 0.14em;
  color: var(--faint);
}
[data-testid="stMetricValue"] {
  font-family: var(--mono);
  font-variant-numeric: tabular-nums;
  font-size: 24px;
  color: var(--ink);
}
[data-testid="stMetricDelta"] { font-family: var(--mono); font-size: 11px; }
[data-testid="stProgress"] > div > div > div { background: var(--candle) !important; }
[data-testid="stProgress"] > div > div { background: var(--line-soft) !important; }

/* ---------- 展开面板 ---------- */
[data-testid="stExpander"] {
  border: 1px solid var(--line-soft);
  border-radius: 6px;
  background: var(--paper-2);
  overflow: hidden;
}
[data-testid="stExpander"] summary {
  font-weight: 500; font-size: 12.5px; color: var(--ink-soft);
  padding: 0.55rem 0.9rem; letter-spacing: 0.02em;
}
[data-testid="stExpander"] summary:hover { color: var(--candle-hi); }
[data-testid="stExpander"] p, [data-testid="stExpander"] li { color: var(--ink-soft); }

/* ---------- 表格与代码 ---------- */
[data-testid="stDataFrame"] {
  border: 1px solid var(--line-soft);
  border-radius: 6px;
  overflow: hidden;
  background: #1B1712;
}
[data-testid="stDataFrame"] * { color: var(--ink-soft); }
.stCode, [data-testid="stCode"] pre {
  background: #0E0C09 !important;
  border: 1px solid var(--line-soft) !important;
  border-radius: 5px !important;
  color: #DED5C2 !important;
}
.stCode code, [data-testid="stCode"] code { color: #DED5C2 !important; }
[data-testid="stTable"] table { background: var(--paper-2); color: var(--ink-soft); }
[data-testid="stTable"] th { background: #241F18; color: var(--muted); border-color: var(--line-soft); }
[data-testid="stTable"] td { border-color: var(--line-soft); }

/* ---------- 提示条：全边框，不用单侧色条 ---------- */
[data-testid="stAlert"] {
  border: 1px solid var(--line);
  border-radius: 6px;
  border-left-width: 1px;
  background: var(--paper-2);
}
[data-testid="stAlert"] p { color: var(--ink-soft); }
[data-testid="stAlert"] svg { fill: var(--muted); }

/* ---------- 签名动作：白盒执行轨道 ---------- */
.am-rail {
  margin: 8px 0 6px;
  padding-left: 24px;
  border-left: 1px solid var(--line);
  margin-left: 10px;
}
.am-rail-item { position: relative; padding-bottom: 18px; }
.am-rail-item:last-child { padding-bottom: 4px; }
.am-rail-node {
  position: absolute; left: -36px; top: -1px;
  width: 22px; height: 22px; border-radius: 50%;
  background: var(--candle); color: #1A1408;
  font-family: var(--mono); font-size: 11px;
  display: flex; align-items: center; justify-content: center;
  font-variant-numeric: tabular-nums;
}
.am-rail-thought { margin: 0 0 7px; font-size: 13px; line-height: 1.7; color: var(--ink); }
.am-rail-action {
  display: block;
  font-family: var(--mono); font-size: 11.5px; line-height: 1.55;
  background: #241F18; border: 1px solid var(--line-soft);
  border-radius: 4px; padding: 6px 9px;
  color: var(--candle-hi);
  overflow-wrap: anywhere;
}
.am-rail-obs { margin: 8px 0 0; font-size: 12px; line-height: 1.7; color: var(--muted); }

/* ---------- 兜底：上传按钮与静态表格（避免残留浅色块） ---------- */
[data-testid="stBaseButton-secondary"] {
  background: #241F18 !important;
  border: 1px solid var(--line) !important;
  color: var(--ink) !important;
  border-radius: 4px !important;
}
[data-testid="stBaseButton-secondary"] p,
[data-testid="stBaseButton-secondary"] span,
[data-testid="stBaseButton-secondary"] div { color: var(--ink) !important; }
[data-testid="stBaseButton-secondary"]:hover {
  border-color: var(--candle) !important;
  color: var(--candle-hi) !important;
}
[data-testid="stBaseButton-secondary"]:hover p,
[data-testid="stBaseButton-secondary"]:hover span,
[data-testid="stBaseButton-secondary"]:hover div { color: var(--candle-hi) !important; }
[data-testid="stFileUploader"] button,
[data-testid="stFileUploaderDropzone"] button {
  background: #241F18 !important;
  border: 1px solid var(--line) !important;
  color: var(--ink) !important;
  border-radius: 4px !important;
}
[data-testid="stFileUploader"] button *,
[data-testid="stFileUploaderDropzone"] button * { color: inherit !important; }
[data-testid="stFileUploader"] button:hover { border-color: var(--candle) !important; color: var(--candle-hi) !important; }
[data-testid="stTable"] thead tr th {
  background: #241F18 !important;
  color: var(--muted) !important;
  border-color: var(--line-soft) !important;
  font-weight: 400 !important;
}
[data-testid="stTable"] tbody tr td {
  background: #1B1712 !important;
  color: var(--ink-soft) !important;
  border-color: var(--line-soft) !important;
}
[data-testid="stDataFrame"] [role="columnheader"] {
  background: #241F18 !important;
  color: var(--muted) !important;
}
[data-testid="stDataFrame"] [role="gridcell"] {
  background: #1B1712 !important;
  color: var(--ink-soft) !important;
}

/* ---------- 统一错误面板 ---------- */
.am-err {
  border: 1px solid rgba(176, 86, 61, 0.55);
  background: linear-gradient(180deg, rgba(176, 86, 61, 0.07), rgba(176, 86, 61, 0.03));
  border-radius: 6px;
  padding: 13px 16px 14px;
  margin: 6px 0 14px;
}
.am-err-tag {
  font-family: var(--mono);
  font-size: 9px;
  letter-spacing: 0.22em;
  color: var(--rust);
  margin-bottom: 6px;
}
.am-err-title {
  font-family: var(--serif);
  font-size: 15px;
  letter-spacing: 0.02em;
  color: var(--ink);
  margin-bottom: 6px;
}
.am-err-reason {
  margin: 0 0 5px !important;
  font-size: 12.5px;
  line-height: 1.75;
  color: var(--ink-soft);
}
.am-err-hint {
  margin: 0 !important;
  font-size: 12px;
  line-height: 1.75;
  color: var(--faint);
}
.am-err-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
.am-err-chip {
  font-family: var(--mono);
  font-size: 10.5px;
  letter-spacing: 0.04em;
  color: var(--candle);
  border: 1px solid var(--line);
  border-radius: 3px;
  padding: 2px 8px;
}

/* ---------- 浏览器自身表面 ---------- */
::selection { background: rgba(199, 154, 92, 0.28); color: var(--ink); }
::-webkit-scrollbar { width: 10px; height: 10px; }
::-webkit-scrollbar-track { background: var(--paper); }
::-webkit-scrollbar-thumb { background: #332C22; border-radius: 8px; border: 2px solid var(--paper); }
::-webkit-scrollbar-thumb:hover { background: #4A4132; }
button:focus-visible, input:focus-visible, textarea:focus-visible, [role="tab"]:focus-visible {
  outline: 1px solid var(--candle-hi);
  outline-offset: 3px;
}

@media (max-width: 760px) {
  [data-testid="stMainBlockContainer"] { padding-left: 1rem; padding-right: 1rem; }
  .am-hero { padding: 20px 20px 16px; }
  .am-hero h1 { font-size: 27px; }
}
</style>
"""


def inject() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def hero() -> None:
    st.markdown(
        '<div class="am-hero">'
        '<h1>AutoMiner</h1>'
        '<p class="am-hero-sub">基于智能体的白盒自动化数据挖掘工作台</p>'
        '<div class="am-strip">'
        '<span>数据集入库与调用</span><i>&#8594;</i>'
        '<span>18 项挖掘工具</span><i>&#8594;</i>'
        '<span>手动流程编排</span><i>&#8594;</i>'
        '<span>三条自动化路线</span><i>&#8594;</i>'
        '<span>全链路回放</span>'
        '</div></div>',
        unsafe_allow_html=True,
    )


def section(title: str, caption: str = "") -> None:
    body = f'<div class="am-section"><h2>{html.escape(title)}</h2>'
    if caption:
        body += f"<p>{html.escape(caption)}</p>"
    body += "</div>"
    st.markdown(body, unsafe_allow_html=True)
