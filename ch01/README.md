# Chapter 1 — The AI-Native Paradigm Shift

[![ch01_build](https://github.com/jubins/ai-native-infra/actions/workflows/ch01.yml/badge.svg)](https://github.com/jubins/ai-native-infra/actions/workflows/ch01.yml)

Companion code for chapter 1 of *AI-Native Infrastructure*.

## Setup

```bash
cd ch01/companion
pip install -r requirements.txt
export GEMINI_API_KEY="your-key-here"
```

An API key can be obtained for free from
[Google AI Studio](https://aistudio.google.com). The free tier comfortably
covers every exercise in chapters 1–10.

## Listing

| Listing | File | What it does |
| ------- | ---- | ------------ |
| 1.1 | `listings/listing_1_1_structured_llm_call.py` | Structured LLM call with Gemini — unstructured log line → structured JSON |

```bash
python listings/listing_1_1_structured_llm_call.py
```

## The full health checker build

The complete intelligent health checker (Listings A.1–A.8) — the
production-shaped version with deterministic fallback, audit logging,
and scope limits — is in [appendix_a/](../appendix_a/README.md).
