import { useQuery } from '@tanstack/react-query'
import { ArrowDownRight, ArrowRight, ArrowUpRight, Lightbulb } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ChartCard, Empty, HBars, Sparkline, merchantRows } from '../components/charts'
import { FilterBar } from '../components/FilterBar'
import { MerchantDetail } from '../components/MerchantDetail'
import { PageHeader } from '../components/layout/AppLayout'
import { PageSpinner } from '../components/ui'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useAnalyticsFilters } from '../lib/filters'
import { cn, formatDate, formatMoney } from '../lib/format'
import { NEUTRAL, useSeriesColor } from '../lib/theme'
import type { CategoryTrend, ComparisonOut, MerchantAnalytics, Overview, PatternsOut } from '../types'

const TABS = [
  { id: 'compare', label: 'Comparisons' },
  { id: 'categories', label: 'Category trends' },
  { id: 'merchants', label: 'Merchants' },
  { id: 'patterns', label: 'Spending patterns' },
] as const
type Tab = (typeof TABS)[number]['id']

const monthLabel = (ym: string | null) => {
  if (!ym) return '—'
  const [y, m] = ym.split('-').map(Number)
  return new Date(y, m - 1, 1).toLocaleDateString(undefined, { month: 'short', year: 'numeric' })
}

export function AnalyticsPage() {
  const { user } = useAuth()
  const ctl = useAnalyticsFilters()
  const [tab, setTab] = useState<Tab>('compare')
  const q = ctl.query()
  const overview = useQuery({ queryKey: ['overview', q], queryFn: () => api<Overview>(`/analytics/overview?${q}`) })
  const currency = overview.data?.currency ?? user?.default_currency ?? 'USD'

  return (
    <>
      <PageHeader title="Analytics" subtitle="Descriptive views of your spending. Observations, not financial advice." />
      <FilterBar ctl={ctl} currencies={overview.data?.currencies ?? []} />
      <div className="mb-5 flex gap-1 overflow-x-auto border-b border-line" role="tablist">
        {TABS.map((t) => (
          <button key={t.id} role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)}
            className={cn('-mb-px whitespace-nowrap border-b-2 px-4 py-3 text-sm font-medium', tab === t.id ? 'border-brand-500 text-brand-500' : 'border-transparent text-muted hover:text-ink')}>
            {t.label}
          </button>
        ))}
      </div>
      {!overview.data ? <PageSpinner /> : (
        <>
          {tab === 'compare' && <Comparisons ctl={ctl} currency={currency} />}
          {tab === 'categories' && <CategoryTrends ctl={ctl} currency={currency} />}
          {tab === 'merchants' && <Merchants ctl={ctl} currency={currency} />}
          {tab === 'patterns' && <Patterns ctl={ctl} currency={currency} />}
        </>
      )}
    </>
  )
}

type Props = { ctl: ReturnType<typeof useAnalyticsFilters>; currency: string }

function useAnalytics<T>(ctl: Props['ctl'], currency: string, name: string, extra: Record<string, string | number> = {}) {
  const qs = ctl.query({ currency, ...extra })
  return useQuery({ queryKey: ['analytics', name, qs], queryFn: () => api<T>(`/analytics/${name}?${qs}`) })
}

function Change({ pct, invert = false }: { pct: string | null; invert?: boolean }) {
  if (pct === null) return <span className="text-muted">—</span>
  const n = Number(pct)
  const Icon = n > 0 ? ArrowUpRight : n < 0 ? ArrowDownRight : ArrowRight
  return (
    <span className={cn('tabular inline-flex items-center gap-0.5 font-medium', invert ? '' : 'text-ink')}>
      <Icon className="h-3.5 w-3.5 text-muted" />{n > 0 ? '+' : ''}{n.toFixed(1)}%
    </span>
  )
}

// ---------------------------------------------------------------- comparisons

