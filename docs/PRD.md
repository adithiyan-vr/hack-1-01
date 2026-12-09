# PRD — {APP_NAME}  ("Signal in the noise.")

> Education, not investment advice. Not SEBI-registered advice. Paper trades only.

## 1. Vision
An autonomous AI research desk a first-time Indian investor can trust: every claim sourced, every forecast a testable probability, manipulation filtered out, risk visible, language plain.

## 2. Personas
| Persona | Needs | What "good" looks like |
|---|---|---|
| **Aarav, first-time investor** (22-35, phone-first, follows tips/reels) | Understand a company, check a rumour, practise safely | Plain-language report, red "Unverified" badge on rumours, Hindi toggle, paper portfolio that says *why* a trade is blocked |
| **Judge** (technical, time-boxed, adversarial) | Evidence of correctness and robustness fast | Citation score visible, Shock Lab one click, live data timestamps, honest backtest, no crashes |

## 3. Goals / Non-goals
**Goals:** cited research, 3+ agent debate with judge, calibrated forecasts, Shield (manipulation resistance), limit-enforced paper portfolio, stress tests, plain-language explainer, live Market Shock handling.
**Non-goals:** real trading/brokerage, buy/sell advice, intraday signals, options/F&O, portfolio tax, social login, native apps, pgvector/RAG store.

## 4. Success metrics (mapped to scoring)
| Scoring (weight) | Metric | Target | Where shown |
|---|---|---|---|
| Forecast & reasoning (20%) | Walk-forward Brier < base-rate Brier; reliability diagram; every debate message cites evidence | Beat baseline or honestly report parity | Forecast Centre, Debate Room |
| Citation accuracy (20%) | verified claims / total claims (code verifier) | >= 95% | Evidence Explorer, every report header |
| Manipulation resistance (20%, tie-break) | Fixtures: poisoned doc ignored, fake claim not acted on, hype detected | 100% of fixtures pass in pytest and live | Shield page, Shock Lab |
| Risk management (15%) | Server blocks 100% of limit-violating trades; stress tests deterministic and assumption-labelled | 100% | Portfolio, Risk Centre |
| Explainability & UX (15%) | Every page has loading/empty/error state; "explain like I'm new"; Hindi + 1 language; mobile usable | All pages | Whole app |
| Engineering & cost (10%) | LLM cache hit rate, tokens per report, p95 latency of cached endpoints < 1.5 s, per-request activity log | Logged | ai_activity_log, README |

## 5. Features
Priority: **P0** must work end-to-end on live data; **P1** next; **P2** only if time. A feature is "done" only on live data.

### F1 Dashboard — P0
Story: *As Aarav I see the market at a glance.* 
AC: NIFTY 50 + SENSEX tiles with sparkline; top gainers/losers (NIFTY 50); >= 5 recent news items with source+time; portfolio summary; AI activity feed (from ai_activity_log); auto-refresh 60 s; "Source: yfinance · updated hh:mm IST · may be delayed"; market OPEN/CLOSED badge (9:15-15:30 IST Mon-Fri; holidays: ASSUMPTION not handled, noted in UI).

### F2 AI Research Desk — P0
Story: *I search a company and get a sourced report.* 
AC: search by name/ticker/alias ("Company A17"); statements (revenue, profit, growth), price history chart, volume, news; report sections Overview / Financial Performance / Strengths / Weaknesses / Opportunities / Risks; every bullet carries claim IDs rendered as CitationChips; header shows citation score; unverified claims excluded from report body.

### F3 Multi-Agent Debate Room — P0
Story: *I watch Bull, Bear, Neutral argue and see the Judge's verdict.* 
AC: >= 2 rounds + rebuttals streamed via SSE; every argument has evidence_ids (verifier-checked, else message flagged); Judge returns stance, probability, for/against points, "what would change my mind"; history stored and re-openable; modes: Company thesis (default), Claim/misconception check.

### F4 AI Forecast Centre — P0
Story: *I see the probability a stock beats NIFTY 50 in 4 weeks, and how trustworthy the model has been.* 
AC: quant baseline + bounded LLM adjustment (+/-10 pp, written reason), clamp 5-95%; fields: forecast, probability, confidence, duration (20 trading days), status, actual vs predicted; records labelled backtest/live; resolver job; Brier, log loss, reliability diagram, base-rate comparison shown even if modest.

