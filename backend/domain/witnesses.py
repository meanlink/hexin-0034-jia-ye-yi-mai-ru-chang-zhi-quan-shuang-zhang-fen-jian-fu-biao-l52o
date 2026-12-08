from core.errors import DomainError
from domain import decks, runs


def record(conn, code, feed_index, serials, actor):
    run = runs.find(conn, code, lock=True)
    if run["state"] != "scored" or run["submitted_by"] == actor:
        raise DomainError(409, "Restamping requires a different verifier after the optical sort")
    row = conn.execute(
        "SELECT p.leading_serial,c.disposition FROM feeder_passages p JOIN passage_classifications c "
        "USING(run_code,feed_index) WHERE p.run_code=%s AND p.feed_index=%s", (code, feed_index),
    ).fetchone()
    if row is None or row["disposition"] != "suspect":
        raise DomainError(409, "Only a suspect passage can be physically restamped")
    deck = decks.find(conn, run["deck_code"])
    if any(not decks.in_span(deck, serial) for serial in serials):
        raise DomainError(409, "A witnessed serial is outside the print batch")
    if serials and row["leading_serial"] not in serials:
        raise DomainError(409, "Physical restamp has to include the scanned leading serial")
    evidence = conn.execute(
        "INSERT INTO restamp_checks(run_code,feed_index,verifier_id,physical_count) "
        "VALUES (%s,%s,%s,%s) ON CONFLICT (run_code,feed_index) DO UPDATE "
        "SET verifier_id=excluded.verifier_id,physical_count=excluded.physical_count,verified_at=now() RETURNING *",
        (code, feed_index, actor, len(serials)),
    ).fetchone()
    conn.execute("DELETE FROM witnessed_stubs WHERE run_code=%s AND feed_index=%s", (code, feed_index))
    for serial in serials:
        conn.execute("INSERT INTO witnessed_stubs(run_code,feed_index,stub_serial) VALUES (%s,%s,%s)",
                     (code, feed_index, serial))
    return {**evidence, "serials": sorted(serials)}
