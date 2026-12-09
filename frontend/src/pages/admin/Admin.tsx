/** FR-ADM-01..03/05, FR-VER-03, FR-AUD-03. */
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { useMe } from '../../auth/AuthProvider'
import { Empty, ErrorBox, Loading, Modal, PriorityBadge, StatusBadge, useLoad } from '../../components/ui'
import { ApiError, get, post, put } from '../../lib/api'
import { fmtTime } from '../../lib/format'
import { MODALITIES, type CaseSummary, type Me, type Template } from '../../lib/types'

function useAction(reload: () => void) {
  const [error, setError] = useState('')
  const run = async (fn: () => Promise<unknown>) => {
    try { await fn(); setError(''); reload() } catch (e) { setError(e instanceof ApiError ? e.message : 'Something went wrong.') }
  }
  return { error, run }
}

interface RadRow {
  user_id: string; full_name: string; email: string; status: string; country: string; modalities: string[]; subspecialties: string[]
  verification_status: string; needs_review: boolean; rejection_reason: string | null
  licenses: { id: string; kind: 'license' | 'qualification' | 'cv'; title: string | null; license_number: string | null; issuing_authority: string | null; country: string | null; expires_on: string | null; verified: boolean; declined: boolean; document_url: string | null }[]
}

export function Radiologists() {
  const [status, setStatus] = useState('pending')
  const { data, error, reload } = useLoad(() => get<RadRow[]>(`/admin/radiologists${status ? `?status=${status}` : ''}`), [status])
  const act = useAction(reload)
  const [rejecting, setRejecting] = useState<RadRow | null>(null)
  return (
    <>
      <h1>Radiologists</h1>
      <div className="seg row" role="group">
        {['pending', 'approved', 'rejected', 'expired', ''].map((s) => <button key={s} className={status === s ? 'primary' : ''} onClick={() => setStatus(s)}>{s || 'All'}</button>)}
      </div>
      <ErrorBox error={error || act.error} retry={reload} />
      {!data && <Loading />}
      {data?.length === 0 && <Empty>No radiologists here.</Empty>}
      {data?.map((r) => (
        <section className="card" key={r.user_id}>
          <div className="row between wrap"><strong>{r.full_name}</strong><span className="row">{r.needs_review && r.verification_status === 'approved' && <span className="badge v-pending">new documents to check</span>}<span className={`badge v-${r.verification_status}`}>{r.verification_status}</span></span></div>
          <p className="small">{r.email} · {r.country === 'US' ? 'United States' : 'Ethiopia'} · {r.modalities.join(', ') || 'all modalities'} {r.subspecialties.length > 0 && `· ${r.subspecialties.join(', ')}`}</p>
          <ul className="files">{r.licenses.map((l) => (
            <li key={l.id}><b>{{ license: 'License', qualification: 'Qualification', cv: 'CV' }[l.kind]}</b>{' · '}
              {l.kind === 'license' && `${l.license_number} · ${l.issuing_authority} (${countryName(l.country)}) · `}
              {l.kind === 'qualification' && `${l.title} · ${l.issuing_authority}${l.country ? ` (${countryName(l.country)})` : ''} · `}
              {l.expires_on ? `expires ${l.expires_on} ` : l.kind === 'qualification' ? 'no expiry ' : ''}
              <LicenseBadge verified={l.verified} declined={l.declined} expiresOn={l.expires_on} />
              {l.document_url ? <a href={l.document_url} target="_blank" rel="noopener noreferrer"> View document</a> : <span className="error small"> no document uploaded</span>}</li>
          ))}</ul>
          {r.rejection_reason && <p className="small error">{r.rejection_reason}</p>}
          <div className="row">
            {(r.verification_status !== 'approved' || r.needs_review) && <button className="primary" onClick={() => act.run(() => post(`/admin/radiologists/${r.user_id}/approve`, { reason: 'License verified' }))}>{r.verification_status === 'approved' ? 'Approve new documents' : 'Approve'}</button>}
            {r.verification_status === 'approved'
              ? r.needs_review && <button className="link danger" onClick={() => setRejecting(r)}>Decline new documents</button>
              : r.verification_status !== 'rejected' && <button className="link danger" onClick={() => setRejecting(r)}>Reject</button>}
          </div>
        </section>
      ))}
      {rejecting && <ReasonModal title={rejecting.verification_status === 'approved' ? `Decline the new documents of ${rejecting.full_name}` : `Reject ${rejecting.full_name}`} onClose={() => setRejecting(null)}
        onSubmit={(reason) => act.run(async () => { await post(`/admin/radiologists/${rejecting.user_id}/reject`, { reason }); setRejecting(null) })} />}
    </>
  )
}

