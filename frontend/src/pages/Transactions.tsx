import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeftRight, Repeat, Search, Upload } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useCategoryChange } from '../components/categorize'
import { CategorySelect } from '../components/inputs'
import { PageHeader } from '../components/layout/AppLayout'
import { Badge, Button, EmptyState, Field, Modal } from '../components/ui'
import { api } from '../lib/api'
import { cn, formatDate, formatMoney, TYPE_LABELS } from '../lib/format'
import { useCards, useCategoryIndex } from '../lib/queries'
import { TRANSACTION_TYPES, type CategoryScope, type Transaction, type TransactionPage } from '../types'

const PAGE_SIZE = 50

export function TransactionsPage() {
  const qc = useQueryClient()
  const cards = useCards()
  const { index } = useCategoryIndex()
  // Filters can arrive in the URL from dashboard click-throughs (category, merchant, day…).
  const [urlParams] = useSearchParams()
  const fromUrl = (k: string) => urlParams.get(k) ?? ''
  const EMPTY = { q: '', card_id: '', category: '', merchant_id: '', transaction_type: '', currency: '', date_from: '', date_to: '' }
  const [filters, setFilters] = useState(() => ({
    ...EMPTY, card_id: fromUrl('card_id'), merchant_id: fromUrl('merchant_id'), transaction_type: fromUrl('transaction_type'),
    currency: fromUrl('currency'), date_from: fromUrl('date_from'), date_to: fromUrl('date_to'), q: fromUrl('q'),
    category: urlParams.get('uncategorized') === 'true' ? '__none' : fromUrl('category_id'),
  }))
  const [search, setSearch] = useState(filters.q)
  const merchantName = useQuery({
    queryKey: ['merchants', ''], queryFn: () => api<{ id: string; name: string }[]>('/merchants'), enabled: !!filters.merchant_id,
  }).data?.find((m) => m.id === filters.merchant_id)?.name
  const [page, setPage] = useState(1)
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [recurringFor, setRecurringFor] = useState<Transaction | null>(null)

  useEffect(() => {
    const t = setTimeout(() => setFilters((f) => ({ ...f, q: search })), 300)
    return () => clearTimeout(t)
  }, [search])
  useEffect(() => {
    setPage(1)
    setSelected(new Set())
  }, [filters])

  const params = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) })
  for (const [k, v] of Object.entries(filters)) {
    if (!v) continue
    if (k === 'category') v === '__none' ? params.set('uncategorized', 'true') : params.set('category_id', v)
    else params.set(k, v)
  }
  const list = useQuery({
    queryKey: ['transactions', params.toString()],
    queryFn: () => api<TransactionPage>(`/transactions?${params}`),
    placeholderData: keepPreviousData,
  })
  const update = useMutation({
    mutationFn: ({ id, json }: { id: string; json: Record<string, unknown> }) => api<Transaction>(`/transactions/${id}`, { method: 'PUT', json }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['transactions'] })
      qc.invalidateQueries({ queryKey: ['overview'] })
      qc.invalidateQueries({ queryKey: ['analytics'] })
      qc.invalidateQueries({ queryKey: ['rules'] })
      qc.invalidateQueries({ queryKey: ['merchants'] })
    },
  })
  const categoryChange = useCategoryChange((t: Transaction, category_id: string | null, category_scope: CategoryScope) =>
    update.mutateAsync({ id: t.id, json: { category_id, category_scope } }))
  const bulk = useMutation({
    mutationFn: (json: Record<string, unknown>) => api('/transactions/bulk-update', { method: 'POST', json: { transaction_ids: [...selected], ...json } }),
    onSuccess: () => {
      setSelected(new Set())
      qc.invalidateQueries({ queryKey: ['transactions'] })
      qc.invalidateQueries({ queryKey: ['overview'] })
      qc.invalidateQueries({ queryKey: ['analytics'] })
    },
  })

  const items = list.data?.items ?? []
  const total = list.data?.total ?? 0
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const filtered = Object.values(filters).some(Boolean)
  const cardName = (id: string | null) => {
    const c = cards.data?.find((x) => x.id === id)
    return c ? `${c.nickname || c.card_name} ••${c.last_four_digits}` : ''
  }
  const allOnPage = items.length > 0 && items.every((t) => selected.has(t.id))
  const set = (k: keyof typeof filters) => (v: string) => setFilters((f) => ({ ...f, [k]: v }))

  if (!list.isLoading && total === 0 && !filtered) {
    return (
      <>
        <PageHeader title="Transactions" subtitle="Everything you've imported, across all cards." />
        <div className="card">
          <EmptyState icon={<ArrowLeftRight className="h-6 w-6" />} title="No transactions yet"
            body="Upload a statement and approve its rows; they'll appear here."
            action={<Link to="/upload"><Button><Upload className="h-4 w-4" /> Upload a statement</Button></Link>} />
        </div>
      </>
    )
  }

  return (
    <>
      <PageHeader title="Transactions" subtitle="Everything you've imported, across all cards." />
      <div className="card mb-4 grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-[2fr_1fr_1fr_1fr_1.6fr]">
        <label className="relative">
          <span className="sr-only">Search</span>
          <Search className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-muted" />
          <input className="input pl-9" placeholder="Search descriptions" value={search} onChange={(e) => setSearch(e.target.value)} />
        </label>
        <select aria-label="Card" className="input" value={filters.card_id} onChange={(e) => set('card_id')(e.target.value)}>
          <option value="">All cards</option>
          {(cards.data ?? []).map((c) => <option key={c.id} value={c.id}>{cardName(c.id)}</option>)}
        </select>
        <CategorySelect aria-label="Category filter" value={filters.category || null} placeholder="All categories"
          onChange={(v) => set('category')(v ?? '')} />
        <select aria-label="Type" className="input" value={filters.transaction_type} onChange={(e) => set('transaction_type')(e.target.value)}>
          <option value="">All types</option>
          {TRANSACTION_TYPES.map((t) => <option key={t} value={t}>{TYPE_LABELS[t]}</option>)}
        </select>
        <div className="flex items-center gap-1.5">
          <input type="date" aria-label="From date" className="input px-2" value={filters.date_from} onChange={(e) => set('date_from')(e.target.value)} />
          <input type="date" aria-label="To date" className="input px-2" value={filters.date_to} onChange={(e) => set('date_to')(e.target.value)} />
        </div>
        <label className="flex items-center gap-2 text-sm text-muted sm:col-span-2 lg:col-span-5">
          <input type="checkbox" className="h-4 w-4 accent-brand-500" checked={filters.category === '__none'}
            onChange={(e) => set('category')(e.target.checked ? '__none' : '')} />
          Only uncategorized
          {filters.merchant_id && (
            <span className="inline-flex items-center gap-1 rounded-full border border-brand-200 bg-brand-50 px-2.5 py-0.5 text-xs font-medium text-brand-600 dark:bg-brand-500/10 dark:text-brand-200">
              Merchant: {merchantName ?? '…'}
              <button aria-label="Remove merchant filter" onClick={() => set('merchant_id')('')} className="ml-0.5">×</button>
            </span>
          )}
          {filters.currency && (
            <span className="inline-flex items-center gap-1 rounded-full border border-line px-2.5 py-0.5 text-xs font-medium">
              {filters.currency}<button aria-label="Remove currency filter" onClick={() => set('currency')('')} className="ml-0.5">×</button>
            </span>
          )}
          {filtered && <button className="ml-auto font-medium text-brand-500 hover:underline" onClick={() => { setSearch(''); setFilters(EMPTY) }}>Clear filters</button>}
        </label>
      </div>

      {selected.size > 0 && (
        <div className="mb-3 flex flex-wrap items-center gap-3 rounded-xl border border-brand-200 bg-brand-50 px-4 py-2.5 text-sm dark:border-brand-500/30 dark:bg-brand-500/10">
          <span className="font-medium">{selected.size} selected</span>
          <CategorySelect aria-label="Set category for selected" className="h-9 w-56" value={null} placeholder="Set category…"
            onChange={(category_id) => category_id && bulk.mutate({ category_id })} />
          <Button size="sm" variant="secondary" onClick={() => bulk.mutate({ is_excluded: true })}>Exclude from totals</Button>
          <button className="ml-auto text-muted hover:text-ink" onClick={() => setSelected(new Set())}>Clear</button>
        </div>
      )}

      {categoryChange.dialog}
      {recurringFor && <MarkRecurring t={recurringFor} onClose={() => setRecurringFor(null)} />}
      <div className="card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[860px] text-left text-sm">
            <thead className="border-b border-line bg-canvas/60 text-[13px] font-semibold">
              <tr>
                <th className="w-12 px-4 py-3">
                  <input type="checkbox" aria-label="Select page" className="h-4 w-4 accent-brand-500" checked={allOnPage}
                    onChange={(e) => setSelected(e.target.checked ? new Set(items.map((t) => t.id)) : new Set())} />
                </th>
                <th className="w-[120px] px-3 py-3">Date</th>
                <th className="px-3 py-3">Description</th>
                <th className="w-[140px] px-3 py-3">Type</th>
                <th className="w-[150px] px-3 py-3 text-right">Amount</th>
                <th className="w-[220px] px-3 py-3">Category</th>
                <th className="w-10 px-2 py-3"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody className={cn('divide-y divide-line', list.isFetching && 'opacity-70')}>
              {items.map((t) => (
                <tr key={t.id} className={cn(t.is_excluded && 'text-muted')}>
                  <td className="px-4 py-3">
                    <input type="checkbox" aria-label="Select" className="h-4 w-4 accent-brand-500" checked={selected.has(t.id)}
                      onChange={(e) => setSelected((s) => { const n = new Set(s); if (e.target.checked) n.add(t.id); else n.delete(t.id); return n })} />
                  </td>
                  <td className="tabular px-3 py-3">{formatDate(t.transaction_date)}</td>
                  <td className="px-3 py-3">
                    <p className="font-medium">{t.normalized_description || t.original_description}</p>
                    <p className="text-xs text-muted">
                      {t.merchant_name && t.merchant_name.toUpperCase() !== (t.normalized_description || '').toUpperCase() && `${t.merchant_name} · `}
                      {cardName(t.credit_card_id)}
                      {t.original_currency && t.original_amount && ` · ${formatMoney(t.original_amount, t.original_currency)}`}
                      {t.is_excluded && ' · excluded from totals'}
                    </p>
                  </td>
                  <td className="px-3 py-3">
                    {t.transaction_type === 'purchase' ? <span className="text-muted">Purchase</span> : <Badge tone={t.direction === 'credit' ? 'green' : 'neutral'}>{TYPE_LABELS[t.transaction_type]}</Badge>}
                  </td>
                  <td className={cn('tabular px-3 py-3 text-right font-medium', t.direction === 'credit' && 'text-emerald-600')}>
                    {t.amount ? formatMoney(t.amount, t.currency, { signed: t.direction }) : '—'}
                  </td>
                  <td className="px-3 py-2">
                    <div className="flex items-center gap-2">
                      <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: t.category_id ? index.get(t.category_id)?.color : 'rgb(var(--line))' }} />
                      <CategorySelect aria-label="Category" className="h-9" value={t.category_id}
                        onChange={(category_id) => categoryChange.request(t, category_id)} />
                    </div>
                  </td>
                  <td className="px-2 py-2">
                    {t.merchant_id && t.direction === 'debit' && (
                      <button title="Track as recurring" aria-label="Track as recurring" onClick={() => setRecurringFor(t)}
                        className="grid h-8 w-8 place-items-center rounded-lg text-muted hover:bg-canvas hover:text-ink"><Repeat className="h-4 w-4" /></button>
                    )}
                  </td>
                </tr>
              ))}
              {items.length === 0 && (
                <tr><td colSpan={7} className="px-4 py-10 text-center text-muted">No transactions match these filters.</td></tr>
              )}
            </tbody>
          </table>
        </div>
        <div className="flex items-center justify-between border-t border-line px-5 py-3 text-sm text-muted">
          <span>Showing {total ? (page - 1) * PAGE_SIZE + 1 : 0}–{Math.min(page * PAGE_SIZE, total)} of {total} transactions</span>
          <div className="flex gap-2">
            <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</Button>
            <Button size="sm" variant="secondary" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>Next</Button>
          </div>
        </div>
      </div>
    </>
  )
}

function MarkRecurring({ t, onClose }: { t: Transaction; onClose: () => void }) {
  const qc = useQueryClient()
  const [frequency, setFrequency] = useState('monthly')
  const save = useMutation({
    mutationFn: () => api('/recurring', { method: 'POST', json: { transaction_id: t.id, frequency } }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['recurring'] }); onClose() },
  })
  return (
    <Modal open title={`Track ${t.merchant_name ?? 'this merchant'} as recurring`} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={save.isPending} onClick={() => save.mutate()}>Save</Button></>}>
      <p className="mb-4 text-sm text-muted">It appears on the Subscriptions page with its yearly cost and next expected date.</p>
      <Field label="How often" error={save.error?.message}>
        {(id) => (
          <select id={id} className="input" value={frequency} onChange={(e) => setFrequency(e.target.value)}>
            <option value="weekly">Weekly</option><option value="monthly">Monthly</option><option value="quarterly">Quarterly</option><option value="yearly">Yearly</option>
          </select>
        )}
      </Field>
    </Modal>
  )
}
