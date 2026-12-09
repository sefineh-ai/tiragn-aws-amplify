-- daily upload limit per person
-- FR-SEC-09: each person may upload at most 1 GB in any 24 hours (images, documents and message
-- attachments together). Admins can change it in Settings. Adds a row and an index; removes nothing.
insert into public.settings (key, value)
values ('max_daily_upload_bytes_per_user', '1073741824')
on conflict (key) do nothing;

-- The check sums one person's uploads from the last 24 hours.
create index case_files_uploaded_by_created_at_idx on public.case_files (uploaded_by, created_at);
