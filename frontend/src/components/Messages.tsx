/** FR-MSG-01..03: one thread per case between the submitter, the referring physician and the radiologist.
 *  FR-MSG-02: a message can carry one PDF, JPEG or PNG (up to 20 MB), uploaded to S3 like any case file. */
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ApiError, get, post } from '../lib/api'
import { fmtBytes, fmtTime } from '../lib/format'
import { subscribe } from '../lib/realtime'
import type { Message } from '../lib/types'
import { uploadFile } from '../lib/upload'
import { useLoad } from './ui'
import { t } from '../lib/i18n'
import { Bilingual } from './Bilingual'

const MAX = 20 * 1024 * 1024
const ACCEPT = 'application/pdf,image/jpeg,image/png'

export function Messages({ caseId, meId, tz, canPost = true }: { caseId: string; meId: string; tz: string; canPost?: boolean }) {
  const { data, reload } = useLoad(() => get<Message[]>(`/cases/${caseId}/messages`), [caseId], 20_000)
  const [body, setBody] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [pct, setPct] = useState<number | null>(null)
  const [error, setError] = useState('')
  const picker = useRef<HTMLInputElement>(null)
  useEffect(() => subscribe((ev, d) => { if (ev === 'message.created' && d.case_id === caseId) reload() }), [caseId, reload])

  function pick(f: File | undefined) {
    if (!f) return
    if (f.size > MAX) return setError(t('An attachment can be at most 20 MB.'))
    if (!ACCEPT.split(',').includes(f.type)) return setError(t('Attach a PDF, JPEG or PNG file.'))
    setError('')
    setFile(f)
  }

  async function send(e: FormEvent) {
    e.preventDefault()
    if (!body.trim()) return setError(file ? t('Add a short message to go with the file.') : '')
    try {
      let attachment_file_id: string | undefined
      if (file) {
        setPct(0)
        const out = await uploadFile(caseId, file, (p) => setPct(p.total ? Math.round((p.sent / p.total) * 100) : 0),
          new AbortController().signal, 'message_attachment')
        if (out.status === 'rejected') throw new ApiError(400, 'rejected', `${t('The file was not accepted')}: ${out.rejection_reason}`)
        attachment_file_id = out.file_id
      }
      await post(`/cases/${caseId}/messages`, { body, attachment_file_id })
      setBody('')
      setFile(null)
      setError('')
      reload()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t('Could not send. Check your connection and try again.'))
    } finally {
      setPct(null)
    }
  }

  async function open(fileId: string) {
    try {
      window.open((await get<{ url: string }>(`/cases/${caseId}/files/${fileId}/download`)).url, '_blank', 'noopener')
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t('Could not open the file.'))
    }
  }

  const busy = pct !== null
  return (
    <section className="card">
      <h3>{t('Messages')}</h3>
      <ul className="thread">
        {data?.length === 0 && <li className="muted small">{canPost ? t('No messages yet. Ask or answer questions about this case here.') : t('No messages yet.')}</li>}
        {data?.map((m) => (
          <li key={m.id} className={m.sender_id === meId ? 'mine' : ''}>
            <span className="small"><strong>{m.sender_name}</strong> <span className="muted">· {t(m.sender_role)} · {fmtTime(m.created_at, tz)}</span></span>
            <p><Bilingual text={m.body} tr={m.translations?.body} /></p>
            {m.attachment_file_id && (
              <button type="button" className="msg-file" onClick={() => open(m.attachment_file_id!)}>
                <IconClip /> {m.attachment_name ?? t('Attachment')}
              </button>
            )}
          </li>
        ))}
      </ul>
      {canPost && (
        <form onSubmit={send} className="msg-form">
          <textarea rows={2} value={body} onChange={(e) => setBody(e.target.value)} placeholder={t('Write a message…')} maxLength={5000} aria-label={t('Message')} />
          {file && (
            <div className="msg-chosen small">
              <IconClip /> <span className="ellipsis">{file.name}</span> <span className="muted">{fmtBytes(file.size)}</span>
              {busy ? <progress max={100} value={pct ?? 0} aria-label={t('Attachment upload progress')} />
                : <button type="button" className="link small" onClick={() => setFile(null)}>{t('Remove')}</button>}
            </div>
          )}
          <div className="row between">
            <button type="button" className="ghost small" onClick={() => picker.current?.click()} disabled={busy}>
              <IconClip /> {t('Attach file')}
            </button>
            <input ref={picker} type="file" hidden accept={ACCEPT} onChange={(e) => { pick(e.target.files?.[0]); e.target.value = '' }} />
            <button className="primary" disabled={busy}>{busy ? t('Uploading {pct}%', { pct: pct ?? 0 }) : t('Send')}</button>
          </div>
        </form>
      )}
      {error && <p className="error small" role="alert">{error}</p>}
    </section>
  )
}

const IconClip = () => (
  <svg width={15} height={15} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M21 11.5 12.5 20a5.5 5.5 0 0 1-7.8-7.8l8.5-8.5a3.7 3.7 0 0 1 5.2 5.2l-8.5 8.5a1.8 1.8 0 0 1-2.6-2.6l7.8-7.8" />
  </svg>
)
