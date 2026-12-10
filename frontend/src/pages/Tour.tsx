/**
 * Public judge tour (/tour): realistic sample cases on the live platform, seen as each role sees
 * them, with no sign-in. Everything comes from GET /api/v1/tour and the DICOMweb proxy, which
 * serves tour studies without a token and nothing else. Images: TCIA LIDC-IDRI (CC BY 3.0).
 */
import { useEffect, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { CasesPerDay, CoverageBar, DayNight, HourlyTurnaround, PriorityTurnaround } from '../components/Charts'
import { Bilingual } from '../components/Bilingual'
import { Logo } from '../components/Logo'
import { VerifiedBadge } from '../components/VerifiedBadge'
import { ErrorBox, Loading, PriorityBadge, useLoad } from '../components/ui'
import { get } from '../lib/api'
import { fmtMinutes, fmtShare, fmtTime } from '../lib/format'
import type { Translations } from '../lib/types'
import { SiteFooter } from './Legal'
import { Viewer } from './radiologist/Viewer'

type Stats = { count: number; median_minutes: number | null; p90_minutes: number | null }
interface Person { name: string; role: string; timezone: string; country: string }
interface Summary {
  key: string; case_number: string; modality: string; body_part: string; priority: string; status: string
  clinical_history: string; clinical_question: string; translations?: Translations
  submitted_at: string; queued_at: string | null; claimed_at: string | null; reported_at: string | null; target_due_at: string | null
  night: boolean; turnaround_minutes: number | null; claimed_after_minutes: number | null; target_minutes: number | null
  radiologist: Person | null; physician_read_at: string | null; impression: string | null
  studies: { study_instance_uid: string; series_count: number; instance_count: number }[]
}
interface Story extends Summary {
  timeline: { status: string; at: string }[]
  submitter: Person | null
  report: { sections: Record<string, string>; critical_finding: boolean; signed_at: string | null; sha256: string | null; hash_verified: boolean; pdf_url: string | null; translations?: Translations } | null
  sms_preview: string
}
interface TourData {
  story: Story | null
  waiting: Summary | null
  completed: Summary[]
  inbox: { title: string; body: string; case_number: string; sent_at: string; read_at: string | null }[]
  physician: Person | null
  radiologists: (Person & { shift: [string, string] | null; reports: number })[]
  targets: Record<string, number>
  attribution: { dataset: string; license: string; url: string }
  platform: {
    turnaround: { overall: Stats; by_priority: Record<string, Stats>; by_hour_of_submission: (Stats & { hour: number })[]; day_vs_night: Record<'day' | 'night', Stats & { within_target: number }> }
    cases_per_day: { date: string; submitted: number; reported: number }[]
    coverage: { date: string; hours: { hour: number; on_duty: number; by_country: { ET: number; US: number }; uncovered: boolean }[] }
  } | null
}

const ADDIS = 'Africa/Addis_Ababa'
const STEP_LABEL: Record<string, string> = {
  submitted: 'Referral sent from Addis Ababa',
  ingesting: 'Images checked and de-identified',
  queued: 'Placed at the top of the queue',
  claimed: 'Claimed by our radiologist in the United States',
  in_review: 'Reading started',
  reported: 'Report signed and sent to the physician',
}
const SECTION_ORDER = ['technique', 'comparison', 'findings', 'impression']
const clock = (iso: string | null | undefined, tz: string) => fmtTime(iso, tz, { dateStyle: undefined, timeStyle: 'short' })
const day = (iso: string | null | undefined, tz: string) => fmtTime(iso, tz, { dateStyle: undefined, timeStyle: undefined, weekday: 'short', day: 'numeric', month: 'short' })
const place = (tz: string) => (tz === ADDIS ? 'Addis Ababa' : tz.split('/').pop()?.replace(/_/g, ' ') ?? tz)
const ago = (iso: string | null) => (iso ? Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 60000)) : null)

/** "HH:MM" in `tz` today, shown in Addis Ababa time. */
function inAddis(hhmm: string, tz: string) {
  const now = new Date()
  const offset = (zone: string) => {
    const p = Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: zone, hourCycle: 'h23', year: 'numeric', month: 'numeric', day: 'numeric', hour: 'numeric', minute: 'numeric' }).formatToParts(now).map((x) => [x.type, x.value]))
    return (Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute) - now.getTime()) / 60000
  }
  const [h, m] = hhmm.split(':').map(Number)
  const mins = (((h * 60 + m + offset(ADDIS) - offset(tz)) % 1440) + 1440) % 1440
  return `${String(Math.floor(mins / 60)).padStart(2, '0')}:${String(Math.round(mins % 60)).padStart(2, '0')}`
}

