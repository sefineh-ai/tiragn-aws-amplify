/** FR-ADM-04: turnaround (by priority, by hour, day vs night), 24-hour coverage, volume. */
import { useState } from 'react'
import { CasesPerDay, CoverageBar, DayNight, HourlyTurnaround, PriorityTurnaround } from '../../components/Charts'
import { ErrorBox, Loading, useLoad } from '../../components/ui'
import { downloadCsv, get } from '../../lib/api'
import { fmtMinutes, fmtShare } from '../../lib/format'

type Stats = { count: number; median_minutes: number | null; p90_minutes: number | null }
interface Metrics {
  range: { start: string; end: string; timezone: string }
  turnaround: { overall: Stats; by_priority: Record<string, Stats>; by_hour_of_submission: (Stats & { hour: number })[]; day_vs_night: Record<'day' | 'night', Stats & { within_target: number }> }
  cases_per_day: { date: string; submitted: number; reported: number }[]
  cases_per_radiologist: { radiologist_id: string; name: string; country: string | null; reports: number; median_minutes: number | null }[]
  status_counts: Record<string, number>
  coverage: { date: string; hours: { hour: number; on_duty: number; by_country: { ET: number; US: number }; uncovered: boolean }[] }
}

const iso = (d: Date) => d.toISOString().slice(0, 10)
/** The last `days` days, ending today, as [start, end] dates. */
const span = (days: number) => [iso(new Date(Date.now() - days * 86400_000)), iso(new Date())]

export function Dashboard() {
  const [range, setRange] = useState(30)
  const { data: m, error, reload } = useLoad(() => { const [start, end] = span(range); return get<Metrics>(`/admin/metrics?start=${start}&end=${end}`) }, [range], 60_000)
  const { data: settings } = useLoad(() => get<{ target_turnaround_minutes: Record<string, number> }>('/admin/settings'))
  if (error) return <ErrorBox error={error} retry={reload} />
  if (!m) return <Loading what="Loading dashboard" />
  const t = m.turnaround
  const waiting = (m.status_counts.queued ?? 0)
  const inProgress = (m.status_counts.claimed ?? 0) + (m.status_counts.in_review ?? 0)
  return (
    <>
      <div className="row between wrap">
        <h1>Dashboard</h1>
        <div className="row filters">
          <div className="seg" role="group" aria-label="Date range">
            {[7, 30, 90].map((d) => <button key={d} className={range === d ? 'primary' : ''} onClick={() => setRange(d)}>{d} days</button>)}
          </div>
          <button onClick={() => { const [start, end] = span(range); void downloadCsv(`/admin/export/cases.csv?start=${start}&end=${end}`, `tiragn-cases-${start}-${end}.csv`) }}>Export CSV</button>
        </div>
      </div>
      <div className="tiles">
        <div className="tile"><span className="muted small">Median turnaround</span><strong>{fmtMinutes(t.overall.median_minutes)}</strong><span className="small muted">{t.overall.count} reports</span></div>
        <div className="tile"><span className="muted small">Night cases within target</span><strong>{fmtShare(t.day_vs_night.night.within_target, t.day_vs_night.night.count)}</strong><span className="small muted">day {fmtShare(t.day_vs_night.day.within_target, t.day_vs_night.day.count)}</span></div>
        <div className="tile"><span className="muted small">Emergency median</span><strong>{fmtMinutes(t.by_priority.emergency?.median_minutes)}</strong><span className="small muted">target {fmtMinutes(settings?.target_turnaround_minutes.emergency)}</span></div>
        <div className="tile"><span className="muted small">Waiting now</span><strong>{waiting}</strong><span className="small muted">{inProgress} being read</span></div>
      </div>
      <CoverageBar hours={m.coverage.hours} date={m.coverage.date} />
      <div className="grid2">
        <DayNight data={t.day_vs_night} />
        <PriorityTurnaround data={t.by_priority} targets={settings?.target_turnaround_minutes ?? {}} />
      </div>
      <HourlyTurnaround hours={t.by_hour_of_submission} />
      <CasesPerDay days={m.cases_per_day} />
      <section className="card">
        <h3>Radiologists</h3>
        <div className="table-wrap"><table>
          <thead><tr><th>Name</th><th>Country</th><th>Reports</th><th>Median turnaround</th></tr></thead>
          <tbody>{m.cases_per_radiologist.map((r) => (
            <tr key={r.radiologist_id}><td>{r.name}</td><td>{r.country === 'US' ? 'United States' : r.country === 'ET' ? 'Ethiopia' : '—'}</td><td>{r.reports}</td><td>{fmtMinutes(r.median_minutes)}</td></tr>
          ))}</tbody>
        </table></div>
      </section>
    </>
  )
}