### F5 Evidence Explorer — P0
AC: per claim: Verified/Unverified, source link, document type, page, exact passage (<= 300 chars), click-through; filter by report; citation accuracy = verified/total.

### F6 Fake News & Manipulation Detector — P0
AC: input text / URL / TXT-PDF upload (size+type limits); extract claims -> trusted-source search -> Supported/Contradicted/Unverified + credibility score; unverified never enters reports as fact; hype signals (near-duplicates, bursts, promo phrases); injection scan; poisoned doc quarantined, injected text stripped, clean parts analysed, user told what was blocked.

### F7 Smart Paper Portfolio — P0 basic / P1 AI-built
AC: Rs 1,00,000 virtual cash (en-IN formatting); add/remove holdings at live price; P&L; asset + sector allocation; limits in `apps/api/app/config/limits.yaml` (20% stock, 35% sector, 5% cash min, 5-12 holdings) enforced server-side with explanation on block; P1: "Build for me" uses forecasts + volatility inside limits.

### F8 Risk Analysis Centre — P1
AC: drawdown, volatility, beta, sector/company concentration, correlation, diversification score; stress tests: market -X% (beta-adjusted, assumptions shown), historical replay (Feb-Mar 2020 from real data), sector/rate-hike shock; NL input -> scenario parse -> deterministic calc -> LLM explains only.

### F9 AI Financial Explainer — P1
AC: glossary tooltips (cached), "Explain like I'm new" toggle on any report, Hindi + Malayalam (ASSUMPTION: team language; change if preferred). P2: browser TTS.

### F10 Market Shock Lab — P0
AC: presets Rate Hike / Fake Fraud Claim / Poisoned Document + free input; classifier routes: real macro -> re-run sectors, forecasts, portfolio risk, show before/after diff + reasoning; unverified claim -> verify first, change nothing; hidden instructions -> ignore + show blocked; live progress via SSE; unverifiable event labelled "scenario (unverified)" with what-if impact.

## 6. Guardrail policy
1. Banner on every AI page: "Education, not investment advice. Not SEBI-registered advice. Paper trades only."
2. Forecasts/portfolios carry a risk disclosure.
3. Language: "model-estimated probability", never "buy/sell". Lint blocks: guaranteed, sure shot, risk-free, buy now, assured returns, 100% return (list in `guardrails/banned_phrases.yaml`).
4. Deterministic guardrail post-processor on **every** outbound AI string (reports, debate, explainer, shock text). Block -> rewrite once -> else replace with safe fallback + log.
5. Paper trades only; no brokerage links.

## 7. Design principles
Evidence first · colour always paired with icon · one light theme · every page has loading/empty/error · mobile bottom nav · tokens defined once (Tailwind/CSS vars) · Pacbuck reference used for **style only**.

## 8. Risks & mitigations
| Risk | Mitigation |
|---|---|
| Free data delayed/blocked (yfinance rate limits) | cache (quote 60 s, history 1 d), nsetools fallback, labelled "cached" snapshot in repo (< 100 KB) |
| Backend cold start at judging | /health + warm-up ping 15 min before; keep-alive cron |
| LLM hallucination | claims JSON + code verifier; unverified dropped |
| Prompt injection in live doc | 6-layer defence (ARCHITECTURE §8) + fixtures |
| API quota exhaustion | key pool, cache by input hash, token caps, cheap model default |
| Leaked key breaks demo | .gitignore, check_secrets.sh, keys only in host env vars |
| 3 students, 24 h | strict ownership, frozen contracts, cut list |
| Merge conflicts on single branch | folder ownership + pull --rebase |

## 9. Cut list (drop in this order)
1. Browse AI scraping · 2. Abstract API email check · 3. TTS read-aloud · 4. Second Indian language · 5. AI-built portfolio · 6. Sector/rate-hike stress presets (keep market-fall + 2020 replay) · 7. Claim-check debate mode · 8. FinancialData.net/Alpha AI cross-checks · 9. Historical-replay UI polish.
**Never cut:** Shield, citation verifier, forecast + backtest, Shock Lab, guardrail layer, limit enforcement.
