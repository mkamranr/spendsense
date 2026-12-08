import { useQuery } from '@tanstack/react-query'
import { Repeat } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import { formatDate, formatMoney } from '../lib/format'
import type { CardSpend, MonthSpend } from '../types'
import { TrendChart } from './charts'
import { Badge, Modal } from './ui'

interface Detail {
  merchant_id: string
  name: string
  currency: string
  category: string | null
  period: { net_spend: string; visits: number; average: string | null; change_pct: string | null; share_of_category_pct: string | null }
  all_time: { net_spend: string; visits: number; first_seen: string | null; last_seen: string | null; average_days_between_visits: number | null }
  monthly: MonthSpend[]
  cards: CardSpend[]
  recurring: { frequency: string; expected_amount: string; annual_cost: string; status: string; is_active: boolean } | null
}

/** Advanced merchant analytics (spec Phase 6): one merchant over time. */
export function MerchantDetail({ merchantId, month, currency, onClose }: { merchantId: string; month?: string; currency?: string; onClose: () => void }) {
  const q = new URLSearchParams({ ...(month ? { month } : {}), ...(currency ? { currency } : {}) })
  const d = useQuery({ queryKey: ['analytics', 'merchant', merchantId, q.toString()], queryFn: () => api<Detail>(`/analytics/merchant/${merchantId}?${q}`) }).data
  return (
    <Modal open wide title={d?.name ?? 'Merchant'} onClose={onClose}>
      {!d ? <p className="text-sm text-muted">Loading…</p> : (
        <>
          <div className="flex flex-wrap items-center gap-2 text-sm text-muted">
            {d.category && <Badge>{d.category}</Badge>}
            {d.recurring && <Badge tone="brand"><Repeat className="h-3 w-3" /> {d.recurring.frequency} · {formatMoney(d.recurring.expected_amount, d.currency)}</Badge>}
            <span>Since {formatDate(d.all_time.first_seen)}</span>
          </div>
          <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
            {[
              ['All-time spend', formatMoney(d.all_time.net_spend, d.currency)],
              ['Visits', String(d.all_time.visits)],
              ['Typical gap', d.all_time.average_days_between_visits ? `${d.all_time.average_days_between_visits} days` : '—'],
              ['Last visit', formatDate(d.all_time.last_seen)],
              ['This month', formatMoney(d.period.net_spend, d.currency)],
              ['Average ticket', d.period.average ? formatMoney(d.period.average, d.currency) : '—'],
              ['Vs previous', d.period.change_pct ? `${Number(d.period.change_pct) > 0 ? '+' : ''}${d.period.change_pct}%` : '—'],
              ['Share of category', d.period.share_of_category_pct ? `${d.period.share_of_category_pct}%` : '—'],
            ].map(([k, v]) => (
              <div key={k} className="rounded-xl bg-canvas px-3 py-2.5">
                <dt className="text-xs text-muted">{k}</dt>
                <dd className="tabular font-semibold">{v}</dd>
              </div>
            ))}
          </dl>
          <p className="mb-2 mt-5 text-sm font-medium">Last 12 months</p>
          <TrendChart data={d.monthly} currency={d.currency} />
          {d.cards.length > 1 && (
            <p className="mt-3 text-sm text-muted">Paid with: {d.cards.map((c) => `${c.name} (${formatMoney(c.amount, d.currency)})`).join(', ')}</p>
          )}
          <Link to={`/transactions?merchant_id=${d.merchant_id}`} className="mt-4 inline-block text-sm font-medium text-brand-500 hover:underline" onClick={onClose}>
            See all transactions
          </Link>
        </>
      )}
    </Modal>
  )
}
