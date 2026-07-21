# Appendix A — Running the Code Listings

[![appendix_a_build](https://github.com/jubins/ai-native-infra/actions/workflows/appendix_a.yml/badge.svg)](https://github.com/jubins/ai-native-infra/actions/workflows/appendix_a.yml)

## Setup

Install once from the repo root before running any standalone listing:

```bash
pip install -r appendix_a/requirements.txt
export GEMINI_API_KEY="your-key-here"
```

---

## A.1 Build: intelligent health checker (Listings A.1–A.8)

The health checker reads application logs, analyzes them with an LLM, and
produces structured assessments. It is built incrementally — each listing adds
one layer on top of the previous one.

### Listing index

| Listing | File | What it does |
| ------- | ---- | ------------ |
| A.1 | `listing_a_1_setup.sh` | One-time environment setup (venv + dependencies) |
| A.2 | `listing_a_2_naive_health_checker.py` | Naive health checker — deliberately violates all governance principles |
| A.3 | `listing_a_3_data_model.py` | `Severity` enum and `HealthAssessment` dataclass |
| A.4 | `listing_a_4_analyzer.py` | `IntelligentHealthChecker` class and `analyze()` entry point |
| A.5 | `listing_a_5_ai_path.py` | AI analysis path with timeout enforcement |
| A.6 | `listing_a_6_fallback.py` | Regex-based deterministic fallback (Principle 1) |
| A.7 | `listing_a_7_audit_log.py` | Audit logging every AI decision (Principle 2) |
| A.8 | `listing_a_8_smoke_test.py` | Test harness: three real-world log scenarios |
| —   | `health_checker_main.py` | Assembles Listings A.3–A.8 and runs the test harness |

### Running the complete health checker

```bash
cd appendix_a
export GEMINI_API_KEY="your-key-here"   # optional — fallback runs without it
python health_checker_main.py
```

`GEMINI_API_KEY` is optional. Without it, `analyze()` falls back to the
regex path and still produces output — the deterministic fallback principle
in action.

### Running listings individually

Each listing after A.3 imports from the previous ones, so run them from the
`appendix_a/` directory so Python can resolve the imports:

```bash
cd appendix_a
python listing_a_2_naive_health_checker.py   # standalone naive version
python health_checker_main.py                # full production-shaped version
```

---

## A.2 Chapter 2 shared scaffolding (`ch02_setup.py`)

`ch02_setup.py` is shared scaffolding used by the standalone listings in
chapter 2 (and referenced in later chapters). It provides:

- `call_with_envelope(prompt, schema, fallback, …)` — the bounded-intelligence
  envelope used by every AI-native listing.
- `embed(text)` — produces a 768-dim vector via `gemini-embedding-001`.
- `Confidence` — Pydantic mixin that every structured response inherits from.
- `SAMPLE_PRODUCTS` — a small in-memory product catalog used by the search
  and storage examples.

Then run listings from the repo root so Python can find `ch02_setup`:

```bash
python ch02/companion/listings/listing_2_1_string_match.py
```

### What needs a Gemini API key

Listings that call `embed()` or `call_with_envelope()` require `GEMINI_API_KEY`.
Those that demonstrate failure modes or use static data run without one:

- No key needed: `listing_2_1_string_match.py`, `listing_2_3_static_autoscaler.py`, `listing_2_5_ranker_antipattern.py`, `listing_2_6_bounded_intelligence.py`
- Key required: `listing_2_2_semantic_search.py`, `listing_2_4_autonomous_autoscaler.py`, `listing_2_7_semantic_routing.py`, `listing_2_8_predictive_scaling.py`

If a Gemini call fails for any reason (no key, network, rate limit, malformed
response, low confidence), the envelope falls back to the deterministic path
and the script still produces output — the bounded-intelligence principle in action.
