# AutoMiner 项目梳理与汇报手册

> 用途：给第一次接触这个项目的队友一份"能照着讲、能照着演示"的材料。
> 配套文档：`CODE_READING_GUIDE.md`（半天读懂代码）、`README.md`（部署与使用说明）。

---

## 0. 一分钟版本

AutoMiner 是一个**白盒的自动化数据挖掘工作台**：用户用一句中文描述任务（例如"对乳腺癌数据集用决策树做二分类，给出准确率并画混淆矩阵"），系统自动编排清洗、切分、建模、评估、绘图，并把**每一步用了什么工具、什么参数、耗时多少、指标怎么来的**全部写进 `runs/<run_id>/record.json`。界面只读这份档案，不重算、不补数。

一句话卖点：**不藏模型，不编指标，每一步都能打开检查。**

---

## 1. 我们解决了什么问题

现有自动化挖掘工具（AutoML 类）的典型体验是：点一下"开始"，等几分钟，得到一个"准确率 94%"和几张图，中间过程不可见。出了问题无法定位，换个数据集无法解释差异，汇报时也说不清"为什么是这个结果"。

本项目把这条链路拆成**可检查的原子步骤**，并解决四件事：

| 问题 | 传统做法 | 本项目的做法 |
|---|---|---|
| 过程不可见 | 只给最终指标 | 每步落盘：工具名、参数、耗时、消息、指标、图 |
| 结果不可复现 | 环境、随机种子不明 | `record.json` 就是配方，`scripts/reproduce.py` 一条命令重放 |
| 失败即空白 | 报错后什么都没留下 | 失败也写成 `ok=false` + 可读原因，流程继续落盘 |
| 依赖云端才有智能 | 必须配 API Key | 三条路线：无 Key 走规则引擎，功能不减，界面标注"已降级" |

---

## 2. 用户能看到的六个页面

| 页面 | 给谁用 | 主要能力 | 数据来源 |
|---|---|---|---|
| 数据集 | 所有人 | 4 个 sklearn 内置集入库、上传 CSV（自动 utf-8/gbk 兜底）、设置目标列、删除 | `data/datasets/<name>/` |
| 手动流程 | 学习者 | 从 18 个工具里自由挑、动态填参数、编排节点、逐步执行看日志 | `tools.registry` + `pipeline.run_nodes` |
| 智能体 | 演示主角 | 一句中文 → 三条路线自动执行 → 决策轨迹 + 结论 | `agent.runner.run_agent` |
| 自动化对比 | 答辩加分项 | 10 条固定问题 × A/B/C 三路线，汇总耗时、步数、成功率 | 批量调用 `run_agent` |
| 结果看板 | 汇报用 | 结论句、四个指标、指标走势、混淆矩阵（标注最易混两类）、逐类 P/R/F1、步骤耗时、导出 | `runs/<run_id>/record.json` |
| 运行回放 | 审计用 | 按档案逐帧重演决策轨迹、步骤结果与图，并展示原始事件流 | `record.json` + `logs/events.jsonl` |

六页共用一个导航（`app.py` 里的 `st.radio`），**只渲染当前页**——这是首屏从"全部渲染"的十几秒降到可接受范围的关键。

---

## 3. 系统架构

```
             ┌──────────────────────────────────────────────┐
             │  ui/  六个页面（Streamlit）                    │
             │  theme.py 烛照视觉系统 · errors.py 统一错误    │
             └───────────────┬──────────────────────────────┘
                             │ 只读档案、只调入口
             ┌───────────────▼──────────────────────────────┐
             │  agent/  三条自动化路线                        │
             │  A 规则引擎 · B ReAct · C 规划-执行            │
             │  runner.py 统一入口 + 降级契约                 │
             └───────────────┬──────────────────────────────┘
                             │ 生成节点列表
             ┌───────────────▼──────────────────────────────┐
             │  pipeline/engine.py  顺序执行 + 逐步计时落盘   │
             └───────────────┬──────────────────────────────┘
                             │ 按名字调用
             ┌───────────────▼──────────────────────────────┐
             │  tools/  18 个原子工具（装饰器注册、延迟加载） │
             │  预处理 6 · 分类 4 · 聚类 2 · 评估 1 · 可视化 5│
             └───────────────┬──────────────────────────────┘
                             │ 读写统一对象
   ┌─────────────────────────▼──────────────────────────────┐
   │  core/  contracts（DatasetObj/ResultObj/Context）       │
   │         paths · events（JSONL+轮转）· plotting · guard  │
   └─────────────────────────┬──────────────────────────────┘
                             │
   ┌─────────────────────────▼──────────────────────────────┐
   │  datahub/ 数据集仓（CSV + meta.json）                   │
   │  observability/ 运行档案 record.json + 导出             │
   └────────────────────────────────────────────────────────┘
```

