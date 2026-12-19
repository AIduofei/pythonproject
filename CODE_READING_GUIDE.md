# 半天读懂 AutoMiner 代码

> 面向：需要自己改代码、或要能回答"这一段为什么这么写"的人。
> 读法：按本文顺序走，六段走完即可；每段都给"先看哪个函数 + 要回答的问题"，不要从头硬啃。

---

## 0. 阅读路线（六段）

| 段 | 目标 | 主要文件 | 读完能回答 |
|---|---|---|---|
| 1 | 把项目跑起来，建立体感 | `README.md`、`app.py` | 六个页面分别做什么 |
| 2 | 看懂数据契约与工具注册 | `core/contracts.py`、`tools/registry.py`、`tools/common.py` | 工具为什么统一返回 `ResultObj` |
| 3 | 看懂一次运行怎么落盘 | `pipeline/engine.py`、`observability/run_record.py` | `record.json` 里每个字段哪来的 |
| 4 | 看懂自然语言怎么变节点 | `agent/rules.py` → `agent/react.py` → `agent/dual.py` → `agent/runner.py` | 三条路线差异与降级在哪实现 |
| 5 | 看懂界面只读档案 | `ui/result_page.py`、`ui/home_page.py`、`ui/theme.py` | 逐类 P/R/F1 怎么由矩阵推出 |
| 6 | 用改代码检验理解 | 第 5 节四个练习 | 加工具/加规则/加页面要动哪里 |

---

## 1. 先建立三个心智模型

### 模型一：数据在三个对象里流动

```
CSV / sklearn 数据集
   ↓ datahub.get_dataset
DatasetObj(df=表, meta=元数据)
   ↓ 放进 Context
Context(dataset=DatasetObj, artifacts={中间产物})
   ↓ 每个工具读写
artifacts: X_train / y_train / model / confusion_matrix / cluster 列 ...
   ↓ finalize_run
record.json（步骤 + 指标 + 图 + 轨迹）
```

关键点：**工具之间不互相传参，只通过 `Context.artifacts` 交接**。所以 `split_data` 把切分结果放进 `artifacts`，`train_*` 再从里面取——不需要调用方记得传什么。

### 模型二：所有工具都从同一个门进出

```
页面 / 规则引擎 / ReAct / 双智能体
        ↓ 都只调这一个函数
registry.execute(name, ctx, params)
        ↓ 查 REGISTRY 字典
tools/*.py 里被 @tool 注册的函数
```

关键点：`REGISTRY` 是一个模块级普通字典，`@tool(...)` 只是"往字典里塞一条记录"。新增工具不需要改任何调度代码。

### 模型三：档案是唯一事实来源

```
record.json ──→ 结果看板（结论句、指标、混淆矩阵、逐类表）
           ├──→ 运行回放（逐帧重演）
           └──→ 导出（CSV / MD / ZIP）
```

关键点：界面里**不允许出现第二次计算**。你在看板看到 `accuracy=0.94`，它一定来自档案里 `metrics.accuracy`，不是页面顺手又跑了一遍模型。

---

## 2. 八个必须看懂的语法点（都来自本项目）

### 2.1 `@dataclass`：只写字段，不写 `__init__`

`core/contracts.py`：

```python
@dataclass
class ResultObj:
    ok: bool
    message: str = ""
    data: Any = None
    figures: List[Any] = field(default_factory=list)
    metrics: Dict[str, float] = field(default_factory=dict)
```

- 自动生成 `__init__`、`__repr__`、`__eq__`；
- `field(default_factory=list)` 是必须的：如果写成 `figures: list = []`，所有实例会共享同一个列表（Python 可变默认参数陷阱）；
- 读到 `ResultObj(ok=False, message="...")` 时，要理解成"一个普通值对象"，没有隐藏状态。

### 2.2 `from __future__ import annotations`：注解不立即求值

几乎每个文件第一行都有。作用是让类型注解变成字符串、延迟解析，于是可以：

```python
def get(name: str) -> Optional[dict]: ...   # 即使 dict 还没定义也能写
def figure_abs_path(relative_path: str):     # 用 | 语法也不报错
```

它**不影响运行逻辑**，只影响注解求值时机。看到它不用紧张。

### 2.3 装饰器 + 模块级字典：插件式注册

`tools/registry.py`：

