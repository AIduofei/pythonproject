"""结果看板：一次运行的结论页（烛照 / Chiaroscuro）。

可见区域：图录式页头 → 结论句 → 四个数字 → 指标走势与参数 / 混淆矩阵与步骤 → 可复现带，
页底是导出区（指标 CSV / 报告 MD / 整包 ZIP）；版式同首页令牌。
数据全部来自 runs/<run_id>/record.json，不做任何推断性补全。看板只呈现档案、不重算模型，
否则屏幕上的数会与磁盘里的档案对不上；逐类指标也只由混淆矩阵推导，与矩阵严格同口径。
依赖 observability.run_record（读档案与图片路径）、observability.export（三种导出）、
datahub（数据集显示名与旧档案类名）、core.paths（定位图片绝对路径）。
"""
from __future__ import annotations

import html
from typing import Dict, List, Optional

import streamlit as st

from core.paths import BASE_DIR
from datahub import datahub
from observability import export as run_export
from observability import run_record

CSS = """
<style>
:root{
  --amr-bg:#14110D; --amr-panel:#1E1A14; --amr-panel2:#241F18;
  --amr-hair:#3A3226; --amr-hair2:#2A241C;
  --amr-ink:#EFE7D7; --amr-ink2:#A79A84; --amr-ink3:#6E6555;
  --amr-candle:#C79A5C; --amr-candle2:#E3C08A;
  --amr-olive:#8B9A72; --amr-rust:#B0563D;
  --amr-serif:"Songti SC","STSong",SimSun,"宋体",Georgia,serif;
  --amr-sans:"Microsoft YaHei UI","Microsoft YaHei","PingFang SC",sans-serif;
  --amr-mono:"Cascadia Mono",Consolas,"SF Mono",monospace;
}
.amr{
  max-width:1120px;margin:0 auto 12px;padding:22px 26px 24px;
  background:radial-gradient(56% 40% at 18% 0%,rgba(199,154,92,.06),transparent 70%),var(--amr-bg);
  border:1px solid var(--amr-hair2);border-radius:8px;
  color:var(--amr-ink);font-family:var(--amr-sans);font-size:13.5px;line-height:1.75;
  box-shadow:0 26px 54px -34px rgba(0,0,0,.9);
}
.amr *{box-sizing:border-box;}
.amr p{margin:0;color:var(--amr-ink);}

/* 图录式页头 */
.amr-bar{display:flex;align-items:baseline;justify-content:space-between;gap:20px;padding-bottom:10px;border-bottom:1px solid var(--amr-hair2);}
.amr-mark{font-family:var(--amr-serif);font-size:12.5px;letter-spacing:.28em;color:var(--amr-candle);text-transform:uppercase;}
.amr-bar .meta{font-family:var(--amr-mono);font-size:10.5px;color:var(--amr-ink3);letter-spacing:.03em;margin-left:16px;}
.amr-bar .ok{font-size:10.5px;letter-spacing:.1em;color:var(--amr-olive);}
.amr-bar .bad{font-size:10.5px;letter-spacing:.1em;color:var(--amr-rust);}
.amr-bar .ok i,.amr-bar .bad i{display:inline-block;width:4px;height:4px;border-radius:50%;vertical-align:2px;margin-right:6px;}
.amr-bar .ok i{background:var(--amr-olive);}
.amr-bar .bad i{background:var(--amr-rust);}

.amr-head{margin-top:14px;}
.amr-head .q{font-size:11px;color:var(--amr-ink3);letter-spacing:.02em;}
.amr-head h2{
  margin:6px 0 0;font-family:var(--amr-serif);font-size:22px;font-weight:400;
  line-height:1.65;letter-spacing:.015em;color:var(--amr-ink);max-width:44em;
}
.amr-head h2 em{font-style:normal;color:var(--amr-candle2);}

/* 四个数字 */
.amr-nums{display:grid;grid-template-columns:repeat(4,1fr);margin-top:20px;border-top:1px solid var(--amr-hair);}
.amr-nums div{padding:13px 14px 12px 0;}
.amr-nums div + div{padding-left:14px;border-left:1px solid var(--amr-hair2);}
.amr-nums .k{font-size:9.5px;letter-spacing:.16em;color:var(--amr-ink3);margin-bottom:3px;}
.amr-nums .v{font-family:var(--amr-mono);font-size:26px;color:var(--amr-ink);letter-spacing:-.02em;font-variant-numeric:tabular-nums;line-height:1.15;}
.amr-nums div.best .v{color:var(--amr-candle2);}
.amr-nums .d{font-family:var(--amr-mono);font-size:9.5px;color:var(--amr-ink3);margin-top:2px;}

/* 主体两栏 */
.amr-grid{display:grid;grid-template-columns:1.35fr 1fr;gap:26px;margin-top:24px;align-items:start;}
.amr-h{font-size:9.5px;letter-spacing:.18em;color:var(--amr-ink3);padding-bottom:8px;border-bottom:1px solid var(--amr-hair2);margin-bottom:12px;display:flex;justify-content:space-between;}
.amr-h em{font-style:normal;font-family:var(--amr-mono);letter-spacing:.02em;color:var(--amr-ink2);}

.chart svg{display:block;width:100%;height:168px;}
.chart .grid-l{stroke:var(--amr-hair2);stroke-width:1;}
.chart .ln{fill:none;stroke:var(--amr-candle);stroke-width:1.2;}
.chart .dot{fill:var(--amr-panel);stroke:var(--amr-candle);stroke-width:1.2;}
.chart .dot.last{fill:var(--amr-candle2);stroke:var(--amr-candle2);}
.chart .lb{font-family:var(--amr-mono);font-size:8.5px;fill:var(--amr-ink3);letter-spacing:.02em;}
.chart .lb2{font-family:var(--amr-mono);font-size:9px;fill:var(--amr-candle2);}
.chart .empty{font-size:11.5px;color:var(--amr-ink3);font-family:var(--amr-sans);}
.chart .note{margin-top:6px;font-family:var(--amr-mono);font-size:9.5px;color:var(--amr-ink3);}

/* 步骤清单 */
.amr-steps{list-style:none;margin:0;padding:0;}
.amr-steps li{display:grid;grid-template-columns:14px minmax(0,1fr) 52px;gap:10px;align-items:baseline;padding:7px 0;border-bottom:1px solid var(--amr-hair2);}
.amr-steps li:last-child{border-bottom:0;}
.amr-steps .no{font-family:var(--amr-mono);font-size:9.5px;color:var(--amr-ink3);}
.amr-steps .tool{font-family:var(--amr-mono);font-size:10.5px;color:var(--amr-ink);}
.amr-steps .msg{font-size:10.5px;color:var(--amr-ink3);line-height:1.6;margin-top:1px;}
.amr-steps .ms{font-family:var(--amr-mono);font-size:9.5px;color:var(--amr-ink3);text-align:right;}
.amr-steps li.fail .tool{color:var(--amr-rust);}

/* 混淆矩阵：同一暖色四档 */
.amr-cmwrap{margin-bottom:20px;}
.amr-cm{display:grid;grid-template-columns:58px 1fr 1fr;gap:2px;font-size:10.5px;}
.amr-cm .hd{color:var(--amr-ink3);display:flex;align-items:flex-end;justify-content:center;padding-bottom:5px;letter-spacing:.04em;}
.amr-cm .rl{color:var(--amr-ink3);display:flex;align-items:center;letter-spacing:.04em;padding-right:10px;white-space:nowrap;}
.amr-cm .cell{
  display:flex;align-items:center;justify-content:center;
  font-family:var(--amr-mono);font-size:16px;font-variant-numeric:tabular-nums;
  padding:15px 0;
}
.amr-cmnote{margin-top:7px;font-family:var(--amr-mono);font-size:9.5px;color:var(--amr-ink3);}
.amr-mix{margin-top:3px;font-family:var(--amr-mono);font-size:9.5px;color:var(--amr-ink2);}
.amr-mix b{font-weight:400;color:var(--amr-candle2);}

/* 逐类指标小表 */
.amr-recall{margin-bottom:20px;}
.amr-recall .rhead,
.amr-recall .rrow{display:grid;grid-template-columns:minmax(46px,auto) minmax(0,1fr) 44px 42px 42px 40px;gap:9px;align-items:center;}
.amr-recall .rhead{font-size:8.5px;letter-spacing:.12em;color:var(--amr-ink3);padding-bottom:5px;border-bottom:1px solid var(--amr-hair);}
.amr-recall .rhead span{text-align:right;}
.amr-recall .rrow{padding:5px 0;border-bottom:1px solid var(--amr-hair2);}
.amr-recall .rrow:last-child{border-bottom:0;}
.amr-recall .lb{font-size:10px;color:var(--amr-ink2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.amr-recall .bar{position:relative;height:2px;background:var(--amr-hair2);}
.amr-recall .bar i{position:absolute;left:0;top:0;bottom:0;background:var(--amr-candle);}
.amr-recall .pct{font-family:var(--amr-mono);font-size:10.5px;color:var(--amr-ink);text-align:right;font-variant-numeric:tabular-nums;}
.amr-recall .pct.low{color:var(--amr-candle2);}
.amr-recall .num{font-family:var(--amr-mono);font-size:9.5px;color:var(--amr-ink2);text-align:right;font-variant-numeric:tabular-nums;}
.amr-recall .cnt{font-family:var(--amr-mono);font-size:9px;color:var(--amr-ink3);text-align:right;font-variant-numeric:tabular-nums;}

/* 参数 */
.amr-params{margin-top:16px;}
.amr-params ul{list-style:none;margin:0;padding:0;}
.amr-params li{display:grid;grid-template-columns:110px minmax(0,1fr);gap:10px;padding:5px 0;border-bottom:1px solid var(--amr-hair2);}
.amr-params .k{font-size:10px;color:var(--amr-ink3);letter-spacing:.04em;}
.amr-params .v{font-family:var(--amr-mono);font-size:10.5px;color:var(--amr-ink2);overflow-wrap:anywhere;}

/* 可复现带 */
.amr-repro{margin-top:22px;padding-top:14px;border-top:1px solid var(--amr-hair2);}
.amr-repro .cap{font-size:9.5px;letter-spacing:.18em;color:var(--amr-ink3);margin-bottom:9px;}
.amr-repro .row{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;}
.amr-repro .cell .k{font-size:9px;letter-spacing:.14em;color:var(--amr-ink3);margin-bottom:2px;}
.amr-repro .cell .v{font-family:var(--amr-mono);font-size:10px;color:var(--amr-ink2);overflow-wrap:anywhere;line-height:1.7;}
.amr-export-cap{margin:22px 0 8px;padding-top:14px;border-top:1px solid var(--amr-hair2);font-size:9.5px;letter-spacing:.18em;color:var(--amr-ink3);display:flex;align-items:baseline;gap:12px;}
.amr-export-cap em{font-style:normal;letter-spacing:.02em;font-size:10px;color:var(--amr-ink3);opacity:.8;}

/* 运行选择条 */
.st-key-amr_pick{max-width:1120px;margin:0 auto 12px;background:var(--amr-panel,#1E1A14);border:1px solid #3A3226;border-radius:7px;padding:10px 16px 12px;box-shadow:0 18px 40px -32px rgba(0,0,0,.85);}
.st-key-amr_pick label p{color:#A79A84!important;font-size:10px!important;letter-spacing:.12em!important;}
.st-key-amr_pick [data-baseweb="select"] > div{background:#241F18!important;border-color:#3A3226!important;border-radius:5px!important;}
.st-key-amr_pick [data-baseweb="select"] div,.st-key-amr_pick [data-baseweb="select"] span{color:#EFE7D7!important;font-size:12px!important;}

@media (max-width:1000px){
  .amr{padding:18px 16px;}
  .amr-grid{grid-template-columns:1fr;gap:22px;}
  .amr-nums{grid-template-columns:repeat(2,1fr);row-gap:12px;}
  .amr-nums div:nth-child(odd){padding-left:0;border-left:0;}
  .amr-repro .row{grid-template-columns:repeat(2,minmax(0,1fr));row-gap:10px;}
  .amr-head h2{font-size:18px;}
}
</style>
"""

