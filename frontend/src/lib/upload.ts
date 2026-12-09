/**
 * Resumable uploads for slow connections (FR-SUB-04, NFR-04, AC-02).
 *
 * The file goes straight to S3 in 5 MiB parts with presigned URLs; the API never carries the
 * bytes. Progress is saved in localStorage by file fingerprint, so after a dropped connection,
 * a closed tab or a reload, picking the same file resumes from the parts S3 already has.
 * Each part retries with backoff; two parts upload at once to stay gentle on 1 Mbps links.
 */
import { api, post } from './api'

export type UploadKind = 'dicom_upload' | 'image' | 'document' | 'message_attachment'

interface StartOut { file_id: string; upload_id: string; part_size: number; part_count: number; parts: Record<string, string> }
interface StatusOut { file_id: string; uploaded_parts: number[]; parts: Record<string, string> }
export interface CompleteOut { file_id: string; status: 'uploaded' | 'rejected'; rejection_reason: string | null; size_bytes: number }

export interface Progress { sent: number; total: number; state: 'uploading' | 'retrying' | 'done' | 'failed' | 'paused' }

const PARALLEL = 2
const fingerprint = (caseId: string, f: File) => `tiragn-upload:${caseId}:${f.name}:${f.size}:${f.lastModified}`

export function kindFor(file: File): UploadKind {
  const n = file.name.toLowerCase()
  if (file.type === 'application/pdf' || n.endsWith('.pdf')) return 'document'
  if (file.type.startsWith('image/') && !n.endsWith('.dcm')) return 'image'
  return 'dicom_upload'
}

async function putPart(url: string, blob: Blob, signal: AbortSignal, onRetry: () => void): Promise<void> {
  for (let attempt = 0; ; attempt++) {
    try {
      const res = await fetch(url, { method: 'PUT', body: blob, signal })
      if (res.ok) return
      if (res.status === 403 && attempt > 0) throw new Error('expired') // URL expired: caller refreshes
      throw new Error(`HTTP ${res.status}`)
    } catch (e) {
      if (signal.aborted) throw e
      if (attempt >= 5 || (e as Error).message === 'expired') throw e
      onRetry()
      await new Promise((r) => setTimeout(r, Math.min(30_000, 1000 * 2 ** attempt)))
    }
  }
}

export async function uploadFile(
  caseId: string,
  file: File,
  onProgress: (p: Progress) => void,
  signal: AbortSignal,
  kind: UploadKind = kindFor(file),
): Promise<CompleteOut> {
  const key = `${fingerprint(caseId, file)}:${kind}`
  let fileId = localStorage.getItem(key)
  let partSize = 5 * 1024 * 1024
  let urls: Record<string, string> = {}
  let done = new Set<number>()

  if (fileId) {
    try {
      const total = Math.max(1, Math.ceil(file.size / partSize))
      const all = Array.from({ length: Math.min(total, 100) }, (_, i) => i + 1)
      const s = await post<StatusOut>(`/cases/${caseId}/uploads/${fileId}/parts`, { part_numbers: all })
      done = new Set(s.uploaded_parts)
      urls = s.parts
    } catch {
      fileId = null // finished or gone: start again
      localStorage.removeItem(key)
    }
  }
  if (!fileId) {
    const s = await post<StartOut>(`/cases/${caseId}/uploads`, {
      file_name: file.name, content_type: file.type || 'application/octet-stream', size_bytes: file.size, kind,
    })
    fileId = s.file_id
    partSize = s.part_size
    urls = s.parts
    localStorage.setItem(key, fileId)
  }
  const total = Math.max(1, Math.ceil(file.size / partSize))
  const sizeOf = (n: number) => Math.min(partSize, file.size - (n - 1) * partSize)
  let sent = [...done].reduce((a, n) => a + sizeOf(n), 0)
  onProgress({ sent, total: file.size, state: 'uploading' })

  const pending = Array.from({ length: total }, (_, i) => i + 1).filter((n) => !done.has(n))
  const refresh = async (nums: number[]) => {
    for (let i = 0; i < nums.length; i += 100) {
      const s = await post<StatusOut>(`/cases/${caseId}/uploads/${fileId}/parts`, { part_numbers: nums.slice(i, i + 100) })
      Object.assign(urls, s.parts)
    }
  }
  const worker = async () => {
    while (pending.length) {
      const n = pending.shift()!
      if (!urls[n]) await refresh([n, ...pending.slice(0, 19)])
      const blob = file.slice((n - 1) * partSize, (n - 1) * partSize + sizeOf(n))
      try {
        await putPart(urls[n], blob, signal, () => onProgress({ sent, total: file.size, state: 'retrying' }))
      } catch (e) {
        if (signal.aborted) throw e
        await refresh([n]) // presigned URL may have expired (15 minutes); one more try
        await putPart(urls[n], blob, signal, () => onProgress({ sent, total: file.size, state: 'retrying' }))
      }
      sent += blob.size
      onProgress({ sent, total: file.size, state: 'uploading' })
    }
  }
  await Promise.all(Array.from({ length: Math.min(PARALLEL, pending.length || 1) }, worker))
  const out = await api<CompleteOut>(`/cases/${caseId}/uploads/${fileId}/complete`, { method: 'POST' })
  localStorage.removeItem(key)
  onProgress({ sent: file.size, total: file.size, state: 'done' })
  return out
}
