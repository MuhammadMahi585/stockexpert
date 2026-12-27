-- Each person's own budget for the 3-month buying plan. The "own row" rule of 0002 protects it.
alter table public.profiles add column buying_plan jsonb not null default '{}'
    check (jsonb_typeof(buying_plan) = 'object' and pg_column_size(buying_plan) < 500);
grant update (buying_plan) on public.profiles to authenticated;
