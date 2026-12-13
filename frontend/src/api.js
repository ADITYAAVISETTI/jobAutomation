async function req(method, url, body) {
  const opts = { method, headers: {} }
  if (body instanceof FormData) opts.body = body
  else if (body !== undefined) {
    opts.headers['Content-Type'] = 'application/json'
    opts.body = JSON.stringify(body)
  }
  const r = await fetch(url, opts)
  if (!r.ok) {
    let msg = r.statusText
    try { msg = (await r.json()).detail || msg } catch { /* ignore */ }
    throw new Error(msg)
  }
  return r.json()
}

export const api = {
  get: (u) => req('GET', u),
  post: (u, b) => req('POST', u, b ?? {}),
  put: (u, b) => req('PUT', u, b),
  del: (u) => req('DELETE', u),
}

// Filled once at startup from /api/sites (see main.jsx), so every page sees the same site list.
export const SITE_LABELS = {}
export const SITES = []
export const SITE_META = {}

export async function loadSites() {
  const list = await api.get('/api/sites')
  SITES.splice(0, SITES.length, ...list.map((s) => s.name))
  for (const s of list) { SITE_LABELS[s.name] = s.label; SITE_META[s.name] = s }
  return list
}

// Chart groups, fixed order = fixed colour (categorical slots 1-6 of the validated palette)
export const GROUPS = ['linkedin', 'naukri', 'indeed', 'wellfound', 'boards', 'ats']
export const GROUP_LABELS = {
  linkedin: 'LinkedIn', naukri: 'Naukri', indeed: 'Indeed', wellfound: 'Wellfound',
  boards: 'Other job boards', ats: 'Company career pages',
}
export const GROUP_COLORS = Object.fromEntries(GROUPS.map((g, i) => [g, `var(--series-${i + 1})`]))
export const siteColor = (name) => GROUP_COLORS[SITE_META[name]?.group] || 'var(--axis)'

export const STATUS_META = {
  new: { label: 'New', tone: 'neutral' },
  approved: { label: 'Approved', tone: 'info' },
  skipped: { label: 'Skipped', tone: 'muted' },
  applying: { label: 'Applying…', tone: 'info' },
  applied: { label: 'Applied', tone: 'good' },
  dry_run_ok: { label: 'Dry-run OK', tone: 'info' },
  needs_attention: { label: 'Needs attention', tone: 'warning' },
  external: { label: 'External site', tone: 'muted' },
  already_applied: { label: 'Already applied', tone: 'muted' },
  failed: { label: 'Failed', tone: 'critical' },
  applied_by_you: { label: 'Applied by you', tone: 'good' },
}