function ReasonModal({ title, onClose, onSubmit }: { title: string; onClose: () => void; onSubmit: (reason: string) => void }) {
  const [reason, setReason] = useState('')
  return (
    <Modal title={title} onClose={onClose}>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); onSubmit(reason) }}>
        <label>Reason (shown to the person and kept in the audit log)<input required minLength={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
        <button className="primary">Confirm</button>
      </form>
    </Modal>
  )
}

export function AdminCases() {
  const me = useMe()
  const [f, setF] = useState({ status: '', priority: '', modality: '' })
  const qs = new URLSearchParams(Object.entries(f).filter(([, v]) => v)).toString()
  const { data, error, reload } = useLoad(() => get<CaseSummary[]>(`/cases?${qs}`), [qs], 30_000)
  const { data: rads } = useLoad(() => get<RadRow[]>('/admin/radiologists?status=approved'))
  const act = useAction(reload)
  const [moving, setMoving] = useState<CaseSummary | null>(null)
  const [target, setTarget] = useState('')
  const [reason, setReason] = useState('')
  async function reassign(e: FormEvent) {
    e.preventDefault()
    await act.run(async () => { await post(`/admin/cases/${moving!.id}/reassign`, { radiologist_id: target, reason }); setMoving(null) })
  }
  return (
    <>
      <h1>Cases</h1>
      <div className="filters row wrap">
        <select value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })} aria-label="Status">
          <option value="">All statuses</option>{['queued', 'claimed', 'in_review', 'reported', 'amended', 'ingest_failed', 'cancelled', 'draft'].map((s) => <option key={s}>{s}</option>)}
        </select>
        <select value={f.priority} onChange={(e) => setF({ ...f, priority: e.target.value })} aria-label="Priority">
          <option value="">All priorities</option><option>emergency</option><option>urgent</option><option>routine</option>
        </select>
        <select value={f.modality} onChange={(e) => setF({ ...f, modality: e.target.value })} aria-label="Modality">
          <option value="">All modalities</option>{MODALITIES.map((m) => <option key={m}>{m}</option>)}
        </select>
      </div>
      <ErrorBox error={error || act.error} retry={reload} />
      <div className="table-wrap"><table>
        <thead><tr><th>Case</th><th>Priority</th><th>Study</th><th>Status</th><th>Submitted</th><th /></tr></thead>
        <tbody>{data?.map((c) => (
          <tr key={c.id}>
            <td><Link to={`/cases/${c.id}`}>{c.case_number}</Link></td><td><PriorityBadge p={c.priority} /></td>
            <td>{c.modality} {c.body_part}</td><td><StatusBadge s={c.status} /></td><td className="small">{fmtTime(c.submitted_at, me.timezone)}</td>
            <td>{['queued', 'claimed', 'in_review'].includes(c.status) && <button className="link small" onClick={() => { setMoving(c); setTarget(''); setReason('') }}>Assign…</button>}</td>
          </tr>
        ))}</tbody>
      </table></div>
      {moving && (
        <Modal title={`Assign ${moving.case_number}`} onClose={() => setMoving(null)}>
          <form className="stack" onSubmit={reassign}>
            <label>Radiologist<select required value={target} onChange={(e) => setTarget(e.target.value)}>
              <option value="">Choose…</option>{rads?.filter((r) => r.status === 'active').map((r) => <option key={r.user_id} value={r.user_id}>{r.full_name} ({r.country})</option>)}
            </select></label>
            <label>Reason<input required minLength={3} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
            <ErrorBox error={act.error} />
            <button className="primary">Assign</button>
          </form>
        </Modal>
      )}
    </>
  )
}

