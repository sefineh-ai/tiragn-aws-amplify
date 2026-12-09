-- tour cases
-- The public judge tour (no sign-in) shows only cases that carry a tour key. Tour cases use public
-- research images (TCIA LIDC-IDRI, CC BY 3.0) and are left out of the queue, escalation and the
-- dashboard metrics. Adds a nullable column and an index; changes no existing rows.
alter table public.cases add column tour_key text;
create unique index cases_tour_key_idx on public.cases (tour_key) where tour_key is not null;
