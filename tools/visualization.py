"""可视化工具：散点图、直方图、相关系数热力图、混淆矩阵、类别分布。

职责：把当前数据集或上下文里的评估结果画成 matplotlib 图，通过 ResultObj.figures 交给
pipeline 落盘，再由界面与运行档案展示。
设计原因：所有散点都按 compute_guard.MAX_PLOT_POINTS 采样——本机 CPU 锁频且单线程，
上万点会把出图从毫秒级拖到秒级，而视觉效果并不会更好；固定随机种子保证同参数出同一张图。
契约：上游须先有数据（散点/直方图/相关/分布读 ctx.dataset.df，混淆矩阵读 evaluation 写入的
artifacts["confusion_matrix"]）；产出 figures 列表，由 run_record 存成
runs/<run_id>/stepX_figY.png 并写进 record.json，看板与导出只读档案里的图片路径。
"""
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
# 类别数超过图例可读上限时改用它做连续配色，颜色与界面主题同源，风格不会打架
SERIES_MAP = ListedColormap(PALETTE)


def _sample(df: pd.DataFrame) -> pd.DataFrame:
    """超过点数上限时随机抽样，保证锁频单线程下也能秒级出图。"""
    if len(df) <= compute_guard.MAX_PLOT_POINTS:
        return df
    # random_state 固定：同一份数据每次抽到同一批点，图与图之间才有可比性
    return df.sample(compute_guard.MAX_PLOT_POINTS, random_state=0)


# 散点图：挑两个数值特征画点，可按目标列或簇编号着色，是观察类别可分性的第一张图。
# x/y/color_by 默认留空并自动挑选，是为了让智能体"只想看一眼"时不必先查列名。
# 位置：需要至少两个数值特征（编码之后），聚类产生的 cluster 列与目标列会自动成为着色候选。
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
    # 两轴撞列会让所有点落在一条对角线上，自动换一个不同的特征
    if x == y:
        y = next((c for c in pool if c != x), y)

    color = color_by
    if not color:
        cluster_col = meta.get("cluster_col", "cluster")
        target = meta.get("target_col")
        # 优先用簇列（有聚类结果时它的语义最直接），其次回退到目标列
        if cluster_col in df.columns:
            color = cluster_col
        elif target in df.columns:
            color = target

    # 先把全表抽到上限内再画：抽样只做一次，横轴、纵轴与着色列保持同一批样本
    plot_df = _sample(df)
    fig, ax = new_fig()
    if color and color in plot_df.columns:
        cats = plot_df[color].astype(str)
        try:
            # 数值型类别按数值排序，避免 "10" 排在 "9" 前面的字典序错觉
            uniques = sorted(set(cats), key=lambda v: float(v))
        except ValueError:
            # 文本类别退化为字典序，至少保证图例顺序稳定可复现
            uniques = sorted(set(cats))
        legend_title = "簇" if color == meta.get("cluster_col", "cluster") else color
        # 类别少时逐类画点并出图例；太多则改用连续色阶，避免图例挤满画布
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


# 直方图：看单个数值特征的分布形状（偏斜、双峰、离群），bins 默认 20 是信息量与可读性的折中。
# col 留空自动取第一个数值特征，让"随手看分布"也能一次成功。
# 位置：任何阶段都可执行，它只读数据、不改变数据集。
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
    # 先 dropna 再画：直方图不需要补齐缺失，NaN 留在数组里只会让 matplotlib 白算一遍
    # bins 下限取 5：分箱太少时分布形状完全看不出来，顺手兜住非法小值
    ax.hist(df[col].dropna(), bins=max(5, int(bins)), color="#2E75B6", edgecolor="white")
    ax.set_xlabel(col)
    ax.set_ylabel("频数")
    ax.set_title(f"{col} 分布直方图")
    fig.tight_layout()
    return ResultObj(ok=True, message=f"直方图已生成：{col}，分箱 {bins}", figures=[fig])


