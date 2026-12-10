/**
 * Public landing page at / (FR-WEB-01..06). Static: no API calls, so it loads on a slow connection
 * and while the backend is paused. Every claim describes a feature that exists (FR-SUB, FR-CLM,
 * FR-SHF, FR-NTF, FR-SEC); no invented statistics. Photos: docs/image-credits.md.
 */
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { useAuth } from '../auth/AuthProvider'
import type { Me } from '../lib/types'
import { Logo } from '../components/Logo'
import { Account, ROLE_LABEL } from '../components/Layout'
import { SiteFooter } from './Legal'
import { LangSwitch, lang, t } from '../lib/i18n'

const SECTIONS = [
  { id: 'problem', label: 'The problem' },
  { id: 'solution', label: 'The solution' },
  { id: 'how', label: 'How it works' },
  { id: 'coverage', label: 'Day and night' },
  { id: 'safety', label: 'Safety' },
]

const APP_LINK: Record<Me['role'], string> = {
  patient: 'My cases',
  physician: 'Cases',
  radiologist: 'Reading queue',
  admin: 'Dashboard',
}

const HOURS = Array.from({ length: 24 }, (_, h) => h)
/** Example schedule in Ethiopian time (EAT): Ethiopia 08:00-20:00, United States 20:00-08:00. */
const isDay = (h: number) => h >= 8 && h < 20

