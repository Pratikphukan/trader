create table if not exists us_valuation_snapshots (
    symbol text primary key,
    observed_on date not null,
    forward_pe numeric,
    source text not null,
    collected_at timestamptz not null default now()
);
alter table us_valuation_snapshots enable row level security;
