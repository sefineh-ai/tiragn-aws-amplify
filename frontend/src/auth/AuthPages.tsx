/** Sign-up, sign-in (with the TOTP second step), password reset, onboarding and TOTP enrolment. */
import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { ApiError, post } from '../lib/api'
import { backend } from '../lib/backend'
import { browserTz } from '../lib/format'
import { authMessage } from './messages'
import { useAuth } from './AuthProvider'
import { Logo } from '../components/Logo'
import { PasswordInput } from '../components/PasswordInput'
import { LangSwitch, t } from '../lib/i18n'
import { useTitle } from '../lib/title'

/** Plain sentences for sign-in errors. Codes are the ones the aws-amplify skill documents;
 * anything else is described by its HTTP status, never by error.message. */

function AuthShell({ title, children }: { title: string; children: React.ReactNode }) {
  useTitle(t(title))
  return (
    <main className="auth">
      <div className="auth-card">
        <div className="auth-top">
          <Link to="/" className="brand-lg" aria-label="Tiragn home"><Logo size="lg" /></Link>
          <LangSwitch />
        </div>
        <h1>{t(title)}</h1>
        {children}
      </div>
    </main>
  )
}

/** Where to go after signing in: a path on this site from ?next= (a How it works step), never another
 * site ("//host", "/\\host" or a full URL); anything else goes to the home page. */
function safeNext(p: string | null): string {
  return p && p.startsWith('/') && !p.startsWith('//') && !p.startsWith('/\\') ? p : '/'
}

export function SignIn() {
  const { refresh } = useAuth()
  const nav = useNavigate()
  const [params] = useSearchParams()
  const next = safeNext(params.get('next'))
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [step, setStep] = useState<'password' | 'totp'>('password')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')
    if (step === 'password') {
      const { data, error } = await backend().auth.signIn.email({ email, password })
      setBusy(false)
      if (error) return setError(authMessage(error))
      if (data?.twoFactorRedirect) return setStep('totp')
    } else {
      const { error } = await backend().auth.twoFactor.verifyTotp({ code: code.trim() })
      setBusy(false)
      if (error) return setError(authMessage(error, 'code'))
    }
    // With ?next=, go there first: refreshing the session swaps in the signed-in routes, which would
    // otherwise send /sign-in straight to the home page.
    if (next !== '/') nav(next, { replace: true })
    await refresh()
    if (next === '/') nav('/')
  }

  return (
    <AuthShell title={step === 'password' ? 'Sign in' : 'Enter your 6-digit code'}>
      <form onSubmit={submit} className="stack">
        {step === 'password' ? (
          <>
            <label>{t('Email')}<input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
            <label>{t('Password')}<PasswordInput autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></label>
          </>
        ) : (
          <label>{t('Code from your authenticator app')}
            <input inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required autoFocus value={code} onChange={(e) => setCode(e.target.value)} />
          </label>
        )}
        {error && <p className="error" role="alert">{error}</p>}
        <button className="primary" disabled={busy}>{busy ? t('Please wait…') : step === 'password' ? t('Sign in') : t('Verify')}</button>
      </form>
      <p className="small"><Link to="/forgot-password">{t('Forgot your password?')}</Link></p>
      <p className="small">{t('New to Tiragn?')} <Link to="/sign-up">{t('Create an account')}</Link></p>
    </AuthShell>
  )
}

export function SignUp() {
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState('')
  const [sent, setSent] = useState(false)
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (password.length < 12) return setError(t('Use at least 12 characters for your password.'))
    if (password !== confirm) return setError(t('The passwords do not match.'))
    setBusy(true)
    const { error } = await backend().auth.signUp.email({ email, password, name, callbackURL: `${location.origin}/` })
    setBusy(false)
    if (error) return setError(authMessage(error))
    setSent(true)
  }

  if (sent) {
    return (
      <AuthShell title="Check your email">
        <p>{t('We sent a confirmation link to')} <strong>{email}</strong>. {t('Open it to finish creating your account.')}</p>
        <ResendVerification email={email} />
        <p className="small"><Link to="/sign-in">{t('Back to sign in')}</Link></p>
      </AuthShell>
    )
  }
  return (
    <AuthShell title="Create your account">
      <form onSubmit={submit} className="stack">
        <label>{t('Full name')}<input autoComplete="name" required value={name} onChange={(e) => setName(e.target.value)} /></label>
        <label>{t('Email')}<input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
        <label>{t('Password')} <span className="muted small">({t('at least 12 characters')})</span>
          <PasswordInput autoComplete="new-password" minLength={12} required value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        <label>{t('Confirm password')}
          <PasswordInput autoComplete="new-password" minLength={12} required value={confirm} onChange={(e) => setConfirm(e.target.value)} />
        </label>
        {error && <p className="error" role="alert">{error}</p>}
        <p className="small muted">{t('By creating an account, you agree to the')} <Link to="/terms">{t('Terms of Service')}</Link> {t('and the')} <Link to="/privacy">{t('Privacy Policy')}</Link>{t('.')}</p>
        <button className="primary" disabled={busy}>{busy ? t('Please wait…') : t('Create account')}</button>
      </form>
      <p className="small">{t('Already have an account?')} <Link to="/sign-in">{t('Sign in')}</Link></p>
    </AuthShell>
  )
}