**每层为什么存在（这是答辩时最容易被问的）：**

| 层 | 职责 | 如果去掉它会怎样 |
|---|---|---|
| `core` | 定义唯一的数据对象、路径、事件、绘图、算力约束 | 各模块各传各的字典，契约漂移，白盒无从谈起 |
| `datahub` | 数据落地为 CSV + 元数据，提供读取入口 | 数据和代码耦合，换个数据集要改代码 |
| `tools` | 每个工具只做一件事，统一返回 `ResultObj` | 逻辑散落在页面里，无法复用也无法被大模型调用 |
| `pipeline` | 把节点列表变成一次有档案的运行 | 没有统一的计时、落盘与失败语义 |
| `agent` | 把自然语言变成节点列表，三条路线可对比 | 只剩手动点选，失去"自动化"卖点 |
| `observability` | 把一次运行固化成可回放、可导出的档案 | 界面要自己算指标，出现"两套口径" |
| `ui` | 只做展示与交互 | 页面承担业务逻辑，无法测试 |

依赖方向严格单向：`ui → agent → pipeline → tools → core`，`datahub/observability` 被横向复用。**没有循环导入**，这是能拆成六个模块的前提。

---

## 4. 一次任务到底发生了什么

以"对乳腺癌数据集用决策树做二分类，给出准确率并画混淆矩阵"为例：

1. **智能体页**把问题交给 `agent/runner.run_agent(question, route)`；
2. `run_agent` 先判断路线：配了云端 Key 且 route=auto → C；没配 → A，并记下 `degraded=True` 与提示语；
3. 路线 A：`agent/rules.build_plan` 用关键词识别出"分类 + 决策树 + 要混淆矩阵"，生成 5 个节点，每步附一句理由；
4. `pipeline.engine.run_nodes` 顺序执行每个节点，调 `tools.registry.execute(name, ctx, params)`，逐步 `emit` 事件、逐步计时；
5. 每个工具只改 `ctx.dataset` 或往 `ctx.artifacts` 里放中间产物（`X_train`、`model`、`confusion_matrix`…），并返回 `ResultObj`；
6. 全部跑完后 `observability.run_record.finalize_run` 把步骤、指标、图、耗时汇总成 `runs/<run_id>/record.json`，图存成 `stepN_figM.png`；
7. **结果看板**只读这份 JSON 渲染：结论句、四个数字、指标走势、混淆矩阵、逐类 P/R/F1（全部由混淆矩阵推导）、可复现命令；
8. 需要拿走结果时，页面底部导出指标 CSV / 报告 MD / 整包 ZIP，内容仍只取自档案。

落盘位置一览：

| 路径 | 内容 |
|---|---|
| `data/datasets/<name>/data.csv` | 数据本体（Excel 可直接打开） |
| `data/datasets/<name>/meta.json` | 行列数、目标列、类别名、缺失率、来源、更新时间 |
| `runs/<run_id>/record.json` | 逐步工具、参数、指标、耗时、message、trace、summary、total_ms |
| `runs/<run_id>/stepN_figM.png` | 该步生成的图 |
| `logs/events.jsonl` | 事件流（>5MB 轮转为 .1/.2/.3） |
| `logs/cost_log.jsonl` | 大模型调用成本（token、延迟、成功与否） |

---

## 5. 三条自动化路线与降级契约

| 路线 | 名字 | 怎么工作 | 优点 | 代价 |
|---|---|---|---|---|
| A | 规则引擎 | 关键词词典 + 流程模板生成节点；每步带一句 `reason` | 零网络、零费用、结果确定、离线可演示 | 只认有限表达，复杂需求识别不到就按标准流程兜底 |
| B | ReAct 单智能体 | 每轮输出一个 JSON 动作（`load_dataset` / `run_tool` / `final`），观察结果后继续，最多 7 轮 | 灵活、能根据中间结果调整 | 每轮一次 API 往返，慢且可能跑偏；JSON 解析失败两次即中止 |
| C | 规划-执行双智能体 | 先出完整 DAG → 顺序执行 → 失败问修复模型再重跑 → 解读模型写结论 | 结构清晰、可解释、可自愈 | 调用次数最多 |

