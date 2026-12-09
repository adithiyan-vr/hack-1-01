# API — {APP_NAME}  (contract v1, FROZEN at hour 1)

> This is the **contract** doc. The raw-keys file at repo root (`/API.md` or `Api.txt`) is a different file: it is gitignored and must never be copied here.

Base: `{VITE_API_BASE_URL}/api/v1`. JSON unless noted. **Auth:** `Authorization: Bearer <Supabase access token>` on everything except `/health`, `/market/*`, `/companies/search`. Dates ISO-8601 UTC; money in INR as numbers (UI formats en-IN).

## Conventions
**Error format** (all non-2xx):
```json
{"error":{"code":"LIMIT_VIOLATION","message":"Human-readable reason","details":{},"request_id":"uuid"}}
```
Codes: `UNAUTHENTICATED` 401, `FORBIDDEN` 403, `VALIDATION_ERROR` 422, `NOT_FOUND` 404, `LIMIT_VIOLATION` 409, `RATE_LIMITED` 429, `UPSTREAM_UNAVAILABLE` 503, `CONTENT_BLOCKED` 422, `INTERNAL` 500.
**Envelope for data freshness** on market endpoints: `"meta":{"source":"yfinance","as_of":"ISO","stale":false,"cached":false}`.

**Shared schemas**
```json
// Claim
{"id":"uuid","type":"fact|computed|inference","text":"...","evidence_ids":["uuid"],
 "status":"verified|unverified","formula":null,"supports":["claim_id"]}
// Evidence
{"id":"uuid","source_type":"filing|news|price_data|statement|user_upload|web","title":"...","url":"...",
 "retrieved_at":"ISO","page":null,"passage":"<=300 chars"}
// Forecast
{"id":"uuid","ticker":"RELIANCE.NS","kind":"live|backtest","horizon_days":20,"probability":0.62,
 "baseline_probability":0.58,"llm_adjustment_pp":4,"adjustment_reason":"...","confidence":"low|medium|high",
 "status":"awaiting_outcome|resolved","made_at":"ISO","resolves_at":"ISO","actual_outperformed":null}
```

## Endpoints
| Method | Path | Auth | Purpose | Owner |
|---|---|---|---|---|
| GET | /health | no | liveness + version | M2 |
| GET | /market/status | no | `{open:bool,session:"9:15-15:30 IST",next_change}` | M2 |
| GET | /market/indices | no | NIFTY 50, SENSEX values + 1-month series | M2 |
| GET | /market/movers | no | top gainers/losers NIFTY 50 | M2 |
| GET | /market/news?limit= | no | recent headlines `{title,source,url,published_at}` | M2 |
| GET | /market/quote/{ticker} | no | quote | M2 |
| GET | /market/history/{ticker}?range=1y | no | OHLCV | M2 |
| GET | /companies/search?q= | no | tickers + aliases `{ticker,name,sector,alias_code}` | M2 |
| GET/POST/DELETE | /watchlist | yes | list / add `{ticker}` / remove | M2 |
| POST | /research/{ticker} | yes | start report; SSE progress (below) | M3 |
| GET | /research/{report_id} | yes | report + claims + citation score | M3 |
| GET | /research?ticker= | yes | list user's reports | M3 |
| GET | /evidence/claims?report_id=&status= | yes | Evidence Explorer rows (claim + evidence) | M3 |
| POST | /debates | yes | `{ticker,mode:"thesis|claim_check",claim_text?}` -> `{debate_id}` | M3 |
| GET | /debates/{id}/stream | yes | SSE | M3 |
| GET | /debates, /debates/{id} | yes | history / full transcript | M3 |
| GET | /forecasts?ticker=&kind= | yes | list | M2 |
| POST | /forecasts/{ticker}/generate | yes | quant + LLM adjustment (M3 supplies adjustment fn) | M2 |
| GET | /forecasts/metrics | yes | Brier, log loss, base-rate Brier, reliability bins, n | M2 |
| POST | /internal/forecasts/resolve | `X-Cron-Secret` | resolve due forecasts | M2 |
| POST | /shield/analyze | yes | `{text?|url?}` | M3 |
| POST | /shield/analyze-file | yes | multipart TXT/PDF | M3 |
| GET | /shield/flagged | yes | quarantine log | M3 |
| GET | /portfolio | yes | holdings, cash, P&L, allocations | M2 |
| GET | /portfolio/limits | yes | limits from limits.yaml | M2 |
| POST | /portfolio/trades | yes | `{ticker,side:"buy|sell",quantity}`; 409 `LIMIT_VIOLATION` with `details.rule` | M2 |
| POST | /portfolio/ai-build | yes | P1; returns proposed trades (not executed) | M2 |
| GET | /risk/summary | yes | drawdown, vol, beta, concentration, correlation, diversification | M2 |
| POST | /risk/stress | yes | `{scenario_text? | scenario:{type,params}}` -> numbers + assumptions + explanation | M2 (parser: M3) |
| GET | /risk/replay/{scenario} | yes | `covid_2020` | M2 |
| POST | /explain | yes | `{text,language:"en|hi|ml",level:"new"}` | M3 |
| GET | /glossary/{term}?lang= | yes | cached tooltip | M3 |
| POST | /shock | yes | `{preset?:"rate_hike|fake_fraud|poisoned_doc", text?, url?}`; SSE | M3 |
| GET | /shock/{id} | yes | stored result | M3 |
| GET | /activity?limit= | yes | AI activity feed | M2 |

