"""路线 A：规则引擎。不调用大模型，用关键词词典 + 流程模板完成意图解析与工具编排。

职责：detect_dataset 认出用户提到的数据集，build_plan 把自然语言需求翻译成节点列表与每步理由，
是整个系统唯一零依赖、零延迟、可离线跑通的自动化路线。

设计：关键词词典 + 固定流程模板，好处是判断过程完全可解释、答辩时能逐条对得上，
且断网或没配 API 也能完整演示；代价是覆盖面有限，因此识别不到意图时走标准分类流程兜底；
词典按「拼音/中文/英文」多别名罗列，是为了容忍用户口语化表达。

契约：上游只用 datahub.list_datasets() 与传入 dataset 的 meta（n_rows / missing_rate /
categorical_cols）；下游输出 {"intent", "dataset", "nodes", "reasons"}，被 agent/runner.py
（路线 A）与 pipeline.engine.run_nodes 消费，nodes 里 tool 名必须存在于 tools.registry。
"""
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
    """把数据集仓清单拼成给大模型看的文本清单，空仓时返回占位提示。"""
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
    # 取「出现位置最早」而不是「词典里靠前」：用户常一句话里提及多个数据集别名，
    # 如「用 iris 和 wine 对比」，句首的那一个才是主语，位置比较能避免词典顺序造成误判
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
    # 多种口语写法都要能抽到 k：X 类 / 聚成 X / k=X / X 个簇，任一命中即用
    patterns = [r"(\d+)\s*类", r"聚[成为]?\s*(\d+)", r"k\s*=\s*(\d+)", r"(\d+)\s*个簇"]
    for pattern in patterns:
        match = re.search(pattern, q)
        if match:
            k = int(match.group(1))
            # 边界钳制：k 至少为 2，且不超过样本数 - 1，避免用户写出 0、1 或大于样本数的簇数
            # 让 K-Means 直接报错；样本极少时上界同样被压到 2，保证流程仍可执行
            return max(2, min(k, max(2, n_rows - 1)))
    return default


def _detect_algo(q: str) -> Optional[str]:
    # 按 ALGO_ALIASES 的顺序做包含匹配，先命中者胜：更具体的说法（如"朴素贝叶斯"）排在前面，
    # 避免被"贝叶斯"之类的宽泛词或后置关键词抢走
    for tool_name, keys in ALGO_ALIASES:
        if any(k in q for k in keys):
            return tool_name
    return None


def build_plan(question: str, dataset) -> Dict:
    """根据自然语言问题，生成节点列表与每一步的理由（全部可解释）。

    返回 {"intent", "dataset", "nodes", "reasons"}：intent 为识别到的意图标签
    （clustering / classification / pca / visualization / fallback），dataset 为数据集名，
    nodes 是可直接交给 run_nodes 执行的 {"tool", "params"} 列表，reasons 与 nodes 一一对应，
    供 trace 展示每一步的加入理由。
    """
    q = question.lower()
    meta = dataset.meta
    n_rows = int(meta.get("n_rows") or 0)
    # 缺失率与类别列决定要不要插 fill_missing / encode_categorical 两个前置节点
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
    # 意图判定用 if/elif 的固定优先级：聚类 > 分类 > PCA > 可视化 > 兜底。
    # 顺序不可随意调换——聚类与分类的关键词常与「可视化」共现（如"聚类并画图"），
    # 先判聚类/分类才能让"画图"只作为附加步骤；分类排除 is_cluster，避免"聚成 3 类"被当成分类；
    # 点名了具体算法或提到评估指标，也足以判为分类；全部不命中才走标准分类兜底
    is_classify = (not is_cluster) and (
        algo is not None or any(k in q for k in ["分类", "预测", "识别", "评估", "精确率", "召回率", "f1", "准确率"])
    )
    wants_pca = any(k in q for k in ["pca", "降维", "主成分"])
    is_viz = any(k in q for k in ["可视化", "画", "绘制", "图", "散点", "直方图", "分布", "相关"])

    if is_cluster:
        k = _extract_k(q, 3, n_rows)
        # 聚类分支不判断 has_missing：K-Means 对 NaN 直接报错，所以固定先填充
        add("fill_missing", {"strategy": "mean"}, "聚类不能处理缺失值，先做缺失值填充")
        add("standardize", {}, "K-Means 基于距离，先标准化消除量纲影响")
        add("kmeans", {"n_clusters": k, "random_state": 42}, f"按用户要求聚成 {k} 类")
        add("evaluate", {}, "用轮廓系数评估聚类质量")
        add("plot_scatter", {"color_by": "cluster"}, "用散点图直观展示聚类结果")
        intent = "clustering"
    elif is_classify:
        # 用户没点名算法时默认决策树：它对缺失与量纲不敏感，作为基线最稳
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
        # 兜底：意图不明时仍给一条完整可跑的分类链路，保证任何输入都有结果可看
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
