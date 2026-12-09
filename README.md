# Signal Desk — Signal in the noise.

> Education, not investment advice. Not SEBI-registered advice. Paper trades only. Free market data may be delayed.

An autonomous multi-agent AI research desk for first-time Indian investors: sourced, probability-calibrated, and hard to fool.
Built for PromptWaves (jsmyn.labs) Part 02 — *Signal in the Noise*.

**Live demo:** TODO · **Backend health:** TODO/health

## What it does
Research a company · watch Bull/Bear/Neutral agents debate · see a calibrated 4-week forecast · verify every claim against its source ·
check whether a rumour is real · practise with a Rs 1,00,000 virtual portfolio · stress-test risk · get plain-language (Hindi + 1) explanations ·
run the Market Shock Lab.

## Architecture
See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Agents: [docs/AGENTS.md](docs/AGENTS.md). DB: [docs/DATABASE.md](docs/DATABASE.md). API: [docs/API.md](docs/API.md).
TODO: embed system diagram.

## Setup
TODO (fill in Phase 2): prerequisites (Node 20+, Python 3.11+), `cp .env.example .env`, Supabase project + `supabase/schema.sql`,
backend `uvicorn`, frontend `npm run dev`, tests `pytest`.

## Environment variables
Names only — see [.env.example](.env.example). Values are never committed.

## Data sources
yfinance (primary), nsetools (fallback), Tavily (news/verification), Context.dev (page extraction), OpenAI (LLM). TODO: final list incl. FinancialData.net / Alpha AI verdict.

## Disclaimer
Educational prototype. Forecasts are model-estimated probabilities, not recommendations. No real money; all trades are simulated.

## Team
TODO: names / roles (M1 Frontend, M2 Backend & Data, M3 AI & Safety).
