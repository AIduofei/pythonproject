"""统一错误提示：四类错误各有固定标题、原因口径与可操作出口。

设计约束（与界面同源）：
- 一条错误只说三件事：发生了什么、为什么、接下来可以做什么；
- 不出现「出错了」「请重试」这类无信息文案；
- 失败不隐藏已保存的产物路径。
"""
from __future__ import annotations

import html
from typing import Iterable, Optional

import streamlit as st

# 类别 → (小标, 标题)
KINDS = {
    "read": ("READ", "读取失败"),
    "column": ("COLUMN", "列不可用"),
    "empty": ("EMPTY", "数据为空"),
    "input": ("INPUT", "尚未输入"),
    "timeout": ("TIMEOUT", "运行超时"),
    "run": ("RUN", "执行失败"),
}

# 类别 → 默认建议（调用方可用 hint 覆盖）
HINTS = {
    "read": "确认文件是 UTF-8 或 GBK 编码、首行是列名；也可以先用 Excel 另存为 CSV 再上传。",
    "column": "回到数据集页确认目标列；全空或单一取值的列无法参与建模。",
    "empty": "文件至少需要 2 行样本和 1 个目标列；空表不会入库。",
    "input": "用一句中文写清数据集、方法和要看的指标，也可以直接点上方示例问题。",
    "timeout": "已完成的步骤与图都保留在 runs/ 下，可延长超时时间，或先对数据降采样再重试。",
    "run": "每一步的输入、参数与报错都写进了对应 runs/<run_id>/record.json，可逐帧核对。",
}


def classify(exc: BaseException | str) -> str:
    """把异常归到四类之一，避免各处各写一套判断。"""
    text = str(exc).lower()
    if "timeout" in text or "超时" in text or "timed out" in text:
        return "timeout"
    if "column" in text or "列" in text or "keyerror" in text:
        return "column"
    if "empty" in text or "为空" in text or "0 行" in text or "no data" in text:
        return "empty"
    if "csv" in text or "decode" in text or "utf" in text or "编码" in text or "file" in text:
        return "read"
    return "run"


def show(
    kind: str,
    reason: str,
    *,
    hint: Optional[str] = None,
    detail: Optional[str] = None,
    actions: Iterable[str] = (),
) -> None:
    """渲染一条统一的错误面板。actions 仅为文字提示，真正的按钮由调用方放在面板后。"""
    tag, title = KINDS.get(kind, KINDS["run"])
    advice = hint or HINTS.get(kind, HINTS["run"])
    chips = "".join(f'<span class="am-err-chip">{html.escape(a)}</span>' for a in actions)
    body = (
        '<div class="am-err">'
        f'<div class="am-err-tag">{tag}</div>'
        f'<div class="am-err-title">{html.escape(title)}</div>'
        f'<p class="am-err-reason">{html.escape(str(reason))}</p>'
        f'<p class="am-err-hint">{html.escape(advice)}</p>'
        + (f'<div class="am-err-actions">{chips}</div>' if chips else "")
        + "</div>"
    )
    st.markdown(body, unsafe_allow_html=True)
    if detail:
        with st.expander("技术细节"):
            st.code(str(detail), language="text")
