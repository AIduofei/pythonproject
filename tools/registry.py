"""工具注册表：装饰器注册 + 统一执行入口 + 自动生成给大模型看的说明书。

职责：用 @tool 把工具的元数据（名称/分类/参数说明/返回值）与实现一起登记进 REGISTRY，
execute 是所有调用的唯一通道，schemas_text 再把 REGISTRY 拼成给大模型看的工具说明书。
设计原因：元数据就写在实现上方，免得代码改完忘了改清单；工具模块会连带拉起 sklearn /
matplotlib，因此只在 load_all 时延迟导入，保证应用首屏不被科学计算库拖慢。
契约：上游 pipeline/engine 与 agent/react 调 execute 取 ResultObj；ui/manual_page 调 list_tools
渲染手册页；agent 的 System Prompt 由 schemas_text 填充。REGISTRY 的键是工具名、值是元数据字典。
"""
from __future__ import annotations

import time
import traceback
from typing import Callable, Dict, List, Optional

from core.contracts import ResultObj

# 工具的五大分类，顺序即手册页与参数面板里的展示顺序
CATEGORIES = ["数据预处理", "分类", "聚类", "评估", "可视化"]

# name -> {name, category, description, params, returns, fn}
# 以工具名为键、元数据为值：execute / schemas_text / UI 都只认这一份真源，不再维护第二份清单
REGISTRY: Dict[str, dict] = {}

# 延迟导入的一次性开关：装饰器注册只在首次导入工具模块时发生，重复导入既慢又会重复登记
_LOADED = False


def load_all() -> None:
    """按需导入各工具模块以触发装饰器注册。

    工具模块会连带加载 sklearn / matplotlib，因此不在应用启动时导入，
    等真正要执行或列举工具时再加载，首屏因此快很多。
    函数可安全重复调用：已加载过直接返回，调用方不必自己判断状态。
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
    """注册一个工具。params 每项：{name, type, default, desc, choices?}

    装饰器只登记元数据、原样返回函数，不包装函数本身，所以工具仍可直接调用与单测；
    params 的 desc 会被 schemas_text 拼进给大模型看的说明书，必须写清语义而不只是类型。
    """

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
    """按工具名取元数据；未注册时返回 None 而不是抛错。

    先 load_all：首次访问也要能拿到元数据，调用方无需关心注册时机。
    """
    load_all()
    return REGISTRY.get(name)


def list_tools(category: Optional[str] = None) -> List[dict]:
    """列出所有工具元数据；传入 category 时按分类过滤（手册页按分类分栏用它）。"""
    load_all()
    return [v for v in REGISTRY.values() if category is None or v["category"] == category]


def execute(name: str, ctx, params: Optional[dict] = None) -> ResultObj:
    """统一执行：任何异常都转成 ok=False 的结果，保证白盒可见、流程不崩。

    这是唯一调用通道，pipeline 与 ReAct 都从这里进，所以计时、异常兜底、返回类型规整
    只在这里做一次，工具实现里可以放心用 ValueError 表达前置条件不满足。
    """
    load_all()
    spec = REGISTRY.get(name)
    if spec is None:
        return ResultObj(ok=False, message=f"未知工具：{name}")

    # 用 perf_counter 计时：单调递增，不受系统时钟回拨影响，适合毫秒级耗时统计
    t0 = time.perf_counter()
    try:
        # 参数按关键字透传，工具的签名默认值即"用户没填时"的行为，注册表里的 default 只用于展示
        res = spec["fn"](ctx, **(params or {}))
        # 工具若直接返回字符串或表格，也统一包成 ResultObj，避免下游访问 message/metrics 时字段缺失
        if not isinstance(res, ResultObj):
            res = ResultObj(ok=True, message=str(res))
    except Exception as e:  # noqa: BLE001
        res = ResultObj(
            ok=False,
            message=f"{type(e).__name__}: {e}",
            # 只截取栈尾：界面要显示可读的报错，完整栈对使用者没有价值还挤占版面
            log=[traceback.format_exc()[-1200:]],
        )
    # 耗时在出口处统一写入，成功与失败都能在运行档案里看到这一步花了多久
    res.duration_ms = round((time.perf_counter() - t0) * 1000, 2)
    return res


def _fmt_params(params: List[dict]) -> str:
    """把参数元数据压成一行中文说明，供 schemas_text 嵌进工具说明书。"""
    if not params:
        # 无参工具写"无"而不是空串，否则大模型会以为参数说明被截断了
        return "无"
    parts = []
    for p in params:
        d = f"{p['name']}({p['type']}, 默认 {p.get('default')})"
        if p.get("choices"):
            # 枚举值必须列出：大模型只能从这几个字面量里选，猜错就会得到一个参数错误
            d += f" 可选 {p['choices']}"
        if p.get("desc"):
            d += f" - {p['desc']}"
        parts.append(d)
    return "; ".join(parts)


def schemas_text() -> str:
    """工具说明书（注入 ReAct / 规划智能体的 System Prompt）。

    每个工具压成一行"名称 [分类] 描述 | 参数"，参数说明直接取自 @tool 的 params，
    于是新增工具不用改 prompt 模板，也避免 prompt 与实现各写一份慢慢漂移。
    """
    load_all()
    lines = []
    for spec in REGISTRY.values():
        lines.append(
            f"- {spec['name']} [{spec['category']}] {spec['description']} | 参数: {_fmt_params(spec['params'])}"
        )
    return "\n".join(lines)
