"""首页：任务总览（烛照 / Chiaroscuro）。

职责：一屏交代三件事——现在到哪一步、最值得看的结果是什么、下一步该点哪里；
本页只做汇总与排版，不执行任何挖掘逻辑。

视觉令牌见 ui/theme.py：暗场基座 + 唯一暖光边焦点面板。
数据全部来自真实仓库：datahub.list_datasets() 与 observability.list_runs()。

为何这样设计：三段式对应新手最常卡住的三问，所以版式固定成「暗部索引 / 暖光现状 / 半暗洞察」，
只把当前任务放进唯一亮面，其余压暗，视线自然先落在「现在」；空态也照这副骨架渲染，
用文案补上「下一步做什么」，用户不会停在空白页前。

上下游契约：由 app.py 在导航之前调用 render()（首页常驻）；依赖 datahub.list_datasets /
datahub.display_name、observability.run_record.list_runs 与 session_state 的 dataset_name 键。
本页自带 CSS 全部挂在 .amx / .st-key-amx_actions 前缀下，不修改 theme.py 的令牌。
"""
from __future__ import annotations

import html
from typing import Dict, List, Optional

import streamlit as st

from datahub import datahub
from observability import run_record

CSS = """
<style>
/* 本页自带一套 amx 前缀令牌：只服务首页，与 ui/theme.py 的全局令牌并存而不互相覆盖 */
:root{
  --amx-bg:#14110D; --amx-bg2:#181510;
  --amx-panel:#1E1A14; --amx-panel2:#241F18;
  --amx-hair:#3A3226; --amx-hair2:#2A241C;
  --amx-ink:#EFE7D7; --amx-ink2:#A79A84; --amx-ink3:#6E6555;
  --amx-candle:#C79A5C; --amx-candle2:#E3C08A;
  --amx-olive:#8B9A72; --amx-rust:#B0563D;
  --amx-serif:"Songti SC","STSong",SimSun,"宋体",Georgia,serif;
  --amx-sans:"Microsoft YaHei UI","Microsoft YaHei","PingFang SC",sans-serif;
  --amx-mono:"Cascadia Mono",Consolas,"SF Mono",monospace;
}
.amx{
  position:relative;
  max-width:1120px;margin:0 auto 14px;padding:22px 26px 24px;
  background:radial-gradient(58% 42% at 22% 4%,rgba(199,154,92,.055),transparent 70%),var(--amx-bg);
  border:1px solid var(--amx-hair2);border-radius:8px;
  color:var(--amx-ink);font-family:var(--amx-sans);font-size:13.5px;line-height:1.75;
  box-shadow:0 26px 54px -34px rgba(0,0,0,.9);box-sizing:border-box;
}
.amx *{box-sizing:border-box;}
.amx p{margin:0;color:var(--amx-ink);}
.amx a{color:var(--amx-candle);text-decoration:none;}

/* 顶栏 */
.amx-bar{
  display:flex;align-items:baseline;justify-content:space-between;gap:22px;
  padding-bottom:11px;border-bottom:1px solid var(--amx-hair2);
}
.amx-mark{font-family:var(--amx-serif);font-size:12.5px;letter-spacing:.28em;color:var(--amx-candle);text-transform:uppercase;}
.amx-crumb{font-size:11.5px;color:var(--amx-ink3);letter-spacing:.04em;margin-left:16px;}
.amx-crumb b{font-weight:400;color:var(--amx-ink2);font-family:var(--amx-mono);font-size:11px;}
.amx-state{display:flex;align-items:baseline;gap:15px;font-size:10.5px;letter-spacing:.08em;color:var(--amx-ink3);}
.amx-state .on{color:var(--amx-candle2);}
.amx-state .dot{display:inline-block;width:4px;height:4px;border-radius:50%;background:var(--amx-candle2);vertical-align:2px;margin-right:6px;}
.amx-state .mono{font-family:var(--amx-mono);font-size:11px;color:var(--amx-ink2);}

/* 三栏 */
.amx-grid{
  display:grid;grid-template-columns:84px minmax(0,1fr) 272px;gap:22px;
  margin-top:22px;align-items:start;
}
.amx-hist{opacity:.28;}
.amx-hist .cap{font-family:var(--amx-serif);font-size:9.5px;letter-spacing:.22em;color:var(--amx-ink3);margin-bottom:12px;}
.amx-hist ul{list-style:none;margin:0;padding:0;}
.amx-hist li{font-family:var(--amx-mono);font-size:9.5px;color:var(--amx-ink2);padding:7px 0;border-top:1px solid var(--amx-hair2);letter-spacing:.02em;line-height:1.5;}
.amx-hist li span{display:block;color:var(--amx-ink3);font-size:8.5px;letter-spacing:.06em;}

/* 主光：唯一暖光边 */
.amx-lit{
  padding:1px;border-radius:7px;
  background:linear-gradient(142deg,rgba(240,209,160,.78) 0%,rgba(214,168,105,.30) 24%,rgba(72,61,45,.9) 56%,rgba(42,36,28,1) 100%);
  box-shadow:0 26px 54px -30px rgba(0,0,0,.95),0 2px 6px rgba(0,0,0,.5);
}
.amx-lit > .in{
  background:
    linear-gradient(178deg,rgba(199,154,92,.07),rgba(199,154,92,0) 26%),
    linear-gradient(178deg,var(--amx-panel2),var(--amx-panel) 46%);
  border-radius:6px;padding:18px 22px 16px;
  box-shadow:inset 0 1px 0 rgba(240,209,160,.10);
}
.amx-task{display:flex;align-items:flex-start;justify-content:space-between;gap:18px;}
.amx-task h2{margin:0;font-family:var(--amx-serif);font-size:21px;font-weight:400;letter-spacing:.02em;color:var(--amx-ink);line-height:1.4;}
.amx-task .sub{margin-top:4px;font-family:var(--amx-mono);font-size:10px;color:var(--amx-ink3);letter-spacing:.04em;}
.amx-task .no{font-family:var(--amx-mono);font-size:10.5px;color:var(--amx-candle);letter-spacing:.06em;white-space:nowrap;padding-top:4px;}

/* 五道工序刻度尺 */
.amx-ruler{margin-top:18px;}
.amx-ruler ol{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(5,1fr);}
.amx-ruler li{position:relative;padding-top:13px;border-top:1px solid var(--amx-hair);}
.amx-ruler li::before{content:"";position:absolute;left:0;top:-3px;width:5px;height:5px;border-radius:50%;background:var(--amx-hair);border:1px solid var(--amx-bg);}
.amx-ruler li.done{border-top-color:rgba(199,154,92,.5);}
.amx-ruler li.done::before{background:var(--amx-candle);}
.amx-ruler li.now{border-top-color:var(--amx-candle2);}
.amx-ruler li.now::before{background:var(--amx-candle2);box-shadow:0 0 0 3px rgba(227,192,138,.12);}
.amx-ruler li.fail{border-top-color:rgba(176,86,61,.7);}
.amx-ruler li.fail::before{background:var(--amx-rust);}
.amx-ruler b{display:block;font-size:11.5px;font-weight:400;letter-spacing:.02em;color:var(--amx-ink3);}
.amx-ruler li.done b{color:var(--amx-ink2);}
.amx-ruler li.now b{color:var(--amx-ink);}
.amx-ruler span{display:block;font-family:var(--amx-mono);font-size:9.5px;color:var(--amx-ink3);margin-top:2px;}

/* 参数标本 */
.amx-spec{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));margin-top:18px;border-top:1px solid var(--amx-hair2);}
.amx-spec div{padding:11px 12px 0 0;}
.amx-spec div + div{padding-left:12px;border-left:1px solid var(--amx-hair2);}
.amx-spec .k{font-size:9.5px;letter-spacing:.14em;color:var(--amx-ink3);margin-bottom:4px;}
.amx-spec .v{font-family:var(--amx-mono);font-size:12.5px;color:var(--amx-ink);letter-spacing:-.01em;}
.amx-spec .v small{font-size:10px;color:var(--amx-ink3);margin-left:3px;}

/* 上次运行的工序耗时 */
.amx-dur{margin-top:14px;padding-top:11px;border-top:1px solid var(--amx-hair2);}
.amx-dur .h{display:flex;justify-content:space-between;align-items:baseline;font-size:9.5px;letter-spacing:.14em;color:var(--amx-ink3);margin-bottom:6px;}
.amx-dur .h em{font-style:normal;font-family:var(--amx-mono);font-size:10px;letter-spacing:.02em;color:var(--amx-ink2);}
.amx-dur svg{display:block;width:100%;height:34px;}
.amx-dur .ln{fill:none;stroke:var(--amx-candle);stroke-width:1;opacity:.8;}
.amx-dur .base{stroke:var(--amx-hair);stroke-width:1;stroke-dasharray:3 4;}
.amx-dur .pt{fill:var(--amx-candle2);}
.amx-dur .lb{font-family:var(--amx-mono);font-size:8.5px;fill:var(--amx-ink3);}

/* 日志暗带 */
.amx-log{margin-top:13px;padding-top:10px;border-top:1px solid var(--amx-hair2);font-family:var(--amx-mono);font-size:10.5px;line-height:1.9;color:var(--amx-ink3);}
.amx-log b{font-weight:400;color:var(--amx-ink2);}
.amx-log span{color:#5A5245;margin-right:8px;}

.amx-foot{display:flex;align-items:center;justify-content:space-between;gap:14px;margin-top:14px;padding-top:11px;border-top:1px solid var(--amx-hair2);font-size:11.5px;color:var(--amx-ink3);}
.amx-foot b{font-weight:400;color:var(--amx-candle);}

/* 洞察（半暗） */
.amx-ins .cap{font-family:var(--amx-serif);font-size:9.5px;letter-spacing:.22em;color:var(--amx-ink3);padding-bottom:10px;border-bottom:1px solid var(--amx-hair2);margin-bottom:14px;}
.amx-ins .claim{margin:0 0 16px;font-family:var(--amx-serif);font-size:14.5px;line-height:1.95;letter-spacing:.01em;color:var(--amx-ink);}
.amx-ins .claim em{font-style:normal;color:var(--amx-candle2);}
.amx-ins ul{list-style:none;margin:0;padding:0;}
.amx-ins li{display:grid;grid-template-columns:minmax(0,1fr) 52px;gap:9px;align-items:center;padding:6px 0;}
.amx-ins .n{font-size:10px;color:var(--amx-ink2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.amx-ins .t{height:1px;background:var(--amx-hair);position:relative;margin-top:4px;}
.amx-ins .t i{position:absolute;left:0;top:0;height:1px;background:var(--amx-candle);}
.amx-ins .p{text-align:right;font-family:var(--amx-mono);font-size:10px;color:var(--amx-candle);}
.amx-ins .src{margin-top:13px;padding-top:10px;border-top:1px solid var(--amx-hair2);font-family:var(--amx-mono);font-size:9.5px;line-height:1.85;color:var(--amx-ink3);letter-spacing:.02em;}
.amx-ins .src b{font-weight:400;color:var(--amx-ink2);}

/* 数据仓表 */
.amx-ware{margin-top:20px;padding-top:16px;border-top:1px solid var(--amx-hair2);}
.amx-ware .hh{display:flex;align-items:flex-end;justify-content:space-between;gap:20px;margin-bottom:10px;}
.amx-ware h3{margin:0;font-family:var(--amx-serif);font-size:14px;font-weight:400;letter-spacing:.04em;color:var(--amx-ink);}
.amx-ware .hh span{font-size:11px;color:var(--amx-ink3);}
.amx-tb .hd{display:grid;grid-template-columns:minmax(0,1fr) 156px 118px 84px;gap:14px;padding:0 0 7px;font-size:9.5px;letter-spacing:.14em;color:var(--amx-ink3);border-bottom:1px solid var(--amx-hair);}
.amx-tb .r{display:grid;grid-template-columns:minmax(0,1fr) 156px 118px 84px;gap:14px;align-items:center;padding:10px 0;border-bottom:1px solid var(--amx-hair2);}
.amx-tb .r:last-child{border-bottom:0;}
.amx-tb .nm{font-size:12.5px;color:var(--amx-ink);display:flex;align-items:baseline;gap:8px;}
.amx-tb .nm i{font-style:normal;font-family:var(--amx-mono);font-size:9px;color:var(--amx-ink3);letter-spacing:.04em;border:1px solid var(--amx-hair);border-radius:3px;padding:1px 4px;}
.amx-tb .mt{font-family:var(--amx-mono);font-size:10.5px;color:var(--amx-ink3);}
.amx-tb .tr{height:2px;background:var(--amx-hair2);position:relative;}
.amx-tb .tr i{position:absolute;left:0;top:0;height:2px;background:var(--amx-candle);}
.amx-tb .n{text-align:right;font-family:var(--amx-mono);font-size:12px;color:var(--amx-ink2);}
.amx-tb .n small{font-size:9.5px;color:var(--amx-ink3);margin-left:2px;}
.amx-tb .r.cur{background:rgba(199,154,92,.055);}
.amx-tb .r.cur .nm{color:var(--amx-candle2);}

/* 操作条 */
/* 挂在 .st-key-amx_actions 上：该类名来自 st.container(key=...)，样式只作用于首页这条操作条，
   不会波及其它页面的 selectbox 与按钮 */
.st-key-amx_actions{
  max-width:1120px;margin:0 auto;
  background:var(--amx-panel,#1E1A14);border:1px solid #3A3226;border-radius:7px;
  padding:12px 18px 14px;
  box-shadow:0 18px 40px -32px rgba(0,0,0,.85);
}
.st-key-amx_actions label p{color:#A79A84!important;font-size:10.5px!important;letter-spacing:.12em!important;}
.st-key-amx_actions [data-baseweb="select"] > div{
  background:#241F18!important;border-color:#3A3226!important;border-radius:5px!important;
}
.st-key-amx_actions [data-baseweb="select"] div,
.st-key-amx_actions [data-baseweb="select"] span{color:#EFE7D7!important;}
.st-key-amx_actions .stButton > button{
  background:#C79A5C!important;border-color:#C79A5C!important;color:#1A1408!important;
  border-radius:5px!important;font-weight:600!important;
}
.st-key-amx_actions .stButton > button p{color:#1A1408!important;}

@media (max-width:1000px){
  .amx{padding:18px 16px 18px;}
  .amx-grid{grid-template-columns:1fr;gap:24px;}
  .amx-hist{display:none;}
  .amx-spec{grid-template-columns:repeat(2,minmax(0,1fr));row-gap:12px;}
  .amx-spec div:nth-child(odd){padding-left:0;border-left:0;}
  .amx-task{flex-direction:column;gap:5px;}
  .amx-tb .hd,.amx-tb .r{grid-template-columns:minmax(0,1fr) 84px;gap:6px 12px;}
  .amx-tb .hd span:nth-child(2),.amx-tb .hd span:nth-child(3),
  .amx-tb .r .mt,.amx-tb .r .tr{display:none;}
}
</style>
"""

