"""工具注册表：装饰器注册 + 统一执行入口 + 自动生成给大模型看的说明书。"""
from __future__ import annotations

import time
import traceback
from typing import Callable, Dict, List, Optional

from core.contracts import ResultObj

CATEGORIES = ["数据预处理", "分类", "聚类", "评估", "可视化"]

# name -> {name, category, description, params, returns, fn}
REGISTRY: Dict[str, dict] = {}

_LOADED = False


def load_all() -> None:
    """按需导入各工具模块以触发装饰器注册。

    工具模块会连带加载 sklearn / matplotlib，因此不在应用启动时导入，
    等真正要执行或列举工具时再加载，首屏因此快很多。
    """
    global _LOADED
    if _LOADED:
        return
    from tools import clustering, evaluation, models, preprocess, visualization  # noqa: F401

    _LOADED = True


def tool(
    name: str,
    category: str,
    description: str,
    params: Optional[List[dict]] = None,
    returns: str = "ResultObj",
):
    """注册一个工具。params 每项：{name, type, default, desc, choices?}"""

    def deco(fn: Callable):
        REGISTRY[name] = {
            "name": name,
            "category": category,
            "description": description,
            "params": params or [],
            "returns": returns,
            "fn": fn,
        }
        return fn

    return deco


def get(name: str) -> Optional[dict]:
    load_all()
    return REGISTRY.get(name)


def list_tools(category: Optional[str] = None) -> List[dict]:
    load_all()
    return [v for v in REGISTRY.values() if category is None or v["category"] == category]


def execute(name: str, ctx, params: Optional[dict] = None) -> ResultObj:
    """统一执行：任何异常都转成 ok=False 的结果，保证白盒可见、流程不崩。"""
    load_all()
    spec = REGISTRY.get(name)
    if spec is None:
        return ResultObj(ok=False, message=f"未知工具：{name}")

    t0 = time.perf_counter()
    try:
        res = spec["fn"](ctx, **(params or {}))
        if not isinstance(res, ResultObj):
            res = ResultObj(ok=True, message=str(res))
    except Exception as e:  # noqa: BLE001
        res = ResultObj(
            ok=False,
            message=f"{type(e).__name__}: {e}",
            log=[traceback.format_exc()[-1200:]],
        )
    res.duration_ms = round((time.perf_counter() - t0) * 1000, 2)
    return res


def _fmt_params(params: List[dict]) -> str:
    if not params:
        return "无"
    parts = []
    for p in params:
        d = f"{p['name']}({p['type']}, 默认 {p.get('default')})"
        if p.get("choices"):
            d += f" 可选 {p['choices']}"
        if p.get("desc"):
            d += f" - {p['desc']}"
        parts.append(d)
    return "; ".join(parts)


def schemas_text() -> str:
    """工具说明书（注入 ReAct / 规划智能体的 System Prompt）。"""
    load_all()
    lines = []
    for spec in REGISTRY.values():
        lines.append(
            f"- {spec['name']} [{spec['category']}] {spec['description']} | 参数: {_fmt_params(spec['params'])}"
        )
    return "\n".join(lines)
