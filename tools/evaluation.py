"""评估工具：分类指标（准确率/精确率/召回率/F1/混淆矩阵）与聚类轮廓系数。"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    silhouette_score,
)

from core.contracts import ResultObj
from tools.registry import tool


@tool(
    "evaluate",
    "评估",
    "分类模型评估（准确率/精确率/召回率/F1/混淆矩阵）或聚类评估（轮廓系数）",
    [{"name": "average", "type": "choices", "default": "weighted", "choices": ["weighted", "macro", "micro"],
      "desc": "多分类指标平均方式"}],
)
def evaluate(ctx, average: str = "weighted"):
    art = ctx.artifacts

    # 分类评估
    if "pred" in art and "y_test" in art:
        y_true = np.asarray(art["y_test"])
        y_pred = np.asarray(art["pred"])
        acc = float(accuracy_score(y_true, y_pred))
        prec = float(precision_score(y_true, y_pred, average=average, zero_division=0))
        rec = float(recall_score(y_true, y_pred, average=average, zero_division=0))
        f1 = float(f1_score(y_true, y_pred, average=average, zero_division=0))
        cm = confusion_matrix(y_true, y_pred)
        art["confusion_matrix"] = cm

        # 混淆矩阵整存：任意类别数都写完整矩阵 + 对应类名，看板与导出直接读
        class_names = art.get("class_names")
        if not class_names or len(class_names) != cm.shape[0]:
            class_names = [str(i) for i in range(cm.shape[0])]
        labels = [str(x) for x in class_names]

        # 二分类额外摊平四格，兼容早期只认 cm_tn/fp/fn/tp 的读法
        cm_flat = {}
        if cm.shape == (2, 2):
            cm_flat = {
                "cm_tn": int(cm[0, 0]),
                "cm_fp": int(cm[0, 1]),
                "cm_fn": int(cm[1, 0]),
                "cm_tp": int(cm[1, 1]),
            }

        try:
            report = classification_report(
                y_true, y_pred, target_names=class_names, zero_division=0, digits=4
            )
        except Exception:  # noqa: BLE001
            report = classification_report(y_true, y_pred, zero_division=0, digits=4)

        metrics = {
            "accuracy": round(acc, 4),
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "cm": cm.astype(int).tolist(),
            "cm_labels": labels,
            **cm_flat,
        }
        return ResultObj(
            ok=True,
            message=f"评估完成（{art.get('model_name', '分类模型')}）：准确率 {acc:.2%}，精确率 {prec:.2%}，召回率 {rec:.2%}，F1 {f1:.2%}",
            data=report,
            metrics=metrics,
            log=[f"多分类平均方式：{average}", "混淆矩阵已存入上下文，可继续执行【混淆矩阵热力图】"],
        )

    # 聚类评估
    if "cluster_labels" in art and "cluster_X" in art:
        X = np.asarray(art["cluster_X"])
        labels = np.asarray(art["cluster_labels"])
        n_labels = len(set(labels.tolist()))
        if n_labels < 2:
            return ResultObj(ok=False, message="聚类结果只有 1 个簇，无法计算轮廓系数")

        sil = float(silhouette_score(X, labels))
        counts = pd.Series(labels).value_counts().sort_index()
        table = pd.DataFrame({"簇": counts.index.astype(str), "样本数": counts.values})
        return ResultObj(
            ok=True,
            message=f"聚类评估完成：轮廓系数 {sil:.4f}（越接近 1 说明簇内越紧、簇间越远）",
            data=table,
            metrics={"silhouette": round(sil, 4)},
        )

    raise ValueError("暂无可评估对象：请先训练分类模型（分类）或执行聚类工具（聚类）")
