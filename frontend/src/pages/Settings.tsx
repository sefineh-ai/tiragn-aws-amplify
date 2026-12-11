/**
 * Account settings at /settings, for every role: profile (PATCH /me), notifications (FR-NTF-04,
 * /me/notification-preferences), password (Amplify Gen 3 sign-in changePassword), two-factor status,
 * and sign out. The header's avatar opens this page.
 */
import QRCode from 'qrcode'
import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { authMessage } from '../auth/messages'
import { useAuth, useMe } from '../auth/AuthProvider'
import { ErrorBox, Loading, useLoad } from '../components/ui'
import { ApiError, get, patch, put } from '../lib/api'
import { backend } from '../lib/backend'
import { fmtTime } from '../lib/format'
import type { Me } from '../lib/types'
import { PasswordInput } from '../components/PasswordInput'

type Channel = 'in_app' | 'email' | 'sms'
const CHANNELS: [Channel, string][] = [['in_app', 'In app'], ['email', 'Email'], ['sms', 'Text message']]
/** Notification types each role receives, with plain labels. Critical findings always send a text message (FR-NTF-03). */
const TYPES: Record<string, string> = {
  'report.ready': 'A report is ready',
  'report.critical': 'A report has a critical finding',
  'addendum.ready': 'A report is amended',
  'message.created': 'New message on a case',
  'case.status_changed': 'Case status changes',
  'case.ingest_failed': 'An upload needs attention',
  'queue.emergency': 'An emergency case is waiting',
  'case.escalated': 'A case is escalated',
  'radiologist.decision': 'Your verification decision',
  'license.expiring': 'Your license is expiring',
  'radiologist.pending': 'A radiologist is waiting for review',
  'coverage.gap': 'An hour in the coming week has nobody on duty',
}
const FOR_ROLE: Record<Me['role'], string[]> = {
  patient: ['report.ready', 'report.critical', 'addendum.ready', 'message.created', 'case.status_changed', 'case.ingest_failed'],
  physician: ['report.ready', 'report.critical', 'addendum.ready', 'message.created', 'case.status_changed', 'case.ingest_failed'],
  radiologist: ['queue.emergency', 'case.escalated', 'message.created', 'radiologist.decision', 'license.expiring'],
  admin: ['radiologist.pending', 'coverage.gap', 'case.escalated', 'queue.emergency', 'message.created'],
}
const FORCED: Record<string, Channel[]> = { 'report.critical': ['sms'] }
const ROLE_LABEL: Record<Me['role'], string> = { patient: 'Patient', physician: 'Referring physician', radiologist: 'Radiologist', admin: 'Administrator' }

export function Settings() {
  const me = useMe()
  const { signOut } = useAuth()
  const [active, setActive] = useState('profile')
  // Highlight the section in view in the side nav.
  useEffect(() => {
    const els = SECTIONS.map(([id]) => document.getElementById(id)).filter((e): e is HTMLElement => !!e)
    const io = new IntersectionObserver((entries) => {
      const top = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0]
      if (top) setActive(top.target.id)
    }, { rootMargin: '-90px 0px -55% 0px' })
    els.forEach((e) => io.observe(e))
    return () => io.disconnect()
  }, [])
  return (
    <div className="settings">
      <section className="settings-hero" aria-label="Your account">
        <span className="settings-avatar" aria-hidden="true">{initialsOf(me.full_name)}</span>
        <div className="settings-hero-text">
          <h1>{me.full_name}</h1>
          <p>{me.email}</p>
          <div className="settings-hero-tags">
            <span className="hero-tag">{ROLE_LABEL[me.role]}</span>
            <span className="hero-tag soft">Member since {fmtTime(me.created_at, me.timezone, { dateStyle: 'long', timeStyle: undefined })}</span>
          </div>
        </div>
      </section>

      <div className="settings-layout">
        <nav className="settings-nav" aria-label="Settings sections">
          {SECTIONS.filter(([id]) => !(me.shared && LOCKED.has(id))).map(([id, label, icon]) => <a key={id} href={`#${id}`} className={active === id ? 'on' : undefined} aria-current={active === id ? 'true' : undefined}>{icon}{label}</a>)}
        </nav>
        <div className="settings-card">
          <Profile me={me} />
          <Notifications role={me.role} />
          {!me.shared && <Password />}
          {!me.shared && <TwoFactor />}
          <Block id="sign-out" icon={IconExit} title="Sign out" hint="End your session on this device." tone="danger">
            <button className="danger-solid" onClick={signOut}>{IconExit} Sign out of Tiragn</button>
          </Block>
        </div>
      </div>
    </div>
  )
}