STEPS = ["读取画像", "清洗", "特征", "建模", "评估"]
METRIC_LABELS = {
    "accuracy": "准确率", "precision": "精确率", "recall": "召回率",
    "f1": "F1", "silhouette": "轮廓系数", "r2": "R²", "mse": "MSE",
    "inertia": "惯性", "auc": "AUC",
}


def _num(v: object) -> str:
    """把数字变成面板里的拟字：整数取千分位、小数按是否小于 1 决定三位还是两位精度。

    非数值（如占位的「—」或字符串元信息）原样转义返回，避免 None 进到数字位被格式化成怪值。
    """
    if isinstance(v, (int, float)):
        # 指标类数值多落在 0-1，保留三位才有区分度；行数、列数等大于 1 的取两位即可。
        if isinstance(v, float):
            return f"{v:.3f}" if v < 1 else f"{v:.2f}"
        return f"{v:,}"
    return html.escape(str(v))


def _short(text: str, limit: int = 150) -> str:
    """压成单行并截到 limit 个字符，超出补省略号。

    日志暗带与洞察栏都很窄，长句或换行会把整块版式撑破，所以先合并空白再截断。
    """
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _claim(summary: str, last: Optional[Dict]) -> str:
    """取一句人话结论：输入运行摘要与最近一次运行，输出适合窄栏的一句话。

    优先「解读」行，且只保留第一句，避免在窄栏里断成碎片；没有「解读」就退回最后一步的
    message，再没有就给一句兜底——保证这里永远有一句话，不会出现空白段落。
    """
    if last is None:
        return "还没有任何运行记录。选一套数据、点一次开始，这条走廊才会亮起来。"
    text = ""
    for line in str(summary or "").splitlines():
        if line.startswith("解读："):
            text = line.replace("解读：", "").strip()
            break
    if not text:
        for step in reversed(last.get("steps") or []):
            if step.get("message"):
                text = step["message"]
                break
    if not text:
        return "本次运行已完成，指标见上，全过程可回放。"
    head = text.split("。")[0]
    return head if 8 <= len(head) <= 46 else _short(text, 44)


