import { api, SITE_LABELS, siteColor } from '../api.js'
import DailyChart from '../components/DailyChart.jsx'
import { Card, Meter, Stat, usePoll, useToast } from '../components/ui.jsx'

export default function Dashboard({ status }) {
  const [stats] = usePoll(() => api.get('/api/stats'), 5000)
  const [sites] = usePoll(() => api.get('/api/sites'), 5000)
  const [logs] = usePoll(() => api.get('/api/logs?limit=8'), 4000)
  const [toast, setToast] = useToast()

  const all = sites || []
  const ready = all.filter((s) => s.ready)
  const run = async (kind) => {
    if (!ready.length) return setToast('Connect an account or add career-page companies first (Accounts page).')
    await api.post(`/api/bot/${kind}`, { sites: ready.map((s) => s.name) })
    setToast(kind === 'search' ? `Searching ${ready.length} site(s)…` : 'Apply run queued')
  }

  const bs = stats?.by_status || {}
  const appliedToday = all.reduce((a, s) => a + s.applied_today, 0)
  const capToday = ready.reduce((a, s) => a + s.daily_cap, 0)
  const alerts = all.filter((s) => s.paused)

  return (
    <>
      {toast}
      <header className="page-head">
        <div>
          <h1>Dashboard</h1>
          <p className="muted">Find jobs, review them, then let the bot apply within your safety limits.</p>
        </div>
        <div className="row">
          <button className="btn" disabled={status?.running} onClick={() => run('search')}>Find jobs</button>
          <button className="btn primary" disabled={status?.running} onClick={() => run('apply')}>
            {status?.mode === 'review' ? 'Apply to approved' : 'Auto-apply'}
          </button>
        </div>
      </header>

      {alerts.map((s) => (
        <div key={s.name} className="banner critical"><b>✕ {s.label} paused.</b> {s.pause_reason}</div>
      ))}

      <div className="stats">
        <Stat label="Applied today" value={appliedToday} sub={capToday ? `of ${capToday} daily limit on active sites` : 'no active sites yet'} />
        <Stat label="Applied total" value={bs.applied != null ? bs.applied + (bs.applied_by_you || 0) : '–'} sub={`${ready.length} of ${all.length} sites active`} />
        <Stat label="Waiting for review" value={bs.new ?? '–'} sub={`${bs.approved ?? 0} approved`} />
        <Stat label="Needs attention" value={bs.needs_attention ?? '–'} sub={`${stats?.open_questions ?? 0} unanswered questions`} />
      </div>

      <div className="grid-2">
        <Card title="Applications per day · last 14 days">
          <DailyChart data={stats?.daily} />
        </Card>
        <Card title="Today's limits · active sites" actions={<a href="#accounts" className="small">Manage →</a>}>
          <div className="site-list">
            {ready.map((s) => (
              <div key={s.name} className="site-row">
                <div className="row between">
                  <span className="row"><i className="swatch" style={{ background: siteColor(s.name) }} />{SITE_LABELS[s.name]}</span>
                  <span className="muted small">{s.applied_today} / {s.daily_cap}</span>
                </div>
                <Meter value={s.applied_today} max={s.daily_cap} />
              </div>
            ))}
            {ready.length === 0 && <p className="muted small">No active sites yet. Connect accounts or add companies on the Accounts page.</p>}
            {ready.length > 0 && all.length > ready.length && (
              <p className="muted small">{all.length - ready.length} more sites not set up.</p>
            )}
          </div>
        </Card>
      </div>

      <Card title="Recent activity" actions={<a href="#logs" className="small">View all →</a>}>
        <ul className="log-list">
          {(logs || []).map((l) => (
            <li key={l.id} className={`lvl-${l.level}`}>
              <span className="muted small mono">{l.ts.slice(11)}</span>
              {l.site && <span className="tag">{SITE_LABELS[l.site] || l.site}</span>}
              <span>{l.message}</span>
            </li>
          ))}
          {logs?.length === 0 && <li className="muted">No activity yet.</li>}
        </ul>
      </Card>
    </>
  )
}
