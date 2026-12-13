import { useState } from 'react'
import { api, SITE_LABELS, SITES, STATUS_META } from '../api.js'
import { Card, StatusPill, usePoll, useToast } from '../components/ui.jsx'

// Jobs the bot tried but could not finish. You open them, apply yourself, then mark them applied.
const KINDS = {
  needs_attention: 'Question the bot could not answer',
  external: 'Applies on the company website',
  failed: 'Error while applying',
}

export default function Manual() {
  const [kind, setKind] = useState('')
  const [site, setSite] = useState('')
  const [q, setQ] = useState('')
  const [sel, setSel] = useState(new Set())
  const [toast, setToast] = useToast()
  const params = new URLSearchParams({ status: kind || 'manual', ...(site && { site }), ...(q && { q }) })
  const [jobs, reload] = usePoll(() => api.get(`/api/jobs?${params}`), 6000, [kind, site, q])

  const all = jobs || []
  const toggle = (id) => { const s = new Set(sel); s.has(id) ? s.delete(id) : s.add(id); setSel(s) }
  const allSel = all.length > 0 && all.every((j) => sel.has(j.id))
  const LABEL = { applied_by_you: 'marked applied', retry: 'sent back to the bot', skipped: 'skipped' }
  const setMany = async (ids, st) => {
    if (!ids.length) return
    try {
      await api.post('/api/jobs/status', { ids, status: st })
      setSel(new Set()); reload(); setToast(`${ids.length} job(s) ${LABEL[st]}`)
    } catch (e) { setToast(e.message) }
  }

  return (
    <>
      {toast}
      <header className="page-head">
        <div>
          <h1>Apply yourself</h1>
          <p className="muted">
            The bot tried these jobs but couldn't finish. Open each one, apply yourself, then press <b>Mark applied</b>.
            If you've added the missing answer in the Answer bank, press <b>Retry</b> to let the bot try again.
          </p>
        </div>
      </header>

      <div className="filters">
        <select value={kind} onChange={(e) => { setKind(e.target.value); setSel(new Set()) }}>
          <option value="">All reasons</option>
          {Object.entries(KINDS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <select value={site} onChange={(e) => setSite(e.target.value)}>
          <option value="">All sites</option>
          {SITES.map((s) => <option key={s} value={s}>{SITE_LABELS[s]}</option>)}
        </select>
        <input placeholder="Search title or company…" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="row push">
          <span className="muted small">{sel.size} selected</span>
          <button className="btn" disabled={!sel.size} onClick={() => setMany([...sel], 'skipped')}>Skip</button>
          <button className="btn" disabled={!sel.size} onClick={() => setMany([...sel], 'retry')}>Retry</button>
          <button className="btn primary" disabled={!sel.size} onClick={() => setMany([...sel], 'applied_by_you')}>Mark applied</button>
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
                    <div className="small err-note">⚠ {j.error || KINDS[j.status]}</div>
                  </td>
                  <td>{SITE_LABELS[j.site]}</td>
                  <td className="small">{j.location}</td>
                  <td className="small nowrap">{j.experience || <span className="muted">not stated</span>}</td>
                  <td className="num">{j.score}</td>
                  <td><StatusPill status={j.status} /></td>
                  <td className="small muted">{j.found_at.slice(0, 10)}</td>
                  <td><div className="row nowrap">
                    <a className="btn small primary" href={j.url} target="_blank" rel="noreferrer">Open &amp; apply</a>
                    <button className="btn small" onClick={() => setMany([j.id], 'applied_by_you')}>Mark applied</button>
                    <button className="btn ghost small" onClick={() => setMany([j.id], 'retry')}>Retry</button>
                    <button className="btn ghost small" onClick={() => setMany([j.id], 'skipped')}>Skip</button>
                  </div></td>
                </tr>
              ))}
              {all.length === 0 && (
                <tr><td colSpan={9} className="empty">Nothing to apply to by hand. Jobs the bot can't finish will show up here.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  )
}