```python
REGISTRY: Dict[str, dict] = {}

def tool(name, category, description, params=None, returns="ResultObj"):
    def deco(fn):
        REGISTRY[name] = {"name": name, ..., "fn": fn}
        return fn
    return deco
```

`tools/models.py` 里：

```python
@tool("train_decision_tree", "分类", "决策树分类器（DecisionTreeClassifier）")
def train_decision_tree(ctx, max_depth=None, random_state=42):
    ...
```

执行顺序是：**导入 models 模块时**，装饰器把函数塞进 `REGISTRY`，然后返回原函数。所以"注册"发生在 import 那一刻，注册表是全局可查的。

### 2.4 函数内导入：为了首屏快

`tools/registry.py`：

```python
def load_all() -> None:
    global _LOADED
    if _LOADED:
        return
    from tools import clustering, evaluation, models, preprocess, visualization
    _LOADED = True
```

`datahub/datahub.py` 里连 sklearn 都只存了函数名：

```python
BUILTIN = {"iris": {"loader": "load_iris", ...}}
...
from sklearn import datasets as sk_datasets
bunch = getattr(sk_datasets, spec["loader"])()
```

原因：Streamlit 每次交互都会重跑脚本，顶部导入越重，首屏越慢。把 sklearn/matplotlib 推迟到"真的要执行工具"时再导入。

### 2.5 `*` 关键字-only 参数：防止位置传参出错

`pipeline/engine.py`：

```python
def run_nodes(dataset, nodes, *, source="manual", route="", question="", trace=None, run_id=None):
```

`*` 之后只能按名字传：`run_nodes(ds, nodes, source="agent")`。因为后面全是可选语义参数，位置传参极易搞错，用 `*` 强制显式。

### 2.6 生成器 `yield`：按需产出，不一次读完

`core/events.py`：

```python
def rotated_files(path, backups=3):
    for i in range(backups, 0, -1):
        part = path.with_name(f"{path.name}.{i}")
        if part.exists():
            yield part
    if path.exists():
        yield path
```

调用方 `read_events` 直接用 `for path in rotated_files(...)` 逐个打开，不需要先把所有分片路径装进列表。顺序是"最旧 → 最新"，这样合并后时间线自然正确。

### 2.7 `with open(...)` 与 `json.dumps(..., ensure_ascii=False)`

`core/events.py`：

```python
with open(path, "a", encoding="utf-8") as f:
    f.write(json.dumps(record, ensure_ascii=False) + "\n")
```

- `with` 保证异常时也关文件；
- `ensure_ascii=False` 让中文按原字符写入，`logs/events.jsonl` 打开可读；
- 一行一条 JSON 叫 JSONL，好处是追加写、坏一行不影响其它行。

### 2.8 `Optional[X]` / `X | None` 与"返回 None"的语义

```python
def load_run(run_id: str) -> Optional[dict]:
    ...

def classify(exc: BaseException | str) -> str:
```

读代码时注意：**返回 `None` 通常代表"不存在"而不是"出错了"**（例如 `load_run` 找不到档案）；真正的失败用 `ResultObj.ok=False` 或异常表达。这两套语义不要混。

---

## 3. 逐文件精读地图

### 第 1 段：跑起来

- `app.py`：只看三处——`st.set_page_config`、`with st.sidebar` 里的配置、末尾 `PAGES` 字典 + `st.radio` + `PAGES[active]()`。理解"只渲染当前页"。
- `ui/home_page.py` 的 `render()`：理解首页三段（现在到哪一步 / 最值得看的结果 / 下一步做什么）。

### 第 2 段：契约与工具

| 文件 | 先读 | 要回答 |
|---|---|---|
| `core/contracts.py` | `ResultObj`、`Context`、`refresh_meta` | 为什么结果对象要带 `metrics/figure/log/duration_ms` |
| `core/paths.py` | 全部（8 行） | 为什么启动就 `mkdir` |
| `tools/registry.py` | `tool`、`execute`、`schemas_text` | 异常为什么要在这里被吞成 `ok=False` |
| `tools/common.py` | `build_xy`、`ensure_split` | 为什么没有切分就自动切，且要记 `auto_split` |
| `tools/preprocess.py` | `fill_missing`、`split_data` | 工具如何修改 `ctx.dataset` / `ctx.artifacts` |
| `tools/models.py` | 任意一个 `train_*` | 模型为什么必须存进 `artifacts["model"]` |

