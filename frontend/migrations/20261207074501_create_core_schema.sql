-- create core schema
-- SRS v1.1 section 5 (data model). Every table: UUID key, created_at/updated_at in UTC,
-- row level security ON and NO grants to anon/authenticated: the browser reaches these
-- tables only through the FastAPI API, which enforces the per-case access rule
-- (FR-SEC-01, FR-SEC-02). The API connects as the table owner through the Amplify relay.

-- ---------------------------------------------------------------- radiologists (FR-VER, FR-SHF)
create table public.radiologist_profiles (
  user_id              uuid primary key references public.users(id) on delete restrict,
  country              text not null check (country in ('ET', 'US')),
  subspecialties       text[] not null default '{}',
  modalities           text[] not null default '{}',
  verification_status  text not null default 'pending'
                       check (verification_status in ('pending', 'approved', 'rejected', 'expired')),
  verified_by          uuid references public.users(id),
  verified_at          timestamptz,
  rejection_reason     text,
  available_now        boolean,           -- null = follow the schedule; true/false = override (FR-SHF-03)
  escalation_opt_in    boolean not null default false,  -- off-duty alerts (FR-SHF-04)
  created_at           timestamptz not null default now(),
  updated_at           timestamptz not null default now()
);

create table public.licenses (
  id                  uuid primary key default gen_random_uuid(),
  radiologist_id      uuid not null references public.users(id) on delete restrict,
  license_number      text not null,
  issuing_authority   text not null,
  country             text not null,
  expires_on          date not null,
  document_s3_key     text,
  expiry_notified_at  timestamptz,       -- 30-day warning sent (FR-VER-04)
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now()
);
create index licenses_radiologist_idx on public.licenses (radiologist_id);

create table public.availability_windows (
  id              uuid primary key default gen_random_uuid(),
  radiologist_id  uuid not null references public.users(id) on delete restrict,
  weekday         smallint not null check (weekday between 0 and 6),  -- 0 = Monday (ISO)
  start_local     time not null,
  end_local       time not null,        -- end <= start means the window crosses midnight
  timezone        text not null,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  constraint availability_not_empty check (start_local <> end_local)
);
create index availability_radiologist_idx on public.availability_windows (radiologist_id);

create table public.unavailable_dates (
  id              uuid primary key default gen_random_uuid(),
  radiologist_id  uuid not null references public.users(id) on delete restrict,
  date_from       date not null,
  date_to         date not null,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  constraint unavailable_range check (date_from <= date_to)
);
create index unavailable_radiologist_idx on public.unavailable_dates (radiologist_id);

-- ---------------------------------------------------------------- cases (FR-SUB, FR-DCM)
create sequence public.case_number_seq;

create table public.cases (
  id                      uuid primary key default gen_random_uuid(),
  case_number             text not null unique
                          default 'TRG-' || lpad(nextval('public.case_number_seq')::text, 6, '0'),
  submitter_id            uuid not null references public.users(id) on delete restrict,
  referring_physician_id  uuid references public.users(id) on delete restrict,
  patient_name            text not null,
  patient_sex             text not null check (patient_sex in ('F', 'M', 'O', 'U')),
  patient_dob             date,
  modality                text not null check (modality in ('CR', 'DX', 'CT', 'MR', 'US', 'MG', 'OT')),
  body_part               text not null,
  subspecialty            text,
  clinical_history        text not null default '',
  clinical_question       text not null default '',
  priority                text not null check (priority in ('emergency', 'urgent', 'routine')),
  status                  text not null default 'draft'
                          check (status in ('draft', 'submitted', 'ingesting', 'ingest_failed', 'queued',
                                            'claimed', 'in_review', 'reported', 'amended', 'cancelled')),
  target_due_at           timestamptz,
  submitted_at            timestamptz,
  queued_at               timestamptz,
  first_claimed_at        timestamptz,
  reported_at             timestamptz,
  cancelled_at            timestamptz,
  created_at              timestamptz not null default now(),
  updated_at              timestamptz not null default now()
);
create index cases_submitter_idx on public.cases (submitter_id, created_at desc);
create index cases_physician_idx on public.cases (referring_physician_id) where referring_physician_id is not null;
create index cases_queue_idx on public.cases (priority, queued_at) where status = 'queued';
create index cases_status_idx on public.cases (status, created_at desc);
create index cases_reported_idx on public.cases (reported_at) where reported_at is not null;

