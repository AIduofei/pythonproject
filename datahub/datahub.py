"""数据集仓：sklearn 内置数据集入库 + CSV 上传 + 元数据登记 + 调用。

用 CSV + meta.json 而不是数据库：CSV 是最通用的数据载体，任何工具都能直接打开核对；
元数据单独存成可读 JSON，省掉建库、迁移与连接配置，同时满足"纯文件存储、零数据库"的约束，
数据集出问题时用记事本就能看清里面有什么。

存储结构：
    data/datasets/<name>/data.csv
    data/datasets/<name>/meta.json

契约：对外交付统一 DatasetObj（df + meta），meta 口径由 core.contracts.refresh_meta 刷新，
目录统一取自 core.paths.DATA_DIR，上层不感知具体文件布局。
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
    """取展示名：内置数据集用中文名，其他（用户上传）回退为原始 name。"""
    return BUILTIN.get(name, {}).get("display", name)


def _slug(name: str) -> str:
    """把名称规范成安全的目录名（小写，仅保留字母数字下划线短横），无有效字符时回退 dataset。"""
    name = Path(name).stem.strip().lower()
    name = re.sub(r"[^a-z0-9_\-]+", "_", name)
    name = re.sub(r"_+", "_", name).strip("_")
    return name or "dataset"


def _dir(name: str) -> Path:
    """数据集目录：DATA_DIR/<name>，入参应已由 _slug 规范化。"""
    return DATA_DIR / name


def save_dataset(name: str, df: pd.DataFrame, meta: Dict) -> Dict:
    """把数据与元数据写入 <name>/ 目录，返回补齐 name / display / updated_at 后的元数据。

    CSV 用 utf-8-sig 落盘，让 Excel 双击打开时中文表头不乱码。
    """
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
    """载入 sklearn 内置数据集并落盘。

    这里才真正导入 sklearn：首屏只走 pandas + 标准库，启动速度不受科学计算包影响。
    """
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
    """列出仓中所有数据集的元数据；跳过损坏或缺失的 meta.json，单个坏文件不影响整表。"""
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
    """从仓中读取数据集，返回统一 DatasetObj。

    读盘后再刷新一次 meta：外部若手改过 CSV，界面上的行列数与缺失率仍然准确。
    """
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
    # 依次尝试常见编码：Windows 导出的中文 CSV 多为 gbk，先试 utf-8 系可覆盖大多数情况。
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
    # 重名自动加 _2/_3… 后缀，避免覆盖用户之前导入的同名数据集。
    while _dir(name).exists():
        name = f"{base}_{i}"
        i += 1

    meta = {
        "name": name,
        "display": Path(filename).stem,
        "source": "csv",
        "description": f"用户上传：{filename}",
        # 指定的目标列不存在时降级为 None，先让数据入库，再由 set_target 手动指定。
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
    """删除数据集目录及其全部文件；先删子项再删自身，避免非空目录删不掉。"""
    d = _dir(name)
    if not d.exists():
        raise FileNotFoundError(f"数据集不存在：{name}")
    for p in sorted(d.rglob("*"), reverse=True):
        if p.is_file():
            p.unlink()
        elif p.is_dir():
            p.rmdir()
    d.rmdir()
