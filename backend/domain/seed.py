def seed(conn):
    conn.execute(
        "INSERT INTO ticket_decks(code,event_label,paper_grade,first_serial,last_serial) "
        "VALUES ('BM-KF-4','白麓秋季义卖','kraft',101,104) ON CONFLICT DO NOTHING"
    )
    gauges = ((-7, -4), (-4, 5), (-1, -2), (1, 4), (3, -1), (5, -5), (7, 2), (0, 1))
    for paper, offset in (("kraft", 0), ("cream", -7), ("white", -14)):
        for sheets, thickness, clarity in ((1, 117, 76), (2, 233, 42)):
            for idx, (delta_t, delta_c) in enumerate(gauges, 1):
                conn.execute(
                    "INSERT INTO feeder_calibration(sample_code,paper_grade,sheet_count,thickness_um,transmission_pct) "
                    "VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                    (f"{paper.upper()}-{sheets}-{idx}", paper, sheets,
                     thickness + offset + delta_t, clarity + delta_c),
                )
