import { useState } from 'react'
import { api, SITE_LABELS, SITES } from '../api.js'
import { Card, usePoll } from '../components/ui.jsx'

export default function Logs() {
  const [site, setSite] = useState('')
  const [logs] = usePoll(() => api.get(`/api/logs?limit=400${site ? `&site=${site}` : ''}`), 3000, [site])
  return (
    <>
      <header className="page-head">
        <div><h1>Activity log</h1><p className="muted">Everything the bot did, newest first. Refreshes every 3 seconds.</p></div>
        <select value={site} onChange={(e) => setSite(e.target.value)}>
          <option value="">All sites</option>
          {SITES.map((s) => <option key={s} value={s}>{SITE_LABELS[s]}</option>)}
        </select>
      </header>
      <Card>
        <ul className="log-list tall">
          {(logs || []).map((l) => (
            <li key={l.id} className={`lvl-${l.level}`}>
              <span className="muted small mono">{l.ts.replace('T', ' ')}</span>
              <span className={`lvl-tag ${l.level}`}>{l.level}</span>
              {l.site && <span className="tag">{SITE_LABELS[l.site] || l.site}</span>}
              <span>{l.message}</span>
            </li>
          ))}
        </ul>
      </Card>
    </>
  )
}