# 相关系数热力图：看数值特征之间的线性相关强度，用来发现冗余特征或强共线的组合。
# max_features 默认 15：特征再多标签会挤成一团，且渲染成本随列数平方增长。
# 位置：编码之后执行，类别特征已转成数值列，才能一起纳入相关分析。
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
    # 只取前 N 个特征：矩阵规模按平方增长，超过十几列标签就读不清了
    used = cols[: max(2, int(max_features))]
    corr = df[used].corr().to_numpy()

    fig, ax = new_fig(7.0, 5.6)
    im = ax.imshow(corr, cmap=DIVERGING_MAP, vmin=-1, vmax=1)
    ax.set_xticks(range(len(used)))
    ax.set_yticks(range(len(used)))
    ax.set_xticklabels(used, rotation=60, ha="right", fontsize=7)
    ax.set_yticklabels(used, fontsize=7)
    # 特征少时把数值写进格子；多了会糊成一片，只在色阶上体现强弱
    if len(used) <= 10:
        for i in range(len(used)):
            for j in range(len(used)):
                ax.text(j, i, f"{corr[i, j]:.2f}", ha="center", va="center", fontsize=6,
                        color="white" if abs(corr[i, j]) > 0.6 else "black")
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    ax.set_title(f"相关系数热力图（前 {len(used)} 个数值特征）")
    fig.tight_layout()
    return ResultObj(ok=True, message=f"相关系数热力图已生成，纳入 {len(used)} 个特征", figures=[fig])


# 混淆矩阵热力图：把评估阶段存下的混淆矩阵画成方阵，直观看出错分集中在哪些类别之间。
# 无参数，因为它完全由 artifacts 决定；先确认矩阵存在再画，避免输出一张空图。
# 位置：必须在 evaluate 之后，依赖 artifacts["confusion_matrix"]。
@tool("plot_confusion", "可视化", "绘制混淆矩阵热力图（需先执行评估工具）")
def plot_confusion(ctx):
    cm = ctx.artifacts.get("confusion_matrix")
    if cm is None:
        raise ValueError("上下文中没有混淆矩阵，请先执行【评估】工具")
    cm = np.asarray(cm)
    # 类名缺失时用序号兜底，保证标注数量与矩阵维度一致
    class_names = ctx.artifacts.get("class_names") or [str(i) for i in range(cm.shape[0])]

    fig, ax = new_fig(5.6, 4.8)
    im = ax.imshow(cm, cmap=CANDLE_MAP)
    ax.set_xticks(range(len(class_names)))
    ax.set_yticks(range(len(class_names)))
    ax.set_xticklabels(class_names, rotation=45, ha="right", fontsize=8)
    ax.set_yticklabels(class_names, fontsize=8)
    # 全 0 矩阵时用 1 兜底，避免下面的阈值比较出现除零或恒真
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


# 类别分布图：看目标列里各类别的样本数，是判断是否需要分层抽样、是否类别不均衡的第一步。
# 无参数，直接读目标列；计数表同时放进 data，界面既能看图也能看数。
# 位置：对数据只读，训练前后任意时刻都可执行。
@tool("plot_class_distribution", "可视化", "绘制目标列的类别分布柱状图")
def plot_class_distribution(ctx):
    df = ctx.dataset.df
    target = ctx.dataset.meta.get("target_col")
    if not target or target not in df.columns:
        raise ValueError("未设置目标列，无法绘制类别分布")

    # 统一按字符串统计，避免数值标签与文本标签在同一张图里混出两种刻度
    counts = df[target].astype(str).value_counts()
    fig, ax = new_fig()
    ax.bar(counts.index, counts.values, color="#2E75B6")
    ax.set_xlabel(target)
    ax.set_ylabel("样本数")
    ax.set_title(f"{target} 类别分布")
    # 柱顶标数：类别不多时不必靠高度去精确比较
    for i, v in enumerate(counts.values):
        ax.text(i, v, str(v), ha="center", va="bottom", fontsize=8)
    fig.tight_layout()
    return ResultObj(
        ok=True,
        message=f"类别分布图已生成：{len(counts)} 个类别",
        figures=[fig],
        data=pd.DataFrame({"类别": counts.index, "样本数": counts.values}),
    )