const CHAPTERS = [
  ['referral', 'The referral'],
  ['team', 'On duty'],
  ['images', 'The reading'],
  ['report', 'The report'],
  ['queue', 'The queue'],
  ['cases', 'Case history'],
  ['dashboard', 'The dashboard'],
  ['built', 'Architecture'],
] as const

export function Tour() {
  const { data, error, reload } = useLoad(() => get<TourData>('/tour'))
  const [active, setActive] = useState<string>('referral')
  useEffect(() => { document.title = 'Tour · Tiragn' }, [])
  useEffect(() => {
    if (!data) return
    const io = new IntersectionObserver(
      (entries) => entries.forEach((e) => e.isIntersecting && setActive(e.target.id)),
      { rootMargin: '-40% 0px -55% 0px' },
    )
    CHAPTERS.forEach(([id]) => { const el = document.getElementById(id); if (el) io.observe(el) })
    return () => io.disconnect()
  }, [data])

  return (
    <div className="landing tour">
      <header className="lp-nav scrolled">
        <div className="lp-nav-inner">
          <Link to="/" className="lp-logo" aria-label="Tiragn home"><Logo /></Link>
          <div className="row">
            <Link to="/" className="legal-back">Home</Link>
            <Link to="/sign-up" className="button primary small">Create account</Link>
          </div>
        </div>
      </header>
      <main id="main">
        {error ? <div className="tour-wrap tour-pad"><ErrorBox error={error} retry={reload} /></div>
          : !data ? <div className="tour-wrap tour-pad"><Loading what="Loading the tour" /></div>
          : !data.story ? <div className="tour-wrap tour-pad"><p className="muted">The tour cases are being prepared. Please check back in a few minutes.</p></div>
          : <Story data={data} c={data.story} active={active} />}
      </main>
      <SiteFooter />
    </div>
  )
}

