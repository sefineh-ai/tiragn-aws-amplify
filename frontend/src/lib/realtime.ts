/** WebSocket push (SRS 6.9): queue changes, status changes, messages. Reconnects with backoff. */
import { accessToken } from './backend'

type Handler = (event: string, data: any) => void
const handlers = new Set<Handler>()
let socket: WebSocket | null = null
let retry = 0

export function subscribe(h: Handler) {
  handlers.add(h)
  if (!socket) void connect()
  return () => { handlers.delete(h) }
}

async function connect() {
  const base = import.meta.env.TIRAGN_WS_URL
  if (!base) return // local dev without a WebSocket API: pages fall back to polling
  const token = await accessToken()
  if (!token) return
  socket = new WebSocket(`${base}?token=${encodeURIComponent(token)}`)
  socket.onopen = () => { retry = 0 }
  socket.onmessage = (m) => {
    try {
      const { event, data } = JSON.parse(m.data)
      handlers.forEach((h) => h(event, data))
    } catch { /* ignore malformed frames */ }
  }
  socket.onclose = () => {
    socket = null
    if (handlers.size) setTimeout(connect, Math.min(30_000, 1000 * 2 ** retry++))
  }
}
