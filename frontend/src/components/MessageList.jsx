import { useEffect, useRef } from 'react'

// Agent -> accent color class. Humans get the neutral default.
const AGENT_COLORS = { researcher: 'teal', coder: 'purple', hr: 'amber' }

// Minimal renderer: split on ``` fences into alternating text / code blocks.
// Even indices are plain text (newlines preserved via CSS), odd indices are
// fenced code, with an optional language label on the first line stripped.
function renderContent(content) {
  const parts = String(content).split('```')
  return parts.map((part, i) => {
    if (i % 2 === 1) {
      let code = part
      const nl = part.indexOf('\n')
      if (nl !== -1) {
        const lang = part.slice(0, nl).trim()
        if (/^[a-zA-Z0-9_+-]*$/.test(lang)) code = part.slice(nl + 1)
      }
      return (
        <pre className="code-block" key={i}>
          <code>{code.replace(/\n$/, '')}</code>
        </pre>
      )
    }
    return (
      <span className="text-part" key={i}>
        {part}
      </span>
    )
  })
}

function shortTime(ts) {
  try {
    return new Date(ts).toLocaleTimeString([], {
      hour: '2-digit',
      minute: '2-digit',
    })
  } catch {
    return ''
  }
}

export default function MessageList({ messages, typing }) {
  const endRef = useRef(null)

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, typing])

  return (
    <div className="message-list">
      {messages.length === 0 && (
        <div className="empty-state">
          No messages yet. Say hi — or summon an agent with{' '}
          <code>@researcher</code>, <code>@coder</code>, or <code>@hr</code>.
        </div>
      )}

      {messages.map((m, i) => {
        const color = m.is_agent ? AGENT_COLORS[m.author] || 'gray' : null
        return (
          <div className={`message ${m.is_agent ? 'agent' : ''}`} key={i}>
            <div className="avatar-col">
              <span
                className={`avatar ${color ? `agent-avatar color-bg-${color}` : ''}`}
              >
                {(m.author || '?').slice(0, 1).toUpperCase()}
              </span>
            </div>
            <div className="message-body">
              <div className="message-head">
                <span className={`author ${color ? `color-${color}` : ''}`}>
                  {m.author}
                </span>
                {m.is_agent && <span className={`ai-tag color-${color}`}>AI</span>}
                <span className="timestamp">{shortTime(m.ts)}</span>
              </div>
              <div className="content">{renderContent(m.content)}</div>
            </div>
          </div>
        )
      })}

      {typing.map((name) => {
        const color = AGENT_COLORS[name] || 'gray'
        return (
          <div className="typing-indicator" key={`typing-${name}`}>
            <span className={`typing-dots color-${color}`}>
              <span />
              <span />
              <span />
            </span>
            <span className={`color-${color}`}>{name}</span> is typing…
          </div>
        )
      })}

      <div ref={endRef} />
    </div>
  )
}
