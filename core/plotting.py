"""matplotlib 绘图基础设施：Agg 后端 + 中文排版 + 与界面一致的配色。"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
from cycler import cycler  # noqa: E402

# 与界面设计系统一致的图表配色（烛照：单色暖阶，不堆彩虹）
PALETTE = ["#C79A5C", "#E3C08A", "#A79A84", "#8B9A72", "#B0563D", "#8E6A3E", "#6E6555"]

plt.rcParams.update({
    "font.sans-serif": ["Microsoft YaHei", "SimHei", "DejaVu Sans"],
    "axes.unicode_minus": False,
    "axes.prop_cycle": cycler(color=PALETTE),
    "figure.facecolor": "#1E1A14",
    "axes.facecolor": "#1E1A14",
    "savefig.facecolor": "#1E1A14",
    "axes.edgecolor": "#3A3226",
    "axes.linewidth": 0.8,
    "axes.labelcolor": "#A79A84",
    "xtick.color": "#6E6555",
    "ytick.color": "#6E6555",
    "text.color": "#EFE7D7",
    "grid.color": "#2A241C",
    "grid.linewidth": 0.7,
    "axes.titlesize": 12,
    "axes.titleweight": "normal",
    "font.size": 9,
    "legend.frameon": False,
    "legend.labelcolor": "#A79A84",
})


def new_fig(width: float = 6.4, height: float = 4.0):
    fig, ax = plt.subplots(figsize=(width, height), dpi=110)
    return fig, ax
