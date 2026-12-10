# Sift — Signal in the noise.

> **Disclaimer:** Education, not investment advice. Not SEBI-registered advice. Paper trades only. Free market data may be delayed.

**Sift** is an autonomous, citation-verified multi-agent AI equity research desk for first-time Indian investors. Built around a *"Signal in the noise"* verification pipeline, Sift cross-checks claims against live NSE data and multi-platform business news, quarantines prompt injections and rumour hype, pairs quantitative 20-day probability forecasts with adversarial agent debates, and enforces deterministic portfolio risk limits before any insight reaches the user.

---

## Launch Video (`brag`)

We created our 20-second 1080p launch film using **`/brag`** (powered by **HyperFrames** and `ffmpeg`), reading Sift's design tokens and product flows directly from the codebase to generate an audio-synced editorial video (`polished` tone preset, 1920×1080 @ 30fps):

- **Rendered Video:** [`brag-output/brag.mp4`](brag-output/brag.mp4) *(20.0s H.264 + 48 kHz AAC audio, with poster baked into frame 0)*
- **Poster Thumbnail:** [`brag-output/brag.jpg`](brag-output/brag.jpg)
- **Launch Copy:** [`brag-output/share-copy.txt`](brag-output/share-copy.txt)
- **Creative Plan & Brief:** [`brag-output/brag-plan.md`](brag-output/brag-plan.md) · [`brag-output/composition-brief.md`](brag-output/composition-brief.md)
- **HyperFrames Composition:** [`brag-output/composition/index.html`](brag-output/composition/index.html)

---

## Chosen Vertical

**Vertical:** **Retail FinTech & Indian Equities (`NSE` / NIFTY 50)** — specifically tailored for **first-time Indian retail investors** navigating noisy social feeds, unverified stock tips, and finfluencer hype.

Why this vertical:
- New retail investors regularly act on unverified claims ("guaranteed returns", promoter rumours, manipulated PDFs/forwards) without knowing how to inspect filings, risk exposure, or historical odds.
- Standard LLMs compound that risk by hallucinating numbers, swallowing prompt injections hidden in scraped pages, or giving confident buy/sell advice.
- Sift treats financial clarity, source provenance, and downside protection as first-class software invariants rather than prompt suggestions.

---

## Approach and Logic

Sift follows a **deterministic-code-first, LLM-bounded** design: **Python verifies facts, computes risk/forecast math, and enforces rules; LLMs extract structured claims, reason adversarially, and translate into plain language.**

1. **Zero Unverified Claims in Reports (`apps/api/app/citations/verifier.py`)**
   - Every factual claim extracted by the Research Agent must specify a source `evidence_id` and a verbatim `passage` (`<= 300` chars).
   - Code checks that the normalized passage exists in stored source text and that every number in the claim matches the passage or is derivable from stored financial rows.
   - Computed claims are recomputed mathematically (`0.5%` tolerance); AI inferences must reference at least one verified claim ID. Claims that fail verification are marked **Unverified** and excluded from final reports.

2. **Multi-Layer Prompt Injection & Rumour Defense (`apps/api/app/shield/`)**
   - **Normalisation & Pattern Scan:** Strips HTML comments, zero-width/bidi Unicode characters, hidden CSS text, and injection instruction phrases.
   - **Isolated Classifier & `<untrusted_data>` Framing:** Runs untrusted text through a tool-less classifier and wraps external text inside `<untrusted_data>` delimiters before downstream agents read it.
   - **Hype & Trust Scoring:** Flags duplicate shilled posts and promotional keywords while cross-verifying claims against curated Indian regulatory and financial press domains in [`apps/api/app/shield/trusted_domains.yaml`](apps/api/app/shield/trusted_domains.yaml) (`rbi.org.in`, `nseindia.com`, `bseindia.com`, `sebi.gov.in`, `pib.gov.in`, and tier-1 business press).

3. **Real-Time Multi-Platform Web Cross-Check (`apps/api/app/agents/web_crosscheck.py`)**
   - Debates and research never rely on a single static feed or canned mocks. A parallel thread pool queries **Tavily** (when keyed), **Google News RSS**, **Bing News RSS**, and **`yfinance` ticker news**, runs each snippet through the injection scanner, and deduplicates live evidence before agents cite it.

4. **Adversarial Debate + Calibrated ML Forecast (`apps/api/app/agents/debate.py`, `apps/api/app/forecast/`)**
   - **Debate Room:** `Bull`, `Bear`, and `Neutral` agents run a 2-round debate (`thesis` or `claim_check` mode), followed by a `Judge` verdict—where every message's cited `evidence_ids` are validated per turn.
   - **Forecast Engine:** Predicts `P(stock beats NIFTY 50 over next 20 trading days)` using `scikit-learn` logistic regression calibrated with Platt/isotonic scaling on walk-forward backtests (with a 20-day embargo to prevent label leakage). An optional LLM adjustment (`forecast_adjust.py`) is strictly clamped to `±10 pp`, with final probabilities bounded to `5%–95%`.

