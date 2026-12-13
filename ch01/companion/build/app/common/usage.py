"""Usage records for every model call: tokens and latency.

Rows are queued and written by a background thread, so recording never adds
a database round trip to the caller. They go to the model_usage table, or to
a JSON-lines file (config.USAGE_LOG) when Postgres is not reachable, as in
the standalone demos. scripts/measure_run.sh reads the table.
"""
import atexit
import json
import queue
import threading
import time

from . import config, db

_q = queue.Queue()
_started = False
_lock = threading.Lock()


def record(job, provider, model, input_tokens, output_tokens, latency_ms, outcome, detail=None):
    """outcome: ok | timeout | error | malformed | low_confidence | no_provider"""
    _ensure_writer()
    _q.put({
        "ts": time.time(), "job": job, "provider": provider, "model": model,
        "input_tokens": input_tokens, "output_tokens": output_tokens,
        "latency_ms": None if latency_ms is None else round(latency_ms, 1),
        "outcome": outcome, "detail": detail,
    })


def _write(row):
    try:
        db.execute(
            "INSERT INTO model_usage (job, provider, model, input_tokens, output_tokens,"
            " latency_ms, outcome, detail) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
            (row["job"], row["provider"], row["model"], row["input_tokens"],
             row["output_tokens"], row["latency_ms"], row["outcome"], row["detail"]),
        )
    except Exception:
        db.reset()
        try:
            with open(config.USAGE_LOG, "a") as f:
                f.write(json.dumps(row) + "\n")
        except OSError:
            pass  # usage logging never breaks the caller


def _loop():
    while True:
        row = _q.get()
        try:
            _write(row)
        finally:
            _q.task_done()


def _ensure_writer():
    global _started
    if _started:
        return
    with _lock:
        if not _started:
            threading.Thread(target=_loop, name="usage-writer", daemon=True).start()
            _started = True


def flush(timeout=5.0):
    """Wait until queued rows are written (called at process exit)."""
    if not _started:
        return
    deadline = time.monotonic() + timeout
    while _q.unfinished_tasks and time.monotonic() < deadline:
        time.sleep(0.02)


atexit.register(flush)
