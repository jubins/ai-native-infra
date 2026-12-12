# AI-Native Infrastructure

Companion code for *AI-Native Infrastructure* by Jubin Soni, published by Manning Publications Co.

[![ch01_build](https://github.com/jubins/ai-native-infra/actions/workflows/ch01.yml/badge.svg)](https://github.com/jubins/ai-native-infra/actions/workflows/ch01.yml)
[![ch02_build](https://github.com/jubins/ai-native-infra/actions/workflows/ch02.yml/badge.svg)](https://github.com/jubins/ai-native-infra/actions/workflows/ch02.yml)
[![ch03_build](https://github.com/jubins/ai-native-infra/actions/workflows/ch03.yml/badge.svg)](https://github.com/jubins/ai-native-infra/actions/workflows/ch03.yml)
[![ch05_build](https://github.com/jubins/ai-native-infra/actions/workflows/ch05.yml/badge.svg)](https://github.com/jubins/ai-native-infra/actions/workflows/ch05.yml)
[![appendix_a_build](https://github.com/jubins/ai-native-infra/actions/workflows/appendix_a.yml/badge.svg)](https://github.com/jubins/ai-native-infra/actions/workflows/appendix_a.yml)
[![License](https://img.shields.io/badge/license-Manning%20Publications-blue)](LICENSE)

---

## Table of Contents

- [Overview](#overview)
- [Prerequisites](#prerequisites)
- [Chapter Guide](#chapter-guide)
  - [Chapter 1 — The AI-Native Paradigm Shift](#chapter-1--the-ai-native-paradigm-shift)
  - [Chapter 2 — AI Primitives and Your First AI-Native Component](#chapter-2--ai-primitives-and-your-first-ai-native-component)
  - [Chapter 3 — API Design and Contract Evolution](#chapter-3--api-design-and-contract-evolution)
  - [Chapter 5 — Event-Driven Architecture](#chapter-5--event-driven-architecture)
  - [Appendix A — Shared Setup](#appendix-a--shared-setup)
- [License](#license)

---

## Overview

A practical guide to infrastructure where AI is a core architectural primitive — not bolted on, but built in from the start, explicitly constrained to where it is essential and excluded where deterministic logic remains the right answer. The playbook for what comes after bolting AI onto systems designed without it.

Each chapter folder contains:

- **`companion/listings/`** — one file per numbered listing in the book: runnable files in older chapters, reading copies of the pseudocode in chapters 2 and 5
- **`companion/build/`** — a runnable platform that evolves across chapters (chapters 2, 3 and 5 use Docker Compose; chapter 1 is standalone Python)
- **`README.md`** — setup instructions, listing index, and notes specific to that chapter

All chapters are covered by CI smoke tests that run on every pull request.

---

## Prerequisites

- Python 3.10+
- Docker and Docker Compose (chapters 2, 3 and 5)
- Chapters 2 and 5: a model API key (Claude by default) and an embedding API key (Voyage AI by default; OpenAI also supported). Each chapter's smoke tests run without keys.
- Chapters 1, 3 and Appendix A: a [Gemini API key](https://aistudio.google.com) (these chapters have not moved to the provider-agnostic setup yet)
- `curl`, `jq`, `uuidgen` (chapter 3 smoke tests; pre-installed on macOS)

---

## Chapter Guide

### Chapter 1 — The AI-Native Paradigm Shift

> Introduces the bounded-intelligence envelope: structured LLM calls, deterministic fallbacks, audit logging, and scope limits.

```bash
cd ch01/companion
pip install -r requirements.txt
export GEMINI_API_KEY="your-key-here"
python listings/listing_1_1_structured_llm_call.py
```

See [ch01/README.md](ch01/README.md) for the full listing index.

---

### Chapter 2 — AI Primitives and Your First AI-Native Component

> Builds the platform skeleton (gateway, catalog, checkout, orders, Postgres, Redis, Kafka) and a triage worker in the control plane: an agent with two read-only tools, one skill, one subagent and three hooks, inside a safety envelope that falls back to the existing rules and audits every decision.

```bash
cd ch02/companion/build
cp .env.example .env        # set MODEL_API_KEY and EMBEDDING_API_KEY
docker compose up -d --build
./scripts/exhaust_orders_pool.sh
docker compose exec kafka kafka-console-consumer.sh \
    --bootstrap-server kafka:9092 --topic triage.decisions --from-beginning
```

See [ch02/README.md](ch02/README.md) for the full listing index and the keyless smoke tests.

---

### Chapter 3 — API Design and Contract Evolution

> Upgrades the catalog service and adds an orders service with structured errors, confidence-carrying responses, AI-generated descriptions, and idempotent writes.

```bash
cd ch03/companion/build
cp .env.example .env        # add GEMINI_API_KEY=your-key-here (optional)
make up
make smoke
```

See [ch03/README.md](ch03/README.md) for the full listing index and smoke test details.

---

### Chapter 5 — Event-Driven Architecture

> Adds a semantic event router beside `orders.confirmed`: delivery notes matched against the route table, a priority that rules set and a match can only raise, enrichment on notifications, and a fallback to plain topic delivery.

```bash
cd ch05/companion/build
cp .env.example .env        # set MODEL_API_KEY and EMBEDDING_API_KEY
docker compose up -d --build
./scripts/refresh_route_table.sh
./scripts/send_order_confirmed.sh 5521 --shipping-tier standard \
    --note "Wrong flat number on my account, it is 12B."
```

See [ch05/README.md](ch05/README.md) for the full listing index and the keyless smoke tests.

---

### Appendix A — Running the Code Listings

> The complete intelligent health checker build (Listings A.1–A.8) moved from chapter 1, plus the `ch02_setup.py` scaffolding written for the earlier chapter 2 listings.

```bash
pip install -r appendix_a/requirements.txt
export GEMINI_API_KEY="your-key-here"   # optional — fallback runs without it

# Run the full health checker (Listings A.3–A.8)
cd appendix_a
python health_checker_main.py
```

See [appendix_a/README.md](appendix_a/README.md) for the full listing index.

---

## License

Copyright (c) Manning Publications Co. All rights reserved.

This repository contains companion code for *AI-Native Infrastructure* by Jubin Soni.
See [LICENSE](LICENSE) for the full terms.
