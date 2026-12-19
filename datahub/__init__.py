"""datahub 层：数据集仓，负责数据集从入库、登记到取用的全过程。

上层只调用 datahub.datahub 暴露的函数，不直接读 data/datasets 下的文件，
"数据集怎么存"这一细节因此只在这一层收口，将来换存储方式不影响上层。

契约：向上游交付 DatasetObj；目录取自 core.paths.DATA_DIR，
元数据口径取自 core.contracts.refresh_meta。
"""