export function Landing() {
  const { state, signOut } = useAuth()
  const signedIn = state.status === 'ready' || state.status === 'onboarding' || state.status === 'unverified' || state.status === 'suspended'
  const appLink = t(state.status === 'ready' ? APP_LINK[state.me.role] : 'Continue')
  const am = lang() === 'am'

  return (
    <div className="landing">
      <a href="#main" className="lp-skip">{t('Skip to content')}</a>
      <NavBar signedIn={signedIn} appLink={appLink} me={state.status === 'ready' ? state.me : null} onSignOut={signOut} />

      <section className="lp-hero" aria-labelledby="hero-title">
        <div className="lp-hero-media">
          <Photo
            name="hero-team" widths={[640, 1280]} priority sizes="(min-width: 900px) 50vw, 100vw" width={1280} height={695}
            alt="Three radiologists review a CT Scan, a chest X-ray and brain MRI images at their workstations."
          />
        </div>
        <div className="lp-hero-inner">
          <p className="lp-eyebrow">{t('Teleradiology for Ethiopia')}</p>
          {am
            ? <h1 id="hero-title"><span className="lp-h1-line">{hl('*የራዲዮሎጂ ባለሙያዎቻችን*')}</span> <span className="lp-h1-line">{hl('*ምስልዎን* ቀንም ሌሊትም ያነባሉ።')}</span></h1>
            : <h1 id="hero-title"><span className="lp-h1-line">Our <span className="lp-hl">Radiologists</span> read</span> <span className="lp-h1-line">your <S />, day and night.</span></h1>}
          <p className="lp-lead">
            {am
              ? hl('የኤክስሬይ፣ የሲቲ ወይም የኤምአርአይ *ምስልዎን* ከሆስፒታል፣ ከክሊኒክ ወይም ከቤትዎ ይላኩ። የራዲዮሎጂ ባለሙያዎቻችን ጉዳይዎን በጥንቃቄ መርምረው የተፈረመ ሪፖርት ይልኩልዎታል። አስቸኳይ ነገር ካገኙ ወዲያውኑ ኢሜይልም ይደርስዎታል።')
              : <>Upload your X-ray, CT or MRI <S /> from a hospital, clinic or home. Our radiologists study your case carefully, then send you a signed report. If they find something critical, you also get an email right away.</>}
          </p>
          {!signedIn && (
            <div className="lp-actions">
              <Link to="/sign-up" className="button lp-btn-light">{t('Send a Scan')}</Link>
              <Link to="/sign-in" className="button lp-btn-outline">{t('Sign in')}</Link>
            </div>
          )}
          <p className="lp-tour-link"><Link to="/tour">{t('Take the tour: follow a 2 a.m. emergency from upload to signed report. No sign-in required.')}</Link></p>
        </div>
      <Ticker />
      </section>

      <main id="main">
        {/* The problem (FR-WEB-02). Figures: Mekonen et al., Ethiop J Health Sci 2024 (FR-WEB-03: sourced only). */}
        <section id="problem" className="lp-problem" aria-labelledby="problem-title">
          <div className="lp-wrap">
            <p className="lp-kicker lp-kicker-light">{t('The problem')}</p>
            <h2 id="problem-title" className="lp-big">
              {am
                ? <>ለእያንዳንዱ <span className="lp-big-num">350,000</span> ሰው <span className="lp-big-num">አንድ</span> የራዲዮሎጂ ባለሙያ ብቻ።</>
                : <><span className="lp-big-num">One</span> radiologist for every <span className="lp-big-num">350,000</span> people.</>}
            </h2>
            {/* verbatim from the cited study (FR-WEB-03); its own reference marker "(7)" is left out */}
            <figure className="lp-quote">
              <blockquote cite="https://pmc.ncbi.nlm.nih.gov/articles/PMC11674759/">
                <p>“Ethiopia’s estimated population is around 120 million, yet the radiologist-to-population ratio is alarmingly low at 1:350,000.”</p>
              </blockquote>
              <figcaption>
                Mekonen et al., <a href="https://pmc.ncbi.nlm.nih.gov/articles/PMC11674759/" target="_blank" rel="noopener noreferrer">“Artificial Intelligence in Radiology for Ethiopia”</a>, <i>Ethiopian Journal of Health Sciences</i>, 2024.
              </figcaption>
            </figure>
          </div>
        </section>

        {/* The solution (FR-WEB-02). */}
        <section id="solution" className="lp-section lp-solution" aria-labelledby="solution-title">
          <div className="lp-wrap">
            <div className="lp-solution-head">
              <p className="lp-kicker">{t('The solution')}</p>
              {am
                ? <h2 id="solution-title" className="lp-solution-title">{hl('*ምስሉን* ይላኩ፤')} <em>ታካሚውን አይደለም።</em></h2>
                : <h2 id="solution-title" className="lp-solution-title">Send the <S />, <em>not the patient.</em></h2>}
            </div>
            <p className="lp-solution-lead">
              {am
                ? hl('አንድ ደህንነቱ የተጠበቀ መድረክ በመጠባበቅ ላይ ያለውን እያንዳንዱን *ምስል* በሥራ ላይ ካለ ብቁ የራዲዮሎጂ ባለሙያ ጋር ያገናኛል፤ ባሉት የራዲዮሎጂ ባለሙያዎች ብሔራዊ የራዲዮሎጂ አገልግሎት ይገነባል።')
                : <>One secure platform connects every waiting <S /> with our qualified radiologists on duty, building a national
              radiology service from the radiologists who already exist.</>}
            </p>
            {/* The idea of the headline as a flow: the scan travels, the patient does not. */}
            <ol className="lp-flow" aria-label={t('How a Scan reaches our radiologists and the report comes back')}>
              <li className="lp-node">
                <div className="lp-node-icon" aria-hidden="true"><IconScan /></div>
                <h3>{am ? hl('*ምስሉ*') : <>The <S /></>}</h3>
                <p>{t('Uploaded from a hospital, clinic or home with nothing more than a web browser.')}</p>
                <ScanToken />
                <span className="lp-courier" aria-hidden="true" />
              </li>
              <li className="lp-node lp-node-hub">
                <div className="lp-node-icon" aria-hidden="true"><img src="/logo-mark-dark.svg" alt="" width={56} height={56} /></div>
                <h3>{t('Tiragn')}</h3>
                <p>{am ? <>በሥራ ላይ ላለው የራዲዮሎጂ ባለሙያ ይልከዋል፦ <b>የቀን ጉዳዮች</b> በኢትዮጵያ፣ <b>የሌሊት ጉዳዮች</b> በአሜሪካ።</> : <>Sends it to our radiologists on duty: <b>day cases</b> in Ethiopia, <b>night cases</b> in the United States.</>}</p>
                <ScanToken />
              </li>
              <li className="lp-node">
                <div className="lp-node-icon" aria-hidden="true"><IconLaptop /></div>
                <h3>{t('Our radiologists')}</h3>
                <p>{t('Read it and sign the report from a laptop, wherever they are.')}</p>
              </li>
            </ol>
            <dl className="lp-facts">
              <Fact value={t('24 hours')} text={t('Day cases are read in Ethiopia; night cases in the United States.')} />
              <Fact value={t('In minutes')} text={t('An unclaimed Emergency case alerts all of our eligible radiologists.')} />
              <Fact value={t('1 text message')} text={t('Critical findings reach the referring physician by SMS once the report is signed.')} />
            </dl>
          </div>
        </section>

        <section id="how" className="lp-section" aria-labelledby="how-title">
          <div className="lp-wrap">
            <SectionHead id="how-title" kicker={t('How it works')} title={t('From the scanner to a signed report')} />
            <ol className="lp-steps">
              <Step n={1} title={t('Upload')} icon={<IconUpload />}>
                {t('Add DICOM files, a ZIP or photos of the films, and the upload picks up where it stopped if the connection drops.')}
              </Step>
              <Step n={2} title={t('Read')} icon={<IconEye />}>
                {t('Our radiologist on duty claims the case and opens the images in a secure viewer, with Emergency cases always at the top of the queue.')}
              </Step>
              <Step n={3} title={t('Report')} icon={<IconDoc />}>
                {t('Our radiologist signs the report. You download it as a PDF and can message them with any question.')}
              </Step>
            </ol>
          </div>
        </section>

        <section id="coverage" className="lp-section lp-tint" aria-labelledby="coverage-title">
          <div className="lp-wrap">
            <div className="lp-cov-head">
              <p className="lp-kicker">{t('Day and night')}</p>
              <h2 id="coverage-title" className="lp-cov-title">
                <span className="lp-cov-side lp-cov-day">
                  <span className="lp-cov-label"><IconSun /> {t('Day cases')}</span>
                  <span className="lp-cov-who">{t('Our radiologists in')}</span>
                  <span className="lp-cov-country">{t('Ethiopia')}</span>
                  <span className="lp-sr">.</span>
                </span>{' '}
                <span className="lp-cov-side lp-cov-night">
                  <span className="lp-cov-label"><IconMoon /> {t('Night cases')}</span>
                  <span className="lp-cov-who">{t('Our radiologists in the')}</span>
                  <span className="lp-cov-country">{t('United States')}</span>
                  <span className="lp-sr">.</span>
                </span>
              </h2>
              <p className="lp-cov-text">
                {am
                  ? <>በ<em className="et">ኢትዮጵያ</em> ሌሊት ሲሆን በ<em className="us">አሜሪካ</em> ቀን ወይም ምሽት ነው፤<br className="lp-cov-br" /> ስለዚህ እያንዳንዱ የሌሊት ጉዳይ በዚያው ሌሊት ይነበባል።</>
                  : <>Night in <em className="et">Ethiopia</em> is day or evening in the <em className="us">United States</em>,<br className="lp-cov-br" /> so every night case is read the same night.</>}
              </p>
            </div>
            <div className="lp-duo">
              <figure className="lp-photo-card">
                <Photo
                  name="day-ethiopia" sizes="(min-width: 900px) 540px, 100vw" width={3840} height={2560}
                  alt="Two clinicians in white coats discuss a Scan shown on a monitor in a bright office."
                />
                <figcaption><span className="lp-dot et" aria-hidden="true" /><b>{t('Day cases')}</b> {t('Read by our radiologists in Ethiopia')}</figcaption>
              </figure>
              <figure className="lp-photo-card">
                <Photo
                  name="night-us" sizes="(min-width: 900px) 540px, 100vw" width={3840} height={2160}
                  alt="A doctor works at a computer in a dark office at night."
                />
                <figcaption><span className="lp-dot us" aria-hidden="true" /><b>{t('Night cases')}</b> {t('Read by our radiologists in the United States')}</figcaption>
              </figure>
            </div>
            <CoverageBar />
          </div>
        </section>

        <section id="who" className="lp-section" aria-labelledby="who-title">
          <div className="lp-wrap lp-split">
            <Photo
              name="physician" className="lp-split-img" sizes="(min-width: 900px) 540px, 100vw" width={3840} height={2560}
              alt="A doctor talks with a patient at his desk while taking his blood pressure."
            />
            <div>
              <SectionHead id="who-title" kicker={t('Who it is for')} title={t('Built for the people around each Scan')} />
              <ul className="lp-roles">
                <Role title={t('Patients')} text={t('Send your own Scan and follow it from upload to signed report.')} />
                <Role title={t('Referring physicians')} text={t('Send Scans for your patients, set the priority, and get critical findings by SMS.')} />
                <Role title={t('Radiologists')} text={t('Read day cases from Ethiopia or night cases from the United States, claiming cases and signing reports on the hours you set.')} />
              </ul>
            </div>
          </div>
        </section>

        <section id="safety" className="lp-section lp-tint" aria-labelledby="safety-title">
          <div className="lp-wrap lp-split lp-split-rev">
            <Photo
              name="safety" className="lp-split-img" sizes="(min-width: 900px) 540px, 100vw" width={3840} height={2560}
              alt="Two radiologists review medical images together on computer monitors."
            />
            <div>
              <SectionHead id="safety-title" kicker={t('Safety')} title={t('Medical images stay private')} />
              <ul className="lp-checks">
                <li><b>{t('Verified radiologists.')}</b> {t('An administrator checks every medical license before our radiologists can read.')}</li>
                <li><b>{t('Two-factor sign-in')}</b> {t('for every account that wants it.')}</li>
                <li><b>{t('Access checked on every image.')}</b> {t('Only the people on a case can open its images, and every view is logged.')}</li>
                <li><b>{t('Signed and sealed.')}</b> {t('A signed report cannot be changed; corrections are added as dated addenda.')}</li>
              </ul>
            </div>
          </div>
        </section>

        {!signedIn && (
          <section className="lp-cta" aria-labelledby="cta-title">
            <div className="lp-wrap">
              <h2 id="cta-title">{am ? hl('የመጀመሪያ *ምስልዎን* ዛሬ ይላኩ።') : <>Send your first <S /> today.</>}</h2>
              <p>{t('Create an account as a patient or a referring physician, or apply to join our radiologists with your license.')}</p>
              <div className="lp-actions">
                <Link to="/sign-up" className="button lp-btn-light">{t('Create account')}</Link>
                <Link to="/sign-in" className="button lp-btn-outline">{t('Sign in')}</Link>
              </div>
            </div>
          </section>
        )}
      </main>

      <SiteFooter />
    </div>
  )
}

