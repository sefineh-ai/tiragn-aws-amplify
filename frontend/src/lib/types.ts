export type Role = 'patient' | 'physician' | 'radiologist' | 'admin'

export interface RadiologistProfile {
  country: 'ET' | 'US'
  subspecialties: string[]
  modalities: string[]
  verification_status: 'pending' | 'approved' | 'rejected' | 'expired'
  rejection_reason: string | null
  available_now: boolean | null
  escalation_opt_in: boolean
  verified_at: string | null
}

/** FR-WEB-11: a machine translation of one field: the language it is in, and the text. */
export interface Translation { lang: 'en' | 'am'; text: string }
export type Translations = Partial<Record<string, Translation>>

export interface Me {
  id: string
  email: string
  phone: string | null
  full_name: string
  role: Role
  status: string
  timezone: string
  /** FR-WEB-10: 'en' or 'am'; notifications are sent in it. */
  language: string
  created_at: string
  radiologist: RadiologistProfile | null
  /** A shared account: its password, two-factor sign-in and profile cannot be changed. */
  shared: boolean
}

export interface CaseSummary {
  id: string
  case_number: string
  patient_name: string
  modality: string
  body_part: string
  priority: 'emergency' | 'urgent' | 'routine'
  status: string
  created_at: string
  submitted_at: string | null
  reported_at: string | null
  target_due_at: string | null
}

export interface CaseFile {
  id: string; kind: string; file_name: string; mime_type: string; size_bytes: number
  upload_status: string; rejection_reason: string | null; created_at: string
}
export interface CaseStudy {
  id: string; study_instance_uid: string; image_set_id: string | null; series_count: number
  instance_count: number; ingest_status: string; ingest_error: string | null
}
export interface Addendum { id: string; text: string; signed_at: string; content_sha256: string; radiologist_id: string; translations?: Translations }
export interface Report {
  id: string; case_id: string; radiologist_id: string; template_id: string | null
  sections: Record<string, string>; critical_finding: boolean; status: 'draft' | 'signed'
  signed_at: string | null; content_sha256: string | null; has_pdf: boolean; integrity_ok: boolean
  addenda: Addendum[]
  translations?: Translations
  radiologist: { name: string; country: string | null; subspecialties: string[]; verified: boolean } | null
}
export interface Claim { id: string; case_id: string; radiologist_id: string; claimed_at: string; expires_at: string; active: boolean }

export interface CaseDetail extends CaseSummary {
  patient_sex: string; patient_dob: string | null; subspecialty: string | null
  clinical_history: string; clinical_question: string; submitter_id: string
  referring_physician_id: string | null; queued_at: string | null; cancelled_at: string | null
  studies: CaseStudy[]; files: CaseFile[]
  history: { from_status: string | null; to_status: string; reason: string | null; created_at: string }[]
  my_relations: string[]; claim: Claim | null; report: Report | null
  translations?: Translations
}

export interface QueueItem {
  id: string; case_number: string; priority: CaseSummary['priority']; modality: string; body_part: string
  subspecialty: string | null; image_count: number; clinical_question: string; translations?: Translations; queued_at: string | null
  minutes_waiting: number; target_due_at: string | null; minutes_to_target: number | null
}

export interface Template { id: string; name: string; modality: string; body_part: string; sections: { key: string; title: string; default?: string }[]; active: boolean }
export interface Message { id: string; sender_id: string; sender_name: string; sender_role: string; body: string; created_at: string; attachment_file_id: string | null; attachment_name: string | null; attachment_mime: string | null; translations?: Translations }
export interface Notification { id: string; type: string; title: string; body: string; case_id: string | null; created_at: string; read_at: string | null }

export const MODALITIES = ['CR', 'DX', 'CT', 'MR', 'US', 'MG', 'OT'] as const
export const MODALITY_LABEL: Record<string, string> = {
  CR: 'X-ray (CR)', DX: 'X-ray (DX)', CT: 'CT', MR: 'MRI', US: 'Ultrasound', MG: 'Mammography', OT: 'Other',
}

/** FR-Q-01/05: one fixed list, so a case's subspecialty matches a radiologist's exactly. */
export const SUBSPECIALTIES = [
  'Chest', 'Neuroradiology', 'Musculoskeletal', 'Abdominal', 'Breast', 'Pediatric', 'Cardiac', 'Head and neck', 'Emergency',
] as const
