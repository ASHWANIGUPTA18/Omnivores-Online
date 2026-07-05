// WebSocket connection helper. One ChatSocket wraps a single channel's socket
// and auto-reconnects with backoff if the connection drops. Components create
// one per active channel and call close() when switching away.

const BACKEND = 'ws://localhost:8000'
const HTTP = 'http://localhost:8000'

// Upload a document to the knowledge base. Resolves to { filename, chunks }.
export async function uploadDocument(file) {
  const form = new FormData()
  form.append('file', file)
  const res = await fetch(`${HTTP}/upload`, { method: 'POST', body: form })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(data.error || `Upload failed (${res.status})`)
  return data
}

// Fetch the list of indexed documents: [{ source, chunks }].
export async function fetchDocuments() {
  const res = await fetch(`${HTTP}/documents`)
  const data = await res.json().catch(() => ({ documents: [] }))
  return data.documents || []
}

export class ChatSocket {
  constructor(channel, user, handlers = {}) {
    this.channel = channel
    this.user = user
    this.handlers = handlers // { onMessage, onTyping, onStatus }
    this.ws = null
    this.closedByClient = false
    this.reconnectDelay = 1000
    this.connect()
  }

  connect() {
    const url =
      `${BACKEND}/ws/${encodeURIComponent(this.channel)}` +
      `?user=${encodeURIComponent(this.user)}`

    this.handlers.onStatus?.('connecting')
    const ws = new WebSocket(url)
    this.ws = ws

    ws.onopen = () => {
      this.reconnectDelay = 1000
      this.handlers.onStatus?.('connected')
    }

    ws.onmessage = (event) => {
      let data
      try {
        data = JSON.parse(event.data)
      } catch {
        return
      }
      if (data.type === 'typing') this.handlers.onTyping?.(data)
      else if (data.type === 'message') this.handlers.onMessage?.(data)
    }

    ws.onclose = () => {
      if (this.closedByClient) return
      this.handlers.onStatus?.('disconnected')
      setTimeout(() => this.connect(), this.reconnectDelay)
      this.reconnectDelay = Math.min(this.reconnectDelay * 2, 10000)
    }

    ws.onerror = () => {
      // Let onclose handle reconnect; just make sure the socket tears down.
      try {
        ws.close()
      } catch {
        /* ignore */
      }
    }
  }

  send(content) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ content }))
    }
  }

  close() {
    this.closedByClient = true
    if (this.ws) {
      try {
        this.ws.close()
      } catch {
        /* ignore */
      }
    }
  }
}