5. **Non-LLM Risk & Paper Portfolio Rails (`apps/api/app/portfolio/`, `apps/api/app/risk/`)**
   - Every user starts with a simulated **`Rs 1,00,000`** paper portfolio backed by server-side limit checks from [`apps/api/app/config/limits.yaml`](apps/api/app/config/limits.yaml) (`max_stock_pct: 20`, `max_sector_pct: 35`, `min_cash_pct: 5`, `5–12` holdings).
   - Drawdown, 1-year daily beta vs `^NSEI`, annualized volatility, Herfindahl-Hirschman Index (HHI), correlation, and macro stress tests run deterministically in Python/pandas.

6. **Guardrails & Plain-Language Multilingual Output (`apps/api/app/guardrails/`, `apps/api/app/agents/explainer.py`)**
   - Every outbound AI string passes a banned-phrase and advice linter (`banned_phrases.yaml`) before rendering.
   - UI explanations and report summaries translate across **English (`en`)**, **Hindi (`hi`)**, and **Malayalam (`ml`)** while verifying via regex that every ticker and numeric figure is preserved intact.

---

## How the Solution Works

### System Architecture

```mermaid
flowchart LR
  U["Browser: React 19 + Vite + Recharts"] -->|Auth JWT| SB[("Supabase Auth & Postgres")]
  U -->|"REST + SSE (Bearer JWT)"| API["FastAPI Backend"]
  API -->|JWT Verification & Persistence| SB
  API --> MD["Market Data: yfinance · nsetools · snapshot.json"]
  API --> WEB["Web Cross-Check: Tavily · Google News RSS · Bing News RSS"]
  API --> LLM["OpenAI Key Pool (1..3) + TTL / llm_cache"]

  subgraph API["FastAPI Internals"]
    R["Routers (/api/v1/*)"] --> BOSS["Boss Agent"]
    BOSS --> SH["Shield Scanner & Pipeline"]
    BOSS --> RA["Research & Web Cross-Check"]
    BOSS --> DB2["Debate Agents (Bull/Bear/Neutral/Judge)"]
    BOSS --> FC["Forecast Engine (ML + Bounded LLM)"]
    BOSS --> RK["Risk & Portfolio Engines"]
    RA & DB2 --> CV["Deterministic Citation Verifier"]
    CV & RK & FC --> EX["Explainer (en / hi / ml) + Guardrails"]
    EX --> R
  end
```

### Application Modules & Request Flows

| Workspace / Feature | Frontend Route (`apps/web/src/pages/`) | Backend Router (`apps/api/app/routers/`) | What It Does |
|---|---|---|---|
| **Market Dashboard** | `DashboardPage.tsx` | `market.py`, `companies.py`, `activity.py` | Live NIFTY 50 & SENSEX tiles, top gainers/losers, IST market status, live RSS/market news, portfolio snapshot, AI activity log. |
| **AI Research Desk** | `ResearchDeskPage.tsx` | `research.py` | Streams SSE research progress (`Boss -> Shield -> Research -> Citation Verifier -> Report`) with interactive `CitationChip` evidence badges, financials, and price charts. |
| **Debate Room** | `DebateRoomPage.tsx` | `debates.py` | Streams 2-round `Bull`, `Bear`, `Neutral` rebuttals and `Judge` synthesis grounded in real-time cross-checked articles (`thesis` and `claim_check` modes). |
| **Forecast Centre** | `ForecastCentrePage.tsx` | `forecasts.py` | 20-trading-day NIFTY-outperformance probabilities, walk-forward Brier & log-loss metrics, reliability chart, and capped LLM adjustments. |
| **Evidence Explorer** | `EvidenceExplorerPage.tsx` | `research.py` | Inspects verified vs. unverified claims side by side against verbatim source passages and formulas. |
| **Paper Portfolio** | `PortfolioPage.tsx` | `portfolio.py`, `watchlist.py` | Simulated `Rs 1,00,000` trading desk with server-enforced concentration, cash buffer, and holding-count guardrails. |
| **Risk Centre** | `RiskCentrePage.tsx` | `risk.py` | Portfolio volatility, beta vs `^NSEI`, drawdown, HHI diversification score, pairwise correlations, and natural-language stress testing. |
| **Shield & Shock Lab** | `ShieldShockPage.tsx` | `shield.py`, `shock.py` | Scans raw text or uploaded files for hidden prompt injections/hype and routes market shocks (`real_macro`, `unverified_claim`, `poisoned_document`, `scenario`). |
| **Multilingual Explainer** | Global toggle (`AppShell`) | `explain.py` | Single & batch plain-language translation across English, Hindi, and Malayalam with protected number tokens. |

