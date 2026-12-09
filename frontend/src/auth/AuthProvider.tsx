/**
 * Sign-in state (FR-AUTH-02..08). Amplify Gen 3 sign-in holds the session; the application
 * profile (role, time zone) comes from GET /me. A signed-in user without a profile goes to
 * onboarding. Two-factor sign-in is optional (Settings).
 */
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { ApiError, get } from '../lib/api'
import { backend } from '../lib/backend'
import { clearSessionKeys } from '../lib/ai/keys'
import type { Me } from '../lib/types'

type SessionUser = { id: string; email?: string; name?: string; emailVerified?: boolean; twoFactorEnabled?: boolean }

export type AuthState =
  | { status: 'loading' }
  | { status: 'signed_out' }
  | { status: 'unreachable' }
  | { status: 'unverified'; user: SessionUser }
  | { status: 'onboarding'; user: SessionUser }
  | { status: 'suspended'; user: SessionUser }
  | { status: 'ready'; user: SessionUser; me: Me }

interface Ctx { state: AuthState; refresh: () => Promise<void>; signOut: () => Promise<void> }
const AuthContext = createContext<Ctx | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ status: 'loading' })

  const refresh = useCallback(async () => {
    const { data, error } = await backend().auth.getSession()
    if (error && error.status === 0) return setState({ status: 'unreachable' })
    const user = data.session?.user as SessionUser | undefined
    if (!user) return setState({ status: 'signed_out' })
    if (user.emailVerified === false) return setState({ status: 'unverified', user })
    try {
      const me = await get<Me>('/me')
      setState({ status: 'ready', user, me })
    } catch (e) {
      const code = e instanceof ApiError ? e.code : ''
      if (code === 'onboarding_required') setState({ status: 'onboarding', user })
      else if (code === 'account_suspended') setState({ status: 'suspended', user })
      else if (code === 'email_not_verified') setState({ status: 'unverified', user })
      else if (code === 'network') setState({ status: 'unreachable' })
      else setState({ status: 'signed_out' })
    }
  }, [])

  const signOut = useCallback(async () => {
    clearSessionKeys() // AI keys kept for this session only (pages/Assistant)
    await backend().auth.signOut()
    setState({ status: 'signed_out' })
  }, [])

  useEffect(() => { void refresh() }, [refresh])

  return <AuthContext.Provider value={{ state, refresh, signOut }}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth outside AuthProvider')
  return ctx
}

export function useMe(): Me {
  const { state } = useAuth()
  if (state.status !== 'ready') throw new Error('useMe needs a signed-in user')
  return state.me
}
