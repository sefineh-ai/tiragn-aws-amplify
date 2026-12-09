/** Plain messages for errors from Amplify Gen 3 sign-in. */
export function authMessage(error: { code?: string; status?: number } | null, step: 'password' | 'code' = 'password'): string {
  if (!error) return ''
  if (error.status === 0) return "We can't reach Tiragn right now. Check your connection and try again."
  switch (error.code) {
    case 'INVALID_EMAIL_OR_PASSWORD': return 'That email and password do not match.'
    case 'PASSWORD_TOO_SHORT': return 'Use at least 12 characters for your password.'
    case 'USER_ALREADY_EXISTS_USE_ANOTHER_EMAIL': return 'An account already uses this email. Sign in instead.'
    case 'ACCOUNT_TEMPORARILY_LOCKED': return 'Too many wrong codes. Wait up to 15 minutes and try again.'
  }
  if (error.status === 429) return 'Too many attempts. Please wait a minute and try again.'
  if (step === 'code' && (error.status === 400 || error.status === 401)) return 'That code is not right. Check your authenticator app and try again.'
  if (error.status === 403) return 'Please confirm your email first. Open the link we sent you.'
  if (error.status === 401) return 'That password is not right.'
  return 'Something went wrong. Please try again.'
}
