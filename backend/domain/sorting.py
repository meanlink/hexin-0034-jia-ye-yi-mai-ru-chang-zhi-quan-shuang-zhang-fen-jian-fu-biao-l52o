from core.errors import DomainError
from core.jobs import enqueue
from domain import calibration, decks, optical_lda, passages, pickup, runs


def request(conn, code, actor):
    run = runs.find(conn, code, lock=True)
    if run["state"] != "intake" or run["submitted_by"] != actor:
        raise DomainError(409, "Run is not available for scoring by this operator")
    scanned = passages.list_for(conn, code)
    if not scanned or [p["feed_index"] for p in scanned] != list(range(1, len(scanned) + 1)):
        raise DomainError(409, "Feeder passage numbering must start at one and have no gap")
    deck = decks.find(conn, run["deck_code"])
    marker = calibration.snapshot(conn, deck["paper_grade"])
    job = enqueue(conn, "ticket-sort", {"code": code})
    conn.execute(
        "UPDATE feeder_runs SET state='queued',job_id=%s,calibration_max_id=%s WHERE code=%s",
        (job["id"], marker, code),
    )
    return job


def score(conn, code):
    run = runs.find(conn, code, lock=True)
    if run["state"] != "queued":
        raise DomainError(409, "Feeder run no longer awaits optical scoring")
    deck = decks.find(conn, run["deck_code"])
    dataset = calibration.samples(conn, deck["paper_grade"], run["calibration_max_id"])
    scanned = passages.list_for(conn, code)
    scores = optical_lda.predict(dataset, scanned)
    suspects = []
    for entry, score in zip(scanned, scores, strict=True):
        index = entry["feed_index"]
        flag = score >= 0.2
        if flag:
            suspects.append(index)
        # 自然键 upsert：评分任务重跑或抽查重跑都只刷新同一条分数，不新增分数行。
        conn.execute(
            "INSERT INTO passage_classifications(run_code,feed_index,double_probability,disposition) "
            "VALUES (%s,%s,%s,%s) ON CONFLICT (run_code,feed_index) DO UPDATE "
            "SET double_probability=EXCLUDED.double_probability, disposition=EXCLUDED.disposition",
            (code, index, score, "suspect" if flag else "single"),
        )
    # 评分落库后幂等生成复核取件单与前三片叫片单（每片恰好一个取件项）。
    ordered = pickup.materialize(conn, code)
    conn.execute("UPDATE feeder_runs SET state='scored' WHERE code=%s", (code,))
    return {"run_code": code, "scored": len(scanned), "suspect_indices": suspects,
            "training_size": len(dataset), "calibration_max_id": run["calibration_max_id"],
            "pickup_items": len(ordered),
            "called_indices": [item["feed_index"] for item in ordered[:3]]}