function Story({ data, c, active }: { data: TourData; c: Story; active: string }) {
  const rad = c.radiologist
  const radTz = rad?.timezone ?? 'America/New_York'
  const target = c.target_minutes ?? data.targets[c.priority]
  const p = data.platform
  const slices = c.studies.reduce((n, s) => n + s.instance_count, 0)
  return (
    <>
      <section className="tour-hero">
        <div className="tour-wrap tour-hero-grid">
          <div>
            <p className="lp-eyebrow">Product tour · No sign-in required</p>
            <h1>A {clock(c.submitted_at, ADDIS)} emergency in Addis Ababa, reported in {fmtMinutes(c.turnaround_minutes)}.</h1>
            <p className="tour-lead">
              Follow a chest CT from the moment it is sent at night in Addis Ababa to the signed report our radiologist
              in New York returns. Each step shows the live platform as the referring physician, our radiologists and
              our administrators see it.
            </p>
            <div className="tour-hero-actions">
              <a href="#referral" className="button primary">Start the tour</a>
              <a href="#dashboard" className="button tour-ghost">See the dashboard</a>
            </div>
          </div>
          <div className="tour-clocks" aria-label="The same minute in two cities">
            <div className="tour-clock night">
              <span className="tour-clock-ico" aria-hidden="true">{IconMoon}</span>
              <div><span className="tour-clock-city">Addis Ababa</span><strong>{clock(c.submitted_at, ADDIS)}</strong><span className="tour-clock-note">The scan is sent</span></div>
            </div>
            <div className="tour-clock-link" aria-hidden="true"><span /></div>
            <div className="tour-clock day">
              <span className="tour-clock-ico" aria-hidden="true">{IconSun}</span>
              <div><span className="tour-clock-city">{place(radTz)}</span><strong>{clock(c.submitted_at, radTz)}</strong><span className="tour-clock-note">Our radiologist is on shift</span></div>
            </div>
            <div className="tour-clock-case">
              <PriorityBadge p={c.priority} />
              <span>{c.case_number} · {c.modality} {c.body_part} · {slices} slices</span>
            </div>
          </div>
        </div>
        <div className="tour-wrap">
          <div className="tour-facts">
            <div><strong>{clock(c.submitted_at, ADDIS)}</strong><span>scan sent, Addis Ababa time</span></div>
            <div><strong>{c.claimed_after_minutes ?? '—'} min</strong><span>until our radiologist claimed the case</span></div>
            <div><strong>{fmtMinutes(c.turnaround_minutes)}</strong><span>from upload to signed report</span></div>
            <div><strong>{fmtMinutes(target)}</strong><span>target for an emergency case</span></div>
          </div>
        </div>
      </section>

      <nav className="tour-chapters" aria-label="Tour sections">
        <ol className="tour-wrap">
          {CHAPTERS.map(([id, label], n) => (
            <li key={id}><a href={`#${id}`} aria-current={active === id ? 'step' : undefined}><span>{String(n + 1).padStart(2, '0')}</span>{label}</a></li>
          ))}
        </ol>
      </nav>

      <Chapter id="referral" n={1} who="Referring physician" title="An emergency referral at 2 a.m.">
        <p className="tour-intro">
          {c.submitter?.name}, a referring physician in Addis Ababa, sends a chest CT for a patient admitted during the night
          and marks it as an emergency. Tiragn sets a {fmtMinutes(target)} target for the signed report.
          {c.translations?.clinical_history && <> The referral is written in Amharic. Our radiologists in the United States
          read it in English, translated by Amazon Translate, with the original beside it.</>}
        </p>
        <div className="tour-referral">
          <div className="tour-referral-head">
            <span className="tour-avatar" aria-hidden="true">{initials(c.submitter?.name)}</span>
            <div><strong>{c.submitter?.name}</strong><span>Referring physician · Addis Ababa</span></div>
            <PriorityBadge p="emergency" />
          </div>
          <dl className="tour-dl">
            <dt>Case</dt><dd>{c.case_number} · {c.modality} {c.body_part}</dd>
            <dt>Clinical history</dt><dd><Bilingual text={c.clinical_history} tr={c.translations?.clinical_history} /></dd>
            <dt>Question</dt><dd><Bilingual text={c.clinical_question} tr={c.translations?.clinical_question} /></dd>
            <dt>Images</dt><dd>{slices} CT slices</dd>
          </dl>
        </div>
        <Highlights items={[
          [IconWifi, 'Built for slow connections', 'Images upload directly to Amazon S3 in 5 MB parts. If the connection drops, the upload resumes from the last completed part.'],
          [IconShield, 'Private by design', 'Patient names and identifiers are removed from the images on arrival, and every view is recorded in the audit log.'],
          [IconTalk, 'Amharic and English', 'What is written in Amharic reaches our radiologists with an English translation beside it. The original is never replaced, and every translation is marked as the work of Amazon Translate.'],
        ]} />
      </Chapter>

      <Chapter id="team" n={2} who="Our radiologists" title="While Addis Ababa sleeps, our radiologists in the United States are on shift">
        <p className="tour-intro">
          When it is {clock(c.submitted_at, ADDIS)} in Addis Ababa, it is {clock(c.submitted_at, radTz)} in {place(radTz)}. The case
          goes straight to the top of the queue for each of our on-duty radiologists who read chest CT. If no one claims an emergency
          within 10 minutes, a timer set for that exact minute in Amazon EventBridge Scheduler escalates it to the administrators
          and to all of our eligible radiologists who are on duty or have opted in to escalations.
        </p>
        <div className="tour-split">
          <div className="tour-panel">
            <h3 className="tour-h3">The night, minute by minute</h3>
            <ol className="tour-timeline">
              {c.timeline.map((s) => (
                <li key={s.status} className={s.status === 'reported' ? 'done' : ''}>
                  <span className="tour-when"><strong>{clock(s.at, ADDIS)}</strong> Addis Ababa<span className="muted"> · {clock(s.at, radTz)} {place(radTz)}</span></span>
                  <span>{STEP_LABEL[s.status] ?? s.status}</span>
                </li>
              ))}
            </ol>
            {c.turnaround_minutes != null && target ? <TargetBar tat={c.turnaround_minutes} target={target} /> : null}
          </div>
          <div className="tour-panel">
            <h3 className="tour-h3">Our radiologists and their shifts</h3>
            <ul className="tour-team">
              {data.radiologists.map((r) => (
                <li key={r.name}>
                  <span className={`tour-flag ${r.country.toLowerCase()}`}>{r.country}</span>
                  <span><strong>{r.name}<VerifiedBadge size={15} /></strong><span className="small muted">
                    {r.shift ? <> {r.shift[0]}–{r.shift[1] === '00:00' ? '24:00' : r.shift[1]} {place(r.timezone)}{r.timezone !== ADDIS && <> ({inAddis(r.shift[0], r.timezone)}–{inAddis(r.shift[1], r.timezone)} Addis Ababa)</>}</> : null}
                    {' · '}{r.reports} reports</span></span>
                </li>
              ))}
            </ul>
          </div>
        </div>
        {p && <CoverageBar hours={p.coverage.hours} date={p.coverage.date} />}
      </Chapter>

      <Chapter id="images" n={3} who="Our radiologists" title="Reading the images">
        <p className="tour-intro">
          This is the diagnostic viewer our radiologists use, loaded with this case's images. Scroll through the slices, adjust
          the window and take measurements. The browser never connects to the image store: every image request passes through
          our DICOMweb proxy, which first checks that the person may see this case.
        </p>
        <ViewerPoster slices={slices} label={`${c.modality} ${c.body_part} · ${c.case_number}`}>
          <Viewer studies={asStudies(c)} defaultMode="ohif" />
        </ViewerPoster>
        <p className="small muted">
          Images: <a href={data.attribution.url} target="_blank" rel="noreferrer">{data.attribution.dataset}</a> research collection, {data.attribution.license}.
        </p>
      </Chapter>

      <Chapter id="report" n={4} who="Referring physician" title="The signed report reaches the referring physician">
        {c.report?.translations?.impression && (
          <p>
            {c.submitter?.name ?? 'The referring physician'} reads Tiragn in Amharic, so the report arrives in Amharic,
            translated by Amazon Translate, with our radiologist's signed English beside it.
          </p>
        )}
        {c.report && (
          <div className="tour-report-grid">
            <article className="tour-card tour-report">
              <header className="tour-report-head">
                <div><span className="tour-report-kicker">Radiology report</span><strong>{c.case_number} · {c.modality} {c.body_part}</strong></div>
                <span className={`badge ${c.report.hash_verified ? 'verified' : 'off'}`}>{c.report.hash_verified ? 'Integrity verified' : 'Integrity not verified'}</span>
              </header>
              {SECTION_ORDER.filter((k) => c.report?.sections[k]).map((k) => (
                <section key={k}><h4>{k[0].toUpperCase() + k.slice(1)}</h4><p><Bilingual text={c.report?.sections[k] ?? ''} tr={c.report?.translations?.[k]} /></p></section>
              ))}
              <footer className="tour-report-foot">
                <span className="tour-avatar sm" aria-hidden="true">{initials(rad?.name)}</span>
                <div className="small">Signed by <strong>{rad?.name}</strong><VerifiedBadge size={14} /><br /><span className="muted">{fmtTime(c.report.signed_at, radTz)} ({clock(c.report.signed_at, ADDIS)} in Addis Ababa)</span></div>
                {c.report.pdf_url && <a className="button small primary" href={c.report.pdf_url} target="_blank" rel="noreferrer">Open the signed PDF</a>}
              </footer>
              <p className="tour-hash">SHA-256 {c.report.sha256}</p>
            </article>
            <aside className="tour-aside">
              <div className="tour-phone" aria-label="The SMS the referring physician receives">
                <div className="tour-phone-top"><span>SMS</span><span>{clock(c.report.signed_at, ADDIS)}</span></div>
                <span className="tour-phone-to">To {c.submitter?.name}</span>
                <p className="tour-sms">{c.sms_preview}</p>
              </div>
              <div className="tour-card">
                <h3 className="tour-h3">{data.physician?.name}'s notifications</h3>
                <ul className="tour-inbox">
                  {data.inbox.slice(0, 5).map((n) => (
                    <li key={n.case_number} className={n.read_at ? '' : 'unread'}>
                      <span>{n.title}</span>
                      <span className="small muted">{day(n.sent_at, ADDIS)} {clock(n.sent_at, ADDIS)}{n.read_at ? ' · opened' : ''}</span>
                      {!n.read_at && <span className="badge new">New</span>}
                    </li>
                  ))}
                </ul>
                <p className="small muted">The physician has not opened the 2 a.m. report yet. It will be waiting at the top of their notifications in the morning.</p>
              </div>
            </aside>
          </div>
        )}
        <Highlights items={[
          [IconKey, 'Confirmed at signing', 'Our radiologist re-enters their password to sign, plus their two-factor code when it is enabled.'],
          [IconLock, 'Locked after signing', 'A signed report cannot be edited. Any correction is issued as a separate, signed addendum.'],
          [IconCheck, 'Tamper-evident', 'A SHA-256 fingerprint is recomputed every time the report is shown, so any change is detected.'],
        ]} />
        <p className="small muted">The findings in these reports are derived from nodule outlines drawn by expert readers in the LIDC-IDRI collection.</p>
      </Chapter>

      {data.waiting && <WaitingChapter w={data.waiting} />}

      <Chapter id="cases" n={6} who="Case history" title="Ten days of cases, day and night">
        <p className="tour-intro">
          Over the past ten days, day cases were read by our radiologists in Ethiopia and night cases by our radiologists in the
          United States. Each card shows who read the case and how its turnaround compares with the target.
        </p>
        <div className="tour-cases">
          {data.completed.map((r) => {
            const ok = r.turnaround_minutes != null && r.target_minutes != null && r.turnaround_minutes <= r.target_minutes
            const pct = r.turnaround_minutes != null && r.target_minutes ? Math.min(100, (r.turnaround_minutes / r.target_minutes) * 100) : 0
            return (
              <article key={r.case_number} className={`tour-case ${r.night ? 'night' : 'day'}`}>
                <header>
                  <span className={`tour-shift ${r.night ? 'night' : 'day'}`}>{r.night ? IconMoon : IconSun}{r.night ? 'Night' : 'Day'}</span>
                  <span className="muted small">{day(r.submitted_at, ADDIS)} · {clock(r.submitted_at, ADDIS)}</span>
                  <PriorityBadge p={r.priority} />
                </header>
                <p className="tour-case-imp">{r.impression}</p>
                <div className="tour-case-foot">
                  <span className={`tour-flag sm ${(r.radiologist?.country ?? '').toLowerCase()}`}>{r.radiologist?.country}</span>
                  <span className="tour-case-who"><strong>{r.radiologist?.name}</strong><span>{r.case_number}</span></span>
                  <span className={`tour-case-tat ${ok ? 'ok' : 'late'}`}><strong>{fmtMinutes(r.turnaround_minutes)}</strong><span>of {fmtMinutes(r.target_minutes)}</span></span>
                </div>
                <div className="tour-case-bar" aria-hidden="true"><span className={ok ? 'ok' : 'late'} style={{ width: `${pct}%` }} /></div>
              </article>
            )
          })}
        </div>
      </Chapter>

      {p && (
        <Chapter id="dashboard" n={7} who="Administrators" title="The administrators' dashboard">
          <p className="tour-intro">
            This is the dashboard our administrators use, calculated from the cases on this page. Night cases are those sent
            between 20:00 and 08:00 Addis Ababa time. Because the night brings a different mix of emergencies and routine
            cases, the fair comparison is the share of each that was reported within its priority's target.
          </p>
          <div className="tiles tour-tiles">
            <div className="tile"><span className="muted small">Median turnaround</span><strong>{fmtMinutes(p.turnaround.overall.median_minutes)}</strong><span className="small muted">{p.turnaround.overall.count} reports</span></div>
            <div className="tile"><span className="muted small">Night cases within target</span><strong>{fmtShare(p.turnaround.day_vs_night.night.within_target, p.turnaround.day_vs_night.night.count)}</strong><span className="small muted">day {fmtShare(p.turnaround.day_vs_night.day.within_target, p.turnaround.day_vs_night.day.count)}</span></div>
            <div className="tile"><span className="muted small">Emergency median</span><strong>{fmtMinutes(p.turnaround.by_priority.emergency?.median_minutes)}</strong><span className="small muted">target {fmtMinutes(data.targets.emergency)}</span></div>
            <div className="tile"><span className="muted small">Waiting now</span><strong>{data.waiting ? 1 : 0}</strong><span className="small muted">in the queue</span></div>
          </div>
          <div className="grid2">
            <DayNight data={p.turnaround.day_vs_night} />
            <PriorityTurnaround data={p.turnaround.by_priority} targets={data.targets} />
          </div>
          <HourlyTurnaround hours={p.turnaround.by_hour_of_submission} />
          <CasesPerDay days={p.cases_per_day} />
        </Chapter>
      )}

      <Chapter id="built" n={8} who="Architecture" title="How it is built">
        <div className="tour-stack">
          {STACK.map(([name, text, tag]) => (
            <div key={name} className="tour-stack-item"><span className="tour-stack-tag">{tag}</span><strong>{name}</strong><p>{text}</p></div>
          ))}
        </div>
      </Chapter>

      <section className="tour-cta">
        <div className="tour-wrap tour-cta-inner">
          <div>
            <h2>Every hour covered, day and night.</h2>
            <p>Send a scan from a hospital, clinic or home in Ethiopia and receive a signed report from our radiologists, at any hour.</p>
          </div>
          <div className="tour-hero-actions">
            <Link to="/sign-up" className="button primary">Create an account</Link>
            <Link to="/" className="button tour-ghost">Back to the home page</Link>
          </div>
        </div>
      </section>
    </>
  )
}

