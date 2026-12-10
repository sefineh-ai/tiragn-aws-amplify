-- FR-WEB-11: machine translations between Amharic and English (Amazon Translate), stored beside
-- the original text and never replacing it. One row per translated field: a case's clinical
-- history or question, a message, a report section or an addendum. Signed reports keep their
-- English text and fingerprint; a translation is a reading aid and is not part of the signature.
-- Same access rule as every table: row level security on, no grants to anon/authenticated; the
-- API reads it as the table owner after its per-case access check (FR-SEC-01).
create table public.translations (
  id           uuid primary key default gen_random_uuid(),
  case_id      uuid not null references public.cases(id) on delete restrict,
  source_type  text not null check (source_type in ('case', 'message', 'report', 'addendum')),
  source_id    uuid not null,
  field        text not null check (length(field) between 1 and 64),
  source_hash  text not null,                         -- SHA-256 of the original text it was made from
  target_lang  text not null check (target_lang in ('en', 'am')),
  text         text not null,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  unique (source_type, source_id, field, target_lang)
);
create index translations_case_idx on public.translations (case_id);
alter table public.translations enable row level security;
