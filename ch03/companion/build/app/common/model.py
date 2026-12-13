"""Model calls: ask_model for drafts and corrections, embed for catalog search.

ask_model sends a prompt, asks for an answer that fits a fixed JSON schema and
returns the fallback value if the model times out, the key is missing or the
answer does not parse or does not fit the schema (section 3.4.2).

Providers are interchangeable. Claude is the default (MODEL_PROVIDER=anthropic),
openai works the same way, and fake answers with the deterministic function the
caller passes, with no network and no key, so CI needs no secrets.

Every call, failed or not, writes its tokens and latency to model_usage, which
is what scripts/measure_run.sh reports. The gateway never imports this module.
"""
import hashlib
import json
import math
import re
import time

import httpx
import jsonschema

from . import config, db


class EmbeddingUnavailable(Exception):
    """Raised when the embedding call failed or ran past its timeout."""


def _record(job, kind, provider, model, input_tokens, output_tokens, latency_ms, ok, detail=None):
    try:
        db.execute(
            "INSERT INTO model_usage (job, kind, provider, model, input_tokens, output_tokens,"
            " latency_ms, ok, detail) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (job, kind, provider, model, input_tokens, output_tokens,
             round(latency_ms, 1), ok, detail))
    except Exception:  # usage logging never breaks the caller
        pass


# ---------------------------------------------------------------- ask_model

def ask_model(prompt, *, schema, timeout, fallback, job, fake=None, system=None,
              max_tokens=4096):
    """One call to the language model. Returns a dict that fits `schema`, or `fallback`.

    `fake` is the deterministic answer function used when MODEL_PROVIDER=fake.
    """
    provider = config.MODEL_PROVIDER
    started = time.perf_counter()
    instructions = (system or "") + (
        "\nAnswer with one JSON object only, no prose, that validates against this JSON"
        " schema:\n" + json.dumps(schema))
    try:
        if provider == "fake":
            if fake is None:
                raise ValueError("no fake answer for this job")
            answer = fake(prompt)
            tokens_in, tokens_out = len(prompt) // 4, len(json.dumps(answer)) // 4
            model = "fake"
        else:
            if not config.MODEL_API_KEY:
                raise PermissionError("no MODEL_API_KEY")
            text, tokens_in, tokens_out, model = _call_provider(
                provider, instructions.strip(), prompt, timeout, max_tokens)
            answer = _parse_json(text)
        jsonschema.validate(answer, schema)
    except Exception as exc:
        _record(job, "ask_model", provider, config.MODEL_NAME, None, None,
                (time.perf_counter() - started) * 1000, False, _reason(exc))
        return fallback
    _record(job, "ask_model", provider, model, tokens_in, tokens_out,
            (time.perf_counter() - started) * 1000, True)
    return answer


def _reason(exc):
    if isinstance(exc, httpx.HTTPStatusError):
        return f"http_{exc.response.status_code}"
    if isinstance(exc, httpx.TimeoutException):
        return "timeout"
    if isinstance(exc, jsonschema.ValidationError):
        return "schema_mismatch"
    return type(exc).__name__


def _call_provider(provider, system, prompt, timeout, max_tokens):
    if provider == "anthropic":
        r = httpx.post(
            (config.MODEL_BASE_URL or "https://api.anthropic.com") + "/v1/messages",
            headers={"x-api-key": config.MODEL_API_KEY, "anthropic-version": "2023-06-01",
                     "content-type": "application/json"},
            json={"model": config.MODEL_NAME, "max_tokens": max_tokens, "system": system,
                  "messages": [{"role": "user", "content": prompt}]},
            timeout=timeout)
        r.raise_for_status()
        data = r.json()
        usage = data.get("usage", {})
        text = "".join(b.get("text", "") for b in data.get("content", []))
        return text, usage.get("input_tokens"), usage.get("output_tokens"), data.get(
            "model", config.MODEL_NAME)
    if provider == "openai":
        r = httpx.post(
            (config.MODEL_BASE_URL or "https://api.openai.com") + "/v1/chat/completions",
            headers={"Authorization": f"Bearer {config.MODEL_API_KEY}"},
            json={"model": config.MODEL_NAME, "max_completion_tokens": max_tokens,
                  "response_format": {"type": "json_object"},
                  "messages": [{"role": "system", "content": system},
                               {"role": "user", "content": prompt}]},
            timeout=timeout)
        r.raise_for_status()
        data = r.json()
        usage = data.get("usage", {})
        text = data["choices"][0]["message"]["content"] or ""
        return text, usage.get("prompt_tokens"), usage.get("completion_tokens"), data.get(
            "model", config.MODEL_NAME)
    raise ValueError(f"unknown MODEL_PROVIDER {provider}")


def _parse_json(text):
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        raise ValueError("no JSON object in the answer")
    return json.loads(match.group(0))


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


def _embed_call(texts, input_type, timeout_s):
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
        raise EmbeddingUnavailable(f"unknown EMBEDDING_PROVIDER {provider}")
    r = httpx.post(url, headers=headers, json=body, timeout=timeout_s)
    r.raise_for_status()
    data = r.json()
    rows = sorted(data["data"], key=lambda d: d.get("index", 0))
    usage = data.get("usage", {})
    return [row["embedding"] for row in rows], usage.get("total_tokens") or usage.get(
        "prompt_tokens")


def embed(texts, *, job, input_type="query", timeout_s=30.0):
    """Embed texts in one provider call. Raises EmbeddingUnavailable on any failure."""
    started = time.perf_counter()
    try:
        vectors, tokens = _embed_call(texts, input_type, timeout_s)
    except Exception as exc:
        _record(job, "embed", config.EMBEDDING_PROVIDER, config.EMBEDDING_MODEL, None, None,
                (time.perf_counter() - started) * 1000, False, _reason(exc))
        raise EmbeddingUnavailable(str(exc)) from exc
    _record(job, "embed", config.EMBEDDING_PROVIDER, config.EMBEDDING_MODEL, tokens, 0,
            (time.perf_counter() - started) * 1000, True)
    return vectors


def embedding_model_id():
    """The value stored beside each product vector. Search only compares vectors
    from the same model, so switching models means running index-catalog again."""
    return config.EMBEDDING_MODEL


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)
