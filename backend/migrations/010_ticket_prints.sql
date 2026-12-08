CREATE TABLE ticket_decks (
    code text PRIMARY KEY,
    event_label text NOT NULL,
    paper_grade text NOT NULL CHECK (paper_grade IN ('kraft','cream','white')),
    first_serial integer NOT NULL CHECK (first_serial BETWEEN 1 AND 1000000),
    last_serial integer NOT NULL CHECK (last_serial BETWEEN 1 AND 1000199),
    CHECK (last_serial >= first_serial AND last_serial < first_serial + 200)
);
CREATE TABLE feeder_calibration (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sample_code text NOT NULL UNIQUE,
    paper_grade text NOT NULL CHECK (paper_grade IN ('kraft','cream','white')),
    sheet_count smallint NOT NULL CHECK (sheet_count IN (1,2)),
    thickness_um double precision NOT NULL CHECK (thickness_um BETWEEN 30 AND 800),
    transmission_pct double precision NOT NULL CHECK (transmission_pct BETWEEN 1 AND 99)
);
CREATE INDEX calibration_grade_snapshot ON feeder_calibration(paper_grade,id);
