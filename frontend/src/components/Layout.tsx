import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { useAuth, useMe } from '../auth/AuthProvider'
import { get, patch, post } from '../lib/api'
import { subscribe } from '../lib/realtime'
import { fmtTime } from '../lib/format'
import type { Me, Notification } from '../lib/types'
import { useLoad } from './ui'
import { Logo } from './Logo'
import { LangSwitch, lang, onLangChange, t, useLang } from '../lib/i18n'
import { useTitle } from '../lib/title'

/** The pages of each role. Patients and referring physicians have one (their cases), reached from the
 * site menu's app link; our radiologists and the administrators get a row of tabs under the menu. */
const NAV: Record<string, [string, string][]> = {
  patient: [['/cases', 'My cases']],
  physician: [['/cases', 'Cases']],
  radiologist: [['/queue', 'Queue'], ['/my-cases', 'My cases'], ['/assistant', 'AI assistant'], ['/profile', 'Profile & schedule']],
  admin: [['/admin', 'Dashboard'], ['/admin/radiologists', 'Radiologists'], ['/admin/cases', 'Cases'],
    ['/admin/users', 'Users'], ['/admin/audit', 'Audit log'], ['/assistant', 'AI assistant'], ['/admin/settings', 'Settings']],
}

/** The landing page's sections: the site menu on every page links to them. */
export const SECTIONS = [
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

const URGENT = new Set(['queue.emergency', 'case.escalated', 'report.critical'])

export const ROLE_LABEL: Record<string, string> = { patient: 'Patient', physician: 'Referring physician', radiologist: 'Radiologist', admin: 'Administrator' }
const initials = (name: string) => name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join('')
const IconBell = () => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.94 1.94 0 0 0 3.4 0" />
  </svg>
)

/** The browser tab title of a signed-in page; undefined for an address that is not a page. */
function pageTitle(role: Me['role'], path: string): string | undefined {
  const tab = NAV[role].find(([to]) => to === path)
  if (tab) return tab[1]
  if (path === '/cases/new') return 'New case'
  if (path.startsWith('/cases/')) return 'Case'
  if (path === '/settings') return 'Settings'
  return undefined
}

export function Layout() {
  const me = useMe()
  const { pathname } = useLocation()
  // Full-screen pages (the AI assistant) fill the window below the header and scroll inside.
  const full = pathname === '/assistant'
  const page = pageTitle(me.role, pathname)
  useTitle(page === undefined ? undefined : t(page))
  // FR-WEB-10: patients and referring physicians choose Amharic or English, and their text messages
  // and emails follow that choice. Our radiologists and the administrators work in English.
  const chooses = me.role === 'patient' || me.role === 'physician'
  const { setLang } = useLang()
  useEffect(() => {
    if (!chooses) {
      if (lang() !== 'en') setLang('en')
      return
    }
    if (me.language !== lang()) void patch('/me', { language: lang() }).catch(() => {})
    return onLangChange((l) => { void patch('/me', { language: l }).catch(() => {}) })
  }, [me.language, chooses, setLang])
  return (
    <div className={`app${full ? ' app-full' : ''}`}>
      <SiteNav showLang={chooses} extra={<Bell tz={me.timezone} />} />
      {NAV[me.role].length > 1 && (
        <nav className="app-tabs" aria-label={t('Pages')}>
          <div className="app-tabs-inner">
            {NAV[me.role].map(([to, label]) => <NavLink key={to} to={to} end>{t(label)}</NavLink>)}
          </div>
        </nav>
      )}
      <main className="content"><Outlet /></main>
    </div>
  )
}

/** The site menu, the same on every page: the landing page's sections, the language, the tour, and then
 * Sign in and Create account, or, once signed in, the link into the app, the notifications and the
 * account menu. On the landing page the section links scroll; elsewhere they open the landing page there. */
export function SiteNav({ onLanding = false, showLang = true, extra }: { onLanding?: boolean; showLang?: boolean; extra?: ReactNode }) {
  const { state, signOut } = useAuth()
  const signedIn = state.status === 'ready' || state.status === 'onboarding' || state.status === 'unverified' || state.status === 'suspended'
  const me = state.status === 'ready' ? state.me : null
  const appLink = t(me ? APP_LINK[me.role] : 'Continue')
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

  // scroll-spy (landing page only): the link of the section in view is highlighted
  const [active, setActive] = useState('')
  useEffect(() => {
    if (!onLanding) return
    const seen = new Map<string, boolean>()
    const io = new IntersectionObserver((entries) => {
      entries.forEach((e) => seen.set(e.target.id, e.isIntersecting))
      setActive(SECTIONS.find((sec) => seen.get(sec.id))?.id ?? '')
    }, { rootMargin: '-45% 0px -50% 0px' })
    SECTIONS.forEach((sec) => { const el = document.getElementById(sec.id); if (el) io.observe(el) })
    return () => io.disconnect()
  }, [onLanding])

  const close = () => setOpen(false)
  const toTop = () => { close(); if (onLanding) window.scrollTo({ top: 0, behavior: 'smooth' }) }

  return (
    <header className={`lp-nav${scrolled || !onLanding ? ' scrolled' : ''}${open ? ' open' : ''}`}>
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
                {onLanding
                  ? <a href={`#${s.id}`} onClick={close} className={active === s.id ? 'active' : undefined} aria-current={active === s.id ? 'location' : undefined}>{t(s.label)}</a>
                  : <Link to={`/#${s.id}`} onClick={close}>{t(s.label)}</Link>}
              </li>
            ))}
          </ul>
          <div className="lp-nav-actions">
            {showLang && <LangSwitch className="lp-nav-link" />}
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
            {extra}
            <Account name={me.full_name} email={me.email} role={t(ROLE_LABEL[me.role])} onSignOut={signOut} home={{ to: '/home', label: appLink }} />
          </div>
        )}
      </div>
    </header>
  )
}

