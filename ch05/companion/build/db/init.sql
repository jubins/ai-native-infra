-- Chapter 5 build schema.
-- capabilities, route_tables and routing_audit carry over from the semantic
-- gateway build; Listing 5.4 adds routing_audit.source and the consumer kind.

CREATE TABLE capabilities (
    id            TEXT PRIMARY KEY,
    kind          TEXT NOT NULL CHECK (kind IN ('service','tool','skill','event_type')),
    targets       TEXT[] NOT NULL DEFAULT '{}',
    calls         JSONB NOT NULL,
    description   TEXT NOT NULL,
    does_not      TEXT,
    examples      JSONB NOT NULL DEFAULT '[]',
    owner         TEXT,
    table_version INTEGER
);

CREATE TABLE route_tables (
    version         SERIAL PRIMARY KEY,
    published_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    embedding_model TEXT NOT NULL,
    entries         JSONB NOT NULL
);

CREATE TABLE route_proposals (          -- model proposals wait here for review
    id         SERIAL PRIMARY KEY,
    entry_id   TEXT NOT NULL,
    example    TEXT NOT NULL,
    why        TEXT,
    status     TEXT NOT NULL DEFAULT 'open',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE routing_audit (
    id            BIGSERIAL PRIMARY KEY,
    at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    order_id      TEXT,
    kind          TEXT NOT NULL,          -- route | no_route | retry
    topics        TEXT[] NOT NULL DEFAULT '{}',
    category      TEXT,
    score         DOUBLE PRECISION,
    margin        DOUBLE PRECISION,
    priority      TEXT,
    why           TEXT,
    reason        TEXT,
    candidates    JSONB NOT NULL DEFAULT '[]',
    table_version INTEGER
);
ALTER TABLE routing_audit ADD COLUMN source TEXT;  -- topic/partition/offset (Listing 5.4, #C)

CREATE TABLE unrouted_notes (
    id     BIGSERIAL PRIMARY KEY,
    note   TEXT NOT NULL,
    source TEXT,
    at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE derived_event_marks (      -- readers mark derived events useful or not (5.3.2)
    id        BIGSERIAL PRIMARY KEY,
    source    TEXT NOT NULL,
    reader    TEXT NOT NULL,
    useful    BOOLEAN NOT NULL,
    at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE load_policies (            -- proposed every five minutes, inside fixed bounds
    version      SERIAL PRIMARY KEY,
    group_id     TEXT NOT NULL,
    l1           INTEGER NOT NULL DEFAULT 5000 CHECK (l1 BETWEEN 100 AND 100000),
    l2           INTEGER NOT NULL DEFAULT 200  CHECK (l2 BETWEEN 10 AND 10000),
    batch_normal INTEGER NOT NULL DEFAULT 500  CHECK (batch_normal BETWEEN 100 AND 500),
    max_pause_s  INTEGER NOT NULL DEFAULT 30   CHECK (max_pause_s BETWEEN 0 AND 30),
    drain_ratio  INTEGER NOT NULL DEFAULT 4    CHECK (drain_ratio BETWEEN 1 AND 10),
    published_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO load_policies (group_id) VALUES ('event-router'), ('orders');

CREATE TABLE processed_orders (         -- Orders starts an order once, from either lane
    order_id   TEXT PRIMARY KEY,
    lane       TEXT NOT NULL,
    source     TEXT NOT NULL,
    started_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE agent_handled (           -- the agent's record of work already done
    order_id   TEXT NOT NULL,
    source     TEXT NOT NULL,
    handled_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (order_id, source)
);

CREATE TABLE model_usage (              -- read by scripts/measure_run.sh
    id            BIGSERIAL PRIMARY KEY,
    at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    job           TEXT NOT NULL,
    kind          TEXT NOT NULL,          -- ask_model | embed
    model         TEXT NOT NULL,
    input_tokens  INTEGER,
    output_tokens INTEGER,
    latency_ms    DOUBLE PRECISION,
    ok            BOOLEAN NOT NULL,
    detail        TEXT
);
