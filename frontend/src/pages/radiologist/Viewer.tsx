/**
 * Image viewer (FR-VIEW-01..05). Every request goes to the DICOMweb proxy with the user's JWT;
 * the proxy checks access to the case and calls the image store with the server's credentials
 * (FR-SEC-02). The browser never holds image-store or AWS credentials.
 *
 * QIDO-RS lists series and instances (with pixel spacing); WADO-RS `/rendered` returns one
 * browser image per instance, windowed by the image store when a preset is chosen
 * (`window=center,width,linear`, PS3.18). Tools (FR-VIEW-02): scroll through images, zoom, pan,
 * window presets for CT, length and angle measurement in millimetres, and one or two series
 * side by side.
 */
import { useEffect, useRef, useState, type PointerEvent as RPointerEvent } from 'react'
import { accessToken } from '../../lib/backend'
import type { CaseStudy } from '../../lib/types'

const BASE = `${import.meta.env.TIRAGN_DICOMWEB_URL || ''}/dicomweb`
type Json = Record<string, { Value?: unknown[] }>
const tag = (o: Json, t: string) => (o[t]?.Value?.[0] as string | number | undefined)
const nums = (o: Json, t: string) => (o[t]?.Value ?? []).map(Number).filter((n) => Number.isFinite(n) && n > 0)

async function dicomweb(path: string, accept: string): Promise<Response> {
  const token = await accessToken()
  // Signed out (the public tour) sends no token; the proxy then serves tour studies only.
  const res = await fetch(`${BASE}${path}`, { headers: token ? { accept, authorization: `Bearer ${token}` } : { accept } })
  if (!res.ok) throw new Error(res.status === 403 ? 'You do not have access to these images.' : `Image server error (${res.status})`)
  return res
}

interface Series { uid: string; modality: string; description: string; count: number }
interface Instance { uid: string; spacing: [number, number] | null; approx: boolean }
type Pt = { x: number; y: number }
type Mark = { kind: 'length' | 'angle'; pts: Pt[] }
type Tool = 'pan' | 'length' | 'angle'

/** CT window presets [center, width] in Hounsfield units; "Default" uses the image's own window. */
const PRESETS: Record<string, [number, number] | null> = {
  Default: null, Brain: [40, 80], 'Soft tissue': [40, 400], Lung: [-600, 1500], Bone: [400, 1800],
}

type Mode = 'ohif' | 'quick'

/**
 * FR-VIEW-01: the OHIF Viewer v3 for diagnostic reading, and a light quick viewer for phones and
 * slow connections (FR-VIEW-05). Both load images only through the DICOMweb proxy.
 */
export function Viewer({ studies, defaultMode = 'quick', diagnostic = true }: { studies: CaseStudy[]; defaultMode?: Mode; diagnostic?: boolean }) {
  const imported = studies.filter((s) => s.ingest_status === 'imported')
  const [chosen, setMode] = useState<Mode>(defaultMode)
  // The diagnostic viewer (OHIF) is for our radiologists and admins only; case owners get Quick view.
  const mode: Mode = diagnostic ? chosen : 'quick'
  if (!imported.length) return <div className="card muted">No images imported for this case yet.</div>
  return (
    <div className="viewer-wrap">
      {diagnostic && <div className="seg viewer-mode" role="tablist" aria-label="Viewer">
        <button type="button" role="tab" aria-selected={mode === 'ohif'} aria-pressed={mode === 'ohif'} onClick={() => setMode('ohif')}>Diagnostic viewer (OHIF)</button>
        <button type="button" role="tab" aria-selected={mode === 'quick'} aria-pressed={mode === 'quick'} onClick={() => setMode('quick')}>Quick view</button>
      </div>}
      {mode === 'ohif' ? <OhifViewer studyUids={imported.map((s) => s.study_instance_uid)} /> : <QuickViewer studies={imported} />}
    </div>
  )
}

/** Shared with /ohif/app-config.js (same origin): where the proxy is and the current JWT. */
declare global { interface Window { TIRAGN_OHIF?: { dicomweb: string; token: string } } }