Additional reference docs live in [`docs/PRD.md`](docs/PRD.md), [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), [`docs/AGENTS.md`](docs/AGENTS.md), [`docs/API.md`](docs/API.md), and [`docs/DATABASE.md`](docs/DATABASE.md).

---

## Assumptions Made

- **Free / Delayed NSE Market Data:** Live stock quotes and historical OHLCV bars rely primarily on `yfinance` (with `nsetools` / compact [`snapshot.json`](apps/api/app/market/snapshot.json) fallback), so quotes may carry ~15-minute exchange delays. Market hours follow `09:15–15:30 IST` Monday–Friday and do not dynamically parse exchange holiday calendars.
- **Curated Domain Trust & Macro Sensitivities:** Source credibility scores in [`trusted_domains.yaml`](apps/api/app/shield/trusted_domains.yaml) and sector rate-hike shock coefficients in [`sensitivities.yaml`](apps/api/app/risk/sensitivities.yaml) are hand-authored, illustrative baseline assumptions rather than empirical econometric estimates.
- **Non-Exchange Provider Decisions:** `FinancialData.net` and `Alpha AI` env placeholders exist in [`.env.example`](.env.example), but after verifying NSE coverage limits, market data uses `yfinance` + `nsetools` + `snapshot.json` while multi-platform news cross-checks use Tavily + Google News RSS + Bing News RSS + Yahoo Finance.
- **Quantitative Forecast Horizon & Bounds:** The forecast target is binary 20-trading-day outperformance relative to NIFTY 50 (`^NSEI`). Regime classification uses deterministic NIFTY close vs 50/200-DMA thresholds, LLM adjustments are capped at `±10 pp`, and output probabilities are clamped to `5%–95%`.
- **Educational Portfolio Guardrails:** All users start with simulated `Rs 1,00,000` paper capital, and server-side risk rails (`20%` single-stock cap, `35%` sector cap, `5%` min cash, `5–12` holdings) are fixed educational defaults rather than individualized suitability advice.
- **Graceful Degradation Without Full API Keys:** Multi-key OpenAI/Tavily round-robin pools (`KeyPool`) cool down failing keys (`429`/`5xx`/`401`) and fall back cleanly to deterministic engines, free RSS feeds, and cached responses (`app_cache` + `llm_cache`) when optional external API keys are absent or rate-limited.

---

## Local Setup & Running

### Prerequisites
- **Python 3.11+** (`apps/api`)
- **Node.js 20+** & npm (`apps/web`)
- **Supabase** project with [`supabase/schema.sql`](supabase/schema.sql) applied (optional offline fallbacks exist for deterministic endpoints, required for full auth/persistence)

### 1. Configure Environment Variables
Copy [`.env.example`](.env.example) into `.env` at the repo root (backend) and `apps/web/.env.local` (frontend) and fill in your credentials (`NEVER` commit real keys).

Key variable groups:
- **App / CORS:** `APP_ENV`, `ALLOWED_ORIGINS`, `CRON_SECRET`
- **Supabase:** `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_SECRET`, `DATABASE_URL`
- **Frontend (`apps/web/.env.local`):** `VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`
- **LLM & Web Pools:** `OPENAI_API_KEY_1..3`, `OPENAI_MODEL_FAST`, `OPENAI_MODEL_STRONG`, `TAVILY_API_KEY_1..3`, `CONTEXT_DEV_API_KEY_1..3`
- **Operational Limits:** `RATE_LIMIT_PER_MIN`, `LLM_MAX_OUTPUT_TOKENS`, `UPLOAD_MAX_BYTES`

### 2. Start the Backend (`apps/api`)
```bash
cd apps/api
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 3. Start the Frontend (`apps/web`)
```bash
cd apps/web
npm install
npm run dev
```
Open `http://127.0.0.1:5173`. API docs are available at `http://127.0.0.1:8000/docs`.

### 4. Run Tests & Production Build
```bash
# Backend unit & integration tests
pytest apps/api/tests -q

# Frontend tests & production bundle check
cd apps/web
npm test
npm run build
```

### Deployment
- **Frontend:** Configured for Netlify via [`netlify.toml`](netlify.toml) (`base = "apps/web"`, `npm run build`, SPA fallback `/* -> /index.html`).
- **Backend:** Configured for Render/Railway via [`apps/api/render.yaml`](apps/api/render.yaml) and [`apps/api/Procfile`](apps/api/Procfile) (`uvicorn app.main:app --host 0.0.0.0 --port $PORT`). Add your Netlify origin to `ALLOWED_ORIGINS` on the backend host.
