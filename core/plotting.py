"""matplotlib 绘图基础设施：Agg 后端 + 中文排版 + 与界面一致的配色。

用 Agg 是因为 Streamlit 是无头服务，不切后端时 matplotlib 会去探测本机显示环境，
轻则变慢、重则报错；后端必须在导入 pyplot 之前切，导入后再设就不生效了。
字体与 rcParams 在这里一次性收口，各工具的图因此主题统一，不必每处重复传样式。

契约：tools 里的绘图函数统一用 new_fig 取 (fig, ax)，采样点数上限取自
core.compute_guard.MAX_PLOT_POINTS；本模块不读写任何业务数据文件。
"""
from __future__ import annotations

import matplotlib

# 必须在导入 pyplot 之前指定后端，pyplot 在导入时就完成后端绑定。
matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
from cycler import cycler  # noqa: E402

# 与界面设计系统一致的图表配色（烛照：单色暖阶，不堆彩虹）
PALETTE = ["#C79A5C", "#E3C08A", "#A79A84", "#8B9A72", "#B0563D", "#8E6A3E", "#6E6555"]

plt.rcParams.update({
    # 字体按"系统装了哪个就用哪个"的顺序回退，缺字体时退到 DejaVu Sans，至少不出方块乱码。
    "font.sans-serif": ["Microsoft YaHei", "SimHei", "DejaVu Sans"],
    # 负号交给 ASCII 连字符渲染，避免中文字体下负号缺失。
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
    """新建一张 (fig, ax) 画布，尺寸与 dpi 在此收口，保证各工具出图比例一致。"""
    fig, ax = plt.subplots(figsize=(width, height), dpi=110)
    return fig, ax