NUM_LABELS = [
    ("accuracy", "准确率"),
    ("precision", "精确率"),
    ("recall", "召回率"),
    ("f1", "F1"),
]


def _short(text: object, limit: int = 64) -> str:
    """压成单行并限长，None 当空串处理。

    页面里的问题、参数、步骤说明统一走这里：长文本会撑破固定版式，超长时用省略号截断。
    """
    s = " ".join(str(text or "").split())
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _claim(rec: Dict) -> str:
    """挑一句本次运行自己写下的话当结论句。

    优先级：summary 里的「解读：」行 → 最后一条 evaluate 步骤的消息 → 任意最后一条消息
    → 固定兜底句。结论句必须来自档案，看板不自行编造解释。
    """
    for line in str(rec.get("summary") or "").splitlines():
        # 「解读：」行由执行链路写入，是档案里唯一经过归纳的结论文本
        if line.startswith("解读："):
            return line.replace("解读：", "").strip()
    steps = rec.get("steps") or []
    # 优先用评估步骤那句带数字的话，而不是最后一张图的“已生成”
    for s in reversed(steps):
        if s.get("tool") == "evaluate" and s.get("message"):
            return _short(s["message"], 58)
    for s in reversed(steps):
        if s.get("message"):
            return _short(s["message"], 58)
    return "本次运行已归档，可按步骤回放。"


