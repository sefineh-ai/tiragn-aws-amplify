-- FR-VER-02 / FR-VER-04: an administrator can decline one license (for example a renewal whose
-- scan does not match) without verifying it and without removing the radiologist's access that
-- rests on another, already verified license. A declined license never counts and leaves the
-- review list.
alter table public.licenses
  add column declined_at timestamptz,
  add column declined_reason text;
