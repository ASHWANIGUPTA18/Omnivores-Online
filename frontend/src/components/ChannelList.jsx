import KnowledgeBase from './KnowledgeBase'

export default function ChannelList({
  channels,
  active,
  onSelect,
  user,
  status,
  documents,
  onUpload,
  uploading,
  uploadStatus,
}) {
  return (
    <aside className="sidebar">
      <div className="sidebar-header">
        <div className="app-title">Omnivores</div>
        <div className="app-sub">team chat with AI teammates</div>
      </div>

      <nav className="channel-list">
        <div className="section-label">Channels</div>
        {channels.map((c) => (
          <button
            key={c}
            className={`channel-item ${c === active ? 'active' : ''}`}
            onClick={() => onSelect(c)}
          >
            <span className="hash">#</span>
            {c}
          </button>
        ))}

        <KnowledgeBase
          documents={documents}
          onUpload={onUpload}
          uploading={uploading}
          status={uploadStatus}
        />
      </nav>

      <div className="sidebar-footer">
        <div className="user-chip">
          <span className="avatar">{(user || '?').slice(0, 1).toUpperCase()}</span>
          <div className="user-meta">
            <span className="user-name">{user || '…'}</span>
            <span className={`status-line status-${status}`}>
              <span className="status-dot" />
              {status}
            </span>
          </div>
        </div>
      </div>
    </aside>
  )
}