create table public.case_status_history (
  id           uuid primary key default gen_random_uuid(),
  case_id      uuid not null references public.cases(id) on delete restrict,
  from_status  text,
  to_status    text not null,
  actor_id     uuid references public.users(id),
  reason       text,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now()
);
create index case_status_history_case_idx on public.case_status_history (case_id, created_at);

create table public.case_studies (
  id                  uuid primary key default gen_random_uuid(),
  case_id             uuid not null references public.cases(id) on delete restrict,
  datastore_id        text,
  image_set_id        text,
  study_instance_uid  text not null,
  series_count        integer not null default 0,
  instance_count      integer not null default 0,
  ingest_status       text not null default 'pending'
                      check (ingest_status in ('pending', 'importing', 'imported', 'failed')),
  ingest_error        text,
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now(),
  constraint case_studies_case_study_key unique (case_id, study_instance_uid)
);
create index case_studies_study_uid_idx on public.case_studies (study_instance_uid);

create table public.case_files (
  id                uuid primary key default gen_random_uuid(),
  case_id           uuid not null references public.cases(id) on delete restrict,
  kind              text not null check (kind in ('dicom_upload', 'image', 'document', 'message_attachment')),
  s3_key            text not null unique,
  s3_upload_id      text,                -- multipart upload id while uploading
  upload_status     text not null default 'uploading'
                    check (upload_status in ('uploading', 'uploaded', 'ingested', 'rejected')),
  rejection_reason  text,
  file_name         text not null,
  mime_type         text not null,
  size_bytes        bigint not null check (size_bytes >= 0),
  sha256            text,
  uploaded_by       uuid not null references public.users(id),
  created_at        timestamptz not null default now(),
  updated_at        timestamptz not null default now()
);
create index case_files_case_idx on public.case_files (case_id);

-- ---------------------------------------------------------------- claims (FR-CLM)
create table public.claims (
  id              uuid primary key default gen_random_uuid(),
  case_id         uuid not null references public.cases(id) on delete restrict,
  radiologist_id  uuid not null references public.users(id) on delete restrict,
  claimed_at      timestamptz not null default now(),
  expires_at      timestamptz not null,
  released_at     timestamptz,
  release_reason  text,
  active          boolean not null default true,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now()
);
-- FR-CLM-01 / AC-03: at most one active claim per case, enforced by the database.
create unique index claims_one_active_per_case on public.claims (case_id) where active;
create index claims_radiologist_active_idx on public.claims (radiologist_id) where active;

-- ---------------------------------------------------------------- reports (FR-RPT)
create table public.report_templates (
  id          uuid primary key default gen_random_uuid(),
  name        text not null unique,
  modality    text not null,
  body_part   text not null,
  sections    jsonb not null,
  active      boolean not null default true,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);

create table public.reports (
  id                uuid primary key default gen_random_uuid(),
  case_id           uuid not null unique references public.cases(id) on delete restrict,
  radiologist_id    uuid not null references public.users(id) on delete restrict,
  template_id       uuid references public.report_templates(id),
  sections          jsonb not null default '{}',
  critical_finding  boolean not null default false,
  status            text not null default 'draft' check (status in ('draft', 'signed')),
  signed_at         timestamptz,
  content_sha256    text,
  pdf_s3_key        text,
  created_at        timestamptz not null default now(),
  updated_at        timestamptz not null default now()
);

create table public.addenda (
  id              uuid primary key default gen_random_uuid(),
  report_id       uuid not null references public.reports(id) on delete restrict,
  radiologist_id  uuid not null references public.users(id) on delete restrict,
  text            text not null check (length(btrim(text)) > 0),
  signed_at       timestamptz not null default now(),
  content_sha256  text not null,
  pdf_s3_key      text,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now()
);
create index addenda_report_idx on public.addenda (report_id);

-- A signed report is locked (FR-RPT-05, FR-RPT-07): no change to its content once signed.
create or replace function private.lock_signed_report() returns trigger
  language plpgsql
  set search_path = ''
as $$
begin
  if old.status = 'signed' and (
       new.sections is distinct from old.sections
    or new.critical_finding is distinct from old.critical_finding
    or new.status is distinct from old.status
    or new.signed_at is distinct from old.signed_at
    or new.content_sha256 is distinct from old.content_sha256
    or new.radiologist_id is distinct from old.radiologist_id) then
    raise exception 'signed report % is locked', old.id using errcode = 'P0001';
  end if;
  return new;