**降级契约（必须在汇报时讲，这是工程成熟度的体现）：** 未配置 Key、`ping` 失败、调用异常、超时，任一发生都自动落到路线 A，返回 `degraded=True`，界面上明确写"已自动降级为规则引擎（路线 A），结果不受影响"。**绝不伪装成大模型输出。**

---

## 6. 工具清单（18 项）

| 类别 | 工具 | 作用 |
|---|---|---|
| 数据预处理 | `fill_missing` | 数值列均值/中位数、类别列众数；剔除目标列缺失行 |
| | `standardize` | Z-Score 标准化 |
| | `minmax_scale` | 归一化到 [0,1] |
| | `encode_categorical` | onehot / label 编码 |
| | `split_data` | 训练/测试切分，分类任务自动分层 |
| | `pca` | 主成分降维，生成 PC1..PCn |
| 分类 | `train_knn` | K 近邻 |
| | `train_naive_bayes` | 高斯朴素贝叶斯 |
| | `train_decision_tree` | 决策树 |
| | `train_logistic_regression` | 逻辑回归（多分类自动 multinomial） |
| 聚类 | `kmeans` | K-Means，生成 cluster 列 |
| | `hierarchical` | 层次聚类，生成 cluster 列 |
| 评估 | `evaluate` | 分类五指标 + 混淆矩阵；聚类轮廓系数 |
| 可视化 | `plot_scatter` | 两特征散点，可按目标/簇着色 |
| | `plot_histogram` | 单特征直方图 |
| | `plot_correlation` | 相关系数热力图 |
| | `plot_confusion` | 混淆矩阵热力图（需先评估） |
| | `plot_class_distribution` | 类别分布柱状图 |

工具的统一契约：`fn(ctx, **params) -> ResultObj`。`ok=False` 时 `message` 就是人可读的失败原因，不抛异常给界面。`registry.schemas_text()` 会把参数说明直接拼成给大模型看的工具说明书——**一份代码，同时服务人和模型**。

---

## 7. 六个关键设计取舍（含"不这样做会怎样"）

1. **纯文件、零数据库**。数据集是 CSV + meta.json，运行是目录 + record.json。拷走就能跑，坏一格只坏一格；代价是不适合百万级数据与并发写入（当前定位是教学与单人演示）。
2. **档案是唯一事实来源**。看板、回放、导出都不重算指标，避免"页面显示 0.94、导出 0.91"的口径分裂；代价是档案字段一旦改动要同步三处消费方。
3. **失败也是产物**。任何一步报错都落 `ok=false` + 原因，`stop_on_error` 默认中断但档案照写；代价是 `record.json` 里会有"不完整"的运行，需要靠 `success` 字段区分。
4. **工具原子且自解释**。18 个工具各自参数有默认值与说明，既给页面动态生成控件，也给大模型当工具说明书；代价是参数变更要兼顾两处消费者。
5. **延迟加载保首屏**。`tools/__init__` 不再 eager import，`registry.load_all()` 在第一次执行或列举时才拉起 sklearn/matplotlib，`datahub` 的 loader 存函数名字符串；本机实测首屏 40s 左右（含浏览器），切页 1.5–2.2s。代价是"第一次跑任务"会多付一次导入成本。
6. **算力守卫前置**。`core/compute_guard.py` 必须在 numpy/sklearn/matplotlib 之前导入，把 OMP/OpenBLAS/MKL 线程数设为 1，并限制绘图采样点（1200）。锁频 CPU 上多线程反而更慢，这是实测结论，不是教条。

---

## 8. 代码地图（文件 → 职责）

