"""分类工具：KNN、朴素贝叶斯、决策树、逻辑回归。

职责：四个监督分类器的薄封装，统一走 _train 完成"取切分 → 拟合 → 预测 → 落 artifacts"。
设计原因：真正要统一的不是模型构造，而是切分来源（手动优先）、预测值的存放位置、
以及结果消息里对自动切分的告知；抽成 _train 后新增模型只需写一行构造。
契约：由 pipeline.engine 或 agent 按序调用；训练完成后 ctx.artifacts 里必有
model / model_name / pred / y_test，评估工具读 pred + y_test 判断是分类任务，
可视化工具读 class_names 与 feature_names 标注坐标轴。
前置条件：必须先完成类别编码与缺失值填充（由 ensure_split → build_xy 统一校验）。
"""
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
    """四个分类工具共用的训练骨架：取切分、拟合、预测，并把结果写进 artifacts。"""
    # 手动切分优先，没有就自动 8:2；auto 标记用来在结果消息里如实告知用户
    X_train, X_test, y_train, y_test, feature_names, class_names, target, auto = ensure_split(ctx)
    model.fit(X_train, y_train)
    pred = model.predict(X_test)

    # 只放"下一次评估 / 可视化要用的"东西：pred 与 y_test 成对出现，评估工具据此识别分类任务
    ctx.artifacts.update({
        "model": model,
        "model_name": display,
        "pred": pred,
        "y_test": y_test,
        "feature_names": feature_names,
        "class_names": class_names,
        "target": target,
    })

    # 只预览前 10 条，再大的数据集也不会把整表塞进界面
    preview = pd.DataFrame({
        "样本序号": list(range(1, min(10, len(y_test)) + 1)),
        "真实值": y_test[:10],
        "预测值": pred[:10],
    })
    # 自动切分时必须显式说明，否则用户会误以为自己指定的切分被采纳了
    note = "（未检测到手动切分，已自动按 8:2 切分）" if auto else ""
    return ResultObj(
        ok=True,
        message=f"{display} 训练完成：训练 {len(X_train)} 条 / 测试 {len(X_test)} 条 {note}",
        data=preview,
        log=[detail, f"特征数={len(feature_names)}，类别数={len(class_names)}"],
    )


# KNN 分类：按最近的 k 个邻居投票，默认 5 是偏差与方差较平衡的经验起点。
# n_jobs=1 是配合算力护栏：本机锁频单线程，多线程只会加剧线程争抢。
# 必须晚于 encode_categorical 与 fill_missing：距离度量遇到字符串或 NaN 都无法计算。
@tool(
    "train_knn",
    "分类",
    "K 近邻分类器（KNeighborsClassifier）",
    [{"name": "n_neighbors", "type": "int", "default": 5, "desc": "近邻个数"}],
)
def train_knn(ctx, n_neighbors: int = 5):
    model = KNeighborsClassifier(n_neighbors=int(n_neighbors), n_jobs=1)
    return _train(ctx, model, "KNN", f"KNeighborsClassifier(n_neighbors={n_neighbors})")


# 高斯朴素贝叶斯：假设特征条件独立且服从正态分布，适合高维小样本的快速基线。
# 默认 var_smoothing 沿用 sklearn 的 1e-9，只在方差接近 0 时起作用，保持零配置可用。
# 与 KNN 并列，用于在同一份切分上给出第二个对照结果。
@tool(
    "train_naive_bayes",
    "分类",
    "高斯朴素贝叶斯分类器（GaussianNB）",
    [{"name": "var_smoothing", "type": "float", "default": 1e-09, "desc": "方差平滑系数"}],
)
def train_naive_bayes(ctx, var_smoothing: float = 1e-09):
    model = GaussianNB(var_smoothing=float(var_smoothing))
    return _train(ctx, model, "朴素贝叶斯", f"GaussianNB(var_smoothing={var_smoothing})")


# 决策树分类：可解释性最强，默认 max_depth=0 表示不限制、交给 sklearn 自行生长。
# 用 0 当"不限"的哨兵值，是因为说明书里写 None 大模型容易传成字符串。
# 树模型对量纲不敏感，标准化不是它的前置条件，但编码与填充仍是必需的。
@tool(
    "train_decision_tree",
    "分类",
    "决策树分类器（DecisionTreeClassifier）",
    [{"name": "max_depth", "type": "int", "default": 0, "desc": "最大深度，0 表示不限制"}],
)
def train_decision_tree(ctx, max_depth: int = 0):
    # 只有正整数才转成真实的深度限制，0 与负数统一走 None（不限）
    depth = int(max_depth) if int(max_depth) > 0 else None
    model = DecisionTreeClassifier(max_depth=depth, random_state=42)
    return _train(ctx, model, "决策树", f"DecisionTreeClassifier(max_depth={depth})")


# 逻辑回归：线性基线模型，默认 max_iter=1000 是为了让未标准化的特征也能收敛。
# C 是正则强度倒数，默认 1.0 对应 sklearn 的轻度正则，兼顾拟合与泛化。
# 三分类以上时 sklearn 自动采用 multinomial，无需额外参数，因此工具描述里直接写明。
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
