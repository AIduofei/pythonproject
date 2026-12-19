"""数据预处理工具：缺失值填充、标准化、归一化、类别编码、数据切分、PCA 降维。

职责：把原始表格一步步整理成分类 / 聚类工具可直接消费的形态（无缺失、全数值、可缩放）。
设计原因：每一步拆成独立原子工具且只改 ctx.dataset，用户与智能体都能在手册页单步执行、
在白盒日志里看到"哪一列被填成了多少"，出问题可回退上一步，而不是一个大函数黑箱到底。
契约：由 pipeline.engine 或 agent 按序调用；每个工具返回 ResultObj（data 供界面预览、
log 进运行档案、metrics 供看板汇总），数据本身原地替换 ctx.dataset.df 并刷新 meta。
依赖顺序：fill_missing → encode_categorical → split_data → train_*；缩放类可在切分前后按需执行。
"""
from __future__ import annotations

import pandas as pd
from sklearn.decomposition import PCA
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder, MinMaxScaler, StandardScaler

from core.contracts import ResultObj, refresh_meta
from tools.common import _can_stratify, build_xy
from tools.registry import tool


# 缺失值填充：数值列按均值 / 中位数补齐、类别列按众数补齐，并剔除目标列缺失的行。
# 默认 mean 因为它对连续特征最稳；中位数留给分布明显偏斜的数据，作为可选项暴露给用户。
# 位于流程最前：后续编码与训练都不接受 NaN，目标缺失的行留着只会污染标签。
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

    # 先剔除目标缺失行：没有标签的样本无法训练，随手填一个假标签会直接污染监督信号
    if target and target in df.columns:
        df = df[df[target].notna()]

    filled = {}
    for col in df.columns:
        # 只处理真有缺失的列，避免无谓地整表重写
        if not df[col].isna().any():
            continue
        if pd.api.types.is_numeric_dtype(df[col]):
            # 数值列用统计量填充，保留原有量纲，不影响后续标准化 / 归一化
            value = df[col].mean() if strategy == "mean" else df[col].median()
            df[col] = df[col].fillna(value)
            filled[col] = round(float(value), 4)
        else:
            # 类别列取众数；整列全空时 mode 为空，只能跳过并留给用户决定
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


# Z-Score 标准化：把数值特征转成均值 0、方差 1，避免量纲大的特征主导距离类模型。
# 不自动执行而是单独成工具，因为树模型不需要缩放，多这一步会平白改变用户看到的数据视图。
# 必须在 fill_missing 之后：scaler 遇到 NaN 会静默产出 NaN。
@tool("standardize", "数据预处理", "对数值特征做 Z-Score 标准化（均值 0，方差 1）")
def standardize(ctx):
    df = ctx.dataset.df.copy()
    cols = list(ctx.dataset.meta.get("numeric_cols", []))
    if not cols:
        raise ValueError("没有数值特征可标准化，请先执行【类别编码】")
    # sklearn 的 scaler 不会对 NaN 报错，而是把该位置继续留成 NaN，因此必须在入口拦下
    if df[cols].isna().any().any():
        raise ValueError("特征含缺失值，请先执行【缺失值填充】")

    scaler = StandardScaler()
    df[cols] = scaler.fit_transform(df[cols])
    # 保留 scaler 便于回答"某一列被换算成了多少 Z 分"，也是可解释性的一部分
    ctx.artifacts["scaler"] = scaler
    ctx.dataset.df = df
    # 缩放后 int 列会变成 float，meta 里的 dtypes / numeric_cols 需要按新表重算
    ctx.dataset.meta = refresh_meta(ctx.dataset.meta, df)
    return ResultObj(
        ok=True,
        message=f"标准化完成：{len(cols)} 个数值特征已转换为 Z 分数",
        data=df[cols].describe().round(3),
    )


# Min-Max 归一化：把数值特征线性压到 [0, 1]，保留原始分布形状，适合对绝对区间敏感的模型。
# 与标准化并列成两个工具而不是合成一个带枚举参数的开关：工具名本身就是语义，
# 智能体不必再去理解一个额外的枚举值，出错概率更低。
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
    # 与标准化分开存键：同一份数据先后跑过两种缩放时，能追溯最终生效的是哪一个
    ctx.artifacts["minmax_scaler"] = scaler
    ctx.dataset.df = df
    ctx.dataset.meta = refresh_meta(ctx.dataset.meta, df)
    return ResultObj(
        ok=True,
        message=f"归一化完成：{len(cols)} 个数值特征已缩放到 [0, 1]",
        data=df[cols].describe().round(3),
    )