def _strip(text: str) -> str:
    """HTML 转义后原样返回：用于来自数据集元信息与用户输入的文本，防止尖括号改写在注入的 HTML 里变成标签。"""
    return html.escape(text)


def render() -> None:
    """渲染首页：数据来源 + 三段版式 + 空态处理。

    数据来源：datahub.list_datasets() 提供数据仓与当前任务元信息，run_record.list_runs(limit=40)
    提供最近运行、工序耗时与洞察指标；全部来自真实仓库，不准备任何演示常量。

    三段版式：左栏「近期」是压暗的运行索引；中间暖光面板回答「现在到哪一步」（标题、五道工序
    刻度尺、参数标本、耗时折线、日志暗带）；右栏「关键洞察」回答「最值得看的结果」（一句结论
    加前三指标）；底部数据仓表与操作条负责「下一步做什么」（选数据集、设为当前任务）。

    空态处理：数据仓为空或没有运行记录时骨架照常渲染，用占位文案说明下一步，
    不隐藏面板、不留空白页，也不伪造数字。
    """
    st.markdown(CSS, unsafe_allow_html=True)

    datasets: List[Dict] = datahub.list_datasets()
    runs: List[Dict] = run_record.list_runs(limit=40)
    current = st.session_state.get("dataset_name")
    if not current and datasets:
        # 侧边栏还没选数据集时先指向第一套：首页必须有一块可说的亮面，而不是空面板。
        current = datasets[0]["name"]
    cur_meta = next((d for d in datasets if d["name"] == current), None)

    dataset_runs = [r for r in runs if r.get("dataset") == current]
    # 优先当前数据集的最近一次运行；没有就跑全仓最近一次，避免面板在有运行时仍然空着。
    last = dataset_runs[0] if dataset_runs else (runs[0] if runs else None)
    # 洞察优先取“有指标”的最近一次，避免选到只画了一张图的单步运行
    insight_run = next((r for r in dataset_runs if r.get("metrics")), None) or next(
        (r for r in runs if r.get("metrics")), None
    )

    # ---- 主光面板：当前任务 ----
    if cur_meta:
        title = cur_meta.get("display") or cur_meta["name"]
        target = cur_meta.get("target_col") or "未设定"
        classes = cur_meta.get("target_names") or []
        class_txt = f"{len(classes)} 类" if classes else "—"
        sub = (
            f"{cur_meta['name']}.csv · {cur_meta.get('n_rows', '—')} × {cur_meta.get('n_cols', '—')}"
            f" · 目标列 {target} · 来源 {cur_meta.get('source', '—')}"
        )
        head_no = f"{len(dataset_runs)} 次运行"
    else:
        title, target, class_txt, sub, head_no = "尚未选择数据集", "—", "—", "数据仓为空，请先上传或载入内置数据集", "0 次运行"

    ruler_items = []
    last_steps = (last or {}).get("steps") or []
    # 五道工序按 index 对齐最近一次运行：对不上的说明这一步没跑到，标「待执行」而不是留空，
    # 这样刻度尺始终是五格，用户能看出流程还有多长。
    for i, name in enumerate(STEPS):
        rec = next((s for s in last_steps if s.get("index") == i), None)
        if rec is None:
            cls, tm = "", "待执行"
        else:
            # 用记录里的 ok 标记判断成败，而不是去猜异常：运行记录落到 JSON 的只有这个布尔值。
            ok = rec.get("ok", True)
            cls = "done" if ok else "fail"
            tm = f"{rec.get('duration_ms', 0) / 1000:.1f}s" if rec.get("duration_ms") is not None else "—"
        ruler_items.append(
            f'<li class="{cls}"><b>{name}</b><span>{tm}</span></li>'
        )
    ruler_html = ""
    if last_steps:
        ruler_html = (
            '<div class="amx-ruler"><ol>' + "".join(ruler_items) + "</ol></div>"
        )

    spec = (
        f'<div class="amx-spec">'
        f'<div><div class="k">数据</div><div class="v">{_num((cur_meta or {}).get("n_rows", "—"))}'
        f'<small>× {_num((cur_meta or {}).get("n_cols", "—"))}</small></div></div>'
        f'<div><div class="k">目标列</div><div class="v">{_strip(target)}</div></div>'
        f'<div><div class="k">类别</div><div class="v">{class_txt}</div></div>'
        f'<div><div class="k">历史运行</div><div class="v">{len(dataset_runs)}<small>次</small></div></div>'
        f"</div>"
    )

    # 上次运行的工序耗时（真实 duration_ms）
    dur_html = ""
    # 至少三步才画折线：一两个点时折线退化成斜线，反而看不出工序之间的耗时差异。
    if len(last_steps) >= 3:
        # 耗时下限取 1ms：全 0 时 peak 为 0，下面按峰值归一化的坐标会算出非法值。
        durs = [max(float(s.get("duration_ms") or 0), 1.0) for s in last_steps]
        peak = max(durs)
        n = len(durs)
        pts = []
        for i, d in enumerate(durs):
            x = 8 + (540 * i / max(n - 1, 1))
            y = 28 - (22 * d / peak)
            pts.append(f"{x:.0f},{y:.0f}")
        poly = " ".join(pts)
        labels = "".join(
            f'<text class="lb" x="{float(p.split(",")[0]):.0f}" y="33" text-anchor="middle">'
            f'{float(s.get("duration_ms") or 0) / 1000:.1f}</text>'
            for p, s in zip(pts, last_steps)
        )
        dur_html = (
            '<div class="amx-dur">'
            f'<div class="h"><span>上次运行的工序耗时 · 秒</span><em>合计 {last.get("total_ms", 0) / 1000:.1f}s</em></div>'
            '<svg viewBox="0 0 556 36" preserveAspectRatio="none">'
            '<line class="base" x1="0" y1="28" x2="556" y2="28"/>'
            f'<polyline class="ln" points="{poly}"/>'
            + "".join(
                f'<circle class="pt" cx="{p.split(",")[0]}" cy="{p.split(",")[1]}" r="1.8"/>' for p in pts
            )
            + labels
            + "</svg></div>"
        )

    log_html = ""
    if last_steps:
        rows = []
        # 暗带只放前三步：这里是「刚才发生了什么」的摘要，完整日志在运行回放页。
        for s in last_steps[:3]:
            tool = html.escape(str(s.get("tool", "")))
            msg = html.escape(_short(s.get("message", ""), 58))
            stamp = f'{float(s.get("duration_ms") or 0) / 1000:.1f}s'
            rows.append(f"<div><span>{stamp}</span><b>{tool}</b>　{msg}</div>")
        log_html = '<div class="amx-log">' + "".join(rows) + "</div>"

    # 洞察：真实指标
    metrics = (insight_run or {}).get("metrics") or {}
    # 排序键把两类指标统一成「越大越靠前」：0-1 区间（准确率、F1 等）本身就是越大越好，
    # 大于 1 的（MSE、惯性等误差类）取负号反向，否则误差大的反而排到前三。
    top = sorted(
        ((k, v) for k, v in metrics.items() if isinstance(v, (int, float))),
        key=lambda kv: kv[1] if kv[1] <= 1 else -kv[1],
        reverse=True,
    )[:3]
    ev_html = ""
    for k, v in top:
        # 指标条只表达 0-1 的相对量；超过 1 的指标没法按比例画，直接给满格，避免条形挤成一条缝。
        width = min(max(float(v), 0), 1) * 100 if v <= 1 else 100
        ev_html += (
            f'<li><div><div class="n">{METRIC_LABELS.get(k, k)}</div>'
            f'<div class="t"><i style="width:{width:.0f}%"></i></div></div>'
            f'<div class="p">{float(v):.3f}</div></li>'
        )
    if not ev_html:
        ev_html = '<li><div><div class="n">这次运行没有产出指标</div><div class="t"></div></div><div class="p">—</div></li>'

    src_html = ""
    if insight_run:
        src_html = (
            '<div class="src">'
            f'运行 <b>{html.escape(str(insight_run.get("run_id", "")))}</b><br/>'
            f'{html.escape(str(insight_run.get("created_at", "")))} · 路线 <b>{html.escape(str(insight_run.get("route", "—")))}</b>'
            f' · {html.escape(str(insight_run.get("source", "—")))}<br/>'
            f'共 {insight_run.get("node_count", 0)} 步 · {insight_run.get("total_ms", 0) / 1000:.1f}s'
            "</div>"
        )

    # 暗部：近期运行
    # 只留 5 条：条目再多也读不过来，还会把中间的暖光面板挤窄。
    hist_items = "".join(
        f'<li>{html.escape(str(r.get("run_id", ""))[-9:])}'
        f'<span>{html.escape(r.get("dataset", "—"))}</span></li>'
        for r in runs[:5]
    ) or "<li>—<span>无记录</span></li>"

    # 数据仓
    # 行数横线以最大样本量为满格：跨数据集比较时，长度差才能被看出来。
    peak_rows = max((d.get("n_rows") or 1) for d in datasets) if datasets else 1
    ware_rows = ""
    for d in datasets:
        rows_n = d.get("n_rows") or 0
        width = (rows_n / peak_rows) * 100 if peak_rows else 0
        names = d.get("target_names") or []
        cls = "r cur" if d["name"] == current else "r"
        ware_rows += (
            f'<div class="{cls}">'
            f'<div class="nm">{html.escape(d.get("display") or d["name"])}<i>{html.escape(d["name"])}</i></div>'
            f'<div class="mt">{d.get("n_cols", "—")} 列 · {len(names) if names else "—"} 类 · '
            f'{html.escape(str(d.get("target_col") or "未设目标"))}</div>'
            f'<div class="tr"><i style="width:{width:.0f}%"></i></div>'
            f'<div class="n">{_num(rows_n)}<small>行</small></div>'
            f"</div>"
        )
    if not ware_rows:
        ware_rows = '<div class="r"><div class="nm">数据仓为空</div><div class="mt">—</div><div class="tr"></div><div class="n">0</div></div>'

    # 成功数与顶部状态同源，都读记录里的 success 字段，避免两处口径不一致。
    ok_runs = sum(1 for r in runs if r.get("success"))
    # 整段 HTML 手拼：所有来自仓库与用户输入的文本在上面都已 html.escape，防止数据集名里的尖括号破坏结构。
    body = f"""
<div class="amx">
  <div class="amx-bar">
    <div>
      <span class="amx-mark">AutoMiner</span>
      <span class="amx-crumb">最近运行 <b>{html.escape(str((runs[0] if runs else {}).get('run_id', '—'))[-11:])}</b></span>
    </div>
    <div class="amx-state">
      <span class="on"><span class="dot"></span>{'就绪' if cur_meta else '待选择'}</span>
      <span>{len(datasets)} 套数据</span>
      <span class="mono">{ok_runs}/{len(runs)} 次成功</span>
    </div>
  </div>

  <div class="amx-grid">
    <aside class="amx-hist">
      <div class="cap">近期</div>
      <ul>{hist_items}</ul>
    </aside>

    <section class="amx-lit">
      <div class="in">
        <div class="amx-task">
          <div>
            <h2>{html.escape(str(title))}</h2>
            <div class="sub">{html.escape(str(sub))}</div>
          </div>
          <div class="no">{head_no}</div>
        </div>
        {ruler_html}
        {spec}
        {dur_html}
        {log_html}
        <div class="amx-foot">
          <span>选好数据后，到下方「智能体」或者「手动流程」开始</span>
          <b>下一步 →</b>
        </div>
      </div>
    </section>

    <aside class="amx-ins">
      <div class="cap">关键洞察 · 最近一次</div>
      <p class="claim">{html.escape(_claim((insight_run or {}).get('summary', ''), insight_run))}</p>
      <ul>{ev_html}</ul>
      {src_html}
    </aside>
  </div>

  <div class="amx-ware">
    <div class="hh">
      <h3>数据仓</h3>
      <span>橙色标记为当前任务使用的数据集 · 横线长度＝样本量</span>
    </div>
    <div class="amx-tb">
      <div class="hd"><span>数据集</span><span>结构</span><span>规模</span><span style="text-align:right">行数</span></div>
      {ware_rows}
    </div>
  </div>
</div>
"""
    # Markdown 会把缩进 ≥4 空格的行当代码块、把空行打断 HTML 块：
    # 去掉缩进与空行后再注入，保证整段被当作原始 HTML。
    clean = "\n".join(line.strip() for line in body.splitlines() if line.strip())
    st.markdown(clean, unsafe_allow_html=True)

    # 操作条：这是整页唯一的暖光按钮，答案直接落在「下一步做什么」。
    with st.container(key="amx_actions"):
        c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
        with c1:
            names = [d["name"] for d in datasets]
            # 当前数据集可能已被删除或改名，名字不在列表里就退回第 0 项，避免 index 越界报错。
            idx = names.index(current) if current in names else 0
            picked = st.selectbox(
                "选择当前任务的数据集", names, index=idx if names else None,
                format_func=datahub.display_name, label_visibility="visible",
            ) if names else None
        with c2:
            if st.button("设为当前任务", type="primary", use_container_width=True) and picked:
                st.session_state["dataset_name"] = picked
                # 立刻 rerun：上面所有面板读的都是 session_state 里的名字，重跑一次才会切成新数据集。
                st.rerun()