def _history(runs: List[Dict], dataset: str, metric: str = "accuracy") -> List[float]:
    """取同一数据集的历史指标序列（按时间升序，只保留最近 10 个）。

    跨数据集的准确率不可比，所以先按 dataset 过滤；缺失或非数值直接跳过，
    不做插值补齐——图上只画真实写进档案的数。
    """
    vals = []
    # 档案按创建时间升序排，折线才是从早到晚
    for r in sorted(runs, key=lambda x: str(x.get("created_at", ""))):
        if r.get("dataset") != dataset:
            continue
        v = (r.get("metrics") or {}).get(metric)
        if isinstance(v, (int, float)):
            vals.append(float(v))
    return vals[-10:]


def _chart(values: List[float], metric: str) -> str:
    """用纯 SVG 画历史指标折线，返回 HTML 片段。

    少于两个点直接给空态文案而不补造曲线；上下留 25% 余量（至少 0.004）让首末点不贴边，
    并把纵轴夹在 [0, 1] 内；数值全部来自 _history，图本身不产生任何新数字。
    """
    if len(values) < 2:
        return (
            '<div class="chart"><p class="empty">同数据集可比的历史运行不足两次，'
            "这里不补造曲线。多跑一次即可看到走势。</p></div>"
        )
    lo, hi = min(values), max(values)
    # 留白避免折线贴边；再夹到 [0,1]，指标不会画出坐标区之外
    pad = max((hi - lo) * 0.25, 0.004)
    lo, hi = max(lo - pad, 0.0), min(hi + pad, 1.0)
    # 所有值相同会让 (v-lo)/(hi-lo) 除零，人为撑开一点高度
    if hi - lo < 1e-6:
        hi = min(lo + 0.02, 1.0)
    w, h, left, top = 520, 150, 34, 12
    step = w / (len(values) - 1)
    pts = []
    for i, v in enumerate(values):
        x = left + i * step
        y = top + (h - top - 22) * (1 - (v - lo) / (hi - lo))
        pts.append((x, y))
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    dots = "".join(
        f'<circle class="dot{" last" if i == len(pts) - 1 else ""}" cx="{x:.1f}" cy="{y:.1f}" r="{2.6 if i == len(pts) - 1 else 1.9}"/>'
        for i, (x, y) in enumerate(pts)
    )
    grid = "".join(
        f'<line class="grid-l" x1="{left}" y1="{top + i * 34}" x2="{left + w}" y2="{top + i * 34}"/>'
        for i in range(4)
    )
    ly = f"{values[-1]:.3f}"
    return (
        f'<div class="chart"><svg viewBox="0 0 560 {h}" preserveAspectRatio="none">'
        f"{grid}"
        f'<text class="lb" x="0" y="{top + 4}">{hi:.3f}</text>'
        f'<text class="lb" x="0" y="{h - 20}">{lo:.3f}</text>'
        f'<text class="lb" x="{left}" y="{h - 4}">早</text>'
        f'<text class="lb" x="{left + w}" y="{h - 4}" text-anchor="end">近</text>'
        f'<polyline class="ln" points="{poly}"/>{dots}'
        f'<text class="lb2" x="{pts[-1][0] - 6:.1f}" y="{pts[-1][1] - 8:.1f}" text-anchor="end">{ly}</text>'
        "</svg>"
        f'<p class="note">同数据集最近 {len(values)} 次运行的 {metric} · 末点为本次</p></div>'
    )


