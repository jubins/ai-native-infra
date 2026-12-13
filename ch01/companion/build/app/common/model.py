"""ask_model: the one function in this build that calls a model.

    ask_model(prompt, schema=None, timeout=..., fallback=None, min_confidence=None)

These are the arguments the chapter 1 listings use (see the NOTE in section
1.4). The four safeguards of section 1.5.4 live here:

  * a timeout, enforced as a hard deadline on the whole call
  * schema validation: `schema.parse(obj)` must accept the answer
  * a confidence threshold: an answer below min_confidence counts as no answer
  * a fallback, returned whenever any of the checks fails

With schema=None (Listing 1.1) the raw text comes back unchecked, which is
exactly the problem that listing points out.

Providers: anthropic (Claude, the default), openai, fake and none. `fake`
returns the caller's deterministic `fake(prompt)` answer, so CI needs no key;
the answer still goes through the same schema and confidence checks.
Every call, including failed ones, writes a usage row (tokens and latency).
"""
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout

import httpx

from . import config, usage

_pool = ThreadPoolExecutor(max_workers=32, thread_name_prefix="ask-model")


class ModelError(Exception):
    pass


def ask_model(prompt, *, schema=None, timeout, fallback=None, min_confidence=None,
              job, system=None, max_tokens=2048, fake=None):
    """Call the model once. Return a parsed `schema` instance, raw text
    (schema=None), or `fallback`. `timeout` is in seconds."""
    provider = config.MODEL_PROVIDER
    model_name = config.MODEL_NAME
    if provider == "none" or (provider == "fake" and fake is None) \
            or (provider not in ("fake", "none") and not config.MODEL_API_KEY):
        usage.record(job, provider, None, None, None, None, "no_provider")
        return fallback

    started = time.perf_counter()
    future = _pool.submit(_call, provider, model_name, prompt, system, max_tokens, timeout, fake)
    try:
        text, in_tok, out_tok = future.result(timeout=timeout)
    except FutureTimeout:
        usage.record(job, provider, model_name, None, None, _ms(started), "timeout")
        return fallback
    except Exception as exc:
        usage.record(job, provider, model_name, None, None, _ms(started), "error",
                     type(exc).__name__)
        return fallback
    latency = _ms(started)

    if schema is None:                       # Listing 1.1: whatever came back
        usage.record(job, provider, model_name, in_tok, out_tok, latency, "ok")
        return text.strip()

    try:
        answer = schema.parse(_extract_json(text))
    except (ValueError, TypeError, KeyError) as exc:
        usage.record(job, provider, model_name, in_tok, out_tok, latency, "malformed",
                     str(exc)[:200])
        return fallback

    if min_confidence is not None:
        confidence = getattr(answer, "confidence", None)
        if confidence is None or confidence < min_confidence:
            usage.record(job, provider, model_name, in_tok, out_tok, latency,
                         "low_confidence", f"confidence={confidence}")
            return fallback

    usage.record(job, provider, model_name, in_tok, out_tok, latency, "ok")
    return answer


def _ms(started):
    return (time.perf_counter() - started) * 1000


def _extract_json(text):
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        raise ValueError("no JSON object in the answer")
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON: {exc}") from exc


def _call(provider, model_name, prompt, system, max_tokens, timeout, fake):
    if provider == "fake":
        answer = fake(prompt)
        text = answer if isinstance(answer, str) else json.dumps(answer)
        return text, len(prompt.split()), len(text.split())
    if provider == "anthropic":
        return _anthropic(model_name, prompt, system, max_tokens, timeout)
    if provider == "openai":
        return _openai(model_name, prompt, system, max_tokens, timeout)
    raise ModelError(f"unknown MODEL_PROVIDER {provider!r}")


def _anthropic(model_name, prompt, system, max_tokens, timeout):
    body = {"model": model_name, "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}]}
    if system:
        body["system"] = system
    r = httpx.post(
        config.MODEL_BASE_URL or "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": config.MODEL_API_KEY, "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
        json=body, timeout=timeout + 1,
    )
    r.raise_for_status()
    data = r.json()
    text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
    u = data.get("usage", {})
    return text, u.get("input_tokens"), u.get("output_tokens")


def _openai(model_name, prompt, system, max_tokens, timeout):
    if not model_name:
        raise ModelError("set MODEL_NAME for the openai provider")
    messages = ([{"role": "system", "content": system}] if system else []) + \
        [{"role": "user", "content": prompt}]
    r = httpx.post(
        config.MODEL_BASE_URL or "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {config.MODEL_API_KEY}"},
        json={"model": model_name, "messages": messages, "max_completion_tokens": max_tokens},
        timeout=timeout + 1,
    )
    r.raise_for_status()
    data = r.json()
    text = data["choices"][0]["message"].get("content") or ""
    u = data.get("usage", {})
    return text, u.get("prompt_tokens"), u.get("completion_tokens")