function OhifViewer({ studyUids }: { studyUids: string[] }) {
  const frame = useRef<HTMLIFrameElement>(null)
  const [ready, setReady] = useState(false)
  useEffect(() => {
    let live = true
    const refresh = async () => {
      const token = (await accessToken()) ?? ''
      window.TIRAGN_OHIF = { dicomweb: import.meta.env.TIRAGN_DICOMWEB_URL || '', token }
      if (live) setReady(true)
    }
    void refresh()
    // The SDK renews the 15-minute JWT; hand OHIF the current one every minute.
    const t = setInterval(refresh, 60_000)
    return () => { live = false; clearInterval(t) }
  }, [])
  const src = `/ohif/viewer?StudyInstanceUIDs=${studyUids.map(encodeURIComponent).join(',')}`
  return (
    <section className="ohif card">
      <div className="row between wrap">
        <span className="small muted">Window/level, measurements, layouts, MPR and hanging protocols. Images come through Tiragn's access-checked proxy.</span>
        <button type="button" className="ghost small" onClick={() => frame.current?.requestFullscreen?.()}>Full screen</button>
      </div>
      {ready ? <iframe ref={frame} src={src} title="OHIF diagnostic viewer" allow="fullscreen" className="ohif-frame" />
        : <p className="muted">Loading viewer…</p>}
    </section>
  )
}

function QuickViewer({ studies }: { studies: CaseStudy[] }) {
  const imported = studies
  const [studyUid, setStudyUid] = useState(imported[0]?.study_instance_uid ?? '')
  const [series, setSeries] = useState<Series[]>([])
  const [error, setError] = useState('')
  const [tool, setTool] = useState<Tool>('pan')
  const [preset, setPreset] = useState('Default')
  const [layout, setLayout] = useState<1 | 2>(1)

  useEffect(() => {
    if (!studyUid) return
    dicomweb(`/studies/${studyUid}/series`, 'application/dicom+json').then((r) => r.json()).then((rows: Json[]) => {
      setSeries(rows.map((r) => ({ uid: String(tag(r, '0020000E')), modality: String(tag(r, '00080060') ?? ''),
        description: String(tag(r, '0008103E') ?? ''), count: Number(tag(r, '00201209') ?? 0) })))
    }, (e) => setError(e.message))
  }, [studyUid])

  const ct = series.some((s) => s.modality === 'CT')
  return (
    <section className="viewer card">
      <div className="viewer-tools row wrap">
        {imported.length > 1 && (
          <select value={studyUid} onChange={(e) => setStudyUid(e.target.value)} aria-label="Study">
            {imported.map((s, i) => <option key={s.id} value={s.study_instance_uid}>Study {i + 1}</option>)}
          </select>
        )}
        <div className="seg" role="group" aria-label="Tool">
          {([['pan', 'Pan'], ['length', 'Length'], ['angle', 'Angle']] as const).map(([t, label]) => (
            <button key={t} type="button" aria-pressed={tool === t} onClick={() => setTool(t)}>{label}</button>
          ))}
        </div>
        {ct && (
          <select value={preset} onChange={(e) => setPreset(e.target.value)} aria-label="Window preset">
            {Object.keys(PRESETS).map((p) => <option key={p} value={p}>{p === 'Default' ? 'Window: default' : `Window: ${p}`}</option>)}
          </select>
        )}
        {series.length > 1 && (
          <button type="button" aria-pressed={layout === 2} onClick={() => setLayout(layout === 1 ? 2 : 1)}>
            {layout === 1 ? 'Two series' : 'One series'}
          </button>
        )}
      </div>
      {error && <p className="error small">{error}</p>}
      <div className={`viewports n${layout}`}>
        {series.length > 0 && Array.from({ length: layout }, (_, i) => (
          <Viewport key={`${studyUid}-${i}`} studyUid={studyUid} series={series} initial={series[Math.min(i, series.length - 1)].uid}
            tool={tool} window={PRESETS[preset] ?? null} />
        ))}
      </div>
      <p className="muted tiny">
        Scroll or ↑/↓: next image · Ctrl+scroll: zoom · drag: pan · double-click: 2× ·
        Length: drag across · Angle: click three points · measurements are in millimetres when the image records its pixel spacing
      </p>
    </section>
  )
}

