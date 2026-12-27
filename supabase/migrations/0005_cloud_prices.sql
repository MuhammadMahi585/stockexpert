-- Closing prices of the free plan, collected by GitHub or by the website, whichever runs first.

-- Which shares are collected: those of the KSE-100 ('index') and others that somebody owns ('own').
alter table public.securities add column followed text check (followed in ('index', 'own'));

create table public.price_events (
    symbol text not null references public.securities,
    kind text not null check (kind in ('div', 'splits')),
    date date not null,
    details jsonb not null,
    primary key (symbol, kind, date)
);

-- One row: when each share was last asked, and how many of today's requests are used.
create table public.price_updates (
    only_row boolean primary key default true check (only_row),
    state jsonb not null,
    updated_at timestamptz not null default now()
);

-- No policies: the public key and signed-in people can read nothing here.
alter table public.price_events enable row level security;
alter table public.price_updates enable row level security;
