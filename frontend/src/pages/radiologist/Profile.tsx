/** FR-VER-01/02, FR-SHF-01..03: profile, license, weekly schedule, unavailable dates, "available now". */
import { useEffect, useState, type FormEvent } from 'react'
import { useAuth, useMe } from '../../auth/AuthProvider'
import { ErrorBox, IconClose, useLoad } from '../../components/ui'
import { ApiError, get, post, put } from '../../lib/api'
import { browserTz, isExpired } from '../../lib/format'
import { MODALITIES, MODALITY_LABEL, SUBSPECIALTIES } from '../../lib/types'

const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
type Kind = 'license' | 'qualification' | 'cv'
interface Lic { id: string; kind: Kind; title: string | null; license_number: string | null; issuing_authority: string | null; country: string | null; expires_on: string | null; has_document: boolean; verified_at: string | null; declined_at: string | null; declined_reason: string | null }
interface Avail { timezone: string; windows: { weekday: number; start_local: string; end_local: string }[]; unavailable: { date_from: string; date_to: string }[] }

export function Profile() {
  const me = useMe()
  const { refresh } = useAuth()
  const p = me.radiologist
  const [prof, setProf] = useState({
    country: p?.country ?? 'ET', modalities: p?.modalities ?? [], subspecialties: p?.subspecialties ?? [],
    escalation_opt_in: p?.escalation_opt_in ?? false,
  })
  const [msg, setMsg] = useState('')
  async function saveProfile(e: FormEvent) {
    e.preventDefault()
    try {
      await put('/radiologists/me/profile', prof)
      setMsg('Profile saved.')
      await refresh()
    } catch (err) { setMsg(err instanceof ApiError ? err.message : 'Could not save.') }
  }
  return (
    <>
      <h1>Profile &amp; schedule</h1>
      {p && <p>Verification: <span className={`badge v-${p.verification_status}`}>{p.verification_status}</span>
        {p.rejection_reason && <span className="error small"> {p.rejection_reason}</span>}</p>}
      <form className="card stack" onSubmit={saveProfile}>
        <h3>Professional profile</h3>
        <label>Where you practice
          <select value={prof.country} onChange={(e) => setProf({ ...prof, country: e.target.value as 'ET' | 'US' })}>
            <option value="ET">Ethiopia (day coverage)</option><option value="US">United States (overnight coverage)</option>
          </select>
        </label>
        <fieldset><legend>Modalities you read <span className="muted small">(none = all)</span></legend>
          <div className="row wrap">{MODALITIES.map((m) => (
            <label key={m} className="check"><input type="checkbox" checked={prof.modalities.includes(m)}
              onChange={(e) => setProf({ ...prof, modalities: e.target.checked ? [...prof.modalities, m] : prof.modalities.filter((x) => x !== m) })} />{MODALITY_LABEL[m]}</label>
          ))}</div>
        </fieldset>
        <fieldset><legend>Subspecialties <span className="muted small">(none = all cases)</span></legend>
          <div className="row wrap">{SUBSPECIALTIES.map((s) => (
            <label key={s} className="check"><input type="checkbox" checked={prof.subspecialties.includes(s)}
              onChange={(e) => setProf({ ...prof, subspecialties: e.target.checked ? [...prof.subspecialties, s] : prof.subspecialties.filter((x) => x !== s) })} />{s}</label>
          ))}</div>
        </fieldset>
        <label className="check"><input type="checkbox" checked={prof.escalation_opt_in} onChange={(e) => setProf({ ...prof, escalation_opt_in: e.target.checked })} />
          Alert me about escalated emergency cases even when I am off duty</label>
        <button className="primary">Save profile</button>
        {msg && <p className="small">{msg}</p>}
      </form>
      {p && <Licenses onChange={refresh} />}
      {p && <AvailableNow value={p.available_now} onChange={refresh} />}
      {p && <Schedule />}
    </>
  )
}