const initialsOf = (name: string) => name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join('')
const ico = { width: 20, height: 20, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const, 'aria-hidden': true }
const IconUser = <svg {...ico}><circle cx="12" cy="8" r="4" /><path d="M4 21c0-4 3.6-7 8-7s8 3 8 7" /></svg>
const IconBell = <svg {...ico}><path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.94 1.94 0 0 0 3.4 0" /></svg>
const IconKey = <svg {...ico}><circle cx="7.5" cy="15.5" r="4.5" /><path d="M10.7 12.3 21 2M16 7l3 3M18 5l2 2" /></svg>
const IconShield = <svg {...ico}><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" /></svg>
const IconCheck = <svg {...ico}><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" /><path d="M9 12l2 2 4-4" /></svg>
const IconExit = <svg {...ico}><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9" /></svg>
const SECTIONS: [string, string, ReactNode][] = [
  ['profile', 'Profile', IconUser], ['notifications', 'Notifications', IconBell], ['password', 'Password', IconKey],
  ['two-factor', 'Two-factor sign-in', IconShield], ['sign-out', 'Sign out', IconExit],
]

// Several people share these accounts, so nobody may change how the others sign in.
const LOCKED = new Set(['password', 'two-factor'])

function Block({ id, icon, title, hint, tone, children }: { id: string; icon: ReactNode; title: string; hint: string; tone?: 'danger'; children: ReactNode }) {
  return (
    <section id={id} className={`settings-block${tone ? ` ${tone}` : ''}`} aria-labelledby={`${id}-title`}>
      <div className="settings-block-head">
        <span className="block-ico" aria-hidden="true">{icon}</span>
        <div><h2 id={`${id}-title`}>{title}</h2><p>{hint}</p></div>
      </div>
      <div className="settings-block-body">{children}</div>
    </section>
  )
}

function Saved({ ok, error }: { ok: boolean; error: string }) {
  if (error) return <span className="save-msg error" role="alert">{error}</span>
  return ok ? <span className="save-msg good" role="status">Saved</span> : null
}

function Profile({ me }: { me: Me }) {
  const { refresh } = useAuth()
  const [f, setF] = useState({ full_name: me.full_name, phone: me.phone ?? '', timezone: me.timezone })
  const [busy, setBusy] = useState(false)
  const [ok, setOk] = useState(false)
  const [error, setError] = useState('')
  const zones = (Intl as unknown as { supportedValuesOf?: (k: string) => string[] }).supportedValuesOf?.('timeZone') ?? [me.timezone]
  const dirty = f.full_name !== me.full_name || f.phone !== (me.phone ?? '') || f.timezone !== me.timezone

  async function save(e: FormEvent) {
    e.preventDefault()
    setBusy(true); setOk(false); setError('')
    try {
      await patch('/me', { full_name: f.full_name, phone: f.phone || null, timezone: f.timezone })
      await refresh()
      setOk(true)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not save your profile.')
    } finally { setBusy(false) }
  }
  return (
    <Block id="profile" icon={IconUser} title="Profile" hint="How you appear on cases and where we send alerts.">
      <form onSubmit={save} className="form-grid">
        <label className="span2">Full name<input required maxLength={200} value={f.full_name} onChange={(e) => { setF({ ...f, full_name: e.target.value }); setOk(false) }} /></label>
        <label>Email<input value={me.email} disabled /><span className="field-hint">Your sign-in email cannot be changed here.</span></label>
        <label>Mobile number<input type="tel" value={f.phone} placeholder="+251911234567" onChange={(e) => { setF({ ...f, phone: e.target.value }); setOk(false) }} /><span className="field-hint">For text-message alerts.</span></label>
        <label className="span2">Time zone
          <select value={f.timezone} onChange={(e) => { setF({ ...f, timezone: e.target.value }); setOk(false) }}>
            {(zones.includes(f.timezone) ? zones : [f.timezone, ...zones]).map((z) => <option key={z} value={z}>{z.replace(/_/g, ' ')}</option>)}
          </select>
          <span className="field-hint">Every time in Tiragn is shown in this time zone.</span>
        </label>
        <div className="settings-actions span2">
          <Saved ok={ok} error={error} />
          <button className="primary" disabled={busy || !dirty}>{busy ? 'Saving…' : 'Save profile'}</button>
        </div>
      </form>
    </Block>
  )
}

