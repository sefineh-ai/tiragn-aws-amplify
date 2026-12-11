/**
 * Hand-written SVG charts for the admin dashboard (dataviz skill: thin marks, 4px rounded
 * data-ends, 2px surface gaps, hairline grid, hover tooltips, legend for >= 2 series, and a
 * table view for every chart). Palette validated with the skill's validator:
 * blue #257de0 = Ethiopia / day, orange #f47230 = United States / night. Orange is under 3:1
 * on white, so values are always labelled or available in the table view.
 */
import { IconAlert, IconCheck } from './ui'
import { useState, type ReactNode } from 'react'
import { fmtMinutes } from '../lib/format'

const C = { et: '#257de0', us: '#f47230', grid: '#e6e6e6', axis: '#666666', text: '#191919', none: '#d9d9d9' }

function ChartCard({ title, subtitle, legend, table, children }: {
  title: string; subtitle?: string; legend?: { label: string; color: string; texture?: boolean }[]
  table: { head: string[]; rows: (string | number)[][] }; children: ReactNode
}) {
  const [showTable, setShowTable] = useState(false)
  return (
    <section className="card chart">
      <header className="chart-head">
        <div>
          <h3>{title}</h3>
          {subtitle && <p className="muted small">{subtitle}</p>}
        </div>
        <button className="link small" onClick={() => setShowTable(!showTable)} aria-pressed={showTable}>
          {showTable ? 'Show chart' : 'Show table'}
        </button>
      </header>
      {legend && !showTable && (
        <ul className="legend">
          {legend.map((l) => (
            <li key={l.label}>
              <span className={`swatch${l.texture ? ' textured' : ''}`} style={{ background: l.texture ? undefined : l.color }} />
              {l.label}
            </li>
          ))}
        </ul>
      )}
      {showTable ? (
        <div className="table-wrap">
          <table>
            <thead><tr>{table.head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
            <tbody>{table.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody>
          </table>
        </div>
      ) : children}
    </section>
  )
}

function Tooltip({ tip }: { tip: { x: number; y: number; text: string } | null }) {
  if (!tip) return null
  return <div className="tooltip" style={{ left: tip.x, top: tip.y }} role="status">{tip.text}</div>
}

/** Column path: 4px rounded top, square at the baseline. */
function column(x: number, y: number, w: number, h: number, r = 4) {
  if (h <= 0) return ''
  const rr = Math.min(r, h, w / 2)
  return `M${x},${y + h}V${y + rr}Q${x},${y} ${x + rr},${y}H${x + w - rr}Q${x + w},${y} ${x + w},${y + rr}V${y + h}Z`
}
/** Bar path: 4px rounded right end, square at the left baseline. */
function bar(x: number, y: number, w: number, h: number, r = 4) {
  if (w <= 0) return ''
  const rr = Math.min(r, w, h / 2)
  return `M${x},${y}H${x + w - rr}Q${x + w},${y} ${x + w},${y + rr}V${y + h - rr}Q${x + w},${y + h} ${x + w - rr},${y + h}H${x}Z`
}

/** Top of a minutes axis: a round time whose half also reads well (0, 1 h, 2 h; not 1 h 40 min). */
const niceMinutes = (v: number) =>
  [10, 20, 30, 60, 120, 240, 360, 480, 720, 1440, 2880].find((m) => m >= v) ?? Math.ceil(v / 2880) * 2880
/** Top of a count axis: an even number, so the middle gridline is a whole number too. */
const niceCount = (v: number) => {
  if (v <= 2) return 2
  const p = 10 ** Math.floor(Math.log10(v))
  return [1, 2, 4, 6, 10].map((m) => m * p).filter((m) => m % 2 === 0).find((m) => m >= v) ?? 10 * p
}

/** 24 columns of median turnaround by hour of submission (Ethiopian time); day hours blue, night orange. */
export function HourlyTurnaround({ hours }: { hours: { hour: number; count: number; median_minutes: number | null }[] }) {
  const [tip, setTip] = useState<{ x: number; y: number; text: string } | null>(null)
  const W = 720, H = 220, L = 78, B = 28, T = 12 // L fits labels such as "4 h 10 min"
  const max = niceMinutes(Math.max(0, ...hours.map((h) => h.median_minutes ?? 0)))
  const band = (W - L) / 24
  const bw = Math.min(24, band - 2)
  const y = (v: number) => T + (H - T - B) * (1 - v / max)
  const isDay = (h: number) => h >= 8 && h < 20 // same split as the logo and landing page (FR-WEB-08)
  return (
    <ChartCard
      title="Turnaround by hour of submission"
      subtitle="Median minutes from upload to signed report, by the hour the case arrived (Ethiopian time)"
      legend={[{ label: 'Day 08:00–20:00 (Ethiopia reads)', color: C.et }, { label: 'Night (United States reads)', color: C.us }]}
      table={{ head: ['Hour', 'Cases', 'Median'], rows: hours.map((h) => [`${String(h.hour).padStart(2, '0')}:00`, h.count, fmtMinutes(h.median_minutes)]) }}
    >
      <div className="chart-box" onMouseLeave={() => setTip(null)}>
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Median turnaround by hour of day">
          {[0, 0.5, 1].map((f) => (
            <g key={f}>
              <line x1={L} x2={W} y1={y(max * f)} y2={y(max * f)} stroke={C.grid} strokeWidth={1} />
              <text x={L - 6} y={y(max * f) + 4} textAnchor="end" className="tick">{fmtMinutes(max * f)}</text>
            </g>
          ))}
          {hours.map((h) => {
            const x = L + h.hour * band + (band - bw) / 2
            const v = h.median_minutes ?? 0
            return (
              <g key={h.hour}>
                <path d={column(x, y(v), bw, y(0) - y(v))} fill={isDay(h.hour) ? C.et : C.us} />
                {h.hour % 3 === 0 && <text x={x + bw / 2} y={H - 10} textAnchor="middle" className="tick">{String(h.hour).padStart(2, '0')}</text>}
                <rect x={L + h.hour * band} y={T} width={band} height={H - T - B} fill="transparent"
                  onMouseMove={(e) => setTip({ x: e.nativeEvent.offsetX + 12, y: e.nativeEvent.offsetY - 8,
                    text: `${String(h.hour).padStart(2, '0')}:00 · ${h.count} cases · median ${fmtMinutes(h.median_minutes)}` })} />
              </g>
            )
          })}
        </svg>
        <Tooltip tip={tip} />
      </div>
    </ChartCard>
  )
}

/** Horizontal bars: median turnaround per priority with the target as a tick. */
export function PriorityTurnaround({ data, targets }: {
  data: Record<string, { count: number; median_minutes: number | null; p90_minutes: number | null }>
  targets: Record<string, number>
}) {
  const rows = (['emergency', 'urgent', 'routine'] as const).map((p) => ({ p, ...data[p], target: targets[p] }))
  return (
    <ChartCard
      title="Turnaround by priority"
      subtitle="Median against the target; the dark tick is the target"
      table={{ head: ['Priority', 'Cases', 'Median', '90th percentile', 'Target'], rows: rows.map((r) => [r.p, r.count, fmtMinutes(r.median_minutes), fmtMinutes(r.p90_minutes), fmtMinutes(r.target)]) }}
    >
      <div className="hbars">
        {rows.map((r) => {
          const max = Math.max(r.target ?? 1, r.median_minutes ?? 0) * 1.15
          const pct = ((r.median_minutes ?? 0) / max) * 100
          const tgt = ((r.target ?? 0) / max) * 100
          const met = r.median_minutes != null && r.target != null && r.median_minutes <= r.target
          return (
            <div className="hbar-row" key={r.p} title={`${r.p}: median ${fmtMinutes(r.median_minutes)}, target ${fmtMinutes(r.target)}`}>
              <span className="hbar-label">{r.p[0].toUpperCase() + r.p.slice(1)}</span>
              <svg viewBox="0 0 100 20" preserveAspectRatio="none" className="hbar-svg" aria-hidden>
                <path d={bar(0, 4, pct, 12, 2)} fill={C.et} />
                <line x1={tgt} x2={tgt} y1={0} y2={20} stroke={C.text} strokeWidth={0.8} vectorEffect="non-scaling-stroke" />
              </svg>
              <span className="hbar-value">
                {fmtMinutes(r.median_minutes)}
                {r.median_minutes != null && <span className={`status ${met ? 'good' : 'bad'}`}>{met ? <><IconCheck size={12} /> within target</> : <><IconAlert size={12} /> over target</>}</span>}
              </span>
            </div>
          )
        })}
      </div>
    </ChartCard>
  )
}

/** Day vs night: the headline claim that night cases are reported as fast as day cases. */
export function DayNight({ data }: { data: Record<'day' | 'night', { count: number; median_minutes: number | null; p90_minutes: number | null }> }) {
  const max = Math.max(data.day.median_minutes ?? 0, data.night.median_minutes ?? 0, 1) * 1.1
  const rows = [
    { key: 'day', label: 'Day (Ethiopia)', color: C.et, ...data.day },
    { key: 'night', label: 'Night (United States)', color: C.us, ...data.night },
  ]
  return (
    <ChartCard
      title="Day vs night turnaround"
      subtitle="Median minutes; night = 20:00–08:00 Ethiopian time"
      legend={rows.map((r) => ({ label: r.label, color: r.color }))}
      table={{ head: ['Shift', 'Cases', 'Median', '90th percentile'], rows: rows.map((r) => [r.label, r.count, fmtMinutes(r.median_minutes), fmtMinutes(r.p90_minutes)]) }}
    >
      <div className="hbars">
        {rows.map((r) => (
          <div className="hbar-row" key={r.key}>
            <span className="hbar-label">{r.label}</span>
            <svg viewBox="0 0 100 20" preserveAspectRatio="none" className="hbar-svg" aria-hidden>
              <path d={bar(0, 4, ((r.median_minutes ?? 0) / max) * 100, 12, 2)} fill={r.color} />
            </svg>
            <span className="hbar-value">{fmtMinutes(r.median_minutes)} <span className="muted small">({r.count} cases)</span></span>
          </div>
        ))}
      </div>
    </ChartCard>
  )
}

/** FR-SHF-06 / FR-ADM-04: 24-hour coverage bar in Ethiopian time, stacked by country, gaps textured. */
export function CoverageBar({ hours, date }: {
  hours: { hour: number; on_duty: number; by_country: { ET: number; US: number }; uncovered: boolean }[]
  date: string
}) {
  const [tip, setTip] = useState<{ x: number; y: number; text: string } | null>(null)
  const W = 720, H = 120, T = 8, B = 26
  const band = W / 24
  const max = Math.max(1, ...hours.map((h) => h.on_duty))
  const unit = (H - T - B) / max
  const gaps = hours.filter((h) => h.uncovered).length
  return (
    <ChartCard
      title="24-hour coverage"
      subtitle={`Radiologists on duty each hour, ${date}, Ethiopian time. ${gaps ? `${gaps} uncovered hour${gaps > 1 ? 's' : ''}.` : 'Every hour is covered.'}`}
      legend={[{ label: 'Ethiopia', color: C.et }, { label: 'United States', color: C.us }, { label: 'No one on duty', color: C.none, texture: true }]}
      table={{ head: ['Hour', 'Ethiopia', 'United States', 'Total'], rows: hours.map((h) => [`${String(h.hour).padStart(2, '0')}:00`, h.by_country.ET, h.by_country.US, h.on_duty]) }}
    >
      <div className="chart-box" onMouseLeave={() => setTip(null)}>
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Radiologist coverage by hour">
          <defs>
            <pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
              <rect width="6" height="6" fill="#f2f2f2" />
              <line x1="0" y1="0" x2="0" y2="6" stroke={C.none} strokeWidth="3" />
            </pattern>
          </defs>
          <line x1={0} x2={W} y1={H - B} y2={H - B} stroke={C.grid} />
          {hours.map((h) => {
            const x = h.hour * band + 1
            const w = band - 2 // 2px surface gap between adjacent columns
            const etH = h.by_country.ET * unit
            const usH = h.by_country.US * unit
            const base = H - B
            return (
              <g key={h.hour}>
                {h.uncovered ? (
                  <rect x={x} y={T} width={w} height={base - T} fill="url(#hatch)" rx={2} />
                ) : (
                  <>
                    <rect x={x} y={base - etH} width={w} height={Math.max(0, etH - (usH ? 1 : 0))} fill={C.et} />
                    {usH > 0 && <path d={column(x, base - etH - usH, w, usH - (etH ? 1 : 0))} fill={C.us} />}
                  </>
                )}
                {h.hour % 3 === 0 && <text x={x + w / 2} y={H - 8} textAnchor="middle" className="tick">{String(h.hour).padStart(2, '0')}</text>}
                <rect x={h.hour * band} y={0} width={band} height={H} fill="transparent"
                  onMouseMove={(e) => setTip({ x: e.nativeEvent.offsetX + 12, y: e.nativeEvent.offsetY - 8,
                    text: h.uncovered ? `${String(h.hour).padStart(2, '0')}:00 · no one on duty`
                      : `${String(h.hour).padStart(2, '0')}:00 · Ethiopia ${h.by_country.ET} · United States ${h.by_country.US}` })} />
              </g>
            )
          })}
        </svg>
        <Tooltip tip={tip} />
      </div>
    </ChartCard>
  )
}

/** Cases submitted and reported per day (single series each, two small charts side by side). */
export function CasesPerDay({ days }: { days: { date: string; submitted: number; reported: number }[] }) {
  const [tip, setTip] = useState<{ x: number; y: number; text: string } | null>(null)
  const W = 720, H = 160, L = 36, B = 24, T = 10
  const max = niceCount(Math.max(1, ...days.map((d) => d.submitted)))
  const band = (W - L) / Math.max(1, days.length)
  const bw = Math.min(24, Math.max(2, band - 2))
  const y = (v: number) => T + (H - T - B) * (1 - v / max)
  const every = Math.ceil(days.length / 8)
  return (
    <ChartCard
      title="Cases submitted per day"
      table={{ head: ['Day', 'Submitted', 'Reported'], rows: days.map((d) => [d.date, d.submitted, d.reported]) }}
    >
      <div className="chart-box" onMouseLeave={() => setTip(null)}>
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Cases submitted per day">
          {[0, 0.5, 1].map((f) => (
            <g key={f}>
              <line x1={L} x2={W} y1={y(max * f)} y2={y(max * f)} stroke={C.grid} />
              <text x={L - 6} y={y(max * f) + 4} textAnchor="end" className="tick">{max * f}</text>
            </g>
          ))}
          {days.map((d, i) => {
            const x = L + i * band + (band - bw) / 2
            return (
              <g key={d.date}>
                <path d={column(x, y(d.submitted), bw, y(0) - y(d.submitted))} fill={C.et} />
                {i % every === 0 && <text x={x + bw / 2} y={H - 6} textAnchor="middle" className="tick">{d.date.slice(5)}</text>}
                <rect x={L + i * band} y={T} width={band} height={H - T - B} fill="transparent"
                  onMouseMove={(e) => setTip({ x: e.nativeEvent.offsetX + 12, y: e.nativeEvent.offsetY - 8, text: `${d.date} · ${d.submitted} submitted · ${d.reported} reported` })} />
              </g>
            )
          })}
        </svg>
        <Tooltip tip={tip} />
      </div>
    </ChartCard>
  )
}
