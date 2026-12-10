/**
 * Public Privacy Policy (/privacy) and Terms of Service (/terms) (FR-WEB-09). Static like the landing
 * page: no API calls. Every statement describes how Tiragn actually works (FR-WEB-03); keep them in step
 * with SRS sections 4 and 8 when a feature changes.
 */
import { useEffect, type ReactNode } from 'react'
import { Link } from 'react-router'
import { Logo } from '../components/Logo'
import { t } from '../lib/i18n'

const UPDATED = '7 December 2026'
/** The address people write to about their data and these terms. */
const CONTACT_EMAIL = 'sefinehtesfa@gmail.com'

function Contact() {
  return CONTACT_EMAIL
    ? <>write to <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a></>
    : <>contact the Tiragn team (a contact address will be published here before launch)</>
}

function LegalPage({ title, lead, children }: { title: string; lead: string; children: ReactNode }) {
  useEffect(() => {
    document.title = `${title} · Tiragn`
    window.scrollTo(0, 0)
  }, [title])
  return (
    <div className="landing legal">
      <header className="lp-nav scrolled">
        <div className="lp-nav-inner">
          <Link to="/" className="lp-logo" aria-label="Tiragn home"><Logo /></Link>
          <Link to="/" className="legal-back">Back to home</Link>
        </div>
      </header>
      <main id="main" className="legal-main">
        <p className="lp-kicker">Updated {UPDATED}</p>
        <h1>{title}</h1>
        <p className="legal-lead">{lead}</p>
        {children}
      </main>
      <SiteFooter />
    </div>
  )
}

const FOOTER_COLUMNS: { title: string; links: { label: string; to: string }[] }[] = [
  {
    title: 'Platform',
    links: [
      { label: 'The problem', to: '/#problem' },
      { label: 'The solution', to: '/#solution' },
      { label: 'How it works', to: '/#how' },
      { label: 'Day and night', to: '/#coverage' },
      { label: 'Safety', to: '/#safety' },
      { label: 'Judge tour', to: '/tour' },
    ],
  },
  {
    title: 'Account',
    links: [
      { label: 'Create account', to: '/sign-up' },
      { label: 'Sign in', to: '/sign-in' },
      { label: 'Reset password', to: '/forgot-password' },
    ],
  },
  {
    title: 'Legal',
    links: [
      { label: 'Privacy Policy', to: '/privacy' },
      { label: 'Terms of Service', to: '/terms' },
    ],
  },
]

/** The site footer, shared by the landing page and the legal pages; section links go back to the landing page. */
const YEAR = new Date().getFullYear()

export function SiteFooter() {
  return (
    <footer className="lp-footer">
      <div className="lp-wrap">
        <div className="lp-footer-top">
          <div className="lp-footer-brand">
            <Link to="/" className="lp-logo" aria-label="Tiragn home"><Logo dark /></Link>
            <p className="lp-footer-tag">{t('Radiology reports for Ethiopia, day and night: day cases read in Ethiopia, night cases read in the United States.')}</p>
            {CONTACT_EMAIL && (
              <p className="lp-footer-contact">
                <span>{t('Contact us')}</span>
                <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>
              </p>
            )}
          </div>
          {FOOTER_COLUMNS.map((col) => (
            <nav key={col.title} className="lp-footer-col" aria-label={t(col.title)}>
              <h2>{t(col.title)}</h2>
              <ul>
                {col.links.map((l) => (
                  <li key={l.to}>{l.to.startsWith('/#') ? <a href={l.to}>{t(l.label)}</a> : <Link to={l.to}>{t(l.label)}</Link>}</li>
                ))}
              </ul>
            </nav>
          ))}
        </div>
        <div className="lp-footer-bottom">
          <p>&copy; {YEAR} {t('Tiragn. Built on AWS Amplify.')}</p>
        </div>
      </div>
    </footer>
  )
}

