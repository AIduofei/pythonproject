"""可视化工具：散点图、直方图、相关系数热力图、混淆矩阵、类别分布。"""
from __future__ import annotations

import numpy as np
import pandas as pd

from core import compute_guard
from core.contracts import ResultObj
from core.plotting import PALETTE, new_fig
from tools.registry import tool

from matplotlib.colors import LinearSegmentedColormap, ListedColormap

# 与界面同源的图表色阶：暗场 → 暖灰 → 烛光
CANDLE_MAP = LinearSegmentedColormap.from_list(
    "candle", ["#241F18", "#6E6555", "#C79A5C", "#E3C08A"]
)
DIVERGING_MAP = LinearSegmentedColormap.from_list(
    "candle_div",
    [
        (0.00, "#4E6B4C"),   # -1 深橄榄
        (0.35, "#2A241C"),
        (0.50, "#1E1A14"),   # 0 暗场
        (0.62, "#8E6A3E"),
        (0.82, "#C79A5C"),
        (1.00, "#EFD9B0"),   # +1 最亮
    ],
)
SERIES_MAP = ListedColormap(PALETTE)


def _sample(df: pd.DataFrame) -> pd.DataFrame:
    if len(df) <= compute_guard.MAX_PLOT_POINTS:
        return df
    return df.sample(compute_guard.MAX_PLOT_POINTS, random_state=0)


@tool(
    "plot_scatter",
    "可视化",
    "绘制两特征散点图，可按目标列或聚类簇着色",
    [
        {"name": "x_col", "type": "str", "default": "", "desc": "横轴列名，留空自动选第一个数值特征"},
        {"name": "y_col", "type": "str", "default": "", "desc": "纵轴列名，留空自动选第二个数值特征"},
        {"name": "color_by", "type": "str", "default": "", "desc": "着色列名，留空自动用目标列或 cluster"},
    ],
)
def plot_scatter(ctx, x_col: str = "", y_col: str = "", color_by: str = ""):
    df = ctx.dataset.df
    meta = ctx.dataset.meta
    pool = [c for c in meta.get("numeric_cols", []) if c in df.columns]
    if len(pool) < 2:
        raise ValueError("至少需要两个数值特征才能绘制散点图")

    x = x_col if x_col in df.columns else pool[0]
    y = y_col if y_col in df.columns else pool[1]
    if x == y:
        y = next((c for c in pool if c != x), y)

    color = color_by
    if not color:
        cluster_col = meta.get("cluster_col", "cluster")
        target = meta.get("target_col")
        if cluster_col in df.columns:
            color = cluster_col
        elif target in df.columns:
            color = target

    plot_df = _sample(df)
    fig, ax = new_fig()
    if color and color in plot_df.columns:
        cats = plot_df[color].astype(str)
        try:
            uniques = sorted(set(cats), key=lambda v: float(v))
        except ValueError:
            uniques = sorted(set(cats))
        legend_title = "簇" if color == meta.get("cluster_col", "cluster") else color
        if len(uniques) <= 12:
            for u in uniques:
                sub = plot_df[cats == u]
                ax.scatter(sub[x], sub[y], s=22, alpha=0.8, label=u)
            ax.legend(fontsize=8, loc="best", title=legend_title)
        else:
            codes = pd.factorize(cats)[0]
            ax.scatter(plot_df[x], plot_df[y], c=codes, cmap=SERIES_MAP, s=22)
    else:
        ax.scatter(plot_df[x], plot_df[y], s=22, alpha=0.8, color="#2E75B6")

    ax.set_xlabel(x)
    ax.set_ylabel(y)
    ax.set_title(f"{x} 与 {y} 散点图")
    fig.tight_layout()
    return ResultObj(
        ok=True,
        message=f"散点图已生成：{len(plot_df)} 个点，着色列={color or '无'}",
        figures=[fig],
    )


@tool(
    "plot_histogram",
    "可视化",
    "绘制某个数值特征的直方图",
    [
        {"name": "col", "type": "str", "default": "", "desc": "列名，留空自动选第一个数值特征"},
        {"name": "bins", "type": "int", "default": 20, "desc": "分箱数"},
    ],
)
def plot_histogram(ctx, col: str = "", bins: int = 20):
    df = ctx.dataset.df
    pool = list(ctx.dataset.meta.get("numeric_cols", []))
    if not pool:
        raise ValueError("没有数值特征可绘制直方图")
    col = col if col in df.columns else pool[0]

    fig, ax = new_fig()
    ax.hist(df[col].dropna(), bins=max(5, int(bins)), color="#2E75B6", edgecolor="white")
    ax.set_xlabel(col)
    ax.set_ylabel("频数")
    ax.set_title(f"{col} 分布直方图")
    fig.tight_layout()
    return ResultObj(ok=True, message=f"直方图已生成：{col}，分箱 {bins}", figures=[fig])


