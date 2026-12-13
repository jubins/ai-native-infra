# AI-Native Infrastructure

Companion code for *AI-Native Infrastructure* by Jubin Soni, published by Manning Publications Co.

[![ch01_build](https://github.com/jubins/ai-native-infra/actions/workflows/ch01.yml/badge.svg)](https://github.com/jubins/ai-native-infra/actions/workflows/ch01.yml)
[![ch02_build](https://github.com/jubins/ai-native-infra/actions/workflows/ch02.yml/badge.svg)](https://github.com/jubins/ai-native-infra/actions/workflows/ch02.yml)
[![ch03_build](https://github.com/jubins/ai-native-infra/actions/workflows/ch03.yml/badge.svg)](https://github.com/jubins/ai-native-infra/actions/workflows/ch03.yml)
[![ch04_build](https://github.com/jubins/ai-native-infra/actions/workflows/ch04.yml/badge.svg)](https://github.com/jubins/ai-native-infra/actions/workflows/ch04.yml)
[![ch05_build](https://github.com/jubins/ai-native-infra/actions/workflows/ch05.yml/badge.svg)](https://github.com/jubins/ai-native-infra/actions/workflows/ch05.yml)
[![ch06_build](https://github.com/jubins/ai-native-infra/actions/workflows/ch06.yml/badge.svg)](https://github.com/jubins/ai-native-infra/actions/workflows/ch06.yml)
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
  - [Chapter 4 — Semantic Service Discovery and Routing with MCP and A2A](#chapter-4--semantic-service-discovery-and-routing-with-mcp-and-a2a)
  - [Chapter 5 — Event-Driven Architecture](#chapter-5--event-driven-architecture)
  - [Chapter 6 — Observability and AIOps](#chapter-6--observability-and-aiops)
  - [Appendix A — Shared Setup](#appendix-a--shared-setup)
- [License](#license)

---

## Overview

A practical guide to infrastructure where AI is a core architectural primitive — not bolted on, but built in from the start, explicitly constrained to where it is essential and excluded where deterministic logic remains the right answer. The playbook for what comes after bolting AI onto systems designed without it.

Each chapter folder contains:

- **`companion/listings/`** — one file per numbered listing in the book (reading copies of pseudocode listings, or standalone runnable files)
- **`companion/build/`** — a runnable platform for the chapter, run with Docker Compose
- **`README.md`** — setup instructions, listing index, and notes specific to that chapter

All chapters are covered by CI smoke tests that run on every pull request.

---

## Prerequisites

- Python 3.10+
- Docker and Docker Compose (chapters 1 to 6)
- A model API key: chapters 1 to 6 read `MODEL_API_KEY` (Claude by default, OpenAI supported), and chapters 2 to 6 also read `EMBEDDING_API_KEY` (Voyage AI by default); appendix A reads a [Gemini API key](https://aistudio.google.com). Chapters 1 to 6 run their smoke tests without keys.
- `curl` (chapter 3 commands; pre-installed on macOS)

---

## Chapter Guide

### Chapter 1 — The AI-Native Paradigm Shift

> Moves a routing decision off the request path: a model in the control plane proposes a routing table, deterministic code checks it against the decision guardrail specification (Table 1.2) and publishes a version, and the gateway routes every request by table lookup. Also runnable: the model-in-the-request-path anti-pattern, the autoscaler with a static floor and the self-reinforcing ranker.

```bash
cd ch01/companion/build
cp .env.example .env        # set MODEL_API_KEY (Claude by default)
docker compose up -d --build
./scripts/send_requests.sh
./scripts/refresh_routing_table.sh
./scripts/send_requests.sh
```

See [ch01/README.md](ch01/README.md) for the full listing index and the keyless smoke tests.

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

> Gives the catalog service a semantic contract: a contract job in the control plane drafts the agent-facing overlay with one model call, code classifies the change and checks the draft, a person approves it in a local review UI, and the gateway enforces the published bundle on every request with the shared error format and no model call. Also runnable: the agent client that reads the contract and corrects itself from a structured error.

```bash
cd ch03/companion/build
cp .env.example .env        # set MODEL_API_KEY and EMBEDDING_API_KEY
docker compose up -d --build
./scripts/run_contract_job.sh catalog
./scripts/approve_review.sh latest      # or approve at http://localhost:8090
curl -si "localhost:8080/catalog/search?q=a"
```

See [ch03/README.md](ch03/README.md) for the full listing index and the keyless smoke tests.

---

### Chapter 4 — Semantic Service Discovery and Routing with MCP and A2A

> Adds a semantic route to the gateway: `/agent/query` matches a text request against a capability registry (threshold, margin, a 40 ms embedding budget and a deterministic exit at every step), caches routing decisions only, and calls services through read-only MCP servers for catalog, orders and checkout. A refresher job in the control plane proposes the route table; deterministic checks validate it before a version is published.

```bash
cd ch04/companion/build
./scripts/setup.sh          # creates .env, prints the DEV_TOKEN export line
                            # then set MODEL_API_KEY and EMBEDDING_API_KEY in .env
docker compose up -d --build
./scripts/refresh_route_table.sh
curl -si -X POST localhost:8080/agent/query \
  -H "Authorization: Bearer $DEV_TOKEN" \
  -d '{"text": "Why was I charged twice for order 1234?"}'
```

See [ch04/README.md](ch04/README.md) for the full listing index and the keyless smoke tests.

---

### Chapter 5 — Event-Driven Architecture

> Adds a semantic event router beside `orders.confirmed`: delivery notes matched against reviewed event types and published as derived events, an agent that consumes them, a priority that rules set and a match can only raise, and a fallback to plain topic delivery.

```bash
cd ch05/companion/build
cp .env.example .env        # set MODEL_API_KEY and EMBEDDING_API_KEY
docker compose up -d --build
./scripts/refresh_route_table.sh
./scripts/send_order_confirmed.sh 5521 --shipping-tier standard \
    --note "Wrong flat number on my account, it is 12B."
```

See [ch05/README.md](ch05/README.md) for the full listing index and the keyless smoke tests.

### Chapter 6 — Observability and AIOps

> Keeps Prometheus, Alertmanager and Jaeger in their traditional jobs and adds an investigation agent: error lines grouped by trace and then by meaning, a bounded loop over read-only tools, an incident candidate whose severity floor and owners come from rules and the registry, and a replay request that the Orders replay job decides on. Also `/ops/query` for plain-language questions with checked queries, and a GenAI span and usage row for every model call.

```bash
cd ch06/companion/build
cp .env.example .env        # set MODEL_API_KEY and EMBEDDING_API_KEY
docker compose up -d --build
./scripts/exhaust_orders_pool.sh
./scripts/send_order_confirmed.sh 5521 --shipping-tier standard
./scripts/show_incident_candidates.sh
```

See [ch06/README.md](ch06/README.md) for the full listing index and the keyless smoke tests.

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