| 文件 | 职责 | 关键函数 |
|---|---|---|
| `app.py` | 入口：页面配置、侧边栏云端配置、首页 + 单页导航 | `_apply_preset` |
| `core/contracts.py` | 三个统一对象 + 元数据刷新 | `DatasetObj` / `ResultObj` / `Context` / `refresh_meta` |
| `core/paths.py` | 路径常量，启动时建目录 | `DATA_DIR` / `RUN_DIR` / `LOG_DIR` |
| `core/events.py` | JSONL 事件写入、轮转、按 run_id 读取 | `emit` / `append_jsonl` / `read_events` |
| `core/plotting.py` | matplotlib Agg 后端、中文字体、烛照配色 | `new_fig` |
| `core/compute_guard.py` | 单线程环境变量、最大绘图点数 | 常量 |
| `datahub/datahub.py` | 内置集入库、CSV 导入、目标列、增删查 | `ensure_seed` / `import_csv` / `get_dataset` |
| `tools/registry.py` | 装饰器注册、统一执行、工具说明书 | `tool` / `execute` / `schemas_text` |
| `tools/preprocess.py` `models.py` `clustering.py` `evaluation.py` `visualization.py` | 18 个工具本体 | 见上表 |
| `tools/common.py` | 目标列解析、X/y 构建、切分、聚类矩阵 | `build_xy` / `ensure_split` |
| `pipeline/engine.py` | 节点顺序执行、计时、事件、落盘 | `run_nodes` / `attach_summary` |
| `agent/rules.py` | 路线 A：意图识别与节点生成 | `build_plan` / `detect_dataset` |
| `agent/react.py` | 路线 B：ReAct 循环 | `run` |
| `agent/dual.py` | 路线 C：规划 / 修复 / 解读 | `run` / `_plan` / `_ask_fix` / `_interpret` |
| `agent/runner.py` | 统一入口、路线选择、降级 | `run_agent` |
| `agent/prompts.py` | 四段系统提示词 | 常量 |
| `agent/llm_client.py` | OpenAI 兼容客户端、成本日志、连通性测试 | `chat` / `ping` |
| `agent/explain.py` | 无大模型时的模板化结论 | `template_summary` |
| `observability/run_record.py` | 档案写入、读取、列表、图路径 | `finalize_run` / `list_runs` |
| `observability/export.py` | 指标 CSV、步骤 CSV、报告 MD、ZIP | `metrics_csv` / `report_md` / `bundle_zip` |
| `ui/theme.py` | 烛照 CSS 与版式函数 | `inject` / `hero` / `section` |
| `ui/home_page.py` | 首页三段：现在到哪一步 / 最值得看的结果 / 下一步做什么 | `render` |
| `ui/data_page.py` | 数据集页 | `render` |
| `ui/manual_page.py` | 手动编排页 | `_param_widgets` / `render` |
| `ui/agent_page.py` | 自然语言页 | `render` |
| `ui/compare_page.py` | 三路线批量对比 | `_run_all` / `render` |
| `ui/result_page.py` | 结果看板（只读档案） | `_per_class_block` / `_mix_note` / `render` |
| `ui/replay_page.py` | 运行回放 | `render` |
| `ui/errors.py` | 四类错误统一出口 | `classify` / `show` |
| `scripts/smoke_test.py` | 无前端端到端冒烟（六段断言） | `main` |
| `scripts/benchmark.py` | 固定流程多轮计时基线 | `main` |
| `scripts/archive_runs.py` | 运行归档 / 还原 / 预演 | `select_runs` / `archive` / `restore` |
| `scripts/reproduce.py` | 按档案重放并对照指标 | `main` |
| `tests/*` | 16 条 pytest：核心路径、导出、日志归档、看板派生指标 | — |

---

## 9. 技术栈

| 类别 | 选型 | 选择理由 |
|---|---|---|
| 界面 | Streamlit | 单文件即可出交互页，无需前端工程；缺点是可定制性有限，靠 CSS 注入补齐 |
| 数据 | pandas / numpy | 教学与小数据量足够，读写 CSV 零门槛 |
| 算法 | scikit-learn | 18 个工具全部基于标准 API（fit/predict/score），便于逐行讲解 |
| 绘图 | matplotlib（Agg） | 服务端出图、可存 PNG，配色与界面统一 |
| 大模型 | OpenAI 兼容 HTTP 接口 | 一套客户端可接 DeepSeek / 百炼 / 本地网关，不绑定厂商 |
| 测试 | pytest | 纯逻辑测试不依赖前端，CI 友好 |
| 存储 | 文件系统 | 零部署依赖，白盒可查 |

---

## 10. 验收与演示

**环境验收（各 1 次即可）：**

```bash
python scripts/smoke_test.py      # 应输出「所有冒烟测试通过。」
python -m pytest tests -q         # 应 16 passed
```

**五分钟现场演示脚本：**

1. 打开首页，念一句："它告诉我现在到哪一步、最值得看的结果、下一步做什么"（20 秒）；
2. 数据集页点"乳腺癌"，说明已自动入库并设置目标列（30 秒）；
3. 智能体页点"示例 1"，点"执行自动化任务"，等结果（约 30 秒，规则引擎）；
4. 结果看板：先念结论句 → 四个指标 → 指着混淆矩阵说"最易混的是这两类，所以召回率这样"（90 秒）；
5. 展开任意一步，指出"工具、参数、耗时、消息"都在这里（30 秒）；
6. 回放页翻两帧，说明"界面不重算，只是把档案读出来重画"（40 秒）；
7. 对比页点开始，展示 A/B/C 的耗时与步数差异；说明未配 Key 时 B/C 走降级（60 秒）；
8. 收尾念设计原则：不藏模型、不编指标、失败也留证（20 秒）。

