/**
 * AI assistant for our radiologists and admins (FR-AI): a full-page chat with text and images,
 * using the person's own key for Google, Anthropic, OpenAI or Amazon Bedrock. The key and the
 * conversation go straight from this browser to the provider. The conversation is kept only in
 * this page's memory: it is not saved in Tiragn's database or in the browser, and it is gone on
 * New chat, reload or sign-out.
 */
import { IconClose } from '../components/ui'
import { useEffect, useLayoutEffect, useRef, useState, type ClipboardEvent, type DragEvent, type FormEvent, type KeyboardEvent } from 'react'
import { useMe } from '../auth/AuthProvider'
import { describeError, streamReply, type ChatImage, type ChatTurn } from '../lib/ai/chat'
import { BEDROCK_REGIONS, DEFAULT_MODEL, MODELS, PROVIDERS, type AiModel, type Provider } from '../lib/ai/models'
import { forgetKey, getKey, getSetting, saveKey, setSetting } from '../lib/ai/keys'

const MAX_IMAGES = 4
const MAX_EDGE = 1568 // long edge sent to the model; larger images are scaled down first
const ACCEPT = ['image/jpeg', 'image/png', 'image/webp', 'image/gif'] as const
const PROVIDER_ORDER: Provider[] = ['google', 'anthropic', 'openai', 'bedrock']
const FOLLOW_GAP = 96 // px from the bottom within which the view keeps following a reply
const MARK: Record<Provider, string> = { google: 'G', anthropic: 'A', openai: 'O', bedrock: 'B' }

const SUGGESTIONS = [
  { title: 'Draft a report', text: 'Turn these notes into a structured CT chest report with findings and impression:\n' },
  { title: 'Summarize a history', text: 'Summarize this clinical history in three lines for the report header:\n' },
  { title: 'Check a guideline', text: 'Which Fleischner follow-up applies to a 7 mm solid pulmonary nodule in a low-risk patient?' },
  { title: 'Improve wording', text: 'Make this impression clearer and more concise, without changing its meaning:\n' },
]

