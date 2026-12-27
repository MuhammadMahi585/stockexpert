-- What the website needs when it runs on a server without files of its own.

-- One row: the finished share pages and how the last price update went. Signed-in people read it.
create table public.share_page (
    only_row boolean primary key default true check (only_row),
    html text not null default '',
    built_at timestamptz,
    status jsonb not null default '{}'
);
alter table public.share_page enable row level security;
revoke all on public.share_page from anon, authenticated;
grant select on public.share_page to authenticated;
create policy signed_in_read on public.share_page for select to authenticated using (true);

-- What was read in the broker's emails, so that each email is opened only once.
create table public.mail_files (
    id uuid primary key references public.profiles on delete cascade,
    files jsonb not null check (jsonb_typeof(files) = 'object' and pg_column_size(files) < 1000000)
);
alter table public.mail_files enable row level security;
revoke all on public.mail_files from anon, authenticated;
grant select, insert, update on public.mail_files to authenticated;
create policy own_mail on public.mail_files for all to authenticated
    using ((select auth.uid()) = id) with check ((select auth.uid()) = id);

-- The Shariah list, so that GitHub can build the pages too.
alter table public.price_updates add column shariah jsonb;
