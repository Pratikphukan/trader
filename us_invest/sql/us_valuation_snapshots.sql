create table if not exists us_valuation_snapshots (
    symbol text primary key,
    observed_on date not null,
    forward_pe numeric,
    trailing_pe numeric,
    trailing_observed_on date,
    source text not null,
    collected_at timestamptz not null default now()
);
alter table us_valuation_snapshots add column if not exists trailing_pe numeric;
alter table us_valuation_snapshots add column if not exists trailing_observed_on date;
alter table us_valuation_snapshots enable row level security;
