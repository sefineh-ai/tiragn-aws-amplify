import { lazy, Suspense, type ComponentType } from 'react'
import { BrowserRouter, Navigate, Route, Routes, useLocation, useParams } from 'react-router'
import { ForgotPassword, Onboarding, ResetPassword, SignIn, SignUp, VerifyEmailNotice } from './auth/AuthPages'
import { AuthProvider, useAuth, useMe } from './auth/AuthProvider'
import { Layout } from './components/Layout'
import { ErrorBox, Loading, useLoad } from './components/ui'
import { get } from './lib/api'
import type { CaseDetail as Case } from './lib/types'
import { Landing } from './pages/Landing'
import { NotFound } from './pages/NotFound'
import { Privacy, Terms } from './pages/Legal'
import { LangProvider } from './lib/i18n'

// Signed-in screens load on demand, so the public landing page and sign-in download only what they need.
const named = <K extends string>(load: () => Promise<Record<K, ComponentType>>, name: K) =>
  lazy(() => load().then((m) => ({ default: m[name] })))
const CaseDetail = named(() => import('./pages/CaseDetail'), 'CaseDetail')
const AdminCases = named(() => import('./pages/admin/Admin'), 'AdminCases')
const Audit = named(() => import('./pages/admin/Admin'), 'Audit')
const Radiologists = named(() => import('./pages/admin/Admin'), 'Radiologists')
const Settings = named(() => import('./pages/admin/Admin'), 'Settings')
const Users = named(() => import('./pages/admin/Admin'), 'Users')
const Dashboard = named(() => import('./pages/admin/Dashboard'), 'Dashboard')
const AccountSettings = named(() => import('./pages/Settings'), 'Settings')
const Profile = named(() => import('./pages/radiologist/Profile'), 'Profile')
const Queue = named(() => import('./pages/radiologist/Queue'), 'Queue')
const NewCase = named(() => import('./pages/submitter/NewCase'), 'NewCase')
const CaseList = lazy(() => import('./pages/submitter/CaseList').then((m) => ({ default: m.CaseList })))
const Tour = named(() => import('./pages/Tour'), 'Tour')
const Verify = named(() => import('./pages/Verify'), 'Verify')
const Assistant = named(() => import('./pages/Assistant'), 'Assistant')
const Workspace = lazy(() => import('./pages/radiologist/Workspace').then((m) => ({ default: m.Workspace })))

export default function App() {
  return (
    <AuthProvider>
      <LangProvider>
      <BrowserRouter>
        <Routes>
          {/* FR-WEB-01: the landing page is public and shown to everyone at /, signed in or not. */}
          <Route index element={<Landing />} />
          {/* FR-WEB-09: the privacy policy and terms are public, signed in or not. */}
          <Route path="/privacy" element={<Privacy />} />
          <Route path="/verify/:code" element={<Suspense fallback={<main className="auth"><Loading what="Checking the report" /></main>}><Verify /></Suspense>} />
          <Route path="/terms" element={<Terms />} />
          {/* The public judge tour: one real case end to end, no sign-in. */}
          <Route path="/tour" element={<Suspense fallback={<main className="auth"><Loading what="Loading the tour" /></main>}><Tour /></Suspense>} />
          <Route path="*" element={<Gate />} />
        </Routes>
      </BrowserRouter>
      </LangProvider>
    </AuthProvider>
  )
}

