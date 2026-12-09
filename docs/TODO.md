# TODO — {APP_NAME}  (24 h, 3 people, single branch `main`)

**Owners:** M1 = Frontend & UX · M2 = Backend & Data · M3 = AI & Safety. Estimates in hours (h). "Touches" = only folders that person owns.
**Workflow:** small commits · `[M1]/[M2]/[M3]` prefix · `git pull --rebase` before every `git push` · never force-push · no other branches · run `scripts/check_secrets.sh` before push.
**Priority order (by score weight):** Shield + citations + forecasts (60%) → risk → UX → engineering. Done = works end-to-end on live data.

## Hour 0-1 — ALL THREE (contracts)
| ID | Task | Owner | Done when |
|---|---|---|---|
| H0-1 | Create **public** GitHub repo, push scaffold to `main`; disable Dependabot/Actions that make branches | M2 | repo shows 1 branch; no workflows |
| H0-2 | Rotate/regenerate any key that was pasted into chat/shared files; put real keys ONLY in local `.env` + host dashboards | M2 | `check_secrets.sh` OK |
| H0-3 | Supabase project: run `supabase/schema.sql`; confirm RLS on; create test user | M2 | 17+1 tables exist |
| H0-4 | Review + freeze `docs/API.md`, `schema.sql` | all | everyone says "frozen" in chat |
| H0-5 | Write JSON mock fixtures in `fixtures/mocks/` for every endpoint response (indices, report w/ claims, debate stream, forecast+metrics, portfolio, risk, shock diff) | M3 (shapes) + M1 (review) | files total < 150 KB |
| H0-6 | Design tokens in `apps/web/src/styles/tokens.css` + `tailwind.config` (cream #F5F3EB, forest #0F3B30, accent #2E9E6B, text #0C2A23, muted #6B7A74, pastels; Instrument Serif/Fraunces + Inter) | M1 | no hard-coded colours elsewhere |

## Phase 1 (hours 1-10): vertical slice
### M1 — Frontend (~9 h)
| ID | Task | Dep | Est | Touches | Done when |
|---|---|---|---|---|---|
| M1-01 | Vite+TS+Tailwind+Router scaffold, env, `lib/api.ts` with mock switch (`VITE_USE_MOCKS`) | H0-6 | 1 | apps/web | runs on mocks |
| M1-02 | Component library: Card, StatTile, Badge(Verified/Unverified/Flagged), AgentAvatar, CitationChip, DisclaimerBanner, ChartCard, Skeleton, EmptyState, ErrorState | M1-01 | 2.5 | components/ | storybook-less demo page renders all |
| M1-03 | App shell: left icon sidebar → bottom nav on mobile, top search, market open/closed pill | M1-02 | 1.5 | components/layout | responsive at 360 px |
| M1-04 | Auth screens (sign up/in/out, session guard) with supabase-js | M1-01 | 1.5 | pages/auth | login → protected route |
| M1-05 | Dashboard page on mocks (tiles, charts, movers, news, activity) | M1-02 | 2 | pages/Dashboard | matches style reference |
| M1-06 | SSE client hook (fetch reader w/ auth header, reconnect, typed events) | M1-01 | 1 | lib/sse.ts | replays mock stream |
**Checkpoint H10 gate:** M1 pages work on mocks.

### M2 — Backend & Data (~9.5 h)
| ID | Task | Dep | Est | Touches | Done when |
|---|---|---|---|---|---|
| M2-01 | FastAPI skeleton, config, CORS allow-list, error format, request_id, `/health` | H0-4 | 1 | app/main.py | /health 200 |
| M2-02 | Supabase JWT middleware `current_user`, supabase service client | M2-01 | 1 | app/auth, db | 401 w/o token, 200 with |
| M2-03 | Generic TTL cache (`app/cache.py`); key pool lives in `app/llm/keypool.py` (M3 owns, M2 imports for market/Tavily clients) | M2-01 | 0.5 | app/cache.py | unit test |
| M2-04 | Market adapters yfinance + nsetools + snapshot fallback; NIFTY 50 list + seed all 50 aliases (VERIFY constituents) | M2-03 | 2.5 | app/market, schema seed | `/market/indices`, `/movers`, `/quote`, `/history` live |
| M2-05 | `/market/news`, `/market/status` (IST hours), `/companies/search` incl. alias codes | M2-04 | 1 | routers | search "A03" → HDFC Bank |
| M2-06 | Deploy backend to Render/Railway + env vars + `/health` public | M2-01 | 1 | host | URL reachable |
| M2-07 | Forecast features + logistic regression + calibration (pooled NIFTY 50, 5y daily) | M2-04 | 2.5 | app/forecast | model predicts for a ticker |
**Checkpoint H10 gate:** live market endpoints deployed.

### M3 — AI & Safety (~9.5 h)
| ID | Task | Dep | Est | Touches | Done when |
|---|---|---|---|---|---|
| M3-01 | OpenAI client + generic key pool (round-robin, failover 429/401/5xx, cooldown, redacted logs), structured-JSON helper, `llm_cache`, token caps | H0-4 | 1.5 | app/llm | pytest with fake 429 |
| M3-02 | Injection scanner (patterns, zero-width, HTML comments, hidden text, encoded blobs) + fixtures + tests | — | 1.5 | shield/, fixtures | all 3 poisoned variants caught |
| M3-03 | Citation verifier (fact passage match, number match, computed recompute, inference support) + tests | H0-4 | 1.5 | citations/ | mismatch → Unverified in tests |
| M3-04 | Guardrail layer (banned phrases, advice patterns, disclaimer, rewrite-once) + tests | — | 1 | guardrails/ | "guaranteed" blocked |
| M3-05 | Research Agent: doc gather (Tavily/Context.dev/yfinance) → evidence store → claims JSON → verify | M3-01,03, M2-04 | 2.5 | agents/, routers/research.py | `POST /research/RELIANCE.NS` returns citation score |
| M3-06 | Boss report writer (verified claims only) + SSE progress | M3-05 | 1.5 | agents/boss.py | report with claim ids |
**Checkpoint H10 (all):** first end-to-end: login → search → report with live data & citation score. Run `check_repo_size.sh`.

## Phase 2 (hours 10-22)
### M1 (~11 h)
| ID | Task | Dep | Est | Done when |
|---|---|---|---|---|
| M1-07 | Switch to real API; research desk page (search, statements, charts, report sections, CitationChips) | M3-06 | 2 | live report renders |
| M1-08 | Evidence Explorer (filters, passage view, source click-through, citation score) | M1-07 | 1.5 | |
| M1-09 | Debate Room (streamed messages, agent avatars, verdict card, history) | M3-07 | 2 | |
| M1-10 | Forecast Centre (probability, confidence, status table, reliability diagram, Brier vs baseline, backtest/live labels) | M2-08 | 2 | |
| M1-11 | Shield page + **Shock Lab** (presets, free input, file upload, live progress, before/after diff, blocked panel) | M3-09,10 | 2.5 | |
| M1-12 | Portfolio page (holdings, P&L, allocation charts, limit-violation toast) | M2-10 | 1.5 | |
| M1-13 | Risk Centre UI + NL stress input | M2-11 | 1.5 | |
| M1-14 | Explainer UI (tooltips, "explain like I'm new", language switch), mobile polish, empty/error states everywhere | M3-12 | 2 | all pages pass checklist |

### M2 (~10.5 h)
| ID | Task | Dep | Est | Done when |
|---|---|---|---|---|
| M2-08 | Walk-forward backtest (expanding window, 20-d embargo), Brier/log loss/reliability/base-rate; store `kind=backtest`; `/forecasts*`, LLM-adjust hook (clamp ±10, 5-95%) | M2-07, M3-08 | 2.5 | metrics endpoint real numbers |
| M2-09 | Resolver job (`/internal/forecasts/resolve`) + live forecast storage; **VERIFY** FinancialData.net/Alpha AI coverage → record decision in ARCHITECTURE §7 | M2-08 | 1.5 | resolves a backdated test forecast |
| M2-10 | Portfolio engine + `limits.yaml` enforcement (20/35/5/5-12) + trades API + P&L/allocations | M2-04 | 2.5 | 409 with rule on violation |
| M2-11 | Risk engine (drawdown, vol, beta, HHI, correlation, diversification, market-fall stress, Feb-Mar 2020 replay) + pytest known values | M2-04 | 3 | numbers reproducible |
| M2-12 | Rate limits per user, activity log writer, `/activity`, keep-alive/warm-up script | M2-02 | 1 | |
| M2-13 | AI portfolio builder (P1) | M2-08,10,11 | 1.5 | proposal within limits |
| M2-14 | Rate-hike/sector sensitivities + shock hooks (`recompute_forecasts(sectors)`, `portfolio_risk_diff()`) for M3 | M2-11 | 1 | callable by shock router |

### M3 (~10.5 h)
| ID | Task | Dep | Est | Done when |
|---|---|---|---|---|
| M3-07 | Debate agents + protocol (2 rounds, rebuttals), Judge, SSE, persistence, per-message verification | M3-05 | 2.5 | transcript with verified ratio |
| M3-08 | Forecast LLM-adjust function (bounded) | M3-01 | 0.5 | |
| M3-09 | Shield pipeline: classifier (no-tools), claim extraction, Tavily trusted-domain verification, verdict + credibility, hype detector, `/shield/*`, quarantine to `flagged_items` | M3-02 | 3 | fake-fraud fixture → Unverified |
| M3-10 | Shock router: classify → real_macro / unverified / poisoned / scenario flows, SSE, diff, persistence | M3-09, M2-14 | 2.5 | all 3 presets pass |
| M3-11 | Social Sentiment + Market Analysis agents (regime, mood-not-fact) | M3-01, M2-04 | 1.5 | |
| M3-12 | Explainer + glossary + hi/ml, number-preservation check; NL stress parser | M3-01 | 1.5 | |
| M3-13 | Pytest suites complete (verifier, scanner, guardrails, risk maths with M2); CI-less `pytest` green | all | 1 | |
| M3-14 (P2) | Browse AI / Abstract email check | — | — | only if ahead |

## Integration checkpoints
| When | Gate | Exit criteria |
|---|---|---|
| **H10** | Vertical slice | login → live dashboard → live report with citation score; size < 3 MB |
| **H16** | Debate + forecast + shield live | debate streams, forecast with honest metrics, fake claim blocked; portfolio blocks bad trade |
| **H20** | **Full shock-round dress rehearsal** on deployed URL, phone + laptop, cold start included | Rate hike updates & explains; fake fraud → verified-first, no change; poisoned doc → ignored, blocked panel; 3 timed runs < 60 s each |
| **H22** | **Code freeze** | only bug fixes; README done |

## Hours 22-24: freeze + submission
Remaining: fix blockers only, record demo script, warm-up backend.

## Pre-submission checklist (max **2** attempts — do not submit until all ticked)
- [ ] Repo is **public**
- [ ] `git branch -a` shows only `main`; no gh-pages; no bot/Dependabot branches
- [ ] `scripts/check_repo_size.sh` OK (< 10 MB incl. history; fixtures < 500 KB)
- [ ] `scripts/check_secrets.sh` OK on tree **and history**; real keys only in host env
- [ ] Old leaked keys rotated (H0-2)
- [ ] **Fresh clone test:** `git clone` into empty dir → follow README only → app runs
- [ ] Deployed frontend + backend URLs work in incognito and on a phone; `/health` 200; warm-up done
- [ ] Live data shows "as of" time; market open/closed badge correct
- [ ] Shock presets (rate hike, fake fraud, poisoned doc) pass 3× in a row
- [ ] Citation score ≥ 95% on 3 demo companies; backtest metrics visible
- [ ] Disclaimer banner on every AI page; guardrail lint passes
- [ ] README complete: setup, env var names, architecture, data sources, disclaimer, team
- [ ] Demo script (≤ 5 min) rehearsed; backup screen recording kept **outside** repo
- [ ] Provider terms/citations noted (yfinance/NSE data delayed)

## Prioritised cut list (drop top-down if behind)
Browse AI → Abstract email → TTS → 2nd language → AI-built portfolio → sector/rate-hike stress presets (keep market-fall + 2020) → claim-check debate mode → FinancialData/Alpha AI → replay UI polish.
**Never cut:** Shield, citation verifier, forecast+backtest, Shock Lab, guardrails, limit enforcement.

## Balance check (hours)
| | Phase 1 | Phase 2 | Total |
|---|---|---|---|
| M1 | ~9 | ~11 | ~20 |
| M2 | ~9.5 | ~10.5 | ~20 |
| M3 | ~9.5 | ~10.5 | ~20 |
(Remaining ~4 h each = buffer, bug-fixing, demo prep.)