### 第 3 段：执行与档案

| 文件 | 先读 | 要回答 |
|---|---|---|
| `pipeline/engine.py` | `run_nodes`、`StepResult` | 计时、emit、中断、落盘的顺序 |
| `observability/run_record.py` | `finalize_run`、`list_runs` | `metrics` 如何合并；为什么跳过 `_` 开头目录 |
| `core/events.py` | `append_jsonl`、`_rotate`、`read_events` | 轮转后历史为什么还读得到 |

### 第 4 段：从语言到节点

| 文件 | 先读 | 要回答 |
|---|---|---|
| `agent/rules.py` | `build_plan` | 意图判定优先级为什么是"聚类 > 分类 > PCA > 可视化 > 兜底" |
| `agent/react.py` | `run` 的 for 循环 | 为什么 `parse_errors >= 2` 就停 |
| `agent/dual.py` | `_plan`、`run` | 失败重跑为什么要保留第一次的 trace |
| `agent/runner.py` | `run_agent` | `degraded` 与 `notices` 在哪些分支被设置 |
| `agent/llm_client.py` | `available`、`chat` | 为什么"能 ping 通"不等于"一定成功" |
| `agent/explain.py` | `template_summary` | 为什么任何环境都必须有兜底结论 |

### 第 5 段：界面只读档案

| 文件 | 先读 | 要回答 |
|---|---|---|
| `ui/common.py` | `render_steps`、`render_trace` | 页面为什么只消费 `StepResult` 字段 |
| `ui/theme.py` | `inject`、`section` | 样式为什么集中在 `CSS` 字符串 |
| `ui/result_page.py` | `_per_class_block`、`_mix_note`、`render` | 逐类指标公式；最易混两类怎么选 |
| `ui/replay_page.py` | `render` | 回放页与看板页数据源有什么不同 |

### 第 6 段：脚本与测试

`scripts/smoke_test.py`（六段断言就是六条验收契约）、`scripts/reproduce.py`（档案即配方）、`tests/test_core_flow.py`（失败也落盘）。读完再做第 5 节练习。

---

## 4. 六段关键代码拆解

### 4.1 `registry.execute`：唯一入口 + 异常兜底

```python
def execute(name, ctx, params=None):
    load_all()
    spec = REGISTRY.get(name)
    if spec is None:
        return ResultObj(ok=False, message=f"未知工具：{name}")
    t0 = time.perf_counter()
    try:
        res = spec["fn"](ctx, **(params or {}))
        if not isinstance(res, ResultObj):
            res = ResultObj(ok=True, message=str(res))
    except Exception as e:
        res = ResultObj(ok=False, message=f"{type(e).__name__}: {e}", log=[traceback.format_exc()[-1200:]])
    res.duration_ms = round((time.perf_counter() - t0) * 1000, 2)
    return res
```

三个设计点：

1. `load_all()` 在入口处触发延迟导入，调用方不需要关心；
2. `**(params or {})` 把字典展开成关键字参数，所以工具签名必须写成 `def fn(ctx, a=1, b=2)`；
3. 任何异常都转成 `ok=False` 并保留最后 1200 字 traceback——这是"失败也是产物"的落地点。大模型给了不存在的工具名，也只会得到一条可读失败，不会让整个页面崩掉。

### 4.2 `engine.run_nodes`：先记录，再判断是否中断

```python
for i, node in enumerate(nodes):
    name = node.get("tool")
    params = node.get("params") or {}
    emit(rid, "engine", "info", f"[步骤 {i+1}] 开始执行 {name}", {"params": params})
    t0 = time.perf_counter()
    res = execute(name, ctx, params)
    duration = (time.perf_counter() - t0) * 1000
    steps.append(StepResult(...))
    emit(rid, "engine", "ok" if res.ok else "error", ...)
    if not res.ok and node.get("stop_on_error", True):
        break
record = finalize_run(rid, ..., steps=steps, ...)
```

顺序很重要：**先 append 再判断 break**，否则失败的那一步会从档案里消失。`finalize_run` 在循环外，中断也会执行，所以"半途失败"同样有档案。

### 4.3 `rules.build_plan`：可解释的意图判定