end;
$$;
create trigger reports_lock_signed before update on public.reports
  for each row execute function private.lock_signed_report();

-- ---------------------------------------------------------------- messages (FR-MSG)
create table public.messages (
  id                  uuid primary key default gen_random_uuid(),
  case_id             uuid not null references public.cases(id) on delete restrict,
  sender_id           uuid not null references public.users(id) on delete restrict,
  body                text not null check (length(btrim(body)) > 0),
  attachment_file_id  uuid references public.case_files(id),
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now()
);
create index messages_case_idx on public.messages (case_id, created_at);

-- ---------------------------------------------------------------- notifications (FR-NTF)
create table public.notifications (
  id                   uuid primary key default gen_random_uuid(),
  user_id              uuid not null references public.users(id) on delete restrict,
  case_id              uuid references public.cases(id) on delete restrict,
  channel              text not null check (channel in ('email', 'sms', 'in_app')),
  type                 text not null,
  title                text not null default '',
  body                 text not null default '',
  status               text not null default 'queued' check (status in ('queued', 'sent', 'failed')),
  error                text,
  provider_message_id  text,
  idempotency_key      text unique,     -- SQS consumers are idempotent (CLAUDE.md)
  sent_at              timestamptz,
  read_at              timestamptz,
  created_at           timestamptz not null default now(),
  updated_at           timestamptz not null default now()
);
create index notifications_user_idx on public.notifications (user_id, created_at desc);

create table public.notification_preferences (
  user_id     uuid not null references public.users(id) on delete restrict,
  type        text not null,
  channels    text[] not null,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now(),
  primary key (user_id, type)
);

-- ---------------------------------------------------------------- escalation, settings
create table public.escalations (
  id                 uuid primary key default gen_random_uuid(),
  case_id            uuid not null references public.cases(id) on delete restrict,
  level              smallint not null default 1,
  triggered_at       timestamptz not null default now(),
  notified_user_ids  uuid[] not null default '{}',
  created_at         timestamptz not null default now(),
  updated_at         timestamptz not null default now(),
  constraint escalations_case_level_key unique (case_id, level)
);

create table public.settings (
  key         text primary key,
  value       jsonb not null,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);

-- ---------------------------------------------------------------- realtime connections (6.9)
create table public.ws_connections (
  connection_id  text primary key,
  user_id        uuid not null references public.users(id) on delete restrict,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now()
);
create index ws_connections_user_idx on public.ws_connections (user_id);

-- ---------------------------------------------------------------- audit (FR-AUD)
create table public.audit_logs (
  id           uuid primary key default gen_random_uuid(),
  actor_id     uuid references public.users(id),
  action       text not null,
  case_id      uuid references public.cases(id),
  target_type  text,
  target_id    text,
  ip_address   text,
  user_agent   text,
  details      jsonb not null default '{}',
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now()
);
create index audit_logs_created_idx on public.audit_logs (created_at desc);
create index audit_logs_actor_idx on public.audit_logs (actor_id, created_at desc);
create index audit_logs_case_idx on public.audit_logs (case_id, created_at desc) where case_id is not null;
create index audit_logs_action_idx on public.audit_logs (action, created_at desc);

-- FR-AUD-02: append-only for everyone, the table owner included.
create or replace function private.audit_logs_append_only() returns trigger
  language plpgsql
  set search_path = ''
as $$
begin
  raise exception 'audit_logs is append-only' using errcode = 'P0001';
end;
$$;
create trigger audit_logs_no_update before update or delete on public.audit_logs
  for each row execute function private.audit_logs_append_only();
create trigger audit_logs_no_truncate before truncate on public.audit_logs
  for each statement execute function private.audit_logs_append_only();

-- ---------------------------------------------------------------- updated_at triggers
do $$
declare t text;
begin
  foreach t in array array['radiologist_profiles', 'licenses', 'availability_windows', 'unavailable_dates',
    'cases', 'case_status_history', 'case_studies', 'case_files', 'claims', 'report_templates', 'reports',
    'addenda', 'messages', 'notifications', 'notification_preferences', 'escalations', 'settings',
    'ws_connections']
  loop
    execute format('create trigger %I before update on public.%I for each row execute function private.set_updated_at()',
                   t || '_set_updated_at', t);
  end loop;
