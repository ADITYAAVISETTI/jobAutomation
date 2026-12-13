import { useState } from 'react'
import { api, SITE_LABELS, SITES, STATUS_META } from '../api.js'
import { Card, StatusPill, usePoll, useToast } from '../components/ui.jsx'

export default function Jobs() {
  const [status, setStatus] = useState('new')
  const [site, setSite] = useState('')
  const [q, setQ] = useState('')
  const [sel, setSel] = useState(new Set())
  const [toast, setToast] = useToast()
  const params = new URLSearchParams({ ...(status && { status }), ...(site && { site }), ...(q && { q }) })
  const [jobs, reload] = usePoll(() => api.get(`/api/jobs?${params}`), 6000, [status, site, q])

  const toggle = (id) => { const s = new Set(sel); s.has(id) ? s.delete(id) : s.add(id); setSel(s) }
  const all = jobs || []
  const allSel = all.length > 0 && all.every((j) => sel.has(j.id))
  const setMany = async (ids, st) => {
    if (!ids.length) return
    await api.post('/api/jobs/status', { ids, status: st })
    setSel(new Set()); reload(); setToast(`${ids.length} job(s) → ${STATUS_META[st].label}`)
  }

  return (
    <>
      {toast}
      <header className="page-head">
        <div>
          <h1>Review queue</h1>
          <p className="muted">In review mode the bot applies only to jobs you approve here.</p>
        </div>
      </header>

      <div className="filters">
        <select value={status} onChange={(e) => { setStatus(e.target.value); setSel(new Set()) }}>
          <option value="">All statuses</option>
          {Object.entries(STATUS_META).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
        </select>
        <select value={site} onChange={(e) => setSite(e.target.value)}>
          <option value="">All sites</option>
          {SITES.map((s) => <option key={s} value={s}>{SITE_LABELS[s]}</option>)}
        </select>
        <input placeholder="Search title or company…" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="row push">
          <span className="muted small">{sel.size} selected</span>
          <button className="btn" disabled={!sel.size} onClick={() => setMany([...sel], 'skipped')}>Skip</button>
          <button className="btn primary" disabled={!sel.size} onClick={() => setMany([...sel], 'approved')}>Approve</button>
        </div>
      </div>

      <Card>
        <div className="table-scroll">
          <table className="table">
            <thead>
              <tr>
                <th><input type="checkbox" checked={allSel} onChange={() => setSel(allSel ? new Set() : new Set(all.map((j) => j.id)))} /></th>
                <th>Job</th><th>Site</th><th>Location</th><th>Experience</th><th className="num">Match</th><th>Status</th><th>Found</th><th />
              </tr>
            </thead>
            <tbody>
              {all.map((j) => (
                <tr key={j.id} className={sel.has(j.id) ? 'selected' : ''}>
                  <td><input type="checkbox" checked={sel.has(j.id)} onChange={() => toggle(j.id)} /></td>
                  <td>
                    <a href={j.url} target="_blank" rel="noreferrer" className="job-title">{j.title || '(untitled)'}</a>
                    <div className="muted small">{j.company}</div>
                    {j.error && <div className="small err-note">{j.error}</div>}
                  </td>
                  <td>{SITE_LABELS[j.site]}</td>
                  <td className="small">{j.location}</td>
                  <td className="small nowrap">{j.experience || <span className="muted">not stated</span>}</td>
                  <td className="num">{j.score}</td>
                  <td><StatusPill status={j.status} /></td>
                  <td className="small muted">{j.found_at.slice(0, 10)}</td>
                  <td><div className="row nowrap">
                    {j.status !== 'approved' && j.status !== 'applied' &&
                      <button className="btn small" onClick={() => setMany([j.id], 'approved')}>Approve</button>}
                    {j.status !== 'skipped' && j.status !== 'applied' &&
                      <button className="btn ghost small" onClick={() => setMany([j.id], 'skipped')}>Skip</button>}
                  </div></td>
                </tr>
              ))}
              {all.length === 0 && (
                <tr><td colSpan={9} className="empty">No jobs here. Run “Find jobs” from the Dashboard.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  )
}
