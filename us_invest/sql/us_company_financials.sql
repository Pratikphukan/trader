-- Annual SEC facts, separate from daily indicator history.
create table if not exists us_company_financials (
    cik text not null,
    fiscal_start date not null,
    fiscal_end date not null,
    symbol text not null,
    company_name text not null,
    sector text not null,
    currency text not null check (currency = 'USD'),
    revenue numeric,
    net_income numeric,
    operating_cash_flow numeric,
    capex numeric check (capex is null or capex >= 0),
    provenance jsonb not null default '{}'::jsonb,
    universe_version text not null,
    collected_at timestamptz not null default now(),
    primary key (cik, fiscal_end),
    check (fiscal_start <= fiscal_end)
);
alter table us_company_financials enable row level security;
alter table us_company_financials
    add column if not exists sector_metrics jsonb not null default '{}'::jsonb;
