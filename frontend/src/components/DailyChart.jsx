import { useState } from 'react'
import { GROUP_COLORS, GROUP_LABELS, GROUPS } from '../api.js'


const W = 720, H = 240, PAD = { l: 32, r: 8, t: 12, b: 28 }

export default function DailyChart({ data }) {
  const [hover, setHover] = useState(null)
  const [table, setTable] = useState(false)
  if (!data?.length) return null

  const totals = data.map((d) => GROUPS.reduce((s, k) => s + (d[k] || 0), 0))
  const max = Math.max(4, ...totals)
  const nice = Math.ceil(max / 4) * 4
  const ticks = [0, nice / 4, nice / 2, (3 * nice) / 4, nice]
  const iw = W - PAD.l - PAD.r, ih = H - PAD.t - PAD.b
  const slot = iw / data.length
  const bw = Math.min(28, slot * 0.6)
  const y = (v) => PAD.t + ih - (v / nice) * ih
  const fmt = (d) => new Date(d + 'T00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short' })

  return (
    <div className="chart">
      <div className="chart-head">
        <div className="legend">
          {GROUPS.map((s) => (
            <span key={s}><i style={{ background: GROUP_COLORS[s] }} />{GROUP_LABELS[s]}</span>
          ))}
        </div>
        <button className="btn ghost small" onClick={() => setTable(!table)}>{table ? 'Chart view' : 'Table view'}</button>
      </div>

      {table ? (
        <table className="table compact">
          <thead><tr><th>Date</th>{GROUPS.map((s) => <th key={s} className="num">{GROUP_LABELS[s]}</th>)}<th className="num">Total</th></tr></thead>
          <tbody>
            {data.map((d, i) => (
              <tr key={d.date}><td>{fmt(d.date)}</td>{GROUPS.map((s) => <td key={s} className="num">{d[s]}</td>)}<td className="num"><b>{totals[i]}</b></td></tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="chart-wrap">
          <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Applications submitted per day, last 14 days, stacked by source">
            {ticks.map((t) => (
              <g key={t}>
                <line x1={PAD.l} x2={W - PAD.r} y1={y(t)} y2={y(t)} className={t === 0 ? 'axis' : 'grid'} />
                <text x={PAD.l - 6} y={y(t) + 4} className="tick" textAnchor="end">{t}</text>
              </g>
            ))}
            {data.map((d, i) => {
              const cx = PAD.l + slot * i + slot / 2
              let acc = 0
              const segs = GROUPS.filter((s) => d[s] > 0)
              return (
                <g key={d.date}>
                  {segs.map((s, j) => {
                    const y0 = y(acc), y1 = y(acc + d[s])
                    acc += d[s]
                    const top = j === segs.length - 1
                    const h = Math.max(0, y0 - y1 - (top ? 0 : 2)) // 2px surface gap between stacked segments
                    const r = top ? Math.min(4, h, bw / 2) : 0
                    const x = cx - bw / 2, yy = y0 - h
                    const path = r
                      ? `M${x},${y0} V${yy + r} Q${x},${yy} ${x + r},${yy} H${x + bw - r} Q${x + bw},${yy} ${x + bw},${yy + r} V${y0} Z`
                      : `M${x},${y0} V${yy} H${x + bw} V${y0} Z`
                    return <path key={s} d={path} fill={GROUP_COLORS[s]} />
                  })}
                  {(i % 2 === 0 || data.length <= 7) && (
                    <text x={cx} y={H - 8} className="tick" textAnchor="middle">{fmt(d.date)}</text>
                  )}
                  {/* hit target larger than the mark */}
                  <rect x={cx - slot / 2} y={PAD.t} width={slot} height={ih} fill="transparent"
                    onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} />
                  {hover === i && <rect x={cx - slot / 2 + 1} y={PAD.t} width={slot - 2} height={ih} className="hover-band" pointerEvents="none" />}
                </g>
              )
            })}
          </svg>
          {hover !== null && (
            <div className="tooltip" style={{ left: `${((PAD.l + slot * hover + slot / 2) / W) * 100}%` }}>
              <div className="tt-title">{fmt(data[hover].date)} · {totals[hover]} applied</div>
              {GROUPS.map((s) => (
                <div key={s} className="tt-row"><i style={{ background: GROUP_COLORS[s] }} /><span>{GROUP_LABELS[s]}</span><b>{data[hover][s]}</b></div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
