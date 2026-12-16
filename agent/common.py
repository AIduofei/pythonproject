"""智能体公共工具：从模型输出中稳健地提取 JSON。"""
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
        pass

    for match in re.finditer(r"```(?:json)?\s*(.*?)```", text, re.S):
        block = match.group(1).strip()
        try:
            obj = json.loads(block)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            continue

    decoder = json.JSONDecoder()
    for i, ch in enumerate(text):
        if ch != "{":
            continue
        try:
            obj, _ = decoder.raw_decode(text[i:])
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            continue

    raise ValueError("未能从模型输出中解析出 JSON")
