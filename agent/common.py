"""智能体公共工具：从模型输出中稳健地提取 JSON。

职责：提供 extract_json，把大模型的自由文本输出转成 dict，供 react / dual 解析动作与 DAG。

设计：云端模型常附带 Markdown 代码块、前后解释文字甚至半截内容，直接 json.loads 命中率低，
因此按「直接解析 → 代码块解析 → 逐字符扫描首个合法对象」三级递进放宽，且不引入额外依赖；
只接受 dict，是因为上层约定动作与计划都以 JSON 对象表达。

契约：被 agent/react.py 与 agent/dual.py 调用；解析失败统一抛 ValueError 而不是返回 None，
由上层决定是否重试一次、累计失败或降级到规则引擎。
"""
from __future__ import annotations

import json
import re


def extract_json(text: str) -> dict:
    """依次尝试：直接解析、代码块解析、逐字符扫描第一个合法 JSON 对象。"""
    text = (text or "").strip()
    if not text:
        raise ValueError("模型输出为空")

    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        # 直接解析失败不视为异常：说明输出里夹带了额外文字，交给后续两级继续尝试
        pass

    for match in re.finditer(r"```(?:json)?\s*(.*?)```", text, re.S):
        block = match.group(1).strip()
        try:
            obj = json.loads(block)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            # 一个代码块不合法就继续看下一个块，不中断整段扫描
            continue

    decoder = json.JSONDecoder()
    for i, ch in enumerate(text):
        if ch != "{":
            continue
        try:
            # raw_decode 从 '{' 起解析并忽略尾随内容，正好适配「JSON + 后面还有说明文字」的输出
            obj, _ = decoder.raw_decode(text[i:])
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            # 该 '{' 只是普通文本中的括号，从下一个字符继续找起点
            continue

    raise ValueError("未能从模型输出中解析出 JSON")
