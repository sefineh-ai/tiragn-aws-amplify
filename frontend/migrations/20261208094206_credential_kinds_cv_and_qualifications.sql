-- FR-VER-01 / FR-VER-02: a radiologist submits a CV and may add qualifications (a degree, a
-- specialty certificate, an MSc or a PhD) next to their practising license. Only a verified,
-- unexpired practising license gives access; the CV is required for approval; qualifications
-- support the administrator's decision and need no expiry date.
alter table public.licenses
  add column kind text not null default 'license',
  add column title text,
  add constraint licenses_kind_check check (kind in ('license', 'qualification', 'cv'));

alter table public.licenses
  alter column license_number drop not null,
  alter column issuing_authority drop not null,
  alter column country drop not null,
  alter column expires_on drop not null;

-- A practising license still needs every field; a qualification needs its title and institution.
alter table public.licenses
  add constraint licenses_fields_check check (
    (kind = 'license' and license_number is not null and issuing_authority is not null
       and country is not null and expires_on is not null)
    or (kind = 'qualification' and title is not null and issuing_authority is not null)
    or kind = 'cv'
  );

create index licenses_radiologist_kind_idx on public.licenses (radiologist_id, kind);
