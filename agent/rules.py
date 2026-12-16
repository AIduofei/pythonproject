"""路线 A：规则引擎。不调用大模型，用关键词词典 + 流程模板完成意图解析与工具编排。"""
from __future__ import annotations

import re
from typing import Dict, List, Optional

from datahub import datahub

DATASET_ALIASES = {
    "iris": ["iris", "鸢尾花", "鸢尾"],
    "wine": ["wine", "葡萄酒", "红酒"],
    "breast_cancer": ["breast_cancer", "breast", "乳腺癌", "乳癌"],
    "digits": ["digits", "手写数字", "手写", "数字图像"],
}

ALGO_ALIASES = [
    ("train_naive_bayes", ["朴素贝叶斯", "贝叶斯", "naive bayes"]),
    ("train_knn", ["knn", "k近邻", "近邻"]),
    ("train_decision_tree", ["决策树", "decision tree"]),
    ("train_logistic_regression", ["逻辑回归", "logistic"]),
]

ALGO_DISPLAY = {
    "train_naive_bayes": "朴素贝叶斯",
    "train_knn": "K 近邻",
    "train_decision_tree": "决策树",
    "train_logistic_regression": "逻辑回归",
}


def datasets_text() -> str:
    lines = []
    for meta in datahub.list_datasets():
        lines.append(
            f"- {meta['name']}（{meta.get('display', meta['name'])}）："
            f"{meta.get('n_rows')} 行 × {meta.get('n_cols')} 列，"
            f"目标列={meta.get('target_col') or '未设置'}；{meta.get('description', '')}"
        )
    return "\n".join(lines) or "（数据集仓为空）"


def detect_dataset(question: str, default: Optional[str] = None) -> Optional[str]:
    """按出现位置最早的关键词匹配数据集，找不到则沿用当前数据集。"""
    q = question.lower()
    available = {m["name"] for m in datahub.list_datasets()}
    best, best_pos = None, 10 ** 9
    for name, aliases in DATASET_ALIASES.items():
        if name not in available:
            continue
        for alias in aliases:
            pos = q.find(alias.lower())
            if 0 <= pos < best_pos:
                best, best_pos = name, pos
    return best or default


def _extract_k(q: str, default: int, n_rows: int) -> int:
    patterns = [r"(\d+)\s*类", r"聚[成为]?\s*(\d+)", r"k\s*=\s*(\d+)", r"(\d+)\s*个簇"]
    for pattern in patterns:
        match = re.search(pattern, q)
        if match:
            k = int(match.group(1))
            return max(2, min(k, max(2, n_rows - 1)))
    return default


def _detect_algo(q: str) -> Optional[str]:
    for tool_name, keys in ALGO_ALIASES:
        if any(k in q for k in keys):
            return tool_name
    return None


def build_plan(question: str, dataset) -> Dict:
    """根据自然语言问题，生成节点列表与每一步的理由（全部可解释）。"""
    q = question.lower()
    meta = dataset.meta
    n_rows = int(meta.get("n_rows") or 0)
    has_missing = float(meta.get("missing_rate") or 0) > 0
    has_categorical = bool(meta.get("categorical_cols"))

    nodes: List[dict] = []
    reasons: List[str] = []

    def add(tool_name: str, params: dict, reason: str) -> None:
        nodes.append({"tool": tool_name, "params": params})
        reasons.append(reason)

    def fill_if_needed() -> None:
        if has_missing:
            add("fill_missing", {"strategy": "mean"}, "数据存在缺失值，先填充以避免后续模型报错")

    is_cluster = any(k in q for k in ["聚类", "kmeans", "k均值", "k-means", "分群"])
    algo = _detect_algo(q)
    is_classify = (not is_cluster) and (
        algo is not None or any(k in q for k in ["分类", "预测", "识别", "评估", "精确率", "召回率", "f1", "准确率"])
    )
    wants_pca = any(k in q for k in ["pca", "降维", "主成分"])
    is_viz = any(k in q for k in ["可视化", "画", "绘制", "图", "散点", "直方图", "分布", "相关"])

    if is_cluster:
        k = _extract_k(q, 3, n_rows)
        add("fill_missing", {"strategy": "mean"}, "聚类不能处理缺失值，先做缺失值填充")
        add("standardize", {}, "K-Means 基于距离，先标准化消除量纲影响")
        add("kmeans", {"n_clusters": k, "random_state": 42}, f"按用户要求聚成 {k} 类")
        add("evaluate", {}, "用轮廓系数评估聚类质量")
        add("plot_scatter", {"color_by": "cluster"}, "用散点图直观展示聚类结果")
        intent = "clustering"
    elif is_classify:
        tool_name = algo or "train_decision_tree"
        fill_if_needed()
        if has_categorical:
            add("encode_categorical", {"method": "onehot"}, "存在类别特征，先编码为数值才能训练模型")
        add("split_data", {"test_size": 0.2, "random_state": 42}, "按 8:2 切分训练/测试集，保证评估客观")
        add(tool_name, {}, f"选择{ALGO_DISPLAY[tool_name]}作为分类器")
        add("evaluate", {}, "计算准确率、精确率、召回率、F1 与混淆矩阵")
        if "混淆矩阵" in q:
            add("plot_confusion", {}, "按用户要求绘制混淆矩阵热力图")
        intent = "classification"
    elif wants_pca:
        fill_if_needed()
        add("standardize", {}, "PCA 前先标准化，避免方差大的特征主导主成分")
        add("pca", {"n_components": 2}, "降维到 2 个主成分")
        add("plot_scatter", {"x_col": "PC1", "y_col": "PC2"}, "在二维主成分平面上可视化样本分布")
        intent = "pca"
    elif is_viz:
        fill_if_needed()
        if any(k in q for k in ["相关", "热力图"]):
            add("plot_correlation", {}, "用户想了解特征之间的相关关系")
        elif any(k in q for k in ["直方图"]):
            add("plot_histogram", {}, "用户要求查看特征的分布直方图")
        elif any(k in q for k in ["分布"]):
            add("plot_class_distribution", {}, "用户要求查看类别的分布情况")
        else:
            add("plot_scatter", {}, "用户要求用散点图观察数据分布")
        intent = "visualization"
    else:
        fill_if_needed()
        add("split_data", {"test_size": 0.2, "random_state": 42}, "未识别到明确意图，按标准分类流程演示")
        add("train_decision_tree", {}, "默认使用决策树作为基线模型")
        add("evaluate", {}, "输出准确率、精确率、召回率等指标")
        intent = "fallback"

    return {
        "intent": intent,
        "dataset": meta.get("name"),
        "nodes": nodes,
        "reasons": reasons,
    }
