-- FR-VER-02 / FR-VER-04: an administrator verifies each license, not only the person.
-- Only a verified, unexpired license gives queue access, so a radiologist cannot extend their
-- own access by typing in a new expiry date.
alter table public.licenses
  add column verified_at timestamptz,
  add column verified_by uuid references public.users(id) on delete set null;

-- Licenses already approved: those submitted before their radiologist's approval.
update public.licenses l
set verified_at = coalesce(p.verified_at, now()),
    verified_by = p.verified_by
from public.radiologist_profiles p
where p.user_id = l.radiologist_id
  and p.verification_status = 'approved'
  and l.created_at <= coalesce(p.verified_at, now());

create index licenses_verified_by_idx on public.licenses (verified_by);
