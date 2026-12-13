import { useEffect, useState } from 'react'
import { api, SITE_LABELS, SITE_META, SITES } from '../api.js'
import { AtsCompanies } from './Accounts.jsx'
import { Card, useToast } from '../components/ui.jsx'

const PROFILE_FIELDS = [
  ['first_name', 'First name'], ['last_name', 'Last name'], ['full_name', 'Full name (blank = first + last)'], ['email', 'Email'],
  ['phone_country_code', 'Phone country code (e.g. +91)'], ['phone', 'Mobile number (e.g. 98765 43210)'],
  ['city', 'Current city'], ['country', 'Country'], ['current_company', 'Current / last company'], ['current_title', 'Current / last job title'],
  ['years_experience', 'Total years of experience'], ['notice_period_days', 'Notice period (days)'],
  ['current_ctc', 'Current CTC (e.g. 6 LPA)'], ['expected_ctc', 'Expected CTC (e.g. 10 LPA)'],
  ['highest_education', "Highest degree (e.g. Bachelor's Degree)"], ['school', 'College / university (full name)'],
  ['availability', 'Availability (e.g. Immediately)'], ['heard_about', 'How did you hear about us (default answer)'], ['linkedin_url', 'LinkedIn URL'],
  ['github_url', 'GitHub URL'], ['portfolio_url', 'Portfolio URL'],
]
const YESNO = [['willing_to_relocate', 'Willing to relocate'], ['work_authorization', 'Authorized to work'], ['requires_sponsorship', 'Needs visa sponsorship']]

const list = (v) => (v || []).join(', ')
const unlist = (s) => s.split(',').map((x) => x.trim()).filter(Boolean)

