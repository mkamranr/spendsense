import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Archive, CircleAlert, Download, FileSpreadsheet, FileText, LoaderCircle, Trash2 } from 'lucide-react'
import { useMemo, useState, type FormEvent } from 'react'
import { CategorySelect, CurrencySelect } from '../components/inputs'
import { PageHeader } from '../components/layout/AppLayout'
import { Button, Field } from '../components/ui'
import { api, openFile } from '../lib/api'
import { useAuth } from '../lib/auth'
import { cn, formatBytes } from '../lib/format'
import { useCards } from '../lib/queries'

interface Report {
  id: string
  report_type: string
  format: 'pdf' | 'csv' | 'xlsx' | 'zip'
  status: 'queued' | 'running' | 'ready' | 'failed'
  title: string
  filename: string | null
  size: number | null
  error_message: string | null
  created_at: string
}

const TYPES: { id: string; label: string; body: string; period: 'month' | 'year' | 'range' | 'none' }[] = [
  { id: 'monthly', label: 'Monthly expense report', body: 'Summary, categories, merchants, cards and every transaction for one month.', period: 'month' },
  { id: 'annual', label: 'Annual expense report', body: 'Month by month, categories by month, top merchants and cards for a year.', period: 'year' },
  { id: 'category', label: 'Category breakdown', body: 'Groups and subcategories with shares and change vs the previous period.', period: 'range' },
  { id: 'merchant', label: 'Merchant breakdown', body: 'Top 100 merchants, most frequent, and new merchants.', period: 'range' },
  { id: 'card', label: 'Credit card comparison', body: 'Spending per card, then each card by category.', period: 'range' },
  { id: 'recurring', label: 'Recurring payments', body: 'Subscriptions and bills with yearly cost and next payment.', period: 'none' },
  { id: 'transactions', label: 'Transaction details', body: 'Every transaction in the period, with category, merchant and card.', period: 'range' },
]
const FORMAT_ICON = { pdf: FileText, csv: FileSpreadsheet, xlsx: FileSpreadsheet, zip: Archive }

function lastMonths(n: number) {
  const now = new Date()
  return Array.from({ length: n }, (_, i) => {
    const d = new Date(now.getFullYear(), now.getMonth() - i, 1)
    return { value: `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`, label: d.toLocaleDateString(undefined, { month: 'long', year: 'numeric' }) }
  })
}

