"""项目路径常量。所有运行产物都落在项目目录内，便于白盒检查。"""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data" / "datasets"
LOG_DIR = BASE_DIR / "logs"
RUN_DIR = BASE_DIR / "runs"

for _d in (DATA_DIR, LOG_DIR, RUN_DIR):
    _d.mkdir(parents=True, exist_ok=True)