/** The promise, as a news-style ticker along the bottom edge of the hero image (FR-WEB-02). Every sentence
 * states something Tiragn does (FR-WEB-03). */
const TICKER = [
  'Your Scan doesn’t wait for morning: day cases are read by our radiologists in Ethiopia, and night cases by our radiologists in the United States.',
  'An emergency case that no one claims within minutes alerts all of our eligible radiologists and the administrators at once.',
  'When a report has a critical finding, the referring physician gets a text message as soon as our radiologist signs it.',
  'Every report is written and signed by one of our radiologists, whose medical license an administrator has checked.',
  'Upload from a hospital, clinic or home with only a web browser, and the upload picks up where it stopped if the connection drops.',
  'Send the Scan, not the patient: no long trip to Addis Ababa just to get a report on an X-ray, CT or MRI.',
]
/** Reading speed of the crawl, in pixels per second; the loop's duration follows the text's length. */
const TICKER_SPEED = 80

function Ticker() {
  const group = useRef<HTMLSpanElement>(null)
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    const measure = () => { if (group.current) setSeconds(group.current.offsetWidth / TICKER_SPEED) }
    measure()
    void document.fonts?.ready.then(measure)
    addEventListener('resize', measure)
    return () => removeEventListener('resize', measure)
  }, [])
  // One line scrolling left at a constant speed; the track holds two identical groups and moves by exactly one
  // group, so the loop never jumps. Screen readers read the sentences once; the moving copies are hidden from them.
  return (
    <div className="lp-ticker-wrap">
      {/* the sun (day cases) and the moon (night cases) travel along the band; the sun's rays reach up and down the page */}
      <div className="lp-sky" aria-hidden="true"><span className="lp-sun"><span className="lp-sun-rays" /></span><span className="lp-moon" /></div>
      <div className="lp-ticker">
        <ul className="lp-sr">{TICKER.map((s) => <li key={s}>{t(s)}</li>)}</ul>
        <div className="lp-ticker-track" aria-hidden="true" style={seconds ? { animationDuration: `${seconds}s` } : undefined}>
          {[0, 1].map((k) => (
            <span key={k} ref={k === 0 ? group : undefined} className="lp-ticker-group">
              {TICKER.map((s, i) => <span key={i} className={i % 2 === 0 ? 'lp-ticker-a' : undefined}>{hl(t(s))}</span>)}
            </span>
          ))}
        </div>
      </div>
    </div>
  )
}

