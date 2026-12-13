"""Model calls: ask_model for the control plane, embed for the gateway.

Every call records its token counts and latency in the model_usage table,
which scripts/measure_run.sh reads to report the cost of a run.

Providers:
  ask_model  anthropic (default) | openai | fake (deterministic, no key) | none
  embed      voyage (default)    | openai | fake (deterministic, no key)
"""
import hashlib
import json
import math
import re
import time

import httpx

from . import config, db


class EmbeddingUnavailable(Exception):
    """Raised when every embedding attempt failed or timed out."""


def _record(job, kind, model, input_tokens, output_tokens, latency_ms, ok, detail=None):
    try:
        db.execute(
            "INSERT INTO model_usage (job, kind, model, input_tokens, output_tokens,"
            " latency_ms, ok, detail) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
            (job, kind, model, input_tokens, output_tokens, round(latency_ms, 2), ok, detail),
        )
    except Exception:  # usage logging never breaks the caller
        pass


# ---------------------------------------------------------------- ask_model

def ask_model(prompt, *, schema, job, timeout=None, fallback=None, system=None,
              max_tokens=1500):
    """One structured call to the language model.

    Returns a dict that follows `schema` (a JSON Schema object), or `fallback`
    when the provider is off, has no key, times out or answers badly.
    Used only off the request path: by the refresher and the support assistant.
    """
    provider = config.MODEL_PROVIDER
    if provider == "none":
        return fallback
    if provider == "fake":
        started = time.perf_counter()
        answer = _fake_answer(schema)
        _record(job, "ask_model", "fake", 0, 0, (time.perf_counter() - started) * 1000, True)
        return answer
    if not config.MODEL_API_KEY:
        return fallback
    timeout = timeout or config.PROPOSAL_TIMEOUT_S
    started = time.perf_counter()
    try:
        if provider == "anthropic":
            answer, tin, tout = _anthropic(prompt, schema, system, max_tokens, timeout)
        elif provider == "openai":
            answer, tin, tout = _openai(prompt, schema, system, max_tokens, timeout)
        else:
            raise ValueError(f"unknown MODEL_PROVIDER {provider}")
        _record(job, "ask_model", config.MODEL_NAME, tin, tout,
                (time.perf_counter() - started) * 1000, True)
        return answer if isinstance(answer, dict) else fallback
    except Exception as exc:
        _record(job, "ask_model", config.MODEL_NAME, None, None,
                (time.perf_counter() - started) * 1000, False, _detail(exc))
        return fallback


