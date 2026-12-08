from collections import Counter

from core.errors import DomainError
from domain import decks, passages, pickup, runs


def balance(conn, run):
    deck = decks.find(conn, run["deck_code"])
    readings = passages.entries_with_scores(conn, run["code"])
    witnessed = conn.execute(
        "SELECT stub_serial FROM witnessed_stubs WHERE run_code=%s ORDER BY stub_serial", (run["code"],),
    ).fetchall()
    serials = [p["leading_serial"] for p in readings if p["disposition"] == "single"]
    serials.extend(row["stub_serial"] for row in witnessed)
    counts = Counter(serials)
    target = set(range(deck["first_serial"], deck["last_serial"] + 1))
    return {"expected_count": len(target), "observed_count": len(serials),
            "missing_serials": sorted(target - counts.keys()),
            "duplicate_serials": sorted(serial for serial, count in counts.items() if count > 1),
            "unverified_indices": [p["feed_index"] for p in readings
                                   if p["disposition"] == "suspect" and p["physical_count"] is None]}


def release(conn, code, actor):
    run = runs.find(conn, code, lock=True)
    if run["state"] != "scored" or run["submitted_by"] == actor:
        raise DomainError(409, "Independent release requires a scored unreleased run")
    overview = balance(conn, run)
    if overview["unverified_indices"]:
        raise DomainError(409, "Every suspect passage needs a physical restamp before release")
    if overview["missing_serials"] or overview["duplicate_serials"]:
        raise DomainError(409, "A serial is duplicated or missing from the print span")
    released = conn.execute(
        "UPDATE feeder_runs SET state='released',released_by=%s,released_at=now() WHERE code=%s RETURNING *",
        (actor, code),
    ).fetchone()
    # 交盒瞬间冻结当时的前三片叫片与全部复标结果，供日后回看且不被重跑改写。
    handover = pickup.record_handover_snapshot(conn, released, overview, actor)
    return {**released, "reconciliation": overview, "handover": handover}
