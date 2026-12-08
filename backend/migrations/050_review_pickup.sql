-- 050: 复核取件单、复标台前三片叫片与交盒回看快照
-- 同一进给批的每一次过片在取件单中恰好对应一条取件项；
-- 重跑/恢复只按自然键幂等刷新，绝不新增分数或取件项。

CREATE TABLE review_pickup_items (
    run_code text NOT NULL REFERENCES feeder_runs(code) ON DELETE CASCADE,
    feed_index smallint NOT NULL CHECK (feed_index BETWEEN 1 AND 200),
    -- clear_double=清晰双张，boundary=单双张分界片，clear_single=清晰单张
    sheet_class text NOT NULL CHECK (sheet_class IN ('clear_double', 'boundary', 'clear_single')),
    -- 叫片类别名次：0 清晰双张最先，1 分界片居中且可比较，2 清晰单张最后
    class_rank smallint NOT NULL CHECK (class_rank BETWEEN 0 AND 2),
    double_probability double precision NOT NULL CHECK (double_probability BETWEEN 0 AND 1),
    -- 保留不同过片差异的复核分（0..100），不再把分界片压成同一个满分
    review_score double precision NOT NULL CHECK (review_score BETWEEN 0 AND 100),
    -- 全批唯一的总名次，1 为复标台第一叫片
    call_rank integer NOT NULL CHECK (call_rank >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (run_code, feed_index),
    UNIQUE (run_code, call_rank),
    FOREIGN KEY (run_code, feed_index)
        REFERENCES feeder_passages(run_code, feed_index) ON DELETE CASCADE
);

-- 复标台开场叫片：每批固化“前三片”的有序结果
CREATE TABLE call_lists (
    run_code text PRIMARY KEY REFERENCES feeder_runs(code) ON DELETE CASCADE,
    call_size smallint NOT NULL CHECK (call_size BETWEEN 1 AND 3),
    ordered_indices smallint[] NOT NULL,
    snapshot jsonb NOT NULL,
    generated_at timestamptz NOT NULL DEFAULT now()
);

-- 交盒瞬间冻结当时的前三片与复标结果，之后任何重跑都不改写这份回看记录
CREATE TABLE handover_snapshots (
    run_code text PRIMARY KEY REFERENCES feeder_runs(code),
    taken_at timestamptz NOT NULL DEFAULT now(),
    released_by bigint NOT NULL REFERENCES users(id),
    batch_size integer NOT NULL CHECK (batch_size >= 0),
    top_three jsonb NOT NULL,
    restamp_results jsonb NOT NULL,
    reconciliation jsonb NOT NULL
);

CREATE INDEX review_pickup_run_rank ON review_pickup_items(run_code, call_rank);
CREATE INDEX handover_snapshots_released_at ON handover_snapshots(taken_at);
