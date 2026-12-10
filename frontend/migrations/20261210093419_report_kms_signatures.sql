-- FR-SEC-12 / FR-RPT-06: every signed report and addendum also carries an ECDSA signature of its
-- SHA-256 fingerprint, made with an asymmetric AWS KMS key whose private half never leaves AWS.
-- The public verification page checks it against the published public key. Additive only.
alter table public.reports
  add column kms_signature text,
  add column kms_key_id text;

alter table public.addenda
  add column kms_signature text,
  add column kms_key_id text;

-- A signature, once set, is part of the locked report: it can be added to a signed report that
-- has none yet (reports signed before this change), never changed or removed.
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
    or new.radiologist_id is distinct from old.radiologist_id
    or (old.kms_signature is not null and (
          new.kms_signature is distinct from old.kms_signature
       or new.kms_key_id is distinct from old.kms_key_id))) then
    raise exception 'signed report % is locked', old.id using errcode = 'P0001';
  end if;
  return new;
end;
$$;

create or replace function private.lock_signed_addendum_signature() returns trigger
  language plpgsql
  set search_path = ''
as $$
begin
  if new.content_sha256 is distinct from old.content_sha256
     or new.text is distinct from old.text
     or (old.kms_signature is not null and (
           new.kms_signature is distinct from old.kms_signature
        or new.kms_key_id is distinct from old.kms_key_id)) then
    raise exception 'signed addendum % is locked', old.id using errcode = 'P0001';
  end if;
  return new;
end;
$$;

create trigger addenda_lock_signed before update on public.addenda
  for each row execute function private.lock_signed_addendum_signature();
