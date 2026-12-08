from core.errors import DomainError
from domain.sorting import score


def run(conn, kind, payload):
    if kind != "ticket-sort":
        raise DomainError(400, "Unsupported feeder job")
    return score(conn, payload["code"])