/** "Scan" (the medical image) is always capitalized and highlighted in the accent color. */
const S = ({ plural = false }: { plural?: boolean }) => <span className="lp-hl">{plural ? 'Scans' : 'Scan'}</span>
/** Highlight every "Scan" / "Scans" inside a plain string. */
function hl(text: string): ReactNode {
  if (text.includes('*')) { // Amharic: the highlighted word is marked *like this*
    return text.split(/\*([^*]+)\*/).map((p, i) => (i % 2 ? <span key={i} className="lp-hl">{p}</span> : p))
  }
  const parts = text.split(/\b(Scans?)\b/)
  return parts.length === 1 ? text : parts.map((p, i) => (i % 2 ? <S key={i} plural={p === 'Scans'} /> : p))
}

function NavBar({ signedIn, appLink, me, onSignOut }: { signedIn: boolean; appLink: string; me: Me | null; onSignOut: () => void }) {
  const [open, setOpen] = useState(false)
  const [scrolled, setScrolled] = useState(false)

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8)
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open])

  // scroll-spy: the link of the section in view is highlighted
  const [active, setActive] = useState('')
  useEffect(() => {
    const seen = new Map<string, boolean>()
    const io = new IntersectionObserver((entries) => {
      entries.forEach((e) => seen.set(e.target.id, e.isIntersecting))
      setActive(SECTIONS.find((sec) => seen.get(sec.id))?.id ?? '')
    }, { rootMargin: '-45% 0px -50% 0px' })
    SECTIONS.forEach((sec) => { const el = document.getElementById(sec.id); if (el) io.observe(el) })
    return () => io.disconnect()
  }, [])

  const close = () => setOpen(false)
  const toTop = () => { close(); window.scrollTo({ top: 0, behavior: 'smooth' }) }

  return (
    <header className={`lp-nav${scrolled ? ' scrolled' : ''}${open ? ' open' : ''}`}>
      <div className="lp-nav-inner">
        <Link to="/" className="lp-logo" onClick={toTop} aria-label="Tiragn home"><Logo /></Link>
        <button
          type="button" className="lp-menu-btn" aria-expanded={open} aria-controls="lp-menu"
          aria-label={open ? t('Close menu') : t('Open menu')} onClick={() => setOpen((o) => !o)}
        >
          <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
            {open ? <path d="M6 6l12 12M18 6L6 18" /> : <path d="M4 7h16M4 12h16M4 17h16" />}
          </svg>
        </button>
        <nav id="lp-menu" className="lp-menu" aria-label="Main">
          <ul className="lp-links">
            {SECTIONS.map((s) => (
              <li key={s.id}>
                <a href={`#${s.id}`} onClick={close} className={active === s.id ? 'active' : undefined} aria-current={active === s.id ? 'location' : undefined}>{t(s.label)}</a>
              </li>
            ))}
          </ul>
          <div className="lp-nav-actions">
            <LangSwitch className="lp-nav-link" />
            <Link to="/tour" className="lp-nav-link lp-nav-tour" onClick={close}>{t('Take the tour')}</Link>
            {signedIn ? (
              <Link to="/home" className="lp-nav-link lp-nav-app" onClick={close}>
                {appLink}
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" /></svg>
              </Link>
            ) : (
              <>
                <Link to="/sign-in" className="lp-nav-link" onClick={close}>{t('Sign in')}</Link>
                <Link to="/sign-up" className="button primary" onClick={close}>{t('Create account')}</Link>
              </>
            )}
          </div>
        </nav>
        {me && (
          <div className="lp-account">
            <Account name={me.full_name} email={me.email} role={t(ROLE_LABEL[me.role])} onSignOut={onSignOut} home={{ to: '/home', label: appLink }} />
          </div>
        )}
      </div>
    </header>
  )
}

