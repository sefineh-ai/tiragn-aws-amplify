create index addenda_radiologist_idx on public.addenda (radiologist_id);
create index case_files_uploaded_by_idx on public.case_files (uploaded_by);
create index case_status_history_actor_idx on public.case_status_history (actor_id);
create index messages_attachment_idx on public.messages (attachment_file_id) where attachment_file_id is not null;
create index messages_sender_idx on public.messages (sender_id);
create index notifications_case_idx on public.notifications (case_id) where case_id is not null;
create index radiologist_profiles_verified_by_idx on public.radiologist_profiles (verified_by);
create index reports_radiologist_idx on public.reports (radiologist_id);
create index reports_template_idx on public.reports (template_id);