function Notifications({ role }: { role: Me['role'] }) {
  const { data, error, reload } = useLoad(() => get<{ preferences: Record<string, Channel[]> }>('/me/notification-preferences'), [])
  const [prefs, setPrefs] = useState<Record<string, Channel[]> | null>(null)
  const [busy, setBusy] = useState(false)
  const [ok, setOk] = useState(false)
  const [saveError, setSaveError] = useState('')
  useEffect(() => { if (data) setPrefs(data.preferences) }, [data])
  const types = FOR_ROLE[role].filter((t) => prefs && t in prefs)

  const toggle = (t: string, c: Channel) => {
    if (!prefs) return
    const on = prefs[t].includes(c)
    setPrefs({ ...prefs, [t]: on ? prefs[t].filter((x) => x !== c) : [...prefs[t], c] })
    setOk(false)
  }
  async function save() {
    if (!prefs) return
    setBusy(true); setOk(false); setSaveError('')
    try {
      await put('/me/notification-preferences', { preferences: Object.fromEntries(types.map((t) => [t, prefs[t]])) })
      setOk(true)
    } catch (err) {
      setSaveError(err instanceof ApiError ? err.message : 'Could not save your notification choices.')
    } finally { setBusy(false) }
  }
  return (
    <Block id="notifications" icon={IconBell} title="Notifications" hint="Choose how each kind of update reaches you.">
      <ErrorBox error={error} retry={reload} />
      {!prefs && !error && <Loading what="Loading notification choices" />}
      {prefs && (
        <>
          <div className="table-wrap">
            <table className="notif-table">
              <thead><tr><th scope="col">Update</th>{CHANNELS.map(([c, l]) => <th key={c} scope="col">{l}</th>)}</tr></thead>
              <tbody>
                {types.map((t) => (
                  <tr key={t}>
                    <th scope="row">{TYPES[t] ?? t}{FORCED[t] && <span className="field-hint">Always sent by text message.</span>}</th>
                    {CHANNELS.map(([c, l]) => {
                      const forced = FORCED[t]?.includes(c)
                      return (
                        <td key={c}>
                          <input type="checkbox" className="switch" aria-label={`${TYPES[t]}: ${l}`}
                            checked={forced || prefs[t].includes(c)} disabled={forced} onChange={() => toggle(t, c)} />
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="settings-actions">
            <Saved ok={ok} error={saveError} />
            <button className="primary" onClick={save} disabled={busy}>{busy ? 'Saving…' : 'Save notifications'}</button>
          </div>
        </>
      )}
    </Block>
  )
}

/** FR-AUTH-05: two-factor sign-in is optional for every role; each person turns it on or off here. */
function TwoFactor() {
  const { state, refresh } = useAuth()
  const on = state.status === 'ready' && !!state.user.twoFactorEnabled
  const [step, setStep] = useState<'idle' | 'password' | 'scan' | 'off'>('idle')
  const [password, setPassword] = useState('')
  const [uri, setUri] = useState('')
  const [qr, setQr] = useState('')
  const [codes, setCodes] = useState<string[]>([])
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => { if (uri) void QRCode.toDataURL(uri, { margin: 1, width: 220 }).then(setQr) }, [uri])
  const reset = () => { setStep('idle'); setPassword(''); setUri(''); setQr(''); setCodes([]); setCode(''); setError('') }

  async function start(e: FormEvent) {
    e.preventDefault(); setBusy(true)
    const { data, error: err } = await backend().auth.twoFactor.enable({ password, issuer: 'Tiragn' })
    setBusy(false)
    if (err || !data) return setError(authMessage(err))
    setError(''); setUri(data.totpURI); setCodes(data.backupCodes); setStep('scan')
  }
  async function confirm(e: FormEvent) {
    e.preventDefault(); setBusy(true)
    const { error: err } = await backend().auth.twoFactor.verifyTotp({ code: code.trim() })
    setBusy(false)
    if (err) return setError(authMessage(err, 'code'))
    reset(); await refresh()
  }
  async function turnOff(e: FormEvent) {
    e.preventDefault(); setBusy(true)
    const { error: err } = await backend().auth.twoFactor.disable({ password })
    setBusy(false)
    if (err) return setError(authMessage(err))
    reset(); await refresh()
  }
  const secret = uri ? new URL(uri).searchParams.get('secret') : ''
  return (
    <Block id="two-factor" icon={IconShield} title="Two-factor sign-in" hint="Optional: a code from an authenticator app at every sign-in.">
      <div className={`status-row${on ? ' on' : ''}`}>
        <span className="status-ico" aria-hidden="true">{on ? IconCheck : IconShield}</span>
        <div>
          <strong>{on ? 'On' : 'Off'}</strong>
          <p>{on ? 'Your account asks for a code from your authenticator app when you sign in and when you sign a report.'
            : 'Turn it on to protect your account with an authenticator app (Google Authenticator, Microsoft Authenticator, 1Password).'}</p>
        </div>
      </div>
      {step === 'idle' && (
        <div className="settings-actions">
          {on ? <button className="secondary" onClick={() => setStep('off')}>Turn off</button>
            : <button className="primary" onClick={() => setStep('password')}>Turn on</button>}
        </div>
      )}
      {(step === 'password' || step === 'off') && (
        <form onSubmit={step === 'off' ? turnOff : start} className="form-grid">
          <label className="span2">Your password<PasswordInput autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></label>
          <div className="settings-actions span2">
            {error && <p className="error">{error}</p>}
            <button type="button" className="secondary" onClick={reset}>Cancel</button>
            <button className={step === 'off' ? 'danger-solid' : 'primary'} disabled={busy}>{busy ? 'Checking…' : step === 'off' ? 'Turn off two-factor' : 'Continue'}</button>
          </div>
        </form>
      )}
      {step === 'scan' && (
        <form onSubmit={confirm} className="stack">
          <ol className="steps">
            <li>Scan this code with your authenticator app.
              {qr && <img src={qr} alt="QR code for your authenticator app" width={220} height={220} className="qr" />}
              <span className="muted small">Can’t scan it? Enter this key: <code>{secret}</code></span>
            </li>
            <li>Save these backup codes somewhere safe. Each works once if you lose your phone.
              <ul className="codes">{codes.map((c) => <li key={c}><code>{c}</code></li>)}</ul>
            </li>
            <li>Enter the 6-digit code the app shows.</li>
          </ol>
          <input inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required value={code} onChange={(e) => setCode(e.target.value)} aria-label="6-digit code" />
          <div className="settings-actions">
            {error && <p className="error">{error}</p>}
            <button type="button" className="secondary" onClick={reset}>Cancel</button>
            <button className="primary" disabled={busy}>{busy ? 'Checking…' : 'Turn on'}</button>
          </div>
        </form>
      )}
    </Block>
  )
}

function Password() {
  const [f, setF] = useState({ current: '', next: '', confirm: '' })
  const [busy, setBusy] = useState(false)
  const [ok, setOk] = useState(false)
  const [error, setError] = useState('')
  async function save(e: FormEvent) {
    e.preventDefault()
    setOk(false); setError('')
    if (f.next !== f.confirm) return setError('The new passwords do not match.')
    setBusy(true)
    const { error: err } = await backend().auth.changePassword({ currentPassword: f.current, newPassword: f.next })
    setBusy(false)
    if (err) {
      setError(err.status === 0 ? "We can't reach Tiragn right now. Check your connection."
        : err.code === 'INVALID_PASSWORD' || err.status === 400 || err.status === 401 ? 'Your current password is not right, or the new one is too short.'
          : 'Could not change your password.')
      return
    }
    setF({ current: '', next: '', confirm: '' })
    setOk(true)
  }
  return (
    <Block id="password" icon={IconKey} title="Password" hint="At least 12 characters.">
      <form onSubmit={save} className="form-grid">
        <label className="span2">Current password<PasswordInput autoComplete="current-password" required value={f.current} onChange={(e) => setF({ ...f, current: e.target.value })} /></label>
        <label>New password<PasswordInput autoComplete="new-password" minLength={12} required value={f.next} onChange={(e) => setF({ ...f, next: e.target.value })} /></label>
        <label>Confirm new password<PasswordInput autoComplete="new-password" minLength={12} required value={f.confirm} onChange={(e) => setF({ ...f, confirm: e.target.value })} /></label>
        <div className="settings-actions span2">
          <Saved ok={ok} error={error} />
          <button className="primary" disabled={busy}>{busy ? 'Changing…' : 'Change password'}</button>
        </div>
      </form>
    </Block>
  )
}