function Gate() {
  const { state, refresh } = useAuth()
  if (state.status === 'loading') return <main className="auth"><Loading what="Checking sign-in" /></main>
  if (state.status === 'unreachable') {
    return <main className="auth"><ErrorBox error="We can't reach Tiragn right now. Check your connection." retry={refresh} /></main>
  }
  if (state.status === 'signed_out') {
    return (
      <Routes>
        {/* FR-WEB-01: sign-in at /sign-in; an app page a signed-out visitor opens shows sign-in, and
            an address that is not a page shows the not-found page. */}
        <Route path="/sign-in" element={<SignIn />} />
        <Route path="/sign-up" element={<SignUp />} />
        <Route path="/forgot-password" element={<ForgotPassword />} />
        <Route path="/reset-password" element={<ResetPassword />} />
        <Route path="*" element={<SignInOrNotFound />} />
      </Routes>
    )
  }
  if (state.status === 'unverified') return <VerifyEmailNotice email={state.user.email} />
  if (state.status === 'onboarding') return <Onboarding name={state.user.name} />
  if (state.status === 'suspended') {
    return <main className="auth"><ErrorBox error="Your account is suspended. Contact the Tiragn administrator." /></main>
  }
  return <SignedIn />
}

function SignedIn() {
  const me = useMe()
  const home = { patient: '/cases', physician: '/cases', radiologist: '/queue', admin: '/admin' }[me.role]
  return (
    <Suspense fallback={<Loading />}>
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Navigate to={home} replace />} />
        <Route path="/home" element={<Navigate to={home} replace />} />
        <Route path="/cases" element={<CaseList title={me.role === 'physician' ? 'Cases' : 'My cases'} />} />
        <Route path="/cases/new" element={me.role === 'patient' || me.role === 'physician' ? <NewCase /> : <Navigate to={home} />} />
        <Route path="/cases/:id" element={<CaseRoute />} />
        <Route path="/settings" element={<AccountSettings />} />
        {(me.role === 'radiologist' || me.role === 'admin') && <Route path="/assistant" element={<Assistant />} />}
        {me.role === 'radiologist' && <>
          <Route path="/queue" element={<Queue />} />
          <Route path="/my-cases" element={<CaseList title="My cases" />} />
          <Route path="/profile" element={<Profile />} />
        </>}
        {me.role === 'admin' && <>
          <Route path="/admin" element={<Dashboard />} />
          <Route path="/admin/radiologists" element={<Radiologists />} />
          <Route path="/admin/cases" element={<AdminCases />} />
          <Route path="/admin/users" element={<Users />} />
          <Route path="/admin/audit" element={<Audit />} />
          <Route path="/admin/settings" element={<Settings />} />
        </>}
        <Route path="*" element={<HomeOrNotFound home={home} />} />
      </Route>
    </Routes>
    </Suspense>
  )
}

/** The signed-in app's pages, and the sign-in pages. */
const APP_PATH = /^\/(home|cases(\/[^/]+)?|queue|my-cases|profile|assistant|settings|admin(\/(radiologists|cases|users|audit|settings))?)\/?$/
const AUTH_PATH = /^\/(sign-in|sign-up|forgot-password|reset-password)\/?$/

/** Signed out: an app page asks for sign-in first; any other address is not a page. */
function SignInOrNotFound() {
  return APP_PATH.test(useLocation().pathname) ? <SignIn /> : <NotFound />
}

/** Signed in: a page of another role, or a sign-in page, goes home; any other address is not a page. */
function HomeOrNotFound({ home }: { home: string }) {
  const { pathname } = useLocation()
  return APP_PATH.test(pathname) || AUTH_PATH.test(pathname) ? <Navigate to={home} replace /> : <NotFound inApp />
}

/** Radiologists read in the workspace; everyone else sees the case page. */
function CaseRoute() {
  const me = useMe()
  const { id = '' } = useParams()
  const { data, error, reload } = useLoad(() => (me.role === 'radiologist' ? get<Case>(`/cases/${id}`) : Promise.resolve(null)), [id])
  if (me.role !== 'radiologist') return <CaseDetail />
  if (error) return <ErrorBox error={error} retry={reload} />
  if (!data) return <Loading />
  // The workspace starts afresh when the case is signed, released or reassigned, but not when a
  // claimed case moves to "Being reported" as the report starts: the form already holds that
  // report, and redrawing it then would drop what the radiologist has just typed.
  const phase = data.status === 'claimed' || data.status === 'in_review' ? 'reading' : data.status
  return <Workspace key={`${data.id}:${phase}`} c={data} reload={reload} />
}
