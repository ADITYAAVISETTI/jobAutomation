import { useEffect, useState } from 'react'
import { api } from './api.js'
import Dashboard from './pages/Dashboard.jsx'
import Jobs from './pages/Jobs.jsx'
import Manual from './pages/Manual.jsx'
import Accounts from './pages/Accounts.jsx'
import Settings from './pages/Settings.jsx'
import Answers from './pages/Answers.jsx'
import Logs from './pages/Logs.jsx'

const PAGES = [
  ['dashboard', 'Dashboard', Dashboard],
  ['jobs', 'Review queue', Jobs],
  ['manual', 'Apply yourself', Manual],
  ['accounts', 'Accounts', Accounts],
  ['answers', 'Answer bank', Answers],
  ['settings', 'Settings', Settings],
  ['logs', 'Activity log', Logs],
]

export default function App() {
  const [page, setPage] = useState(() => location.hash.slice(1) || 'dashboard')
  const [status, setStatus] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    const onHash = () => setPage(location.hash.slice(1) || 'dashboard')
    addEventListener('hashchange', onHash)
    return () => removeEventListener('hashchange', onHash)
  }, [])

  useEffect(() => {
    let alive = true
    const tick = () => api.get('/api/bot/status')
      .then((s) => { if (alive) { setStatus(s); setError('') } })
      .catch(() => alive && setError('Backend not reachable. Start it with run.bat (or uvicorn on port 8000).'))
    tick()
    const id = setInterval(tick, 3000)
    return () => { alive = false; clearInterval(id) }
  }, [])

  const Current = (PAGES.find((p) => p[0] === page) || PAGES[0])[2]

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">Job Auto-Apply</div>
        <nav>
          {PAGES.map(([id, label]) => (
            <a key={id} href={`#${id}`} className={page === id ? 'active' : ''}>
              {label}{id === 'manual' && status?.manual_count > 0 && <span className="nav-count">{status.manual_count}</span>}
            </a>
          ))}
        </nav>
        <BotBadge status={status} />
      </aside>
      <main className="content">
        {error && <div className="banner critical">{error}</div>}
        {status?.dry_run && (
          <div className="banner info">
            <b>Dry-run mode is on.</b> The bot fills forms but never submits. Turn it off in Settings once you've watched a few runs.
          </div>
        )}
        <Current status={status} />
      </main>
    </div>
  )
}

function BotBadge({ status }) {
  if (!status) return null
  const stop = () => api.post('/api/bot/stop')
  return (
    <div className="bot-badge">
      <div className="row">
        <span className={`dot ${status.running ? 'on' : ''}`} />
        <span>{status.running ? `Running: ${status.current}` : 'Idle'}</span>
      </div>
      {status.queued > 0 && <div className="muted small">{status.queued} task(s) queued</div>}
      <div className="muted small">Mode: {status.mode}{status.dry_run ? ' · dry run' : ''}</div>
      {!status.active_hours_ok && <div className="muted small">⏸ {status.active_hours_reason}</div>}
      <button className="btn danger full" onClick={stop}>■ Stop everything</button>
    </div>
  )
}
