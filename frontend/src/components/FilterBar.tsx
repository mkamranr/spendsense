import { useQuery } from '@tanstack/react-query'
import { Calendar, X } from 'lucide-react'
import { useMemo } from 'react'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import type { useAnalyticsFilters } from '../lib/filters'
import { TYPE_LABELS, cn } from '../lib/format'
import { useCards } from '../lib/queries'
import { TRANSACTION_TYPES, type Merchant } from '../types'
import { CategorySelect } from './inputs'

type Ctl = ReturnType<typeof useAnalyticsFilters>

function lastMonths(n: number) {
  const now = new Date()
  return Array.from({ length: n }, (_, i) => {
    const d = new Date(now.getFullYear(), now.getMonth() - i, 1)
    return { value: `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`, label: d.toLocaleDateString(undefined, { month: 'long', year: 'numeric' }) }
  })
}

/** One row of filters above the charts; every chart on the page responds to it (spec §5.2). */
export function FilterBar({ ctl, currencies }: { ctl: Ctl; currencies: string[] }) {
  const { filters, set, active } = ctl
  const { user } = useAuth()
  const cards = useCards()
  const merchants = useQuery({ queryKey: ['merchants', ''], queryFn: () => api<Merchant[]>('/merchants') })
  const months = useMemo(() => lastMonths(24), [])
  const periodValue = filters.preset === 'month' ? `m:${filters.month}` : filters.preset
  const ctl2 = 'h-9 rounded-lg border border-line bg-surface px-2.5 text-sm focus:border-brand-400 focus:outline-none focus:ring-2 focus:ring-brand-500/20'
  const shownCurrency = filters.currency || currencies[0] || user?.default_currency || ''

  return (
    <div className="mb-5 flex flex-wrap items-center gap-2" role="group" aria-label="Filters">
      <label className={cn('relative inline-flex items-center gap-2 pl-3', ctl2, 'pr-1')}>
        <Calendar className="h-4 w-4 shrink-0 text-muted" />
        <span className="sr-only">Period</span>
        <select aria-label="Period" className="h-full cursor-pointer bg-transparent pr-1 font-medium focus:outline-none" value={periodValue}
          onChange={(e) => {
            const v = e.target.value
            if (v.startsWith('m:')) set({ preset: 'month', month: v.slice(2), date_from: '', date_to: '' })
            else set({ preset: v as Ctl['filters']['preset'], ...(v === 'custom' ? { date_from: ctl.range.from, date_to: ctl.range.to } : { date_from: '', date_to: '' }) })
          }}>
          <optgroup label="Month">
            {months.map((m) => <option key={m.value} value={`m:${m.value}`}>{m.label}</option>)}
          </optgroup>
          <optgroup label="Range">
            <option value="last_3">Last 3 months</option>
            <option value="last_6">Last 6 months</option>
            <option value="last_12">Last 12 months</option>
            <option value="ytd">This year</option>
            <option value="custom">Custom range…</option>
          </optgroup>
        </select>
      </label>
      {filters.preset === 'custom' && (
        <span className="inline-flex items-center gap-1">
          <input type="date" aria-label="From date" className={ctl2} value={filters.date_from} onChange={(e) => set({ date_from: e.target.value })} />
          <span className="text-muted">–</span>
          <input type="date" aria-label="To date" className={ctl2} value={filters.date_to} onChange={(e) => set({ date_to: e.target.value })} />
        </span>
      )}
      <select aria-label="Card" className={ctl2} value={filters.card_id} onChange={(e) => set({ card_id: e.target.value })}>
        <option value="">All cards</option>
        {(cards.data ?? []).map((c) => <option key={c.id} value={c.id}>{`${c.nickname || c.card_name} ••${c.last_four_digits}`}</option>)}
      </select>
      <CategorySelect aria-label="Category" className={cn(ctl2, 'w-auto')} value={filters.category_id || null} placeholder="All categories"
        onChange={(v) => set({ category_id: v ?? '' })} />
      <select aria-label="Merchant" className={cn(ctl2, 'max-w-[180px]')} value={filters.merchant_id} onChange={(e) => set({ merchant_id: e.target.value })}>
        <option value="">All merchants</option>
        {(merchants.data ?? []).filter((m) => m.transaction_count > 0).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
      </select>
      <select aria-label="Transaction type" className={ctl2} value={filters.transaction_type} onChange={(e) => set({ transaction_type: e.target.value })}>
        <option value="">All types</option>
        {TRANSACTION_TYPES.filter((t) => t !== 'payment' && t !== 'unknown').map((t) => <option key={t} value={t}>{TYPE_LABELS[t]}</option>)}
      </select>
      {currencies.length > 1 && (
        <div className="inline-flex rounded-lg border border-line bg-surface p-0.5" role="radiogroup" aria-label="Currency">
          {currencies.map((c) => (
            <button key={c} role="radio" aria-checked={c === shownCurrency} onClick={() => set({ currency: c })}
              className={cn('h-8 rounded-md px-2.5 text-sm font-medium', c === shownCurrency ? 'bg-brand-500 text-white' : 'text-muted hover:text-ink')}>
              {c}
            </button>
          ))}
        </div>
      )}
      {active && (
        <button onClick={() => set({ card_id: '', category_id: '', merchant_id: '', transaction_type: '' })}
          className="inline-flex h-9 items-center gap-1 rounded-lg px-2 text-sm font-medium text-brand-500 hover:bg-brand-50 dark:hover:bg-brand-500/10">
          <X className="h-3.5 w-3.5" /> Clear filters
        </button>
      )}
    </div>
  )
}
