"""工具层（模块 T）：工具模块按需加载，避免启动时就拉起 sklearn / matplotlib。

真正的导入由 tools.registry.load_all() 触发（执行或列举工具时才会发生）。
"""
from tools.registry import (
    CATEGORIES,
    REGISTRY,
    execute,
    get,
    list_tools,
    load_all,
    schemas_text,
    tool,
)

__all__ = [
    "CATEGORIES", "REGISTRY", "execute", "get", "list_tools", "load_all", "schemas_text", "tool",
]
