"""云端大模型客户端（OpenAI 兼容接口）。

职责：用 requests 直连 /chat/completions，负责配置读取、请求发送、响应取文本与用量统计，
是三条自动化路线唯一的大模型出口。

设计：算力策略规定本地 CPU 已锁频、大模型推理一律走云端 API，所以这里不做任何本地推理；
未配置或调用失败时统一抛 LLMError，让 agent/runner 能识别并降级为规则引擎，任务照样完成；
每次调用都把 token 与耗时追加写入 logs/cost_log.jsonl，便于答辩时说明成本与延迟量级。

契约：上游读 core.paths.LOG_DIR 与 core.events.append_jsonl；下游由 agent/react.py、
agent/dual.py 调用 chat()，由 agent/runner.py 通过 available() 决定是否降级，由 app.py
「测试连接」按钮调用 ping()。
"""
from __future__ import annotations

import os
import time
from datetime import datetime
from typing import Dict, List, Optional

import requests

from core.events import append_jsonl
from core.paths import LOG_DIR

COST_LOG = LOG_DIR / "cost_log.jsonl"


class LLMError(Exception):
    """云端大模型调用异常，供上层统一捕获后降级为规则引擎。"""


class LLMClient:
    """OpenAI 兼容接口的最小客户端：只实现 chat 与 ping，不引入额外 SDK。"""

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        timeout: int = 30,
    ):
        self.base_url = (base_url if base_url is not None else os.getenv("LLM_BASE_URL", "")).strip()
        self.api_key = (api_key if api_key is not None else os.getenv("LLM_API_KEY", "")).strip()
        self.model = (model if model is not None else os.getenv("LLM_MODEL", "")).strip()
        self.timeout = int(timeout or 30)

    def available(self) -> bool:
        """是否具备调用条件：Base URL 与模型名都非空（API Key 留给网关自选）。"""
        return bool(self.base_url and self.model)

    def chat(
        self,
        messages: List[Dict[str, str]],
        route: str = "C",
        temperature: float = 0.1,
        max_tokens: int = 1200,
    ) -> Dict:
        """调用 /chat/completions，返回 {text, usage, latency_ms, model}。"""
        if not self.available():
            raise LLMError("未配置云端大模型（Base URL / 模型名）")

        url = self.base_url.rstrip("/") + "/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }

        t0 = time.perf_counter()
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=self.timeout)
        except requests.RequestException as e:
            # 网络层异常统一翻译为 LLMError，调用方只需捕获一种异常即可走降级分支
            raise LLMError(f"网络请求失败：{e}") from e
        latency = round((time.perf_counter() - t0) * 1000, 1)

        if resp.status_code >= 400:
            raise LLMError(f"HTTP {resp.status_code}：{resp.text[:300]}")

        try:
            data = resp.json()
            text = data["choices"][0]["message"]["content"] or ""
        except (ValueError, KeyError, IndexError) as e:
            raise LLMError(f"响应解析失败：{resp.text[:300]}") from e

        usage = data.get("usage") or {}
        self._log_cost(route, usage, latency, ok=True)
        return {"text": text, "usage": usage, "latency_ms": latency, "model": data.get("model", self.model)}

    def ping(self):
        """连通性测试，返回 (ok, 错误信息)。"""
        try:
            self.chat([{"role": "user", "content": "回复OK"}], route="ping", max_tokens=5)
            return True, ""
        except Exception as e:  # noqa: BLE001
            return False, str(e)

    @staticmethod
    def _log_cost(route: str, usage: dict, latency_ms: float, ok: bool) -> None:
        # 成本与延迟追加写入 logs/cost_log.jsonl：一行一次调用，便于事后按路线统计 token 消耗；
        # 写日志失败不能影响主流程（例如目录只读），因此只吞掉 OSError
        record = {
            "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "route": route,
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "total_tokens": usage.get("total_tokens"),
            "latency_ms": latency_ms,
            "ok": ok,
        }
        try:
            append_jsonl(COST_LOG, record)
        except OSError:
            pass
