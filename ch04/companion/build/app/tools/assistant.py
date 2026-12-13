"""The support assistant (section 4.7.3, #E): asks /agent/query, then writes
the sentence the customer reads. The gateway returns data; the model writes
words here, where a slow response costs only the person who asked.

    python -m tools.assistant "Why was I charged twice for order 1234?"

Without a model key (or with MODEL_PROVIDER=fake) the answer comes from a
fixed template, so the script always prints something usable.
"""
import json
import sys

import httpx

from common import config, model

ANSWER = {"type": "object", "properties": {"answer": {"type": "string"}},
          "required": ["answer"]}

PROMPT = """You are a support assistant for an online shop. A customer asked:
{question}

The platform returned this data (JSON):
{data}

Write a short, accurate reply to the customer using only this data. If the
data shows a problem you cannot fix yourself, such as a duplicate charge, say
that a person on the team will review it. Do not promise a refund."""


def template(question, data):
    if data.get("kind") != "route":
        return data.get("question") or "Could you tell me a little more about what you need?"
    parts = []
    for target, result in (data.get("results") or {}).items():
        if result and result.get("isError"):
            parts.append(f"I could not read {target} just now.")
        elif target.endswith("list_charges"):
            items = result.get("items", [])
            parts.append(f"I can see {len(items)} charge(s) on this order.")
        elif target.endswith("get_order"):
            parts.append(f"Order {result.get('id')} is {result.get('status')}.")
    return " ".join(parts) + " A person on the team will review anything that looks wrong."


def main():
    question = " ".join(sys.argv[1:]) or "Why was I charged twice for order 1234?"
    r = httpx.post(f"{config.GATEWAY_URL}/agent/query", json={"text": question},
                   headers={"Authorization": f"Bearer {config.DEV_TOKEN}"}, timeout=10)
    data = r.json()
    print("X-Routed-To:", r.headers.get("x-routed-to"))
    print("gateway:", json.dumps(data, indent=2, default=str)[:1500])
    result = model.ask_model(PROMPT.format(question=question, data=json.dumps(data, default=str)),
                             schema=ANSWER, job="assistant", timeout=30, fallback=None)
    answer = (result or {}).get("answer") or template(question, data)
    print("\nassistant:", answer)


if __name__ == "__main__":
    main()
