# AutoMiner · 白盒自动化数据挖掘

用一句中文描述任务，得到一次**每一步都能打开检查**的数据挖掘：数据从哪来、做了哪些清洗、为什么选这个模型、指标怎么算的、图在哪、怎么复现。

不藏模型，不编指标，不把中间对象锁进黑箱。

三份文档分工：本文件负责**部署与使用**；[PROJECT_WALKTHROUGH.md](PROJECT_WALKTHROUGH.md) 负责**项目梳理与汇报**（含可直接念的讲稿）；[CODE_READING_GUIDE.md](CODE_READING_GUIDE.md) 负责**带你读懂代码**（阅读顺序、语法点、改代码练习）。后两份另附同名的 `.docx` 版本，便于直接打印或发群。

---

## 给第一次接触数据挖掘的人：这东西到底在做什么

把「一张表 + 一个想法」变成「一份能复查的结论」。像体检：先拍片（读数据）、验血（清洗）、看指标（建模）、出报告（评估与图），每一步都有单据，医生（你）随时能翻回去核对。

一次挖掘固定走六步，任意一步都能停下来检查：

| 步骤 | 人话解释 | 本项目里对应的工具 | 为什么不能省 |
|---|---|---|---|
| 1 读数据 | 把 CSV 变成一张表，认出一列是「要预测的东西」 | 数据集页 / `datahub` | 不知道目标列，后面全白做 |
| 2 清洗 | 补空缺、统一量纲、把文字类别变成数字 | `fill_missing` / `standardize` / `encode_categorical` | 空缺和量纲不一致会把结论带偏 |
| 3 切分 | 留一部分数据当「考卷」，不参与训练 | `split_data` | 用考过的题当成绩，分数会虚高 |
| 4 建模 | 挑一个算法把「特征 → 目标」的关系学出来 | `train_*`（贝叶斯/KNN/决策树/逻辑回归）、`kmeans` | 这是唯一「学习」的一步 |
| 5 评估 | 在考卷上算准确率、精确率、召回率、F1、混淆矩阵 | `evaluate` | 没有数字就没有结论 |
| 6 可视化 | 画混淆矩阵、散点、热力图，让结论被看见 | `plot_*` | 数字看不出错在哪里，图能 |

几个会反复出现的词，用一句话记住：

- **特征**：用来判断的列（花萼长度、细胞核半径……）。
- **目标列**：要预测的那一列（花的品种、肿瘤良恶性）。
- **训练集 / 测试集**：练手的题 / 考试的题，二者必须分开。
- **准确率**：蒙对的比例；类别不均衡时会骗人。
- **精确率**：说「是」的人里，真有几分之几是对的。
- **召回率**：真正是的人里，被抓出来几分之几（漏诊的反面）。
- **F1**：精确率与召回率的折中，一个数看平衡。
- **混淆矩阵**：把「实际是什么 × 猜成什么」列成表格，一眼看出哪两类最容易被搞混。
- **轮廓系数**：聚类好不好，越接近 1 说明簇内越紧、簇间越远。

### 为什么强调「白盒」

黑箱工具的常见画面是：一句「准确率 94%」加一张图，没人知道中间做过什么。这里相反——每次运行都会落一份 `runs/<run_id>/record.json`，记录每一步用的工具、参数、耗时、指标、失败原因；结果看板与回放页只是把这份档案读出来重画。**档案就是事实，界面不重算、不补数。**

---

## 项目设计

```
app.py                 入口：首页 + 六个页面（只渲染当前页）
├─ core/               契约与地基：DatasetObj/ResultObj/Context、路径、事件日志、绘图、算力守卫
├─ datahub/            数据集仓：内置集入库、CSV 导入（自动编码兜底）、元数据
├─ tools/              18 项原子工具：预处理 / 分类 / 聚类 / 评估 / 可视化（按需加载）
├─ pipeline/engine.py  把工具串成一次运行，逐步计时、逐步落盘
├─ agent/              自然语言 → 计划：规则引擎 A、ReAct 单智能体 B、规划-执行双智能体 C
├─ observability/      运行档案读写、导出（CSV / MD / ZIP）、复现入口
└─ ui/                 六个页面 + 烛照视觉系统
```

