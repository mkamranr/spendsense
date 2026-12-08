import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, Repeat, RotateCcw, ScanSearch, X } from 'lucide-react'
import { useState } from 'react'
import { PageHeader } from '../components/layout/AppLayout'
import { Badge, Button, EmptyState, Modal, PageSpinner } from '../components/ui'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { cn, formatDate, formatMoney } from '../lib/format'
import { useCategoryIndex } from '../lib/queries'
import { useSeriesColor } from '../lib/theme'

export interface Recurring {
  id: string
  merchant_id: string
  merchant_name: string
  category_id: string | null
  currency: string
  expected_amount: string
  amount_varies: boolean
  frequency: 'weekly' | 'monthly' | 'quarterly' | 'yearly'
  occurrences: number
  first_payment_date: string | null
  last_payment_date: string | null
  next_expected_date: string | null
  annual_cost: string
  confidence: string
  status: 'detected' | 'confirmed' | 'dismissed' | 'manual'
  is_active: boolean
}

const FREQ: Record<string, string> = { weekly: 'Weekly', monthly: 'Monthly', quarterly: 'Quarterly', yearly: 'Yearly' }

export function SubscriptionsPage() {
  const qc = useQueryClient()
  const { user } = useAuth()
  const { index } = useCategoryIndex()
  const color = useSeriesColor()
  const [showDismissed, setShowDismissed] = useState(false)
  const [detail, setDetail] = useState<Recurring | null>(null)
  const list = useQuery({ queryKey: ['recurring', showDismissed], queryFn: () => api<Recurring[]>(`/recurring${showDismissed ? '?include_dismissed=true' : ''}`) })
  const refresh = () => qc.invalidateQueries({ queryKey: ['recurring'] })
  const act = useMutation({ mutationFn: ({ id, action }: { id: string; action: string }) => api(`/recurring/${id}/${action}`, { method: 'POST' }), onSuccess: refresh })
  const scan = useMutation({ mutationFn: () => api('/recurring/detect', { method: 'POST' }), onSuccess: refresh })

  const rows = list.data ?? []
  const byCurrency = new Map<string, Recurring[]>()
  for (const r of rows.filter((r) => r.status !== 'dismissed' && r.is_active)) byCurrency.set(r.currency, [...(byCurrency.get(r.currency) ?? []), r])
  const currencies = [...byCurrency.keys()].sort((a, b) => (a === user?.default_currency ? -1 : b === user?.default_currency ? 1 : a.localeCompare(b)))
  const groups: { title: string; note: string; rows: Recurring[] }[] = [
    { title: 'Needs your review', note: 'Found automatically. Confirm the ones you recognise, dismiss the rest.', rows: rows.filter((r) => r.status === 'detected' && r.is_active) },
    { title: 'Active', note: 'Confirmed by you or marked manually.', rows: rows.filter((r) => (r.status === 'confirmed' || r.status === 'manual') && r.is_active) },
    { title: 'Possibly cancelled', note: 'No payment when one was expected. Check it really stopped.', rows: rows.filter((r) => !r.is_active && r.status !== 'dismissed') },
    ...(showDismissed ? [{ title: 'Dismissed', note: 'Not recurring, by your decision. Restore to track again.', rows: rows.filter((r) => r.status === 'dismissed') }] : []),
  ]

  return (
    <>
      <PageHeader title="Subscriptions & Bills" subtitle="Recurring payments found in your statements, and what they cost per year."
        actions={<Button variant="secondary" loading={scan.isPending} onClick={() => scan.mutate()}><ScanSearch className="h-4 w-4" /> Scan again</Button>} />
      {list.isLoading ? <PageSpinner /> : rows.length === 0 ? (
        <div className="card">
          <EmptyState icon={<Repeat className="h-6 w-6" />} title="No recurring payments yet"
            body="They're found automatically once a merchant charges you on a regular schedule, usually after 3 months of statements. You can also mark one from the Transactions page." />
        </div>
      ) : (
        <>
          <div className="mb-5 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {currencies.map((cur) => {
              const items = byCurrency.get(cur) ?? []
              const annual = items.reduce((s, r) => s + Number(r.annual_cost), 0)
              return (
                <div key={cur} className="rounded-2xl border border-brand-100 bg-tile-lavender p-5 dark:border-transparent">
                  <p className="text-sm text-ink/80">Recurring per year · {cur}</p>
                  <p className="tabular mt-1 text-[26px] font-bold tracking-tight">{formatMoney(annual, cur)}</p>
                  <p className="text-[13px] text-muted">≈ {formatMoney(annual / 12, cur)} a month · {items.length} active</p>
                </div>
              )
            })}
          </div>
          {groups.filter((g) => g.rows.length).map((g) => (
            <section key={g.title} className="mb-6">
              <h2 className="text-[15px] font-semibold">{g.title} <span className="font-normal text-muted">· {g.rows.length}</span></h2>
              <p className="mb-3 text-[13px] text-muted">{g.note}</p>
              <div className="card divide-y divide-line">
                {g.rows.map((r) => {
                  const cat = r.category_id ? index.get(r.category_id) : null
                  return (
                    <div key={r.id} className={cn('flex flex-wrap items-center gap-x-5 gap-y-2 px-5 py-4', r.status === 'dismissed' && 'opacity-60')}>
                      <button onClick={() => setDetail(r)} className="min-w-[180px] flex-1 text-left">
                        <p className="flex items-center gap-2 font-medium hover:text-brand-500">
                          {r.merchant_name}
                          {r.status === 'confirmed' && <Badge tone="green">Confirmed</Badge>}
                          {r.status === 'manual' && <Badge tone="brand">Marked by you</Badge>}
                          {r.amount_varies && <Badge>Varies (bill)</Badge>}
                        </p>
                        <p className="mt-0.5 flex items-center gap-1.5 text-xs text-muted">
                          {cat && <span className="h-2 w-2 rounded-full" style={{ background: color(cat.color) }} />}
                          {cat?.name ?? 'Uncategorized'} · {r.occurrences} payment{r.occurrences === 1 ? '' : 's'} since {formatDate(r.first_payment_date, false)}
                        </p>
                      </button>
                      <div className="w-28 text-sm"><p className="text-xs text-muted">{FREQ[r.frequency]}</p><p className="tabular font-semibold">{r.amount_varies ? '≈ ' : ''}{formatMoney(r.expected_amount, r.currency)}</p></div>
                      <div className="w-28 text-sm"><p className="text-xs text-muted">Per year</p><p className="tabular font-semibold">{formatMoney(r.annual_cost, r.currency)}</p></div>
                      <div className="w-32 text-sm"><p className="text-xs text-muted">{r.is_active ? 'Next expected' : 'Last paid'}</p><p>{formatDate(r.is_active ? r.next_expected_date : r.last_payment_date)}</p></div>
                      <div className="flex gap-1.5">
                        {r.status === 'detected' && <>
                          <Button size="sm" variant="soft" onClick={() => act.mutate({ id: r.id, action: 'confirm' })}><Check className="h-3.5 w-3.5" /> Confirm</Button>
                          <Button size="sm" variant="ghost" onClick={() => act.mutate({ id: r.id, action: 'dismiss' })}><X className="h-3.5 w-3.5" /> Not recurring</Button>
                        </>}
                        {(r.status === 'confirmed' || r.status === 'manual') && <Button size="sm" variant="ghost" onClick={() => act.mutate({ id: r.id, action: 'dismiss' })}>Stop tracking</Button>}
                        {r.status === 'dismissed' && <Button size="sm" variant="ghost" onClick={() => act.mutate({ id: r.id, action: 'restore' })}><RotateCcw className="h-3.5 w-3.5" /> Restore</Button>}
                      </div>
                    </div>
                  )
                })}
              </div>
            </section>
          ))}
          <label className="flex items-center gap-2 text-sm text-muted">
            <input type="checkbox" className="h-4 w-4 accent-brand-500" checked={showDismissed} onChange={(e) => setShowDismissed(e.target.checked)} /> Show dismissed
          </label>
        </>
      )}
      {detail && <HistoryModal r={detail} onClose={() => setDetail(null)} />}
    </>
  )
}

function HistoryModal({ r, onClose }: { r: Recurring; onClose: () => void }) {
  const hist = useQuery({ queryKey: ['recurring', r.id, 'history'], queryFn: () => api<{ id: string; date: string; amount: string; description: string }[]>(`/recurring/${r.id}/history`) })
  return (
    <Modal open title={`${r.merchant_name} · payment history`} onClose={onClose}>
      <p className="mb-3 text-sm text-muted">{FREQ[r.frequency]} · about {formatMoney(r.expected_amount, r.currency)} · {Math.round(Number(r.confidence) * 100)}% confidence</p>
      <ul className="divide-y divide-line text-sm">
        {(hist.data ?? []).map((t) => (
          <li key={t.id} className="flex justify-between py-2"><span>{formatDate(t.date)}</span><span className="tabular">{formatMoney(t.amount, r.currency)}</span></li>
        ))}
      </ul>
    </Modal>
  )
}