export function Assistant() {
  const me = useMe()
  const [modelId, setModelId] = useState(() => {
    const saved = getSetting(me.id, 'model', DEFAULT_MODEL)
    return MODELS.some((m) => m.id === saved) ? saved : DEFAULT_MODEL
  })
  const model = MODELS.find((m) => m.id === modelId)!
  const provider = PROVIDERS[model.provider]
  const [region, setRegion] = useState(() => getSetting(me.id, 'bedrock-region', 'us-east-1'))
  const [keyVersion, setKeyVersion] = useState(0)
  void keyVersion // re-read the key after it is saved or removed
  const apiKey = getKey(me.id, model.provider)
  const [editingKey, setEditingKey] = useState(false)
  const [pickerOpen, setPickerOpen] = useState(false)

  const [turns, setTurns] = useState<ChatTurn[]>([])
  const [text, setText] = useState('')
  const [images, setImages] = useState<ChatImage[]>([])
  const [streaming, setStreaming] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [dragging, setDragging] = useState(false)
  const abort = useRef<AbortController | null>(null)
  const scroller = useRef<HTMLDivElement>(null)
  const follow = useRef(true)
  const input = useRef<HTMLTextAreaElement>(null)
  const fileInput = useRef<HTMLInputElement>(null)

  useEffect(() => () => abort.current?.abort(), [])

  // Only the conversation pane scrolls, never the page. It follows a reply while the reader is
  // at the bottom; once they scroll up to read, it stays where they are.
  useLayoutEffect(() => {
    const el = scroller.current
    if (el && follow.current && turns.length > 0) el.scrollTop = el.scrollHeight
  }, [turns, error])
  function onScroll() {
    const el = scroller.current
    if (el) follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < FOLLOW_GAP
  }

  // The message box grows with its text, up to a limit.
  useLayoutEffect(() => {
    const el = input.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 220)}px`
  }, [text])

  function chooseModel(id: string) {
    setModelId(id)
    setSetting(me.id, 'model', id)
    setEditingKey(false)
    setPickerOpen(false)
    setError('')
    setNotice('')
  }

  function newChat() {
    abort.current?.abort()
    setTurns([]); setText(''); setImages([]); setError(''); setNotice('')
    follow.current = true
    input.current?.focus()
  }

  async function addFiles(files: Iterable<File>) {
    setNotice('')
    if (!model.images) { setNotice(`${model.label} reads text only. Choose another model to send images.`); return }
    const room = MAX_IMAGES - images.length
    const picked = [...files].filter((f) => f.type.startsWith('image/'))
    if (picked.length > room) setNotice(`You can send up to ${MAX_IMAGES} images in one message.`)
    const added: ChatImage[] = []
    for (const f of picked.slice(0, Math.max(0, room))) {
      try { added.push(await prepareImage(f)) } catch { setNotice(`Could not read ${f.name}. Use a JPEG, PNG, WebP or GIF image.`) }
    }
    setImages((prev) => [...prev, ...added])
  }

  async function send(e?: FormEvent) {
    e?.preventDefault()
    if (streaming || (!text.trim() && images.length === 0) || !apiKey) return
    if (images.length > 0 && !model.images) { setNotice(`${model.label} reads text only. Remove the images or choose another model.`); return }
    const history: ChatTurn[] = [...turns, { role: 'user', text: text.trim(), images }]
    follow.current = true
    setTurns([...history, { role: 'assistant', text: '', images: [] }])
    setText(''); setImages([]); setError(''); setNotice('')
    setStreaming(true)
    const ctrl = new AbortController()
    abort.current = ctrl
    try {
      await streamReply({
        model, apiKey, region, turns: history, signal: ctrl.signal,
        onText: (chunk) => setTurns((prev) => {
          const last = prev[prev.length - 1]!
          return [...prev.slice(0, -1), { ...last, text: last.text + chunk }]
        }),
      })
    } catch (err) {
      const msg = describeError(err)
      if (msg !== 'Stopped.') setError(msg)
    } finally {
      setStreaming(false)
      abort.current = null
      // Drop an empty reply, so a failed request can simply be sent again.
      setTurns((prev) => (prev.at(-1)?.role === 'assistant' && !prev.at(-1)!.text ? prev.slice(0, -1) : prev))
    }
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send() }
  }
  function onPaste(e: ClipboardEvent) {
    const files = [...e.clipboardData.files].filter((f) => f.type.startsWith('image/'))
    if (files.length) { e.preventDefault(); void addFiles(files) }
  }
  function onDrop(e: DragEvent) {
    e.preventDefault()
    setDragging(false)
    void addFiles(e.dataTransfer.files)
  }

  const needsKey = !apiKey || editingKey
  const canSend = !needsKey && !streaming && (!!text.trim() || images.length > 0)
  return (
    <div className="ai">
      <aside className={`ai-side${pickerOpen ? ' open' : ''}`} aria-label="Models">
        <button type="button" className="ai-new" onClick={newChat}>{IconPlus} New chat</button>
        <div className="ai-side-scroll">
          {PROVIDER_ORDER.map((p) => (
            <div key={p} className="ai-group">
              <div className="ai-group-head">
                <span>{PROVIDERS[p].name}</span>
                {getKey(me.id, p) ? <span className="ai-key-dot on">Key added</span> : <span className="ai-key-dot">No key</span>}
              </div>
              {MODELS.filter((m) => m.provider === p).map((m) => (
                <button key={m.id} type="button" className={`ai-model${m.id === modelId ? ' active' : ''}`} onClick={() => chooseModel(m.id)} disabled={streaming} aria-pressed={m.id === modelId}>
                  <span className={`ai-mark ${m.provider}`} aria-hidden="true">{MARK[m.provider]}</span>
                  <span className="ai-model-name">{m.label}{!m.images && <small>Text only</small>}</span>
                </button>
              ))}
            </div>
          ))}
        </div>
        <p className="ai-side-note">{IconLock}<span>Conversations are not saved. They stay on this page and are gone when you start a new chat, reload or sign out.</span></p>
      </aside>

      <section className="ai-main" onDragEnter={(e) => { e.preventDefault(); if (!needsKey) setDragging(true) }} onDragOver={(e) => e.preventDefault()}
        onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragging(false) }} onDrop={onDrop}>
        <header className="ai-bar">
          <button type="button" className="ai-current" onClick={() => setPickerOpen(!pickerOpen)} aria-expanded={pickerOpen}>
            <span className={`ai-mark ${model.provider}`} aria-hidden="true">{MARK[model.provider]}</span>
            <span className="ai-current-text"><strong>{model.label}</strong><small>{provider.name}{model.provider === 'bedrock' ? ` · ${region}` : ''}</small></span>
            <svg className="ai-caret" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
          </button>
          <div className="ai-bar-right">
            {apiKey && !editingKey && <button type="button" className="ai-chip-btn" onClick={() => setEditingKey(true)}>{IconKey}<span>Your key</span></button>}
            <button type="button" className="ai-chip-btn ai-new-sm" onClick={newChat} aria-label="New chat">{IconPlus}</button>
          </div>
        </header>

        <div className="ai-scroll" ref={scroller} onScroll={onScroll} aria-live="polite" aria-busy={streaming}>
          <div className="ai-thread">
            {needsKey ? (
              <KeyForm
                model={model}
                hasKey={!!apiKey}
                region={region}
                onRegion={(r) => { setRegion(r); setSetting(me.id, 'bedrock-region', r) }}
                onSave={(key) => { saveKey(me.id, model.provider, key); setEditingKey(false); setKeyVersion((v) => v + 1); setTimeout(() => input.current?.focus(), 0) }}
                onForget={() => { forgetKey(me.id, model.provider); setEditingKey(false); setKeyVersion((v) => v + 1) }}
                onCancel={apiKey ? () => setEditingKey(false) : undefined}
              />
            ) : turns.length === 0 ? (
              <div className="ai-welcome">
                <span className="ai-orb" aria-hidden="true">{IconSpark}</span>
                <h1>How can I help with your reading today?</h1>
                <p>Draft reports, summarize histories and check guidelines with {model.label}.</p>
                <div className="ai-suggest">
                  {SUGGESTIONS.map((s) => (
                    <button key={s.title} type="button" onClick={() => { setText(s.text); input.current?.focus() }}>
                      <strong>{s.title}</strong><span>{s.text.split('\n')[0]}</span>
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              turns.map((t, i) => {
                const live = streaming && i === turns.length - 1
                return t.role === 'user' ? (
                  <article key={i} className="ai-msg user">
                    {t.images.length > 0 && (
                      <div className="ai-msg-images">{t.images.map((img, j) => <img key={j} src={`data:${img.mediaType};base64,${img.data}`} alt={img.name} />)}</div>
                    )}
                    {t.text && <div className="ai-user-text">{t.text}</div>}
                  </article>
                ) : (
                  <article key={i} className="ai-msg assistant">
                    <span className="ai-avatar" aria-hidden="true">{IconSpark}</span>
                    <div className="ai-reply">
                      {t.text ? <div className="ai-reply-text">{t.text}{live && <span className="ai-cursor" aria-hidden="true" />}</div>
                        : <div className="ai-typing" aria-label="Writing a reply"><i /><i /><i /></div>}
                      {t.text && !live && <div className="ai-actions"><CopyButton text={t.text} /></div>}
                    </div>
                  </article>
                )
              })
            )}
            {error && <div className="ai-error" role="alert">{IconAlert}<span>{error}</span></div>}
          </div>
        </div>

        {!needsKey && <form className={`ai-composer${dragging ? ' dragging' : ''}`} onSubmit={send}>
          <div className="ai-box">
            {images.length > 0 && (
              <div className="ai-attach">{images.map((img, i) => (
                <span key={i} className="ai-thumb">
                  <img src={`data:${img.mediaType};base64,${img.data}`} alt={img.name} />
                  <button type="button" aria-label={`Remove ${img.name}`} onClick={() => setImages(images.filter((_, j) => j !== i))}><IconClose size={12} /></button>
                </span>
              ))}</div>
            )}
            <textarea
              ref={input}
              rows={1}
              value={text}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={onKeyDown}
              onPaste={onPaste}
              placeholder={needsKey ? `Add your ${provider.keyLabel} to start` : `Message ${model.label}`}
              disabled={needsKey}
              aria-label="Message"
            />
            <div className="ai-box-row">
              <input ref={fileInput} type="file" accept={ACCEPT.join(',')} multiple hidden onChange={(e) => { void addFiles(e.target.files ?? []); e.target.value = '' }} />
              <button type="button" className="ai-icon" onClick={() => fileInput.current?.click()} disabled={needsKey || !model.images || images.length >= MAX_IMAGES}
                aria-label="Attach images" title={model.images ? 'Attach images (you can also paste or drop them)' : `${model.label} reads text only`}>{IconClip}</button>
              {notice && <span className="ai-notice">{notice}</span>}
              <span className="grow" />
              {streaming
                ? <button type="button" className="ai-send stop" onClick={() => abort.current?.abort()} aria-label="Stop">{IconStop}</button>
                : <button className="ai-send" disabled={!canSend} aria-label="Send">{IconSend}</button>}
            </div>
            {dragging && <div className="ai-drop" aria-hidden="true">Drop images to attach</div>}
          </div>
          <p className="ai-foot">Remove patient names and ID numbers before sending. Check every draft before it goes into a report.</p>
        </form>}
      </section>
      {pickerOpen && <button type="button" className="ai-scrim" aria-label="Close models" onClick={() => setPickerOpen(false)} />}
    </div>
  )
}

function KeyForm({ model, hasKey, region, onRegion, onSave, onForget, onCancel }: {
  model: AiModel; hasKey: boolean; region: string
  onRegion: (r: string) => void; onSave: (key: string) => void; onForget: () => void; onCancel?: () => void
}) {
  const p = PROVIDERS[model.provider]
  const [key, setKey] = useState('')
  return (
    <form className="ai-keycard" onSubmit={(e) => { e.preventDefault(); if (key.trim()) onSave(key) }}>
      <span className="ai-orb" aria-hidden="true">{IconKey}</span>
      <h2>{hasKey ? `Change your ${p.keyLabel}` : `Connect your ${p.keyLabel}`}</h2>
      <p className="muted">{model.label} runs on {p.name}, billed to your own account. {p.keyHelp}{' '}
        <a href={p.keyUrl} target="_blank" rel="noopener noreferrer">Get a key</a></p>
      <label>{p.keyLabel}
        <input type="password" autoComplete="off" spellCheck={false} value={key} onChange={(e) => setKey(e.target.value)} placeholder={hasKey ? 'Paste a new key' : 'Paste your key'} required />
      </label>
      {model.provider === 'bedrock' && (
        <label>AWS Region of the key
          <select value={region} onChange={(e) => onRegion(e.target.value)}>
            {BEDROCK_REGIONS.map((r) => <option key={r}>{r}</option>)}
          </select>
        </label>
      )}
      <div className="ai-keytip"><strong>Use a limited key.</strong> {p.limitTip}</div>
      <ul className="ai-keyfacts">
        <li>{IconLock}<span>Sent only to {p.name}, never to Tiragn</span></li>
        <li>{IconClock}<span>Kept for this tab only; removed when you close it or sign out</span></li>
      </ul>
      <div className="ai-keyactions">
        {hasKey && <button type="button" className="link danger" onClick={onForget}>Remove key</button>}
        <span className="grow" />
        {onCancel && <button type="button" className="ghost" onClick={onCancel}>Cancel</button>}
        <button className="primary" disabled={!key.trim()}>Save key</button>
      </div>
    </form>
  )
}

function CopyButton({ text }: { text: string }) {
  const [done, setDone] = useState(false)
  return (
    <button type="button" className="ai-act" onClick={async () => {
      try { await navigator.clipboard.writeText(text); setDone(true); setTimeout(() => setDone(false), 1500) } catch { /* clipboard blocked */ }
    }}>{done ? IconCheck : IconCopy}{done ? 'Copied' : 'Copy'}</button>
  )
}

/** Reads an image, scaling it down so the long edge is at most MAX_EDGE pixels. */
async function prepareImage(file: File): Promise<ChatImage> {
  const bitmap = await createImageBitmap(file)
  const scale = Math.min(1, MAX_EDGE / Math.max(bitmap.width, bitmap.height))
  const keep = scale === 1 && file.size <= 3_500_000 && (ACCEPT as readonly string[]).includes(file.type)
  if (keep) {
    bitmap.close()
    return { mediaType: file.type as ChatImage['mediaType'], data: await toBase64(file), name: file.name }
  }
  const canvas = document.createElement('canvas')
  canvas.width = Math.round(bitmap.width * scale)
  canvas.height = Math.round(bitmap.height * scale)
  canvas.getContext('2d')!.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
  bitmap.close()
  const blob = await new Promise<Blob>((resolve, reject) => canvas.toBlob((b) => (b ? resolve(b) : reject(new Error('encode'))), 'image/jpeg', 0.9))
  return { mediaType: 'image/jpeg', data: await toBase64(blob), name: file.name }
}

function toBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const r = new FileReader()
    r.onload = () => resolve(String(r.result).split(',', 2)[1] ?? '')
    r.onerror = () => reject(r.error)
    r.readAsDataURL(blob)
  })
}

const svg = { width: 18, height: 18, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const, 'aria-hidden': true }
const IconPlus = <svg {...svg}><path d="M12 5v14M5 12h14" /></svg>
const IconSend = <svg {...svg} strokeWidth={2.4}><path d="M12 19V5M5 12l7-7 7 7" /></svg>
const IconStop = <svg {...svg}><rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor" /></svg>
const IconClip = <svg {...svg}><path d="M21.4 11.05l-9.19 9.19a6 6 0 0 1-8.49-8.49l9.2-9.19a4 4 0 0 1 5.65 5.66l-9.2 9.19a2 2 0 0 1-2.82-2.83l8.49-8.48" /></svg>
const IconCopy = <svg {...svg} width={15} height={15}><rect x="9" y="9" width="12" height="12" rx="2" /><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" /></svg>
const IconCheck = <svg {...svg} width={15} height={15}><path d="M20 6L9 17l-5-5" /></svg>
const IconKey = <svg {...svg}><circle cx="7.5" cy="15.5" r="4.5" /><path d="M10.7 12.3L21 2M16 7l3 3M19 4l2 2" /></svg>
const IconLock = <svg {...svg} width={15} height={15}><rect x="4" y="11" width="16" height="10" rx="2" /><path d="M8 11V7a4 4 0 0 1 8 0v4" /></svg>
const IconClock = <svg {...svg} width={15} height={15}><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></svg>
const IconAlert = <svg {...svg}><circle cx="12" cy="12" r="9" /><path d="M12 8v5M12 16h.01" /></svg>
const IconSpark = <svg {...svg}><path d="M12 3l1.9 5.6L19.5 10.5l-5.6 1.9L12 18l-1.9-5.6L4.5 10.5l5.6-1.9z" /><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z" /></svg>
