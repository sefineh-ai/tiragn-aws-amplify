/** FR-Q-01..05, FR-CLM-01/02/05: live queue, emergency first; one-click atomic claim; one case at a time. */
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { useMe } from '../../auth/AuthProvider'
import { Empty, ErrorBox, Loading, PriorityBadge, useLoad } from '../../components/ui'
import { ApiError, get, post } from '../../lib/api'
import { fmtMinutes } from '../../lib/format'
import { subscribe } from '../../lib/realtime'
import { MODALITIES, MODALITY_LABEL, SUBSPECIALTIES, type QueueItem } from '../../lib/types'
import { Bilingual } from '../../components/Bilingual'

export function Queue() {
  const me = useMe()
  const nav = useNavigate()
  const [filters, setFilters] = useState({ modality: '', priority: '', subspecialty: '' })
  const qs = new URLSearchParams(Object.entries(filters).filter(([, v]) => v)).toString()
  const { data, error, reload } = useLoad(() => get<{ on_duty: boolean; cases: QueueItem[] }>(`/queue?${qs}`), [qs], 15_000)
  const [msg, setMsg] = useState('')
  const mine = useLoad(() => get<{ case_id: string }[]>('/me/claims'), [], 15_000)
  const current = mine.data?.[0]?.case_id
  useEffect(() => subscribe((ev) => { if (ev.startsWith('queue.') || ev === 'case.escalated') reload() }), [reload])

  const status = me.radiologist?.verification_status
  if (status && status !== 'approved') {
    return (
      <Empty>
        {status === 'pending' && <>Your account is waiting for verification. <Link to="/profile">Check your profile and license</Link>.</>}
        {status === 'rejected' && <>Your application was not approved: {me.radiologist?.rejection_reason}. <Link to="/profile">Update it</Link>.</>}
        {status === 'expired' && <>Your license has expired. <Link to="/profile">Upload the renewed license</Link>.</>}
      </Empty>
    )
  }
  if (!me.radiologist) return <Empty>Complete <Link to="/profile">your profile and license</Link> to see the queue.</Empty>

  async function claim(id: string) {
    try {
      await post(`/cases/${id}/claim`)
      nav(`/cases/${id}`)
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : 'Could not claim.')
      reload()
      mine.reload()
    }
  }
  return (
    <>
      <div className="row between wrap">
        <h1>Queue</h1>
        {data && <span className={`badge ${data.on_duty ? 'on' : 'off'}`}>{data.on_duty ? '● On duty' : '○ Off duty'}</span>}
      </div>
      <div className="filters row wrap">
        <select value={filters.modality} onChange={(e) => setFilters({ ...filters, modality: e.target.value })} aria-label="Modality">
          <option value="">All modalities</option>{MODALITIES.map((m) => <option key={m} value={m}>{MODALITY_LABEL[m]}</option>)}
        </select>
        <select value={filters.priority} onChange={(e) => setFilters({ ...filters, priority: e.target.value })} aria-label="Priority">
          <option value="">All priorities</option><option value="emergency">Emergency</option><option value="urgent">Urgent</option><option value="routine">Routine</option>
        </select>
        <select value={filters.subspecialty} onChange={(e) => setFilters({ ...filters, subspecialty: e.target.value })} aria-label="Subspecialty">
          <option value="">All subspecialties</option>{SUBSPECIALTIES.map((s) => <option key={s}>{s}</option>)}
        </select>
      </div>
      {current ? (
        <div className="card notice row between wrap" role="status">
          <span>You are reading a case. Finish its report, or release it, before you take another.</span>
          <Link className="button primary" to={`/cases/${current}`}>Open your case</Link>
        </div>
      ) : msg && <p className="error" role="alert">{msg}</p>}
      <ErrorBox error={error} retry={reload} />
      {!data && !error && <Loading />}
      {data?.cases.length === 0 && <Empty>The queue is empty. New cases appear here automatically.</Empty>}
      <ul className="queue">
        {data?.cases.map((c) => (
          <li key={c.id} className={`card queue-item prio-${c.priority}${dueClass(c)}`}>
            <div className="row between wrap">
              <div className="row"><PriorityBadge p={c.priority} /><strong>{c.case_number}</strong></div>
              <span className={`small ${c.minutes_to_target != null && c.minutes_to_target < 0 ? 'error' : dueClass(c) ? 'warn' : 'muted'}`}>
                waiting {fmtMinutes(c.minutes_waiting)}
                {c.minutes_to_target != null && (c.minutes_to_target < 0 ? ` · ${fmtMinutes(-c.minutes_to_target)} over target` : ` · ${fmtMinutes(c.minutes_to_target)} to target`)}
              </span>
            </div>
            <div>{c.modality} {c.body_part}{c.subspecialty ? ` · ${c.subspecialty}` : ''} · {c.image_count} images</div>
            {c.clinical_question && <div className="small muted"><Bilingual compact text={c.clinical_question} tr={c.translations?.clinical_question} /></div>}
            <button className="primary" onClick={() => claim(c.id)} disabled={!!current} title={current ? 'Finish your current case first' : undefined}>Claim</button>
          </li>
        ))}
      </ul>
    </>
  )
}

/** FR-SHF-05: highlight cases past their target, and those within a quarter of it (or 30 minutes). */
function dueClass(c: QueueItem): string {
  if (c.minutes_to_target == null) return ''
  if (c.minutes_to_target < 0) return ' overdue'
  const total = c.minutes_to_target + c.minutes_waiting
  return c.minutes_to_target <= Math.max(30, total * 0.25) ? ' near-due' : ''
}