```python
is_cluster = any(k in q for k in ["聚类", "kmeans", "k均值", "k-means", "分群"])
algo = _detect_algo(q)
is_classify = (not is_cluster) and (algo is not None or any(k in q for k in ["分类", ...]))
wants_pca = any(k in q for k in ["pca", "降维", "主成分"])
is_viz = any(k in q for k in ["可视化", "画", "绘制", "图", ...])

if is_cluster: ...
elif is_classify: ...
elif wants_pca: ...
elif is_viz: ...
else:  # 兜底标准分类流程
```

- 优先级用 `if/elif` 显式写死，避免"又像聚类又像分类"时随机；
- 每个 `add(tool, params, reason)` 都把理由存进 `reasons`，最终变成界面上的决策轨迹；
- `else` 兜底不是"报错"，而是"按标准分类流程演示"，保证任何输入都有结果。

### 4.4 `react.run`：一次解析失败容忍，两次就停

```python
try:
    action = extract_json(text)
    parse_errors = 0
except ValueError:
    parse_errors += 1
    if parse_errors >= 2:
        break
    messages.append({"role": "assistant", "content": text})
    messages.append({"role": "user", "content": "你的输出不是合法 JSON。请只输出一个 JSON 对象。"})
    continue
```

- 第一次失败会"纠正提示"再试一次（模型常因多写一句话导致 JSON 不合法）；
- 连续两次失败判定为模型不可用，跳出循环，用模板结论兜底；
- 循环上限 `max_steps=7`，`for...else` 的 `else` 在"跑满未 break"时追加"达到最大步数"轨迹。

### 4.5 `finalize_run`：指标合并规则

```python
metrics = {}
for step in steps:
    metrics.update(step.metrics or {})
```

后执行的步骤覆盖同名字段。`evaluate` 是最后一个产出指标的步骤，因此最终 `metrics` 就是评估结果；`success` 由"是否存在 `ok=False` 的步骤"决定；`total_ms` 是各步 `duration_ms` 之和（不含落盘开销）。

### 4.6 `_per_class_block`：逐类指标只从混淆矩阵来

```python
col_sums = [sum(row[j] for row in cm) for j in range(n)]
for i, row in enumerate(cm):
    support = sum(row)      # 第 i 行之和 = 该类真实样本数
    hit = row[i]            # 对角线 = 判对的数量
    recall = hit / support  # 召回 = 判对 / 真实
    precision = hit / col_sums[i]  # 精确 = 判对 / 被判成该类
    f1 = 2 * recall * precision / (recall + precision)
```

这就是全部公式。**不从 `classification_report` 的字符串里抠数**，是为了保证页面数字与混淆矩阵永远一致；测试 `tests/test_result_view.py` 专门守这个口径。

---

## 5. 四个改代码练习（做完说明你真读懂了）

### 练习 1：加一个分类工具（约 15 行）

1. `tools/models.py` 里照着 `train_decision_tree` 写一个 `train_random_forest`，用 `@tool("train_random_forest", "分类", "...", params=[...])` 注册；
2. 保存后重启，`registry.list_tools()` 会自动多一项——不需要改注册表；
3. 想在智能体里能用：在 `agent/rules.py` 的 `ALGO_ALIASES` 加一行 `("train_random_forest", ["随机森林", "random forest"])`，并在 `ALGO_DISPLAY` 补显示名；
4. 验证：`python -c "from tools.registry import list_tools; print(len(list_tools()))"` 应变成 19；再跑 `python scripts/smoke_test.py`。

### 练习 2：加一种意图（回归）

1. `agent/rules.py` 的 `build_plan` 里新增 `is_regression` 判断（关键词"回归/预测数值/房价"），放在 `is_classify` 之前；
2. 节点建议 `fill_missing → encode_categorical（如需）→ split_data → train_xxx → evaluate`；
3. 注意：现有 `evaluate` 只支持分类/聚类，回归需要新工具，否则会得到 `ok=False`——这正好用来验证"失败可读"。

### 练习 3：加一个页面

1. 新建 `ui/xxx_page.py`，暴露 `render()`；
2. `app.py` 的 `PAGES` 字典加一行 `"我的页面": xxx_page.render`，并在 import 处补模块；
3. 版式统一用 `theme.section(...)`，不要在页面里重复写 CSS；
4. 验证：切到该页无异常，且其它页切回正常（`st.session_state` 键名不要和已有页面冲突）。

