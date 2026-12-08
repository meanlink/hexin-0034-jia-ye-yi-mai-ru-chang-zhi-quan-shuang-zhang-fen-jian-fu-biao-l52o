"""复核取件单三分类与叫片排序的纯逻辑测试（无需数据库/服务）。

这些用例锁定任务叙述中的硬不变量：
- 清晰双张一律先于清晰单张被叫到；
- 分界片拥有独立、可比较的类别名次与全批唯一名次；
- 排序是全序（分数并列时按过片序号兜底），重复物化结果稳定；
- 复标台只叫前三片。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest

from domain import triage


def test_threshold_classification():
    assert triage.classify_sheet(1.0) == triage.CLASS_CLEAR_DOUBLE
    assert triage.classify_sheet(0.80) == triage.CLASS_CLEAR_DOUBLE
    assert triage.classify_sheet(0.799) == triage.CLASS_BOUNDARY
    assert triage.classify_sheet(0.54) == triage.CLASS_BOUNDARY
    assert triage.classify_sheet(0.20) == triage.CLASS_BOUNDARY
    assert triage.classify_sheet(0.199) == triage.CLASS_CLEAR_SINGLE
    assert triage.classify_sheet(0.0) == triage.CLASS_CLEAR_SINGLE


def test_review_score_preserves_boundary_differences():
    # 旧问题：分界过片都显示成同一个满分；新分数必须保留差异且落在 0..100。
    scores = {triage.review_score(p) for p in (0.2226, 0.3692, 0.5445)}
    assert len(scores) == 3
    assert all(0.0 <= s <= 100.0 for s in scores)
    assert triage.review_score(0.5445) == 54.45


def _rows(spec):
    return [{"feed_index": i, "double_probability": p} for i, p in spec]


def test_total_order_class_precedence_and_unique_ranks():
    # 200 次过片：混合清晰双张、分界片、清晰单张，且故意打乱序号顺序输入。
    spec = [(i, 0.0) for i in range(1, 201)]
    spec[2] = (3, 1.0)       # 清晰双张，序号 3
    spec[6] = (7, 0.37)      # 分界片，序号 7
    spec[10] = (11, 0.99)    # 清晰双张，序号 11
    spec[12] = (13, 0.54)    # 分界片，序号 13
    spec[28] = (29, 0.22)    # 分界片，序号 29
    spec[40] = (41, 0.95)    # 清晰双张，序号 41
    # 并列概率的清晰单张，验证序号兜底
    spec[100] = (101, 0.0)
    spec[150] = (151, 0.0)

    ordered = triage.build_call_order(_rows(spec))

    assert len(ordered) == 200
    ranks = [item["call_rank"] for item in ordered]
    assert ranks == list(range(1, 201))  # 全批唯一连续名次

    class_rank_by_index = {item["feed_index"]: item["class_rank"] for item in ordered}
    # 类别优先级：清晰双张(0) < 分界片(1) < 清晰单张(2)
    assert class_rank_by_index[3] == 0
    assert class_rank_by_index[11] == 0
    assert class_rank_by_index[41] == 0
    assert class_rank_by_index[7] == 1
    assert class_rank_by_index[13] == 1
    assert class_rank_by_index[29] == 1
    assert class_rank_by_index[1] == 2

    # 全列表按 (class_rank, -p, feed_index) 有序
    keys = [triage.sort_key(item) for item in ordered]
    assert keys == sorted(keys)

    # 硬规则：任何清晰双张都先于任何清晰单张
    first_single = next(i for i, it in enumerate(ordered) if it["sheet_class"] == "clear_single")
    last_double = max(i for i, it in enumerate(ordered) if it["sheet_class"] == "clear_double")
    assert last_double < first_single

    # 同类内概率降序：序号 3(p=1.0) 在 11(p=0.99) 在 41(p=0.95) 之前
    top_indices = [item["feed_index"] for item in ordered[:3]]
    assert top_indices == [3, 11, 41]

    # 前三片恰好是复标台开场叫片
    called = triage.top_calls(ordered)
    assert len(called) == 3
    assert [c["feed_index"] for c in called] == top_indices
    assert triage.ordered_indices(ordered) == [3, 11, 41]


def test_boundary_sheets_get_comparable_order():
    spec = [(10, 0.22), (20, 0.54), (30, 0.37), (40, 0.99), (50, 0.01)]
    ordered = triage.build_call_order(_rows(spec))
    # 清晰双张 40 第一；分界片按概率降序 20(0.54) -> 30(0.37) -> 10(0.22)；清晰单张 50 最后
    assert [item["feed_index"] for item in ordered] == [40, 20, 30, 10, 50]
    boundary_ranks = {item["feed_index"]: item["call_rank"]
                      for item in ordered if item["sheet_class"] == "boundary"}
    assert boundary_ranks == {20: 2, 30: 3, 10: 4}


def test_ordering_is_stable_across_rebuilds_and_input_shuffle():
    spec = [(i, ((i * 37) % 100) / 100.0) for i in range(1, 201)]
    first = triage.build_call_order(_rows(spec))
    shuffled = list(reversed(_rows(spec)))
    second = triage.build_call_order(shuffled)
    assert [item["feed_index"] for item in first] == [item["feed_index"] for item in second]
    assert [item["call_rank"] for item in first] == [item["call_rank"] for item in second]


def test_top_calls_handles_small_batch():
    ordered = triage.build_call_order(_rows([(1, 0.99), (2, 0.01)]))
    assert len(triage.top_calls(ordered)) == 2
    assert triage.ordered_indices(ordered) == [1, 2]


def test_invalid_probability_rejected():
    with pytest.raises(ValueError):
        triage.classify_sheet(float("nan"))
