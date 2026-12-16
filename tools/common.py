"""工具层公共函数：目标列解析、特征矩阵构建、训练/测试切分。"""
from __future__ import annotations

from typing import List, Tuple

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder


def target_col(ctx) -> str:
    meta = ctx.dataset.meta
    t = meta.get("target_col")
    if not t or t not in ctx.dataset.df.columns:
        raise ValueError("未设置目标列：请先到【数据集】页选择目标列")
    return t


def build_xy(ctx) -> Tuple[np.ndarray, np.ndarray, List[str], List[str], str]:
    """把 DatasetObj 转成 (X, y, 特征名, 类别名, 目标列名)。"""
    df = ctx.dataset.df
    meta = ctx.dataset.meta
    target = target_col(ctx)

    feature_cols = list(meta.get("numeric_cols", []))
    if not feature_cols:
        raise ValueError("没有可用的数值特征，请先执行【类别编码】工具")

    non_numeric = [c for c in meta.get("feature_cols", []) if c not in feature_cols]
    if non_numeric:
        raise ValueError(f"存在非数值特征 {non_numeric[:5]}，请先执行【类别编码】工具")

    X_df = df[feature_cols]
    if X_df.isna().any().any():
        raise ValueError("特征中存在缺失值，请先执行【缺失值填充】工具")

    y_raw = df[target]
    if pd.api.types.is_numeric_dtype(y_raw):
        y = y_raw.to_numpy()
        classes = [str(v) for v in sorted(pd.unique(y_raw))]
    else:
        le = LabelEncoder()
        y = le.fit_transform(y_raw.astype(str).to_numpy())
        ctx.artifacts["target_encoder"] = le
        classes = [str(c) for c in le.classes_]

    names = meta.get("target_names") or []
    if len(names) != len(set(y.tolist())):
        names = classes

    return X_df.to_numpy(dtype=float), y, feature_cols, list(names), target


def _can_stratify(y: np.ndarray) -> bool:
    _, counts = np.unique(y, return_counts=True)
    return len(counts) > 1 and counts.min() >= 2


def ensure_split(ctx):
    """优先使用用户手动切分的结果；否则自动按 8:2 切分（白盒记录 auto_split）。"""
    art = ctx.artifacts
    if "X_train" in art and "y_train" in art:
        return (
            art["X_train"], art["X_test"], art["y_train"], art["y_test"],
            art["feature_names"], art["class_names"], art["target"], False,
        )

    X, y, feature_names, class_names, target = build_xy(ctx)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y if _can_stratify(y) else None
    )
    art.update({
        "X_train": X_train, "X_test": X_test, "y_train": y_train, "y_test": y_test,
        "feature_names": feature_names, "class_names": class_names, "target": target,
        "auto_split": True,
    })
    return X_train, X_test, y_train, y_test, feature_names, class_names, target, True


def cluster_matrix(ctx):
    """聚类用特征矩阵：纯数值、无缺失。"""
    df = ctx.dataset.df
    cols = list(ctx.dataset.meta.get("numeric_cols", []))
    if len(cols) < 1:
        raise ValueError("没有数值特征可用于聚类，请先执行【类别编码】")
    X = df[cols].to_numpy(dtype=float)
    if np.isnan(X).any():
        raise ValueError("特征中存在缺失值，请先执行【缺失值填充】")
    return X, cols
