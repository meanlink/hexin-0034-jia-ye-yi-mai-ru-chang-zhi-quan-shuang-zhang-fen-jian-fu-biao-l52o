from collections import Counter

from core.errors import DomainError


def record(conn, body):
    return conn.execute(
        "INSERT INTO feeder_calibration(sample_code,paper_grade,sheet_count,thickness_um,transmission_pct) "
        "VALUES (%(sample_code)s,%(paper_grade)s,%(sheet_count)s,%(thickness_um)s,%(transmission_pct)s) RETURNING *",
        body.model_dump(),
    ).fetchone()


def tally(conn):
    return conn.execute(
        "SELECT paper_grade,sheet_count,count(*) AS samples FROM feeder_calibration "
        "GROUP BY paper_grade,sheet_count ORDER BY paper_grade,sheet_count"
    ).fetchall()


def snapshot(conn, grade):
    conn.execute("LOCK TABLE feeder_calibration IN SHARE MODE")
    rows = conn.execute(
        "SELECT id,sheet_count FROM feeder_calibration WHERE paper_grade=%s ORDER BY id DESC LIMIT 120", (grade,),
    ).fetchall()
    counts = Counter(r["sheet_count"] for r in rows)
    if min(counts[1], counts[2]) < 6:
        raise DomainError(409, "This paper grade needs six calibration strips in each sheet class")
    return rows[0]["id"]


def samples(conn, grade, last_id):
    rows = conn.execute(
        "SELECT thickness_um,transmission_pct,sheet_count FROM feeder_calibration "
        "WHERE paper_grade=%s AND id<=%s ORDER BY id DESC LIMIT 120", (grade, last_id),
    ).fetchall()
    return list(reversed(rows))