export function Users() {
  const me = useMe()
  const [q, setQ] = useState('')
  const [role, setRole] = useState('')
  const qs = new URLSearchParams(Object.entries({ q, role }).filter(([, v]) => v)).toString()
  const { data, error, reload } = useLoad(() => get<Me[]>(`/admin/users?${qs}`), [qs])
  const act = useAction(reload)
  const [acting, setActing] = useState<{ user: Me; kind: 'suspend' | 'reactivate' } | null>(null)
  const [promote, setPromote] = useState({ email: '', full_name: '' })
  return (
    <>
      <h1>Users</h1>
      <div className="filters row wrap">
        <input placeholder="Search name or email" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search" />
        <select value={role} onChange={(e) => setRole(e.target.value)} aria-label="Role"><option value="">All roles</option>{['patient', 'physician', 'radiologist', 'admin'].map((r) => <option key={r}>{r}</option>)}</select>
      </div>
      <ErrorBox error={error || act.error} />
      <div className="table-wrap"><table>
        <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th>Joined</th><th /></tr></thead>
        <tbody>{data?.map((u) => (
          <tr key={u.id}><td>{u.full_name}</td><td>{u.email}</td><td>{u.role}</td><td>{u.status}</td><td className="small">{fmtTime(u.created_at, me.timezone, { timeStyle: undefined })}</td>
            <td>{u.id !== me.id && <button className="link small" onClick={() => setActing({ user: u, kind: u.status === 'active' ? 'suspend' : 'reactivate' })}>{u.status === 'active' ? 'Suspend' : 'Reactivate'}</button>}</td></tr>
        ))}</tbody>
      </table></div>
      <form className="card stack" onSubmit={(e) => { e.preventDefault(); void act.run(() => post('/admin/users', promote)) }}>
        <h3>Add an administrator</h3>
        <p className="small muted">The person signs up and completes onboarding first; this gives that account administrator rights. They must then turn on two-factor sign-in.</p>
        <label>Email<input type="email" required value={promote.email} onChange={(e) => setPromote({ ...promote, email: e.target.value })} /></label>
        <label>Full name<input required value={promote.full_name} onChange={(e) => setPromote({ ...promote, full_name: e.target.value })} /></label>
        <button className="primary">Make administrator</button>
      </form>
      {acting && <ReasonModal title={`${acting.kind === 'suspend' ? 'Suspend' : 'Reactivate'} ${acting.user.full_name}`} onClose={() => setActing(null)}
        onSubmit={(reason) => act.run(async () => { await post(`/admin/users/${acting.user.id}/${acting.kind}`, { reason }); setActing(null) })} />}
    </>
  )
}

interface AuditRow { id: string; created_at: string; actor_name: string | null; action: string; case_id: string | null; target_type: string | null; target_id: string | null; ip_address: string | null; details: unknown }

export function Audit() {
  const me = useMe()
  const [f, setF] = useState({ action: '', case_id: '', date_from: '', date_to: '' })
  const qs = new URLSearchParams(Object.entries(f).filter(([, v]) => v)).toString()
  const { data, error } = useLoad(() => get<AuditRow[]>(`/admin/audit?${qs}`), [qs])
  return (
    <>
      <h1>Audit log</h1>
      <div className="filters row wrap">
        <input placeholder="Action, e.g. access.denied" value={f.action} onChange={(e) => setF({ ...f, action: e.target.value })} aria-label="Action" />
        <input placeholder="Case id" value={f.case_id} onChange={(e) => setF({ ...f, case_id: e.target.value })} aria-label="Case id" />
        <input type="date" value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} aria-label="From" />
        <input type="date" value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} aria-label="To" />
      </div>
      <ErrorBox error={error} />
      <div className="table-wrap"><table className="small">
        <thead><tr><th>When</th><th>Who</th><th>Action</th><th>Target</th><th>IP</th><th>Details</th></tr></thead>
        <tbody>{data?.map((a) => (
          <tr key={a.id} className={a.action === 'access.denied' ? 'warn-row' : ''}>
            <td>{fmtTime(a.created_at, me.timezone)}</td><td>{a.actor_name ?? 'system'}</td><td><code>{a.action}</code></td>
            <td>{a.case_id ? <Link to={`/cases/${a.case_id}`}>case</Link> : a.target_type}</td><td>{a.ip_address}</td>
            <td><code className="tiny">{a.details ? JSON.stringify(a.details) : ''}</code></td>
          </tr>
        ))}</tbody>
      </table></div>
    </>
  )
}

