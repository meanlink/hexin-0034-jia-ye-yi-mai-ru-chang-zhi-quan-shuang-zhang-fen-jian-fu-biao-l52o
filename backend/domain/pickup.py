"""复核取件单 / 复标台叫片 / 交盒快照 / 抽查重跑。

所有写操作都以 (run_code, feed_index) 自然键幂等：物化时先按全量排序结果
重建取件项（每片恰好一条），重跑不会追加分数或取件项；交盒快照只插入一次，
之后任何重跑都不改写。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Iterable

from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain import calibration, decks, optical_lda, runs, triage


# --------------------------------------------------------------------------- #
# 序列化辅助
# --------------------------------------------------------------------------- #

def json_safe(value: Any) -> Any:
    """把数据库行转换成可写入 jsonb / 可被 JSON 编码的普通结构。"""
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    return value


def public_item(row: dict[str, Any]) -> dict[str, Any]:
    """取件单项的对外形状（HTTP 响应与快照共用）。"""
    serials = row.get("witnessed_serials")
    return {
        "run_code": row["run_code"],
        "feed_index": int(row["feed_index"]),
        "leading_serial": row.get("leading_serial"),
        "sheet_class": row["sheet_class"],
        "sheet_class_label": row.get("sheet_class_label") or triage.CLASS_LABELS_ZH[row["sheet_class"]],
        "class_rank": int(row["class_rank"]),
        "double_probability": float(row["double_probability"]),
        "review_score": float(row["review_score"]),
        "call_rank": int(row["call_rank"]),
        "disposition": row.get("disposition"),
        "restamped": row.get("physical_count") is not None,
        "physical_count": row.get("physical_count"),
        "verifier_id": row.get("verifier_id"),
        "verified_at": json_safe(row.get("verified_at")),
        "witnessed_serials": list(serials or []),
    }


# --------------------------------------------------------------------------- #
# 取件单物化（评分完成后 / 显式生成时调用，幂等）
# --------------------------------------------------------------------------- #

_SCORED_ROWS_SQL = """
SELECT p.run_code, p.feed_index, p.leading_serial,
       p.thickness_um, p.transmission_pct,
       c.double_probability, c.disposition
FROM feeder_passages p
JOIN passage_classifications c USING (run_code, feed_index)
WHERE p.run_code = %(run_code)s
ORDER BY p.feed_index
"""

_ITEM_SHEET_SQL = """
SELECT i.run_code, i.feed_index, i.sheet_class, i.class_rank,
       i.double_probability, i.review_score, i.call_rank,
       i.created_at, i.updated_at,
       p.leading_serial, p.thickness_um, p.transmission_pct,
       c.disposition,
       w.physical_count, w.verifier_id, w.verified_at,
       (SELECT COALESCE(array_agg(s.stub_serial ORDER BY s.stub_serial), ARRAY[]::integer[])
          FROM witnessed_stubs s
         WHERE s.run_code = i.run_code AND s.feed_index = i.feed_index) AS witnessed_serials
FROM review_pickup_items i
JOIN feeder_passages p ON (p.run_code = i.run_code AND p.feed_index = i.feed_index)
JOIN passage_classifications c ON (c.run_code = i.run_code AND c.feed_index = i.feed_index)
LEFT JOIN restamp_checks w ON (w.run_code = i.run_code AND w.feed_index = i.feed_index)
WHERE i.run_code = %(run_code)s
ORDER BY i.call_rank
"""


def materialize(conn, code: str) -> list[dict[str, Any]]:
    """按当前分类结果重建该批取件项与前三片叫片单，返回全序项列表。

    取件项每片一条：先删除本批旧项再按同一确定性顺序写入，因此评分重跑、
    抽查重跑后行数恒等于过片数，不会新增分数或取件项。
    """
    # 锁住进给批行，串行化同一批的并发物化（评分作业与显式生成可能同时到达）。
    runs.find(conn, code, lock=True)
    scored = [dict(row) for row in conn.execute(_SCORED_ROWS_SQL, {"run_code": code}).fetchall()]
    if not scored:
        raise DomainError(409, "复核取件单需要先完成光学送检评分")

    ordered = triage.build_call_order(scored)
    top = triage.top_calls(ordered)

    conn.execute("DELETE FROM review_pickup_items WHERE run_code = %s", (code,))
    for item in ordered:
        conn.execute(
            """
            INSERT INTO review_pickup_items
                (run_code, feed_index, sheet_class, class_rank,
                 double_probability, review_score, call_rank)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                code,
                item["feed_index"],
                item["sheet_class"],
                item["class_rank"],
                item["double_probability"],
                item["review_score"],
                item["call_rank"],
            ),
        )

    conn.execute(
        """
        INSERT INTO call_lists (run_code, call_size, ordered_indices, snapshot)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (run_code) DO UPDATE
        SET call_size = EXCLUDED.call_size,
            ordered_indices = EXCLUDED.ordered_indices,
            snapshot = EXCLUDED.snapshot,
            generated_at = now()
        """,
        (
            code,
            len(top),
            triage.ordered_indices(ordered),
            Jsonb([public_item(item) for item in top]),
        ),
    )
    return ordered


