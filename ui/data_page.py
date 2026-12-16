"""数据集页（模块 D + 界面容器）：内置数据集入库、CSV 上传、元数据管理、目标列设置。"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from datahub import datahub
from ui import errors, theme


def render() -> None:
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
                    st.session_state["dataset_name"] = meta["name"]
                    st.success(f"导入成功：{meta['name']}，请在下方向该数据集设置目标列")
                    st.rerun()
                except Exception as e:  # noqa: BLE001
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
        if b2.button("删除数据集", use_container_width=True, disabled=not confirm):
            datahub.delete_dataset(selected)
            if st.session_state.get("dataset_name") == selected:
                st.session_state.pop("dataset_name", None)
            st.success("已删除")
            st.rerun()
