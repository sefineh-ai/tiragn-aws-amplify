import { t } from '../lib/i18n'
/** Plain messages for errors from Amplify Gen 3 sign-in. */
export function authMessage(error: { code?: string; status?: number } | null, step: 'password' | 'code' = 'password'): string {
  if (!error) return ''
  if (error.status === 0) return t("We can't reach Tiragn right now. Check your connection and try again.")
  switch (error.code) {
    case 'INVALID_EMAIL_OR_PASSWORD': return t('That email and password do not match.')
    case 'PASSWORD_TOO_SHORT': return t('Use at least 12 characters for your password.')
    case 'USER_ALREADY_EXISTS_USE_ANOTHER_EMAIL': return t('An account already uses this email. Sign in instead.')
    case 'ACCOUNT_TEMPORARILY_LOCKED': return t('Too many wrong codes. Wait up to 15 minutes and try again.')
  }
  if (error.status === 429) return t('Too many attempts. Please wait a minute and try again.')
  if (step === 'code' && (error.status === 400 || error.status === 401)) return t('That code is not right. Check your authenticator app and try again.')
  if (error.status === 403) return t('Please confirm your email first. Open the link we sent you.')
  if (error.status === 401) return t('That password is not right.')
  return t('Something went wrong. Please try again.')
}
