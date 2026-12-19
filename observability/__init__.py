"""可观测层：运行档案与回放。

职责：把 observability 子模块收敛成一个包门面，对外只暴露档案读写与路径解析的 API。
设计原因：UI 与 pipeline 只需从本包导入，不必了解 runs/ 的目录结构；
导出（export）故意不在这里重导出，避免一导入本包就被迫拉起打包相关依赖。
契约：pipeline.engine 用 new_run_id / finalize_run / update_run_summary 建档与补解读；
首页、回放页、结果页用 list_runs / load_run / figure_abs_path 读档与取图。
"""
from observability.run_record import (
    figure_abs_path, finalize_run, list_runs, load_run, new_run_id, update_run_summary,
)

__all__ = [
    "figure_abs_path", "finalize_run", "list_runs", "load_run", "new_run_id",
    "update_run_summary",
]