function Viewport({ studyUid, series, initial, tool, window: win }: {
  studyUid: string; series: Series[]; initial: string; tool: Tool; window: [number, number] | null
}) {
  const [seriesUid, setSeriesUid] = useState(initial)
  const [instances, setInstances] = useState<Instance[]>([])
  const [idx, setIdx] = useState(0)
  const [src, setSrc] = useState('')
  const [size, setSize] = useState({ w: 0, h: 0 })
  const [error, setError] = useState('')
  const [view, setView] = useState({ zoom: 1, x: 0, y: 0, bright: 100, contrast: 100, invert: false })
  const [marks, setMarks] = useState<Record<string, Mark[]>>({})
  const [draft, setDraft] = useState<Mark | null>(null)
  const cache = useRef(new Map<string, string>())
  const drag = useRef<{ x: number; y: number } | null>(null)
  const box = useRef<HTMLDivElement>(null)
  const frame = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!seriesUid) return
    const fields = 'includefield=00280030&includefield=00181164'
    dicomweb(`/studies/${studyUid}/series/${seriesUid}/instances?${fields}`, 'application/dicom+json').then((r) => r.json()).then((rows: Json[]) => {
      const sorted = rows.sort((a, b) => Number(tag(a, '00200013') ?? 0) - Number(tag(b, '00200013') ?? 0))
      setInstances(sorted.map((r) => {
        const ps = nums(r, '00280030')
        const ips = nums(r, '00181164')
        const sp = ps.length === 2 ? ps : ips.length === 2 ? ips : null
        return { uid: String(tag(r, '00080018')), spacing: sp ? [sp[0], sp[1]] : null, approx: ps.length !== 2 && !!sp }
      }))
      setIdx(0)
    }, (e) => setError(e.message))
  }, [studyUid, seriesUid])

  const inst = instances[idx]
  useEffect(() => {
    if (!inst) return
    const q = win ? `?window=${win[0]},${win[1]},linear` : ''
    const key = `${seriesUid}/${inst.uid}${q}`
    const hit = cache.current.get(key)
    if (hit) return setSrc(hit)
    let live = true
    dicomweb(`/studies/${studyUid}/series/${seriesUid}/instances/${inst.uid}/rendered${q}`, 'image/jpeg, image/png')
      .then((r) => r.blob()).then((b) => {
        const url = URL.createObjectURL(b)
        cache.current.set(key, url)
        if (live) setSrc(url)
      }, (e) => live && setError(e.message))
    return () => { live = false }
  }, [inst, studyUid, seriesUid, win])

  useEffect(() => () => cache.current.forEach((u) => URL.revokeObjectURL(u)), [])

  // React's wheel handler is passive, so it cannot stop the page from scrolling or the
  // browser from zooming on Ctrl+scroll: listen natively.
  useEffect(() => {
    const el = box.current
    if (!el) return
    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      if (e.ctrlKey || e.metaKey) setView((v) => ({ ...v, zoom: Math.min(8, Math.max(0.5, v.zoom * (e.deltaY < 0 ? 1.1 : 0.9))) }))
      else setIdx((i) => Math.min(instances.length - 1, Math.max(0, i + (e.deltaY > 0 ? 1 : -1))))
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [instances.length])

  /** Screen point → image pixel coordinates, whatever the zoom and pan. */
  const toImage = (e: { clientX: number; clientY: number }): Pt | null => {
    const r = frame.current?.getBoundingClientRect()
    if (!r || !size.w) return null
    return { x: ((e.clientX - r.left) / r.width) * size.w, y: ((e.clientY - r.top) / r.height) * size.h }
  }
  const key = inst ? `${seriesUid}/${inst.uid}` : ''
  const addMark = (m: Mark) => setMarks((all) => ({ ...all, [key]: [...(all[key] ?? []), m] }))

  function down(e: RPointerEvent) {
    ;(e.target as Element).setPointerCapture?.(e.pointerId)
    if (tool === 'pan') { drag.current = { x: e.clientX - view.x, y: e.clientY - view.y }; return }
    const p = toImage(e)
    if (!p) return
    if (tool === 'length') setDraft({ kind: 'length', pts: [p, p] })
    else {
      const pts = [...(draft?.kind === 'angle' ? draft.pts : []), p]
      if (pts.length === 3) { addMark({ kind: 'angle', pts }); setDraft(null) } else setDraft({ kind: 'angle', pts })
    }
  }
  function move(e: RPointerEvent) {
    if (tool === 'pan' && drag.current) { const d = drag.current; setView((v) => ({ ...v, x: e.clientX - d.x, y: e.clientY - d.y })); return }
    if (tool === 'length' && draft) { const p = toImage(e); if (p) setDraft({ ...draft, pts: [draft.pts[0], p] }) }
  }
  function up() {
    drag.current = null
    if (tool === 'length' && draft) {
      const [a, b] = draft.pts
      if (Math.hypot(b.x - a.x, b.y - a.y) > 2) addMark(draft)
      setDraft(null)
    }
  }

  const reset = () => { setView({ zoom: 1, x: 0, y: 0, bright: 100, contrast: 100, invert: false }); setMarks((m) => ({ ...m, [key]: [] })); setDraft(null) }
  const shown = [...(marks[key] ?? []), ...(draft ? [draft] : [])]
  const stroke = Math.max(1.5, size.w / 400)
  return (
    <div className="vp">
      <div className="viewer-tools row wrap">
        <select value={seriesUid} onChange={(e) => setSeriesUid(e.target.value)} aria-label="Series">
          {series.map((s, i) => <option key={s.uid} value={s.uid}>{s.modality} {s.description || `Series ${i + 1}`} ({s.count || '?'})</option>)}
        </select>
        <button type="button" onClick={() => setIdx(Math.max(0, idx - 1))} disabled={idx === 0} aria-label="Previous image">◀</button>
        <span className="small">{instances.length ? `${idx + 1} / ${instances.length}` : '—'}</span>
        <button type="button" onClick={() => setIdx(Math.min(instances.length - 1, idx + 1))} disabled={idx >= instances.length - 1} aria-label="Next image">▶</button>
        <label className="small">Brightness<input type="range" min={30} max={250} value={view.bright} onChange={(e) => setView({ ...view, bright: +e.target.value })} /></label>
        <label className="small">Contrast<input type="range" min={30} max={300} value={view.contrast} onChange={(e) => setView({ ...view, contrast: +e.target.value })} /></label>
        <button type="button" onClick={() => setView({ ...view, invert: !view.invert })} aria-pressed={view.invert}>Invert</button>
        <button type="button" onClick={reset}>Reset</button>
      </div>
      {error && <p className="error small">{error}</p>}
      <div ref={box} className={`viewport tool-${tool}`} tabIndex={0} aria-label="Image viewport"
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown' || e.key === 'ArrowRight') { e.preventDefault(); setIdx((i) => Math.min(instances.length - 1, i + 1)) }
          if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') { e.preventDefault(); setIdx((i) => Math.max(0, i - 1)) }
          if (e.key === 'Escape') setDraft(null)
        }}
        onPointerDown={down} onPointerMove={move} onPointerUp={up}
        onDoubleClick={() => tool === 'pan' && setView({ ...view, zoom: view.zoom === 1 ? 2 : 1, x: 0, y: 0 })}>
        {src ? (
          <div ref={frame} className="vp-frame" style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.zoom})` }}>
            <img src={src} alt={`Image ${idx + 1}`} draggable={false}
              onLoad={(e) => setSize({ w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight })}
              style={{ filter: `brightness(${view.bright}%) contrast(${view.contrast}%) ${view.invert ? 'invert(1)' : ''}` }} />
            {size.w > 0 && (
              <svg className="vp-marks" viewBox={`0 0 ${size.w} ${size.h}`} aria-hidden="true">
                {shown.map((m, i) => <MarkShape key={i} m={m} inst={inst} stroke={stroke} />)}
              </svg>
            )}
          </div>
        ) : <span className="muted">Loading image…</span>}
      </div>
      {shown.length > 0 && (
        <ul className="vp-readout small" aria-live="polite">
          {shown.map((m, i) => <li key={i}>{m.kind === 'length' ? 'Length' : 'Angle'} {i + 1}: {label(m, inst)}</li>)}
        </ul>
      )}
    </div>
  )
}

function label(m: Mark, inst: Instance | undefined): string {
  if (m.kind === 'angle') {
    if (m.pts.length < 3) return '…'
    const [a, b, c] = m.pts
    const v1 = Math.atan2(a.y - b.y, a.x - b.x)
    const v2 = Math.atan2(c.y - b.y, c.x - b.x)
    let deg = Math.abs((v1 - v2) * 180 / Math.PI)
    if (deg > 180) deg = 360 - deg
    return `${deg.toFixed(1)}°`
  }
  const [a, b] = m.pts
  const dx = b.x - a.x
  const dy = b.y - a.y
  // PixelSpacing is [row spacing (vertical), column spacing (horizontal)] in mm.
  if (inst?.spacing) {
    const mm = Math.hypot(dx * inst.spacing[1], dy * inst.spacing[0])
    return `${mm.toFixed(1)} mm${inst.approx ? ' (detector spacing, approximate)' : ''}`
  }
  return `${Math.hypot(dx, dy).toFixed(0)} px (no pixel spacing in this image)`
}

function MarkShape({ m, inst, stroke }: { m: Mark; inst: Instance | undefined; stroke: number }) {
  const pts = m.pts.map((p) => `${p.x},${p.y}`).join(' ')
  const end = m.pts[m.pts.length - 1]
  return (
    <g>
      <polyline points={pts} fill="none" stroke="#ffd166" strokeWidth={stroke} />
      {m.pts.map((p, i) => <circle key={i} cx={p.x} cy={p.y} r={stroke * 2} fill="#ffd166" />)}
      <text x={end.x + stroke * 4} y={end.y - stroke * 4} fill="#ffd166" fontSize={stroke * 9} paintOrder="stroke" stroke="#000" strokeWidth={stroke}>
        {label(m, inst)}
      </text>
    </g>
  )
}
