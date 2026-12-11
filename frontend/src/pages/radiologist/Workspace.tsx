/** Reading workspace: images, report editor with auto-save, signing (FR-RPT-01..07, FR-CLM-03/04). */
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { useAuth, useMe } from '../../auth/AuthProvider'
import { Messages } from '../../components/Messages'
import { Modal, PriorityBadge, StatusBadge, useLoad } from '../../components/ui'
import { ApiError, get, post, put } from '../../lib/api'
import { fmtTime } from '../../lib/format'
import type { CaseDetail, Report, Template } from '../../lib/types'
import { ReportView } from '../CaseDetail'
import { Viewer } from './Viewer'
import { Bilingual } from '../../components/Bilingual'
import { PasswordInput } from '../../components/PasswordInput'

const KEYS = ['clinical_information', 'technique', 'comparison', 'findings', 'impression', 'recommendations'] as const
const TITLES: Record<string, string> = {
  clinical_information: 'Clinical information', technique: 'Technique', comparison: 'Comparison',
  findings: 'Findings *', impression: 'Impression *', recommendations: 'Recommendations',
}

export function Workspace({ c, reload }: { c: CaseDetail; reload: () => void }) {
  const me = useMe()
  const nav = useNavigate()
  const claiming = c.my_relations.includes('claiming_radiologist')
  const [report, setReport] = useState<Report | null>(c.report)
  const [sections, setSections] = useState<Record<string, string>>(c.report?.sections ?? {})
  const [critical, setCritical] = useState(c.report?.critical_finding ?? false)
  const [saved, setSaved] = useState<'saved' | 'saving' | 'dirty' | 'error'>('saved')
  const [signing, setSigning] = useState(false)
  const [releasing, setReleasing] = useState(false)
  const [addendum, setAddendum] = useState(false)
  const [error, setError] = useState('')
  const dirty = useRef(false)
  const { data: templates } = useLoad(() => get<Template[]>(`/report-templates?modality=${c.modality}&body_part=${encodeURIComponent(c.body_part)}`), [c.id])

  const save = useCallback(async () => {
    if (!report || !dirty.current || report.status === 'signed') return
    dirty.current = false
    setSaved('saving')
    try {
      const r = await put<Report>(`/reports/${report.id}`, { sections, critical_finding: critical })
      setReport(r)
      setSaved('saved')
    } catch (e) {
      dirty.current = true
      setSaved('error')
      setError(e instanceof ApiError ? e.message : 'Could not save.')
    }
  }, [report, sections, critical])

  useEffect(() => { const t = setInterval(save, 15_000); return () => clearInterval(t) }, [save]) // FR-RPT-03
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (dirty.current) e.preventDefault() }
    addEventListener('beforeunload', warn)
    return () => removeEventListener('beforeunload', warn)
  }, [])

  async function start(templateId: string | null) {
    try {
      const r = await post<Report>(`/cases/${c.id}/report`, { template_id: templateId })
      setReport(r)
      setSections(r.sections)
      reload()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not start the report.')
    }
  }
  const edit = (k: string, v: string) => { setSections({ ...sections, [k]: v }); dirty.current = true; setSaved('dirty') }

  if (!claiming && report?.status === 'signed') {
    return (
      <>
        <Header c={c} tz={me.timezone} />
        <ReportView report={report} tz={me.timezone} />
        {c.my_relations.includes('reporting_radiologist') && <button className="primary" onClick={() => setAddendum(true)}>Add addendum</button>}
        {addendum && <SignDialog title="Sign addendum" withText onClose={() => setAddendum(false)} onSign={async (body) => {
          const r = await post<Report>(`/reports/${report.id}/addenda`, body)
          setReport(r); setAddendum(false); reload()
        }} />}
        <Viewer studies={c.studies} defaultMode="ohif" />
        <Messages caseId={c.id} meId={me.id} tz={me.timezone} />
      </>
    )
  }

  return (
    <>
      <Header c={c} tz={me.timezone} />
      {c.claim && <p className="muted small">Your claim expires {fmtTime(c.claim.expires_at, me.timezone)} unless you save a draft.</p>}
      <div className="workspace">
        <div className="ws-images"><Viewer studies={c.studies} defaultMode="ohif" />
          {c.files.filter((f) => f.kind !== 'dicom_upload' && f.upload_status === 'uploaded').map((f) => (
            <button key={f.id} className="link small" onClick={async () => window.open((await get<{ url: string }>(`/cases/${c.id}/files/${f.id}/download`)).url, '_blank', 'noopener')}>Open {f.file_name}</button>
          ))}
          <div className="card small"><strong>History:</strong> {c.clinical_history ? <Bilingual text={c.clinical_history} tr={c.translations?.clinical_history} /> : '—'}<br /><strong>Question:</strong> {c.clinical_question ? <Bilingual text={c.clinical_question} tr={c.translations?.clinical_question} /> : '—'}</div>
        </div>
        <div className="ws-report card">
          {!report ? (
            <div className="stack">
              <h3>Start the report</h3>
              {templates?.map((t) => <button key={t.id} onClick={() => start(t.id)}>{t.name}</button>)}
              <button className="link" onClick={() => start(null)}>Blank report</button>
              {/* FR-CLM: a case claimed by mistake goes back to the queue without starting a report. */}
              <button type="button" className="link danger" onClick={() => setReleasing(true)}>Release case</button>
            </div>
          ) : (
            <form className="stack" onSubmit={(e) => { e.preventDefault(); void save() }}>
              <div className="row between"><h3>Report</h3><span className={`small ${saved === 'error' ? 'error' : 'muted'}`}>
                {{ saved: 'All changes saved', saving: 'Saving…', dirty: 'Unsaved changes', error: 'Not saved' }[saved]}</span></div>
              {KEYS.map((k) => (
                <label key={k}>{TITLES[k]}
                  <textarea rows={k === 'findings' ? 8 : 3} value={sections[k] ?? ''} maxLength={20000}
                    onChange={(e) => edit(k, e.target.value)} onBlur={save} />
                </label>
              ))}
              <label className="check critical-toggle">
                <input type="checkbox" checked={critical} onChange={(e) => { setCritical(e.target.checked); dirty.current = true; setSaved('dirty') }} />
                Critical finding: send an urgent SMS to the submitter and referring physician
              </label>
              <div className="row wrap">
                <button type="button" className="primary" disabled={!sections.findings?.trim() || !sections.impression?.trim()}
                  onClick={async () => { await save(); setSigning(true) }}>Sign report</button>
                <button type="submit">Save draft</button>
                <button type="button" className="link danger" onClick={() => setReleasing(true)}>Release case</button>
              </div>
            </form>
          )}
          {error && <p className="error small">{error}</p>}
        </div>
      </div>
      <Messages caseId={c.id} meId={me.id} tz={me.timezone} />
      {signing && report && (
        <SignDialog title="Sign report" onClose={() => setSigning(false)} onSign={async (body) => {
          await post<Report>(`/reports/${report.id}/sign`, body)
          dirty.current = false
          setSigning(false)
          reload()
        }} />
      )}
      {releasing && (
        <ReleaseDialog onClose={() => setReleasing(false)} onRelease={async (reason) => {
          await post(`/cases/${c.id}/release`, { reason })
          nav('/queue')
        }} />
      )}
    </>
  )
}