def _load_sheet_items(conn, code: str) -> list[dict[str, Any]]:
    rows = conn.execute(_ITEM_SHEET_SQL, {"run_code": code}).fetchall()
    items = []
    for row in rows:
        item = public_item(dict(row))
        # 类别中文标签以持久化类别为准（与 triage 常量保持一致）。
        item["sheet_class_label"] = triage.CLASS_LABELS_ZH[item["sheet_class"]]
        items.append(item)
    return items


def sheet_payload(conn, code: str, *, allow_lazy: bool = True) -> dict[str, Any]:
    """整批复核取件单：全量有序取件项 + 复标台前三片。"""
    run = runs.find(conn, code)
    items = _load_sheet_items(conn, code)

    if not items and allow_lazy:
        passage_count = conn.execute(
            "SELECT count(*) AS n FROM feeder_passages WHERE run_code=%s", (code,)
        ).fetchone()["n"]
        classified_count = conn.execute(
            "SELECT count(*) AS n FROM passage_classifications WHERE run_code=%s", (code,)
        ).fetchone()["n"]
        if passage_count and classified_count == passage_count:
            materialize(conn, code)
            items = _load_sheet_items(conn, code)
        elif classified_count == 0:
            raise DomainError(409, "复核取件单尚未生成：请先登记 200 次过片并完成送检评分")
        else:
            raise DomainError(409, "送检评分尚未完成，取件单暂不完整")

    if not items:
        raise DomainError(404, "复核取件单不存在")

    called = items[: triage.CALL_SIZE]
    call_row = conn.execute(
        "SELECT call_size, ordered_indices, generated_at FROM call_lists WHERE run_code=%s",
        (code,),
    ).fetchone()
    return {
        "run_code": run["code"],
        "deck_code": run["deck_code"],
        "state": run["state"],
        "total": len(items),
        "call_size": len(called),
        "ordered_indices": [item["feed_index"] for item in called],
        "order_rule": triage.ORDER_RULE,
        "generated_at": json_safe(call_row["generated_at"]) if call_row else None,
        "called": called,
        "items": items,
    }


def call_list_payload(conn, code: str) -> dict[str, Any]:
    """复标台叫片单：开场前只叫前三片。"""
    sheet = sheet_payload(conn, code)
    return {
        "run_code": code,
        "call_size": sheet["call_size"],
        "ordered_indices": sheet["ordered_indices"],
        "order_rule": triage.ORDER_RULE,
        "generated_at": sheet["generated_at"],
        "called": sheet["called"],
    }


def generate(conn, code: str) -> dict[str, Any]:
    """显式（重新）生成取件单；幂等，重复调用不产生新项。"""
    materialize(conn, code)
    return sheet_payload(conn, code, allow_lazy=False)


# --------------------------------------------------------------------------- #
# 交盒快照
# --------------------------------------------------------------------------- #