# 类别编码：把字符串特征转成数值，onehot 生成哑变量、label 按类别字典序编号。
# 默认 onehot 因为多数分类器不接受"1 比 2 小"这层虚假顺序；label 留给高基数或树模型场景。
# 必须在 build_xy 之前执行：特征矩阵只认 numeric_cols，未编码的列会让训练直接失败。
@tool(
    "encode_categorical",
    "数据预处理",
    "把类别特征编码为数值：onehot（独热）或 label（标签编码）",
    [{"name": "method", "type": "choices", "default": "onehot", "choices": ["onehot", "label"],
      "desc": "onehot 产生哑变量；label 按类别顺序编号"}],
)
def encode_categorical(ctx, method: str = "onehot"):
    cols = list(ctx.dataset.meta.get("categorical_cols", []))
    # 没有类别列时直接返回成功，"顺手点一下"不该中断整条流程
    if not cols:
        return ResultObj(ok=True, message="没有类别特征，无需编码")

    df = ctx.dataset.df.copy()
    if method == "onehot":
        df = pd.get_dummies(df, columns=cols)
        # get_dummies 默认产出 bool 列，显式转成 int，免得下游把它判成非数值特征
        bool_cols = [c for c in df.columns if df[c].dtype == bool]
        if bool_cols:
            df[bool_cols] = df[bool_cols].astype(int)
        detail = f"已对 {len(cols)} 个类别列执行独热编码，新增 {len(df.columns) - len(ctx.dataset.df.columns) + len(cols)} 列"
    else:
        encoders = {}
        # label 编码逐列各自拟合，映射表留存后可以把预测结果翻译回原始类别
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


# 数据切分：按 test_size 把当前数据集切成训练 / 测试两份，分类任务自动分层抽样。
# 默认 0.2 / 42 是分类任务的常见起点，固定种子保证同参数同结果，便于复现与横向对比。
# 必须早于 train_* 系列：切分结果写进 artifacts，训练工具据此决定复用还是自动重新切分。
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
    # 类别样本过少时强分层会让 sklearn 抛错，这里用 _can_stratify 兜底降级为普通随机切分
    stratify = y if _can_stratify(y) else None
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=test_size, random_state=random_state, stratify=stratify
    )
    # auto_split=False 表示这是用户显式切分，训练工具的结果消息就不会再提示"已自动切分"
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


# PCA 降维：把数值特征投影到前 k 个主成分，生成 PC1..PCk 新列，便于二维可视化或压维。
# 默认 2 个主成分对应最常见的用途（投影到平面画散点），k 会被夹取到特征数以内。
# 新列会进入 numeric_cols，因此其后可直接做聚类或画散点。
@tool(
    "pca",
    "数据预处理",
    "主成分分析降维，生成 PC1..PCn 新特征（用于可视化或降维）",
    [{"name": "n_components", "type": "int", "default": 2, "desc": "保留主成分个数"}],
)
def pca(ctx, n_components: int = 2):
    df = ctx.dataset.df.copy()
    cols = list(ctx.dataset.meta.get("numeric_cols", []))
    # 单列做 PCA 只会得到自己，降维没有意义，所以至少要求 2 列
    if len(cols) < 2:
        raise ValueError("至少需要 2 个数值特征才能做 PCA")
    if df[cols].isna().any().any():
        raise ValueError("特征含缺失值，请先执行【缺失值填充】")

    # 夹取 k：k 大于特征数时 PCA 会直接报错，这里自动收敛到可用的最大值
    k = max(1, min(int(n_components), len(cols)))
    model = PCA(n_components=k)
    comps = model.fit_transform(df[cols])
    new_cols = [f"PC{i + 1}" for i in range(k)]
    # 主成分作为普通新列追加，而不是替换原特征，用户的原始视图不被破坏
    for i, col in enumerate(new_cols):
        df[col] = comps[:, i]

    # 累计解释方差给界面一句"保留了多少信息"的判断依据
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