def _detail(exc):
    """Status and the start of the error body, so a failed call can be diagnosed."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"http_{exc.response.status_code}: {exc.response.text[:300]}"
    return type(exc).__name__


def _anthropic(prompt, schema, system, max_tokens, timeout):
    """Claude. The schema goes in the prompt and the reply is parsed as JSON;
    some models reject a forced tool_choice, so no tool is used."""
    body = {
        "model": config.MODEL_NAME,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": prompt + _schema_note(schema)}],
    }
    if system:
        body["system"] = system
    r = httpx.post(
        config.MODEL_BASE_URL or "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": config.MODEL_API_KEY, "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
        json=body, timeout=timeout)
    r.raise_for_status()
    data = r.json()
    usage = data.get("usage", {})
    text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
    return _parse_json(text), usage.get("input_tokens"), usage.get("output_tokens")


def _schema_note(schema):
    return ("\n\nAnswer with one JSON object only, no other text, that follows this"
            " JSON Schema:\n" + json.dumps(schema))


def _parse_json(text):
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        return None
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return None


def _openai(prompt, schema, system, max_tokens, timeout):
    messages = ([{"role": "system", "content": system}] if system else []) + \
               [{"role": "user", "content": prompt}]
    r = httpx.post(
        config.MODEL_BASE_URL or "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {config.MODEL_API_KEY}"},
        json={"model": config.MODEL_NAME, "messages": messages,
              "max_completion_tokens": max_tokens,
              "response_format": {"type": "json_schema",
                                  "json_schema": {"name": "answer", "schema": schema}}},
        timeout=timeout)
    r.raise_for_status()
    data = r.json()
    usage = data.get("usage", {})
    text = data["choices"][0]["message"].get("content") or ""
    return json.loads(text), usage.get("prompt_tokens"), usage.get("completion_tokens")


def _fake_answer(schema):
    """The smallest valid instance of a schema: empty lists, empty strings."""
    t = schema.get("type")
    if t == "object":
        return {k: _fake_answer(v) for k, v in schema.get("properties", {}).items()
                if k in schema.get("required", [])}
    if t == "array":
        return []
    if t in ("number", "integer"):
        return 0
    if t == "boolean":
        return False
    return ""


# ---------------------------------------------------------------- embed

_STOP = set("a an and are as at be by can do does for from have how i in is it me my of "
            "on or our please show tell than that the this to was we what when where which "
            "who why will with you your".split())


def _stem(token):
    for suffix in ("ing", "ed", "es", "s"):
        if len(token) > len(suffix) + 2 and token.endswith(suffix):
            return token[: -len(suffix)]
    return token


def fake_vectors(texts, dims=config.EMBEDDING_DIMS):
    """Deterministic bag-of-words vectors for CI. No network, no key.

    Its scores say nothing about real routing quality; it only keeps the
    pipeline testable without an embedding provider.
    """
    out = []
    for text in texts:
        v = [0.0] * dims
        for token in re.findall(r"[a-z]+", text.lower()):
            if token in _STOP:
                continue
            h = int(hashlib.sha1(_stem(token).encode()).hexdigest(), 16)
            v[h % dims] += 1.0 if (h >> 12) & 1 else -1.0
        out.append(_unit(v))
    return out, sum(len(t.split()) for t in texts)


def _unit(v):
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def _call_provider(texts, input_type, timeout_s):
    provider = config.EMBEDDING_PROVIDER
    if provider == "fake":
        return fake_vectors(texts)
    if not config.EMBEDDING_API_KEY:
        raise EmbeddingUnavailable("no EMBEDDING_API_KEY")
    headers = {"Authorization": f"Bearer {config.EMBEDDING_API_KEY}"}
    if provider == "voyage":
        url = config.EMBEDDING_BASE_URL or "https://api.voyageai.com/v1/embeddings"
        body = {"input": texts, "model": config.EMBEDDING_MODEL, "input_type": input_type,
                "output_dimension": config.EMBEDDING_DIMS}
    elif provider == "openai":
        url = config.EMBEDDING_BASE_URL or "https://api.openai.com/v1/embeddings"
        body = {"input": texts, "model": config.EMBEDDING_MODEL,
                "dimensions": config.EMBEDDING_DIMS}
    else:
        raise EmbeddingUnavailable(f"unknown EMBEDDING_PROVIDER {provider}")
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


def embed(texts, *, job, input_type="query", timeout_ms=None, retries=0,
          wait_on_rate_limit_s=0):
    """Embed a list of texts in one provider call. Raises EmbeddingUnavailable.

    The gateway calls it with the 40 ms budget and no retries: a failure is an
    expected result with its own fallback. The refresher allows a long timeout
    and waits out HTTP 429s, since nothing is waiting on it.
    """
    timeout_ms = timeout_ms or config.EMBED_TIMEOUT_MS
    last = None
    waited = 0.0
    attempt = 0
    while attempt < retries + 1:
        attempt += 1
        started = time.perf_counter()
        try:
            vectors, tokens = _call_provider(texts, input_type, timeout_ms / 1000)
            _record(job, "embed", config.EMBEDDING_MODEL, tokens, 0,
                    (time.perf_counter() - started) * 1000, True)
            return vectors
        except Exception as exc:
            last = exc
            pause = _retry_after(exc)
            if isinstance(exc, httpx.TimeoutException):
                detail = "timeout"
            elif pause is not None:
                detail = "rate_limited"
            elif isinstance(exc, httpx.HTTPStatusError):
                detail = f"http_{exc.response.status_code}"
            else:
                detail = type(exc).__name__
            _record(job, "embed", config.EMBEDDING_MODEL, None, None,
                    (time.perf_counter() - started) * 1000, False, detail)
            if pause is not None and waited + pause <= wait_on_rate_limit_s:
                time.sleep(pause)
                waited += pause
                attempt -= 1          # a rate-limit wait is not a failed attempt
    raise EmbeddingUnavailable(str(last) if last else "no attempt made")


def embed_entry(description, examples, *, job):
    """One vector per entry (Listing 4.2, #C): the description and its examples
    are embedded in one call and averaged into a single unit vector."""
    vectors = embed([description] + list(examples), job=job, input_type="document",
                    timeout_ms=30000, retries=1, wait_on_rate_limit_s=300)
    dims = len(vectors[0])
    return _unit([sum(v[i] for v in vectors) for i in range(dims)])
