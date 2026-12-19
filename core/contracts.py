"""统一数据契约：DatasetObj / ResultObj / Context，以及元数据刷新逻辑。

数据在六层之间只以 DatasetObj 流转、工具的成败只以 ResultObj 表达，是为了避免各模块自行
发明返回格式、再让上层写适配代码；工具失败时也返回对象而不抛异常，流程引擎才能把失败
步骤连同可读原因一起写进运行档案，做到"失败也落盘"。
refresh_meta 是元数据的唯一口径：任何数据变换后都调它重算，界面展示与工具入参才一致。

契约：datahub 产出 DatasetObj 交给 pipeline，tools 接收 Context 并返回 ResultObj，
pipeline/engine 用 Context.artifacts 在节点之间传递切分结果、模型、预测值等中间产物。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List

import pandas as pd


@dataclass
class DatasetObj:
    """数据集统一对象：数据 + 元数据。所有模块只通过它交换数据。

    df 与 meta 始终成对传递，避免出现"有数据没元数据"的半成品状态。
    """
    df: pd.DataFrame
    meta: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ResultObj:
    """工具统一返回对象。ok=False 时 message 即错误原因，便于白盒排查。

    失败也走同一对象返回，调用方无需区分异常分支就能记录现场。
    """
    ok: bool
    message: str = ""
    data: Any = None
    figures: List[Any] = field(default_factory=list)
    metrics: Dict[str, float] = field(default_factory=dict)
    log: List[str] = field(default_factory=list)
    artifacts: Dict[str, Any] = field(default_factory=dict)
    duration_ms: float = 0.0


@dataclass
class Context:
    """一次流程执行的上下文：当前数据集 + 中间产物（切分结果、模型、预测值等）。

    节点之间靠 artifacts 直接传对象，不必每步落盘再读回，保持单次运行的低开销。
    """
    dataset: DatasetObj
    artifacts: Dict[str, Any] = field(default_factory=dict)


def refresh_meta(meta: Dict[str, Any], df: pd.DataFrame) -> Dict[str, Any]:
    """数据变换后刷新元数据（行列数、缺失率、字段类型、特征列）。

    每次都全量重算而非增量修补，避免列被增删改后旧键值残留、界面显示与实际数据不一致。
    """
    # 复制一份再改，不污染调用方仍持有的原 meta。
    meta = dict(meta)
    target = meta.get("target_col")
    cluster_col = meta.get("cluster_col", "cluster")

    meta["n_rows"] = int(df.shape[0])
    meta["n_cols"] = int(df.shape[1])
    meta["missing_rate"] = round(float(df.isna().mean().mean()), 4) if len(df.columns) else 0.0
    meta["dtypes"] = {str(c): str(t) for c, t in df.dtypes.items()}

    # 目标列与聚类结果列不计入特征列：前者是要预测的标签，后者是事后写入的分组结果，
    # 混进特征列会造成标签泄漏，让模型指标虚高。
    exclude = {target, cluster_col}
    meta["numeric_cols"] = [
        c for c in df.columns
        if c not in exclude and pd.api.types.is_numeric_dtype(df[c])
    ]
    meta["categorical_cols"] = [
        c for c in df.columns
        if c not in exclude and not pd.api.types.is_numeric_dtype(df[c])
    ]
    meta["feature_cols"] = [c for c in df.columns if c not in exclude]
    return meta
