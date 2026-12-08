from core.errors import DomainError


def find(conn, code):
    row = conn.execute("SELECT * FROM ticket_decks WHERE code=%s", (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Ticket deck not found")
    return row


def create(conn, deck):
    return conn.execute(
        "INSERT INTO ticket_decks(code,event_label,paper_grade,first_serial,last_serial) "
        "VALUES (%(code)s,%(event_label)s,%(paper_grade)s,%(first_serial)s,%(last_serial)s) RETURNING *",
        deck.model_dump(),
    ).fetchone()


def all_decks(conn):
    return conn.execute("SELECT * FROM ticket_decks ORDER BY code").fetchall()


def in_span(deck, serial):
    return deck["first_serial"] <= serial <= deck["last_serial"]
