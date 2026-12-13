import { useEffect, useState } from 'react'
import { api, siteColor } from '../api.js'
import { Card, usePoll, useToast } from '../components/ui.jsx'

export default function Accounts({ status }) {
  const [sites, reload] = usePoll(() => api.get('/api/sites'), 3000)
  const [toast, setToast] = useToast()
  const act = async (site, action, msg) => { await api.post(`/api/sites/${site}/${action}`); setToast(msg); reload() }

  const boards = (sites || []).filter((s) => s.kind === 'board')
  const ats = (sites || []).filter((s) => s.kind === 'ats')
  const india = boards.filter((s) => s.region === 'India')
  const global = boards.filter((s) => s.region !== 'India')

  return (
    <>
      {toast}
      <header className="page-head">
        <div>
          <h1>Accounts</h1>
          <p className="muted">
            Job boards need your login. Click <b>Connect</b>, log in yourself in the window that opens (OTP and CAPTCHA included),
            then click <b>Verify login</b>. No passwords are stored. Company career pages need no login, just the companies you want to watch.
          </p>
        </div>
        <button className="btn" onClick={() => api.post('/api/bot/close-browser')}>Close browser</button>
      </header>

      <h2 className="section-title">Job boards · India</h2>
      <div className="account-grid">{india.map((s) => <BoardCard key={s.name} s={s} status={status} act={act} />)}</div>

      <h2 className="section-title">Job boards · Global</h2>
      <div className="account-grid">{global.map((s) => <BoardCard key={s.name} s={s} status={status} act={act} />)}</div>

      <h2 className="section-title">Company career pages · no login needed</h2>
      <p className="muted small">
        Thousands of companies host their job pages on these systems. Add the company ids you want in{' '}
        <a href="#settings">Settings → Company career pages</a>. There's no account here, so nothing to ban.
      </p>
      <div className="account-grid">
        {ats.map((s) => (
          <Card key={s.name} title={<span className="row"><i className="swatch" style={{ background: siteColor(s.name) }} />{s.label}</span>}>
            <div className="acct-status">
              {s.companies ? <span className="pill good">✓ {s.companies} compan{s.companies === 1 ? 'y' : 'ies'}</span>
                : <span className="pill neutral">○ No companies added</span>}
              <span className="pill muted">No login</span>
            </div>
            <p className="small muted">Today: {s.applied_today} / {s.daily_cap} applications</p>
            <a className="btn" href="#settings">Add companies</a>
          </Card>
        ))}
      </div>

      <Card title="How your accounts stay safe">
        <ul className="bullets">
          <li><b>Real browser, real login.</b> You sign in yourself. The bot reuses that session and never sees your password.</li>
          <li><b>Strict limits.</b> Per-site daily caps and an hourly cap, with hard maximums the settings can't exceed.</li>
          <li><b>Human pace.</b> Random delays between clicks, typing, and applications, plus long breaks.</li>
          <li><b>Stops at CAPTCHAs.</b> On a job board, any security check pauses that site for 24h. The bot never tries to get past a CAPTCHA. On a career page, that one job is handed back to you.</li>
          <li><b>Circuit breaker.</b> After repeated errors the site pauses itself, so a layout change can't turn into spammy clicks.</li>
          <li><b>One thing at a time.</b> One browser, one site, one action. No parallel sessions.</li>
          <li><b>No guessing.</b> Unknown required questions stop the application and go to the Answer bank.</li>
        </ul>
      </Card>
    </>
  )
}

function BoardCard({ s, status, act }) {
  return (
    <Card title={<span className="row"><i className="swatch" style={{ background: siteColor(s.name) }} />{s.label}{s.beta && <span className="pill muted">beta</span>}</span>}>
      <div className="acct-status">
        {s.blocked ? <span className="pill critical">⊘ Blocked</span>
          : s.paused ? <span className="pill critical">✕ Paused</span>
            : s.logged_in ? <span className="pill good">✓ Connected</span>
              : <span className="pill neutral">○ Not connected</span>}
        {!s.blocked && s.last_check && <span className="muted small">checked {s.last_check.replace('T', ' ')}</span>}
      </div>
      {s.blocked
        ? <p className="small err-note">{s.blocked} Skipped in job search and applying.</p>
        : s.note && <p className="small muted">{s.note}</p>}
      {s.paused && <p className="small err-note">{s.pause_reason}</p>}
      {!s.blocked && <p className="small muted">Today: {s.applied_today} / {s.daily_cap} applications</p>}
      <div className="row wrap">
        <button className="btn primary" disabled={status?.running || !!s.blocked} onClick={() => act(s.name, 'connect', `Opening ${s.label} login…`)}>Connect</button>
        <button className="btn" disabled={status?.running || !!s.blocked} onClick={() => act(s.name, 'verify', 'Checking login…')}>Verify login</button>
        {s.logged_in && <button className="btn ghost" onClick={() => act(s.name, 'disconnect', 'Disconnected')}>Disconnect</button>}
        {s.paused && <button className="btn ghost" onClick={() => {
          if (confirm(`Resume ${s.label}? Only do this if you've cleared the checkpoint manually and waited.`)) act(s.name, 'resume', 'Resumed')
        }}>Resume</button>}
      </div>
    </Card>
  )
}

export function AtsCompanies({ value, onChange, sites }) {
  const [drafts, setDrafts] = useState({})
  const [checks, setChecks] = useState({})
  useEffect(() => { setDrafts(Object.fromEntries(sites.map((s) => [s.name, (value?.[s.name] || []).join(', ')]))) }, [sites.length]) // eslint-disable-line
  const update = (name, text) => {
    setDrafts({ ...drafts, [name]: text })
    onChange({ ...value, [name]: text.split(',').map((x) => x.trim()).filter(Boolean) })
  }
  const check = async (name) => {
    const ids = (drafts[name] || '').split(',').map((x) => x.trim()).filter(Boolean)
    setChecks({ ...checks, [name]: 'Checking…' })
    const res = await Promise.all(ids.map((c) => api.get(`/api/ats/check?site=${name}&company=${encodeURIComponent(c)}`)
      .then((r) => `${r.ok ? '✓' : '✕'} ${c}: ${r.ok ? `${r.open_jobs} open jobs` : r.error}`)))
    setChecks({ ...checks, [name]: res.join(' · ') || 'Nothing to check' })
  }
  return (
    <div className="form-grid">
      {sites.map((s) => (
        <label key={s.name} className="field span-2">
          <span>{s.label}: company ids, comma separated ({s.api_hint})</span>
          <div className="row">
            <input className="grow" value={drafts[s.name] ?? ''} placeholder="e.g. companyname"
              onChange={(e) => update(s.name, e.target.value)} />
            <button type="button" className="btn" onClick={() => check(s.name)}>Check</button>
          </div>
          {checks[s.name] && <span className="small muted">{checks[s.name]}</span>}
        </label>
      ))}
    </div>
  )
}