@tool(
    "plot_correlation",
    "可视化",
    "绘制数值特征相关系数热力图",
    [{"name": "max_features", "type": "int", "default": 15, "desc": "最多纳入的特征数"}],
)
def plot_correlation(ctx, max_features: int = 15):
    df = ctx.dataset.df
    cols = list(ctx.dataset.meta.get("numeric_cols", []))
    if len(cols) < 2:
        raise ValueError("至少需要两个数值特征才能计算相关系数")
    used = cols[: max(2, int(max_features))]
    corr = df[used].corr().to_numpy()

    fig, ax = new_fig(7.0, 5.6)
    im = ax.imshow(corr, cmap=DIVERGING_MAP, vmin=-1, vmax=1)
    ax.set_xticks(range(len(used)))
    ax.set_yticks(range(len(used)))
    ax.set_xticklabels(used, rotation=60, ha="right", fontsize=7)
    ax.set_yticklabels(used, fontsize=7)
    if len(used) <= 10:
        for i in range(len(used)):
            for j in range(len(used)):
                ax.text(j, i, f"{corr[i, j]:.2f}", ha="center", va="center", fontsize=6,
                        color="white" if abs(corr[i, j]) > 0.6 else "black")
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    ax.set_title(f"相关系数热力图（前 {len(used)} 个数值特征）")
    fig.tight_layout()
    return ResultObj(ok=True, message=f"相关系数热力图已生成，纳入 {len(used)} 个特征", figures=[fig])


@tool("plot_confusion", "可视化", "绘制混淆矩阵热力图（需先执行评估工具）")
def plot_confusion(ctx):
    cm = ctx.artifacts.get("confusion_matrix")
    if cm is None:
        raise ValueError("上下文中没有混淆矩阵，请先执行【评估】工具")
    cm = np.asarray(cm)
    class_names = ctx.artifacts.get("class_names") or [str(i) for i in range(cm.shape[0])]

    fig, ax = new_fig(5.6, 4.8)
    im = ax.imshow(cm, cmap=CANDLE_MAP)
    ax.set_xticks(range(len(class_names)))
    ax.set_yticks(range(len(class_names)))
    ax.set_xticklabels(class_names, rotation=45, ha="right", fontsize=8)
    ax.set_yticklabels(class_names, fontsize=8)
    peak = cm.max() or 1
    for i in range(cm.shape[0]):
        for j in range(cm.shape[1]):
            # 亮格用深字，暗格用暖白字，避免白底黑字在暗场里扎眼
            dark_text = cm[i, j] > peak * 0.62
            ax.text(j, i, str(int(cm[i, j])), ha="center", va="center", fontsize=8.5,
                    color="#1A1408" if dark_text else "#EFE7D7")
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    ax.set_xlabel("预测类别")
    ax.set_ylabel("真实类别")
    ax.set_title("混淆矩阵")
    fig.tight_layout()
    return ResultObj(ok=True, message="混淆矩阵热力图已生成", figures=[fig])


@tool("plot_class_distribution", "可视化", "绘制目标列的类别分布柱状图")
def plot_class_distribution(ctx):
    df = ctx.dataset.df
    target = ctx.dataset.meta.get("target_col")
    if not target or target not in df.columns:
        raise ValueError("未设置目标列，无法绘制类别分布")

    counts = df[target].astype(str).value_counts()
    fig, ax = new_fig()
    ax.bar(counts.index, counts.values, color="#2E75B6")
    ax.set_xlabel(target)
    ax.set_ylabel("样本数")
    ax.set_title(f"{target} 类别分布")
    for i, v in enumerate(counts.values):
        ax.text(i, v, str(v), ha="center", va="bottom", fontsize=8)
    fig.tight_layout()
    return ResultObj(
        ok=True,
        message=f"类别分布图已生成：{len(counts)} 个类别",
        figures=[fig],
        data=pd.DataFrame({"类别": counts.index, "样本数": counts.values}),
    )