const STACK: [string, string, string][] = [
  ['AWS Amplify Gen 3', 'Hosts this site and the image viewer, runs sign-in with optional two-factor and the PostgreSQL database, and puts AWS WAF in front of them.', 'App'],
  ['AWS Lambda and Amazon API Gateway', 'Seven functions behind an HTTP API and a WebSocket API that brings new cases to our radiologists at once. Each function has a live alias, so any release rolls back with one command.', 'API'],
  ['Amazon SQS', 'Queues image import, report PDFs and notifications, each with a dead-letter queue. Every job is safe to run twice.', 'Jobs'],
  ['Amazon EventBridge Scheduler', 'Sets one timer per case for escalation and claim expiry, to the exact minute, plus daily license and coverage checks.', 'Timers'],
  ['Amazon S3', 'Receives uploads in 5 MB parts that resume after a dropped connection, and keeps the signed PDFs, private and encrypted.', 'Files'],
  ['AWS KMS', 'Holds the key that signs every report, so anyone can check a report against the public key on its verification page.', 'Signing'],
  ['Amazon Translate', 'Translates between Amharic and English, with our clinical term list keeping the medical terms right.', 'Language'],
  ['Amazon EC2 and AWS Systems Manager', 'Run Orthanc, our image server, on an encrypted disk with no SSH. Its password is known only to our Lambda functions, and the image proxy checks access before any request reaches it.', 'Images'],
  ['Amazon SES and AWS End User Messaging', 'Send email in Amharic or English, and text messages for ready reports and critical results.', 'Alerts'],
  ['Amazon CloudWatch, Amazon SNS and AWS X-Ray', 'Structured logs, a dashboard with turnaround by shift, alarms on the queues and on errors, and tracing for every function.', 'Operations'],
  ['AWS CDK, CloudFormation, IAM and Amazon ECR', 'One stack per environment, a least-privilege role for each function, and the PDF function\'s container image.', 'Infrastructure'],
  ['AWS Budgets and AWS Cost Anomaly Detection', 'A monthly budget and a monitor on every AWS service, so an unexpected cost is caught early.', 'Cost'],
]

