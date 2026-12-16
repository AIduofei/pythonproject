"""分类工具：KNN、朴素贝叶斯、决策树、逻辑回归。"""
from __future__ import annotations

import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.naive_bayes import GaussianNB
from sklearn.neighbors import KNeighborsClassifier
from sklearn.tree import DecisionTreeClassifier

from core.contracts import ResultObj
from tools.common import ensure_split
from tools.registry import tool


def _train(ctx, model, display: str, detail: str) -> ResultObj:
    X_train, X_test, y_train, y_test, feature_names, class_names, target, auto = ensure_split(ctx)
    model.fit(X_train, y_train)
    pred = model.predict(X_test)

    ctx.artifacts.update({
        "model": model,
        "model_name": display,
        "pred": pred,
        "y_test": y_test,
        "feature_names": feature_names,
        "class_names": class_names,
        "target": target,
    })

    preview = pd.DataFrame({
        "样本序号": list(range(1, min(10, len(y_test)) + 1)),
        "真实值": y_test[:10],
        "预测值": pred[:10],
    })
    note = "（未检测到手动切分，已自动按 8:2 切分）" if auto else ""
    return ResultObj(
        ok=True,
        message=f"{display} 训练完成：训练 {len(X_train)} 条 / 测试 {len(X_test)} 条 {note}",
        data=preview,
        log=[detail, f"特征数={len(feature_names)}，类别数={len(class_names)}"],
    )


@tool(
    "train_knn",
    "分类",
    "K 近邻分类器（KNeighborsClassifier）",
    [{"name": "n_neighbors", "type": "int", "default": 5, "desc": "近邻个数"}],
)
def train_knn(ctx, n_neighbors: int = 5):
    model = KNeighborsClassifier(n_neighbors=int(n_neighbors), n_jobs=1)
    return _train(ctx, model, "KNN", f"KNeighborsClassifier(n_neighbors={n_neighbors})")


@tool(
    "train_naive_bayes",
    "分类",
    "高斯朴素贝叶斯分类器（GaussianNB）",
    [{"name": "var_smoothing", "type": "float", "default": 1e-09, "desc": "方差平滑系数"}],
)
def train_naive_bayes(ctx, var_smoothing: float = 1e-09):
    model = GaussianNB(var_smoothing=float(var_smoothing))
    return _train(ctx, model, "朴素贝叶斯", f"GaussianNB(var_smoothing={var_smoothing})")


@tool(
    "train_decision_tree",
    "分类",
    "决策树分类器（DecisionTreeClassifier）",
    [{"name": "max_depth", "type": "int", "default": 0, "desc": "最大深度，0 表示不限制"}],
)
def train_decision_tree(ctx, max_depth: int = 0):
    depth = int(max_depth) if int(max_depth) > 0 else None
    model = DecisionTreeClassifier(max_depth=depth, random_state=42)
    return _train(ctx, model, "决策树", f"DecisionTreeClassifier(max_depth={depth})")


@tool(
    "train_logistic_regression",
    "分类",
    "逻辑回归分类器（LogisticRegression，多分类自动采用 multinomial）",
    [
        {"name": "max_iter", "type": "int", "default": 1000, "desc": "最大迭代次数"},
        {"name": "C", "type": "float", "default": 1.0, "desc": "正则强度倒数"},
    ],
)
def train_logistic_regression(ctx, max_iter: int = 1000, C: float = 1.0):
    model = LogisticRegression(max_iter=int(max_iter), C=float(C))
    return _train(ctx, model, "逻辑回归", f"LogisticRegression(max_iter={max_iter}, C={C})")
