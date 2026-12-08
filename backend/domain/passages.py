from core.errors import DomainError
from domain import decks, runs


def list_for(conn, run_code):
    return conn.execute(
        "SELECT * FROM feeder_passages WHERE run_code=%s ORDER BY feed_index", (run_code,),
    ).fetchall()


def add(conn, code, reading, actor):
    run = runs.find(conn, code, lock=True)
    if run["state"] != "intake" or run["submitted_by"] != actor:
        raise DomainError(409, "Only the intake owner can add passages before scoring")
    deck = decks.find(conn, run["deck_code"])
    if not decks.in_span(deck, reading.leading_serial):
        raise DomainError(409, "Leading serial does not belong to this printed deck")
    payload = {"run_code": code, **reading.model_dump()}
    # 登记中断恢复：同一 (run, feed_index) 的重发若读数一致，视为同一次登记的
    # 重试，返回既有记录并标记 idempotent_replay，绝不新增过片/分数/取件项。
    existing = conn.execute(
        "SELECT * FROM feeder_passages WHERE run_code=%(run_code)s AND feed_index=%(feed_index)s",
        payload,
    ).fetchone()
    if existing is not None:
        same_reading = (
            existing["leading_serial"] == reading.leading_serial
            and abs(existing["thickness_um"] - reading.thickness_um) <= 1e-9
            and abs(existing["transmission_pct"] - reading.transmission_pct) <= 1e-9
        )
        if not same_reading:
            raise DomainError(409, "Feed index already registered with a different reading")
        return {**dict(existing), "idempotent_replay": True}
    return conn.execute(
        "INSERT INTO feeder_passages(run_code,feed_index,leading_serial,thickness_um,transmission_pct) "
        "VALUES (%(run_code)s,%(feed_index)s,%(leading_serial)s,%(thickness_um)s,%(transmission_pct)s) RETURNING *",
        payload,
    ).fetchone()


def entries_with_scores(conn, code):
    return conn.execute(
        "SELECT p.*, c.double_probability,c.disposition,w.physical_count,w.verifier_id "
        "FROM feeder_passages p LEFT JOIN passage_classifications c USING(run_code,feed_index) "
        "LEFT JOIN restamp_checks w USING(run_code,feed_index) WHERE p.run_code=%s ORDER BY p.feed_index",
        (code,),
    ).fetchall()