const EMPTY = { title: '', license_number: '', issuing_authority: '', country: '', expires_on: '' }

/** FR-VER-01: a practicing license and a CV (both required), and any qualifications (degree, specialty certificate, MSc, PhD). */
function Licenses({ onChange }: { onChange: () => Promise<void> }) {
  const { data, reload, error } = useLoad(() => get<Lic[]>('/radiologists/me/licenses'))
  const of = (kind: Kind) => data?.filter((l) => l.kind === kind) ?? []
  const uploaded = () => { reload(); void onChange() } // the profile may move from expired or rejected back to pending
  return (
    <section className="card">
      <h3>Your documents</h3>
      <p className="small muted">An administrator checks each document before you can read cases. Upload each one separately as a PDF, JPEG or PNG (max 20 MB).</p>
      <ErrorBox error={error} />
      {data && <div className="docs">
        <DocSection kind="license" title="Practicing license" need="Required" hint="Your current license to practice radiology in Ethiopia or the United States." items={of('license')} onUploaded={uploaded} />
        <DocSection kind="cv" title="CV" need="Required" hint="Your curriculum vitae." items={of('cv')} onUploaded={uploaded} />
        <DocSection kind="qualification" title="Qualifications" need="Optional" hint="Your degree, specialty certificate, MSc or PhD. Add one at a time." items={of('qualification')} onUploaded={uploaded} />
      </div>}
    </section>
  )
}

const ADD_LABEL: Record<Kind, string> = { license: 'Upload a new license', cv: 'Upload a new CV', qualification: 'Add a qualification' }

function DocSection({ kind, title, need, hint, items, onUploaded }: {
  kind: Kind; title: string; need: 'Required' | 'Optional'; hint: string; items: Lic[]; onUploaded: () => void
}) {
  const current = items.some((l) => !l.declined_at && l.has_document)
  const missing = need === 'Required' && !current
  const [open, setOpen] = useState(false)
  const showForm = open || missing
  return (
    <div className={`doc${missing ? ' doc-missing' : ''}`}>
      <div className="doc-head">
        <div>
          <h4>{title} <span className={`doc-need${need === 'Required' ? ' req' : ''}`}>{need}</span></h4>
          <p className="small muted">{hint}</p>
        </div>
        {!showForm && <button type="button" onClick={() => setOpen(true)}>{ADD_LABEL[kind]}</button>}
      </div>
      {items.length > 0 && (
        <ul className="files">{items.map((l) => <li key={l.id}>{describe(l)} <LicenseState l={l} /></li>)}</ul>
      )}
      {showForm && <UploadForm kind={kind} onCancel={missing ? undefined : () => setOpen(false)} onDone={() => { setOpen(false); onUploaded() }} />}
    </div>
  )
}

