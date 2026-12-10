import { useEffect, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { useAuth, useMe } from '../auth/AuthProvider'
import { get, patch, post } from '../lib/api'
import { subscribe } from '../lib/realtime'
import { fmtTime } from '../lib/format'
import type { Notification } from '../lib/types'
import { useLoad } from './ui'
import { Logo } from './Logo'
import { LangSwitch, lang, onLangChange, t, useLang } from '../lib/i18n'

const NAV: Record<string, [string, string][]> = {
  // "New case" is the primary button on the cases page, not a second menu item.
  patient: [['/cases', 'My cases']],
  physician: [['/cases', 'Cases']],
  radiologist: [['/queue', 'Queue'], ['/my-cases', 'My cases'], ['/assistant', 'AI assistant'], ['/profile', 'Profile & schedule']],
  admin: [['/admin', 'Dashboard'], ['/admin/radiologists', 'Radiologists'], ['/admin/cases', 'Cases'],
    ['/admin/users', 'Users'], ['/admin/audit', 'Audit log'], ['/assistant', 'AI assistant'], ['/admin/settings', 'Settings']],
}

const URGENT = new Set(['queue.emergency', 'case.escalated', 'report.critical'])

export const ROLE_LABEL: Record<string, string> = { patient: 'Patient', physician: 'Referring physician', radiologist: 'Radiologist', admin: 'Administrator' }
const initials = (name: string) => name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join('')
const IconBell = () => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.94 1.94 0 0 0 3.4 0" />
  </svg>
)

export function Layout() {
  const me = useMe()
  const { signOut } = useAuth()
  const [menu, setMenu] = useState(false)
  // Full-screen pages (the AI assistant) fill the window below the header and scroll inside.
  const full = useLocation().pathname === '/assistant'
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
      <header className={`topbar${menu ? ' menu-open' : ''}`}>
        <Link to="/" className="brand" aria-label="Tiragn home"><Logo /></Link>
        <button className="menu-btn" aria-expanded={menu} aria-label={menu ? t('Close menu') : t('Open menu')} onClick={() => setMenu(!menu)}>
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
            {menu ? <path d="M6 6l12 12M18 6L6 18" /> : <path d="M4 7h16M4 12h16M4 17h16" />}
          </svg>
        </button>
        <nav className={menu ? 'open' : ''} onClick={() => setMenu(false)}>
          {NAV[me.role].map(([to, label]) => <NavLink key={to} to={to} end>{t(label)}</NavLink>)}
        </nav>
        <div className="top-right">
          {chooses && <LangSwitch className="topbar-lang" />}
          <Bell tz={me.timezone} />
          <Account name={me.full_name} email={me.email} role={t(ROLE_LABEL[me.role])} onSignOut={signOut} />
        </div>
      </header>
      <main className="content"><Outlet /></main>
    </div>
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
