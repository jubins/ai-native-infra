"""Small Postgres helpers. One connection per thread, autocommit."""
import json
import threading

import psycopg
from psycopg.rows import dict_row

from . import config

_local = threading.local()


def conn():
    c = getattr(_local, "conn", None)
    if c is None or c.closed:
        c = psycopg.connect(config.DATABASE_URL, autocommit=True, row_factory=dict_row,
                            connect_timeout=3)
        _local.conn = c
    return c


def reset():
    c = getattr(_local, "conn", None)
    if c is not None:
        try:
            c.close()
        except Exception:
            pass
    _local.conn = None


def execute(sql, params=()):
    with conn().cursor() as cur:
        cur.execute(sql, params)


def query(sql, params=()):
    with conn().cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def one(sql, params=()):
    rows = query(sql, params)
    return rows[0] if rows else None


def jsonb(value):
    return json.dumps(value)