/** Responsive photo: AVIF, then WebP, then JPEG; 640 to 3840 px (4K) wide. The browser picks the
 * smallest file that fills the slot, so phones on slow links never download the 4K version. */
function Photo({ name, alt, sizes, width, height, className, priority = false, widths = [640, 1280, 1920, 3840] }: {
  name: string; alt: string; sizes: string; width: number; height: number; className?: string; priority?: boolean; widths?: number[]
}) {
  const set = (ext: string) => widths.map((w) => `/img/landing/${name}-${w}.${ext} ${w}w`).join(', ')
  return (
    <picture className={className}>
      <source type="image/avif" srcSet={set('avif')} sizes={sizes} />
      <source type="image/webp" srcSet={set('webp')} sizes={sizes} />
      <img
        src={`/img/landing/${name}-${widths.includes(1280) ? 1280 : widths[0]}.jpg`} srcSet={set('jpg')} sizes={sizes} alt={alt}
        width={width} height={height} decoding="async"
        loading={priority ? 'eager' : 'lazy'} fetchPriority={priority ? 'high' : 'auto'}
      />
    </picture>
  )
}

function SectionHead({ id, kicker, title, text }: { id: string; kicker: string; title: string; text?: string }) {
  return (
    <div className="lp-head">
      <p className="lp-kicker">{kicker}</p>
      <h2 id={id}>{hl(title)}</h2>
      {text && <p className="lp-head-text">{text}</p>}
    </div>
  )
}


