"""core 层：六层架构的地基，放契约、事件流、路径、绘图与算力护栏。

这里只收"所有层都要用"的东西，且只向下依赖标准库与 pandas；不导入 datahub / tools /
pipeline 等上层模块，因此依赖方向始终单向，不会出现循环导入。

契约：DatasetObj / ResultObj / Context 由 contracts 定义，事件由 events.emit 写入，
目录常量来自 paths，出图统一走 plotting.new_fig。
"""
