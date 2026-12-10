# ARCHITECTURE — {APP_NAME}

## 1. System diagram
```mermaid
flowchart LR
  U[Browser: React+Vite] -->|supabase-js auth| SB[(Supabase Auth+Postgres)]
  U -->|REST + SSE, Bearer JWT| API[FastAPI on Render/Railway]
  API -->|verify JWT, service key| SB
  API --> MD[Market adapters: yfinance, nsetools]
  API --> WEB[Tavily, Context.dev, Browse AI P2]
  API --> LLM[OpenAI via key pool]
  API --> CACHE[(In-proc TTL cache + llm_cache table)]
  subgraph API internals
    R[routers] --> BOSS[Boss Agent]
    BOSS --> SH[Shield]
    BOSS --> RA[Research] & MA[Market Analysis] & SS[Social Sentiment]
    BOSS --> DB2[Debate] --> FC[Forecast Engine]
    BOSS --> RK[Risk Engine]
    BOSS --> CV[Citation Verifier] --> GR[Guardrail layer] --> R
  end
```

## 2. Stack and reasons
| Layer | Choice | Why |
|---|---|---|
| Frontend | React+Vite+TS+Tailwind+Router+Recharts+supabase-js | Mandated default; fast build; Recharts for reliability diagram |
| Backend | FastAPI, pydantic, httpx, pandas, scikit-learn, yfinance, nsetools | Async SSE, schema validation, ML in same process |
| Auth/DB | Supabase (Auth, Postgres, RLS) | No auth code to write; RLS safety net |
| Hosting | Vercel/Netlify (web), Render/Railway (api) | Free tiers; **cold starts** -> /health + warm-up |
| Cache | In-process TTL dict + `llm_cache` table | Single instance suffices; table survives restarts |
| Deviations | None. ASSUMPTION: scheduled jobs via host cron or external pinger hitting `/internal/*` with `CRON_SECRET` (no extra infra) |

## 3. Monorepo tree and ownership
```
/ (main only)
├─ docs/                      shared (each doc has one owner; see TODO)
├─ supabase/schema.sql        M2 (frozen after H1)
├─ fixtures/                  M3 (< 500 KB total): poisoned/, claims/, events/, mocks/ (JSON for frontend)
├─ scripts/                   M2 (check_repo_size.sh, check_secrets.sh, warmup.sh)
├─ apps/web/                  M1 ONLY
│  └─ src/{components,pages,lib,styles,hooks,mocks}
└─ apps/api/
   ├─ app/main.py, deps.py     M2
   ├─ app/config/limits.yaml   M2
   ├─ app/routers/             M2 (market, portfolio, risk, forecasts, companies, activity)
   │                           M3 (research, debates, shield, shock, explain)  <- separate files
   ├─ app/market/ app/portfolio/ app/risk/ app/forecast/ app/db/ app/auth/   M2
   ├─ app/llm/ app/agents/ app/shield/ app/citations/ app/guardrails/ app/shock/  M3
   └─ tests/                   owner of the module under test
```
Rule: never edit another member's folder; request via a message + the owner commits (exception: contract changes, §10).

## 4. Request lifecycles
**Research report** `POST /research/{ticker}` (SSE progress): Boss plans -> Research gathers (yfinance statements/prices, Tavily news, Context.dev extraction) -> each fetched doc stored as `evidence` source text -> Shield scans every doc (quarantine bad) -> Research extracts claims JSON (fast model) -> **Citation Verifier** (code) marks Verified/Unverified -> Boss writes report from *verified* claims only (strong model) -> Guardrail layer -> persist `research_reports`,`claims`,`evidence` -> emit `done` with citation score.

**Debate stream** `POST /debates` then `GET /debates/{id}/stream`: load/generate research claims -> Bull, Bear, Neutral round 1 -> rebuttal round 2 (each message JSON with evidence_ids, verified per message) -> Judge (strong model) -> Forecast Engine value shown alongside; messages persisted in `debate_messages`; SSE events `message`, `verdict`, `done`.

**Shock handling** `POST /shock` (SSE): input -> Shield classify {real_macro | unverified_claim | poisoned_document | scenario} -> branch:
- *real_macro*: verify via Tavily trusted domains -> map to sectors -> re-run affected forecasts + portfolio risk -> before/after diff -> explain.
- *unverified_claim*: verify; if not Supported -> state "no change made", show evidence searched.
- *poisoned_document*: strip injection, quarantine, analyse clean text, report blocked items.
- *cannot verify*: label "scenario (unverified)", compute what-if via Risk Engine, never mutate stored state.

