"""工具层（模块 T）：工具模块按需加载，避免启动时就拉起 sklearn / matplotlib。

真正的导入由 tools.registry.load_all() 触发（执行或列举工具时才会发生）。

职责：工具层的门面，把注册表的公开 API 收敛成一个包入口再重导出。
设计原因：这里只转出注册表接口、绝不导入具体工具模块，否则首屏就要为科学计算库付导入成本；
下游也不必记住子模块名，改注册表内部实现时调用方无需跟着改 import。
契约：pipeline.engine、agent.react、ui.manual_page 通过本包或 tools.registry 取得工具清单与
执行入口；任何工具的返回值都是 core.contracts.ResultObj，失败以 ok=False + message 表达。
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
