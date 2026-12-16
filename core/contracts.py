"""统一数据契约：DatasetObj / ResultObj / Context，以及元数据刷新逻辑。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List

import pandas as pd


@dataclass
class DatasetObj:
    """数据集统一对象：数据 + 元数据。所有模块只通过它交换数据。"""
    df: pd.DataFrame
    meta: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ResultObj:
    """工具统一返回对象。ok=False 时 message 即错误原因，便于白盒排查。"""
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
    """一次流程执行的上下文：当前数据集 + 中间产物（切分结果、模型、预测值等）。"""
    dataset: DatasetObj
    artifacts: Dict[str, Any] = field(default_factory=dict)


def refresh_meta(meta: Dict[str, Any], df: pd.DataFrame) -> Dict[str, Any]:
    """数据变换后刷新元数据（行列数、缺失率、字段类型、特征列）。"""
    meta = dict(meta)
    target = meta.get("target_col")
    cluster_col = meta.get("cluster_col", "cluster")

    meta["n_rows"] = int(df.shape[0])
    meta["n_cols"] = int(df.shape[1])
    meta["missing_rate"] = round(float(df.isna().mean().mean()), 4) if len(df.columns) else 0.0
    meta["dtypes"] = {str(c): str(t) for c, t in df.dtypes.items()}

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