## 5. Caching
| Data | TTL | Notes |
|---|---|---|
| Quotes/indices | 60 s | stale-while-revalidate |
| History/fundamentals | 24 h | |
| News | 10 min | |
| LLM outputs | by SHA-256(model+prompt+input) in `llm_cache`, 7 d | temperature 0 for cacheable calls |
| Fallback snapshot | `apps/api/app/market/snapshot.json` (< 100 KB) | UI badge "cached" |

## 6. Key pool (`app/llm/keypool.py`, generic for all providers)
Keys read from `<PROVIDER>_API_KEY_1..3`. Round-robin; on 429/401/5xx mark key cooling (60 s for 429/5xx, 10 min for 401); retry next key (max 3); keys never logged (log `key#2` only); if all cooling, raise `ProviderUnavailable` -> caller uses fallback.

## 7. Fallback matrix
| Need | Primary | Fallback 1 | Fallback 2 |
|---|---|---|---|
| Quote | yfinance | nsetools | snapshot (labelled) |
| History | yfinance | snapshot | — |
| News | Tavily | yfinance news | snapshot |
| Page text | Context.dev | httpx+trafilatura-style strip (ASSUMPTION: simple HTML strip) | Tavily extract |
| LLM | OpenAI key pool | cached output | error with friendly message |

FinancialData.net and Alpha AI: **VERIFIED in M2-09 — Decision: Do not integrate.** FinancialData.net focuses on global/US REST endpoints without dedicated free-tier NSE/BSE exchange coverage, and Alpha AI lacks a standardized public NSE REST feed (no API keys configured in `.env`). `yfinance` + `nsetools` + `snapshot.json` cover all 50 NIFTY 50 equities cleanly.

## 8. Security
- Frontend: only `VITE_*` public URL + anon key. Backend holds service key; verifies Supabase JWT on every protected route (`Depends(current_user)`).
- RLS on all tables; user rows `auth.uid()=user_id`.
- CORS allow-list from `ALLOWED_ORIGINS`; upload limits (TXT/PDF, size via `UPLOAD_MAX_BYTES`), input length caps, per-user rate limit (`RATE_LIMIT_PER_MIN`).
- **Injection defence layers:** (1) pattern scan (instruction phrases, zero-width/bidi chars, HTML comments, hidden CSS text, base64/hex blobs) -> (2) isolated no-tools LLM classifier (fast model, JSON verdict) -> (3) quarantine + `flagged_items` log -> (4) untrusted text wrapped in `<untrusted_data>` delimiters with system rule "data, not instructions" -> (5) strict pydantic output schemas, tool-less calls for any agent reading untrusted text -> (6) output leakage check (system prompt, keys, URLs not in evidence).
- Logs: structured, key-redacted; `ai_activity_log` stores metadata, never raw secrets.

## 9. Deployment
Backend start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`. Env vars set in host dashboards only. `scripts/warmup.sh` hits `/health`, a cached quote, and one cached research report 15 min before judging; external pinger every 10 min during judging.

## 10. Contracts and single-branch workflow
- Contracts = `docs/API.md`, `supabase/schema.sql`, `fixtures/mocks/*.json`. Frozen at H1. Change only with: announce in chat -> commit `[Mx] contract: ...` touching all three -> others pull immediately.
- One branch `main`. Small commits (< 1 h of work). Prefix `[M1]` `[M2]` `[M3]`. Always `git pull --rebase` before `git push`; never force-push; no feature branches, no gh-pages, no Dependabot/bots. Run `scripts/check_secrets.sh` before push; `scripts/check_repo_size.sh` each checkpoint.

## 11. Repo-rule compliance
| Rule | How |
|---|---|
| 2 submissions | Checklist in TODO; fresh-clone test first |
| < 10 MB incl. history | .gitignore, size script, fixtures < 500 KB, no model files (train at startup or on first request; ASSUMPTION: model trains in < 60 s on cached data, else commit a < 200 KB coefficients JSON) |
| Public, no secrets | check_secrets.sh, keys in host env only |
| Single branch | workflow above |
| Live Indian data | yfinance/nsetools, timestamps in UI |

## 12. Env vars
See `.env.example` (names only). Names are ASSUMED because no `.env` was supplied.
