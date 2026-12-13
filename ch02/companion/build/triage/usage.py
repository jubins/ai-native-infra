"""Token and latency records for every model and embedding call.

Each call goes through record(). The worker installs a sink that writes the
row to the model_usage table, which scripts/measure_run.sh reports on. While a
decision is being made, rows are also collected for that decision so its audit
record can carry its own token totals.
"""
import contextvars

current_signature = contextvars.ContextVar("current_signature", default=None)
_collector = contextvars.ContextVar("usage_collector", default=None)
_sink = None


def set_sink(fn):
    """fn(row) persists one usage row. Failures in the sink are ignored."""
    global _sink
    _sink = fn


def record(*, job, kind, provider, model, input_tokens, output_tokens, latency_ms,
           ok, detail=None):
    row = {
        "job": job, "kind": kind, "provider": provider, "model": model,
        "input_tokens": input_tokens, "output_tokens": output_tokens,
        "latency_ms": round(latency_ms, 1), "ok": ok, "detail": detail,
        "signature": current_signature.get(),
    }
    rows = _collector.get()
    if rows is not None:
        rows.append(row)
    if _sink is not None:
        try:
            _sink(row)
        except Exception:          # usage logging never breaks the caller
            pass
    return row


class collect:
    """Context manager that gathers the usage rows recorded inside it."""

    def __enter__(self):
        self.rows = []
        self._token = _collector.set(self.rows)
        return self

    def __exit__(self, *exc):
        _collector.reset(self._token)
        return False

    def totals(self):
        def total(key):
            return sum(r[key] or 0 for r in self.rows if r["kind"] == "generate")
        return {
            "model_calls": sum(1 for r in self.rows if r["kind"] == "generate"),
            "embedding_calls": sum(1 for r in self.rows if r["kind"] == "embed"),
            "input_tokens": total("input_tokens"),
            "output_tokens": total("output_tokens"),
        }
