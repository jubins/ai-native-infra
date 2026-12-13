"""Model and embedding providers behind one interface.

generate() is the model_client.generate of the chapter's listings. Claude is
the default (MODEL_PROVIDER=anthropic); openai works the same way, and fake is
a deterministic stand-in with no network and no key, so CI needs no secrets.

Every call, failed or not, records its tokens and latency through usage.record.
"""
import hashlib
import json
import math
import re
import time
from dataclasses import dataclass, field

import config
import usage
from rules import emitting_service, rule_based_triage


class ProviderError(Exception):
    """An error from the provider. retryable is True for 429, 5xx and resets."""

    def __init__(self, message, status=None, retryable=False):
        super().__init__(message)
        self.status = status
        self.retryable = retryable


class Timeout(ProviderError):
    def __init__(self, message="deadline passed"):
        super().__init__(message, status=None, retryable=True)


@dataclass
class ToolRequest:
    id: str
    name: str
    arguments: dict


@dataclass
class ModelResponse:
    text: str
    stop_reason: str                    # end_turn | tool_use | max_tokens
    tool_requests: list = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = ""


# Messages use a neutral form that each provider converts:
#   {"role": "user", "content": str}
#   {"role": "assistant", "text": str, "tool_requests": [ToolRequest]}
#   {"role": "tool_results", "results": [{"id", "name", "content"}]}


def _post(url, headers, body, timeout_s):
    import httpx
    if timeout_s <= 0:
        raise Timeout()
    try:
        r = httpx.post(url, headers=headers, json=body, timeout=timeout_s)
    except httpx.TimeoutException as exc:
        raise Timeout(f"timeout: {exc}") from exc
    except httpx.TransportError as exc:
        raise ProviderError(f"connection: {type(exc).__name__}", retryable=True) from exc
    if r.status_code >= 400:
        try:
            err = r.json().get("error", {})
            detail = err.get("type") or err.get("code") or ""
            detail = f"{detail}: {err.get('message', '')}".strip(": ")
        except Exception:
            detail = r.text[:200]
        retryable = r.status_code == 429 or r.status_code >= 500
        raise ProviderError(f"{r.status_code} {detail}"[:300], status=r.status_code,
                            retryable=retryable)
    return r.json()


class AnthropicProvider:
    name = "anthropic"

    def generate(self, *, system, messages, tools, max_tokens, timeout_s, model, effort, job):
        body = {"model": model, "max_tokens": max_tokens, "system": system,
                "messages": [self._msg(m) for m in messages]}
        if tools:
            body["tools"] = [{"name": t["name"], "description": t["description"],
                              "input_schema": t["input_schema"]} for t in tools]
        if effort:
            body["output_config"] = {"effort": effort}
        url = (config.MODEL_BASE_URL or "https://api.anthropic.com") + "/v1/messages"
        data = _post(url, {"x-api-key": config.MODEL_API_KEY,
                           "anthropic-version": "2023-06-01",
                           "content-type": "application/json"}, body, timeout_s)
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        requests = [ToolRequest(b["id"], b["name"], b.get("input") or {})
                    for b in data.get("content", []) if b.get("type") == "tool_use"]
        stop = data.get("stop_reason")
        stop = {"tool_use": "tool_use", "max_tokens": "max_tokens"}.get(stop, "end_turn")
        u = data.get("usage", {})
        return ModelResponse(text, stop, requests, u.get("input_tokens", 0),
                             u.get("output_tokens", 0), data.get("model", model))

    @staticmethod
    def _msg(m):
        if m["role"] == "user":
            return {"role": "user", "content": m["content"]}
        if m["role"] == "assistant":
            content = [{"type": "text", "text": m["text"]}] if m.get("text") else []
            content += [{"type": "tool_use", "id": r.id, "name": r.name, "input": r.arguments}
                        for r in m.get("tool_requests", [])]
            return {"role": "assistant", "content": content}
        return {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": r["id"], "content": r["content"]}
            for r in m["results"]]}


