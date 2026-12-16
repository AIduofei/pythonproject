"""数据预处理工具：缺失值填充、标准化、归一化、类别编码、数据切分、PCA 降维。"""
from __future__ import annotations

import pandas as pd
from sklearn.decomposition import PCA
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder, MinMaxScaler, StandardScaler

from core.contracts import ResultObj, refresh_meta
from tools.common import _can_stratify, build_xy
from tools.registry import tool


@tool(
    "fill_missing",
    "数据预处理",
    "填充缺失值：数值列用均值/中位数，类别列用众数；同时剔除目标列缺失的行",
    [{"name": "strategy", "type": "choices", "default": "mean", "choices": ["mean", "median"],
      "desc": "数值列填充策略"}],
)
def fill_missing(ctx, strategy: str = "mean"):
    df = ctx.dataset.df.copy()
    target = ctx.dataset.meta.get("target_col")
    n_before = len(df)

    if target and target in df.columns:
        df = df[df[target].notna()]

    filled = {}
    for col in df.columns:
        if not df[col].isna().any():
            continue
        if pd.api.types.is_numeric_dtype(df[col]):
            value = df[col].mean() if strategy == "mean" else df[col].median()
            df[col] = df[col].fillna(value)
            filled[col] = round(float(value), 4)
        else:
            mode = df[col].mode(dropna=True)
            if len(mode):
                df[col] = df[col].fillna(mode.iloc[0])
                filled[col] = str(mode.iloc[0])

    ctx.dataset.df = df
    ctx.dataset.meta = refresh_meta(ctx.dataset.meta, df)
    msg = (
        f"缺失值填充完成：填充 {len(filled)} 列，剔除目标缺失行 {n_before - len(df)} 条"
        f"（策略：{strategy}）"
    )
    return ResultObj(
        ok=True, message=msg, data=df.head(10),
        log=[f"{k} 填充为 {v}" for k, v in filled.items()] or ["无缺失值需要填充"],
    )


@tool("standardize", "数据预处理", "对数值特征做 Z-Score 标准化（均值 0，方差 1）")
def standardize(ctx):
    df = ctx.dataset.df.copy()
    cols = list(ctx.dataset.meta.get("numeric_cols", []))
    if not cols:
        raise ValueError("没有数值特征可标准化，请先执行【类别编码】")
    if df[cols].isna().any().any():
        raise ValueError("特征含缺失值，请先执行【缺失值填充】")

    scaler = StandardScaler()
    df[cols] = scaler.fit_transform(df[cols])
    ctx.artifacts["scaler"] = scaler
    ctx.dataset.df = df
    ctx.dataset.meta = refresh_meta(ctx.dataset.meta, df)
    return ResultObj(
        ok=True,
        message=f"标准化完成：{len(cols)} 个数值特征已转换为 Z 分数",
        data=df[cols].describe().round(3),
    )


@tool("minmax_scale", "数据预处理", "对数值特征做 Min-Max 归一化到 [0, 1] 区间")
def minmax_scale(ctx):
    df = ctx.dataset.df.copy()
    cols = list(ctx.dataset.meta.get("numeric_cols", []))
    if not cols:
        raise ValueError("没有数值特征可归一化，请先执行【类别编码】")
    if df[cols].isna().any().any():
        raise ValueError("特征含缺失值，请先执行【缺失值填充】")

    scaler = MinMaxScaler()
    df[cols] = scaler.fit_transform(df[cols])
    ctx.artifacts["minmax_scaler"] = scaler
    ctx.dataset.df = df
    ctx.dataset.meta = refresh_meta(ctx.dataset.meta, df)
    return ResultObj(
        ok=True,
        message=f"归一化完成：{len(cols)} 个数值特征已缩放到 [0, 1]",
        data=df[cols].describe().round(3),
    )


