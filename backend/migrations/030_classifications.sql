CREATE TABLE passage_classifications (
    run_code text NOT NULL,
    feed_index smallint NOT NULL,
    double_probability double precision NOT NULL CHECK (double_probability BETWEEN 0 AND 1),
    disposition text NOT NULL CHECK (disposition IN ('single','suspect')),
    PRIMARY KEY (run_code,feed_index),
    FOREIGN KEY (run_code,feed_index) REFERENCES feeder_passages(run_code,feed_index)
);
