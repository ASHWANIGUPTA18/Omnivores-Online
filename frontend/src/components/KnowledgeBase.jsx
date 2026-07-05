import { useRef } from 'react'

// Sidebar panel: lists the documents the HR agent can retrieve from, plus an
// upload button. Uploading a .md/.txt/.pdf indexes it into the same store,
// so @hr can answer from it right away.
export default function KnowledgeBase({ documents, onUpload, uploading, status }) {
  const inputRef = useRef(null)

  function handlePick(e) {
    const file = e.target.files?.[0]
    if (file) onUpload(file)
    e.target.value = '' // allow re-uploading the same filename
  }

  return (
    <div className="kb">
      <div className="section-label kb-header">
        <span>Knowledge base</span>
        <button
          className="kb-upload-btn"
          onClick={() => inputRef.current?.click()}
          disabled={uploading}
          title="Upload a .md, .txt, or .pdf document"
        >
          {uploading ? 'Uploading…' : '+ Upload'}
        </button>
      </div>

      <input
        ref={inputRef}
        type="file"
        accept=".md,.txt,.pdf"
        style={{ display: 'none' }}
        onChange={handlePick}
      />

      <div className="kb-list">
        {documents.length === 0 && (
          <div className="kb-empty">No documents indexed yet.</div>
        )}
        {documents.map((d) => (
          <div className="kb-doc" key={d.source} title={`${d.chunks} chunk(s)`}>
            <span className="kb-doc-icon">📄</span>
            <span className="kb-doc-name">{d.source}</span>
            <span className="kb-doc-count">{d.chunks}</span>
          </div>
        ))}
      </div>

      {status && (
        <div className={`kb-status ${status.ok ? 'ok' : 'err'}`}>{status.text}</div>
      )}
    </div>
  )
}