### 练习 4：改指标口径

1. `tools/evaluation.py` 的 `evaluate(ctx, average="weighted")` 已暴露参数，页面/规则里传 `average="macro"` 即可；
2. 若要改默认值，同时检查 `ui/common.py` 的 `METRIC_LABELS` 与 `agent/explain.py` 的 `METRIC_LABELS` 是否需要同名词条；
3. 改完必须重跑 `python -m pytest tests -q`：`tests/test_export.py` 会校验报告里指标行是否仍完整。

---

## 6. 自测 12 题

1. 一次运行的最小产物有哪些？→ `runs/<run_id>/record.json` + 可选图；事件另记 `logs/events.jsonl`。
2. 工具之间怎么传中间结果？→ 只通过 `ctx.artifacts`，不互相传参。
3. 为什么 `split_data` 之前要先 `fill_missing`？→ `build_xy` 检测到缺失值会直接报错，且切分后填充会造成训练/测试信息泄漏。
4. `execute` 收到未知工具名会怎样？→ 返回 `ResultObj(ok=False, message="未知工具：...")`，不抛异常。
5. 失败步骤还会进档案吗？→ 会，先 append 再判断 break。
6. `metrics` 冲突时谁生效？→ 后执行的步骤覆盖前面的，通常就是 `evaluate`。
7. 没有 API Key 时 `route="B"` 会怎样？→ `runner` 直接走 `_rules_run`，返回 `route="A"`、`degraded=True`、`notices` 说明原因。
8. `record.json` 里 `trace` 存的是什么？→ 决策轨迹数组，每项 `{thought, action, observation}`，回放页逐帧展示。
9. 逐类精确率的分母是什么？→ 混淆矩阵第 i 列之和（被判成该类的总数）。
10. 日志轮转后为什么还能读到旧事件？→ `read_events` 按 `.3 → .2 → .1 → 当前文件` 合并读取。
11. 为什么首屏慢但切页快？→ 首屏付一次 pandas/sklearn/matplotlib 导入成本；切页只渲染当前页，且工具模块已加载。
12. 想让别人验证某次结果，给他什么？→ `run_id`；对方执行 `python scripts/reproduce.py <run_id>` 即可按档案重放。

答案都能在前三段找到出处；找不到说明那段还没读透。

---

## 7. 八个容易卡住的点

1. **`from core import compute_guard` 为什么必须在最前？** 它在导入 numpy/sklearn 之前设置 `OMP_NUM_THREADS=1` 等环境变量；一旦科学计算库先被导入，这些变量就不再生效。
2. **`tools/__init__.py` 里为什么看不到具体工具？** 故意的。它只导出注册表接口；真正的工具模块由 `registry.load_all()` 在需要时导入。
3. **`_LOADED` 这个全局变量安全吗？** 单进程 Streamlit 下够用；多线程并发首次调用理论上有竞态，但只会重复导入（幂等），不会产生错误状态。
4. **为什么 `datahub` 的 `loader` 是字符串？** 模块级不能出现 `from sklearn import ...`，否则启动就慢；存函数名，用 `getattr` 在需要时取。
5. **`record.json` 为什么既存 `metrics` 又存 `steps[].metrics`？** 顶层是"这次运行的汇总"，步骤级是"每步原始产出"；看板用汇总，回放用步骤级，二者同源。
6. **页面为什么不用 `classification_report`？** 避免与混淆矩阵口径不一致；逐类指标统一由矩阵推导，测试锁定。
7. **`st.session_state.setdefault` 而不是直接赋值？** Streamlit 每次交互重跑脚本，直接赋值会把用户填的 Key/模型名冲掉。
8. **为什么 `run_nodes` 的 `run_id` 参数可传？** 路线 C 失败重跑时需要"同一次运行"的连续感；默认 `None` 时自动生成新 id。

---

## 8. 出门自检

读完你应该能不看代码回答：

1. 一句话任务从输入到 `record.json`，中间经过哪五个函数？
2. 如果要让"失败步骤"也显示在对比页，需要改哪两个文件？
3. 为什么这个项目的"可复现"不是靠 Docker，而是靠档案？

能答上来，就可以动手改代码了。
