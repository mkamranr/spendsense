import { useMemo } from 'react'
import { useSearchParams } from 'react-router-dom'
import { toIsoDate } from './format'

export type Preset = 'month' | 'last_3' | 'last_6' | 'last_12' | 'ytd' | 'custom'

export interface AnalyticsFilters {
  preset: Preset
  month: string // YYYY-MM when preset === 'month'
  date_from: string
  date_to: string
  currency: string
  card_id: string
  category_id: string
  merchant_id: string
  transaction_type: string
}

const KEYS: (keyof AnalyticsFilters)[] = ['preset', 'month', 'date_from', 'date_to', 'currency', 'card_id', 'category_id', 'merchant_id', 'transaction_type']

function thisMonth(): string {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}

/** Dashboard/analytics filters live in the URL, so a filtered view can be bookmarked or shared. */
export function useAnalyticsFilters() {
  const [params, setParams] = useSearchParams()
  const filters: AnalyticsFilters = {
    preset: (params.get('preset') as Preset) || 'month',
    month: params.get('month') || thisMonth(),
    date_from: params.get('date_from') || '',
    date_to: params.get('date_to') || '',
    currency: params.get('currency') || '',
    card_id: params.get('card_id') || '',
    category_id: params.get('category_id') || '',
    merchant_id: params.get('merchant_id') || '',
    transaction_type: params.get('transaction_type') || '',
  }

  const range = useMemo(() => resolveRange(filters), [filters.preset, filters.month, filters.date_from, filters.date_to]) // eslint-disable-line react-hooks/exhaustive-deps

  const set = (patch: Partial<AnalyticsFilters>) => {
    const next = { ...filters, ...patch }
    const p = new URLSearchParams()
    for (const k of KEYS) {
      const v = next[k]
      if (v && !(k === 'preset' && v === 'month') && !(k === 'month' && v === thisMonth() && next.preset === 'month')) p.set(k, v)
    }
    setParams(p, { replace: true })
  }

  /** Query string for the analytics API. */
  const query = (extra: Record<string, string | number> = {}) => {
    const p = new URLSearchParams()
    if (range.month) p.set('month', `${range.month}-01`)
    else {
      p.set('date_from', range.from)
      p.set('date_to', range.to)
    }
    for (const k of ['currency', 'card_id', 'category_id', 'merchant_id', 'transaction_type'] as const) if (filters[k]) p.set(k, filters[k])
    for (const [k, v] of Object.entries(extra)) p.set(k, String(v))
    return p.toString()
  }

  /** Link into the Transactions page with the same scope. */
  const transactionsLink = (extra: Record<string, string> = {}) => {
    const p = new URLSearchParams({ date_from: range.from, date_to: range.to })
    for (const k of ['currency', 'card_id', 'category_id', 'merchant_id', 'transaction_type'] as const) if (filters[k]) p.set(k, filters[k])
    for (const [k, v] of Object.entries(extra)) p.set(k, v)
    return `/transactions?${p}`
  }

  const active = Boolean(filters.card_id || filters.category_id || filters.merchant_id || filters.transaction_type)
  return { filters, range, set, query, transactionsLink, active }
}

export function resolveRange(f: Pick<AnalyticsFilters, 'preset' | 'month' | 'date_from' | 'date_to'>): { from: string; to: string; month?: string; label: string } {
  const today = new Date()
  const endOfMonth = (y: number, m: number) => new Date(y, m + 1, 0)
  if (f.preset === 'custom' && f.date_from && f.date_to) {
    return { from: f.date_from, to: f.date_to, label: `${f.date_from} – ${f.date_to}` }
  }
  if (f.preset === 'month' || f.preset === 'custom') {
    const [y, m] = (f.month || thisMonth()).split('-').map(Number)
    const start = new Date(y, m - 1, 1)
    return { from: toIsoDate(start), to: toIsoDate(endOfMonth(y, m - 1)), month: f.month || thisMonth(), label: start.toLocaleDateString(undefined, { month: 'long', year: 'numeric' }) }
  }
  if (f.preset === 'ytd') {
    return { from: `${today.getFullYear()}-01-01`, to: toIsoDate(today), label: `${today.getFullYear()} so far` }
  }
  const n = { last_3: 3, last_6: 6, last_12: 12 }[f.preset]
  const start = new Date(today.getFullYear(), today.getMonth() - (n - 1), 1)
  return { from: toIsoDate(start), to: toIsoDate(endOfMonth(today.getFullYear(), today.getMonth())), label: `Last ${n} months` }
}
