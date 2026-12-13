"""Model calls (listing 6.5): every call gets a GenAI span and a model_usage row.

ask_model returns parsed JSON from the language model or the caller's
fallback; embed returns vectors or raises EmbeddingUnavailable. Both record
a row whether the answer came from the model or from the fallback, so each
agent's fallback rate and token use are visible in Prometheus and the ops DB.
"""
import hashlib
import json
import math
import re
import time
from dataclasses import dataclass

import httpx
from opentelemetry.trace import SpanKind

from . import config, db, telemetry

_calls = None


class EmbeddingUnavailable(Exception):
    pass


@dataclass
class Result:
    value: object
    source: str            # model | fallback
    reason: str | None
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: float
    raw: str | None = None


def _counter():
    global _calls
    if _calls is None:
        _calls = telemetry.meter().create_counter(
            "gen_ai_calls_total", description="Model calls by component and answer source")
    return _calls


def _record(component, kind, model, res, step):
    trace_id, _ = telemetry.current_ids()
    try:
        db.execute(
            "INSERT INTO model_usage (component, kind, model, input_tokens, output_tokens,"
            " latency_ms, source, reason, trace_id, step) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (component, kind, model, res.input_tokens, res.output_tokens,
             round(res.latency_ms, 1), res.source, res.reason, trace_id, step))
    except Exception:
        pass
    _counter().add(1, {"component": component, "kind": kind, "source": res.source})


# ---------------------------------------------------------------- ask_model

def ask_model(prompt, *, fallback, schema=None, system=None, timeout=20.0, max_tokens=1024,
              component=None, step=None):
    """One language-model call inside its envelope. Returns a Result."""
    component = component or config.SERVICE
    with telemetry.tracer().start_as_current_span(
            f"chat {config.MODEL_NAME}", kind=SpanKind.CLIENT) as span:
        span.set_attribute("gen_ai.operation.name", "chat")
        span.set_attribute("gen_ai.provider.name", config.PROVIDER_NAME)
        span.set_attribute("gen_ai.request.model", config.MODEL_NAME)
        if step:
            span.set_attribute("app.step", step)
        res = _call_inside_envelope(prompt, schema, system, timeout, max_tokens, fallback)
        if res.input_tokens is not None:
            span.set_attribute("gen_ai.usage.input_tokens", res.input_tokens)
            span.set_attribute("gen_ai.usage.output_tokens", res.output_tokens)
        span.set_attribute("app.answer_source", res.source)
        if res.reason and res.source == "fallback":
            span.set_attribute("error.type", res.reason)
        _record(component, "chat", config.MODEL_NAME, res, step)
        return res


