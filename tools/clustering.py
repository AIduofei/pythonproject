"""聚类工具：K-Means、层次聚类。"""
from __future__ import annotations

import pandas as pd
from sklearn.cluster import AgglomerativeClustering, KMeans

from core.contracts import ResultObj, refresh_meta
from tools.common import cluster_matrix
from tools.registry import tool


def _attach_cluster(ctx, labels):
    df = ctx.dataset.df.copy()
    df["cluster"] = labels
    ctx.dataset.meta = refresh_meta(ctx.dataset.meta, df)
    ctx.dataset.meta["cluster_col"] = "cluster"
    ctx.dataset.df = df
    counts = pd.Series(labels).value_counts().sort_index()
    return pd.DataFrame({"簇": counts.index.astype(str), "样本数": counts.values})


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
    if k < 2 or k >= len(X):
        raise ValueError(f"簇数量 k={k} 不合法（需满足 2 <= k < 样本数 {len(X)}）")

    model = KMeans(n_clusters=k, random_state=int(random_state), n_init=10)
    labels = model.fit_predict(X)

    ctx.artifacts["cluster_labels"] = labels
    ctx.artifacts["cluster_X"] = X
    ctx.artifacts["cluster_feature_names"] = cols
    table = _attach_cluster(ctx, labels)

    return ResultObj(
        ok=True,
        message=f"K-Means 聚类完成：k={k}，使用 {len(cols)} 个特征，惯性 inertia={model.inertia_:.2f}",
        data=table,
        metrics={"inertia": round(float(model.inertia_), 4)},
    )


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
