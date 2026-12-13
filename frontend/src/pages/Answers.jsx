import { useState } from 'react'
import { api, SITE_LABELS } from '../api.js'
import { Card, usePoll, useToast } from '../components/ui.jsx'

export default function Answers() {
  const [qs, reload] = usePoll(() => api.get('/api/questions'), 0)
  const [drafts, setDrafts] = useState({})
  const [nq, setNq] = useState({ question: '', answer: '' })
  const [toast, setToast] = useToast()

  const save = async (q) => {
    await api.put(`/api/questions/${q.id}`, { answer: drafts[q.id] ?? q.answer ?? '' })
    setToast('Answer saved'); reload()
  }
  const add = async () => {
    if (!nq.question.trim()) return
    await api.post('/api/questions', nq); setNq({ question: '', answer: '' }); reload()
  }
  const open = (qs || []).filter((q) => !q.answer).length

  return (
    <>
      {toast}
      <header className="page-head">
        <div>
          <h1>Answer bank</h1>
          <p className="muted">
            Questions the bot couldn't answer from your profile are listed here. Answer them, then re-approve the
            “Needs attention” jobs in the Review queue. {open > 0 && <b>{open} unanswered.</b>}
          </p>
        </div>
      </header>

      <Card title="Add an answer yourself">
        <div className="row wrap">
          <input className="grow" placeholder="Question text (or a phrase it contains)" value={nq.question} onChange={(e) => setNq({ ...nq, question: e.target.value })} />
          <input className="grow" placeholder="Answer" value={nq.answer} onChange={(e) => setNq({ ...nq, answer: e.target.value })} />
          <button className="btn primary" onClick={add}>Add</button>
        </div>
      </Card>

      <Card>
        <table className="table">
          <thead><tr><th>Question</th><th>Site</th><th className="num">Seen</th><th style={{ width: '35%' }}>Answer</th><th /></tr></thead>
          <tbody>
            {(qs || []).map((q) => (
              <tr key={q.id} className={!q.answer ? 'needs' : ''}>
                <td>{q.question}</td>
                <td className="small">{SITE_LABELS[q.site] || '–'}</td>
                <td className="num">{q.seen_count}</td>
                <td><input className="full" value={drafts[q.id] ?? q.answer ?? ''} placeholder="Type the answer…"
                  onChange={(e) => setDrafts({ ...drafts, [q.id]: e.target.value })}
                  onKeyDown={(e) => e.key === 'Enter' && save(q)} /></td>
                <td><div className="row nowrap">
                  <button className="btn small primary" onClick={() => save(q)}>Save</button>
                  <button className="btn small ghost" onClick={() => api.del(`/api/questions/${q.id}`).then(reload)}>Delete</button>
                </div></td>
              </tr>
            ))}
            {qs?.length === 0 && <tr><td colSpan={5} className="empty">No questions yet. They show up here as the bot finds them.</td></tr>}
          </tbody>
        </table>
      </Card>
    </>
  )
}