end;
$$;

-- ---------------------------------------------------------------- row level security
-- Deny by default: RLS on, no policies, no grants to anon/authenticated.
alter table public.radiologist_profiles      enable row level security;
alter table public.licenses                  enable row level security;
alter table public.availability_windows      enable row level security;
alter table public.unavailable_dates         enable row level security;
alter table public.cases                     enable row level security;
alter table public.case_status_history       enable row level security;
alter table public.case_studies              enable row level security;
alter table public.case_files                enable row level security;
alter table public.claims                    enable row level security;
alter table public.report_templates          enable row level security;
alter table public.reports                   enable row level security;
alter table public.addenda                   enable row level security;
alter table public.messages                  enable row level security;
alter table public.notifications             enable row level security;
alter table public.notification_preferences  enable row level security;
alter table public.escalations               enable row level security;
alter table public.settings                  enable row level security;
alter table public.ws_connections            enable row level security;
alter table public.audit_logs                enable row level security;

-- ---------------------------------------------------------------- reference data
-- Defaults from the SRS; administrators change them through /admin/settings (FR-ADM-05).
insert into public.settings (key, value) values
  ('target_turnaround_minutes', '{"emergency": 60, "urgent": 240, "routine": 1440}'),       -- FR-SHF-05
  ('claim_timeout_minutes',     '{"emergency": 30, "urgent": 60, "routine": 60}'),          -- FR-CLM-04
  ('escalation_after_minutes',  '{"emergency": 10, "urgent": 30}'),                         -- FR-SHF-04
  ('max_open_claims',           '3'),                                                       -- FR-CLM-05
  ('message_thread_open_days',  '30'),                                                      -- FR-MSG-03
  ('max_case_upload_bytes',     '2147483648'),                                              -- FR-SEC-09
  ('deidentify_on_ingest',      'true'),                                                    -- FR-DCM-07, FR-SEC-13
  ('facility',                  '{"name": "Tiragn Teleradiology", "address": "Addis Ababa, Ethiopia"}');

-- FR-RPT-01/02: standard sections; one template per common study.
insert into public.report_templates (name, modality, body_part, sections) values
  ('Chest X-ray', 'CR', 'CHEST', '[
     {"key": "clinical_information", "title": "Clinical information", "default": ""},
     {"key": "technique", "title": "Technique", "default": "PA and lateral views of the chest."},
     {"key": "comparison", "title": "Comparison", "default": "None available."},
     {"key": "findings", "title": "Findings", "default": "Lungs: \nPleura: \nHeart and mediastinum: \nBones and soft tissues: "},
     {"key": "impression", "title": "Impression", "default": ""},
     {"key": "recommendations", "title": "Recommendations", "default": ""}]'),
  ('CT Brain', 'CT', 'HEAD', '[
     {"key": "clinical_information", "title": "Clinical information", "default": ""},
     {"key": "technique", "title": "Technique", "default": "Axial non-contrast CT of the brain."},
     {"key": "comparison", "title": "Comparison", "default": "None available."},
     {"key": "findings", "title": "Findings", "default": "Brain parenchyma: \nVentricles: \nExtra-axial spaces: \nSkull and sinuses: "},
     {"key": "impression", "title": "Impression", "default": ""},
     {"key": "recommendations", "title": "Recommendations", "default": ""}]'),
  ('Abdominal ultrasound', 'US', 'ABDOMEN', '[
     {"key": "clinical_information", "title": "Clinical information", "default": ""},
     {"key": "technique", "title": "Technique", "default": "Real-time grey-scale ultrasound of the abdomen."},
     {"key": "comparison", "title": "Comparison", "default": "None available."},
     {"key": "findings", "title": "Findings", "default": "Liver: \nGallbladder and bile ducts: \nPancreas: \nSpleen: \nKidneys: "},
     {"key": "impression", "title": "Impression", "default": ""},
     {"key": "recommendations", "title": "Recommendations", "default": ""}]'),
  ('General', 'OT', 'ANY', '[
     {"key": "clinical_information", "title": "Clinical information", "default": ""},
     {"key": "technique", "title": "Technique", "default": ""},
     {"key": "comparison", "title": "Comparison", "default": "None available."},
     {"key": "findings", "title": "Findings", "default": ""},
     {"key": "impression", "title": "Impression", "default": ""},
     {"key": "recommendations", "title": "Recommendations", "default": ""}]');