function Highlights({ items }: { items: [ReactNode, string, string][] }) {
  return (
    <div className="tour-highlights">
      {items.map(([icon, title, text]) => (
        <div key={title} className="tour-highlight"><span className="tour-highlight-ico" aria-hidden="true">{icon}</span><div><strong>{title}</strong><p>{text}</p></div></div>
      ))}
    </div>
  )
}

/** The viewer loads only when asked: no large empty frame, and nothing heavy on a slow link. */
function ViewerPoster({ slices, label, children }: { slices: number; label: string; children: ReactNode }) {
  const [open, setOpen] = useState(false)
  if (open) return <>{children}</>
  return (
    <button type="button" className="tour-poster" onClick={() => setOpen(true)}>
      <span className="tour-poster-grid" aria-hidden="true" />
      <span className="tour-poster-body">
        <span className="tour-poster-play" aria-hidden="true">{IconPlay}</span>
        <strong>Open the diagnostic viewer</strong>
        <span>{label} · {slices} slices · OHIF Viewer</span>
      </span>
    </button>
  )
}

function WaitingChapter({ w }: { w: Summary }) {
  const [open, setOpen] = useState(false)
  const waited = ago(w.queued_at)
  return (
    <Chapter id="queue" n={5} who="Our radiologists" title="A new case in the queue">
      <p className="tour-intro">
        A new referral has just arrived and no one has opened it yet. This is how it appears to each of our on-duty radiologists who
        read chest CT: emergencies first, then the cases that have waited longest.
      </p>
      <div className="tour-card tour-queue-item">
        <div className="row between wrap">
          <span><PriorityBadge p={w.priority} /> <strong>{w.case_number}</strong> · {w.modality} {w.body_part}</span>
          <span className="badge new">Not opened yet</span>
        </div>
        <p className="tour-q">{w.clinical_history} <span className="muted">{w.clinical_question}</span></p>
        <div className="row between wrap small">
          <span>Waiting {waited != null ? `${waited} min` : '—'} · due by {clock(w.target_due_at, ADDIS)} Addis Ababa</span>
          <button type="button" className="ghost small" onClick={() => setOpen((v) => !v)}>{open ? 'Hide images' : 'Preview images'}</button>
        </div>
      </div>
      {open && <Viewer studies={asStudies(w)} defaultMode="quick" />}
      <p className="small muted">Claiming takes one click. Claims are atomic, so two radiologists can never end up reading the same case.</p>
    </Chapter>
  )
}

