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
    return conn.execute(
        "INSERT INTO feeder_passages(run_code,feed_index,leading_serial,thickness_um,transmission_pct) "
        "VALUES (%(run_code)s,%(feed_index)s,%(leading_serial)s,%(thickness_um)s,%(transmission_pct)s) RETURNING *",
        {"run_code": code, **reading.model_dump()},
    ).fetchone()


def entries_with_scores(conn, code):
    return conn.execute(
        "SELECT p.*, c.double_probability,c.disposition,w.physical_count,w.verifier_id "
        "FROM feeder_passages p LEFT JOIN passage_classifications c USING(run_code,feed_index) "
        "LEFT JOIN restamp_checks w USING(run_code,feed_index) WHERE p.run_code=%s ORDER BY p.feed_index",
        (code,),
    ).fetchall()
