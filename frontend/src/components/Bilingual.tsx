/**
 * FR-WEB-11: a text and its machine translation side by side, Amharic on the left and English on
 * the right, whoever wrote it. The translated side is marked as Amazon Translate; the original is never changed.
 * Without a translation the text is shown as it is. On a phone the two stack, Amharic first.
 */
import type { Translation } from '../lib/types'

export function Bilingual({ text, tr, compact = false }: { text: string; tr?: Translation; compact?: boolean }) {
  if (!tr) return <span className="prewrap">{text}</span>
  const am = tr.lang === 'en' ? text : tr.text
  const en = tr.lang === 'en' ? tr.text : text
  return (
    <span className={`bilingual${compact ? ' compact' : ''}`}>
      <span className="bi-col" lang="am">
        <span className="bi-label">አማርኛ{tr.lang === 'am' && <span className="bi-machine"> · በAmazon Translate የተተረጎመ</span>}</span>
        <span className="prewrap">{am}</span>
      </span>
      <span className="bi-col" lang="en">
        <span className="bi-label">English{tr.lang === 'en' && <span className="bi-machine"> · translated by Amazon Translate</span>}</span>
        <span className="prewrap">{en}</span>
      </span>
    </span>
  )
}