@tool(
    "encode_categorical",
    "数据预处理",
    "把类别特征编码为数值：onehot（独热）或 label（标签编码）",
    [{"name": "method", "type": "choices", "default": "onehot", "choices": ["onehot", "label"],
      "desc": "onehot 产生哑变量；label 按类别顺序编号"}],
)
def encode_categorical(ctx, method: str = "onehot"):
    cols = list(ctx.dataset.meta.get("categorical_cols", []))
    if not cols:
        return ResultObj(ok=True, message="没有类别特征，无需编码")

    df = ctx.dataset.df.copy()
    if method == "onehot":
        df = pd.get_dummies(df, columns=cols)
        bool_cols = [c for c in df.columns if df[c].dtype == bool]
        if bool_cols:
            df[bool_cols] = df[bool_cols].astype(int)
        detail = f"已对 {len(cols)} 个类别列执行独热编码，新增 {len(df.columns) - len(ctx.dataset.df.columns) + len(cols)} 列"
    else:
        encoders = {}
        for col in cols:
            le = LabelEncoder()
            df[col] = le.fit_transform(df[col].astype(str))
            encoders[col] = [str(c) for c in le.classes_]
        ctx.artifacts["label_encoders"] = encoders
        detail = f"已对 {len(cols)} 个类别列执行标签编码"

    ctx.dataset.df = df
    ctx.dataset.meta = refresh_meta(ctx.dataset.meta, df)
    return ResultObj(
        ok=True, message=f"类别编码完成（{method}）：{detail}",
        log=[f"编码列：{cols}"], data=df.head(10),
    )


@tool(
    "split_data",
    "数据预处理",
    "按比例划分训练集与测试集（分类任务自动分层抽样）",
    [
        {"name": "test_size", "type": "float", "default": 0.2, "desc": "测试集比例"},
        {"name": "random_state", "type": "int", "default": 42, "desc": "随机种子"},
    ],
)
def split_data(ctx, test_size: float = 0.2, random_state: int = 42):
    X, y, feature_names, class_names, target = build_xy(ctx)
    stratify = y if _can_stratify(y) else None
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=test_size, random_state=random_state, stratify=stratify
    )
    ctx.artifacts.update({
        "X_train": X_train, "X_test": X_test, "y_train": y_train, "y_test": y_test,
        "feature_names": feature_names, "class_names": class_names, "target": target,
        "auto_split": False,
    })
    return ResultObj(
        ok=True,
        message=f"数据切分完成：训练集 {len(X_train)} 条 / 测试集 {len(X_test)} 条（test_size={test_size}）",
        data=pd.DataFrame({"集合": ["训练集", "测试集"], "样本数": [len(X_train), len(X_test)]}),
    )


@tool(
    "pca",
    "数据预处理",
    "主成分分析降维，生成 PC1..PCn 新特征（用于可视化或降维）",
    [{"name": "n_components", "type": "int", "default": 2, "desc": "保留主成分个数"}],
)
def pca(ctx, n_components: int = 2):
    df = ctx.dataset.df.copy()
    cols = list(ctx.dataset.meta.get("numeric_cols", []))
    if len(cols) < 2:
        raise ValueError("至少需要 2 个数值特征才能做 PCA")
    if df[cols].isna().any().any():
        raise ValueError("特征含缺失值，请先执行【缺失值填充】")

    k = max(1, min(int(n_components), len(cols)))
    model = PCA(n_components=k)
    comps = model.fit_transform(df[cols])
    new_cols = [f"PC{i + 1}" for i in range(k)]
    for i, col in enumerate(new_cols):
        df[col] = comps[:, i]

    ratio = float(model.explained_variance_ratio_.sum())
    ctx.artifacts["pca_model"] = model
    ctx.artifacts["pca_cols"] = new_cols
    ctx.dataset.df = df
    ctx.dataset.meta = refresh_meta(ctx.dataset.meta, df)
    return ResultObj(
        ok=True,
        message=f"PCA 降维完成：保留 {k} 个主成分，累计解释方差 {ratio:.2%}",
        data=pd.DataFrame({
            "主成分": new_cols,
            "解释方差比": [round(float(v), 4) for v in model.explained_variance_ratio_],
        }),
        metrics={"explained_variance": round(ratio, 4)},
    )
