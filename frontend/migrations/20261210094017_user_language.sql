-- FR-WEB-10: the language each person uses Tiragn in (English or Amharic). Text messages, emails
-- and in-app notifications to that person are written in it. Additive only.
alter table public.users
  add column language text not null default 'en',
  add constraint users_language_check check (language in ('en', 'am'));
