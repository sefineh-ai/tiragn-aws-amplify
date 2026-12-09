/**
 * Our radiologists' own AI provider keys. A key is kept only for this browser tab's session
 * (sessionStorage): it is gone when the tab closes, and removed at sign-out. It is sent only to
 * the provider it belongs to; Tiragn's servers never receive it. The page's Content-Security-Policy
 * (csp.ts) stops any script from sending it anywhere else.
 */
import type { Provider } from './models'

const PREFIX = 'tiragn.ai.'
const slot = (userId: string, name: string) => `${PREFIX}${userId}.${name}`

// Keys saved on the device by an earlier version ("remember on this device") are removed.
try {
  for (const k of Object.keys(localStorage)) if (k.startsWith(PREFIX) && /\.(google|anthropic|openai|bedrock)$/.test(k)) localStorage.removeItem(k)
} catch { /* storage unavailable */ }

export function getKey(userId: string, provider: Provider): string {
  return sessionStorage.getItem(slot(userId, provider)) ?? ''
}

export function saveKey(userId: string, provider: Provider, key: string): void {
  sessionStorage.setItem(slot(userId, provider), key.trim())
}

export function forgetKey(userId: string, provider: Provider): void {
  sessionStorage.removeItem(slot(userId, provider))
}

/** Preferences that are not secret (the chosen model and Bedrock Region) stay on the device. */
export function getSetting(userId: string, name: string, fallback: string): string {
  return localStorage.getItem(slot(userId, name)) ?? fallback
}

export function setSetting(userId: string, name: string, value: string): void {
  localStorage.setItem(slot(userId, name), value)
}

/** On sign-out: every key is removed. */
export function clearSessionKeys(): void {
  for (const k of Object.keys(sessionStorage)) if (k.startsWith(PREFIX)) sessionStorage.removeItem(k)
}
