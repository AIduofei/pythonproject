"""项目路径常量：数据集仓、日志、运行档案三类产物的唯一来源。

产物全部落在项目目录内而不是用户目录或临时目录，整个工作台因此可以随项目一起拷贝、
删除与检查，天然满足"纯文件存储、零数据库、白盒可查"的约束。

契约：datahub 用 DATA_DIR，events 用 LOG_DIR，observability 用 RUN_DIR；
其他模块不自行拼接路径，一律从这里导入，避免出现两套目录口径。
"""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data" / "datasets"
LOG_DIR = BASE_DIR / "logs"
RUN_DIR = BASE_DIR / "runs"

# 导入时即建目录：上游（事件流、运行档案）可以放心直接写入，不必各自重复判断是否存在。
for _d in (DATA_DIR, LOG_DIR, RUN_DIR):
    _d.mkdir(parents=True, exist_ok=True)
