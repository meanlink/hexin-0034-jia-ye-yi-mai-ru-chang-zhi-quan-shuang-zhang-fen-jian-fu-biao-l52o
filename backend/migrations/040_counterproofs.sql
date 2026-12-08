CREATE TABLE restamp_checks (
    run_code text NOT NULL,
    feed_index smallint NOT NULL,
    verifier_id bigint NOT NULL REFERENCES users(id),
    physical_count smallint NOT NULL CHECK (physical_count BETWEEN 0 AND 2),
    verified_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (run_code,feed_index),
    FOREIGN KEY (run_code,feed_index) REFERENCES passage_classifications(run_code,feed_index)
);
CREATE TABLE witnessed_stubs (
    run_code text NOT NULL,
    feed_index smallint NOT NULL,
    stub_serial integer NOT NULL CHECK (stub_serial BETWEEN 1 AND 1000199),
    PRIMARY KEY (run_code,feed_index,stub_serial),
    FOREIGN KEY (run_code,feed_index) REFERENCES restamp_checks(run_code,feed_index)
);
