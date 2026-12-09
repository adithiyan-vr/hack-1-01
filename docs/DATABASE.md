# DATABASE — {APP_NAME}
Source of truth: `supabase/schema.sql` (run once in Supabase SQL editor). Owner: M2. Frozen after hour 1; changes follow the contract rule (ARCHITECTURE §10).

## Access model
Backend uses the **service role** (bypasses RLS) and enforces ownership in code too. Frontend uses anon key + user JWT (auth only; data via backend API). RLS is enabled on **every** table.
`DATABASE_URL`: percent-encode special characters in the password (`@` -> `%40`), use the pooler URI.

## Tables
| Table | Key columns | RLS | Notes |
|---|---|---|---|
| profiles | id (=auth.users.id), language, explain_like_new | owner | auto-created by trigger |
| company_aliases | ticker UK, name, sector, alias_code UK, in_nifty50 | read: authenticated | anonymised dataset support; idx on lower(name) |
| watchlist | (user_id,ticker) PK | owner | |
| portfolios | user_id UK, cash default 100000, initial_capital | owner | created by trigger |
| holdings | portfolio_id, ticker, quantity, avg_price, sector; UK(portfolio_id,ticker) | owner | |
| paper_trades | portfolio_id, ticker, side, quantity, price, source manual/ai | owner | idx (user_id, created_at desc) |
| research_reports | user_id, ticker, content jsonb, citation_score, totals | owner | |
| claims | report_id/debate_id, type fact/computed/inference, text, evidence_ids[], formula, supports[], status | owner | idx report_id |
| evidence | source_type, title, url, retrieved_at, page, passage<=300, source_text | owner | source_text feeds the verifier |
| debates | ticker, mode, claim_text, verdict jsonb | owner | |
| debate_messages | debate_id, agent, round, text, claim_ids[], verified_ratio | owner | idx (debate_id, round) |
| forecasts | ticker, kind live/backtest, probability (5-95%), baseline_probability, llm_adjustment_pp (+/-10), status | read: authenticated | shared across users; idx (ticker, made_at), (status, resolves_at) |
| forecast_outcomes | forecast_id PK, stock_return, index_return, outperformed, brier | read: authenticated | |
| flagged_items | kind, source, removed_text, reason | own rows read | written by backend |
| shock_events | classification, verification, before/after jsonb, state_changed | owner | |
| ai_activity_log | agent, action, model, tokens, latency_ms, cache_hit | own rows read | feeds activity feed |
| glossary_cache | (term,lang) PK | read: authenticated | |
| llm_cache | input_hash PK, output jsonb | **no policy (service only)** | extra table beyond required list; pgvector skipped (no RAG needed) |

## ERD
```mermaid
erDiagram
  AUTH_USERS ||--|| PROFILES : has
  AUTH_USERS ||--|| PORTFOLIOS : owns
  PORTFOLIOS ||--o{ HOLDINGS : contains
  PORTFOLIOS ||--o{ PAPER_TRADES : records
  AUTH_USERS ||--o{ WATCHLIST : follows
  AUTH_USERS ||--o{ RESEARCH_REPORTS : requests
  RESEARCH_REPORTS ||--o{ CLAIMS : contains
  CLAIMS }o--o{ EVIDENCE : cites
  AUTH_USERS ||--o{ DEBATES : starts
  DEBATES ||--o{ DEBATE_MESSAGES : has
  DEBATES ||--o{ CLAIMS : produces
  FORECASTS ||--o| FORECAST_OUTCOMES : resolves_to
  AUTH_USERS ||--o{ FLAGGED_ITEMS : triggers
  AUTH_USERS ||--o{ SHOCK_EVENTS : runs
  AUTH_USERS ||--o{ AI_ACTIVITY_LOG : generates
  COMPANY_ALIASES { text ticker }
```
(`claims.evidence_ids` is a uuid[] rather than a join table for speed; integrity is enforced by the verifier, not an FK. ASSUMPTION: acceptable for 24 h.)

## Seed
10 NIFTY names + 3 glossary terms in schema.sql. Task M2-04 extends to all 50 (VERIFY constituents/sectors from nsetools/NSE at build time).

## Retention
Hackathon only: no PII beyond email (Supabase Auth). Fixtures contain no real personal data.
