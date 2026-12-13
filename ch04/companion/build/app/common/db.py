"""Small Postgres helpers. One connection per thread, autocommit."""
import json
import threading

import psycopg
from psycopg.rows import dict_row

from . import config

_local = threading.local()


def conn(url=None):
    url = url or config.OPS_DATABASE_URL
    cache = getattr(_local, "conns", None)
    if cache is None:
        cache = _local.conns = {}
    c = cache.get(url)
    if c is None or c.closed:
        c = psycopg.connect(url, autocommit=True, row_factory=dict_row)
        cache[url] = c
    return c


def execute(sql, params=(), url=None):
    with conn(url).cursor() as cur:
        cur.execute(sql, params)


def query(sql, params=(), url=None):
    with conn(url).cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def one(sql, params=(), url=None):
    rows = query(sql, params, url)
    return rows[0] if rows else None


def jsonb(value):
    return json.dumps(value)


def vector_literal(values):
    """pgvector text form, so no driver adapter is needed."""
    return "[" + ",".join(f"{v:.6f}" for v in values) + "]"
