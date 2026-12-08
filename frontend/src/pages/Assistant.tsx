import { useMutation, useQuery } from '@tanstack/react-query'
import { ArrowRight, BookOpenCheck, Send, Sparkles } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { PageHeader } from '../components/layout/AppLayout'
import { Badge } from '../components/ui'
import { api } from '../lib/api'
import { cn } from '../lib/format'

interface Answer {
  answer: string
  interpretation: string | null
  table: { columns: string[]; rows: (string | number)[][] } | null
  link: string | null
  source: 'rules' | 'ai' | null
  examples?: string[]
}

/** Spec §9.5. Answers are computed from your data; AI (if allowed) only interprets the question. */
export function AssistantPage() {
  const examples = useQuery({ queryKey: ['assistant', 'examples'], queryFn: () => api<string[]>('/assistant/examples'), staleTime: Infinity })
  const [question, setQuestion] = useState('')
  const [log, setLog] = useState<{ q: string; a?: Answer; error?: string }[]>([])
  const end = useRef<HTMLDivElement>(null)
  const ask = useMutation({
    mutationFn: (q: string) => api<Answer>('/assistant/ask', { method: 'POST', json: { question: q } }),
    onSuccess: (a, q) => setLog((l) => l.map((x) => (x.q === q && !x.a && !x.error ? { ...x, a } : x))),
    onError: (e, q) => setLog((l) => l.map((x) => (x.q === q && !x.a && !x.error ? { ...x, error: e.message } : x))),
  })
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }) }, [log])

  const send = (q: string) => {
    const text = q.trim()
    if (text.length < 3 || ask.isPending) return
    setLog((l) => [...l, { q: text }])
    setQuestion('')
    ask.mutate(text)
  }
  const submit = (e: FormEvent) => { e.preventDefault(); send(question) }

  return (
    <>
      <PageHeader title="Ask about your spending" subtitle="Plain questions, exact answers from your own data." />
      <div className="mx-auto max-w-3xl">
        {log.length === 0 && (
          <div className="card p-6">
            <p className="text-sm text-muted">Try one of these:</p>
            <div className="mt-3 flex flex-wrap gap-2">
              {(examples.data ?? []).map((e) => (
                <button key={e} onClick={() => send(e)} className="rounded-full border border-line px-3 py-1.5 text-sm hover:border-brand-200 hover:bg-canvas">{e}</button>
              ))}
            </div>
            <p className="mt-5 flex items-start gap-2 text-xs text-muted">
              <BookOpenCheck className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              Common questions are understood without AI. If you've allowed it in LLM Settings, AI helps interpret unusual wording, but it only ever sees your question, and every number comes from your data.
            </p>
          </div>
        )}
        <ol className="space-y-5">
          {log.map((x, i) => (
            <li key={i} className="space-y-2">
              <p className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-brand-500 px-4 py-2.5 text-sm text-white">{x.q}</p>
              <div className="card max-w-[92%] p-4 text-sm">
                {!x.a && !x.error && <p className="text-muted">Working it out…</p>}
                {x.error && <p className="text-red-600">{x.error}</p>}
                {x.a && (
                  <>
                    <p className="leading-relaxed">{x.a.answer}</p>
                    {x.a.table && (
                      <div className="mt-3 overflow-x-auto">
                        <table className="w-full text-[13px]">
                          <thead className="text-left text-xs text-muted"><tr>{x.a.table.columns.map((c, j) => <th key={c} className={cn('py-1.5 font-medium', j > 0 && 'text-right')}>{c}</th>)}</tr></thead>
                          <tbody className="divide-y divide-line">
                            {x.a.table.rows.map((r, k) => <tr key={k}>{r.map((v, j) => <td key={j} className={cn('py-1.5', j > 0 && 'tabular text-right')}>{v}</td>)}</tr>)}
                          </tbody>
                        </table>
                      </div>
                    )}
                    {x.a.examples && (
                      <div className="mt-3 flex flex-wrap gap-2">
                        {x.a.examples.slice(0, 4).map((e) => <button key={e} onClick={() => send(e)} className="rounded-full border border-line px-2.5 py-1 text-xs hover:bg-canvas">{e}</button>)}
                      </div>
                    )}
                    <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-muted">
                      {x.a.interpretation && <span>Understood as: <span className="text-ink">{x.a.interpretation}</span></span>}
                      {x.a.source === 'ai' && <Badge tone="brand"><Sparkles className="h-3 w-3" /> Interpreted by AI</Badge>}
                      {x.a.source === 'rules' && <Badge>No AI used</Badge>}
                      {x.a.link && <Link to={x.a.link} className="ml-auto inline-flex items-center gap-1 font-medium text-brand-500 hover:underline">See transactions <ArrowRight className="h-3 w-3" /></Link>}
                    </div>
                  </>
                )}
              </div>
            </li>
          ))}
        </ol>
        <div ref={end} />
        <form onSubmit={submit} className="sticky bottom-4 mt-6 flex gap-2 rounded-2xl border border-line bg-surface p-2 shadow-card">
          <label className="sr-only" htmlFor="question">Your question</label>
          <input id="question" className="h-10 flex-1 bg-transparent px-3 text-sm focus:outline-none" placeholder="e.g. How much did I spend on coffee last month?"
            value={question} maxLength={300} onChange={(e) => setQuestion(e.target.value)} autoComplete="off" />
          <button type="submit" disabled={question.trim().length < 3 || ask.isPending} aria-label="Ask"
            className="grid h-10 w-10 place-items-center rounded-xl bg-brand-500 text-white disabled:opacity-50"><Send className="h-4 w-4" /></button>
        </form>
      </div>
    </>
  )
}
