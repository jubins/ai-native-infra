"""Small synchronous helpers over psycopg for the control-plane database.

The gateway uses these from a background thread only, never while a request
waits, so a slow database cannot add latency to the fast path.
"""
import json

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from . import config


def connect(url=None):
    return psycopg.connect(url or config.PLATFORM_DB_URL, autocommit=True, row_factory=dict_row)


def query(sql, params=None, url=None):
    with connect(url) as conn:
        return conn.execute(sql, params or ()).fetchall()


def one(sql, params=None, url=None):
    rows = query(sql, params, url)
    return rows[0] if rows else None


def execute(sql, params=None, url=None):
    with connect(url) as conn:
        conn.execute(sql, params or ())


def jsonb(value):
    """Wrap a Python value for a JSONB column."""
    return Jsonb(value, dumps=lambda v: json.dumps(v, default=str))
