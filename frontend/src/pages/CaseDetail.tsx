/** Case page for submitters, referring physicians and admins: status, files, report, messages. */
import { VerifiedBadge } from '../components/VerifiedBadge'
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { useMe } from '../auth/AuthProvider'
import { Messages } from '../components/Messages'
import { Uploader } from '../components/Uploader'
import { ConfirmDialog, ErrorBox, IconAlert, Loading, PriorityBadge, StatusBadge, useLoad } from '../components/ui'
import { ApiError, get, post } from '../lib/api'
import { fmtBytes, fmtTime } from '../lib/format'
import { subscribe } from '../lib/realtime'
import type { CaseDetail as Case, Report } from '../lib/types'
import { Viewer } from './radiologist/Viewer'
import { t } from '../lib/i18n'
import { Bilingual } from '../components/Bilingual'

const SECTION_TITLES: Record<string, string> = {
  clinical_information: 'Clinical information', technique: 'Technique', comparison: 'Comparison',
  findings: 'Findings', impression: 'Impression', recommendations: 'Recommendations',
}

export function CaseDetail() {
  const { id = '' } = useParams()
  const me = useMe()
  const { data: c, error, reload } = useLoad(() => get<Case>(`/cases/${id}`), [id], 20_000)
  const [actionError, setActionError] = useState('')
  const [showImages, setShowImages] = useState(false)
  const [askCancel, setAskCancel] = useState(false)
  const [cancelling, setCancelling] = useState(false)
  useEffect(() => subscribe((ev, d) => { if (d?.case_id === id && ev.startsWith('case.')) reload() }), [id, reload])

  if (error) return <ErrorBox error={error} retry={reload} />
  if (!c) return <Loading />
  const owner = c.my_relations.includes('submitter') || c.my_relations.includes('referring_physician')
  const editable = owner && (c.status === 'draft' || c.status === 'ingest_failed')
  // FR-VIEW-05: case owners do not view the images (they sent them); radiologists and admins do.
  const canSeeImages = me.role === 'admin' || me.role === 'radiologist'
  const goodFiles = c.files.filter((f) => f.upload_status === 'uploaded' || f.upload_status === 'ingested')

  async function act(path: string) {
    try {
      await post(`/cases/${id}/${path}`)
      setActionError('')
      reload()
      return true
    } catch (e) {
      setActionError(e instanceof ApiError ? e.message : t('Something went wrong.'))
      return false
    }
  }
  async function cancelCase() {
    setCancelling(true)
    const ok = await act('cancel')
    setCancelling(false)
    if (ok) setAskCancel(false)
  }

  return (
    <>
      <p className="small"><Link to="/cases">← {t('Cases')}</Link></p>
      <div className="row between wrap">
        <h1>{c.case_number}</h1>
        <div className="row"><PriorityBadge p={c.priority} /><StatusBadge s={c.status} /></div>
      </div>
      <p>{c.patient_name} · {c.patient_sex}{c.patient_dob ? ` · ${t('born {date}', { date: c.patient_dob })}` : ''} · {c.modality} {c.body_part}</p>
      {c.target_due_at && !c.reported_at && c.status !== 'cancelled' && <p className="muted small">{t('Report expected by {time}', { time: fmtTime(c.target_due_at, me.timezone) })}</p>}

      {c.report?.status === 'signed' && <ReportView report={c.report} tz={me.timezone} />}

      {editable && (
        <section className="card">
          <h3>{t('Step 2: add images')}</h3>
          <Uploader caseId={c.id} onChange={reload} />
          <button className="primary block" disabled={!goodFiles.length} onClick={() => act('submit')}>
            {t('Submit for reporting')}
          </button>
          {c.status === 'ingest_failed' && <p className="error small">{t('We could not read the images you sent. Please upload them again.')}</p>}
        </section>
      )}

      <div className="grid2">
        <section className="card">
          <h3>{t('Progress')}</h3>
          <ol className="timeline">
            {c.history.map((h, i) => (
              <li key={i}><StatusBadge s={h.to_status} /> <span className="muted small">{fmtTime(h.created_at, me.timezone)}</span>{h.reason && <div className="small muted">{h.reason}</div>}</li>
            ))}
          </ol>
          {owner && ['draft', 'submitted', 'ingest_failed', 'queued'].includes(c.status) && (
            <button className="link danger small" onClick={() => { setActionError(''); setAskCancel(true) }}>{t('Cancel case')}</button>
          )}
          {actionError && !askCancel && <p className="error small">{actionError}</p>}
          {askCancel && (
            <ConfirmDialog title={t('Cancel this case?')} confirmLabel={t('Cancel case')} busyLabel={t('Cancelling…')}
              keepLabel={t('Keep the case')} busy={cancelling} error={actionError}
              onConfirm={cancelCase} onClose={() => setAskCancel(false)}>
              <p>{t('Case {n} will not be read by our radiologists, and a cancelled case cannot be reopened.', { n: c.case_number })}</p>
            </ConfirmDialog>
          )}
        </section>
        <section className="card">
          <h3>{t('Files')}</h3>
          {c.files.length === 0 && !(canSeeImages && c.studies.some((s) => s.ingest_status === 'imported')) && <p className="muted small">{t('No files yet.')}</p>}
          <ul className="files">
            {c.files.map((f) => (
              <li key={f.id}>
                <span className="ellipsis">{f.file_name}</span> <span className="muted small">{fmtBytes(f.size_bytes)} · {t(f.upload_status)}</span>
                {f.rejection_reason && <div className="small error">{f.rejection_reason}</div>}
                {(f.upload_status === 'uploaded' || f.upload_status === 'ingested') && (f.kind === 'document' || (canSeeImages && f.kind === 'image')) && (
                  <button className="link small" onClick={async () => window.open((await get<{ url: string }>(`/cases/${id}/files/${f.id}/download`)).url, '_blank', 'noopener')}>{t('Open')}</button>
                )}
              </li>
            ))}
          </ul>
          {canSeeImages && c.studies.some((s) => s.ingest_status === 'imported') && (
            <button className="link" onClick={() => setShowImages(!showImages)}>{showImages ? t('Hide images') : t('View images')}</button>
          )}
        </section>
      </div>
      {canSeeImages && showImages && <Viewer studies={c.studies} defaultMode={me.role === 'admin' ? 'ohif' : 'quick'} diagnostic={me.role === 'admin' || me.role === 'radiologist'} />}
      {c.status !== 'draft' && c.status !== 'cancelled' && (
        <Messages caseId={c.id} meId={me.id} tz={me.timezone} canPost={me.role !== 'admin'} />
      )}
      <section className="card small muted">
        <strong>{t('Clinical history')}:</strong> {c.clinical_history ? <Bilingual text={c.clinical_history} tr={c.translations?.clinical_history} /> : '—'}<br /><strong>{t('Question')}:</strong> {c.clinical_question ? <Bilingual text={c.clinical_question} tr={c.translations?.clinical_question} /> : '—'}
      </section>
    </>
  )
}

