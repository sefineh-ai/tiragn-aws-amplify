/**
 * English and Amharic for the public pages and the screens patients and referring physicians use
 * (FR-WEB-10). Text is written in English in the code and looked up in `am.ts`; anything without
 * a translation stays in English. The choice is kept in this browser and sent to the API, so
 * text messages and emails use it too.
 */
import { createContext, Fragment, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { AM } from './am'

export type Lang = 'en' | 'am'
const KEY = 'tiragn.lang'

function initial(): Lang {
  try {
    const saved = localStorage.getItem(KEY)
    if (saved === 'am' || saved === 'en') return saved
  } catch { /* storage blocked: fall through */ }
  return typeof navigator !== 'undefined' && navigator.language?.toLowerCase().startsWith('am') ? 'am' : 'en'
}

let current: Lang = initial()
export const lang = () => current
/** Locale for dates and numbers. */
export const locale = () => (current === 'am' ? 'am-ET' : undefined)

/** Translate an English string; `{name}` placeholders are filled from `vars`. */
export function t(s: string, vars?: Record<string, string | number>): string {
  let out = current === 'am' ? (AM[s] ?? s) : s
  if (vars) for (const [k, v] of Object.entries(vars)) out = out.split(`{${k}}`).join(String(v))
  return out
}

const Ctx = createContext<{ lang: Lang; setLang: (l: Lang) => void }>({ lang: current, setLang: () => {} })
const listeners = new Set<(l: Lang) => void>()
/** Called when the language changes (the signed-in app saves it to the profile). */
export const onLangChange = (fn: (l: Lang) => void) => { listeners.add(fn); return () => { listeners.delete(fn) } }

export function LangProvider({ children }: { children: ReactNode }) {
  const [l, setL] = useState<Lang>(current)
  useEffect(() => { document.documentElement.lang = l }, [l])
  const setLang = useCallback((next: Lang) => {
    current = next
    try { localStorage.setItem(KEY, next) } catch { /* not saved: still switches for this visit */ }
    setL(next)
    listeners.forEach((fn) => fn(next))
  }, [])
  // Re-render the whole app in the new language (text is looked up while rendering).
  return <Ctx.Provider value={{ lang: l, setLang }}><Fragment key={l}>{children}</Fragment></Ctx.Provider>
}

export const useLang = () => useContext(Ctx)

/** One button: shows the other language, in that language. */
export function LangSwitch({ className = '' }: { className?: string }) {
  const { lang: l, setLang } = useLang()
  const next: Lang = l === 'am' ? 'en' : 'am'
  return (
    <button type="button" className={`lang-switch ${className}`} lang={next} onClick={() => setLang(next)}
      aria-label={next === 'am' ? 'ቋንቋ፦ ወደ አማርኛ ቀይር' : 'Language: switch to English'}>
      <svg width={16} height={16} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <circle cx="12" cy="12" r="9" /><path d="M3 12h18M12 3c2.5 2.7 3.8 5.7 3.8 9s-1.3 6.3-3.8 9c-2.5-2.7-3.8-5.7-3.8-9S9.5 5.7 12 3z" />
      </svg>
      {next === 'am' ? 'አማርኛ' : 'English'}
    </button>
  )
}
