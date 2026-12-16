"""智能体层（模块 A）：规则引擎 / ReAct / 双智能体 + 统一入口。"""
from agent.llm_client import LLMClient, LLMError
from agent.runner import run_agent

__all__ = ["LLMClient", "LLMError", "run_agent"]