/** The profile menu: the avatar drops down the user's name, email and role, Settings, and Sign out. */
export function Account({ name, email, role, onSignOut, home }: { name: string; email: string; role: string; onSignOut: () => void; home?: { to: string; label: string } }) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const nav = useNavigate()
  useEffect(() => {
    if (!open) return
    const out = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false) }
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', out)
    document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('mousedown', out); document.removeEventListener('keydown', esc) }
  }, [open])
  const go = (to: string) => { setOpen(false); nav(to) }
  return (
    <div className="account" ref={box}>
      <button className="account-btn" aria-haspopup="menu" aria-expanded={open} aria-label={t('Account menu for {name}', { name })} onClick={() => setOpen(!open)}>
        <span className="avatar" aria-hidden="true">{initials(name)}</span>
        <span className="who-text">{name}<span>{role}</span></span>
        <svg className="caret" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
      </button>
      {open && (
        <div className="account-menu" role="menu">
          <div className="account-id">
            <span className="avatar lg" aria-hidden="true">{initials(name)}</span>
            <div><strong>{name}</strong><span>{email}</span><span className="account-role">{role}</span></div>
          </div>
          {home && (
            <button role="menuitem" className="account-item" onClick={() => go(home.to)}>
              <svg {...ico}><rect x="3" y="3" width="7" height="7" rx="1.5" /><rect x="14" y="3" width="7" height="7" rx="1.5" /><rect x="3" y="14" width="7" height="7" rx="1.5" /><rect x="14" y="14" width="7" height="7" rx="1.5" /></svg>
              {home.label}
            </button>
          )}
          <button role="menuitem" className="account-item" onClick={() => go('/settings')}>
            <svg {...ico}><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" /></svg>
            {t('Settings')}
          </button>
          <button role="menuitem" className="account-item signout-item" onClick={() => { setOpen(false); onSignOut() }}>
            <svg {...ico}><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9" /></svg>
            {t('Sign out')}
          </button>
        </div>
      )}
    </div>
  )
}
const ico = { width: 18, height: 18, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const, 'aria-hidden': true }

function Bell({ tz }: { tz: string }) {
  const [open, setOpen] = useState(false)
  const nav = useNavigate()
  const { data, reload } = useLoad(() => get<Notification[]>('/notifications?limit=20'), [], 30_000)
  // FR-Q-06: a new emergency case, an escalation or a critical result interrupts at once.
  const [alert, setAlert] = useState<{ id: string; title: string; type: string; case_id?: string } | null>(null)
  useEffect(() => subscribe((ev, d) => {
    if (ev !== 'notification.created') return
    reload()
    if (URGENT.has(d?.type)) setAlert(d)
  }), [reload])
  // close on a click or tap anywhere outside the bell and its list, or on Escape (same as the account menu)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const out = (e: PointerEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false) }
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('pointerdown', out)
    document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('pointerdown', out); document.removeEventListener('keydown', esc) }
  }, [open])
  const unread = data?.filter((n) => !n.read_at).length ?? 0
  return (
    <div className="bell" ref={box}>
      {alert && (
        <div className="toast" role="alert">
          <strong>{alert.title}</strong>
          <div className="row">
            {alert.case_id && <button className="primary small" onClick={() => { setAlert(null); nav(alert.type === 'queue.emergency' ? '/queue' : `/cases/${alert.case_id}`) }}>{t('Open')}</button>}
            <button className="link small" onClick={() => setAlert(null)}>{t('Dismiss')}</button>
          </div>
        </div>
      )}
      <button className="link bell-btn" aria-label={t('Notifications, {n} unread', { n: unread })} onClick={async () => {
        setOpen(!open)
        if (!open && unread) { await post('/notifications/read'); reload() }
      }}><IconBell />{unread > 0 && <span className="dot">{unread}</span>}</button>
      {open && (
        <div className="bell-panel">
          {!data?.length && <p className="muted small">{t('No notifications yet.')}</p>}
          {data?.map((n) => (
            <button key={n.id} className={`note ${n.read_at ? '' : 'unread'} ${n.type === 'report.critical' ? 'critical' : ''}`}
              onClick={() => { setOpen(false); if (n.case_id) nav(`/cases/${n.case_id}`) }}>
              <strong>{n.title}</strong><span className="small">{n.body}</span>
              <span className="muted small">{fmtTime(n.created_at, tz)}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
