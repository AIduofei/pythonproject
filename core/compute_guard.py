"""
算力守护：本机 CPU 已锁频，本地只做轻量计算。

1. 强制科学计算库使用单线程，避免线程争抢导致锁频 CPU 上更慢；
2. 限制可视化采样点数，避免大图拖垮渲染；
3. 大模型推理不在本地进行，统一走云端 OpenAI 兼容 API（见 agent/llm_client.py）。

本模块必须在导入 numpy / sklearn / matplotlib 之前导入。
"""
import os

for _key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_key, "1")

# 可视化最大采样点数（超过后随机抽样，保证锁频 CPU 上也能秒级出图）
MAX_PLOT_POINTS = 1200
