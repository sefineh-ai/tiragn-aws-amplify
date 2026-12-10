/**
 * Public report verification (/verify/:code), opened by the QR code on every signed PDF.
 * Shows whether the report is genuine and unchanged, and who signed it when. No patient details.
 */
import { useEffect } from 'react'
import { Link, useParams } from 'react-router'
import { Logo } from '../components/Logo'
import { ErrorBox, IconAlert, IconCheck, Loading, useLoad } from '../components/ui'
import { ApiError, apiUrl, get } from '../lib/api'
import { fmtTime } from '../lib/format'
import { SiteFooter } from './Legal'
import { LangSwitch, t } from '../lib/i18n'

interface Result {
  report_id: string; valid: boolean; case_number: string | null; examination: string | null
  signed_by: string | null; signed_at: string | null; sha256: string | null; addenda: number
  signature: { valid: boolean; algorithm: string; key: string; value: string } | null
}

const tz = Intl.DateTimeFormat().resolvedOptions().timeZone

export function Verify() {
  const { code = '' } = useParams()
  const { data, error, reload } = useLoad(() => get<Result>(`/verify/${encodeURIComponent(code)}`), [code])
  useEffect(() => { document.title = `${t('Verify a report')} · Tiragn` }, [])
  const notFound = error instanceof ApiError && error.status === 404

  return (
    <div className="landing verify-page">
      <header className="lp-nav scrolled">
        <div className="lp-nav-inner">
          <Link to="/" className="lp-logo" aria-label="Tiragn home"><Logo /></Link>
          <span className="row"><LangSwitch /><Link to="/" className="legal-back">{t('Home')}</Link></span>
        </div>
      </header>
      <main id="main" className="verify-main">
        <p className="lp-kicker">{t('Report verification')}</p>
        <h1>{code.toUpperCase()}</h1>
        {notFound ? (
          <div className="verify-card bad">
            <span className="verify-mark" aria-hidden="true"><IconAlert size={22} /></span>
            <div><strong>{t('No signed report has this ID')}</strong><p>{t('Check the ID printed on the report. If it still does not match, the document did not come from Tiragn.')}</p></div>
          </div>
        ) : error ? <ErrorBox error={error} retry={reload} />
          : !data ? <Loading what="Checking the report" />
          : (
            <>
              <div className={`verify-card ${data.valid ? 'ok' : 'bad'}`}>
                <span className="verify-mark" aria-hidden="true">{data.valid ? <IconCheck size={22} /> : <IconAlert size={22} />}</span>
                <div>
                  <strong>{data.valid ? t('Genuine report, unchanged since signing') : t('This report does not match its signature')}</strong>
                  <p>{data.valid
                    ? data.signature
                      ? t('This report was signed on Tiragn by one of our radiologists. Its content still matches the fingerprint taken at signing, and that fingerprint carries a valid Tiragn signature.')
                      : t('This report was signed on Tiragn by one of our radiologists, and its content still matches the fingerprint taken at signing.')
                    : t('The stored report no longer matches its fingerprint or its signature. Do not rely on it; contact Tiragn.')}</p>
                </div>
              </div>
              <dl className="verify-dl">
                <dt>{t('Report ID')}</dt><dd>{data.report_id}</dd>
                <dt>{t('Case')}</dt><dd>{data.case_number ?? '—'}</dd>
                <dt>{t('Examination')}</dt><dd>{data.examination ?? '—'}</dd>
                <dt>{t('Signed by')}</dt><dd>{data.signed_by ?? '—'}</dd>
                <dt>{t('Signed at')}</dt><dd>{fmtTime(data.signed_at, tz)}</dd>
                <dt>{t('Addenda')}</dt><dd>{data.addenda === 0 ? t('None') : data.addenda}</dd>
                <dt>SHA-256</dt><dd className="verify-hash">{data.sha256 ?? '—'}</dd>
                {data.signature && (
                  <>
                    <dt>{t('Signature')}</dt>
                    <dd>
                      {data.signature.valid ? t('Valid') : t('Not valid')}: {data.signature.algorithm}, {t('with a key held in')} {data.signature.key}.{' '}
                      <a href={apiUrl('/verify-key')} target="_blank" rel="noreferrer">{t('Public key')}</a>
                      <div className="verify-hash">{data.signature.value}</div>
                    </dd>
                  </>
                )}
              </dl>
              <p className="small muted">{t('For privacy, this page never shows patient details. Compare the report ID and the details above with the printed report.')}</p>
            </>
          )}
      </main>
      <SiteFooter />
    </div>
  )
}
