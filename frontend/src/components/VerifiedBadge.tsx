/** Blue verified badge shown next to a verified radiologist's name (FR-VER-05). */
const POINTS = Array.from({ length: 24 }, (_, n) => {
  const r = n % 2 === 0 ? 11.5 : 9.6
  const a = ((n * 15 - 90) * Math.PI) / 180
  return `${(12 + r * Math.cos(a)).toFixed(2)},${(12 + r * Math.sin(a)).toFixed(2)}`
}).join(' ')

export function VerifiedBadge({ size = 16 }: { size?: number }) {
  return (
    <svg className="vbadge" width={size} height={size} viewBox="0 0 24 24" role="img" aria-label="Verified radiologist">
      <title>Verified radiologist</title>
      <polygon points={POINTS} fill="#1d9bf0" stroke="#1d9bf0" strokeWidth="1.6" strokeLinejoin="round" />
      <path d="M7.4 12.3l3 3 6.2-6.4" fill="none" stroke="#fff" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}