def _call_inside_envelope(prompt, schema, system, timeout, max_tokens, fallback):
    started = time.perf_counter()

    def fb(reason, i=None, o=None, raw=None):
        return Result(fallback, "fallback", reason, i, o,
                      (time.perf_counter() - started) * 1000, raw)

    if config.MODEL_PROVIDER == "none" or not config.MODEL_API_KEY:
        return fb("model_unavailable")
    body = {"model": config.MODEL_NAME, "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}]}
    if system:
        body["system"] = system
    try:
        r = httpx.post("https://api.anthropic.com/v1/messages",
                       headers={"x-api-key": config.MODEL_API_KEY,
                                "anthropic-version": "2023-06-01",
                                "content-type": "application/json"},
                       json=body, timeout=timeout)
        r.raise_for_status()
    except httpx.TimeoutException:
        return fb("timeout")
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        return fb("model_unavailable" if code in (401, 403) else f"http_{code}")
    except Exception as exc:
        return fb(type(exc).__name__)
    data = r.json()
    usage = data.get("usage", {})
    i, o = usage.get("input_tokens"), usage.get("output_tokens")
    text = "".join(b.get("text", "") for b in data.get("content", []))
    value = _parse_json(text)
    if value is None:
        return fb("unparseable", i, o, text)
    if schema is not None:
        problem = schema(value)
        if problem:
            return fb(f"schema:{problem}", i, o, text)
    return Result(value, "model", None, i, o, (time.perf_counter() - started) * 1000, text)


def _parse_json(text):
    """The JSON object or array in a reply, with or without a code fence around it."""
    t = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if fence:
        t = fence.group(1).strip()
    for opener, closer in (("{", "}"), ("[", "]")):
        i, j = t.find(opener), t.rfind(closer)
        if i != -1 and j > i:
            try:
                return json.loads(t[i:j + 1])
            except json.JSONDecodeError:
                continue
    return None


# ---------------------------------------------------------------- embed

def _fake_vectors(texts, dims=256):
    """Deterministic bag-of-words vectors for CI. No network, no key."""
    out = []
    for text in texts:
        v = [0.0] * dims
        for token in re.findall(r"[a-z]+", text.lower()):
            h = int(hashlib.sha1(token.encode()).hexdigest(), 16)
            v[h % dims] += 1.0 if (h >> 8) & 1 else -1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        out.append([x / n for x in v])
    return out, sum(len(t.split()) for t in texts)


def _provider(texts, timeout_s):
    p = config.EMBEDDING_PROVIDER
    if p == "fake":
        return _fake_vectors(texts)
    if not config.EMBEDDING_API_KEY:
        raise EmbeddingUnavailable("no EMBEDDING_API_KEY")
    headers = {"Authorization": f"Bearer {config.EMBEDDING_API_KEY}"}
    if p == "voyage":
        url = config.EMBEDDING_BASE_URL or "https://api.voyageai.com/v1/embeddings"
        body = {"input": texts, "model": config.EMBEDDING_MODEL, "input_type": "document"}
    elif p == "openai":
        url = config.EMBEDDING_BASE_URL or "https://api.openai.com/v1/embeddings"
        body = {"input": texts, "model": config.EMBEDDING_MODEL}
    else:
        raise EmbeddingUnavailable(f"unknown provider {p}")
    r = httpx.post(url, headers=headers, json=body, timeout=timeout_s)
    r.raise_for_status()
    data = r.json()
    rows = sorted(data["data"], key=lambda d: d.get("index", 0))
    usage = data.get("usage", {})
    return [row["embedding"] for row in rows], usage.get("total_tokens") or usage.get("prompt_tokens")


def embed(texts, *, component=None, step="embed", timeout_ms=None):
    """Embed texts in one provider call. Raises EmbeddingUnavailable on failure."""
    component = component or config.SERVICE
    timeout_s = (timeout_ms or config.EMBED_TIMEOUT_MS) / 1000
    with telemetry.tracer().start_as_current_span(
            f"embeddings {config.EMBEDDING_MODEL}", kind=SpanKind.CLIENT) as span:
        span.set_attribute("gen_ai.operation.name", "embeddings")
        span.set_attribute("gen_ai.provider.name", config.EMBEDDING_PROVIDER)
        span.set_attribute("gen_ai.request.model", config.EMBEDDING_MODEL)
        started = time.perf_counter()
        try:
            vectors, tokens = _provider(texts, timeout_s)
        except Exception as exc:
            reason = ("rate_limited" if isinstance(exc, httpx.HTTPStatusError)
                      and exc.response.status_code == 429 else type(exc).__name__)
            res = Result(None, "fallback", reason, None, None, (time.perf_counter() - started) * 1000)
            span.set_attribute("app.answer_source", "fallback")
            span.set_attribute("error.type", reason)
            _record(component, "embeddings", config.EMBEDDING_MODEL, res, step)
            raise EmbeddingUnavailable(reason)
        res = Result(vectors, "model", None, tokens, 0, (time.perf_counter() - started) * 1000)
        if tokens is not None:
            span.set_attribute("gen_ai.usage.input_tokens", tokens)
        span.set_attribute("app.answer_source", "model")
        _record(component, "embeddings", config.EMBEDDING_MODEL, res, step)
        return vectors


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)
