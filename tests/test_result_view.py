"""结果看板的派生指标测试：逐类指标只从混淆矩阵算，口径必须与矩阵一致。

这里直接 import ui.result_page 的私有函数，是为了把"公式"当成纯函数测；
不经过 Streamlit 渲染，避免测试受界面环境影响。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import compute_guard  # noqa: E402,F401  必须早于 sklearn/matplotlib

from ui.result_page import _mix_note, _per_class_block  # noqa: E402

WINE_CM = [[11, 1, 0], [0, 14, 0], [0, 1, 9]]
WINE_LABELS = ["class_0", "class_1", "class_2"]


def test_per_class_block_three_classes():
    html = _per_class_block(WINE_CM, WINE_LABELS)
    # 召回：11/12、14/14、9/10
    assert "91.7%" in html and "100.0%" in html and "90.0%" in html
    assert "11/12" in html and "14/14" in html and "9/10" in html
    # 精确：列和 11、16、9 → 100.0%、87.5%、100.0%
    assert "87.5%" in html
    # F1：95.7%、93.3%、94.7%
    assert "95.7%" in html and "93.3%" in html and "94.7%" in html
    # 最低召回只高亮一个
    assert html.count('class="pct low"') == 1


def test_per_class_block_binary_fallback():
    # 二分类旧档案：cm_tn=40, cm_fp=2, cm_fn=2, cm_tp=70 还原成同一张表
    html = _per_class_block([[40, 2], [2, 70]], ["恶性", "良性"])
    assert "95.2%" in html and "97.2%" in html
    assert "40/42" in html and "70/72" in html


def test_mix_note_points_at_largest_off_diagonal():
    note = _mix_note(WINE_CM, WINE_LABELS)
    assert "最易混" in note
    assert "class_0" in note and "class_1" in note
    assert "各 1 例" in note  # 两处误判并列，只报第一组并说明总数

    single = _mix_note([[5, 2], [0, 3]], ["a", "b"])
    assert "实 <b>a</b> → 判 <b>b</b>（2 例）" in single

    assert "没有跨类误判" in _mix_note([[3, 0], [0, 5]], ["a", "b"])
