-- {APP_NAME} schema. Run once in Supabase SQL editor. Backend uses service role (bypasses RLS); frontend only uses auth.
create extension if not exists "pgcrypto";

-- ===== profiles =====
create table if not exists profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  display_name text,
  language text not null default 'en' check (language in ('en','hi','ml')),
  explain_like_new boolean not null default false,
  created_at timestamptz not null default now()
);
create or replace function handle_new_user() returns trigger language plpgsql security definer set search_path = public as $$
begin
  insert into profiles(id, display_name) values (new.id, split_part(new.email,'@',1)) on conflict do nothing;
  insert into portfolios(user_id) values (new.id) on conflict do nothing;
  return new;
end $$;

-- ===== reference =====
create table if not exists company_aliases (
  id uuid primary key default gen_random_uuid(),
  ticker text not null unique,            -- e.g. RELIANCE.NS
  name text not null,
  sector text not null,
  alias_code text unique,                 -- e.g. 'Company A17' (anonymised dataset support)
  in_nifty50 boolean not null default true,
  active boolean not null default true
);
create index if not exists idx_aliases_name on company_aliases (lower(name));

create table if not exists glossary_cache (
  term text not null, lang text not null default 'en',
  definition text not null, created_at timestamptz not null default now(),
  primary key (term, lang)
);

create table if not exists llm_cache (
  input_hash text primary key, model text not null, output jsonb not null,
  created_at timestamptz not null default now()
);

-- ===== user data =====
create table if not exists watchlist (
  user_id uuid not null references auth.users(id) on delete cascade,
  ticker text not null, added_at timestamptz not null default now(),
  primary key (user_id, ticker)
);

