import { useEffect, useState, type ReactNode } from 'react'
import { STATUS_LABEL } from '../lib/format'

export function PriorityBadge({ p }: { p: string }) {
  const icon = p === 'emergency' ? '⚠ ' : p === 'urgent' ? '! ' : ''
  return <span className={`badge prio-${p}`}>{icon}{p[0].toUpperCase() + p.slice(1)}</span>
}

export function StatusBadge({ s }: { s: string }) {
  return <span className={`badge status-${s}`}>{STATUS_LABEL[s] ?? s}</span>
}

export function Loading({ what = 'Loading' }: { what?: string }) {
  return <p className="muted" role="status">{what}…</p>
}

export function ErrorBox({ error, retry }: { error: unknown; retry?: () => void }) {
  if (!error) return null
  const msg = error instanceof Error ? error.message : String(error)
  return (
    <div className="error-box" role="alert">
      {msg} {retry && <button className="link" onClick={retry}>Try again</button>}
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
  return { data, error, reload: () => setTick((x) => x + 1), setData }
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
        <header><h2>{title}</h2><button className="link" onClick={onClose} aria-label="Close">✕</button></header>
        {children}
      </div>
    </div>
  )
}
