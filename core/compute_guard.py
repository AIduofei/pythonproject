"""算力护栏：在科学计算库导入之前锁定单线程，并给出绘图采样点数上限。

本机 CPU 已锁频，多线程只会加剧线程争抢、反而更慢，所以把 BLAS/OpenMP 线程数固定为 1；
大模型推理不在本地做，统一走云端 OpenAI 兼容 API（见 agent/llm_client.py），本地只留轻量计算。
线程数环境变量只在库导入时被读取一次，因此本模块必须先于 numpy / sklearn / matplotlib 导入。

契约：对外导出 MAX_PLOT_POINTS，供 core/plotting 与绘图类工具限制采样规模；
本模块只写进程环境变量、不碰业务数据，除 os 外不依赖任何模块。
"""
import os

# 用 setdefault 而非直接赋值：外部 shell 或 CI 已显式指定的线程数会被尊重，
# 只在未设置时落默认值 1，避免护栏反过来覆盖掉有意的调优。
for _key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_key, "1")

# 可视化最大采样点数（超过后随机抽样，保证锁频 CPU 上也能秒级出图）
MAX_PLOT_POINTS = 1200