四条设计取舍，决定了它长成这样：

1. **纯文件存储，零数据库**。`data/datasets/<name>/` 与 `runs/<run_id>/` 都是人可以直接打开的文件，拷走就能跑，坏了一格只坏一格。
2. **工具是原子且自解释的**。每个工具都带 `params` 说明与 `ResultObj` 返回约定，既给人看，也直接拼成给大模型看的工具说明书（`schemas_text()`）。
3. **失败也是产物**。任何一步报错都会写成 `ok=false` + 可读原因继续落盘，不会「闪退后什么都没有」。
4. **三条自动化路线 + 明确降级**。A 规则引擎（零大模型，离线可用）、B ReAct、C 规划-执行；未配 API Key 或断网时自动降级到 A，界面上标注「已降级」，不伪装成大模型输出。

性能上做了两件事：工具模块与 sklearn/matplotlib 延迟加载，首屏只渲染当前页（切页 1.5–2 秒量级）；`scripts/benchmark.py` 留了一份可对比的基线。

视觉系统叫「烛照」：暗场基座 + 单光源，暖光只落在当前步骤、最优结果与主操作上，其余沉入暗色。令牌集中在 `ui/theme.py`、`ui/home_page.py`、`ui/result_page.py`。

---

## 界面

| 任务总览 | 结果看板 |
|---|---|
| ![首页](design/shot-home.png) | ![看板](design/shot-result.png) |

| 智能体（自然语言） | 运行回放 |
|---|---|
| ![智能体](design/shot-dark-agent.png) | ![回放](design/shot-dark-replay.png) |

视觉系统「烛照」：暗场基座 + 单光源，暖光只落在当前步骤、最优结果与主操作上。令牌集中在 `ui/theme.py`、`ui/home_page.py`、`ui/result_page.py`。

---

## 部署（可以直接把这一节交给 AI）

**前置**：Python 3.10+（开发环境 3.13）、pip、能联网装依赖；不需要数据库、不需要 API Key、不需要 GPU。

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows；macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python scripts/smoke_test.py      # 见到「所有冒烟测试通过」即环境就绪
python -m streamlit run app.py    # Windows 也可双击 start.bat
```

打开 http://localhost:8501 。首次启动会自动把 4 个 sklearn 内置数据集（iris / wine / breast_cancer / digits）落到 `data/datasets/`，无需联网、无需数据库。**不配置任何 API Key 也能完整演示**：自动化路线会自动降级为规则引擎，全流程可跑通。

### 给 AI 的部署指令（整段复制）

> 你要在这台机器上部署 AutoMiner（一个 Streamlit 的自动化数据挖掘工作台），仓库根目录就是当前目录。请严格按下面顺序执行，任何一步失败先修好再继续，不要跳步：
>
> 1. 确认 `python --version` ≥ 3.10；不是就告诉我。
> 2. 建虚拟环境并激活：`python -m venv .venv`，Windows 用 `.venv\Scripts\activate`，macOS/Linux 用 `source .venv/bin/activate`。
> 3. 安装依赖：`pip install -r requirements.txt`（含 streamlit / pandas / numpy / scikit-learn / matplotlib / requests / pytest）。
> 4. 跑验收：`python scripts/smoke_test.py`，必须看到「所有冒烟测试通过。」；再跑 `python -m pytest tests -q`，必须全绿（当前 16 条）。
> 5. 启动：`python -m streamlit run app.py --server.port 8501 --server.headless true`，确认本机访问 `http://localhost:8501` 返回 200。
> 6. 报告时请给出：Python 版本、依赖安装结果、smoke 与 pytest 结果、访问地址；若端口被占用，换 8502 起并说明。
>
> 禁止：不修改 `runs/`、`data/` 之外的东西来「让它跑起来」；不要为了通过测试删测试；不要引入本 README 没提到的付费服务。

### 验收清单

