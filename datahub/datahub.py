"""数据集仓：sklearn 内置数据集入库 + CSV 上传 + 元数据登记 + 调用。

存储结构（纯文件，零数据库依赖，天然白盒）：
    data/datasets/<name>/data.csv
    data/datasets/<name>/meta.json
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

from core.contracts import DatasetObj, refresh_meta
from core.paths import DATA_DIR

# loader 只存 sklearn 里的函数名：真正的 sklearn 导入推迟到首次入库时，
# 让启动路径只依赖 pandas + 标准库。
BUILTIN = {
    "iris": {
        "display": "鸢尾花 Iris",
        "loader": "load_iris",
        "description": "150 条样本，4 个花萼/花瓣尺寸特征，3 类鸢尾花",
    },
    "wine": {
        "display": "葡萄酒 Wine",
        "loader": "load_wine",
        "description": "178 条样本，13 个化学成分特征，3 类葡萄酒",
    },
    "breast_cancer": {
        "display": "乳腺癌 Breast Cancer",
        "loader": "load_breast_cancer",
        "description": "569 条样本，30 个细胞核特征，良/恶性二分类",
    },
    "digits": {
        "display": "手写数字 Digits",
        "loader": "load_digits",
        "description": "1797 条样本，64 维像素特征，10 类手写数字",
    },
}

BUILTIN_ORDER = ["iris", "wine", "breast_cancer", "digits"]


def display_name(name: str) -> str:
    return BUILTIN.get(name, {}).get("display", name)


def _slug(name: str) -> str:
    name = Path(name).stem.strip().lower()
    name = re.sub(r"[^a-z0-9_\-]+", "_", name)
    name = re.sub(r"_+", "_", name).strip("_")
    return name or "dataset"


def _dir(name: str) -> Path:
    return DATA_DIR / name


def save_dataset(name: str, df: pd.DataFrame, meta: Dict) -> Dict:
    d = _dir(name)
    d.mkdir(parents=True, exist_ok=True)
    df.to_csv(d / "data.csv", index=False, encoding="utf-8-sig")
    meta = dict(meta)
    meta["name"] = name
    meta["display"] = meta.get("display") or display_name(name)
    meta["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(d / "meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    return meta


def load_builtin(name: str) -> Dict:
    """载入 sklearn 内置数据集并落盘。"""
    if name not in BUILTIN:
        raise ValueError(f"不支持的内置数据集：{name}")
    from sklearn import datasets as sk_datasets

    spec = BUILTIN[name]
    bunch = getattr(sk_datasets, spec["loader"])()
    feature_names = [str(c) for c in bunch.feature_names]
    df = pd.DataFrame(bunch.data, columns=feature_names)
    df["target"] = bunch.target

    target_names = [str(x) for x in getattr(bunch, "target_names", [])]
    meta = {
        "name": name,
        "display": spec["display"],
        "source": "sklearn",
        "description": spec["description"],
        "target_col": "target",
        "target_names": target_names,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    meta = refresh_meta(meta, df)
    return save_dataset(name, df, meta)


def ensure_seed() -> None:
    """首次启动时把四个内置数据集自动入库，满足“数据库中的数据集”演示要求。"""
    for name in BUILTIN_ORDER:
        if not (_dir(name) / "meta.json").exists():
            load_builtin(name)


def list_datasets() -> List[Dict]:
    metas = []
    if not DATA_DIR.exists():
        return metas
    for d in sorted(DATA_DIR.iterdir()):
        meta_file = d / "meta.json"
        if d.is_dir() and meta_file.exists():
            try:
                with open(meta_file, "r", encoding="utf-8") as f:
                    metas.append(json.load(f))
            except (json.JSONDecodeError, OSError):
                continue
    return metas


def get_dataset(name: str) -> DatasetObj:
    """从仓中读取数据集，返回统一 DatasetObj。"""
    d = _dir(name)
    meta_file = d / "meta.json"
    data_file = d / "data.csv"
    if not meta_file.exists() or not data_file.exists():
        raise FileNotFoundError(f"数据集不存在：{name}")
    df = pd.read_csv(data_file)
    with open(meta_file, "r", encoding="utf-8") as f:
        meta = json.load(f)
    meta = refresh_meta(meta, df)
    return DatasetObj(df=df, meta=meta)


def import_csv(filename: str, raw_bytes: bytes, target_col: Optional[str] = None) -> Dict:
    """导入用户 CSV：自动编码兜底、列名规范化、元数据登记、重名自动加后缀。"""
    import io

    last_err = None
    df = None
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            df = pd.read_csv(io.BytesIO(raw_bytes), encoding=enc)
            break
        except Exception as e:  # noqa: BLE001
            last_err = e
    if df is None:
        raise ValueError(f"CSV 解析失败：{last_err}")
    if df.empty:
        raise ValueError("CSV 内容为空")

    df.columns = [str(c).strip() for c in df.columns]
    base = _slug(filename)
    name = base
    i = 2
    while _dir(name).exists():
        name = f"{base}_{i}"
        i += 1

    meta = {
        "name": name,
        "display": Path(filename).stem,
        "source": "csv",
        "description": f"用户上传：{filename}",
        "target_col": target_col if target_col in df.columns else None,
        "target_names": [],
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    meta = refresh_meta(meta, df)
    return save_dataset(name, df, meta)


def set_target(name: str, target_col: Optional[str]) -> Dict:
    """设置/清除数据集的目标列（分类、聚类评估依赖它）。"""
    ds = get_dataset(name)
    if target_col and target_col not in ds.df.columns:
        raise ValueError(f"列不存在：{target_col}")
    meta = dict(ds.meta)
    meta["target_col"] = target_col
    meta = refresh_meta(meta, ds.df)
    return save_dataset(name, ds.df, meta)


def delete_dataset(name: str) -> None:
    d = _dir(name)
    if not d.exists():
        raise FileNotFoundError(f"数据集不存在：{name}")
    for p in sorted(d.rglob("*"), reverse=True):
        if p.is_file():
            p.unlink()
        elif p.is_dir():
            p.rmdir()
    d.rmdir()
