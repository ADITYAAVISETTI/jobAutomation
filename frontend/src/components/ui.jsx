import { useCallback, useEffect, useState } from 'react'
import { STATUS_META } from '../api.js'

export function usePoll(fn, ms = 5000, deps = []) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const load = useCallback(() => fn().then((d) => { setData(d); setError('') }).catch((e) => setError(e.message)),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    deps)
  useEffect(() => {
    load()
    if (!ms) return
    const id = setInterval(load, ms)
    return () => clearInterval(id)
  }, [load, ms])
  return [data, load, error]
}

const ICON = { good: '✓', warning: '!', critical: '✕', info: '•', neutral: '○', muted: '–' }

export function StatusPill({ status }) {
  const m = STATUS_META[status] || { label: status, tone: 'neutral' }
  return <span className={`pill ${m.tone}`}><span aria-hidden>{ICON[m.tone]}</span>{m.label}</span>
}

export function Stat({ label, value, sub }) {
  return (
    <div className="stat">
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value}</div>
      {sub && <div className="stat-sub">{sub}</div>}
    </div>
  )
}

export function Meter({ value, max }) {
  const pct = max ? Math.min(100, (value / max) * 100) : 0
  return (
    <div className="meter" role="meter" aria-valuenow={value} aria-valuemax={max}>
      <div className="meter-fill" style={{ width: `${pct}%` }} />
    </div>
  )
}

export function Card({ title, actions, children }) {
  return (
    <section className="card">
      {(title || actions) && <div className="card-head"><h2>{title}</h2><div className="row">{actions}</div></div>}
      {children}
    </section>
  )
}

export function Toast({ msg, onDone }) {
  useEffect(() => { if (msg) { const t = setTimeout(onDone, 3500); return () => clearTimeout(t) } }, [msg, onDone])
  return msg ? <div className="toast">{msg}</div> : null
}

export function useToast() {
  const [msg, setMsg] = useState('')
  const clear = useCallback(() => setMsg(''), [])
  return [<Toast key="t" msg={msg} onDone={clear} />, setMsg]
}
