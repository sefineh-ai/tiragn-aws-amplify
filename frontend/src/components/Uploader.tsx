/** Drag-and-drop uploader with per-file progress, pause/resume and automatic resume after reload. */
import { useRef, useState } from 'react'
import { ApiError } from '../lib/api'
import { fmtBytes } from '../lib/format'
import { kindFor, uploadFile, type Progress } from '../lib/upload'
import { t } from '../lib/i18n'

interface Item { file: File; progress: Progress; result?: string; error?: string; ctrl?: AbortController }

export function Uploader({ caseId, onChange }: { caseId: string; onChange: () => void }) {
  const [items, setItems] = useState<Item[]>([])
  const input = useRef<HTMLInputElement>(null)
  const folder = useRef<HTMLInputElement>(null)
  const [drag, setDrag] = useState(false)

  const update = (file: File, patch: Partial<Item>) =>
    setItems((xs) => xs.map((x) => (x.file === file ? { ...x, ...patch } : x)))

  async function run(file: File) {
    const ctrl = new AbortController()
    update(file, { ctrl, error: undefined, progress: { sent: 0, total: file.size, state: 'uploading' } })
    try {
      const out = await uploadFile(caseId, file, (p) => update(file, { progress: p }), ctrl.signal)
      update(file, { result: out.status === 'rejected' ? `${t('Rejected')}: ${out.rejection_reason}` : t('Uploaded'), ctrl: undefined })
      onChange()
    } catch (e) {
      if (ctrl.signal.aborted) return update(file, { progress: { sent: 0, total: file.size, state: 'paused' }, ctrl: undefined })
      update(file, { error: e instanceof ApiError ? e.message : t('Upload stopped. Your progress is saved: press Resume.'),
        progress: { sent: 0, total: file.size, state: 'failed' }, ctrl: undefined })
    }
  }

  function add(files: FileList | File[] | null) {
    if (!files) return
    // A study folder also holds index and system files (DICOMDIR, .DS_Store, Thumbs.db): skip them.
    const list = [...files].filter((f) => !/^(\.|dicomdir$|thumbs\.db$|desktop\.ini$)/i.test(f.name) && f.size > 0)
    if (!list.length) return
    setItems((xs) => [...xs, ...list.map((file) => ({ file, progress: { sent: 0, total: file.size, state: 'uploading' as const } }))])
    // One file at a time: on a slow link, finishing one beats half-finishing many.
    void list.reduce((p, f) => p.then(() => run(f)), Promise.resolve())
  }

  return (
    <div>
      <div className={`dropzone${drag ? ' over' : ''}`}
        onDragOver={(e) => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); void dropped(e.dataTransfer).then(add) }}
        onClick={() => input.current?.click()} role="button" tabIndex={0}
        onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') input.current?.click() }}>
        <strong>{t('Add Scans or documents')}</strong>
        <span className="muted small">{t('DICOM files, a study folder or a ZIP, JPEG/PNG photos of films, PDF referral letters. Uploads resume if your connection drops.')}</span>
        <span className="small">{t('or')} <button type="button" className="link" onClick={(e) => { e.stopPropagation(); folder.current?.click() }}>{t('choose a whole folder')}</button></span>
        <input ref={folder} type="file" hidden multiple {...{ webkitdirectory: '' }}
          onChange={(e) => { add(e.target.files); e.target.value = '' }} />
        <input ref={input} type="file" multiple hidden accept=".dcm,.zip,application/dicom,application/zip,image/jpeg,image/png,application/pdf"
          onChange={(e) => { add(e.target.files); e.target.value = '' }} />
      </div>
      {items.length > 0 && (
        <ul className="uploads">
          {items.map((it) => {
            const pct = it.progress.total ? Math.round((it.progress.sent / it.progress.total) * 100) : 0
            return (
              <li key={`${it.file.name}-${it.file.lastModified}`}>
                <div className="row between">
                  <span className="ellipsis">{it.file.name} <span className="muted small">{fmtBytes(it.file.size)} · {kindFor(it.file).replace('_upload', '')}</span></span>
                  {it.ctrl ? <button className="link small" onClick={() => it.ctrl?.abort()}>{t('Pause')}</button>
                    : !it.result && <button className="link small" onClick={() => run(it.file)}>{t('Resume')}</button>}
                </div>
                <progress max={100} value={it.result ? 100 : pct} aria-label={`${it.file.name}: ${t('upload progress')}`} />
                <span className={`small ${it.result?.startsWith(t('Rejected')) || it.error ? 'error' : 'muted'}`}>
                  {it.result ?? it.error ?? (it.progress.state === 'retrying' ? t('Connection slow, retrying…') : it.progress.state === 'paused' ? t('Paused') : `${pct}%`)}
                </span>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

/** Files from a drop, walking into dropped folders (FR-SUB-02). */
async function dropped(dt: DataTransfer): Promise<File[]> {
  const entries = [...dt.items].map((i) => i.webkitGetAsEntry?.()).filter((x): x is FileSystemEntry => !!x)
  if (!entries.some((e) => e.isDirectory)) return [...dt.files]
  const out: File[] = []
  const walk = async (entry: FileSystemEntry): Promise<void> => {
    if (entry.isFile) {
      out.push(await new Promise<File>((ok, fail) => (entry as FileSystemFileEntry).file(ok, fail)))
    } else if (entry.isDirectory) {
      const reader = (entry as FileSystemDirectoryEntry).createReader()
      // readEntries returns at most 100 at a time: keep reading until it returns none.
      for (;;) {
        const batch = await new Promise<FileSystemEntry[]>((ok, fail) => reader.readEntries(ok, fail))
        if (!batch.length) break
        for (const child of batch) await walk(child)
      }
    }
  }
  for (const e of entries) await walk(e)
  return out
}