function asStudies(c: Summary) {
  return c.studies.map((s, i) => ({ id: `${c.key}-${i}`, study_instance_uid: s.study_instance_uid, image_set_id: null, series_count: s.series_count, instance_count: s.instance_count, ingest_status: 'imported', ingest_error: null }))
}

function Chapter({ id, n, who, title, children }: { id: string; n: number; who: string; title: string; children: ReactNode }) {
  return (
    <section id={id} className="tour-chapter" aria-labelledby={`${id}-title`}>
      <div className="tour-wrap">
        <div className="tour-chapter-head">
          <span className="tour-num" aria-hidden="true">{String(n).padStart(2, '0')}</span>
          <div><p className="lp-kicker">{who}</p><h2 id={`${id}-title`}>{title}</h2></div>
        </div>
        {children}
      </div>
    </section>
  )
}

function TargetBar({ tat, target }: { tat: number; target: number }) {
  const pct = Math.min(100, (tat / target) * 100)
  return (
    <div className="tour-target" role="img" aria-label={`Reported in ${fmtMinutes(tat)} against a ${fmtMinutes(target)} target`}>
      <div className="tour-target-track"><div className="tour-target-fill" style={{ width: `${pct}%` }} /></div>
      <div className="row between small"><span>Reported in <strong>{fmtMinutes(tat)}</strong></span><span className="muted">target {fmtMinutes(target)}</span></div>
    </div>
  )
}

