-- Each person's own shares, saved in their own row. The "own row" rule of 0002 protects it.
alter table public.profiles add column shares jsonb not null default '[]'
    check (jsonb_typeof(shares) = 'array' and pg_column_size(shares) < 20000);
grant update (shares) on public.profiles to authenticated;