function ResendVerification({ email }: { email: string }) {
  const [msg, setMsg] = useState('')
  return (
    <p className="small">
      <button className="link" onClick={async () => {
        const { error } = await backend().auth.resendVerificationEmail({ email, callbackURL: `${location.origin}/` })
        setMsg(error ? authMessage(error) : t('Sent again.'))
      }}>{t('Send the link again')}</button> {msg}
    </p>
  )
}

export function VerifyEmailNotice({ email }: { email?: string }) {
  const { signOut } = useAuth()
  return (
    <AuthShell title="Confirm your email">
      <p>{t('Open the link we emailed to continue.')}{email ? <> <strong>{email}</strong></> : ''}</p>
      {email && <ResendVerification email={email} />}
      <button className="link" onClick={signOut}>{t('Use a different account')}</button>
    </AuthShell>
  )
}

export function ForgotPassword() {
  const [email, setEmail] = useState('')
  const [done, setDone] = useState(false)
  async function submit(e: FormEvent) {
    e.preventDefault()
    await backend().auth.requestPasswordReset({ email, redirectTo: `${location.origin}/reset-password` })
    setDone(true) // same answer whether or not the account exists
  }
  return (
    <AuthShell title="Reset your password">
      {done ? <p>{t('If an account uses that email, a reset link is on its way.')}</p> : (
        <form onSubmit={submit} className="stack">
          <label>{t('Email')}<input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
          <button className="primary">{t('Send reset link')}</button>
        </form>
      )}
      <p className="small"><Link to="/sign-in">{t('Back to sign in')}</Link></p>
    </AuthShell>
  )
}

export function ResetPassword() {
  const [params] = useSearchParams()
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState('')
  const [done, setDone] = useState(false)
  async function submit(e: FormEvent) {
    e.preventDefault()
    if (password !== confirm) return setError(t('The passwords do not match.'))
    const { error } = await backend().auth.resetPassword({ token: params.get('token') ?? '', newPassword: password })
    if (error) return setError(authMessage(error))
    setDone(true)
  }
  return (
    <AuthShell title="Choose a new password">
      {done ? <p>{t('Password changed.')} <Link to="/sign-in">{t('Sign in')}</Link></p> : (
        <form onSubmit={submit} className="stack">
          <label>{t('New password')}<PasswordInput autoComplete="new-password" minLength={12} required value={password} onChange={(e) => setPassword(e.target.value)} /></label>
          <label>{t('Confirm new password')}<PasswordInput autoComplete="new-password" minLength={12} required value={confirm} onChange={(e) => setConfirm(e.target.value)} /></label>
          {error && <p className="error">{error}</p>}
          <button className="primary">{t('Save password')}</button>
        </form>
      )}
    </AuthShell>
  )
}

/** FR-AUTH-08: first sign-in picks a role; administrators are created by administrators. */
export function Onboarding({ name }: { name?: string }) {
  const { refresh, signOut } = useAuth()
  const [fullName, setFullName] = useState(name ?? '')
  const [phone, setPhone] = useState('')
  const [role, setRole] = useState<'patient' | 'physician' | 'radiologist'>('patient')
  const [timezone, setTimezone] = useState(browserTz())
  const [error, setError] = useState('')
  async function submit(e: FormEvent) {
    e.preventDefault()
    try {
      await post('/me/onboarding', { full_name: fullName, phone: phone || null, role, timezone })
      await refresh()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t('Something went wrong.'))
    }
  }
  return (
    <AuthShell title="Tell us about you">
      <form onSubmit={submit} className="stack">
        <fieldset className="roles">
          <legend>{t('I am a…')}</legend>
          {([['patient', 'Patient', 'Upload my own Scans and get a report'],
            ['physician', 'Referring physician', 'Send my patients’ Scans for reporting'],
            ['radiologist', 'Radiologist', 'Read Scans (verification required)']] as const).map(([v, label, d]) => (
            <label key={v} className={`role-option${role === v ? ' selected' : ''}`}>
              <input type="radio" name="role" value={v} checked={role === v} onChange={() => setRole(v)} />
              <strong>{t(label)}</strong><span className="muted small">{t(d)}</span>
            </label>
          ))}
        </fieldset>
        <label>{t('Full name')}<input required value={fullName} onChange={(e) => setFullName(e.target.value)} /></label>
        <label>{t('Mobile number for SMS alerts')} <span className="muted small">({t('e.g.')} +251911234567)</span>
          <input type="tel" pattern="\+[1-9][0-9]{7,14}" value={phone} onChange={(e) => setPhone(e.target.value)} />
        </label>
        <label>{t('Time zone')}<input required value={timezone} onChange={(e) => setTimezone(e.target.value)} list="tz-list" /></label>
        <datalist id="tz-list">
          {['Africa/Addis_Ababa', 'America/New_York', 'America/Chicago', 'America/Denver', 'America/Los_Angeles', 'UTC'].map((t) => <option key={t} value={t} />)}
        </datalist>
        {error && <p className="error">{error}</p>}
        <button className="primary">{t('Continue')}</button>
      </form>
      <button className="link small" onClick={signOut}>{t('Use a different account')}</button>
    </AuthShell>
  )
}