- `python scripts/smoke_test.py` → 六段全过（数据集仓、规则引擎分类、聚类、可视化、降级、CSV 导入）；
- `python -m pytest tests -q` → 16 passed；
- 浏览器打开首页 → 能看到「现在到哪一步、最值得看的结果、下一步做什么」；
- 智能体页点「示例 1」再点「执行自动化任务」→ 出现执行摘要与步骤清单；
- 结果看板 → 选一次运行 → 结论句、四个指标、混淆矩阵、逐类指标、可复现带齐全。

### 常见问题

| 现象 | 处理 |
|---|---|
| 端口被占用 | `python -m streamlit run app.py --server.port 8502` |
| 首屏要等二三十秒 | 首次要导入 pandas / sklearn，之后切页 1.5–2 秒；机器较慢时属正常 |
| 第一次跑任务明显慢 | sklearn / matplotlib 是延迟加载的，第一次执行时付一次导入成本 |
| CSV 打开是乱码 | 上传时已自动尝试 utf-8 / utf-8-sig / gbk；仍失败就是文件本身编码异常 |
| 想清掉旧运行 | `python scripts/archive_runs.py --keep 20`（`--dry-run` 先预演） |

---

## 目录

```
AutoMiner/
├─ app.py                  # 入口：侧边栏配置 + 首页 + 六个页面（只渲染当前页）
├─ PROJECT_WALKTHROUGH.md  # 项目梳理与汇报手册（给队友，含讲稿）
├─ PROJECT_WALKTHROUGH.docx # 同上，Word 版（便于打印/发送）
├─ CODE_READING_GUIDE.md   # 半天读懂代码：阅读路线、语法点、改代码练习
├─ CODE_READING_GUIDE.docx # 同上，Word 版
├─ start.bat               # Windows 一键启动（8501）
├─ requirements.txt
├─ .env.example            # 云端模型配置样例（复制成 .env 或直接设环境变量）
├─ .streamlit/config.toml  # 暗色主题与主色（烛光金）
├─ core/                   # 契约、路径、事件、绘图、算力守卫
├─ datahub/                # 数据集仓：内置集入库、CSV 导入、元数据
├─ tools/                  # 18 项挖掘工具（预处理/模型/评估/可视化）
├─ pipeline/engine.py      # 把工具串成一次运行，逐步落盘
├─ agent/                  # 自然语言规划：规则引擎 / ReAct / 双智能体
├─ observability/          # 运行档案 record.json 的写入与读取
├─ ui/                     # 页面：数据集 / 手动 / 智能体 / 对比 / 结果看板 / 回放
├─ data/datasets/<name>/   # 数据（CSV + meta.json），纯文件，可直接看
├─ runs/<run_id>/          # 每次运行：record.json + 图 PNG
├─ logs/                   # events.jsonl、cost_log.jsonl
├─ scripts/reproduce.py    # 按档案一条命令复现某次运行
├─ scripts/archive_runs.py # 归档 / 还原 runs/ 下的历史运行
├─ scripts/benchmark.py    # 固定流程的性能基线
├─ tests/                  # 核心路径、导出、日志轮转测试（pytest）
└─ design/                 # 界面截图（README 里引用的效果图）
```

---

## 一次完整流程

1. **数据集**：点内置集，或上传 CSV（自动处理 utf-8 / gbk 编码），再选目标列；
2. **智能体**：用一句话描述任务，例如「对乳腺癌数据集用决策树做二分类，给出准确率并画混淆矩阵」；
3. **运行**：路线 A 规则引擎（零大模型）、B ReAct 单智能体、C 规划-执行双智能体；未配云端时自动降级到 A；
4. **结果看板**：结论句、四个指标、指标走势、混淆矩阵（附「最易混」标注）、逐类召回 / 精确 / F1 小表、步骤耗时、可复现信息（逐类指标全部由混淆矩阵推导，不另取报告文本）；
5. **导出**：结果看板底部可下载「指标 CSV」「运行报告 MD」「整包 ZIP」（record.json + 两个 CSV + 报告 + 全部图，内容只取档案，不重算指标）；
6. **运行回放**：按 `record.json` 逐帧查看当时的决策与产物图。