---

## 11. 汇报文本

### 11.1 三分钟版（站着念）

> 我们做的是 AutoMiner，一个白盒的自动化数据挖掘工作台。
>
> 现在市面上的自动化工具，大多只给一个最终准确率和几张图，中间做了什么没人知道。我们的切入点正好相反：把一次数据挖掘拆成可检查的原子步骤，每一步用了哪个工具、什么参数、耗时多少、指标怎么算的，全部写进一份运行档案。界面不重算任何数字，只是把这份档案读出来重画。
>
> 系统分六层：最底下是数据契约与基础设施，往上是数据集仓和十八个原子工具，再往上是流程引擎，然后是三条自动化路线——没有大模型时用规则引擎，有云端模型时可以走单智能体或规划-执行双智能体；最上面是六个页面。
>
> 有三个工程决定值得强调：第一，纯文件存储，没有数据库，拷走就能跑；第二，未配置大模型时自动降级到规则引擎，界面明确标注"已降级"，不伪装；第三，失败也落盘，留下可读原因，而不是一闪而过的报错。
>
> 结果就是：同一句话，既能让新手看懂每一步，也能让评审随时抽查任意一次运行是否可复现。

### 11.2 八分钟版（加演示）

在三分版基础上，插入演示并补充：

- 架构为什么这样分层（对应本文第 3 节的表）；
- 三条路线的差异与降级契约（第 5 节）；
- 对比页数据：A 路线零调用、B/C 的步数与耗时差异；
- 复现能力：`python scripts/reproduce.py <run_id>` 同种子下数值一致；
- 性能取舍：延迟导入 + 只渲染当前页，首屏与切页的实测数字。

### 11.3 可能被问到的问题

| 提问 | 回答要点 |
|---|---|
| 这和 AutoML 有什么区别？ | AutoML 追求"最好的分数"，我们追求"可检查的过程"；不搜超参、不做模型自动选择，反而把每步暴露出来 |
| 为什么不用数据库？ | 定位是教学与单人演示，文件即真相；换数据库只会增加部署负担，白盒性反而下降 |
| 指标可信吗？ | 指标只由 `evaluate` 计算一次写进档案，看板的逐类 P/R/F1 由混淆矩阵推导，测试用例专门守这个口径 |
| 没有 API Key 能演示吗？ | 能。规则引擎覆盖分类/聚类/PCA/可视化四类意图，冒烟测试第 5 段专门验证降级 |
| 大模型会不会编造工具？ | 提示词规定只能使用清单内的工具与参数，`registry.execute` 收到未知工具会返回 `ok=false`，不会静默执行 |
| 数据量能多大？ | 当前面向小样本（内置集最大 1797 行）；大样本需先降采样，绘图也已限制采样点 |
| 为什么首屏要几十秒？ | 首次要导入 pandas/sklearn/matplotlib；已用延迟导入把非必要导入移出首屏，切页 1.5–2 秒 |
| 失败会怎样？ | 该步写 `ok=false` + 可读原因，档案照写，界面给"已保存了什么 + 重试/跳过"两个出口 |
| 怎么证明可复现？ | `record.json` 的 `steps[].tool/params` 就是配方，`reproduce.py` 重跑并打印新旧指标对照 |
| 后续做什么？ | 更多工具（回归、时间序列）、档案版本号与迁移、并发写入锁、把规则引擎扩成可配置词典 |

---

## 12. 已知限制

- 面向小样本与单用户，不支持并发写入同一 `runs/` 目录；
- 规则引擎只识别有限中文表达，未命中时按标准分类流程兜底（会有 `intent=fallback`）；
- 分类指标默认 `average="weighted"`，类别极不均衡时需自行看逐类表；
- 大模型路线的稳定性依赖所选网关，超时默认 30 秒；
- `record.json` 目前无版本号，字段演进需要兼容旧档案。

---

## 13. 新人上手三步

1. 按 `README.md` 装环境，跑 `python scripts/smoke_test.py` 看到"所有冒烟测试通过"；
2. 打开 `http://localhost:8501`，按第 10 节的演示脚本自己走一遍；
3. 打开 `CODE_READING_GUIDE.md`，按其中的时段表读代码，做完第 5 节的四个改代码练习。