def _pct(value: Optional[float]) -> str:
    """格式化为百分比；None 显示破折号，避免把「没算出来」误读成 0%。"""
    return f"{value:.1%}" if value is not None else "—"


def _per_class_block(cm: List[List[int]], labels: List[str]) -> str:
    """逐类召回率 / 精确率 / F1，全部由混淆矩阵推导，不解析报告字符串。

    口径：行为实际、列为预测；support 取行和（该类真实样本数），hit 取对角（判对数），
    precision 的分母取列和（被判为该类的样本数）；F1 为 P/R 的调和平均，分母为 0 时留空
    （界面显示「—」），不按 0 计入。这样与本页矩阵严格同源，不从 classification_report 取数。
    """
    n = len(cm)
    # 列和＝该类被预测到的总次数，是精确率的分母
    col_sums = [sum(row[j] for row in cm) for j in range(n)]
    rows = []
    for i, row in enumerate(cm):
        # support＝行和（该类真实样本数）；hit＝对角线元素（判对数）
        support = sum(row)
        hit = row[i] if i < len(row) else 0
        # 召回＝判对 / 真实；分母为 0 表示该类没有样本，留 None 而不是 0
        recall = hit / support if support else None
        pred = col_sums[i] if i < len(col_sums) else 0
        # 精确＝判对 / 被判为该类；F1＝2PR/(P+R)，P、R 任一为空或同为 0 时不计算
        precision = hit / pred if pred else None
        f1 = None
        if recall is not None and precision is not None and recall + precision > 0:
            f1 = 2 * recall * precision / (recall + precision)
        rows.append({
            "name": labels[i] if i < len(labels) else str(i),
            "hit": hit,
            "support": support,
            "recall": recall,
            "precision": precision,
            "f1": f1,
        })
    # 最差召回用于高亮（并列时都高亮）；全对时 worst 为 1，不标低
    worst = min((r["recall"] for r in rows if r["recall"] is not None), default=None)

    body = ""
    for r in rows:
        recall = r["recall"]
        width = f"{recall * 100:.1f}%" if recall is not None else "0%"
        low = " low" if recall is not None and worst is not None and recall == worst and worst < 1 else ""
        body += (
            f'<div class="rrow"><span class="lb">{html.escape(str(r["name"]))}</span>'
            f'<span class="bar"><i style="width:{width}"></i></span>'
            f'<span class="pct{low}">{_pct(recall)}</span>'
            f'<span class="num">{_pct(r["precision"])}</span>'
            f'<span class="num">{_pct(r["f1"])}</span>'
            f'<span class="cnt">{r["hit"]}/{r["support"]}</span></div>'
        )
    return (
        '<div class="amr-recall">'
        '<div class="amr-h"><span>逐类指标</span><em>由混淆矩阵推导</em></div>'
        '<div class="rhead"><span></span><span></span><span>召回</span>'
        "<span>精确</span><span>F1</span><span>实际</span></div>"
        f"{body}</div>"
    )


