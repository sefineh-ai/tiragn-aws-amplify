import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { STATUS_LABEL } from '../lib/format'
import { t } from '../lib/i18n'

const iconProps = { fill: 'none', stroke: 'currentColor', strokeWidth: 2.2, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const, 'aria-hidden': true }

/** Warning triangle, drawn as a line icon so it matches the rest of the interface. */
export function IconAlert({ size = 14 }: { size?: number }) {
  return <svg {...iconProps} width={size} height={size} viewBox="0 0 24 24" className="ico"><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" /><path d="M12 9v4M12 17h.01" /></svg>
}

/** Check mark line icon. */
export function IconCheck({ size = 14 }: { size?: number }) {
  return <svg {...iconProps} width={size} height={size} viewBox="0 0 24 24" className="ico"><path d="M20 6 9 17l-5-5" /></svg>
}

/** Close / remove line icon. */
export function IconClose({ size = 14 }: { size?: number }) {
  return <svg {...iconProps} width={size} height={size} viewBox="0 0 24 24" className="ico"><path d="M18 6 6 18M6 6l12 12" /></svg>
}

function IconClock({ size = 14 }: { size?: number }) {
  return <svg {...iconProps} width={size} height={size} viewBox="0 0 24 24" className="ico"><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></svg>
}

export function PriorityBadge({ p }: { p: string }) {
  const icon = p === 'emergency' ? <IconAlert size={12} /> : p === 'urgent' ? <IconClock size={12} /> : null
  return <span className={`badge prio-${p}`}>{icon}{t(p[0].toUpperCase() + p.slice(1))}</span>
}

export function StatusBadge({ s }: { s: string }) {
  return <span className={`badge status-${s}`}>{STATUS_LABEL[s] ? t(STATUS_LABEL[s]) : s}</span>
}

export function Loading({ what = 'Loading' }: { what?: string }) {
  return <p className="muted" role="status">{t(what)}…</p>
}

export function ErrorBox({ error, retry }: { error: unknown; retry?: () => void }) {
  if (!error) return null
  const msg = error instanceof Error ? error.message : String(error)
  return (
    <div className="error-box" role="alert">
      {msg} {retry && <button className="link" onClick={retry}>{t('Try again')}</button>}
    </div>
  )
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>
}

/** Load once (and again on `deps` change or `reload()`), optionally re-polling. */
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = [], pollMs = 0) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [tick, setTick] = useState(0)
  useEffect(() => {
    let live = true
    const run = () => fn().then((d) => { if (live) { setData(d); setError(null) } }, (e) => { if (live) setError(e) })
    run()
    const t = pollMs ? setInterval(() => { if (!document.hidden) run() }, pollMs) : undefined
    return () => { live = false; if (t) clearInterval(t) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick, pollMs])
  const reload = useCallback(() => setTick((x) => x + 1), [])
  return { data, error, reload, setData }
}

export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    addEventListener('keydown', k)
    return () => removeEventListener('keydown', k)
  }, [onClose])
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" role="dialog" aria-modal aria-label={title} onClick={(e) => e.stopPropagation()}>
        <header><h2>{title}</h2><button className="link" onClick={onClose} aria-label={t('Close')}><IconClose size={18} /></button></header>
        {children}
      </div>
    </div>
  )
}
