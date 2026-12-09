-- create users
-- SRS v1.1 section 5 (users), FR-AUTH-01, FR-AUTH-07, FR-AUTH-08, FR-SEC-01.
-- One row per account, created by first-sign-in onboarding (POST /me/onboarding) through
-- the API. Roles live here because Amplify sign-in JWTs carry no custom claims.

-- Helpers the Data API must not serve live in their own schema.
create schema if not exists private;

create or replace function private.set_updated_at() returns trigger
  language plpgsql
  set search_path = ''
as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

create table public.users (
  id            uuid primary key default gen_random_uuid(),
  -- The Amplify sign-in user id (JWT "sub"). Restrict, not cascade: clinical records
  -- (cases, reports, audit) will reference this row, so accounts are suspended, not deleted.
  auth_user_id  text not null unique references auth."user"(id) on delete restrict,
  email         text not null,
  phone         text,
  full_name     text not null,
  role          text not null check (role in ('patient', 'physician', 'radiologist', 'admin')),
  status        text not null default 'active' check (status in ('active', 'suspended')),
  -- IANA zone name, e.g. 'Africa/Addis_Ababa'; validated by the API (FR-AUTH-07).
  timezone      text not null default 'UTC',
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now(),
  constraint users_phone_e164 check (phone is null or phone ~ '^\+[1-9][0-9]{7,14}$'),
  constraint users_full_name_not_blank check (length(btrim(full_name)) > 0)
);

create unique index users_email_lower_key on public.users (lower(email));
create index users_role_idx on public.users (role) where status = 'active';

create trigger users_set_updated_at
  before update on public.users
  for each row execute function private.set_updated_at();

alter table public.users enable row level security;

-- A signed-in user may read only their own row (the frontend shows name, role, time zone).
-- No insert/update/delete for browser roles: onboarding, profile edits and role changes go
-- through the API, which enforces that "admin" is never self-selected (FR-AUTH-08).
create policy "users_select_own" on public.users for select
  to authenticated using ((select auth.uid()) = auth_user_id);

grant select on public.users to authenticated;