export default function Settings() {
  const [s, setS] = useState(null)
  const [toast, setToast] = useToast()
  useEffect(() => { api.get('/api/settings').then(setS) }, [])
  if (!s) return <p className="muted">Loading…</p>

  const P = (k, v) => setS({ ...s, profile: { ...s.profile, [k]: v } })
  const R = (k, v) => setS({ ...s, preferences: { ...s.preferences, [k]: v } })
  const F = (k, v) => setS({ ...s, safety: { ...s.safety, [k]: v } })
  const save = async () => {
    const out = await api.put('/api/settings', { profile: s.profile, preferences: s.preferences, safety: s.safety })
    setS(out); setToast('Saved. Values above the safety maximums were capped.')
  }
  const upload = async (file) => {
    const fd = new FormData(); fd.append('file', file)
    try { const r = await api.post('/api/resume', fd); P('resume_path', r.resume_path); setToast('Resume uploaded') }
    catch (e) { setToast(e.message) }
  }
  const pair = (k, label, step = 1) => (
    <label className="field">
      <span>{label}</span>
      <div className="row">
        <input type="number" step={step} value={s.safety[k][0]} onChange={(e) => F(k, [Number(e.target.value), s.safety[k][1]])} />
        <span className="muted">to</span>
        <input type="number" step={step} value={s.safety[k][1]} onChange={(e) => F(k, [s.safety[k][0], Number(e.target.value)])} />
      </div>
    </label>
  )

  return (
    <>
      {toast}
      <header className="page-head">
        <div><h1>Settings</h1><p className="muted">Your answers fill application forms. Your preferences decide which jobs are found.</p></div>
        <button className="btn primary" onClick={save}>Save settings</button>
      </header>

      <Card title="Profile">
        <div className="form-grid">
          {PROFILE_FIELDS.map(([k, label]) => (
            <label key={k} className="field"><span>{label}</span><input value={s.profile[k] || ''} onChange={(e) => P(k, e.target.value)} /></label>
          ))}
          {YESNO.map(([k, label]) => (
            <label key={k} className="field"><span>{label}</span>
              <select value={s.profile[k]} onChange={(e) => P(k, e.target.value)}><option>Yes</option><option>No</option></select>
            </label>
          ))}
          <label className="field span-2"><span>Resume (PDF/DOCX)</span>
            <input type="file" accept=".pdf,.doc,.docx" onChange={(e) => e.target.files[0] && upload(e.target.files[0])} />
            <span className="muted small">{s.profile.resume_path ? `Current: ${s.profile.resume_path}` : 'No resume uploaded yet'}</span>
          </label>
          <label className="field span-2"><span>Cover note / message to recruiter</span>
            <textarea rows={3} value={s.profile.cover_note} onChange={(e) => P('cover_note', e.target.value)} />
          </label>
        </div>
      </Card>

      <Card title="Job preferences">
        <div className="form-grid">
          <label className="field"><span>Job titles / keywords (comma separated)</span><input value={list(s.preferences.keywords)} onChange={(e) => R('keywords', unlist(e.target.value))} /></label>
          <label className="field"><span>Locations (comma separated, “Remote” allowed)</span><input value={list(s.preferences.locations)} onChange={(e) => R('locations', unlist(e.target.value))} /></label>
          <label className="field"><span>Boost if these appear</span><input value={list(s.preferences.include_terms)} onChange={(e) => R('include_terms', unlist(e.target.value))} /></label>
          <label className="field"><span>Skip titles containing</span><input value={list(s.preferences.exclude_terms)} onChange={(e) => R('exclude_terms', unlist(e.target.value))} /></label>
          <label className="field"><span>Blocked companies</span><input value={list(s.preferences.blocked_companies)} onChange={(e) => R('blocked_companies', unlist(e.target.value))} /></label>
          <label className="field"><span>Minimum match score (0–100)</span><input type="number" value={s.preferences.min_score} onChange={(e) => R('min_score', Number(e.target.value))} /></label>
          <label className="field"><span>Max results per search</span><input type="number" value={s.preferences.max_results_per_search} onChange={(e) => R('max_results_per_search', Number(e.target.value))} /></label>
          <label className="field"><span>Max experience a job may ask for (years)</span><input type="number" min={0} max={30} step={0.5} value={s.preferences.max_experience_years ?? 3} onChange={(e) => R('max_experience_years', Number(e.target.value))} /></label>
          <label className="field"><span>Searches per site per run (title × city, max 10)</span><input type="number" min={1} max={10} value={s.preferences.max_searches_per_run ?? 6} onChange={(e) => R('max_searches_per_run', Number(e.target.value))} /></label>
          <label className="field check"><input type="checkbox" checked={!!s.preferences.skip_unknown_experience} onChange={(e) => R('skip_unknown_experience', e.target.checked)} /><span>Also skip jobs that don't state experience</span></label>
          <label className="field check"><input type="checkbox" checked={s.preferences.remote_only} onChange={(e) => R('remote_only', e.target.checked)} /><span>Remote jobs only</span></label>
        </div>
      </Card>

      <Card title="Company career pages (no login)">
        <p className="muted small" style={{ marginBottom: 12 }}>
          Add the companies you want to watch. The company id is the part after the domain in their jobs URL, e.g.
          <code> job-boards.greenhouse.io/<b>stripe</b></code>, <code>jobs.lever.co/<b>palantir</b></code>,
          <code> jobs.ashbyhq.com/<b>openai</b></code>, <code>apply.workable.com/<b>huggingface</b></code>.
          Click <b>Check</b> to confirm an id works. Only jobs matching your titles and locations are picked up.
        </p>
        <AtsCompanies value={s.preferences.ats_companies || {}} onChange={(v) => R('ats_companies', v)}
          sites={SITES.map((n) => SITE_META[n]).filter((m) => m.kind === 'ats')} />
      </Card>

      <Card title="Safety & pacing">
        <div className="form-grid">
          <label className="field"><span>Mode</span>
            <select value={s.safety.mode} onChange={(e) => F('mode', e.target.value)}>
              <option value="review">Review: I approve every job (recommended)</option>
              <option value="auto">Auto: apply to every job above the min score</option>
            </select>
          </label>
          <label className="field check"><input type="checkbox" checked={s.safety.dry_run} onChange={(e) => F('dry_run', e.target.checked)} />
            <span><b>Dry run</b>: fill forms but don't submit</span></label>
          <h3 className="span-all">Daily caps per site</h3>
          {SITES.filter((k) => !SITE_META[k]?.blocked).map((k) => (
            <label key={k} className="field"><span>{SITE_LABELS[k]}: daily cap (max {s.floors.daily_caps[k]})</span>
              <input type="number" min={0} max={s.floors.daily_caps[k]} value={s.safety.daily_caps[k]}
                onChange={(e) => F('daily_caps', { ...s.safety.daily_caps, [k]: Number(e.target.value) })} /></label>
          ))}
          <label className="field"><span>Hourly cap, all sites (max {s.floors.hourly_cap_max})</span><input type="number" value={s.safety.hourly_cap} onChange={(e) => F('hourly_cap', Number(e.target.value))} /></label>
          <label className="field"><span>Max applications per run</span><input type="number" value={s.safety.max_per_run} onChange={(e) => F('max_per_run', Number(e.target.value))} /></label>
          {pair('delay_between_apps_sec', `Seconds between applications (min ${s.floors.min_delay_between_apps})`)}
          {pair('delay_between_actions_sec', 'Seconds between clicks', 0.1)}
          {pair('typing_delay_ms', 'Typing delay per key (ms)')}
          {pair('long_break_sec', 'Long break length (sec)')}
          <label className="field"><span>Long break after every N applications</span><input type="number" value={s.safety.long_break_every} onChange={(e) => F('long_break_every', Number(e.target.value))} /></label>
          {pair('active_hours', 'Active hours (24h clock)')}
          <label className="field"><span>Checkpoint cooldown (hours)</span><input type="number" value={s.safety.checkpoint_cooldown_hours} onChange={(e) => F('checkpoint_cooldown_hours', Number(e.target.value))} /></label>
          <label className="field"><span>Pause site after N consecutive errors</span><input type="number" value={s.safety.max_consecutive_errors} onChange={(e) => F('max_consecutive_errors', Number(e.target.value))} /></label>
          <label className="field check"><input type="checkbox" checked={s.safety.skip_weekends} onChange={(e) => F('skip_weekends', e.target.checked)} /><span>Don't run on weekends</span></label>
          <label className="field check"><input type="checkbox" checked={s.safety.headless} onChange={(e) => F('headless', e.target.checked)} /><span>Hide browser window (not recommended)</span></label>
        </div>
      </Card>
      <div className="row end"><button className="btn primary" onClick={save}>Save settings</button></div>
    </>
  )
}
