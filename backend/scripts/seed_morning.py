"""早班同一盒纸券连续 200 次过片的复标台叫片演示种子。

直接走领域层（与 HTTP/worker 完全相同的规则）构造：
- 一盒 200 个连续流水号（BM-AM-200，牛皮原纸 1..200）；
- 200 次过片，其中 3 片清晰双张、3 片单双张分界片、其余清晰单张；
- 评分后幂等生成复核取件单与“前三片”叫片（清晰双张 -> 分界片 -> 清晰单张）；
- 以独立复核人对 6 片疑片复标并交盒，冻结当时前三片与复标结果快照。

脚本可重复执行：批已存在时只回看并打印当前取件单/快照，不新增任何记录。

运行（在 backend 目录，环境变量与服务一致）：
    python -m scripts.seed_morning
"""

from __future__ import annotations

import json
import time

from core.db import transaction
from domain import calibration, passages, pickup, reconciliation, runs, sorting, triage, witnesses
from domain.contracts import RunEntry, ScanReading

DECK_CODE = "BM-AM-200"
RUN_CODE = "RUN-AM-200"
PAPER = "kraft"
FIRST_SERIAL = 1
LAST_SERIAL = 200

# 三片清晰双张（读数贴近牛皮双张标定中心，LDA 后验≈1）
CLEAR_DOUBLE = {
    3: (233.0, 42.0),
    11: (238.0, 40.0),
    41: (228.0, 44.0),
}
# 三片单双张分界片（读数落在 LDA 分界带，后验互不相同）
BOUNDARY = {
    7: (174.0, 56.0),   # p≈0.37
    13: (176.0, 60.0),  # p≈0.54
    29: (172.0, 52.0),  # p≈0.22
}
SUSPECT_INDICES = sorted(set(CLEAR_DOUBLE) | set(BOUNDARY))


def morning_reading(index: int) -> ScanReading:
    if index in CLEAR_DOUBLE:
        thickness, transmission = CLEAR_DOUBLE[index]
    elif index in BOUNDARY:
        thickness, transmission = BOUNDARY[index]
    else:
        # 其余 194 片贴近牛皮单张标定中心，带确定性微小抖动，后验≈0。
        thickness = 117.0 + ((index * 7) % 9) - 4
        transmission = 76.0 + ((index * 13) % 11) - 5
    return ScanReading(
        feed_index=index,
        leading_serial=index,  # 本场景 200 过片对应盒内 200 个流水号
        thickness_um=round(float(thickness), 1),
        transmission_pct=round(float(transmission), 1),
    )


def _user_id(conn, username: str) -> int:
    row = conn.execute("SELECT id FROM users WHERE username=%s AND active", (username,)).fetchone()
    if row is None:
        raise RuntimeError(f"演示账号 {username} 不存在，请先运行 python -m scripts.seed_demo")
    return int(row["id"])


def _ensure_deck(conn) -> None:
    conn.execute(
        "INSERT INTO ticket_decks(code,event_label,paper_grade,first_serial,last_serial) "
        "VALUES (%s,%s,%s,%s,%s) ON CONFLICT (code) DO NOTHING",
        (DECK_CODE, "早班整盒200·复核叫片", PAPER, FIRST_SERIAL, LAST_SERIAL),
    )


def _summary(conn) -> dict:
    t0 = time.perf_counter()
    sheet = pickup.sheet_payload(conn, RUN_CODE)
    elapsed_query = time.perf_counter() - t0
    snap = None
    snap_row = conn.execute(
        "SELECT taken_at FROM handover_snapshots WHERE run_code=%s", (RUN_CODE,)
    ).fetchone()
    if snap_row is not None:
        snap = pickup.handover_snapshot(conn, RUN_CODE)
    return {
        "run_code": RUN_CODE,
        "state": sheet["state"],
        "batch_size": sheet["total"],
        "called_indices": sheet["ordered_indices"],
        "called": [
            {"feed_index": c["feed_index"], "serial": c["leading_serial"],
             "sheet_class": c["sheet_class"], "label": c["sheet_class_label"],
             "double_probability": round(c["double_probability"], 4),
             "review_score": c["review_score"], "call_rank": c["call_rank"]}
            for c in sheet["called"]
        ],
        "boundary_order": [
            {"feed_index": it["feed_index"], "review_score": it["review_score"]}
            for it in sheet["items"] if it["sheet_class"] == triage.CLASS_BOUNDARY
        ],
        "pickup_query_seconds": round(elapsed_query, 4),
        "handover_present": snap is not None,
        "handover_top_three": [t["feed_index"] for t in snap["top_three"]] if snap else None,
        "restamp_count": len(snap["restamp_results"]) if snap else 0,
    }


def main() -> dict:
    with transaction() as conn:
        _ensure_deck(conn)
        operator_id = _user_id(conn, "operator")
        admin_id = _user_id(conn, "admin")

        existing = conn.execute(
            "SELECT code FROM feeder_runs WHERE code=%s", (RUN_CODE,)
        ).fetchone()
        if existing is not None:
            print("RUN-AM-200 已存在，按幂等原则只回看，不新增记录。")
            summary = _summary(conn)
            print(json.dumps(summary, ensure_ascii=False, indent=2))
            return summary

        runs.create(conn, RunEntry(code=RUN_CODE, deck_code=DECK_CODE), operator_id)
        for index in range(1, LAST_SERIAL + 1):
            passages.add(conn, RUN_CODE, morning_reading(index), operator_id)

        # 与 sorting.request 相同的标定快照绑定，然后同步执行评分作业。
        marker = calibration.snapshot(conn, PAPER)
        conn.execute(
            "UPDATE feeder_runs SET state='queued', calibration_max_id=%s WHERE code=%s",
            (marker, RUN_CODE),
        )
        scored = sorting.score(conn, RUN_CODE)
        print(f"评分完成：scored={scored['scored']} suspects={scored['suspect_indices']} "
              f"called={scored['called_indices']}")

        # 独立复核人对全部疑片复标（每片读到自身前片流水号），随后交盒冻结快照。
        for index in SUSPECT_INDICES:
            witnesses.record(conn, RUN_CODE, index, [index], admin_id)
        release = reconciliation.release(conn, RUN_CODE, admin_id)
        print(f"交盒完成：state={release['state']}")

        summary = _summary(conn)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        print(f"整批 {summary['batch_size']} 项取件单查询耗时 "
              f"{summary['pickup_query_seconds'] * 1000:.1f} ms（要求 < 6000 ms）")
        return summary


if __name__ == "__main__":
    main()
