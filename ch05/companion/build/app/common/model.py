"""Model calls: ask_model for the control plane, embed for the router.

Every call records its token count and latency in the model_usage table,
which is what scripts/measure_run.sh reads to report the cost of a run.
"""
import hashlib
import json
import math
import re
import time

import httpx

from . import config, db


class EmbeddingUnavailable(Exception):
    """Raised when every embedding attempt failed or the deadline passed."""


def _record(job, kind, model, input_tokens, output_tokens, latency_ms, ok, detail=None):
    try:
        db.execute(
            "INSERT INTO model_usage (job, kind, model, input_tokens, output_tokens,"
            " latency_ms, ok, detail) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
            (job, kind, model, input_tokens, output_tokens, round(latency_ms, 1), ok, detail),
        )
    except Exception:  # usage logging never breaks the caller
        pass


# ---------------------------------------------------------------- ask_model

def ask_model(prompt, *, job, system=None, max_tokens=1024, timeout=None, fallback=None):
    """One call to the language model. Returns parsed JSON, or `fallback`.

    Used only by control-plane jobs, never on the per-event path.
    """
    if config.MODEL_PROVIDER == "none" or not config.MODEL_API_KEY:
        return fallback
    body = {
        "model": config.MODEL_NAME,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": prompt}],
    }
    if system:
        body["system"] = system
    started = time.perf_counter()
    try:
        r = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": config.MODEL_API_KEY,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json=body,
            timeout=timeout or config.MODEL_TIMEOUT_S,
        )
        latency = (time.perf_counter() - started) * 1000
        r.raise_for_status()
        data = r.json()
        usage = data.get("usage", {})
        _record(job, "ask_model", config.MODEL_NAME, usage.get("input_tokens"),
                usage.get("output_tokens"), latency, True)
        text = "".join(b.get("text", "") for b in data.get("content", []))
        return _parse_json(text, fallback)
    except Exception as exc:
        detail = type(exc).__name__
        if isinstance(exc, httpx.HTTPStatusError):
            try:
                err = exc.response.json().get("error", {})
                detail = f"{exc.response.status_code} {err.get('type')}: {err.get('message')}"[:300]
            except Exception:
                detail = f"{exc.response.status_code}"
        _record(job, "ask_model", config.MODEL_NAME, None, None,
                (time.perf_counter() - started) * 1000, False, detail)
        return fallback


def _parse_json(text, fallback):
    match = re.search(r"\{.*\}|\[.*\]", text, re.S)
    if not match:
        return fallback
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return fallback


# ---------------------------------------------------------------- embed

def _fake_vectors(texts, dims=256):
    """Deterministic bag-of-words vectors for CI. No network, no key."""
    out = []
    for text in texts:
        v = [0.0] * dims
        for token in re.findall(r"[a-z0-9]+", text.lower()):
            h = int(hashlib.sha1(token.encode()).hexdigest(), 16)
            v[h % dims] += 1.0 if (h >> 8) & 1 else -1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        out.append([x / n for x in v])
    return out, sum(len(t.split()) for t in texts)


def _call_provider(texts, input_type, timeout_s):
    provider = config.EMBEDDING_PROVIDER
    if provider == "fake":
        return _fake_vectors(texts)
    if not config.EMBEDDING_API_KEY:
        raise EmbeddingUnavailable("no EMBEDDING_API_KEY")
    headers = {"Authorization": f"Bearer {config.EMBEDDING_API_KEY}"}
    if provider == "voyage":
        url = config.EMBEDDING_BASE_URL or "https://api.voyageai.com/v1/embeddings"
        body = {"input": texts, "model": config.EMBEDDING_MODEL, "input_type": input_type}
    elif provider == "openai":
        url = config.EMBEDDING_BASE_URL or "https://api.openai.com/v1/embeddings"
        body = {"input": texts, "model": config.EMBEDDING_MODEL}
    else:
        raise EmbeddingUnavailable(f"unknown provider {provider}")
    r = httpx.post(url, headers=headers, json=body, timeout=timeout_s)
    r.raise_for_status()
    data = r.json()
    rows = sorted(data["data"], key=lambda d: d.get("index", 0))
    usage = data.get("usage", {})
    tokens = usage.get("total_tokens") or usage.get("prompt_tokens")
    return [row["embedding"] for row in rows], tokens


def _retry_after(exc):
    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 429:
        try:
            return float(exc.response.headers.get("retry-after", 21))
        except ValueError:
            return 21.0
    return None


def embed(texts, *, job, input_type="query", timeout_ms=None, retries=0, deadline=None,
          wait_on_rate_limit_s=0):
    """Embed a list of texts in one provider call, with timeout and retries.

    `deadline` is a time.monotonic() value; no attempt starts after it, and an
    attempt's timeout is cut so it cannot run past it (the router's hold cap).
    `wait_on_rate_limit_s` lets a control-plane job wait out HTTP 429 responses
    (low-tier embedding accounts allow a few requests a minute). The router
    passes 0: on its path a rate limit is a failure and the note goes to retry.
    """
    timeout_ms = timeout_ms or config.EMBED_TIMEOUT_MS
    last = None
    waited = 0.0
    attempt = 0
    while attempt < retries + 1:
        attempt += 1
        budget = timeout_ms / 1000
        if deadline is not None:
            budget = min(budget, deadline - time.monotonic())
            if budget <= 0:
                break
        started = time.perf_counter()
        try:
            vectors, tokens = _call_provider(texts, input_type, budget)
            _record(job, "embed", config.EMBEDDING_MODEL, tokens, 0,
                    (time.perf_counter() - started) * 1000, True)
            return vectors
        except Exception as exc:
            last = exc
            pause = _retry_after(exc)
            detail = "rate_limited" if pause is not None else type(exc).__name__
            _record(job, "embed", config.EMBEDDING_MODEL, None, None,
                    (time.perf_counter() - started) * 1000, False, detail)
            if pause is not None and waited + pause <= wait_on_rate_limit_s:
                time.sleep(pause)
                waited += pause
                attempt -= 1          # a rate-limit wait is not a failed attempt
    raise EmbeddingUnavailable(str(last) if last else "deadline passed")
