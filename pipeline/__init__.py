"""pipeline 层：把一串节点翻译成一次可回放的运行。

上层（agent、ui）只通过这里的四个入口驱动流程，不直接触碰 tools，
"工具编排"因此集中在引擎一处，换编排方式时上层无需改动。

契约：输入 datahub 的 DatasetObj 加节点列表，输出 RunOutcome（内含已落盘的 record）；
attach_summary 用于把自然语言解读回写到同一份运行档案上。
"""
from pipeline.engine import RunOutcome, StepResult, attach_summary, run_nodes

__all__ = ["RunOutcome", "StepResult", "attach_summary", "run_nodes"]
