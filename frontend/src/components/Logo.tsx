/** Tiragn logo (FR-WEB-08): the 24-hour dial plus the wordmark. Files come from scripts/logo.py. */
export function Logo({ dark = false, size = 'md' }: { dark?: boolean; size?: 'md' | 'lg' }) {
  return (
    <span className={`logo logo-${size}${dark ? ' logo-dark' : ''}`}>
      <img src={dark ? '/logo-mark-dark.svg' : '/logo-mark.svg'} alt="" width={64} height={64} className="logo-mark" />
      <span className="logo-words">
        <span className="logo-latin">Tiragn</span>
        <span className="logo-amharic" lang="am">ጥራኝ</span>
      </span>
    </span>
  )
}