export function ReportsPage() {
  const qc = useQueryClient()
  const { user } = useAuth()
  const cards = useCards()
  const months = useMemo(() => lastMonths(24), [])
  const [type, setType] = useState('monthly')
  const [format, setFormat] = useState<'pdf' | 'xlsx' | 'csv'>('pdf')
  const [month, setMonth] = useState(months[1].value)
  const [year, setYear] = useState(new Date().getFullYear())
  const [range, setRange] = useState({ from: '', to: '' })
  const [currency, setCurrency] = useState(user?.default_currency ?? 'AED')
  const [cardId, setCardId] = useState('')
  const [categoryId, setCategoryId] = useState<string | null>(null)
  const [includeFiles, setIncludeFiles] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const reports = useQuery({
    queryKey: ['reports'],
    queryFn: () => api<Report[]>('/reports'),
    refetchInterval: (q) => (q.state.data?.some((r) => r.status === 'queued' || r.status === 'running') ? 1500 : false),
  })
  const t = TYPES.find((x) => x.id === type)!
  const generate = useMutation({
    mutationFn: (body: Record<string, unknown>) => api<Report>('/reports/generate', { method: 'POST', json: body }),
    onSuccess: () => { setError(null); qc.invalidateQueries({ queryKey: ['reports'] }) },
    onError: (e) => setError(e.message),
  })
  const remove = useMutation({ mutationFn: (id: string) => api(`/reports/${id}`, { method: 'DELETE' }), onSuccess: () => qc.invalidateQueries({ queryKey: ['reports'] }) })

  const submit = (e: FormEvent) => {
    e.preventDefault()
    const body: Record<string, unknown> = { report_type: type, format, currency, card_id: cardId || null, category_id: categoryId }
    if (t.period === 'month') body.month = month
    if (t.period === 'year') body.year = year
    if (t.period === 'range') {
      if (range.from && range.to) Object.assign(body, { date_from: range.from, date_to: range.to })
      else body.month = month
    }
    generate.mutate(body)
  }

  return (
    <>
      <PageHeader title="Reports" subtitle="Download your spending as PDF, Excel or CSV, or export everything." />
      <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr]">
        <form onSubmit={submit} className="card p-6">
          <h2 className="font-semibold">New report</h2>
          <div className="mt-4 grid gap-2 sm:grid-cols-2">
            {TYPES.map((x) => (
              <label key={x.id} className={cn('flex cursor-pointer gap-3 rounded-xl border p-3 text-sm', type === x.id ? 'border-brand-500 bg-brand-50/60 dark:bg-brand-500/10' : 'border-line hover:border-brand-200')}>
                <input type="radio" name="type" className="mt-0.5 h-4 w-4 accent-brand-500" checked={type === x.id} onChange={() => setType(x.id)} />
                <span><span className="block font-medium">{x.label}</span><span className="text-[13px] text-muted">{x.body}</span></span>
              </label>
            ))}
          </div>
          <div className="mt-5 grid gap-4 sm:grid-cols-3">
            {t.period === 'month' && (
              <Field label="Month">{(id) => <select id={id} className="input" value={month} onChange={(e) => setMonth(e.target.value)}>{months.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}</select>}</Field>
            )}
            {t.period === 'year' && (
              <Field label="Year">{(id) => <select id={id} className="input" value={year} onChange={(e) => setYear(Number(e.target.value))}>{[0, 1, 2, 3].map((d) => <option key={d}>{new Date().getFullYear() - d}</option>)}</select>}</Field>
            )}
            {t.period === 'range' && (
              <div className="sm:col-span-2">
                <span className="label">Period</span>
                <div className="flex items-center gap-2">
                  <input type="date" aria-label="From" className="input" value={range.from} onChange={(e) => setRange({ ...range, from: e.target.value })} />
                  <span className="text-muted">–</span>
                  <input type="date" aria-label="To" className="input" value={range.to} onChange={(e) => setRange({ ...range, to: e.target.value })} />
                </div>
                <p className="mt-1 text-xs text-muted">Leave empty for {months.find((m) => m.value === month)?.label}.</p>
              </div>
            )}
            <Field label="Currency" hint="One currency per report; amounts are never converted.">{(id) => <CurrencySelect id={id} value={currency} onChange={setCurrency} />}</Field>
            {t.period !== 'none' && <>
              <Field label="Card">{(id) => <select id={id} className="input" value={cardId} onChange={(e) => setCardId(e.target.value)}><option value="">All cards</option>{(cards.data ?? []).map((c) => <option key={c.id} value={c.id}>{c.nickname || c.card_name} ••{c.last_four_digits}</option>)}</select>}</Field>
              <Field label="Category">{(id) => <CategorySelect id={id} value={categoryId} placeholder="All categories" onChange={setCategoryId} />}</Field>
            </>}
          </div>
          <div className="mt-5 flex flex-wrap items-center gap-3">
            <div className="inline-flex rounded-lg border border-line p-0.5" role="radiogroup" aria-label="Format">
              {(['pdf', 'xlsx', 'csv'] as const).map((f) => (
                <button type="button" key={f} role="radio" aria-checked={format === f} onClick={() => setFormat(f)}
                  className={cn('h-8 rounded-md px-3 text-sm font-medium uppercase', format === f ? 'bg-brand-500 text-white' : 'text-muted hover:text-ink')}>{f === 'xlsx' ? 'Excel' : f}</button>
              ))}
            </div>
            <Button type="submit" loading={generate.isPending}>Generate report</Button>
            {error && <span className="text-sm text-red-600">{error}</span>}
          </div>
        </form>

        <section className="card flex flex-col p-6">
          <h2 className="flex items-center gap-2 font-semibold"><Archive className="h-4 w-4 text-brand-500" /> Export all your data</h2>
          <p className="mt-1 text-sm text-muted">
            Everything SpendSense holds about you in open formats (CSV and JSON): transactions, statements, cards, categories, rules, merchants, subscriptions and settings. Passwords and API keys are never included.
          </p>
          <label className="mt-4 flex items-center gap-2 text-sm">
            <input type="checkbox" className="h-4 w-4 accent-brand-500" checked={includeFiles} onChange={(e) => setIncludeFiles(e.target.checked)} />
            Include original statement files
          </label>
          <Button variant="secondary" className="mt-4 self-start" loading={generate.isPending}
            onClick={() => generate.mutate({ report_type: 'full_export', format: 'zip', include_files: includeFiles })}>
            <Download className="h-4 w-4" /> Export as ZIP
          </Button>
        </section>
      </div>

      <section className="mt-7">
        <h2 className="mb-3 text-[15px] font-semibold">Your reports</h2>
        {!reports.data?.length ? <p className="text-sm text-muted">Reports you generate appear here.</p> : (
          <div className="card divide-y divide-line">
            {reports.data.map((r) => {
              const Icon = FORMAT_ICON[r.format]
              return (
                <div key={r.id} className="flex flex-wrap items-center gap-4 px-5 py-3.5">
                  <span className={cn('grid h-10 w-10 shrink-0 place-items-center rounded-lg', r.format === 'pdf' ? 'bg-red-50 text-red-600 dark:bg-red-500/10' : 'bg-emerald-50 text-emerald-600 dark:bg-emerald-500/10')}>
                    <Icon className="h-5 w-5" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium">{r.title}</p>
                    <p className="text-xs text-muted">{r.format.toUpperCase()} · {new Date(r.created_at).toLocaleString()}{r.size ? ` · ${formatBytes(r.size)}` : ''}</p>
                  </div>
                  {r.status === 'ready' && <Button size="sm" variant="secondary" onClick={() => openFile(`/reports/${r.id}/download`, r.filename ?? 'report')}><Download className="h-3.5 w-3.5" /> Download</Button>}
                  {(r.status === 'queued' || r.status === 'running') && <span className="inline-flex items-center gap-1.5 text-sm text-muted"><LoaderCircle className="h-4 w-4 animate-spin" /> Generating…</span>}
                  {r.status === 'failed' && <span className="inline-flex items-center gap-1.5 text-sm text-red-600"><CircleAlert className="h-4 w-4" /> {r.error_message}</span>}
                  <button aria-label="Delete report" onClick={() => remove.mutate(r.id)} className="grid h-8 w-8 place-items-center rounded-lg text-muted hover:bg-canvas hover:text-red-600"><Trash2 className="h-4 w-4" /></button>
                </div>
              )
            })}
          </div>
        )}
      </section>
    </>
  )
}