def _restamp_results(conn, code: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT w.feed_index, w.physical_count, w.verified_at,
               w.verifier_id, u.username AS verifier_username, u.role AS verifier_role,
               (SELECT COALESCE(array_agg(s.stub_serial ORDER BY s.stub_serial), ARRAY[]::integer[])
                  FROM witnessed_stubs s
                 WHERE s.run_code = w.run_code AND s.feed_index = w.feed_index) AS stub_serials
        FROM restamp_checks w
        JOIN users u ON u.id = w.verifier_id
        WHERE w.run_code = %s
        ORDER BY w.feed_index
        """,
        (code,),
    ).fetchall()
    return [
        {
            "feed_index": int(row["feed_index"]),
            "physical_count": int(row["physical_count"]),
            "verifier_id": int(row["verifier_id"]),
            "verifier_username": row["verifier_username"],
            "verifier_role": row["verifier_role"],
            "verified_at": json_safe(row["verified_at"]),
            "stub_serials": list(row["stub_serials"] or []),
        }
        for row in rows
    ]


def record_handover_snapshot(conn, run: dict[str, Any], reconciliation: dict[str, Any], actor: int) -> dict[str, Any]:
    """交盒时冻结当时的前三片与全部复标结果；只写一次。"""
    sheet = sheet_payload(conn, run["code"])
    top_three = [public_item(item) for item in sheet["called"]]
    restamp_results = _restamp_results(conn, run["code"])

    conn.execute(
        """
        INSERT INTO handover_snapshots
            (run_code, released_by, batch_size, top_three, restamp_results, reconciliation)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (run_code) DO NOTHING
        """,
        (
            run["code"],
            actor,
            sheet["total"],
            Jsonb(top_three),
            Jsonb(restamp_results),
            Jsonb(json_safe(reconciliation)),
        ),
    )
    return handover_snapshot(conn, run["code"])


def handover_snapshot(conn, code: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM handover_snapshots WHERE run_code=%s", (code,)
    ).fetchone()
    if row is None:
        runs.find(conn, code)  # 404 if run itself missing
        raise DomainError(404, "该盒尚未交盒，没有交盒回看快照")
    payload = dict(row)
    payload["taken_at"] = json_safe(payload["taken_at"])
    payload["top_three"] = json_safe(payload["top_three"])
    payload["restamp_results"] = json_safe(payload["restamp_results"])
    payload["reconciliation"] = json_safe(payload["reconciliation"])
    return payload


# --------------------------------------------------------------------------- #
# 抽查重跑（幂等）
# --------------------------------------------------------------------------- #

def _select_spot_indices(conn, code: str, feed_indices: Iterable[int] | None,
                         sample_size: int | None) -> list[int]:
    all_rows = conn.execute(
        "SELECT feed_index FROM feeder_passages WHERE run_code=%s ORDER BY feed_index",
        (code,),
    ).fetchall()
    all_indices = [int(row["feed_index"]) for row in all_rows]
    if not all_indices:
        raise DomainError(409, "该批还没有过片记录")

    if feed_indices:
        requested = [int(i) for i in feed_indices]
        missing = [i for i in requested if i not in set(all_indices)]
        if missing:
            raise DomainError(404, f"过片序号不存在: {missing}")
        return requested

    if sample_size:
        n = len(all_indices)
        size = min(int(sample_size), n)
        if size >= n:
            return all_indices
        step = n / size
        return [all_indices[int(i * step)] for i in range(size)]

    return all_indices


def spot_check(conn, code: str, feed_indices: list[int] | None = None,
               sample_size: int | None = None, actor: int | None = None) -> dict[str, Any]:
    """对指定（或全批）过片重新跑一次光学评分。

    - 已评分（scored）的批：按自然键 upsert 分类并幂等重建取件单，行数不增；
    - 已交盒（released）的批：只做只读抽查比对，绝不改写分数/取件项/快照；
    - 评分排队中（queued）或尚未送检（intake）：拒绝重跑。
    """
    run = runs.find(conn, code, lock=True)
    if run["state"] == "intake":
        raise DomainError(409, "请先完成登记并请求送检，再进行抽查重跑")
    if run["state"] == "queued":
        raise DomainError(409, "送检评分任务仍在进行，请稍后重跑")

    indices = _select_spot_indices(conn, code, feed_indices, sample_size)
    deck = decks.find(conn, run["deck_code"])
    if run.get("calibration_max_id"):
        dataset = calibration.samples(conn, deck["paper_grade"], run["calibration_max_id"])
    else:
        marker = calibration.snapshot(conn, deck["paper_grade"])
        dataset = calibration.samples(conn, deck["paper_grade"], marker)

    placeholders = ",".join(f"%(i{i})s" for i in range(len(indices)))
    params = {f"i{i}": idx for i, idx in enumerate(indices)}
    scanned = conn.execute(
        f"SELECT feed_index, thickness_um, transmission_pct FROM feeder_passages "
        f"WHERE run_code=%(code)s AND feed_index IN ({placeholders}) ORDER BY feed_index",
        {"code": code, **params},
    ).fetchall()
    scores = optical_lda.predict(dataset, [dict(row) for row in scanned])

    previous = {
        int(row["feed_index"]): row
        for row in conn.execute(
            "SELECT feed_index, double_probability, disposition FROM passage_classifications "
            "WHERE run_code=%s AND feed_index = ANY(%s)",
            (code, indices),
        ).fetchall()
    }

    results = []
    for row, score in zip(scanned, scores, strict=True):
        index = int(row["feed_index"])
        new_p = float(score)
        old = previous.get(index)
        new_disposition = "suspect" if new_p >= 0.2 else "single"
        results.append({
            "feed_index": index,
            "double_probability": new_p,
            "disposition": new_disposition,
            "previous_probability": float(old["double_probability"]) if old else None,
            "previous_disposition": old["disposition"] if old else None,
            "changed": bool(old is None) or abs(float(old["double_probability"]) - new_p) > 1e-12,
            "sheet_class": triage.classify_sheet(new_p),
        })

    persisted = run["state"] == "scored"
    pickup_total = None
    called_indices: list[int] = []
    if persisted:
        for item in results:
            conn.execute(
                """
                INSERT INTO passage_classifications
                    (run_code, feed_index, double_probability, disposition)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (run_code, feed_index) DO UPDATE
                SET double_probability = EXCLUDED.double_probability,
                    disposition = EXCLUDED.disposition
                """,
                (code, item["feed_index"], item["double_probability"], item["disposition"]),
            )
        ordered = materialize(conn, code)
        pickup_total = len(ordered)
        called_indices = triage.ordered_indices(ordered)
    else:
        sheet = sheet_payload(conn, code)
        pickup_total = sheet["total"]
        called_indices = sheet["ordered_indices"]

    return {
        "run_code": code,
        "actor_id": actor,
        "mode": "rerun" if persisted else "spot-check",
        "state": run["state"],
        "checked": len(results),
        "persisted": persisted,
        "results": results,
        "classification_total": conn.execute(
            "SELECT count(*) AS n FROM passage_classifications WHERE run_code=%s", (code,)
        ).fetchone()["n"],
        "pickup_item_total": pickup_total,
        "called_indices": called_indices,
    }
