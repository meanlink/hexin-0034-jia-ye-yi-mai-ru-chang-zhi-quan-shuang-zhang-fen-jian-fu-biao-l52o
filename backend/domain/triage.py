"""复核取件单的三分类与叫片排序。

早班同一盒纸券连续过片 200 次时，光学模型给出的双张后验在单/双分界附近
会有明显差异。旧的取件单只按“疑片/非疑片”展示，分界过片都被压成同一个
满分，主管只能按序号翻。这里把每片过片归入三个可比较的类别，并给出全批
唯一的总名次：

    清晰双张 clear_double  (p >= CLEAR_DOUBLE_MIN)  -> class_rank 0，最先叫
    分界片   boundary      (BOUNDARY_MIN <= p < ...) -> class_rank 1，保留独立先后
    清晰单张 clear_single  (p <  BOUNDARY_MIN)       -> class_rank 2，最后叫

类别为主键，同类内按双张后验降序（越像双张越靠前），再以过片序号升序兜底，
因此即使分数完全相同，顺序也是确定的全序，不会再出现并列“满分”。
"""

from __future__ import annotations

from typing import Any

CALL_SIZE = 3

# 与 domain/sorting.py 的人工复标阈值 0.20 保持一致：低于它即为清晰单张。
BOUNDARY_MIN = 0.20
# 双张后验达到该值视为“清晰双张”；其间的带状区域为单双张分界片。
CLEAR_DOUBLE_MIN = 0.80

CLASS_CLEAR_DOUBLE = "clear_double"
CLASS_BOUNDARY = "boundary"
CLASS_CLEAR_SINGLE = "clear_single"

SHEET_CLASSES: tuple[str, ...] = (
    CLASS_CLEAR_DOUBLE,
    CLASS_BOUNDARY,
    CLASS_CLEAR_SINGLE,
)

CLASS_LABELS_ZH: dict[str, str] = {
    CLASS_CLEAR_DOUBLE: "清晰双张",
    CLASS_BOUNDARY: "分界片",
    CLASS_CLEAR_SINGLE: "清晰单张",
}

# 叫片类别优先级：数字越小越先被叫到。
CLASS_RANK: dict[str, int] = {
    CLASS_CLEAR_DOUBLE: 0,
    CLASS_BOUNDARY: 1,
    CLASS_CLEAR_SINGLE: 2,
}

ORDER_RULE: dict[str, Any] = {
    "call_size": CALL_SIZE,
    "class_order": list(SHEET_CLASSES),
    "class_order_labels_zh": [CLASS_LABELS_ZH[c] for c in SHEET_CLASSES],
    "primary_key": "class_rank ascending (清晰双张 -> 分界片 -> 清晰单张)",
    "tie_breaks": [
        "double_probability descending within the same class",
        "feed_index ascending as the final unique tie-break",
    ],
    "thresholds": {
        "boundary_min": BOUNDARY_MIN,
        "clear_double_min": CLEAR_DOUBLE_MIN,
    },
}


def classify_sheet(double_probability: float) -> str:
    """把双张后验映射为取件单三分类。"""
    p = float(double_probability)
    if p != p or p in (float("inf"), float("-inf")):  # NaN/Inf 防御
        raise ValueError("double_probability must be a finite number")
    if p >= CLEAR_DOUBLE_MIN:
        return CLASS_CLEAR_DOUBLE
    if p >= BOUNDARY_MIN:
        return CLASS_BOUNDARY
    return CLASS_CLEAR_SINGLE


def review_score(double_probability: float) -> float:
    """0..100 的复核分。

    直接由双张后验线性缩放并保留两位小数，分界过片之间的差异得以保留，
    不会再全部显示成同一个满分；call_rank 才是叫片的最终次序。
    """
    return round(100.0 * float(double_probability), 2)


def sort_key(item: dict[str, Any]) -> tuple[int, float, int]:
    """叫片排序键：类别名次 -> 后验降序 -> 过片序号升序。"""
    return (
        int(CLASS_RANK[item["sheet_class"]]),
        -float(item["double_probability"]),
        int(item["feed_index"]),
    )


def build_call_order(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """为每条过片附加类别/名次/复核分与全批唯一 call_rank。

    输入行至少包含 feed_index 与 double_probability；其余字段原样保留。
    返回按叫片顺序排列的新列表（不修改入参中的字典）。
    """
    enriched: list[dict[str, Any]] = []
    for row in rows:
        probability = float(row["double_probability"])
        sheet_class = classify_sheet(probability)
        item = dict(row)
        item.update(
            {
                "sheet_class": sheet_class,
                "sheet_class_label": CLASS_LABELS_ZH[sheet_class],
                "class_rank": CLASS_RANK[sheet_class],
                "review_score": review_score(probability),
            }
        )
        enriched.append(item)

    enriched.sort(key=sort_key)
    for rank, item in enumerate(enriched, start=1):
        item["call_rank"] = rank
    return enriched


def top_calls(ordered: list[dict[str, Any]], call_size: int = CALL_SIZE) -> list[dict[str, Any]]:
    """复标台开场只叫前三片（不足三片时按实际数量）。"""
    return ordered[: max(0, call_size)]


def ordered_indices(ordered: list[dict[str, Any]], call_size: int = CALL_SIZE) -> list[int]:
    return [int(item["feed_index"]) for item in top_calls(ordered, call_size)]