class OpenAIProvider:
    name = "openai"

    def generate(self, *, system, messages, tools, max_tokens, timeout_s, model, effort, job):
        msgs = [{"role": "system", "content": system}]
        for m in messages:
            if m["role"] == "user":
                msgs.append({"role": "user", "content": m["content"]})
            elif m["role"] == "assistant":
                msgs.append({"role": "assistant", "content": m.get("text") or None,
                             "tool_calls": [{"id": r.id, "type": "function", "function": {
                                 "name": r.name, "arguments": json.dumps(r.arguments)}}
                                 for r in m.get("tool_requests", [])] or None})
            else:
                msgs += [{"role": "tool", "tool_call_id": r["id"], "content": r["content"]}
                         for r in m["results"]]
        body = {"model": model, "messages": msgs, "max_completion_tokens": max_tokens}
        if tools:
            body["tools"] = [{"type": "function", "function": {
                "name": t["name"], "description": t["description"],
                "parameters": t["input_schema"]}} for t in tools]
        if effort:
            body["reasoning_effort"] = effort     # reasoning models only
        url = (config.MODEL_BASE_URL or "https://api.openai.com") + "/v1/chat/completions"
        data = _post(url, {"Authorization": f"Bearer {config.MODEL_API_KEY}"}, body, timeout_s)
        choice = data["choices"][0]
        msg = choice.get("message", {})
        requests = []
        for call in msg.get("tool_calls") or []:
            try:
                args = json.loads(call["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            requests.append(ToolRequest(call["id"], call["function"]["name"], args))
        stop = {"tool_calls": "tool_use", "length": "max_tokens"}.get(
            choice.get("finish_reason"), "end_turn")
        u = data.get("usage", {})
        return ModelResponse(msg.get("content") or "", stop, requests,
                             u.get("prompt_tokens", 0), u.get("completion_tokens", 0),
                             data.get("model", model))


class FakeProvider:
    """Deterministic stand-in for CI. Its answers say nothing about real triage.

    It plays the triage agent and the incident-search subagent from the tools
    it is offered: first it asks for every tool at once, then it answers from
    the results. `behavior` reproduces the failure rows of Table 2.1.
    """
    name = "fake"

    def __init__(self, behavior=None):
        self.behavior = behavior or config.FAKE_MODEL_BEHAVIOR

    def generate(self, *, system, messages, tools, max_tokens, timeout_s, model, effort, job):
        b = self.behavior
        if b == "slow":
            time.sleep(max(timeout_s, 0) + 0.01)
            raise Timeout("fake: no answer within the deadline")
        if b == "error_429":
            raise ProviderError("429 rate_limit_error: fake", status=429, retryable=True)
        if b == "error_401":
            raise ProviderError("401 authentication_error: fake", status=401)
        task = next(m["content"] for m in messages if m["role"] == "user")
        names = {t["name"] for t in tools}
        results = [r for m in messages if m["role"] == "tool_results" for r in m["results"]]
        if not results and names:
            return self._ask_for_tools(task, names, system, messages)
        if "search_incidents" in names or job == "incident-search":
            text = self._incident_answer(results)
        else:
            text = self._triage_answer(task, results)
        stop = "end_turn"
        if b == "malformed":
            text = "The orders service looks unhealthy, probably the pool."
        elif b == "truncated":
            text, stop = text[: len(text) // 2], "max_tokens"
        return self._response(text, stop, [], system, messages)

    def _ask_for_tools(self, task, names, system, messages):
        service = emitting_service(task)
        wanted = []
        if "load_skill" in names and rule_based_triage(task)["category"] == "db_pool_exhausted":
            wanted.append(("load_skill", {"name": "pool-exhaustion"}))
        if "pool_metrics" in names:
            wanted.append(("pool_metrics", {"service": service}))
        if "recent_deploys" in names:
            wanted.append(("recent_deploys", {"service": service, "hours": 2}))
        if "incident-search" in names:
            wanted.append(("incident-search", {"query": task.splitlines()[0][:300]}))
        if "search_incidents" in names:
            wanted.append(("search_incidents", {"query": task[:300]}))
        reqs = [ToolRequest(f"fake_{i}", n, a) for i, (n, a) in enumerate(wanted)]
        return self._response("", "tool_use", reqs, system, messages)

    @staticmethod
    def _json_results(results, name):
        out = []
        for r in results:
            if r["name"] == name:
                try:
                    out.append(json.loads(r["content"]))
                except (json.JSONDecodeError, TypeError):
                    out.append({"raw": r["content"]})
        return out

    def _incident_answer(self, results):
        ids = []
        for found in self._json_results(results, "search_incidents"):
            if isinstance(found, list):
                ids += [row["id"] for row in found if isinstance(row, dict) and "id" in row]
        return json.dumps({"incident_ids": ids[:3], "notes": "fake: nearest by vector"})

    def _triage_answer(self, task, results):
        rule = rule_based_triage(task)
        service = emitting_service(task)
        pool = next(iter(self._json_results(results, "pool_metrics")), {})
        exhausted = (isinstance(pool, dict) and pool.get("idle") == 0
                     and (pool.get("waiting") or 0) > 50)
        severity = "SEV2" if exhausted else "SEV3"   # never applies the checkout SEV1 rule
        found = next(iter(self._json_results(results, "incident-search")), {})
        similar = found.get("incident_ids", [])[:3] if isinstance(found, dict) else []
        if self.behavior == "wrong_service":
            service = "payments"
        summary = f"fake: {rule['category']} on {service}"
        if exhausted:
            summary += f" (waiting={pool.get('waiting')}, idle=0)"
        return json.dumps({
            "severity": severity, "service": service, "category": rule["category"],
            "summary": summary[:200],
            "confidence": 0.3 if self.behavior == "low_confidence" else 0.75,
            "similar_incidents": similar})

    @staticmethod
    def _response(text, stop, reqs, system, messages):
        # Rough token counts so the usage table has rows; labeled provider=fake.
        chars = len(system) + sum(len(json.dumps(m, default=str)) for m in messages)
        out = len(text) + sum(len(json.dumps(r.arguments)) for r in reqs)
        return ModelResponse(text, stop, reqs, math.ceil(chars / 4), math.ceil(out / 4) + 1,
                             "fake-model")


def get_provider(name=None):
    name = name or config.MODEL_PROVIDER
    if name == "anthropic":
        return AnthropicProvider()
    if name == "openai":
        return OpenAIProvider()
    if name == "fake":
        return FakeProvider()
    raise ValueError(f"unknown MODEL_PROVIDER {name!r}")


def generate(provider, *, system, messages, tools=(), max_tokens, timeout_s, job,
             model=None, effort=None):
    """One model call through `provider`, with its usage recorded."""
    model = model or config.TRIAGE_MODEL
    effort = config.TRIAGE_EFFORT if effort is None else effort
    started = time.perf_counter()
    try:
        if provider.name != "fake" and not config.MODEL_API_KEY:
            raise ProviderError("no MODEL_API_KEY", status=401)
        resp = provider.generate(system=system, messages=messages, tools=list(tools),
                                 max_tokens=max_tokens, timeout_s=timeout_s,
                                 model=model, effort=effort or None, job=job)
    except ProviderError as exc:
        usage.record(job=job, kind="generate", provider=provider.name, model=model,
                     input_tokens=None, output_tokens=None,
                     latency_ms=(time.perf_counter() - started) * 1000, ok=False,
                     detail=str(exc)[:200])
        raise
    usage.record(job=job, kind="generate", provider=provider.name, model=resp.model,
                 input_tokens=resp.input_tokens, output_tokens=resp.output_tokens,
                 latency_ms=(time.perf_counter() - started) * 1000, ok=True,
                 detail=resp.stop_reason)
    return resp


# ------------------------------------------------------------------ embeddings

def _fake_vectors(texts, dims):
    """Deterministic bag-of-words vectors. No network, no key."""
    out = []
    for text in texts:
        v = [0.0] * dims
        for token in re.findall(r"[a-z]+", text.lower()):
            h = int(hashlib.sha1(token.encode()).hexdigest(), 16)
            v[h % dims] += 1.0 if (h >> 12) & 1 else -1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        out.append([x / n for x in v])
    return out, sum(len(t.split()) for t in texts)


def embedding_model_name():
    return "fake-bow-1024" if config.EMBEDDING_PROVIDER == "fake" else config.EMBEDDING_MODEL


def embed(texts, *, job, input_type="query", timeout_s=None):
    """Embed texts in one provider call. Returns 1,024-dimension vectors."""
    provider = config.EMBEDDING_PROVIDER
    dims = config.EMBEDDING_DIM
    timeout_s = timeout_s or config.EMBED_TIMEOUT_S
    started = time.perf_counter()
    try:
        if provider == "fake":
            vectors, tokens = _fake_vectors(texts, dims)
        else:
            if not config.EMBEDDING_API_KEY:
                raise ProviderError("no EMBEDDING_API_KEY", status=401)
            headers = {"Authorization": f"Bearer {config.EMBEDDING_API_KEY}"}
            if provider == "voyage":
                url = config.EMBEDDING_BASE_URL or "https://api.voyageai.com/v1/embeddings"
                body = {"input": texts, "model": config.EMBEDDING_MODEL,
                        "input_type": input_type, "output_dimension": dims}
            elif provider == "openai":
                url = config.EMBEDDING_BASE_URL or "https://api.openai.com/v1/embeddings"
                body = {"input": texts, "model": config.EMBEDDING_MODEL, "dimensions": dims}
            else:
                raise ProviderError(f"unknown EMBEDDING_PROVIDER {provider!r}")
            data = _post(url, headers, body, timeout_s)
            rows = sorted(data["data"], key=lambda d: d.get("index", 0))
            vectors = [row["embedding"] for row in rows]
            u = data.get("usage", {})
            tokens = u.get("total_tokens") or u.get("prompt_tokens")
            if any(len(v) != dims for v in vectors):
                raise ProviderError(f"expected {dims} dimensions, got {len(vectors[0])}")
    except ProviderError as exc:
        usage.record(job=job, kind="embed", provider=provider, model=embedding_model_name(),
                     input_tokens=None, output_tokens=None,
                     latency_ms=(time.perf_counter() - started) * 1000, ok=False,
                     detail=str(exc)[:200])
        raise
    usage.record(job=job, kind="embed", provider=provider, model=embedding_model_name(),
                 input_tokens=tokens, output_tokens=0,
                 latency_ms=(time.perf_counter() - started) * 1000, ok=True)
    return vectors