function Header({ c, tz }: { c: CaseDetail; tz: string }) {
  return (
    <>
      <div className="row between wrap">
        <h1>{c.case_number}</h1>
        <div className="row"><PriorityBadge p={c.priority} /><StatusBadge s={c.status} /></div>
      </div>
      <p>{c.patient_name} · {c.patient_sex}{c.patient_dob ? ` · born ${c.patient_dob}` : ''} · {c.modality} {c.body_part}
        <span className="muted small"> · submitted {fmtTime(c.submitted_at, tz)}</span></p>
    </>
  )
}

/** FR-RPT-05: signing needs the password and the authenticator code again. */
function SignDialog({ title, withText, onClose, onSign }: {
  title: string; withText?: boolean; onClose: () => void
  onSign: (body: { password: string; totp_code?: string; text?: string }) => Promise<void>
}) {
  const { state } = useAuth()
  const twoFactor = state.status === 'ready' && !!state.user.twoFactorEnabled
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    try {
      await onSign({ password, ...(twoFactor ? { totp_code: code.trim() } : {}), ...(withText ? { text } : {}) })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not sign.')
      setBusy(false)
    }
  }
  return (
    <Modal title={title} onClose={onClose}>
      <form onSubmit={submit} className="stack">
        {withText && <label>Addendum<textarea rows={5} required maxLength={10000} value={text} onChange={(e) => setText(e.target.value)} /></label>}
        <p className="small muted">Signing locks the report. Confirm it is you.</p>
        <label>Password<PasswordInput autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></label>
        {twoFactor && <label>Authenticator code<input inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required value={code} onChange={(e) => setCode(e.target.value)} /></label>}
        {error && <p className="error">{error}</p>}
        <button className="primary" disabled={busy}>{busy ? 'Signing…' : 'Sign'}</button>
      </form>
    </Modal>
  )
}

function ReleaseDialog({ onClose, onRelease }: { onClose: () => void; onRelease: (reason: string) => Promise<void> }) {
  const [reason, setReason] = useState('')
  return (
    <Modal title="Release this case" onClose={onClose}>
      <form className="stack" onSubmit={async (e) => { e.preventDefault(); await onRelease(reason) }}>
        <label>Reason<input required minLength={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. outside my subspecialty" /></label>
        <button className="primary">Return to queue</button>
      </form>
    </Modal>
  )
}