手动流程页提供同样的工序，用于对照「人做」与「智能体做」的差异。

---

## 配置（可选）

复制 `.env.example` 为 `.env`，或直接在侧边栏填入；也可用环境变量：

| 变量 | 说明 | 示例 |
|---|---|---|
| `LLM_BASE_URL` | OpenAI 兼容网关地址 | `https://api.deepseek.com/v1` |
| `LLM_API_KEY` | 密钥 | `sk-...` |
| `LLM_MODEL` | 模型名 | `deepseek-chat` |

侧边栏「测试连接」可验证连通性。请求超时默认 30s（5–180 可调）。

**降级契约**：未配置 / 超时 / 断网 → 自动使用规则引擎，界面上明确标注「已降级」，不会伪装成大模型输出。

---

## 产物落在哪

| 路径 | 内容 |
|---|---|
| `data/datasets/<name>/data.csv` | 数据本体，可直接用 Excel/pandas 打开 |
| `data/datasets/<name>/meta.json` | 行列数、目标列、类别名、缺失率、来源、更新时间 |
| `runs/<run_id>/record.json` | 步骤、参数、每步指标、耗时、消息、决策轨迹、摘要 |
| `runs/<run_id>/stepN_figM.png` | 各步骤生成的图 |
| `runs/_archive/<YYYY-MM>/` | 归档的历史运行（原样保留，可还原；列表页不显示） |
| `logs/events.jsonl` | 运行事件流（超过 5 MB 轮转为 `.1/.2/.3`） |
| `logs/cost_log.jsonl` | 大模型调用成本记录（同样轮转） |
| `logs/benchmark.json` | 最近一次性能基线的结果 |

复现某次运行：`record.json` 里的 `steps[].tool` 与 `steps[].params` 就是完整配方，一条命令即可重放：

```bash
python scripts/reproduce.py 20261216_135612_be93
```

脚本会按原参数重跑一遍并打印新旧指标对照（同一个 seed 下数值应完全一致）。

---

## 日志字段

`logs/events.jsonl` 每行一条事件（`core/events.py`）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `ts` | string | 本地时间 `YYYY-MM-DD HH:MM:SS` |
| `run_id` | string | 运行编号，与 `runs/<run_id>/` 同名，可据此串联回放 |
| `module` | string | 产生事件的模块：`engine` / `record` / `agent` 等 |
| `level` | string | `info` / `ok` / `warn` / `error` |
| `message` | string | 一句人读说明，回放页直接展示 |
| `payload` | object | 结构化补充（`params` / `metrics` / `duration_ms` 等），无内容时为 `{}` |

`logs/cost_log.jsonl` 每行一次大模型调用（`agent/llm_client.py`）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `ts` | string | 调用时间 |
| `route` | string | 调用来源：`A` / `B` / `C` / `ping` |
| `prompt_tokens` / `completion_tokens` / `total_tokens` | int \| null | 网关返回的用量，未返回时为 `null` |
| `latency_ms` | float | 本次请求往返耗时 |
| `ok` | bool | 是否成功 |

**轮转**：两个日志共用 `core.events.append_jsonl`。写入前若文件已达 `MAX_BYTES`（默认 5 MB），先滚动为 `.1`，原 `.1` 变 `.2`，最多保留 `BACKUPS`（默认 3）个分片，最旧的丢弃。读取时按「`.3` → `.2` → `.1` → 当前文件」合并，回放页不会因为轮转看不到历史。

## 运行归档

`runs/` 默认不自动清理，用脚本按需归档（归档后列表页与看板不再显示这些运行）：

```bash
python scripts/archive_runs.py --keep 20 --dry-run   # 先预演会动哪些
python scripts/archive_runs.py --keep 20             # 只留最新 20 次
python scripts/archive_runs.py --before 2026-12-01   # 归档该日期之前的全部
python scripts/archive_runs.py --restore 20261216_141739_7f8e  # 需要时拿回来
```

