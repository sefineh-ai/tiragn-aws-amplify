/** Any address that leads nowhere: a plain page with the way back, never a silent redirect. */
import { Link } from 'react-router'
import { SiteNav } from '../components/Layout'
import { t } from '../lib/i18n'
import { useTitle } from '../lib/title'
import { SiteFooter } from './Legal'

export function NotFound({ inApp = false }: { inApp?: boolean }) {
  useTitle(t('Page not found'))
  const body = (
    <>
      <h1>{t('Page not found')}</h1>
      <p className={inApp ? '' : 'legal-lead'}>{t('There is no page at this address.')}</p>
      <div className="row wrap">
        <Link to="/" className="button primary">{t('Go to the home page')}</Link>
        <Link to="/tour" className="button">{t('Take the tour')}</Link>
      </div>
    </>
  )
  if (inApp) return <section className="card stack">{body}</section>
  return (
    <div className="landing legal">
      <SiteNav />
      <main id="main" className="legal-main">{body}</main>
      <SiteFooter />
    </div>
  )
}
