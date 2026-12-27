-- Core tables. Only the daily job and the server use them; browser keys can read nothing.

create table securities (
    symbol text primary key,
    name text not null,
    type text not null,
    active boolean not null,
    sector text
);

create table daily_prices (
    symbol text not null references securities,
    date date not null,
    open double precision not null check (open > 0),
    high double precision not null check (high > 0),
    low double precision not null check (low > 0),
    close double precision not null check (close > 0),
    adjusted_close double precision not null check (adjusted_close > 0),
    volume bigint not null check (volume >= 0),
    primary key (symbol, date)
);
create index daily_prices_date on daily_prices (date);

create table model_versions (
    version text not null,
    horizon text not null check (horizon in ('1m', '12m')),
    settings jsonb not null,
    status text not null default 'NOT_YET_PROVEN'
        check (status in ('PASSED', 'NOT_YET_PROVEN', 'FAILED', 'LIMITED_EVIDENCE')),
    created_at timestamptz not null default now(),
    approved_at timestamptz,
    primary key (version, horizon)
);

create table ranking_runs (
    id bigint generated always as identity primary key,
    as_of date not null,
    horizon text not null,
    model_version text not null,
    late boolean not null default false, -- published after the opening it was meant for
    created_at timestamptz not null default now(),
    unique (as_of, horizon, model_version),
    foreign key (model_version, horizon) references model_versions (version, horizon)
);

create table rankings (
    run_id bigint not null references ranking_runs,
    symbol text not null references securities,
    rank integer not null,
    score double precision not null check (score between 0 and 100),
    risk text not null check (risk in ('Low', 'Medium', 'High')),
    reasons text[] not null,
    caution text not null,
    signals jsonb not null,
    primary key (run_id, symbol)
);

create table picks (
    run_id bigint not null references ranking_runs,
    symbol text not null references securities,
    rank integer not null,
    chosen_at timestamptz not null default now(),
    primary key (run_id, symbol)
);

create table pick_results (
    run_id bigint not null,
    symbol text not null,
    status text not null check (status in ('open', 'closed', 'not_bought', 'ended_early')),
    entry_date date,
    entry_price double precision,
    exit_date date,
    exit_price double precision,
    net_return double precision,
    benchmark_return double precision,
    updated_at timestamptz not null default now(),
    primary key (run_id, symbol),
    foreign key (run_id, symbol) references picks (run_id, symbol)
);

create table market_signals (
    as_of date not null,
    model_version text not null,
    level text not null check (level in ('invest', 'slow', 'wait')),
    good smallint not null check (good between 0 and 5),
    checks jsonb not null,
    primary key (as_of, model_version)
);

-- The latest state of each plan: cash, shares held and orders for the next trading day.
create table plan_states (
    model_version text not null,
    plan text not null check (plan in ('short', 'long')),
    as_of date not null,
    state jsonb not null,
    primary key (model_version, plan)
);

-- Everything each plan said to do (order) and did (trade).
create table plan_actions (
    id bigint generated always as identity primary key,
    model_version text not null,
    plan text not null check (plan in ('short', 'long')),
    date date not null,
    kind text not null check (kind in ('order', 'trade')),
    side text not null check (side in ('buy', 'sell')),
    symbol text not null references securities,
    reason text not null,
    amount double precision,
    price_limit double precision,
    stop double precision,
    price double precision,
    units double precision,
    net_return double precision,
    at text check (at in ('open', 'close'))
);
create index plan_actions_date on plan_actions (model_version, plan, date);

create table backtests (
    id bigint generated always as identity primary key,
    model_version text not null,
    horizon text not null,
    final_exam boolean not null,
    status text not null,
    summary jsonb not null,
    periods jsonb not null,
    created_at timestamptz not null default now(),
    foreign key (model_version, horizon) references model_versions (version, horizon)
);

create table job_runs (
    id bigint generated always as identity primary key,
    as_of date not null,
    started_at timestamptz not null default now(),
    finished_at timestamptz,
    status text not null default 'running',
    stock_count integer,
    problems text[] not null default '{}'
);

-- The record must stay honest: past picks and plan actions can never be changed.
create function refuse_change() returns trigger language plpgsql set search_path = '' as $$
begin
    raise exception '% cannot be changed', tg_table_name;
end $$;
create trigger picks_fixed before update or delete or truncate on picks
    for each statement execute function refuse_change();
create trigger plan_actions_fixed before update or delete or truncate on plan_actions
    for each statement execute function refuse_change();

-- Row-level security with no policies: Supabase's public keys see no rows.
alter table securities enable row level security;
alter table daily_prices enable row level security;
alter table model_versions enable row level security;
alter table ranking_runs enable row level security;
alter table rankings enable row level security;
alter table picks enable row level security;
alter table pick_results enable row level security;
alter table market_signals enable row level security;
alter table plan_states enable row level security;
alter table plan_actions enable row level security;
alter table backtests enable row level security;
alter table job_runs enable row level security;