归档走 `runs/_archive/<YYYY-MM>/<run_id>/`，`record.json` 与图原样保留，还原即回到原位置。

## 性能基线

```bash
python scripts/benchmark.py                   # 默认 5 轮
python scripts/benchmark.py --rounds 10 --dataset iris
```

固定流程：`standardize → split_data → train_decision_tree → evaluate`，不含绘图；每轮的临时档案会清理，不污染 `runs/`。本机（Windows 11 / Python 3.13.5 / 单线程锁频）乳腺癌 569×31 实测：

| 步骤 | 中位耗时 |
|---|---|
| `standardize` | 307 ms（含 sklearn 首次导入） |
| `split_data` | 21 ms |
| `train_decision_tree` | 60 ms |
| `evaluate` | 89 ms |
| 整条流程 | 781 ms（min 556 / max 891） |

结果写入 `logs/benchmark.json`，含每步 min/median/max 与环境信息，改动前后可直接对比。

---

## 测试

```bash
python -m pytest tests -q
```

覆盖核心路径（`tests/test_core_flow.py`）：

- 上传 CSV → 元数据入库、目标列设置、可从仓读回；
- 空 CSV → 明确报错，不静默入库；
- 规划 → 执行 → `record.json` 落盘、指标与混淆矩阵四格齐全、可按 run_id 读回；
- 故意给错列名 → 失败步骤写进档案（`ok=false` + 可读原因），不中断落盘。

导出（`tests/test_export.py`）：

- 指标 CSV 单行摘要、表头含 accuracy；
- 步骤 CSV 每步一行；
- 报告 MD 含结论句、混淆矩阵、复现命令；
- 整包 ZIP 必须包含 `record.json / metrics.csv / steps.csv / report.md`。

日志与归档（`tests/test_logs.py`）：

- 轮转后只保留指定数量分片，最新一条不丢，读到的是连续的一段尾部记录；
- `--keep` / `--before` 的选择逻辑正确，两者同时给出时取交集；
- `runs/_archive` 不会被当成一次运行列出来。

用例自带清理，不污染 `data/` 与 `runs/`。

另有端到端冒烟脚本（无需前端）：

```bash
python scripts/smoke_test.py
```

---

## 状态与错误

界面覆盖八种状态，每种都有明确出口：空闲、上传、校验、运行中、成功、失败、空数据、超时。

失败与超时**必须**同时给出「已保存了什么」与两个可选动作（重试 / 跳过或延长超时），不出现「出错了」这类无信息提示。

---

## 部署

- **本机演示**：`python -m streamlit run app.py`，或不带界面直接跑 `scripts/smoke_test.py`；
- **内网共享**：`python -m streamlit run app.py --server.address 0.0.0.0 --server.port 8501`，确保 `data/`、`runs/` 可写；
- **容器**：基础镜像 `python:3.12-slim`，`pip install -r requirements.txt`，暴露 8501，挂载 `data/`、`runs/`、`logs/` 为卷；
- **算力约束**：`core/compute_guard.py` 限制单线程与最大绘图点数，适合低配机器；大样本建议先在外部降采样。

---

## 已知限制

- 混淆矩阵整存为 `metrics.cm` + `metrics.cm_labels`，支持任意类别数；早期档案没有该字段时退回二分类四格渲染；
- `runs/` 不自动清理，需按需运行 `scripts/archive_runs.py`；归档后的运行不会出现在列表与看板里；
- 特征重要性未落盘（记录的指标里没有该字段，界面因此不展示）；
- 旧运行生成的图是浅色主题时期的产物，重跑后才会变成暗色。

## 路线图

- 已完成：结果导出（指标 CSV / 报告 MD / 整包 ZIP，见 `observability/export.py`）、`scripts/reproduce.py` 一条命令复现、多分类混淆矩阵整存；
- 已完成：日志字段文档与 5 MB 轮转、`runs/` 归档与还原、性能基线（`scripts/benchmark.py` 写 `logs/benchmark.json`）。