const initials = (name?: string | null) => (name ?? '').replace(/^Dr\.?\s+/, '').split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join('')
const svg = { width: 18, height: 18, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const }
const IconMoon = <svg {...svg}><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" /></svg>
const IconSun = <svg {...svg}><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></svg>
const IconWifi = <svg {...svg}><path d="M5 12.5a10 10 0 0 1 14 0M8.5 16a5 5 0 0 1 7 0M2 9a15 15 0 0 1 20 0" /><circle cx="12" cy="19.5" r="1" fill="currentColor" /></svg>
const IconTalk = <svg {...svg}><path d="M3 5h12v8H8l-5 4z" /><path d="M15 9h6v8l-4-3h-6v-1" /></svg>
const IconShield = <svg {...svg}><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" /></svg>
const IconKey = <svg {...svg}><circle cx="7.5" cy="15.5" r="4.5" /><path d="M10.7 12.3L21 2M16 7l3 3M19 4l2 2" /></svg>
const IconLock = <svg {...svg}><rect x="4" y="11" width="16" height="10" rx="2" /><path d="M8 11V7a4 4 0 0 1 8 0v4" /></svg>
const IconCheck = <svg {...svg}><path d="M20 6L9 17l-5-5" /></svg>
const IconPlay = <svg {...svg} width={26} height={26}><path d="M7 4l13 8-13 8z" fill="currentColor" /></svg>