type SettingsMap = Record<string, unknown>
export function Settings() {
  const { data, error, reload } = useLoad(() => get<SettingsMap>('/admin/settings'))
  const { data: templates, reload: reloadT } = useLoad(() => get<Template[]>('/admin/report-templates'))
  const [msg, setMsg] = useState('')
  if (error) return <ErrorBox error={error} />
  if (!data) return <Loading />
  const groups: [string, string][] = [
    ['target_turnaround_minutes', 'Target turnaround (minutes)'], ['claim_timeout_minutes', 'Claim expires after (minutes without a draft)'],
    ['escalation_after_minutes', 'Escalate unclaimed cases after (minutes)'],
  ]
  async function save(values: SettingsMap) {
    try { await put('/admin/settings', { values }); setMsg('Saved.'); reload() } catch (e) { setMsg(e instanceof ApiError ? e.message : 'Could not save.') }
  }
  return (
    <>
      <h1>Settings</h1>
      {msg && <p className="small">{msg}</p>}
      {groups.map(([key, label]) => {
        const v = data[key] as Record<string, number>
        return (
          <form key={key} className="card row wrap" onSubmit={(e) => {
            e.preventDefault()
            const fd = new FormData(e.currentTarget)
            void save({ [key]: Object.fromEntries(Object.keys(v).map((p) => [p, Number(fd.get(p))])) })
          }}>
            <strong className="grow">{label}</strong>
            {Object.entries(v).map(([p, n]) => <label key={p} className="small">{p}<input name={p} type="number" min={1} defaultValue={n} /></label>)}
            <button>Save</button>
          </form>
        )
      })}
      <form className="card row wrap" onSubmit={(e) => { e.preventDefault(); const fd = new FormData(e.currentTarget); void save({ message_thread_open_days: Number(fd.get('d')), max_daily_upload_bytes_per_user: Math.round(Number(fd.get('u')) * 1024 ** 2), deidentify_on_ingest: fd.get('x') === 'on' }) }}>
        <label className="small">Messages open for (days after report)<input name="d" type="number" min={1} defaultValue={data.message_thread_open_days as number} /></label>
        <label className="small">Upload limit per person per 24 hours (MB)<input name="u" type="number" min={1} step={1} defaultValue={Math.round((data.max_daily_upload_bytes_per_user as number) / 1024 ** 2)} /></label>
        <label className="check small"><input name="x" type="checkbox" defaultChecked={data.deidentify_on_ingest as boolean} />De-identify DICOM on upload</label>
        <button>Save</button>
      </form>
      <section className="card">
        <h3>Report templates</h3>
        <ul className="files">{templates?.map((t) => (
          <li key={t.id}>{t.name} · {t.modality} {t.body_part} · {t.active ? 'active' : 'inactive'}
            <button className="link small" onClick={async () => { await put(`/admin/report-templates/${t.id}`, { ...t, active: !t.active }); reloadT() }}>{t.active ? 'Deactivate' : 'Activate'}</button></li>
        ))}</ul>
      </section>
    </>
  )
}

/** FR-VER-02 / FR-VER-04: one license's state, as the administrator needs to see it. */
function LicenseBadge({ verified, declined, expiresOn }: { verified: boolean; declined: boolean; expiresOn: string | null }) {
  if (expiresOn && expiresOn < new Date().toISOString().slice(0, 10)) return <span className="badge v-expired">expired</span>
  if (declined) return <span className="badge v-rejected">declined</span>
  return verified ? <span className="badge v-approved">verified</span> : <span className="badge v-pending">not checked</span>
}

const countryName = (c: string | null) => (c === 'ET' ? 'Ethiopia' : c === 'US' ? 'United States' : c ?? '')
