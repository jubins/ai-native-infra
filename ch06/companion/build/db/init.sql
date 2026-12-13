-- Chapter 6 build: the ops database (Postgres) and the Orders tables.
-- New in this chapter: error_logs, model_usage (one row per model call),
-- incident_candidates, pages, alert_history, replays, ops_queries.

-- ------------------------------------------------------------ Orders
CREATE TABLE orders (
    order_id     TEXT PRIMARY KEY,
    status       TEXT NOT NULL,            -- confirmed | failed
    shipping_tier TEXT,
    source       TEXT,                     -- topic/partition/offset it came from
    trace_id     TEXT,
    attempts     INTEGER NOT NULL DEFAULT 0,
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO orders (order_id, status, shipping_tier) SELECT g::text, 'confirmed', 'standard'
FROM generate_series(1000, 1199) g;     -- orders the gateway's traffic reads

-- ------------------------------------------------------------ registry and history
CREATE TABLE capabilities (                 -- the capability registry, one row per service
    id          TEXT PRIMARY KEY,
    kind        TEXT NOT NULL,
    owner       TEXT NOT NULL,
    description TEXT NOT NULL,
    does_not    TEXT,
    calls       TEXT[] NOT NULL DEFAULT '{}'
);

CREATE TABLE deploys (
    id         BIGSERIAL PRIMARY KEY,
    service    TEXT NOT NULL,
    version    TEXT NOT NULL,
    change     TEXT,
    at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE incidents (                     -- engineer-confirmed only; no agent writes here
    id          BIGSERIAL PRIMARY KEY,
    title       TEXT NOT NULL,
    service     TEXT NOT NULL,
    cause       TEXT,
    candidate_id BIGINT,
    declared_by TEXT NOT NULL,
    started_at  TIMESTAMPTZ NOT NULL,
    resolved_at TIMESTAMPTZ
);

-- ------------------------------------------------------------ telemetry kept in the ops database
CREATE TABLE error_logs (                    -- last seven days of logs.errors (the sink)
    id        BIGSERIAL PRIMARY KEY,
    at        TIMESTAMPTZ NOT NULL,
    service   TEXT NOT NULL,
    message   TEXT NOT NULL,
    signature TEXT NOT NULL,
    trace_id  TEXT,
    span_id   TEXT,
    order_id  TEXT
);
CREATE INDEX ON error_logs (at);

CREATE TABLE triage_decisions (              -- one per error signature (the triage worker)
    id        BIGSERIAL PRIMARY KEY,
    at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    service   TEXT NOT NULL,
    signature TEXT NOT NULL,
    severity  TEXT NOT NULL,
    owner     TEXT NOT NULL,
    source    TEXT NOT NULL,                 -- rules | model
    UNIQUE (service, signature)
);

CREATE TABLE alert_history (                 -- every notification Alertmanager sent
    id          BIGSERIAL PRIMARY KEY,
    at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    alertname   TEXT NOT NULL,
    service     TEXT,
    team        TEXT,
    severity    TEXT,
    status      TEXT NOT NULL,               -- firing | resolved
    fingerprint TEXT NOT NULL,
    starts_at   TIMESTAMPTZ,
    labels      JSONB NOT NULL
);

CREATE TABLE pages (                          -- what the on-call receivers got
    id          BIGSERIAL PRIMARY KEY,
    at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    receiver    TEXT NOT NULL,
    alertname   TEXT NOT NULL,
    service     TEXT,
    fingerprint TEXT NOT NULL,
    note        TEXT                          -- the investigation agent may add a note
);

CREATE TABLE tickets (
    id        BIGSERIAL PRIMARY KEY,
    at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    alertname TEXT NOT NULL,
    service   TEXT
);

-- ------------------------------------------------------------ AI-native additions
CREATE TABLE model_usage (                   -- one row per model call (listing 6.5)
    id            BIGSERIAL PRIMARY KEY,
    at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    component     TEXT NOT NULL,
    kind          TEXT NOT NULL,             -- chat | embeddings
    model         TEXT NOT NULL,
    input_tokens  INTEGER,
    output_tokens INTEGER,
    latency_ms    DOUBLE PRECISION,
    source        TEXT NOT NULL,             -- model | fallback
    reason        TEXT,
    trace_id      TEXT,
    step          TEXT                       -- which step of the caller made the call
);

CREATE TABLE signature_embeddings (          -- each signature is embedded once
    signature  TEXT PRIMARY KEY,
    model      TEXT NOT NULL,
    vector     JSONB NOT NULL
);

CREATE TABLE incident_candidates (
    id               BIGSERIAL PRIMARY KEY,
    at               TIMESTAMPTZ NOT NULL DEFAULT now(),
    service          TEXT NOT NULL,
    status           TEXT NOT NULL DEFAULT 'open',      -- open | declared | rejected
    severity         TEXT NOT NULL,
    severity_floor   TEXT NOT NULL,
    owners           TEXT[] NOT NULL,
    notify           TEXT[] NOT NULL DEFAULT '{}',
    summary          TEXT NOT NULL,
    next_step        TEXT,
    groups           JSONB NOT NULL,
    alert_fingerprints TEXT[] NOT NULL,
    triage_decision_ids BIGINT[] NOT NULL DEFAULT '{}',
    trace_ids        TEXT[] NOT NULL DEFAULT '{}',
    tool_calls       JSONB NOT NULL,
    requests         JSONB NOT NULL DEFAULT '[]',
    model            TEXT,
    prompt_version   TEXT NOT NULL,
    raw_response     TEXT,
    source           TEXT NOT NULL,                      -- model | fallback
    reason           TEXT,
    steps            INTEGER NOT NULL DEFAULT 0,
    duration_ms      DOUBLE PRECISION
);

CREATE TABLE replays (                        -- the Orders replay job's record (listing 6.6)
    id           BIGSERIAL PRIMARY KEY,
    at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    order_id     TEXT NOT NULL,
    candidate_id BIGINT,
    outcome      TEXT NOT NULL
);

CREATE TABLE ops_queries (                    -- one row per /ops/query question
    id          BIGSERIAL PRIMARY KEY,
    at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    question    TEXT NOT NULL,
    queries     JSONB NOT NULL DEFAULT '[]',
    check_result TEXT NOT NULL,
    rows_returned INTEGER NOT NULL DEFAULT 0,
    answer      TEXT,
    source      TEXT NOT NULL
);

CREATE TABLE rule_proposals (
    id          BIGSERIAL PRIMARY KEY,
    at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    rules       TEXT NOT NULL,
    why         TEXT,
    status      TEXT NOT NULL,                -- for_review | rejected
    pages_before INTEGER,
    pages_after INTEGER,
    reason      TEXT,
    window_days DOUBLE PRECISION
);

-- ------------------------------------------------------------ roles (ADR-011)
-- The investigation agent reads everything and writes only its own records.
CREATE ROLE investigator LOGIN PASSWORD 'investigator';
GRANT SELECT ON ALL TABLES IN SCHEMA public TO investigator;
GRANT INSERT ON incident_candidates, model_usage, ops_queries, signature_embeddings,
                rule_proposals TO investigator;
GRANT UPDATE (note) ON pages TO investigator;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO investigator;
REVOKE INSERT, UPDATE, DELETE ON incidents FROM investigator;   -- explicit, for the record

-- Model-drafted log queries run as ops_reader: SELECT on error_logs only.
CREATE ROLE ops_reader NOLOGIN;
GRANT SELECT ON error_logs TO ops_reader;
GRANT ops_reader TO investigator;
