"""工具层公共函数：目标列解析、特征矩阵构建、训练/测试切分。

职责：把 core.contracts 的 DatasetObj 收敛成 sklearn 能直接吃的 (X, y) 与切分结果，
供 preprocess / models / clustering 三类工具共用，免得每个工具各写一遍校验。
设计原因：build_xy 强制"先编码、先填缺失"再取矩阵——分类器不接受字符串特征和 NaN，
在入口处拦下并给出"请先执行【类别编码】/【缺失值填充】"这类可操作提示，比 sklearn 底层报错好读得多。
契约：preprocess.split_data 与 models._train（经 ensure_split）调用；产出 numpy 数组，
切分结果写入 ctx.artifacts 的 X_train/X_test/y_train/y_test/feature_names/class_names/target，
评估与可视化工具再从 artifacts 取用。
"""
from __future__ import annotations

from typing import List, Tuple

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder


def target_col(ctx) -> str:
    """取当前数据集的目标列名；未设置或列已不存在时抛可读错误。"""
    meta = ctx.dataset.meta
    t = meta.get("target_col")
    # 目标列可能在预处理里被删掉或改名，所以除"是否设置"之外还要确认它仍在列中
    if not t or t not in ctx.dataset.df.columns:
        raise ValueError("未设置目标列：请先到【数据集】页选择目标列")
    return t


def build_xy(ctx) -> Tuple[np.ndarray, np.ndarray, List[str], List[str], str]:
    """把 DatasetObj 转成 (X, y, 特征名, 类别名, 目标列名)。

    只取 numeric_cols：分类器只吃数值矩阵，字符串特征必须先在【类别编码】里处理掉；
    NaN 也在这一层拦下并要求先填充，免得 sklearn 抛底层错误信息直接落到界面上。
    """
    df = ctx.dataset.df
    meta = ctx.dataset.meta
    target = target_col(ctx)

    # numeric_cols 由 refresh_meta 维护，本身已排除目标列与 cluster 列，不会把标签混进特征
    feature_cols = list(meta.get("numeric_cols", []))
    if not feature_cols:
        raise ValueError("没有可用的数值特征，请先执行【类别编码】工具")

    # 仍存在非数值特征时提前拦下：等到 fit 时才报错，用户看不出该补哪一步
    non_numeric = [c for c in meta.get("feature_cols", []) if c not in feature_cols]
    if non_numeric:
        raise ValueError(f"存在非数值特征 {non_numeric[:5]}，请先执行【类别编码】工具")

    X_df = df[feature_cols]
    # 只抽查特征列：目标列的缺失在【缺失值填充】阶段已按行剔除，这里重复检查没有意义
    if X_df.isna().any().any():
        raise ValueError("特征中存在缺失值，请先执行【缺失值填充】工具")

    y_raw = df[target]
    # 数值型目标列视为已编码好的标签直接用；文本标签在此编码，并把 encoder 留在上下文里
    if pd.api.types.is_numeric_dtype(y_raw):
        y = y_raw.to_numpy()
        classes = [str(v) for v in sorted(pd.unique(y_raw))]
    else:
        le = LabelEncoder()
        y = le.fit_transform(y_raw.astype(str).to_numpy())
        # encoder 挂在 artifacts 上，界面与导出可以还原"0/1 分别对应哪个原始类别"
        ctx.artifacts["target_encoder"] = le
        classes = [str(c) for c in le.classes_]

    names = meta.get("target_names") or []
    # 用户自定义的类别名与真实类别数对不上时以真实类别为准，否则评估表的行会错位
    if len(names) != len(set(y.tolist())):
        names = classes

    return X_df.to_numpy(dtype=float), y, feature_cols, list(names), target


def _can_stratify(y: np.ndarray) -> bool:
    """判断能否安全做分层抽样。

    判据两条：至少两类（单类分层没有意义），且每类样本数都 >= 2——train_test_split
    的分层要求每类在训练与测试两侧都至少留一个样本，否则会直接抛错。
    """
    _, counts = np.unique(y, return_counts=True)
    return len(counts) > 1 and counts.min() >= 2


def ensure_split(ctx):
    """优先使用用户手动切分的结果；否则自动按 8:2 切分（白盒记录 auto_split）。

    这样用户先跑过【数据切分】训练工具就尊重他的比例，没切也能一键跑通；
    auto_split 标记会写进结果消息，避免"悄悄换了一份切分"导致结果不可复现。
    """
    art = ctx.artifacts
    # 手动切分把结果放在 artifacts，只要训练/测试两侧都在就直接复用，不重新切
    if "X_train" in art and "y_train" in art:
        return (
            art["X_train"], art["X_test"], art["y_train"], art["y_test"],
            art["feature_names"], art["class_names"], art["target"], False,
        )

    X, y, feature_names, class_names, target = build_xy(ctx)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y if _can_stratify(y) else None
    )
    # auto_split=True 留痕：运行档案里能区分这是自动切分还是用户显式切分
    art.update({
        "X_train": X_train, "X_test": X_test, "y_train": y_train, "y_test": y_test,
        "feature_names": feature_names, "class_names": class_names, "target": target,
        "auto_split": True,
    })
    return X_train, X_test, y_train, y_test, feature_names, class_names, target, True


def cluster_matrix(ctx):
    """聚类用特征矩阵：纯数值、无缺失。

    单独于 build_xy 存在：聚类是无监督任务，不需要目标列，也不该因为"没设目标列"就失败，
    所以这里只取数值列，绝不走 target_col 校验。
    """
    df = ctx.dataset.df
    cols = list(ctx.dataset.meta.get("numeric_cols", []))
    # 至少要一列数值特征：全是类别列的数据在编码前无法计算任何距离
    if len(cols) < 1:
        raise ValueError("没有数值特征可用于聚类，请先执行【类别编码】")
    X = df[cols].to_numpy(dtype=float)
    # 距离度量对 NaN 极敏感，一个缺失点就会污染整簇标签，只能要求先填充
    if np.isnan(X).any():
        raise ValueError("特征中存在缺失值，请先执行【缺失值填充】")
    return X, cols
