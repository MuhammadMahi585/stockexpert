-- Separate users. Only invited emails can get an account, and each person sees only their own row.

create table invited_emails (
    email text primary key check (email = lower(trim(email)) and email like '_%@_%')
);
alter table invited_emails enable row level security;

create table profiles (
    id uuid primary key references auth.users on delete cascade,
    display_name text not null default '' check (char_length(display_name) <= 40),
    created_at timestamptz not null default now()
);
alter table profiles enable row level security;
create policy own_profile_read on profiles for select to authenticated
    using ((select auth.uid()) = id);
create policy own_profile_change on profiles for update to authenticated
    using ((select auth.uid()) = id) with check ((select auth.uid()) = id);
revoke all on profiles, invited_emails from anon, authenticated;
grant select, update (display_name) on profiles to authenticated;

-- Runs inside the sign-up itself, so calling Supabase directly cannot go around it.
create function new_user() returns trigger
    language plpgsql security definer set search_path = '' as $$
begin
    if not exists (select 1 from public.invited_emails where email = lower(trim(new.email))) then
        raise exception 'this account cannot be made';
    end if;
    insert into public.profiles (id) values (new.id);
    return new;
end $$;
revoke execute on function new_user() from public, anon, authenticated;
create trigger new_user after insert on auth.users for each row execute function new_user();
revoke execute on function refuse_change() from public, anon, authenticated;