function UploadForm({ kind, onDone, onCancel }: { kind: Kind; onDone: () => void; onCancel?: () => void }) {
  const [f, setF] = useState(EMPTY)
  const [file, setFile] = useState<File | null>(null)
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  async function add(e: FormEvent) {
    e.preventDefault()
    if (!file) return
    setBusy(true); setMsg('')
    try {
      const fields = kind === 'license'
        ? { license_number: f.license_number, issuing_authority: f.issuing_authority, country: f.country, expires_on: f.expires_on }
        : kind === 'qualification'
          ? { title: f.title, issuing_authority: f.issuing_authority, country: f.country || null, expires_on: f.expires_on || null }
          : {}
      const r = await post<{ upload_url: string; content_type: string }>('/radiologists/me/licenses', {
        kind, ...fields, file_name: file.name, content_type: file.type, size_bytes: file.size })
      const up = await fetch(r.upload_url, { method: 'PUT', body: file, headers: { 'content-type': r.content_type } })
      if (!up.ok) throw new Error('upload')
      onDone()
    } catch (err) {
      setMsg(err instanceof ApiError ? err.message : 'Could not upload the document. Try again.')
      setBusy(false)
    }
  }
  return (
    <form className="form-grid doc-form" onSubmit={add}>
      {kind === 'license' && <>
        <label>License number<input required value={f.license_number} onChange={(e) => setF({ ...f, license_number: e.target.value })} /></label>
        <label>Issuing authority<input required value={f.issuing_authority} onChange={(e) => setF({ ...f, issuing_authority: e.target.value })} placeholder="Ministry of Health, NYSED…" /></label>
        <label>Country<CountrySelect required value={f.country} onChange={(country) => setF({ ...f, country })} /></label>
        <label>Expires on<input type="date" required value={f.expires_on} onChange={(e) => setF({ ...f, expires_on: e.target.value })} /></label>
      </>}
      {kind === 'qualification' && <>
        <label>Qualification<input required value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="MD, MSc in Radiology, PhD…" /></label>
        <label>Institution<input required value={f.issuing_authority} onChange={(e) => setF({ ...f, issuing_authority: e.target.value })} placeholder="Addis Ababa University…" /></label>
        <label>Country<CountrySelect value={f.country} onChange={(country) => setF({ ...f, country })} /></label>
        <label>Expires on (if it does)<input type="date" value={f.expires_on} onChange={(e) => setF({ ...f, expires_on: e.target.value })} /></label>
      </>}
      <label className="span2">{kind === 'cv' ? 'Your CV' : kind === 'license' ? 'Scan of your license' : 'Scan of the certificate'}
        <input type="file" required accept="application/pdf,image/jpeg,image/png" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
      <div className="row span2">
        <button className="primary" disabled={busy}>{busy ? 'Uploading…' : kind === 'cv' ? 'Upload CV' : kind === 'license' ? 'Upload license' : 'Add qualification'}</button>
        {onCancel && <button type="button" onClick={onCancel} disabled={busy}>Cancel</button>}
      </div>
      {msg && <p className="small error span2">{msg}</p>}
    </form>
  )
}

function describe(l: Lic): string {
  if (l.kind === 'cv') return 'CV'
  const head = l.kind === 'license' ? `${l.license_number} · ${l.issuing_authority}` : `${l.title} · ${l.issuing_authority}`
  return `${head}${l.country ? ` (${countryName(l.country)})` : ''}${l.expires_on ? ` · expires ${l.expires_on}` : ''}`
}

function AvailableNow({ value, onChange }: { value: boolean | null; onChange: () => Promise<void> }) {
  const set = async (available: boolean | null) => { await post('/radiologists/me/available-now', { available }); await onChange() }
  return (
    <section className="card">
      <h3>Right now</h3>
      <div className="row wrap seg">
        <button className={value === true ? 'primary' : ''} onClick={() => set(true)}>Available now</button>
        <button className={value === null ? 'primary' : ''} onClick={() => set(null)}>Follow my schedule</button>
        <button className={value === false ? 'primary' : ''} onClick={() => set(false)}>Not available</button>
      </div>
    </section>
  )
}

