/** FR-SUB-08: the submitter's cases (and a radiologist's own cases), newest first, with their status. */
import { useState } from 'react'
import { Link } from 'react-router'
import { useMe } from '../../auth/AuthProvider'
import { ErrorBox, Loading, PriorityBadge, StatusBadge, useLoad } from '../../components/ui'
import { get } from '../../lib/api'
import { fmtTime } from '../../lib/format'
import { MODALITY_LABEL, type CaseSummary } from '../../lib/types'
import { t } from '../../lib/i18n'

type Filter = 'all' | 'active' | 'reported' | 'draft'
const ACTIVE = ['submitted', 'ingesting', 'queued', 'claimed', 'in_review']
const REPORTED = ['reported', 'amended']
const NEEDS_YOU = ['draft', 'ingest_failed']
const FILTERS: { id: Filter; label: string; match: (c: CaseSummary) => boolean }[] = [
  { id: 'all', label: 'All', match: () => true },
  { id: 'active', label: 'In progress', match: (c) => ACTIVE.includes(c.status) },
  { id: 'reported', label: 'Report ready', match: (c) => REPORTED.includes(c.status) },
  { id: 'draft', label: 'Needs images', match: (c) => NEEDS_YOU.includes(c.status) },
]

export function CaseList({ path = '/cases', title = 'My cases' }: { path?: string; title?: string }) {
  const me = useMe()
  const submitter = me.role === 'patient' || me.role === 'physician'
  const { data, error, reload } = useLoad(() => get<CaseSummary[]>(path), [path], 30_000)
  const [filter, setFilter] = useState<Filter>('all')
  const shown = data?.filter(FILTERS.find((f) => f.id === filter)!.match)

  return (
    <>
      <header className="page-head">
        <div>
          <h1>{t(title)}</h1>
          <p className="page-sub">
            {submitter ? t('Every Scan you have sent, with its status and report.') : t('Cases you have claimed or reported.')}
          </p>
        </div>
        {/* the empty state has its own New case button, so show this one only when there are cases */}
        {submitter && data && data.length > 0 && <Link className="button primary" to="/cases/new"><IconPlus /> {t('New case')}</Link>}
      </header>

      <ErrorBox error={error} retry={reload} />
      {!data && !error && <Loading what="Loading cases" />}

      {data && data.length > 0 && (
        <div className="case-filters" role="group" aria-label={t('Show')}>
          {FILTERS.map((f) => {
            const n = data.filter(f.match).length
            return (
              <button key={f.id} className={`chip${filter === f.id ? ' on' : ''}`} aria-pressed={filter === f.id} onClick={() => setFilter(f.id)}>
                {t(f.label)}<span className="chip-n">{n}</span>
              </button>
            )
          })}
        </div>
      )}

      {data?.length === 0 && (
        <div className="empty-state">
          <span className="empty-icon" aria-hidden="true"><IconScan /></span>
          <h2>{t('No cases yet')}</h2>
          {submitter ? (
            <>
              <p>{t('Send your first Scan and our radiologist on duty will read it.')}</p>
              <Link className="button primary" to="/cases/new"><IconPlus /> {t('New case')}</Link>
            </>
          ) : <p>{t('Cases you claim from the queue appear here.')}</p>}
        </div>
      )}
      {shown?.length === 0 && data!.length > 0 && <p className="muted filter-empty">{t('No cases match this filter.')}</p>}

      <ul className="case-cards">
        {shown?.map((c) => (
          <li key={c.id}>
            <Link to={`/cases/${c.id}`} className={`case-card prio-edge-${c.priority}`}>
              <div className="case-card-top">
                <span className="case-no">{c.case_number}</span>
                <PriorityBadge p={c.priority} />
              </div>
              <strong className="case-patient">{c.patient_name}</strong>
              <span className="case-scan"><IconScan /> {t(MODALITY_LABEL[c.modality] ?? c.modality)} · {t(titleCase(c.body_part))}</span>
              <div className="case-card-foot">
                <StatusBadge s={c.status} />
                <span className="case-time">{fmtTime(c.reported_at ?? c.submitted_at ?? c.created_at, me.timezone)}</span>
              </div>
              {NEEDS_YOU.includes(c.status) && submitter && <span className="case-next">{t('Add the images to send it')} <IconArrow /></span>}
            </Link>
          </li>
        ))}
      </ul>
    </>
  )
}

const titleCase = (s: string) => s.charAt(0).toUpperCase() + s.slice(1).toLowerCase()

const svg = { width: 18, height: 18, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const, 'aria-hidden': true }
export const IconPlus = () => <svg {...svg}><path d="M12 5v14M5 12h14" /></svg>
export const IconArrow = () => <svg {...svg} width={16} height={16}><path d="M5 12h14M13 6l6 6-6 6" /></svg>
export const IconScan = () => <svg {...svg}><rect x="3" y="3" width="18" height="18" rx="2.5" /><path d="M12 6.5v11M9 8.5c-1.5.5-2.5 2-2.5 3.5M15 8.5c1.5.5 2.5 2 2.5 3.5M8.5 13.5h7M9 16h6" /></svg>
