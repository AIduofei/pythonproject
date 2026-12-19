"""数据集页（模块 D + 界面容器）：内置数据集入库、CSV 上传、元数据管理、目标列设置。

可见区域：左右两栏「内置 sklearn 数据集 / 上传 CSV」→ 数据集列表 → 预览与元数据 →
目标列、设为当前、删除；仓为空时只保留上方入库入口。
元数据（行列数、缺失率、特征类型）由 core.contracts.refresh_meta 依真实 DataFrame 重算，
入库或改目标列后必须重跑页面重新从磁盘读，界面才不会显示入库前的旧数字。
依赖 datahub（入库 / 查询 / 目标列 / 删除）、ui.theme（版式）、ui.errors（把异常翻译成可操作提示）。
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from datahub import datahub
from ui import errors, theme


def render() -> None:
    """渲染数据集页。

    分区顺序：页头 → 内置数据集按钮与 CSV 上传 → 数据集列表 → 预览 / 元数据 →
    目标列设置、设为当前、删除。
    数据来源是 data/datasets/ 下每个数据集目录的 meta.json 与 data.csv；
    空仓时提示先入库并直接返回；CSV 解析失败走 ui.errors 给出可操作建议，页面不中断。
    写入 session_state：dataset_name（当前数据集，载入 / 导入 / 设为当前时写入，删除时清除）。
    """
    theme.section(
        "数据集仓",
        "内置 sklearn 数据集一键入库，或上传自己的 CSV。数据集以文件形式落盘在 data/datasets/，可随时查看与调用。",
    )

    left, right = st.columns(2)

    with left:
        st.markdown("**内置 sklearn 数据集**")
        grid = st.columns(2)
        for i, name in enumerate(datahub.BUILTIN_ORDER):
            label = datahub.display_name(name)
            if grid[i % 2].button(label, key=f"load_{name}", use_container_width=True):
                meta = datahub.load_builtin(name)
                # 入库只落盘、不改“当前数据集”；这里显式设一次并 rerun，下方列表才会立刻出现
                st.session_state["dataset_name"] = name
                st.success(f"已载入 {label}（{meta['n_rows']} 行 × {meta['n_cols']} 列）")
                st.rerun()

    with right:
        st.markdown("**上传 CSV 数据集**")
        uploaded = st.file_uploader("选择 CSV 文件", type=["csv"], key="csv_uploader")
        if uploaded is not None:
            st.caption(f"已选择：{uploaded.name}（{uploaded.size / 1024:.1f} KB）")
            if st.button("导入到数据集仓", use_container_width=True):
                try:
                    meta = datahub.import_csv(uploaded.name, uploaded.getvalue())
                    # import_csv 内部已用 refresh_meta 重算行列数与缺失率；rerun 后本页从磁盘重读
                    # meta.json 才能看到这些新值，否则表格里仍是入库前的旧元数据
                    st.session_state["dataset_name"] = meta["name"]
                    st.success(f"导入成功：{meta['name']}，请在下方向该数据集设置目标列")
                    st.rerun()
                except Exception as e:  # noqa: BLE001
                    # 上传失败最常见是编码或分隔符问题，交给 errors 分类后给出可操作的动作
                    errors.show(
                        errors.classify(e),
                        f"「{uploaded.name}」没能入库：{e}",
                        detail=repr(e),
                        actions=("另存为 UTF-8 后重新上传",),
                    )

    st.divider()

    metas = datahub.list_datasets()
    if not metas:
        st.info("数据集仓为空，请先载入内置数据集或上传 CSV。")
        return

    st.markdown("**数据集列表**")
    table = pd.DataFrame([{
        "数据集": m.get("name"),
        "名称": m.get("display"),
        "来源": m.get("source"),
        "行数": m.get("n_rows"),
        "列数": m.get("n_cols"),
        "缺失率": m.get("missing_rate"),
        "目标列": m.get("target_col") or "未设置",
    } for m in metas])
    st.dataframe(table, hide_index=True, use_container_width=True)

    names = [m["name"] for m in metas]
    # 默认停在当前数据集上；若它已被删除（不在列表里）则退回第一个，避免下标越界
    default_index = names.index(st.session_state.get("dataset_name")) if st.session_state.get("dataset_name") in names else 0
    selected = st.selectbox(
        "查看 / 管理数据集", names, index=default_index,
        format_func=lambda n: f"{n}（{datahub.display_name(n)}）",
    )
    ds = datahub.get_dataset(selected)

    col_a, col_b = st.columns([3, 2])
    with col_a:
        st.markdown("**数据预览（前 20 行）**")
        st.dataframe(ds.df.head(20), use_container_width=True)
        st.caption(f"共 {ds.meta.get('n_rows')} 行 × {ds.meta.get('n_cols')} 列；"
                   f"数值特征 {len(ds.meta.get('numeric_cols', []))} 个，"
                   f"类别特征 {len(ds.meta.get('categorical_cols', []))} 个")

    with col_b:
        st.markdown("**元数据**")
        st.write(f"- 行列数：{ds.meta.get('n_rows')} × {ds.meta.get('n_cols')}")
        st.write(f"- 缺失率：{ds.meta.get('missing_rate')}")
        st.write(f"- 来源：{ds.meta.get('source')}")
        st.write(f"- 描述：{ds.meta.get('description', '')}")

        columns = ["（不设置）"] + list(ds.df.columns)
        # 目标列是分类与评估取 y 的唯一依据，tools.common.target_col 读不到会直接报错，
        # 所以在这里单独给出设置入口，而不是等工具执行失败再回来改
        current_target = ds.meta.get("target_col")
        idx = columns.index(current_target) if current_target in columns else 0
        chosen = st.selectbox("目标列（分类/评估依赖）", columns, index=idx, key=f"target_{selected}")
        if st.button("保存目标列", use_container_width=True):
            datahub.set_target(selected, None if chosen == "（不设置）" else chosen)
            st.success("目标列已保存")
            st.rerun()

        b1, b2 = st.columns(2)
        if b1.button("设为当前数据集", use_container_width=True):
            st.session_state["dataset_name"] = selected
            st.success("已设为当前数据集")
            st.rerun()

        confirm = st.checkbox("确认删除该数据集", key=f"del_confirm_{selected}")
        # 删除不可撤销，先勾选确认；删掉的若是当前数据集，同步清掉 session，避免其它页读到空引用
        if b2.button("删除数据集", use_container_width=True, disabled=not confirm):
            datahub.delete_dataset(selected)
            if st.session_state.get("dataset_name") == selected:
                st.session_state.pop("dataset_name", None)
            st.success("已删除")
            st.rerun()
