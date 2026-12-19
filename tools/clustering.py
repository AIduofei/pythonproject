"""聚类工具：K-Means、层次聚类。

职责：两种无监督聚类，统一把簇编号写回数据集形成 cluster 列，并产出一张簇规模表。
设计原因：聚类不依赖目标列，所以走 cluster_matrix 而不是 build_xy；"用哪些特征"只在这一层决定，
让 K-Means 与层次聚类始终在同一份特征矩阵上，结果才具备可比性。
契约：由 pipeline.engine 或 agent 按序调用；产出 ctx.dataset.df 的 cluster 列并登记
meta["cluster_col"]（refresh_meta 会据此把它排除在特征外），以及 artifacts 里的
cluster_labels / cluster_X / cluster_feature_names，供评估工具算轮廓系数、可视化工具着色。
"""
from __future__ import annotations

import pandas as pd
from sklearn.cluster import AgglomerativeClustering, KMeans

from core.contracts import ResultObj, refresh_meta
from tools.common import cluster_matrix
from tools.registry import tool


def _attach_cluster(ctx, labels):
    """把簇标签写回数据集并返回簇规模表，供两个聚类工具共用。"""
    df = ctx.dataset.df.copy()
    df["cluster"] = labels
    ctx.dataset.meta = refresh_meta(ctx.dataset.meta, df)
    # 登记簇列名：refresh_meta 与绘图都靠它把 cluster 与目标列一起排除在特征之外
    ctx.dataset.meta["cluster_col"] = "cluster"
    ctx.dataset.df = df
    # 按簇编号排序而非按样本数排序，保证多次聚类之间的表结构稳定可比
    counts = pd.Series(labels).value_counts().sort_index()
    return pd.DataFrame({"簇": counts.index.astype(str), "样本数": counts.values})


# K-Means 聚类：最小化簇内平方和，需要预先给定簇数 k，默认 3 是低维数据的常见起点。
# n_init=10 用多组随机初始质心取最优，抵消单次初始化带来的偶然性；random_state 保证可复现。
# 前置：数值特征已编码并填充（由 cluster_matrix 校验）；产出 cluster 列后才能评估轮廓系数。
@tool(
    "kmeans",
    "聚类",
    "K-Means 聚类，生成 cluster 列（簇编号）",
    [
        {"name": "n_clusters", "type": "int", "default": 3, "desc": "簇数量 k"},
        {"name": "random_state", "type": "int", "default": 42, "desc": "随机种子"},
    ],
)
def kmeans(ctx, n_clusters: int = 3, random_state: int = 42):
    X, cols = cluster_matrix(ctx)
    k = int(n_clusters)
    # k 必须落在 [2, 样本数) 内：k=1 无法评估，k 不小于样本数会让 KMeans 直接报错
    if k < 2 or k >= len(X):
        raise ValueError(f"簇数量 k={k} 不合法（需满足 2 <= k < 样本数 {len(X)}）")

    model = KMeans(n_clusters=k, random_state=int(random_state), n_init=10)
    labels = model.fit_predict(X)

    ctx.artifacts["cluster_labels"] = labels
    # 同时存特征矩阵本身：评估工具算轮廓系数时它必须与标签配对使用
    ctx.artifacts["cluster_X"] = X
    ctx.artifacts["cluster_feature_names"] = cols
    table = _attach_cluster(ctx, labels)

    return ResultObj(
        ok=True,
        message=f"K-Means 聚类完成：k={k}，使用 {len(cols)} 个特征，惯性 inertia={model.inertia_:.2f}",
        data=table,
        metrics={"inertia": round(float(model.inertia_), 4)},
    )


# 层次聚类：自底向上合并簇，默认 ward 链接使每次合并的簇内方差增量最小。
# 与 K-Means 共用 cluster_matrix，因此两者结果可在同一批样本、同一份特征上直接对比。
# 同样生成 cluster 列，后续评估与可视化工具无需区分用的是哪种聚类算法。
@tool(
    "hierarchical",
    "聚类",
    "层次聚类（AgglomerativeClustering），生成 cluster 列",
    [
        {"name": "n_clusters", "type": "int", "default": 3, "desc": "簇数量"},
        {"name": "linkage", "type": "choices", "default": "ward", "choices": ["ward", "complete", "average"],
         "desc": "链接方式"},
    ],
)
def hierarchical(ctx, n_clusters: int = 3, linkage: str = "ward"):
    X, cols = cluster_matrix(ctx)
    k = int(n_clusters)
    # 校验口径与 K-Means 保持一致，两个聚类工具对同一份数据的可接受参数范围相同
    if k < 2 or k >= len(X):
        raise ValueError(f"簇数量 k={k} 不合法（需满足 2 <= k < 样本数 {len(X)}）")

    model = AgglomerativeClustering(n_clusters=k, linkage=linkage)
    labels = model.fit_predict(X)

    ctx.artifacts["cluster_labels"] = labels
    ctx.artifacts["cluster_X"] = X
    ctx.artifacts["cluster_feature_names"] = cols
    table = _attach_cluster(ctx, labels)

    return ResultObj(
        ok=True,
        message=f"层次聚类完成：k={k}，linkage={linkage}，使用 {len(cols)} 个特征",
        data=table,
    )
