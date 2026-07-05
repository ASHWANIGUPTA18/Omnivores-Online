import { useCallback, useEffect, useRef, useState } from 'react'
import { ChatSocket, fetchDocuments, uploadDocument } from './api'
import ChannelList from './components/ChannelList'
import MessageList from './components/MessageList'
import MessageInput from './components/MessageInput'

const CHANNELS = ['general', 'dev', 'people']
const AGENTS = ['researcher', 'coder', 'hr']

export default function App() {
  const [user, setUser] = useState('')
  const [channel, setChannel] = useState('general')
  const [messages, setMessages] = useState([])
  const [typing, setTyping] = useState({}) // { agentName: true }
  const [status, setStatus] = useState('connecting')

  const [documents, setDocuments] = useState([])
  const [uploading, setUploading] = useState(false)
  const [uploadStatus, setUploadStatus] = useState(null) // { ok, text } | null

  const socketRef = useRef(null)
  const typingTimers = useRef({})
  const didPromptRef = useRef(false)

  // Ask for a display name once on first load. The ref guard stops React's
  // StrictMode from firing the prompt twice in dev. If skipped, fall back to a
  // distinct random name so two tabs don't both become the same "guest".
  useEffect(() => {
    if (didPromptRef.current) return
    didPromptRef.current = true
    const entered = (window.prompt('Choose a display name') || '').trim()
    const name = entered || `guest-${Math.floor(1000 + Math.random() * 9000)}`
    setUser(name)
  }, [])

  // (Re)connect whenever the user or channel changes. Switching channels tears
  // down the old socket and opens a fresh one, isolating each channel's state.
  useEffect(() => {
    if (!user) return

    setMessages([])
    setTyping({})

    const clearTyping = (author) => {
      setTyping((prev) => {
        if (!(author in prev)) return prev
        const next = { ...prev }
        delete next[author]
        return next
      })
    }

    const socket = new ChatSocket(channel, user, {
      onMessage: (m) => {
        setMessages((prev) => [...prev, m])
        if (m.is_agent) clearTyping(m.author)
      },
      onTyping: (t) => {
        setTyping((prev) => ({ ...prev, [t.author]: true }))
        // Failsafe: clear the indicator if no reply arrives within 45s.
        clearTimeout(typingTimers.current[t.author])
        typingTimers.current[t.author] = setTimeout(
          () => clearTyping(t.author),
          45000,
        )
      },
      onStatus: setStatus,
    })
    socketRef.current = socket

    return () => socket.close()
  }, [user, channel])

  const handleSend = useCallback((text) => {
    socketRef.current?.send(text)
  }, [])

  // Load the indexed-document list once on startup.
  const refreshDocuments = useCallback(async () => {
    try {
      setDocuments(await fetchDocuments())
    } catch {
      /* backend not up yet; the list stays empty */
    }
  }, [])

  useEffect(() => {
    refreshDocuments()
  }, [refreshDocuments])

  const handleUpload = useCallback(
    async (file) => {
      setUploading(true)
      setUploadStatus(null)
      try {
        const r = await uploadDocument(file)
        setUploadStatus({
          ok: true,
          text: `Indexed ${r.filename} (${r.chunks} chunk${r.chunks === 1 ? '' : 's'})`,
        })
        await refreshDocuments()
      } catch (e) {
        setUploadStatus({ ok: false, text: e.message })
      } finally {
        setUploading(false)
      }
    },
    [refreshDocuments],
  )

  return (
    <div className="app">
      <ChannelList
        channels={CHANNELS}
        active={channel}
        onSelect={setChannel}
        user={user}
        status={status}
        documents={documents}
        onUpload={handleUpload}
        uploading={uploading}
        uploadStatus={uploadStatus}
      />
      <main className="main">
        <header className="channel-header">
          <span className="channel-title">
            <span className="hash">#</span>
            {channel}
          </span>
          <span className={`status status-${status}`}>
            <span className="status-dot" />
            {status}
          </span>
        </header>
        <MessageList messages={messages} typing={Object.keys(typing)} />
        <MessageInput onSend={handleSend} agents={AGENTS} channel={channel} />
      </main>
    </div>
  )
}
