CREATE TABLE feeder_runs (
    code text PRIMARY KEY,
    deck_code text NOT NULL UNIQUE REFERENCES ticket_decks(code),
    submitted_by bigint NOT NULL REFERENCES users(id),
    state text NOT NULL DEFAULT 'intake' CHECK (state IN ('intake','queued','scored','released')),
    calibration_max_id bigint REFERENCES feeder_calibration(id),
    job_id bigint REFERENCES jobs(id),
    released_by bigint REFERENCES users(id),
    released_at timestamptz,
    CHECK ((state='released')=(released_at IS NOT NULL AND released_by IS NOT NULL)),
    CHECK (released_by IS NULL OR released_by<>submitted_by)
);
CREATE TABLE feeder_passages (
    run_code text NOT NULL REFERENCES feeder_runs(code),
    feed_index smallint NOT NULL CHECK (feed_index BETWEEN 1 AND 200),
    leading_serial integer NOT NULL CHECK (leading_serial BETWEEN 1 AND 1000199),
    thickness_um double precision NOT NULL CHECK (thickness_um BETWEEN 30 AND 800),
    transmission_pct double precision NOT NULL CHECK (transmission_pct BETWEEN 1 AND 99),
    PRIMARY KEY (run_code,feed_index)
);
