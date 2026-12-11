import { useEffect } from 'react'

/** The site title in index.html, used on the landing page. */
const SITE_TITLE = 'Tiragn | Radiology reports for Ethiopia, day and night'

/** Sets the browser tab title to "Tiragn | <page>"; null restores the site title, and undefined
 * leaves the title to a page further down (such as the not-found page inside the app). */
export function useTitle(page: string | null | undefined) {
  useEffect(() => {
    if (page === undefined) return
    document.title = page === null ? SITE_TITLE : `Tiragn | ${page}`
  }, [page])
}
