# Chapter 1 — The AI-Native Paradigm Shift

[![ch01_build](https://github.com/jubins/ai-native-infra/actions/workflows/ch01.yml/badge.svg)](https://github.com/jubins/ai-native-infra/actions/workflows/ch01.yml)

Companion code for chapter 1 of *AI-Native Infrastructure*.

## Setup

```bash
cd ch01/companion
pip install -r requirements.txt
export GEMINI_API_KEY="your-key-here"   # optional — fallback runs without it
```

An API key can be obtained for free from
[Google AI Studio](https://aistudio.google.com). The free tier comfortably
covers every exercise in chapters 1 – 10.

## Structure

```
ch01/companion/
├── listings/     # standalone concept listings (1.1–1.2)
└── build/        # runnable health checker (Listings 1.3–1.9)
    └── health_checker/
```

## Standalone listings (sections 1.1–1.3)

Each file corresponds directly to a numbered listing in the chapter:

| Listing | File | What it does |
| ------- | ---- | ------------ |
| 1.1 | `listings/listing_1_1_structured_llm_call.py` | Structured LLM call with Gemini; unstructured log → JSON |
| 1.2 | `listings/listing_1_2_setup.sh` | One-time project setup (venv + dependencies) |

## Build listings — intelligent health checker (section 1.6)

The `build/` directory contains the health checker built incrementally across
Listings 1.3 – 1.9. Listing 1.3 is the deliberately flawed starting point;
each subsequent file adds one governance layer. `main.py` assembles them and
runs the test harness.

| Listing | File | What it does |
| ------- | ---- | ------------ |
| 1.3 | `build/health_checker/listing_1_3_naive_health_checker.py` | Naive health checker; deliberately violates all governance principles |
| 1.4 | `build/health_checker/listing_1_4_data_model.py` | `Severity` enum and `HealthAssessment` dataclass |
| 1.5 | `build/health_checker/listing_1_5_analyzer.py` | `IntelligentHealthChecker` class and `analyze()` entry point |
| 1.6 | `build/health_checker/listing_1_6_ai_path.py` | AI analysis path with timeout enforcement |
| 1.7 | `build/health_checker/listing_1_7_fallback.py` | Regex-based deterministic fallback (Principle 1) |
| 1.8 | `build/health_checker/listing_1_8_audit_log.py` | Audit logging every AI decision (Principle 2) |
| 1.9 | `build/health_checker/listing_1_9_smoke_test.py` | Test harness: three real-world log scenarios |
| —   | `build/health_checker/main.py` | Assembles Listings 1.4–1.9 and runs the test harness |

To run directly (Python):

```bash
cd ch01/companion/build/health_checker
python main.py
```

To run with Docker (optional — no local Python setup needed):

```bash
cd ch01/companion/build
bash bring_up_build.sh
```

> **What this builds:** an intelligent health checker that reads application
> logs, sends them to Gemini for structured analysis, and falls back to
> deterministic regex matching if the LLM is unavailable or too slow. It
> demonstrates all four governance principles: deterministic fallback,
> audit logging, explicit scope limits, and human override authority.

## Listings that need an API key

- **No key needed:** `listing_1_2_setup.sh` *(setup only)*; `listing_1_3_naive_health_checker.py` *(imports cleanly; fails at the LLM call as expected)*
- **Key optional:** all build listings — without a key, `analyze()` falls back to
  the regex path and still produces output. With a key, the AI path runs.

## Cost note

Running `main.py` once issues at most three Gemini Flash calls (≈ $0.000004
total at early-2026 prices). At one hundred thousand analyses per day — a
sizeable operation — the monthly cost is approximately $12.