function Schedule() {
  const { data, error } = useLoad(() => get<Avail>('/radiologists/me/availability'))
  const [a, setA] = useState<Avail | null>(null)
  const [msg, setMsg] = useState('')
  useEffect(() => { if (data) setA({ ...data, timezone: data.timezone || browserTz() }) }, [data])
  if (!a) return <ErrorBox error={error} />
  const win = (i: number, patch: Partial<Avail['windows'][number]>) => setA({ ...a, windows: a.windows.map((w, j) => (j === i ? { ...w, ...patch } : w)) })
  async function save() {
    try { setA(await put<Avail>('/radiologists/me/availability', a)); setMsg('Schedule saved.') }
    catch (e) { setMsg(e instanceof ApiError ? e.message : 'Could not save.') }
  }
  return (
    <section className="card stack">
      <h3>Weekly schedule</h3>
      <p className="muted small">In your own time zone. An end time earlier than the start means the shift runs past midnight (e.g. 20:00–04:00).</p>
      <label>Time zone<input value={a.timezone} onChange={(e) => setA({ ...a, timezone: e.target.value })} /></label>
      <table className="sched">
        <thead><tr><th>Day</th><th>From</th><th>To</th><th /></tr></thead>
        <tbody>{a.windows.map((w, i) => (
          <tr key={i}>
            <td><select value={w.weekday} onChange={(e) => win(i, { weekday: +e.target.value })} aria-label={`Shift ${i + 1}: day`}>{DAYS.map((d, n) => <option key={d} value={n}>{d}</option>)}</select></td>
            <td><input type="time" value={w.start_local} onChange={(e) => win(i, { start_local: e.target.value })} aria-label={`Shift ${i + 1}: from`} /></td>
            <td><input type="time" value={w.end_local} onChange={(e) => win(i, { end_local: e.target.value })} aria-label={`Shift ${i + 1}: to`} /></td>
            <td><button className="link danger" onClick={() => setA({ ...a, windows: a.windows.filter((_, j) => j !== i) })} aria-label={`Remove shift ${i + 1}`}><IconClose size={16} /></button></td>
          </tr>
        ))}</tbody>
      </table>
      <div className="row wrap">
        <button onClick={() => setA({ ...a, windows: [...a.windows, { weekday: 0, start_local: '08:00', end_local: '17:00' }] })}>Add shift</button>
        <button onClick={() => setA({ ...a, windows: [0, 1, 2, 3, 4].map((d) => ({ weekday: d, start_local: a.windows[0]?.start_local ?? '08:00', end_local: a.windows[0]?.end_local ?? '17:00' })) })}>Same shift Monday–Friday</button>
      </div>
      <h4>Unavailable dates</h4>
      {a.unavailable.map((u, i) => (
        <div className="row" key={i}>
          <input type="date" value={u.date_from} onChange={(e) => setA({ ...a, unavailable: a.unavailable.map((x, j) => (j === i ? { ...x, date_from: e.target.value } : x)) })} aria-label="From" />
          <input type="date" value={u.date_to} onChange={(e) => setA({ ...a, unavailable: a.unavailable.map((x, j) => (j === i ? { ...x, date_to: e.target.value } : x)) })} aria-label="To" />
          <button className="link danger" onClick={() => setA({ ...a, unavailable: a.unavailable.filter((_, j) => j !== i) })} aria-label="Remove"><IconClose size={16} /></button>
        </div>
      ))}
      <button onClick={() => { const d = new Date().toISOString().slice(0, 10); setA({ ...a, unavailable: [...a.unavailable, { date_from: d, date_to: d }] }) }}>Add dates</button>
      <button className="primary" onClick={save}>Save schedule</button>
      {msg && <p className="small">{msg}</p>}
    </section>
  )
}

function LicenseState({ l }: { l: Lic }) {
  if (isExpired(l.expires_on)) return <span className="badge v-expired">expired</span>
  if (l.verified_at) return <span className="badge v-approved">verified</span>
  if (l.declined_at) return <><span className="badge v-rejected">not accepted</span> <span className="small muted">{l.declined_reason}</span></>
  if (!l.has_document) return <span className="error small">scan missing: add it again with its file</span>
  return <span className="badge v-pending">waiting for an administrator</span>
}

/** Our radiologists work in one of two countries: Ethiopia (day) or the United States (night). */
function CountrySelect({ value, onChange, required }: { value: string; onChange: (v: string) => void; required?: boolean }) {
  return (
    <select required={required} value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">{required ? 'Choose…' : 'Not stated'}</option>
      <option value="ET">Ethiopia</option>
      <option value="US">United States</option>
    </select>
  )
}

const countryName = (c: string) => (c === 'ET' ? 'Ethiopia' : c === 'US' ? 'United States' : c)