export function Privacy() {
  return (
    <LegalPage
      title="Privacy Policy"
      lead="This policy explains what Tiragn collects when you use it, why, who can see it and how long it is kept."
    >
      <section>
        <h2>What we collect</h2>
        <ul>
          <li><b>Your account:</b> your name, email address, phone number, password (stored only as a secure hash by the sign-in service), role and time zone.</li>
          <li><b>Radiologist details:</b> license number, issuing authority, country and expiry date, the license document you upload, your CV, any qualifications you add (such as a degree, a specialty certificate, an MSc or a PhD) with their documents, and the hours you choose to read.</li>
          <li><b>Cases:</b> the Scans, photos and documents you upload, the patient details and clinical history you enter, and the reports, addenda and messages written about the case.</li>
          <li><b>Activity records:</b> who opened or changed a case and when, with the device&rsquo;s IP address and browser, kept in an audit log that no one can edit.</li>
          <li><b>Notification records:</b> which emails and text messages were sent and whether they were delivered.</li>
        </ul>
      </section>

      <section>
        <h2>Why we use it</h2>
        <p>We use this information only to run the service: to sign you in, send each case to a qualified radiologist on duty, deliver the signed report, alert the referring physician to a critical finding, verify radiologists&rsquo; licenses, keep the service secure, and measure how quickly reports are delivered.</p>
        <p>We do not sell your information, show advertising, or use advertising or analytics trackers.</p>
      </section>

      <section>
        <h2>Who can see a case</h2>
        <p>A case is visible only to the person who submitted it, its referring physician, the radiologist who claimed or signed it, and Tiragn administrators, and this rule is checked by the server on every request.</p>
        <p>Radiologists waiting in the reading queue see a summary without the patient&rsquo;s name until they claim the case, and every view of a case is recorded in the audit log.</p>
      </section>

      <section>
        <h2>Where it is stored and how it is protected</h2>
        <p>Tiragn runs on Amazon Web Services in the European Union (Stockholm, Sweden, and medical images in Ireland), and night cases are read by radiologists in the United States, who view the images there through the secure viewer.</p>
        <p>All traffic is encrypted, files and the database are encrypted at rest, medical images are reachable only through an access-checking proxy, download links expire within 15 minutes, and every account can turn on two-factor sign-in.</p>
      </section>

      <section>
        <h2>Services that process data for us</h2>
        <p>Amazon Web Services hosts the application, sign-in, database, files and medical images, translates text between Amharic and English through Amazon Translate (the clinical history, messages and signed reports, stored beside the original), sends email through Amazon SES and sends text messages through AWS End User Messaging; if another provider is ever needed to reach Ethiopian phone numbers, it will be named here before it is used.</p>
      </section>

      <section>
        <h2>How long we keep it</h2>
        <p>Signed reports and the audit log are kept as a medical record and cannot be deleted through the application, while retention periods for images and reports are set by the administrators and will follow Ethiopian regulatory guidance before any clinical use.</p>
      </section>

      <section>
        <h2>Your choices and rights</h2>
        <p>You can update your profile and choose how each kind of notification reaches you in Settings, and you can ask us for a copy of your information or to close your account; to do so, <Contact />.</p>
      </section>

      <section>
        <h2>Changes to this policy</h2>
        <p>When this policy changes, we update the date at the top of this page.</p>
      </section>
    </LegalPage>
  )
}

export function Terms() {
  return (
    <LegalPage
      title="Terms of Service"
      lead="These terms apply to everyone who creates an account on Tiragn: patients, referring physicians, radiologists and administrators."
    >
      <section>
        <h2>The service</h2>
        <p>Tiragn connects people who need a radiology report with licensed radiologists: day cases are read by radiologists in Ethiopia and night cases by radiologists in the United States, and the signed report is delivered back through Tiragn.</p>
      </section>

      <section>
        <h2>Not for emergencies</h2>
        <p>Tiragn does not replace emergency care, so if a patient&rsquo;s life is at risk, go to the nearest hospital or call emergency services instead of waiting for a report.</p>
      </section>

      <section>
        <h2>Your account</h2>
        <p>You must give accurate information, keep your password and two-factor device to yourself, and tell us at once if you think someone else has used your account; you are responsible for what is done with it.</p>
      </section>

      <section>
        <h2>Uploading Scans</h2>
        <p>Upload only Scans you are entitled to share, for a patient who has agreed to the reading, and with clinical details that are accurate to the best of your knowledge.</p>
      </section>

      <section>
        <h2>Radiologists</h2>
        <p>Radiologists must hold a valid license where they practice, keep it current in their profile, read only cases they are qualified to read, and sign only reports they wrote and stand behind.</p>
        <p>Each report is the professional opinion of the radiologist who signed it, and the referring physician remains responsible for the patient&rsquo;s care.</p>
      </section>

      <section>
        <h2>Acceptable use</h2>
        <p>Do not try to see cases you are not part of, break or overload the service, upload harmful files, or use Tiragn for anything unlawful; we may suspend an account that does.</p>
      </section>

      <section>
        <h2>Availability</h2>
        <p>We work to keep Tiragn available day and night, but we cannot promise it will never be interrupted, and turnaround times are goals, not guarantees.</p>
      </section>

      <section>
        <h2>Liability</h2>
        <p>Tiragn is provided as it is, and to the extent the law allows, the Tiragn team is not liable for losses caused by delays, interruptions or decisions made from a report.</p>
      </section>

      <section>
        <h2>Privacy</h2>
        <p>How we handle your information is described in the <Link to="/privacy">Privacy Policy</Link>, which is part of these terms.</p>
      </section>

      <section>
        <h2>Changes and contact</h2>
        <p>We may update these terms and will change the date at the top of this page when we do; for questions, <Contact />.</p>
      </section>
    </LegalPage>
  )
}
