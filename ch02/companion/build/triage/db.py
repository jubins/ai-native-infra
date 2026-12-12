"""Postgres access for the worker, its tools and jobs.

The worker connects as the `triage` role (Listing 2.10), which can read
incidents and deploys and write only its own tables (ADR-007, AI MAY NOT).
"""
import json
import time

import config

_conn = None


def connect(url=None, wait_s=60):
    import psycopg
    deadline = time.monotonic() + wait_s
    while True:
        try:
            return psycopg.connect(url or config.DATABASE_URL, autocommit=True)
        except psycopg.OperationalError:
            if time.monotonic() > deadline:
                raise
            time.sleep(1)


def conn():
    global _conn
    if _conn is None or _conn.closed:
        _conn = connect()
    return _conn


def query(sql, params=(), timeout_ms=None):
    c = conn()
    with c.cursor() as cur:
        if timeout_ms:
            cur.execute(f"SET statement_timeout = {int(timeout_ms)}")
        try:
            cur.execute(sql, params)
            cols = [d.name for d in cur.description] if cur.description else []
            return [dict(zip(cols, row)) for row in cur.fetchall()] if cols else []
        finally:
            if timeout_ms:
                cur.execute("SET statement_timeout = 0")


def _adapt(v):
    """dicts and lists of dicts go to jsonb columns; lists of ints to int[]."""
    from psycopg.types.json import Jsonb
    if isinstance(v, dict) or (isinstance(v, list) and any(isinstance(x, dict) for x in v)):
        return Jsonb(json.loads(json.dumps(v, default=str)))
    return v


def insert(table, row):
    cols = list(row)
    values = [_adapt(v) for v in row.values()]
    sql = (f"INSERT INTO {table} ({', '.join(cols)}) VALUES "
           f"({', '.join(['%s'] * len(cols))})")
    with conn().cursor() as cur:
        cur.execute(sql, values)


def usage_sink(row):
    insert("model_usage", row)
