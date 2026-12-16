"""结果解读：无大模型时的模板化总结，保证任何环境下都有可读结论。"""
from __future__ import annotations

METRIC_LABELS = {
    "accuracy": "准确率",
    "precision": "精确率",
    "recall": "召回率",
    "f1": "F1",
    "silhouette": "轮廓系数",
    "inertia": "惯性",
    "explained_variance": "累计解释方差",
}


def merge_metrics(steps) -> dict:
    metrics = {}
    for step in steps:
        metrics.update(step.metrics or {})
    return metrics


def template_summary(question: str, dataset_name: str, steps) -> str:
    if not steps:
        return "流程未执行任何步骤，请检查输入。"

    success = all(s.ok for s in steps)
    lines = [f"任务：{question}", f"数据集：{dataset_name}，共执行 {len(steps)} 个步骤，" + ("全部成功。" if success else "存在失败步骤。")]
    for step in steps:
        mark = "成功" if step.ok else "失败"
        lines.append(f"{step.index + 1}. {step.tool}：{mark} — {step.message}")

    metrics = merge_metrics(steps)
    if metrics:
        parts = [f"{METRIC_LABELS.get(k, k)} {v}" for k, v in metrics.items()]
        lines.append("关键指标：" + "，".join(parts) + "。")

    if "accuracy" in metrics:
        acc = metrics["accuracy"]
        if acc >= 0.9:
            lines.append("解读：模型在测试集上表现优秀，分类边界清晰。")
        elif acc >= 0.75:
            lines.append("解读：模型表现良好，仍有提升空间，可尝试换用其它分类器对比。")
        else:
            lines.append("解读：模型表现一般，建议检查特征质量或调整模型参数。")
    elif "silhouette" in metrics:
        sil = metrics["silhouette"]
        if sil >= 0.5:
            lines.append("解读：聚类结构清晰，簇内紧凑、簇间分离度较好。")
        elif sil >= 0.25:
            lines.append("解读：聚类结构一般，簇之间存在一定重叠，可尝试调整 k 值。")
        else:
            lines.append("解读：聚类结构较弱，当前特征下样本难以明显分群。")

    failed = [s for s in steps if not s.ok]
    if failed:
        lines.append(f"下一步建议：先修复「{failed[0].tool}」的报错（{failed[0].message}）后重试。")

    return "\n".join(lines)
