from core.errors import DomainError
from domain import decks


def find(conn, code, *, lock=False):
    query = "SELECT * FROM feeder_runs WHERE code=%s" + (" FOR UPDATE" if lock else "")
    run = conn.execute(query, (code,)).fetchone()
    if run is None:
        raise DomainError(404, "Feeder run not found")
    return run


def create(conn, body, actor):
    decks.find(conn, body.deck_code)
    return conn.execute(
        "INSERT INTO feeder_runs(code,deck_code,submitted_by) VALUES (%s,%s,%s) RETURNING *",
        (body.code, body.deck_code, actor),
    ).fetchone()
