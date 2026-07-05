import { useRef, useState } from 'react'

export default function MessageInput({ onSend, agents, channel }) {
  const [text, setText] = useState('')
  const [suggest, setSuggest] = useState(null) // { matches, start, end } | null
  const taRef = useRef(null)

  function autoResize(ta) {
    if (!ta) return
    ta.style.height = 'auto'
    ta.style.height = `${Math.min(ta.scrollHeight, 160)}px`
  }

  // Show the mention dropdown when the token left of the cursor is "@partial".
  function updateSuggest(value, cursor) {
    const upto = value.slice(0, cursor)
    const match = upto.match(/@(\w*)$/)
    if (!match) {
      setSuggest(null)
      return
    }
    const partial = match[1].toLowerCase()
    const matches = agents.filter((a) => a.startsWith(partial))
    setSuggest(
      matches.length
        ? { matches, start: cursor - match[0].length, end: cursor }
        : null,
    )
  }

  function handleChange(e) {
    const value = e.target.value
    setText(value)
    updateSuggest(value, e.target.selectionStart)
    autoResize(e.target)
  }

  function applySuggestion(name) {
    const before = text.slice(0, suggest.start)
    const after = text.slice(suggest.end)
    setText(`${before}@${name} ${after}`)
    setSuggest(null)
    requestAnimationFrame(() => {
      taRef.current?.focus()
      autoResize(taRef.current)
    })
  }

  function handleKeyDown(e) {
    if (suggest && suggest.matches.length) {
      if (e.key === 'Enter' || e.key === 'Tab') {
        e.preventDefault()
        applySuggestion(suggest.matches[0])
        return
      }
      if (e.key === 'Escape') {
        setSuggest(null)
        return
      }
    }
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      send()
    }
  }

  function send() {
    const value = text.trim()
    if (!value) return
    onSend(value)
    setText('')
    setSuggest(null)
    if (taRef.current) taRef.current.style.height = 'auto'
  }

  return (
    <div className="input-area">
      {suggest && suggest.matches.length > 0 && (
        <div className="mention-dropdown">
          {suggest.matches.map((name) => (
            <button
              key={name}
              className="mention-option"
              onMouseDown={(e) => {
                e.preventDefault()
                applySuggestion(name)
              }}
            >
              <span className="mention-at">@</span>
              {name}
            </button>
          ))}
        </div>
      )}
      <div className="input-row">
        <textarea
          ref={taRef}
          className="message-textarea"
          placeholder={`Message #${channel}  —  try @researcher, @coder, or @hr`}
          value={text}
          onChange={handleChange}
          onKeyDown={handleKeyDown}
          rows={1}
        />
        <button className="send-button" onClick={send} disabled={!text.trim()}>
          Send
        </button>
      </div>
    </div>
  )
}