function Comparisons({ ctl, currency }: Props) {
  const data = useAnalytics<ComparisonOut>(ctl, currency, 'comparison').data
  if (!data) return <PageSpinner />
  return (
    <div className="grid gap-5 lg:grid-cols-[1.3fr_1fr]">
      <ChartCard title={`${ctl.range.label}: ${formatMoney(data.current, currency)}`} subtitle="Net spending compared with earlier periods">
        {!ctl.range.month && <p className="mb-3 text-sm text-muted">Pick a single month to compare with last year and with 3, 6 and 12-month averages.</p>}
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-muted">
            <tr><th className="py-2 font-medium">Compared with</th><th className="py-2 text-right font-medium">Amount</th><th className="py-2 text-right font-medium">Difference</th><th className="py-2 text-right font-medium">Change</th></tr>
          </thead>
          <tbody className="divide-y divide-line">
            {data.rows.map((r) => (
              <tr key={r.label}>
                <td className="py-3">{r.label}</td>
                <td className="tabular py-3 text-right">{r.amount !== null ? formatMoney(r.amount, currency) : <span className="text-muted">No data</span>}</td>
                <td className="tabular py-3 text-right">{r.difference !== null ? formatMoney(r.difference, currency) : '—'}</td>
                <td className="py-3 text-right"><Change pct={r.change_pct} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </ChartCard>
      <ChartCard title="Highlights" subtitle="Plain observations from your data">
        {data.highlights.length === 0 ? <Empty>Not enough data for highlights yet.</Empty> : (
          <ul className="space-y-3">
            {data.highlights.map((h) => (
              <li key={h} className="flex gap-3 rounded-xl bg-tile-lavender p-3.5 text-sm">
                <Lightbulb className="mt-0.5 h-4 w-4 shrink-0 text-brand-500" />{h}
              </li>
            ))}
          </ul>
        )}
      </ChartCard>
    </div>
  )
}

// ---------------------------------------------------------------- category trends

function CategoryTrends({ ctl, currency }: Props) {
  const [months, setMonths] = useState(6)
  const data = useAnalytics<CategoryTrend[]>(ctl, currency, 'category-trends', { months }).data
  const navigate = useNavigate()
  const color = useSeriesColor()
  if (!data) return <PageSpinner />
  return (
    <ChartCard title="Category trends" subtitle={`Monthly net spending per category, ${months} months to ${ctl.range.label}`}
      action={
        <select aria-label="Months" className="input h-8 w-auto py-0 text-sm" value={months} onChange={(e) => setMonths(Number(e.target.value))}>
          {[3, 6, 12, 24].map((m) => <option key={m} value={m}>{m} months</option>)}
        </select>
      }>
      {data.length === 0 ? <Empty /> : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[820px] text-sm">
            <thead className="text-left text-xs text-muted">
              <tr>
                <th className="py-2 font-medium">Category</th><th className="py-2 font-medium">Trend</th>
                <th className="py-2 text-right font-medium">Total</th><th className="py-2 text-right font-medium">Share</th>
                <th className="py-2 text-right font-medium">Monthly avg.</th><th className="py-2 text-right font-medium">Highest</th>
                <th className="py-2 text-right font-medium">Lowest</th><th className="py-2 text-right font-medium">Direction</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {data.map((t) => (
                <tr key={t.name} className={cn(t.category_id && 'cursor-pointer hover:bg-canvas/60')}
                  onClick={() => t.category_id && navigate(`/analytics?${new URLSearchParams({ category_id: t.category_id, preset: 'last_12' })}`)}>
                  <td className="py-2.5"><span className="flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-full" style={{ background: color(t.color) }} />{t.name}</span></td>
                  <td className="py-1"><Sparkline values={t.series.map((s) => Number(s.amount))} color={t.color} /></td>
                  <td className="tabular py-2.5 text-right font-medium">{formatMoney(t.total, currency)}</td>
                  <td className="tabular py-2.5 text-right">{Number(t.share_pct).toFixed(1)}%</td>
                  <td className="tabular py-2.5 text-right">{formatMoney(t.average, currency)}</td>
                  <td className="py-2.5 text-right">{monthLabel(t.highest_month)}</td>
                  <td className="py-2.5 text-right">{monthLabel(t.lowest_month)}</td>
                  <td className="py-2.5 text-right">
                    <span className="inline-flex items-center gap-1">
                      {t.trend === 'up' ? <ArrowUpRight className="h-4 w-4" /> : t.trend === 'down' ? <ArrowDownRight className="h-4 w-4" /> : <ArrowRight className="h-4 w-4 text-muted" />}
                      {{ up: 'Rising', down: 'Falling', flat: 'Steady' }[t.trend]}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </ChartCard>
  )
}

// ---------------------------------------------------------------- merchants

function Merchants({ ctl, currency }: Props) {
  const data = useAnalytics<MerchantAnalytics>(ctl, currency, 'merchants', { limit: 10 }).data
  const [detail, setDetail] = useState<string | null>(null)
  if (!data) return <PageSpinner />
  const open = (id: string) => setDetail(id)
  const List = ({ rows, note }: { rows: MerchantAnalytics['new_merchants']; note: (m: MerchantAnalytics['new_merchants'][number]) => string }) =>
    rows.length === 0 ? <Empty>None in this view.</Empty> : (
      <ul className="divide-y divide-line">
        {rows.map((m) => (
          <li key={m.merchant_id ?? m.name}>
            <button onClick={() => m.merchant_id && open(m.merchant_id)} className="flex w-full items-center justify-between gap-3 py-2.5 text-left text-sm hover:text-brand-500">
              <span className="truncate font-medium">{m.name}</span>
              <span className="shrink-0 text-xs text-muted">{note(m)}</span>
            </button>
          </li>
        ))}
      </ul>
    )
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <ChartCard title="Highest spending" table={{ columns: ['Merchant', 'Amount', 'Visits'], rows: data.top_by_spend.map((m) => [m.name, formatMoney(m.amount, currency), m.count]) }}>
        <HBars rows={merchantRows(data.top_by_spend)} currency={currency} color="#257de0" onSelect={open} />
      </ChartCard>
      <ChartCard title="Most frequent" subtitle="By number of transactions"
        table={{ columns: ['Merchant', 'Visits', 'Average'], rows: data.most_frequent.map((m) => [m.name, m.count, formatMoney(m.average, currency)]) }}>
        <HBars rows={data.most_frequent.map((m) => ({ key: m.merchant_id ?? m.name, label: m.name, amount: String(m.count), sub: `avg ${formatMoney(m.average, currency)}` }))}
          currency={currency} color="#00b894" onSelect={open} valueLabel="visits" />
      </ChartCard>
      <ChartCard title="New merchants" subtitle="First time you've paid them">
        <List rows={data.new_merchants} note={(m) => `${formatMoney(m.amount, currency)} · first ${formatDate(m.first_seen, false)}`} />
      </ChartCard>
      <ChartCard title="Gone quiet" subtitle="Paid regularly in the 3 months before, but not in this period">
        <List rows={data.inactive_merchants} note={(m) => `${m.count}× before · last ${formatDate(m.last_seen, false)}`} />
      </ChartCard>
      {detail && <MerchantDetail merchantId={detail} month={ctl.range.month ? `${ctl.range.month}-01` : undefined} currency={currency} onClose={() => setDetail(null)} />}
    </div>
  )
}

// ---------------------------------------------------------------- patterns

function Patterns({ ctl, currency }: Props) {
  const data = useAnalytics<PatternsOut>(ctl, currency, 'patterns').data
  const color = useSeriesColor()
  if (!data) return <PageSpinner />
  const weekendNames = data.weekend_days.map((d) => data.by_weekday[d].label).join('–')
  const points = data.by_weekday.map((w) => ({ ...w, v: Number(w.average_per_day), weekend: data.weekend_days.includes(w.weekday) }))
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <ChartCard title="Weekdays vs weekend" subtitle={`Weekend = ${weekendNames}, based on your time zone`}
        table={{ columns: ['Day', 'Total', 'Average per day'], rows: data.by_weekday.map((w) => [w.label, formatMoney(w.amount, currency), formatMoney(w.average_per_day, currency)]) }}>
        <div className="mb-4 grid grid-cols-2 gap-3">
          <div className="rounded-xl bg-canvas p-3.5">
            <p className="text-xs text-muted">Weekday average</p>
            <p className="tabular text-lg font-semibold">{formatMoney(data.weekday_daily_average, currency)}<span className="text-xs font-normal text-muted"> /day</span></p>
          </div>
          <div className="rounded-xl bg-canvas p-3.5">
            <p className="text-xs text-muted">Weekend average</p>
            <p className="tabular text-lg font-semibold">{formatMoney(data.weekend_daily_average, currency)}<span className="text-xs font-normal text-muted"> /day</span></p>
          </div>
        </div>
        <div className="h-[180px]">
          <ResponsiveContainer>
            <BarChart data={points} margin={{ left: 0, right: 4, top: 4 }}>
              <CartesianGrid vertical={false} stroke="rgb(var(--line))" />
              <XAxis dataKey="label" axisLine={false} tickLine={false} tick={{ fill: 'rgb(var(--muted))', fontSize: 12 }} />
              <YAxis width={52} axisLine={false} tickLine={false} tick={{ fill: 'rgb(var(--muted))', fontSize: 12 }}
                tickFormatter={(v) => new Intl.NumberFormat(undefined, { notation: 'compact' }).format(v)} />
              <Tooltip cursor={{ fill: 'rgba(127,127,127,0.06)' }} formatter={(v) => [formatMoney(Number(v), currency), 'average per day']} />
              <Bar dataKey="v" radius={[4, 4, 0, 0]} isAnimationActive={false}>
                {points.map((p) => <Cell key={p.weekday} fill={p.weekend ? color('#6a4ce2') : NEUTRAL} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
        <p className="mt-2 flex gap-4 text-xs text-muted">
          <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: NEUTRAL }} />Weekday</span>
          <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: color('#6a4ce2') }} />Weekend</span>
        </p>
      </ChartCard>
      <ChartCard title="Large purchases" subtitle={data.large_threshold ? `Single purchases of ${formatMoney(data.large_threshold, currency)} or more (3× a typical purchase)` : undefined}>
        {data.large_purchases.length === 0 ? <Empty>No unusually large purchases.</Empty> : (
          <ul className="divide-y divide-line">
            {data.large_purchases.map((t) => (
              <li key={t.id} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                <span className="min-w-0"><span className="block truncate font-medium">{t.merchant_name ?? t.description}</span><span className="text-xs text-muted">{formatDate(t.date)}</span></span>
                <span className="tabular font-semibold">{formatMoney(t.amount, currency)}</span>
              </li>
            ))}
          </ul>
        )}
      </ChartCard>
      <ChartCard title="Frequent small purchases" subtitle={data.small_threshold ? `3 or more purchases under ${formatMoney(data.small_threshold, currency)} at the same place` : undefined}>
        {data.frequent_small.length === 0 ? <Empty>No repeated small purchases.</Empty> : (
          <ul className="divide-y divide-line">
            {data.frequent_small.map((m) => (
              <li key={m.merchant_id ?? m.name} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                <span className="truncate font-medium">{m.name}</span>
                <span className="tabular text-muted">{m.count}× · {formatMoney(m.amount, currency)} total</span>
              </li>
            ))}
          </ul>
        )}
      </ChartCard>
      <ChartCard title="What changed" subtitle="Biggest moves by category vs the previous period">
        {data.biggest_increases.length + data.biggest_decreases.length === 0 ? <Empty>Nothing to compare yet.</Empty> : (
          <ul className="divide-y divide-line">
            {[...data.biggest_increases, ...data.biggest_decreases].map((c) => (
              <li key={c.name} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                <span className="flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-full" style={{ background: color(c.color) }} />{c.name}</span>
                <span className="tabular flex items-center gap-3 text-muted">
                  {formatMoney(c.previous_amount, currency)} → <span className="text-ink">{formatMoney(c.amount, currency)}</span>
                  <Change pct={c.change_pct} />
                </span>
              </li>
            ))}
          </ul>
        )}
        <p className="mt-3 text-xs text-muted">See <Link className="text-brand-500 hover:underline" to="/transactions">Transactions</Link> for details.</p>
      </ChartCard>
    </div>
  )
}
