/** Case page for submitters, referring physicians and admins: status, files, report, messages. */
import { VerifiedBadge } from '../components/VerifiedBadge'
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { useMe } from '../auth/AuthProvider'
import { Messages } from '../components/Messages'
import { Uploader } from '../components/Uploader'
import { ErrorBox, IconAlert, Loading, PriorityBadge, StatusBadge, useLoad } from '../components/ui'
import { ApiError, get, post } from '../lib/api'
import { fmtBytes, fmtTime } from '../lib/format'
import { subscribe } from '../lib/realtime'
import type { CaseDetail as Case, Report } from '../lib/types'
import { Viewer } from './radiologist/Viewer'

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
  useEffect(() => subscribe((ev, d) => { if (d?.case_id === id && ev.startsWith('case.')) reload() }), [id])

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
    } catch (e) {
      setActionError(e instanceof ApiError ? e.message : 'Something went wrong.')
    }
  }

  return (
    <>
      <p className="small"><Link to="/cases">← Cases</Link></p>
      <div className="row between wrap">
        <h1>{c.case_number}</h1>
        <div className="row"><PriorityBadge p={c.priority} /><StatusBadge s={c.status} /></div>
      </div>
      <p>{c.patient_name} · {c.patient_sex}{c.patient_dob ? ` · born ${c.patient_dob}` : ''} · {c.modality} {c.body_part}</p>
      {c.target_due_at && !c.reported_at && c.status !== 'cancelled' && <p className="muted small">Report expected by {fmtTime(c.target_due_at, me.timezone)}</p>}

      {c.report?.status === 'signed' && <ReportView report={c.report} tz={me.timezone} />}

      {editable && (
        <section className="card">
          <h3>Step 2: add images</h3>
          <Uploader caseId={c.id} onChange={reload} />
          <button className="primary block" disabled={!goodFiles.length} onClick={() => act('submit')}>
            Submit for reporting
          </button>
          {c.status === 'ingest_failed' && <p className="error small">We could not read the images you sent. Please upload them again.</p>}
        </section>
      )}

      <div className="grid2">
        <section className="card">
          <h3>Progress</h3>
          <ol className="timeline">
            {c.history.map((h, i) => (
              <li key={i}><StatusBadge s={h.to_status} /> <span className="muted small">{fmtTime(h.created_at, me.timezone)}</span>{h.reason && <div className="small muted">{h.reason}</div>}</li>
            ))}
          </ol>
          {owner && ['draft', 'submitted', 'ingest_failed', 'queued'].includes(c.status) && (
            <button className="link danger small" onClick={() => confirm('Cancel this case?') && act('cancel')}>Cancel case</button>
          )}
          {actionError && <p className="error small">{actionError}</p>}
        </section>
        <section className="card">
          <h3>Files</h3>
          {c.files.length === 0 && <p className="muted small">No files yet.</p>}
          <ul className="files">
            {c.files.map((f) => (
              <li key={f.id}>
                <span className="ellipsis">{f.file_name}</span> <span className="muted small">{fmtBytes(f.size_bytes)} · {f.upload_status}</span>
                {f.rejection_reason && <div className="small error">{f.rejection_reason}</div>}
                {(f.upload_status === 'uploaded' || f.upload_status === 'ingested') && (f.kind === 'document' || (canSeeImages && f.kind === 'image')) && (
                  <button className="link small" onClick={async () => window.open((await get<{ url: string }>(`/cases/${id}/files/${f.id}/download`)).url, '_blank', 'noopener')}>Open</button>
                )}
              </li>
            ))}
          </ul>
          {canSeeImages && c.studies.some((s) => s.ingest_status === 'imported') && (
            <button className="link" onClick={() => setShowImages(!showImages)}>{showImages ? 'Hide images' : 'View images'}</button>
          )}
        </section>
      </div>
      {canSeeImages && showImages && <Viewer studies={c.studies} defaultMode={me.role === 'admin' ? 'ohif' : 'quick'} diagnostic={me.role === 'admin' || me.role === 'radiologist'} />}
      {c.status !== 'draft' && c.status !== 'cancelled' && (
        <Messages caseId={c.id} meId={me.id} tz={me.timezone} canPost={me.role !== 'admin'} />
      )}
      <section className="card small muted">
        <strong>Clinical history:</strong> {c.clinical_history || '—'}<br /><strong>Question:</strong> {c.clinical_question || '—'}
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
      setErr(e instanceof ApiError ? e.message : 'Could not open the PDF.')
    }
  }
  return (
    <section className={`card report${report.critical_finding ? ' critical' : ''}`}>
      <div className="row between wrap">
        <h2>Radiology report</h2>
        <button className="primary" onClick={() => open()}>Download PDF</button>
      </div>
      {report.critical_finding && <p className="critical-banner" role="alert"><IconAlert size={16} /> Critical finding: please act on this report now.</p>}
      {report.radiologist && (
        <p className="small">Signed by <strong>{report.radiologist.name}</strong>
          {report.radiologist.verified && <VerifiedBadge />}
          {report.radiologist.country && <> · {report.radiologist.country === 'ET' ? 'Ethiopia' : 'United States'}</>}
          {report.radiologist.subspecialties?.length ? <> · {report.radiologist.subspecialties.join(', ')}</> : null}
          {' '}· {fmtTime(report.signed_at, tz)}</p>
      )}
      {Object.entries(SECTION_TITLES).map(([k, t]) => report.sections[k]?.trim() ? (
        <div key={k}><h4>{t}</h4><p className="prewrap">{report.sections[k]}</p></div>
      ) : null)}
      {report.addenda.map((a) => (
        <div key={a.id} className="addendum">
          <h4>Addendum · {fmtTime(a.signed_at, tz)}</h4>
          <p className="prewrap">{a.text}</p>
          <button className="link small" onClick={() => open(a.id)}>PDF with addendum</button>
        </div>
      ))}
      {!report.integrity_ok && <p className="error small">Integrity check failed for this report. The team has been alerted.</p>}
      {err && <p className="error small">{err}</p>}
      <p className="muted tiny">SHA-256 {report.content_sha256}</p>
    </section>
  )
}
