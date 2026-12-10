/** FR-SUB-01..06: case details, then files, then submit. */
import { useState, type FormEvent, type ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { useMe } from '../../auth/AuthProvider'
import { ApiError, post } from '../../lib/api'
import { MODALITIES, MODALITY_LABEL, SUBSPECIALTIES, type CaseDetail } from '../../lib/types'
import { IconArrow } from './CaseList'
import { t, t as tr } from '../../lib/i18n'

const PRIORITIES = [
  { v: 'routine', t: 'Routine', d: 'Report within 24 hours' },
  { v: 'urgent', t: 'Urgent', d: 'Report within 4 hours' },
  { v: 'emergency', t: 'Emergency', d: 'Report within 1 hour; our radiologists are alerted now' },
] as const

export function NewCase() {
  const me = useMe()
  const nav = useNavigate()
  const [f, setF] = useState({
    patient_name: me.role === 'patient' ? me.full_name : '', patient_sex: 'U', patient_dob: '', modality: 'CR',
    body_part: 'CHEST', subspecialty: '', clinical_history: '', clinical_question: '', priority: 'routine',
    referring_physician_email: '',
  })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    try {
      const c = await post<CaseDetail>('/cases', {
        ...f, patient_dob: f.patient_dob || null, subspecialty: f.subspecialty || null,
        referring_physician_email: f.referring_physician_email || null,
      })
      nav(`/cases/${c.id}`)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t('Could not create the case.'))
      setBusy(false)
    }
  }

  return (
    <div className="new-case">
      <header className="page-head">
        <div>
          <h1>{t('New case')}</h1>
          <p className="page-sub">{t('Tell us about the patient and the Scan; next you add the images.')}</p>
        </div>
      </header>

      <ol className="stepper" aria-label={t('Progress')}>
        <li className="on" aria-current="step"><span>1</span>{t('Details')}</li>
        <li><span>2</span>{t('Images')}</li>
        <li><span>3</span>{t('Report')}</li>
      </ol>


      <form onSubmit={submit} className="form-sections">
        <Section n={1} title={t('Patient')} hint={t('Who the Scan belongs to.')}>
          <label className="span2">{t('Patient name')}<input required maxLength={200} value={f.patient_name} onChange={set('patient_name')} /></label>
          <label>{t('Sex')}
            <select value={f.patient_sex} onChange={set('patient_sex')}>
              <option value="F">{t('Female')}</option><option value="M">{t('Male')}</option><option value="O">{t('Other')}</option><option value="U">{t('Prefer not to say')}</option>
            </select>
          </label>
          <label><span>{t('Date of birth')} <span className="opt">{t('Optional')}</span></span><input type="date" value={f.patient_dob} onChange={set('patient_dob')} /></label>
        </Section>

        <Section n={2} title={t('Scan')} hint={t('What was scanned.')}>
          <label>{t('Scan type')}
            <select value={f.modality} onChange={set('modality')}>{MODALITIES.map((m) => <option key={m} value={m}>{t(MODALITY_LABEL[m])}</option>)}</select>
          </label>
          <label>{t('Body part')}<input required maxLength={60} value={f.body_part} onChange={set('body_part')} placeholder={t('Chest, head, abdomen…')} /></label>
          <label className="span2"><span>{t('Subspecialty')} <span className="opt">{t('Optional')}</span></span>
            <select value={f.subspecialty} onChange={set('subspecialty')}>
              <option value="">{t('Not sure: any of our radiologists')}</option>
              {SUBSPECIALTIES.map((s) => <option key={s} value={s}>{t(s)}</option>)}
            </select>
          </label>
        </Section>

        <Section n={3} title={t('How urgent is it?')} hint={t("Emergency cases go to the top of our radiologists' queues.")}>
          <div className="prio span2" role="radiogroup" aria-label={t('How urgent is it?')}>
            {PRIORITIES.map(({ v, t: label, d }) => (
              <label key={v} className={`prio-option prio-${v}${f.priority === v ? ' selected' : ''}`}>
                <input type="radio" name="priority" value={v} checked={f.priority === v} onChange={set('priority')} />
                <span className="prio-dot" aria-hidden="true" />
                <strong>{tr(label)}</strong>
                <span className="prio-desc">{tr(d)}</span>
              </label>
            ))}
          </div>
        </Section>

        <Section n={4} title={t('Clinical details')} hint={t('What our radiologists need to know to answer your question.')}>
          <label className="span2">{t('Clinical history')}<textarea rows={4} maxLength={5000} value={f.clinical_history} onChange={set('clinical_history')} placeholder={t('Symptoms, how long, relevant history')} /></label>
          <label className="span2">{t('Question for our radiologists')}<input maxLength={1000} value={f.clinical_question} onChange={set('clinical_question')} placeholder={t('For example: pneumonia? fracture?')} /></label>
          {me.role === 'patient' && (
            <label className="span2"><span>{t('Referring physician’s email')} <span className="opt">{t('Optional')}</span></span>
              <input type="email" value={f.referring_physician_email} onChange={set('referring_physician_email')} placeholder={t('They also receive the report')} />
            </label>
          )}
        </Section>

        {error && <p className="error-box" role="alert">{error}</p>}
        <div className="form-actions">
          <button type="button" className="ghost" onClick={() => nav('/cases')}>{t('Cancel')}</button>
          <button className="primary" disabled={busy}>{busy ? t('Saving…') : <>{t('Continue to images')} <IconArrow /></>}</button>
        </div>
      </form>
    </div>
  )
}

function Section({ n, title, hint, children }: { n: number; title: string; hint: string; children: ReactNode }) {
  return (
    <section className="form-section" aria-labelledby={`sec-${n}`}>
      <div className="form-section-head">
        <h2 id={`sec-${n}`}>{title}</h2>
        <p>{hint}</p>
      </div>
      <div className="form-grid">{children}</div>
    </section>
  )
}
