/** All timestamps are stored in UTC and shown in each user's own time zone. */
import { locale } from './i18n'
export function fmtTime(iso: string | null | undefined, tz: string, opts: Intl.DateTimeFormatOptions = {}) {
  if (!iso) return '—'
  try {
    return new Intl.DateTimeFormat(locale(), { dateStyle: 'medium', timeStyle: 'short', timeZone: tz, ...opts }).format(new Date(iso))
  } catch {
    return new Date(iso).toLocaleString()
  }
}

export function fmtMinutes(m: number | null | undefined) {
  if (m == null) return '—'
  if (m < 60) return `${Math.round(m)} min`
  const h = Math.floor(m / 60)
  const r = Math.round(m % 60)
  return r ? `${h} h ${r} min` : `${h} h`
}

/** True when a license's expiry date (YYYY-MM-DD) is before today. */
export function isExpired(expiresOn: string | null | undefined) {
  return !!expiresOn && expiresOn < new Date().toISOString().slice(0, 10)
}

/** A share as a whole percentage ("100%"), or a dash when there is nothing to count. */
export function fmtShare(part: number | null | undefined, whole: number | null | undefined) {
  return whole ? `${Math.round((100 * (part ?? 0)) / whole)}%` : '—'
}

export function fmtBytes(n: number) {
  if (n < 1024) return `${n} B`
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(0)} KB`
  if (n < 1024 ** 3) return `${(n / 1024 ** 2).toFixed(1)} MB`
  return `${(n / 1024 ** 3).toFixed(2)} GB`
}

export const STATUS_LABEL: Record<string, string> = {
  draft: 'Draft', submitted: 'Submitted', ingesting: 'Processing images', ingest_failed: 'Upload needs attention',
  queued: 'Waiting for our radiologists', claimed: 'Claimed by our radiologist', in_review: 'Being reported',
  reported: 'Report ready', amended: 'Report amended', cancelled: 'Cancelled',
}

export const browserTz = () => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