## SSE formats
Header `Content-Type: text/event-stream`. Each event: `event: <name>\ndata: <json>\n\n`. Heartbeat `event: ping` every 15 s. Client uses fetch-based reader (needs Authorization header).
| Stream | Events |
|---|---|
| research | `progress {step,label,pct}` · `claim {claim}` · `blocked {item,reason}` · `done {report_id,citation_score}` · `error {code,message}` |
| debate | `round {n}` · `message {agent:"bull|bear|neutral",round,text,claims:[Claim],verified_ratio}` · `verdict {stance,probability,for:[],against:[],change_my_mind:[]}` · `done {debate_id}` |
| shock | `classified {type,confidence}` · `progress {step,label}` · `verification {verdict,sources:[]}` · `blocked {removed_text,reason}` · `diff {before:{},after:{},changes:[{item,from,to,why}]}` · `explanation {text}` · `done {shock_id,state_changed:bool}` |

## Provider table
| Provider | Purpose | Env vars | Fallback |
|---|---|---|---|
| yfinance | quotes, history, statements, indices, headlines | none | nsetools -> snapshot |
| nsetools | NSE quotes, NIFTY 50 list, movers | none | snapshot |
| OpenAI | all LLM calls | OPENAI_API_KEY_1..3, OPENAI_MODEL_FAST, OPENAI_MODEL_STRONG | cached output |
| Tavily | news, claim verification, trusted-domain search, extract | TAVILY_API_KEY_1..3 | yfinance news |
| Context.dev | page->text, company web data (VERIFY endpoints) | CONTEXT_DEV_API_KEY_1..3 | Tavily extract / HTML strip |
| Browse AI (P2) | social/news scraping robots (async) | BROWSE_AI_API_KEY_1..3 | Tavily social-domain search |
| FinancialData.net | cross-check (VERIFY NSE coverage; default: skip) | FINANCIALDATA_API_KEY_1..3 | n/a |
| Alpha AI | VERIFY; default: skip | ALPHAAI_API_KEY_1..3 | n/a |
| Abstract API (P2) | sign-up email reputation | ABSTRACT_EMAIL_API_KEY_1..3 | skip check |
| Supabase | auth, Postgres | SUPABASE_URL, SUPABASE_ANON_KEY, SUPABASE_SERVICE_ROLE_KEY, SUPABASE_JWT_SECRET, DATABASE_URL | — |
