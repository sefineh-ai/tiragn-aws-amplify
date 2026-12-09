/** Sign-up, sign-in (with the TOTP second step), password reset, onboarding and TOTP enrolment. */
import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { ApiError, post } from '../lib/api'
import { backend } from '../lib/backend'
import { browserTz } from '../lib/format'
import { authMessage } from './messages'
import { useAuth } from './AuthProvider'
import { Logo } from '../components/Logo'

/** Plain sentences for sign-in errors. Codes are the ones the aws-amplify skill documents;
 * anything else is described by its HTTP status, never by error.message. */

function AuthShell({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <main className="auth">
      <div className="auth-card">
        <Link to="/" className="brand-lg" aria-label="Tiragn home"><Logo size="lg" /></Link>
        <h1>{title}</h1>
        {children}
      </div>
    </main>
  )
}

export function SignIn() {
  const { refresh } = useAuth()
  const nav = useNavigate()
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
    await refresh()
    nav('/')
  }

  return (
    <AuthShell title={step === 'password' ? 'Sign in' : 'Enter your 6-digit code'}>
      <form onSubmit={submit} className="stack">
        {step === 'password' ? (
          <>
            <label>Email<input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
            <label>Password<input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></label>
          </>
        ) : (
          <label>Code from your authenticator app
            <input inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required autoFocus value={code} onChange={(e) => setCode(e.target.value)} />
          </label>
        )}
        {error && <p className="error" role="alert">{error}</p>}
        <button className="primary" disabled={busy}>{busy ? 'Please wait…' : step === 'password' ? 'Sign in' : 'Verify'}</button>
      </form>
      <p className="small"><Link to="/forgot-password">Forgot your password?</Link></p>
      <p className="small">New to Tiragn? <Link to="/sign-up">Create an account</Link></p>
    </AuthShell>
  )
}

export function SignUp() {
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [sent, setSent] = useState(false)
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (password.length < 12) return setError('Use at least 12 characters for your password.')
    setBusy(true)
    const { error } = await backend().auth.signUp.email({ email, password, name, callbackURL: `${location.origin}/` })
    setBusy(false)
    if (error) return setError(authMessage(error))
    setSent(true)
  }

  if (sent) {
    return (
      <AuthShell title="Check your email">
        <p>We sent a confirmation link to <strong>{email}</strong>. Open it to finish creating your account.</p>
        <ResendVerification email={email} />
        <p className="small"><Link to="/sign-in">Back to sign in</Link></p>
      </AuthShell>
    )
  }
  return (
    <AuthShell title="Create your account">
      <form onSubmit={submit} className="stack">
        <label>Full name<input autoComplete="name" required value={name} onChange={(e) => setName(e.target.value)} /></label>
        <label>Email<input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
        <label>Password <span className="muted small">(at least 12 characters)</span>
          <input type="password" autoComplete="new-password" minLength={12} required value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        {error && <p className="error" role="alert">{error}</p>}
        <p className="small muted">By creating an account, you agree to the <Link to="/terms">Terms of Service</Link> and the <Link to="/privacy">Privacy Policy</Link>.</p>
        <button className="primary" disabled={busy}>{busy ? 'Please wait…' : 'Create account'}</button>
      </form>
      <p className="small">Already have an account? <Link to="/sign-in">Sign in</Link></p>
    </AuthShell>
  )
}

function ResendVerification({ email }: { email: string }) {
  const [msg, setMsg] = useState('')
  return (
    <p className="small">
      <button className="link" onClick={async () => {
        const { error } = await backend().auth.resendVerificationEmail({ email, callbackURL: `${location.origin}/` })
        setMsg(error ? authMessage(error) : 'Sent again.')
      }}>Send the link again</button> {msg}
    </p>
  )
}

export function VerifyEmailNotice({ email }: { email?: string }) {
  const { signOut } = useAuth()
  return (
    <AuthShell title="Confirm your email">
      <p>Open the link we emailed{email ? <> to <strong>{email}</strong></> : ''} to continue.</p>
      {email && <ResendVerification email={email} />}
      <button className="link" onClick={signOut}>Use a different account</button>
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
      {done ? <p>If an account uses that email, a reset link is on its way.</p> : (
        <form onSubmit={submit} className="stack">
          <label>Email<input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
          <button className="primary">Send reset link</button>
        </form>
      )}
      <p className="small"><Link to="/sign-in">Back to sign in</Link></p>
    </AuthShell>
  )
}

export function ResetPassword() {
  const [params] = useSearchParams()
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [done, setDone] = useState(false)
  async function submit(e: FormEvent) {
    e.preventDefault()
    const { error } = await backend().auth.resetPassword({ token: params.get('token') ?? '', newPassword: password })
    if (error) return setError(authMessage(error))
    setDone(true)
  }
  return (
    <AuthShell title="Choose a new password">
      {done ? <p>Password changed. <Link to="/sign-in">Sign in</Link></p> : (
        <form onSubmit={submit} className="stack">
          <label>New password<input type="password" minLength={12} required value={password} onChange={(e) => setPassword(e.target.value)} /></label>
          {error && <p className="error">{error}</p>}
          <button className="primary">Save password</button>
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
      setError(err instanceof ApiError ? err.message : 'Something went wrong.')
    }
  }
  return (
    <AuthShell title="Tell us about you">
      <form onSubmit={submit} className="stack">
        <fieldset className="roles">
          <legend>I am a…</legend>
          {([['patient', 'Patient', 'Upload my own Scans and get a report'],
            ['physician', 'Referring physician', 'Send my patients’ Scans for reporting'],
            ['radiologist', 'Radiologist', 'Read Scans (verification required)']] as const).map(([v, t, d]) => (
            <label key={v} className={`role-option${role === v ? ' selected' : ''}`}>
              <input type="radio" name="role" value={v} checked={role === v} onChange={() => setRole(v)} />
              <strong>{t}</strong><span className="muted small">{d}</span>
            </label>
          ))}
        </fieldset>
        <label>Full name<input required value={fullName} onChange={(e) => setFullName(e.target.value)} /></label>
        <label>Mobile number for SMS alerts <span className="muted small">(e.g. +251911234567)</span>
          <input type="tel" pattern="\+[1-9][0-9]{7,14}" value={phone} onChange={(e) => setPhone(e.target.value)} />
        </label>
        <label>Time zone<input required value={timezone} onChange={(e) => setTimezone(e.target.value)} list="tz-list" /></label>
        <datalist id="tz-list">
          {['Africa/Addis_Ababa', 'America/New_York', 'America/Chicago', 'America/Denver', 'America/Los_Angeles', 'UTC'].map((t) => <option key={t} value={t} />)}
        </datalist>
        {error && <p className="error">{error}</p>}
        <button className="primary">Continue</button>
      </form>
      <button className="link small" onClick={signOut}>Use a different account</button>
    </AuthShell>
  )
}