export function ReportView({ report, tz }: { report: Report; tz: string }) {
  const [err, setErr] = useState('')
  const open = async (addendumId?: string) => {
    try {
      const q = addendumId ? `?addendum_id=${addendumId}` : ''
      window.open((await get<{ url: string }>(`/reports/${report.id}/pdf${q}`)).url, '_blank', 'noopener')
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : t('Could not open the PDF.'))
    }
  }
  return (
    <section className={`card report${report.critical_finding ? ' critical' : ''}`}>
      <div className="row between wrap">
        <h2>{t('Radiology report')}</h2>
        <button className="primary" onClick={() => open()}>{t('Download PDF')}</button>
      </div>
      {report.critical_finding && <p className="critical-banner" role="alert"><IconAlert size={16} /> {t('Critical finding: please act on this report now.')}</p>}
      {report.radiologist && (
        <p className="small">{t('Signed by')} <strong>{report.radiologist.name}</strong>
          {report.radiologist.verified && <VerifiedBadge />}
          {report.radiologist.country && <> · {report.radiologist.country === 'ET' ? t('Ethiopia') : t('United States')}</>}
          {report.radiologist.subspecialties?.length ? <> · {report.radiologist.subspecialties.join(', ')}</> : null}
          {' '}· {fmtTime(report.signed_at, tz)}</p>
      )}
      {Object.entries(SECTION_TITLES).map(([k, title]) => report.sections[k]?.trim() ? (
        <div key={k}><h4>{t(title)}</h4><p className="prewrap"><Bilingual text={report.sections[k]!} tr={report.translations?.[k]} /></p></div>
      ) : null)}
      {report.addenda.map((a) => (
        <div key={a.id} className="addendum">
          <h4>{t('Addendum')} · {fmtTime(a.signed_at, tz)}</h4>
          <p className="prewrap"><Bilingual text={a.text} tr={a.translations?.text} /></p>
          <button className="link small" onClick={() => open(a.id)}>{t('PDF with addendum')}</button>
        </div>
      ))}
      {!report.integrity_ok && <p className="error small">{t('Integrity check failed for this report. The team has been alerted.')}</p>}
      {err && <p className="error small">{err}</p>}
      <p className="muted tiny">SHA-256 {report.content_sha256}</p>
    </section>
  )
}