def _mix_note(cm: List[List[int]], labels: List[str]) -> str:
    """标出跨类最多的一组误判：实 → 判，一行说完，不挤成两行。

    只看非对角元素（对角是判对），取其中最大值；并列时额外报告组数，
    全为 0 说明没有跨类误判。类别名直接用 cm_labels，不从报告文本里取。
    """
    n = len(cm)
    # 非对角＝误判方向，共 n×(n-1) 组
    pairs = [(i, j) for i in range(n) for j in range(n) if i != j]
    top = max((cm[i][j] for i, j in pairs), default=0)
    if top == 0:
        return '<p class="amr-mix">没有跨类误判。</p>'
    worst = [(i, j) for i, j in pairs if cm[i][j] == top]
    i, j = worst[0]
    text = f"实 <b>{html.escape(str(labels[i]))}</b> → 判 <b>{html.escape(str(labels[j]))}</b>"
    if len(worst) > 1:
        return f'<p class="amr-mix">最易混：{text} 等 {len(worst)} 组（各 {top} 例）</p>'
    return f'<p class="amr-mix">最易混：{text}（{top} 例）</p>'


def render() -> None:
    """渲染结果看板。

    分区顺序：运行选择条 → 页头（编号 / 数据集 / 路线 / 成败）→ 问题与结论句 → 四个数字
    → 左栏指标走势与参数、右栏混淆矩阵 / 逐类指标 / 步骤清单 → 可复现带 → 图片折叠区
    → 页底导出（CSV / MD / ZIP）。
    数据只取自 runs/<run_id>/record.json：没有档案时给「先去跑一次」的空态并直接返回；
    指标缺失时退回至多 4 个数值型指标；混淆矩阵不可用时右栏这两块整体不渲染，不显示占位。
    本页不写 session_state——选哪次运行由选择框自身维护，导出按钮用带 run_id 的 key 区隔。
    """
    st.markdown(CSS, unsafe_allow_html=True)

    # 只取最近 60 次：选择框用不到全量，读得越少页面越稳
    runs = run_record.list_runs(limit=60)
    if not runs:
        st.markdown(
            '<div class="amr"><p style="color:#8B8781">还没有任何运行档案。'
            "先去「智能体」跑一次，这里才有结论可看。</p></div>",
            unsafe_allow_html=True,
        )
        return

    label_by_id = {r.get("run_id"): r for r in runs}
    ids = list(label_by_id.keys())

    with st.container(key="amr_pick"):
        picked_id = st.selectbox(
            "选择一次运行", ids, index=0,
            format_func=lambda rid: (
                f"{rid} · {datahub.display_name(label_by_id[rid].get('dataset', ''))}"
                f" · {label_by_id[rid].get('created_at', '')}"
            ),
        )
    rec = label_by_id.get(picked_id) or runs[0]

    metrics = rec.get("metrics") or {}
    nums = [(k, lab, metrics.get(k)) for k, lab in NUM_LABELS if isinstance(metrics.get(k), (int, float))]
    if not nums:
        # 没有标准四指标时（纯聚类 / 降维等）退回至多 4 个数值型指标，跳过 cm_ 前缀的矩阵格
        nums = [
            (k, k, v) for k, v in list(metrics.items())[:8]
            if isinstance(v, (int, float)) and not k.startswith("cm_")
        ][:4]
    best_key = max(nums, key=lambda t: t[2])[0] if nums else None

    nums_html = ""
    # 结论值取 accuracy（没有则取最高），避免并列时随机挑一个高亮
    if any(k == "accuracy" for k, _, _ in nums):
        best_key = "accuracy"
    for key, lab, val in nums:
        cls = "best" if key == best_key else ""
        nums_html += (
            f'<div class="{cls}"><div class="k">{html.escape(lab)}</div>'
            f'<div class="v">{float(val):.3f}</div>'
            f'<div class="d">{"结论值" if key == best_key else "本次"}</div></div>'
        )
    if not nums_html:
        nums_html = '<div><div class="k">指标</div><div class="v">—</div><div class="d">本次未产出</div></div>'

    # 混淆矩阵：优先读整存的 cm + cm_labels（任意类别数），旧档案退回二分类四格
    # 逐类指标一律由下面这张矩阵推导，绝不读 classification_report 之类的报告文本
    cm = metrics.get("cm")
    cm_labels = [str(x) for x in (metrics.get("cm_labels") or [])]
    cm_html = ""
    recall_html = ""

    # 单元格色深按本矩阵峰值四档归一化，同一张矩阵内可比，不同档案之间不比较绝对深浅
    def tint(v: int, peak: int) -> str:
        r = v / peak if peak else 0
        if r >= 0.7:
            return "background:var(--amr-candle2);color:#1A1408;"
        if r >= 0.3:
            return "background:rgba(199,154,92,.40);color:var(--amr-ink);"
        if r >= 0.1:
            return "background:rgba(199,154,92,.16);color:var(--amr-ink2);"
        return "background:rgba(199,154,92,.07);color:var(--amr-ink3);"

    if isinstance(cm, list) and cm and len(cm) == len(cm[0]) and len(cm_labels) == len(cm):
        n = len(cm)
        peak = max(max(row) for row in cm) or 1
        diag = sum(cm[i][i] for i in range(n))
        total = sum(sum(row) for row in cm)
        head = '<div class="hd"></div>' + "".join(
            f'<div class="hd">预测 {html.escape(l)}</div>' for l in cm_labels
        )
        rows = ""
        for i, row in enumerate(cm):
            rows += f'<div class="rl">实 {html.escape(cm_labels[i])}</div>'
            rows += "".join(f'<div class="cell" style="{tint(v, peak)}">{v}</div>' for v in row)
        cm_html = (
            '<div class="amr-cmwrap">'
            f'<div class="amr-h"><span>混淆矩阵 · {n} 类</span><em>行＝实，列＝预测</em></div>'
            f'<div class="amr-cm" style="grid-template-columns:auto repeat({n},minmax(0,1fr));">'
            f"{head}{rows}"
            "</div>"
            f'<p class="amr-cmnote">对角 {diag} 例判对，{total - diag} 例判错；色深＝样本数</p>'
            f"{_mix_note(cm, cm_labels)}"
            "</div>"
        )
        recall_html = _per_class_block(cm, cm_labels)
    else:
        # 旧档案只存了二分类四格；类名回查数据集 meta 的 target_names，取不到就用占位名
        cm_vals = [metrics.get(k) for k in ("cm_tn", "cm_fp", "cm_fn", "cm_tp")]
        if all(isinstance(v, int) for v in cm_vals):
            tn, fp, fn, tp = cm_vals
            peak = max(cm_vals) or 1
            ds_meta = next(
                (d for d in datahub.list_datasets() if d.get("name") == rec.get("dataset")), {}
            )
            tnames = [str(x) for x in (ds_meta.get("target_names") or [])]
            c0 = tnames[0] if len(tnames) > 0 else "类0"
            c1 = tnames[1] if len(tnames) > 1 else "类1"
            cm_html = (
                '<div class="amr-cmwrap">'
                '<div class="amr-h"><span>混淆矩阵</span><em>行＝实，列＝预测</em></div>'
                '<div class="amr-cm">'
                f'<div class="hd"></div><div class="hd">预测 {html.escape(c0)}</div><div class="hd">预测 {html.escape(c1)}</div>'
                f'<div class="rl">实 {html.escape(c0)}</div>'
                f'<div class="cell" style="{tint(tn, peak)}">{tn}</div>'
                f'<div class="cell" style="{tint(fp, peak)}">{fp}</div>'
                f'<div class="rl">实 {html.escape(c1)}</div>'
                f'<div class="cell" style="{tint(fn, peak)}">{fn}</div>'
                f'<div class="cell" style="{tint(tp, peak)}">{tp}</div>'
                "</div>"
                f'<p class="amr-cmnote">对角 {tn + tp} 例判对，{fp + fn} 例判错；色深＝样本数</p>'
                f"{_mix_note([[tn, fp], [fn, tp]], [c0, c1])}"
                "</div>"
            )
            recall_html = _per_class_block([[tn, fp], [fn, tp]], [c0, c1])

    steps = rec.get("steps") or []
    steps_html = ""
    for s in steps:
        fail = " fail" if not s.get("ok", True) else ""
        ms = float(s.get("duration_ms") or 0) / 1000
        dur = f"{ms:.1f}s" if ms >= 0.05 else "<0.1s"
        steps_html += (
            f'<li class="{fail.strip()}">'
            f'<span class="no">{int(s.get("index", 0)) + 1:02d}</span>'
            f'<span><span class="tool">{html.escape(str(s.get("tool", "—")))}</span>'
            f'<div class="msg">{html.escape(_short(s.get("message", ""), 46))}</div></span>'
            f'<span class="ms">{dur}</span></li>'
        )
    if not steps_html:
        steps_html = '<li><span class="no">—</span><span><span class="tool">无步骤记录</span></span><span class="ms">—</span></li>'

    params = {}
    # 同名参数保留首次出现的值（预处理在前、模型在后），呈现当时的输入口径
    for s in steps:
        for k, v in (s.get("params") or {}).items():
            params.setdefault(k, v)
    params_html = "".join(
        f'<li><span class="k">{html.escape(str(k))}</span>'
        f'<span class="v">{html.escape(_short(v, 40))}</span></li>'
        for k, v in list(params.items())[:8]
    ) or '<li><span class="k">参数</span><span class="v">该次运行未记录显式参数</span></li>'

    hist = _history(runs, rec.get("dataset", ""), "accuracy")
    # 图数只按档案里记的 figures 统计，不扫目录，避免把别次运行的图算进来
    figs = len([f for s in steps for f in (s.get("figures") or [])])
    run_dir = f"runs/{rec.get('run_id', '')}"

    body = f"""
<div class="amr">
  <div class="amr-bar">
    <div>
      <span class="amr-mark">AutoMiner</span>
      <span class="meta">{html.escape(str(rec.get('run_id', '')))} · {html.escape(str(rec.get('dataset', '')))} · 路线 {html.escape(str(rec.get('route', '—')))}</span>
    </div>
    <div>
      {'<span class="ok"><i></i>成功</span>' if rec.get('success') else '<span class="bad"><i></i>有失败步骤</span>'}
    </div>
  </div>

  <div class="amr-head">
    <div class="q">{html.escape(_short(rec.get('question', ''), 90))}</div>
    <h2>{html.escape(_claim(rec))}</h2>
  </div>

  <div class="amr-nums">{nums_html}</div>

  <div class="amr-grid">
    <section>
      <div class="amr-h"><span>指标走势</span><em>accuracy · 最近 10 次</em></div>
      {_chart(hist, 'accuracy')}
      <div class="amr-params">
        <div class="amr-h"><span>参数</span><em>来自各步骤 params</em></div>
        <ul>{params_html}</ul>
      </div>
    </section>

    <section>
      {cm_html}{recall_html}
      <div class="amr-h"><span>步骤</span><em>{len(steps)} 步 · {rec.get('total_ms', 0) / 1000:.1f}s</em></div>
      <ul class="amr-steps">{steps_html}</ul>
    </section>
  </div>

  <div class="amr-repro">
    <div class="cap">可复现</div>
    <div class="row">
      <div class="cell"><div class="k">运行编号</div><div class="v">{html.escape(str(rec.get('run_id', '—')))}</div></div>
      <div class="cell"><div class="k">时间 / 来源</div><div class="v">{html.escape(str(rec.get('created_at', '—')))}<br/>{html.escape(str(rec.get('source', '—')))}</div></div>
      <div class="cell"><div class="k">数据规模</div><div class="v">{(rec.get('dataset_meta') or {}).get('n_rows', '—')} 行 × {(rec.get('dataset_meta') or {}).get('n_cols', '—')} 列<br/>目标 {(rec.get('dataset_meta') or {}).get('target_col') or '—'}</div></div>
      <div class="cell"><div class="k">产物</div><div class="v">{html.escape(run_dir)}/<br/>record.json · {figs} 张图</div></div>
    </div>
  </div>
</div>
"""
    clean = "\n".join(line.strip() for line in body.splitlines() if line.strip())
    st.markdown(clean, unsafe_allow_html=True)

    if figs:
        with st.expander("查看本次运行生成的原始图", expanded=False):
            # 档案里存的是相对项目根的路径；图被清理过就静默跳过，不回退去找别的文件
            for s in steps:
                for f in (s.get("figures") or []):
                    p = BASE_DIR / f
                    if p.exists():
                        st.image(str(p), caption=f, use_container_width=True)

    st.markdown(
        '<div class="amr-export-cap">导出 <em>内容只来自 record.json 与它指向的图，不重算指标</em></div>',
        unsafe_allow_html=True,
    )
    rid = str(rec.get("run_id") or "run")
    col_csv, col_md, col_zip = st.columns(3)
    col_csv.download_button(
        "指标 CSV",
        data=run_export.metrics_csv([rec]),
        file_name=f"{rid}_metrics.csv",
        mime="text/csv",
        use_container_width=True,
        key=f"dl_metrics_{rid}",
    )
    col_md.download_button(
        "运行报告 MD",
        data=run_export.report_md(rec).encode("utf-8"),
        file_name=f"{rid}_report.md",
        mime="text/markdown",
        use_container_width=True,
        key=f"dl_report_{rid}",
    )
    col_zip.download_button(
        "整包 ZIP",
        data=run_export.bundle_zip(rec),
        file_name=f"{rid}_bundle.zip",
        mime="application/zip",
        use_container_width=True,
        key=f"dl_bundle_{rid}",
    )
