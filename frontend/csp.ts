/**
 * Content-Security-Policy for the built site (FR-SEC). Our radiologists' own AI keys live in
 * this browser (pages/Assistant.tsx), so the page may run only our own scripts and may connect
 * only to the servers named here: our sign-in backend, API, WebSocket, DICOMweb proxy, our
 * upload bucket, and the AI providers. An injected script could not send data anywhere else.
 * Every host comes from this environment's build variables; no wildcards.
 */
export const AI_ORIGINS = [
  'https://generativelanguage.googleapis.com',
  'https://api.anthropic.com',
  'https://api.openai.com',
  // Bedrock: one host per Region offered in lib/ai/models.ts (BEDROCK_REGIONS).
  ...['us-east-1', 'us-east-2', 'us-west-2', 'eu-central-1', 'eu-west-1', 'eu-north-1'].map(
    (r) => `https://bedrock-runtime.${r}.amazonaws.com`,
  ),
]

const origin = (url: string | undefined) => {
  if (!url) return null
  try { return new URL(url).origin } catch { return null }
}

export function buildCsp(env: Record<string, string | undefined>): string {
  const own = [env.AMPLIFY_BACKEND_URL, env.TIRAGN_API_URL, env.TIRAGN_WS_URL, env.TIRAGN_DICOMWEB_URL, env.TIRAGN_UPLOAD_ORIGIN]
    .map(origin).filter((o): o is string => !!o)
  const dicomweb = origin(env.TIRAGN_DICOMWEB_URL)
  return [
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'", // React style attributes
    `img-src 'self' data: blob:${dicomweb ? ` ${dicomweb}` : ''}`,
    "font-src 'self' data:",
    `connect-src 'self' ${[...new Set([...own, ...AI_ORIGINS])].join(' ')}`,
    "worker-src 'self' blob:",
    "frame-src 'self'",
    "media-src 'self' blob:",
    "manifest-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
  ].join('; ')
}