create table if not exists portfolios (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null unique references auth.users(id) on delete cascade,
  cash numeric(14,2) not null default 100000.00 check (cash >= 0),
  initial_capital numeric(14,2) not null default 100000.00,
  created_at timestamptz not null default now()
);
create table if not exists holdings (
  id uuid primary key default gen_random_uuid(),
  portfolio_id uuid not null references portfolios(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  ticker text not null, quantity numeric(14,4) not null check (quantity > 0),
  avg_price numeric(14,4) not null, sector text,
  unique (portfolio_id, ticker)
);
create table if not exists paper_trades (
  id uuid primary key default gen_random_uuid(),
  portfolio_id uuid not null references portfolios(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  ticker text not null, side text not null check (side in ('buy','sell')),
  quantity numeric(14,4) not null check (quantity > 0), price numeric(14,4) not null,
  source text not null default 'manual' check (source in ('manual','ai')),
  price_as_of timestamptz, created_at timestamptz not null default now()
);
create index if not exists idx_trades_user on paper_trades(user_id, created_at desc);

create table if not exists research_reports (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  ticker text not null, content jsonb not null,           -- sections with claim_ids
  citation_score numeric(5,2), total_claims int, verified_claims int,
  created_at timestamptz not null default now()
);
create index if not exists idx_reports_user on research_reports(user_id, created_at desc);

create table if not exists evidence (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  source_type text not null, title text, url text,
  retrieved_at timestamptz not null default now(), page int,
  passage text check (char_length(passage) <= 300),
  source_text text                                          -- stored doc text used by the verifier
);
create table if not exists claims (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  report_id uuid references research_reports(id) on delete cascade,
  debate_id uuid,                                           -- fk added below
  type text not null check (type in ('fact','computed','inference')),
  text text not null, evidence_ids uuid[] not null default '{}',
  formula text, supports uuid[] not null default '{}',
  status text not null default 'unverified' check (status in ('verified','unverified')),
  created_at timestamptz not null default now()
);
create index if not exists idx_claims_report on claims(report_id);

create table if not exists debates (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  ticker text, mode text not null default 'thesis' check (mode in ('thesis','claim_check')),
  claim_text text, verdict jsonb, created_at timestamptz not null default now()
);
alter table claims drop constraint if exists claims_debate_fk;
alter table claims add constraint claims_debate_fk foreign key (debate_id) references debates(id) on delete cascade;
create table if not exists debate_messages (
  id uuid primary key default gen_random_uuid(),
  debate_id uuid not null references debates(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  agent text not null check (agent in ('bull','bear','neutral','judge')),
  round int not null, text text not null, claim_ids uuid[] not null default '{}',
  verified_ratio numeric(4,3), created_at timestamptz not null default now()
);
create index if not exists idx_dmsg on debate_messages(debate_id, round);

-- ===== forecasts (global, shared) =====
create table if not exists forecasts (
  id uuid primary key default gen_random_uuid(),
  ticker text not null, kind text not null check (kind in ('live','backtest')),
  horizon_days int not null default 20,
  probability numeric(5,4) not null check (probability between 0.05 and 0.95),
  baseline_probability numeric(5,4) not null, llm_adjustment_pp numeric(4,1) not null default 0
    check (llm_adjustment_pp between -10 and 10),
  adjustment_reason text, confidence text check (confidence in ('low','medium','high')),
  status text not null default 'awaiting_outcome' check (status in ('awaiting_outcome','resolved')),
  made_at timestamptz not null default now(), resolves_at timestamptz not null
);
create index if not exists idx_fc_ticker on forecasts(ticker, made_at desc);
create index if not exists idx_fc_due on forecasts(status, resolves_at);
create table if not exists forecast_outcomes (
  forecast_id uuid primary key references forecasts(id) on delete cascade,
  stock_return numeric(8,4), index_return numeric(8,4),
  outperformed boolean not null, brier numeric(8,6), resolved_at timestamptz not null default now()
);

-- ===== safety / ops =====
create table if not exists flagged_items (
  id uuid primary key default gen_random_uuid(),
  user_id uuid references auth.users(id) on delete cascade,
  kind text not null check (kind in ('prompt_injection','fake_claim','coordinated_hype','malicious_doc')),
  source text, removed_text text, reason text, severity text default 'medium',
  created_at timestamptz not null default now()
);
create table if not exists shock_events (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  input_type text, input_text text,
  classification text check (classification in ('real_macro','unverified_claim','poisoned_document','scenario')),
  verification jsonb, before_state jsonb, after_state jsonb, explanation text,
  state_changed boolean not null default false, created_at timestamptz not null default now()
);
create table if not exists ai_activity_log (
  id uuid primary key default gen_random_uuid(),
  user_id uuid references auth.users(id) on delete set null,
  request_id text, agent text, action text, model text,
  tokens_in int, tokens_out int, latency_ms int, cache_hit boolean default false,
  status text default 'ok', summary text, created_at timestamptz not null default now()
);
create index if not exists idx_activity on ai_activity_log(created_at desc);

-- trigger (after portfolios exists)
drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created after insert on auth.users for each row execute function handle_new_user();

-- ===== RLS =====
do $$ declare t text; begin
  foreach t in array array['profiles','company_aliases','glossary_cache','llm_cache','watchlist','portfolios','holdings',
    'paper_trades','research_reports','evidence','claims','debates','debate_messages','forecasts','forecast_outcomes',
    'flagged_items','shock_events','ai_activity_log'] loop
    execute format('alter table %I enable row level security', t);
  end loop; end $$;

-- owner-only (select/insert/update/delete) on user tables
do $$ declare t text; begin
  foreach t in array array['watchlist','portfolios','holdings','paper_trades','research_reports','evidence','claims',
    'debates','debate_messages','shock_events'] loop
    execute format('drop policy if exists "%1$s_owner" on %1$I', t);
    execute format('create policy "%1$s_owner" on %1$I for all using (auth.uid() = user_id) with check (auth.uid() = user_id)', t);
  end loop; end $$;

drop policy if exists profiles_owner on profiles;
create policy profiles_owner on profiles for all using (auth.uid() = id) with check (auth.uid() = id);
-- read-only shared tables for signed-in users (writes via service role only)
drop policy if exists aliases_read on company_aliases; create policy aliases_read on company_aliases for select to authenticated using (true);
drop policy if exists glossary_read on glossary_cache; create policy glossary_read on glossary_cache for select to authenticated using (true);
drop policy if exists forecasts_read on forecasts; create policy forecasts_read on forecasts for select to authenticated using (true);
drop policy if exists outcomes_read on forecast_outcomes; create policy outcomes_read on forecast_outcomes for select to authenticated using (true);
-- own rows readable (writes via service role)
drop policy if exists flagged_read on flagged_items; create policy flagged_read on flagged_items for select using (auth.uid() = user_id);
drop policy if exists activity_read on ai_activity_log; create policy activity_read on ai_activity_log for select using (auth.uid() = user_id);
-- llm_cache: RLS on, no policies => service role only

-- ===== seed (all 50 NIFTY 50 constituents verified against yfinance) =====
insert into company_aliases (ticker,name,sector,alias_code) values
 ('RELIANCE.NS','Reliance Industries','Energy','Company A01'),
 ('TCS.NS','Tata Consultancy Services','IT','Company A02'),
 ('HDFCBANK.NS','HDFC Bank','Financials','Company A03'),
 ('INFY.NS','Infosys','IT','Company A04'),
 ('ICICIBANK.NS','ICICI Bank','Financials','Company A05'),
 ('HINDUNILVR.NS','Hindustan Unilever','FMCG','Company A06'),
 ('ITC.NS','ITC','FMCG','Company A07'),
 ('SBIN.NS','State Bank of India','Financials','Company A08'),
 ('BHARTIARTL.NS','Bharti Airtel','Telecom','Company A09'),
 ('LT.NS','Larsen & Toubro','Industrials','Company A10'),
 ('KOTAKBANK.NS','Kotak Mahindra Bank','Financials','Company A11'),
 ('AXISBANK.NS','Axis Bank','Financials','Company A12'),
 ('SUNPHARMA.NS','Sun Pharma','Healthcare','Company A13'),
 ('MARUTI.NS','Maruti Suzuki','Auto','Company A14'),
 ('ASIANPAINT.NS','Asian Paints','Consumer Discretionary','Company A15'),
 ('TATASTEEL.NS','Tata Steel','Metals','Company A16'),
 ('WIPRO.NS','Wipro','IT','Company A17'),
 ('TRENT.NS','Trent Limited','Consumer Discretionary','Company A18'),
 ('TITAN.NS','Titan Company','Consumer Discretionary','Company A19'),
 ('ONGC.NS','Oil & Natural Gas Corp','Energy','Company A20'),
 ('BAJFINANCE.NS','Bajaj Finance','Financials','Company A21'),
 ('BAJAJFINSV.NS','Bajaj Finserv','Financials','Company A22'),
 ('HCLTECH.NS','HCL Technologies','IT','Company A23'),
 ('NTPC.NS','NTPC','Utilities','Company A24'),
 ('POWERGRID.NS','Power Grid Corp','Utilities','Company A25'),
 ('M&M.NS','Mahindra & Mahindra','Auto','Company A26'),
 ('TMPV.NS','Tata Motors Passenger Vehicles','Auto','Company A27'),
 ('ULTRACEMCO.NS','UltraTech Cement','Materials','Company A28'),
 ('NESTLEIND.NS','Nestle India','FMCG','Company A29'),
 ('TECHM.NS','Tech Mahindra','IT','Company A30'),
 ('JSWSTEEL.NS','JSW Steel','Metals','Company A31'),
 ('HINDALCO.NS','Hindalco Industries','Metals','Company A32'),
 ('ADANIPORTS.NS','Adani Ports','Industrials','Company A33'),
 ('ADANIENT.NS','Adani Enterprises','Industrials','Company A34'),
 ('COALINDIA.NS','Coal India','Energy','Company A35'),
 ('BAJAJ-AUTO.NS','Bajaj Auto','Auto','Company A36'),
 ('EICHERMOT.NS','Eicher Motors','Auto','Company A37'),
 ('CIPLA.NS','Cipla','Healthcare','Company A38'),
 ('DRREDDY.NS','Dr. Reddy''s Laboratories','Healthcare','Company A39'),
 ('APOLLOHOSP.NS','Apollo Hospitals','Healthcare','Company A40'),
 ('GRASIM.NS','Grasim Industries','Materials','Company A41'),
 ('HEROMOTOCO.NS','Hero MotoCorp','Auto','Company A42'),
 ('INDUSINDBK.NS','IndusInd Bank','Financials','Company A43'),
 ('SHRIRAMFIN.NS','Shriram Finance','Financials','Company A44'),
 ('SBILIFE.NS','SBI Life Insurance','Financials','Company A45'),
 ('HDFCLIFE.NS','HDFC Life Insurance','Financials','Company A46'),
 ('TATACONSUM.NS','Tata Consumer Products','FMCG','Company A47'),
 ('BEL.NS','Bharat Electronics','Industrials','Company A48'),
 ('ETERNAL.NS','Eternal (Zomato)','Consumer Discretionary','Company A49'),
 ('JIOFIN.NS','Jio Financial Services','Financials','Company A50')
on conflict (ticker) do nothing;
insert into glossary_cache (term,lang,definition) values
 ('P/E ratio','en','Price divided by yearly profit per share. Higher can mean the market expects growth, or that the stock is expensive.'),
 ('Drawdown','en','How far your portfolio has fallen from its highest value.'),
 ('Beta','en','How strongly a stock moves compared with the market. Above 1 means it swings more.')
on conflict do nothing;
