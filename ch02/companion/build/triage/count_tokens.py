"""Table 2.2 and section 2.4.1: count tokens for the four strings.

Uses the o200k_base tokenizer (tiktoken), as the table states, and adds the
normalized log line the text says takes about half the tokens. With --claude
it also asks the Anthropic token-counting endpoint for Claude's counts, which
the text says differ. Run with scripts/count_tokens.sh.

The strings below are this repository's versions of the table's rows: their
character counts match the table (84, 173, 87, 32). Their token counts are
whatever this script prints; the table's numbers are not copied in.
"""
import json
import sys

from normalize import normalize

TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"
ORDERS_LINE = ("2026-11-05T10:15:01Z orders-pod-a12 ERROR timeout acquiring a connection "
               "from the pool route=/orders/{id} db=orders trace=" + TRACE_ID +
               " waiting=143 idle=0")
STRINGS = [
    ("English sentence describing the failure",
     "The orders service ran out of database connections, and its requests are timing out."),
    ("The orders log line, with the full trace ID", ORDERS_LINE),
    ("TriageDecision JSON without the summary",
     json.dumps({"severity": "SEV2", "service": "orders", "category": "db_pool_exhausted",
                 "confidence": 0.81}, separators=(",", ":"))),
    ("The trace ID alone", TRACE_ID),
    ("The orders log line, normalized (section 2.4.1)", normalize(ORDERS_LINE)),
]


def claude_count(text):
    import httpx

    import config
    r = httpx.post("https://api.anthropic.com/v1/messages/count_tokens",
                   headers={"x-api-key": config.MODEL_API_KEY,
                            "anthropic-version": "2023-06-01"},
                   json={"model": config.TRIAGE_MODEL,
                         "messages": [{"role": "user", "content": text}]}, timeout=30)
    r.raise_for_status()
    return r.json()["input_tokens"]


def main(argv):
    import tiktoken
    enc = tiktoken.get_encoding("o200k_base")
    with_claude = "--claude" in argv
    if with_claude:
        base = claude_count("x")      # a one-character message, to subtract message overhead
    print(f"{'Text':52} {'Chars':>6} {'Tokens':>7} {'Chars/token':>12}"
          + ("  Claude tokens" if with_claude else ""))
    for label, text in STRINGS:
        n = len(enc.encode(text))
        row = f"{label:52} {len(text):>6} {n:>7} {len(text) / n:>12.1f}"
        if with_claude:
            row += f"  {claude_count(text) - base + 1:>13}"
        print(row)
    print("\nTokenizer: o200k_base (tiktoken). Normalized line:", normalize(ORDERS_LINE))


if __name__ == "__main__":
    main(sys.argv[1:])