function Fact({ value, text }: { value: string; text: string }) {
  return <div className="lp-fact"><dt>{value}</dt><dd>{text}</dd></div>
}

function Step({ n, title, icon, children }: { n: number; title: string; icon: ReactNode; children: ReactNode }) {
  return (
    <li className="lp-step">
      <span className="lp-step-icon" aria-hidden="true">{icon}</span>
      <h3><span className="lp-step-n" aria-hidden="true">{String(n).padStart(2, '0')}</span><span className="lp-sr">{t('Step {n}: ', { n })}</span>{title}</h3>
      <p>{children}</p>
    </li>
  )
}

function Role({ title, text }: { title: string; text: string }) {
  return <li className="lp-role"><h3>{title}</h3><p>{hl(text)}</p></li>
}

function CoverageBar() {
  return (
    <figure className="lp-coverage" aria-labelledby="cov-cap">
      <figcaption id="cov-cap">
        <b>{t('Who reads a case, by the hour it arrives')}</b> <span>{t('Ethiopian time, example schedule')}</span>
      </figcaption>
      <div className="lp-bar" role="img" aria-label={t('Day cases, 08:00 to 20:00 Ethiopian time, are read by radiologists in Ethiopia. Night cases, 20:00 to 08:00, are read by radiologists in the United States.')}>
        {HOURS.map((h) => <span key={h} className={isDay(h) ? 'et' : 'us'} />)}
      </div>
      <div className="lp-ticks" aria-hidden="true"><span>00:00</span><span>06:00</span><span>12:00</span><span>18:00</span><span>24:00</span></div>
      <ul className="lp-legend">
        <li><span className="lp-dot et" aria-hidden="true" />{t('Day cases: Ethiopia')}</li>
        <li><span className="lp-dot us" aria-hidden="true" />{t('Night cases: United States')}</li>
      </ul>
    </figure>
  )
}

const svg = { width: 26, height: 26, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const }
/** The scan traveling along the flow: a small DICOM film (animated in CSS, hidden for reduced motion). */
function ScanToken() {
  return (
    <span className="lp-flow-scan" aria-hidden="true">
      <svg viewBox="0 0 28 32" width="28" height="32">
        <rect x="1" y="1" width="26" height="30" rx="3" fill="#0d2630" stroke="#7fbccf" strokeWidth="1.4" />
        <path d="M14 5v15" stroke="#cfe8f0" strokeWidth="1.6" strokeLinecap="round" />
        <path d="M13 8c-3 0-6 1.5-7 4M13 11.5c-3 0-5.5 1.3-6.5 3.5M13 15c-2.6 0-5 1.1-6 3M15 8c3 0 6 1.5 7 4M15 11.5c3 0 5.5 1.3 6.5 3.5M15 15c2.6 0 5 1.1 6 3" stroke="#cfe8f0" strokeWidth="1.2" fill="none" strokeLinecap="round" opacity=".85" />
        <rect x="1" y="22.5" width="26" height="8.5" fill="#025672" />
        <text x="14" y="29" textAnchor="middle" fontSize="6" fontWeight="700" fill="#fff" fontFamily="system-ui, sans-serif">DICOM</text>
      </svg>
    </span>
  )
}

const IconSun = () => <svg {...svg} width={18} height={18} aria-hidden="true"><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></svg>
const IconMoon = () => <svg {...svg} width={18} height={18} aria-hidden="true"><path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z" /></svg>
const IconScan = () => <svg {...svg}><rect x="3" y="3" width="18" height="18" rx="2.5" /><path d="M12 6.5v11M9 8.5c-1.5.5-2.5 2-2.5 3.5M15 8.5c1.5.5 2.5 2 2.5 3.5M8.5 13.5h7M9 16h6" /></svg>
const IconLaptop = () => <svg {...svg}><rect x="4" y="5" width="16" height="11" rx="1.5" /><path d="M2 19h20M9 9.5l2 2 4-4" /></svg>
const IconUpload = () => <svg {...svg}><path d="M12 16V4M7 9l5-5 5 5M4 20h16" /></svg>
const IconEye = () => <svg {...svg}><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z" /><circle cx="12" cy="12" r="3" /></svg>
const IconDoc = () => <svg {...svg}><path d="M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8z" /><path d="M14 3v5h5M9 13h6M9 17h4" /></svg>
