"""智能体层（模块 A）：规则引擎 / ReAct / 双智能体 + 统一入口。

职责：把三条自动化路线（A 规则引擎、B ReAct 单智能体、C 规划-执行双智能体）收束成一个包，
包级只暴露云端客户端与统一入口 run_agent，上层无需知道内部路线划分。

设计：三条路线共用同一套工具契约、StepResult 与运行档案格式，所以适合放在同包内互相引用；
降级判断全部由 runner 内部完成，调用方不必探测云端是否可用，导出面因此保持最小。

契约：上游依赖 core（契约 / 事件 / 路径 / 算力守卫）、datahub、tools、pipeline、observability；
下游被 ui/agent_page.py 与 ui/compare_page.py 导入，返回值字段约定见 agent/runner.run_agent。
"""
from agent.llm_client import LLMClient, LLMError
from agent.runner import run_agent

__all__ = ["LLMClient", "LLMError", "run_agent"]
