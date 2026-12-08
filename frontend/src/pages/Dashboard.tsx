import { useQuery } from '@tanstack/react-query'
import { ArrowDown, ArrowUp, Check, FileClock, Receipt, Tag, TrendingUp, Upload, Wallet } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { CategoryComparison, CategoryDonut, ChartCard, DailyBars, HBars, TrendChart, cardRows, merchantRows } from '../components/charts'
import { FilterBar } from '../components/FilterBar'
import { PageHeader } from '../components/layout/AppLayout'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useAnalyticsFilters } from '../lib/filters'
import { cn, formatDate, formatMoney, greeting } from '../lib/format'
import { useCards } from '../lib/queries'
import type { CardSpend, CategorySpend, DailyOut, MerchantAnalytics, MonthSpend, Overview, Statement } from '../types'

export function DashboardPage() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const ctl = useAnalyticsFilters()
  const { range, query, transactionsLink } = ctl
  const [months, setMonths] = useState(6)
  const q = query()

  const overview = useQuery({ queryKey: ['overview', q], queryFn: () => api<Overview>(`/analytics/overview?${q}`) })
  const o = overview.data
  const currency = o?.currency ?? user?.default_currency ?? 'USD'
  const get = <T,>(name: string, extra: Record<string, string | number> = {}) => {
    const qs = query({ ...extra, ...(o ? { currency } : {}) })
    return { queryKey: ['analytics', name, qs], queryFn: () => api<T>(`/analytics/${name}?${qs}`), enabled: !!o }
  }
  const categories = useQuery(get<CategorySpend[]>('categories'))
  const monthly = useQuery(get<MonthSpend[]>('monthly', { months }))
  const merchants = useQuery(get<MerchantAnalytics>('merchants', { limit: 10 }))
  const daily = useQuery(get<DailyOut>('daily'))
  const cards = useQuery(get<CardSpend[]>('cards'))
  const statements = useQuery({ queryKey: ['statements'], queryFn: () => api<Statement[]>('/statements') })
  const cardList = useCards()

  const today = new Date()
  const end = new Date(range.to)
  const start = new Date(range.from)
  const elapsedEnd = end > today ? today : end
  const days = Math.max(1, Math.round((elapsedEnd.getTime() - start.getTime()) / 86400000) + 1)
  const top = categories.data?.find((c) => Number(c.amount) > 0)
  const change = o?.change_pct !== null && o?.change_pct !== undefined ? Number(o.change_pct) : null
  const prevLabel = o ? (range.month ? new Date(o.previous_period.start).toLocaleDateString(undefined, { month: 'short' }) : 'previous period') : ''
  const firstName = user?.full_name.split(' ')[0] ?? ''
  const showOnboarding = o && !o.has_data && !(statements.data ?? []).some((s) => s.processing_status === 'completed')

  return (
    <>
      <PageHeader title={`${greeting()}, ${firstName}!`} subtitle={`Here's a summary of your spending for ${range.label}.`} />
      <FilterBar ctl={ctl} currencies={o?.currencies ?? []} />

      {o && o.pending_review_count > 0 && (
        <Link to="/upload" className="mb-5 flex items-center gap-3 rounded-2xl border border-amber-200 bg-amber-50 px-5 py-3.5 text-sm text-amber-900 hover:border-amber-300 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200">
          <FileClock className="h-5 w-5 shrink-0" />
          <span className="flex-1">{o.pending_review_count} statement{o.pending_review_count === 1 ? ' is' : 's are'} waiting for review before {o.pending_review_count === 1 ? 'its' : 'their'} transactions count here.</span>
          <span className="font-medium">Review</span>
        </Link>
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatTile tone="lavender" icon={<Wallet className="h-5 w-5" />} iconTone="text-brand-500" label="Total Spent"
          value={o ? formatMoney(o.net_spend, currency) : '—'}
          foot={change !== null ? (
            <span className="inline-flex items-center gap-1">
              {change > 0 ? <ArrowUp className="h-3.5 w-3.5" /> : <ArrowDown className="h-3.5 w-3.5" />}
              <span className="font-medium text-ink">{Math.abs(change).toFixed(1)}%</span> vs {prevLabel}
            </span>
          ) : o?.has_data ? `Nothing to compare with in ${prevLabel}` : 'No imported transactions'} />
        <StatTile tone="mint" icon={<TrendingUp className="h-5 w-5" />} iconTone="text-emerald-600" label="Avg. Daily Spend"
          value={o ? formatMoney(Number(o.net_spend) / days, currency) : '—'} foot={`Over ${days} day${days === 1 ? '' : 's'}`} />
        <StatTile tone="peach" icon={<Tag className="h-5 w-5" />} iconTone="text-orange-500" label="Top Category" small={!!top}
          value={top ? top.name : '—'} foot={top ? `${Number(top.percentage).toFixed(0)}% of total` : 'Appears once spending is imported'} />
        <StatTile tone="sky" icon={<Receipt className="h-5 w-5" />} iconTone="text-sky-600" label="Largest Transaction"
          value={o?.largest_transaction ? formatMoney(o.largest_transaction.amount, currency) : '—'}
          foot={o?.largest_transaction ? `${o.largest_transaction.merchant_name ?? o.largest_transaction.description} · ${formatDate(o.largest_transaction.date, false)}` : 'None yet'} />
      </div>

      {o && (
        <dl className="card mt-4 grid grid-cols-2 divide-line px-2 py-3 sm:grid-cols-3 lg:grid-cols-6 lg:divide-x">
          <MiniStat label={range.month ? `Last month (${prevLabel})` : 'Previous period'} value={formatMoney(o.previous_net_spend, currency)} />
          <MiniStat label="Transactions" value={String(o.transaction_count)} />
          <MiniStat label="Avg. transaction" value={o.average_transaction ? formatMoney(o.average_transaction, currency) : '—'} />
          <MiniStat label="Refunds" value={formatMoney(o.refunds, currency)} />
          <MiniStat label="Active cards" value={String(o.active_card_count)} />
          <MiniStat label="Uncategorized" value={String(o.uncategorized_count)}
            link={o.uncategorized_count ? transactionsLink({ uncategorized: 'true' }) : undefined} />
        </dl>
      )}

      {showOnboarding ? (
        <div className="mt-5"><GettingStarted hasCards={(cardList.data?.length ?? 0) > 0} /></div>
      ) : (
        <>
          <div className="mt-5 grid grid-cols-1 gap-5 lg:grid-cols-2">
            <ChartCard title="Spending by Category" subtitle="Select a category to see its transactions"
              table={{ columns: ['Category', 'Amount', 'Share'], rows: (categories.data ?? []).map((c) => [c.name, formatMoney(c.amount, currency), `${c.percentage}%`]) }}>
              <CategoryDonut data={categories.data ?? []} total={o?.net_spend ?? '0'} currency={currency}
                onSelect={(c) => navigate(transactionsLink(c.category_id ? { category_id: c.category_id } : { uncategorized: 'true' }))} />
            </ChartCard>
            <ChartCard title="Spending Trend" subtitle="Net spending per month"
              action={<Segmented value={months} options={[3, 6, 12, 24]} onChange={setMonths} suffix="M" label="Months shown" />}
              table={{ columns: ['Month', 'Net spend', 'Transactions'], rows: (monthly.data ?? []).map((m) => [m.month, formatMoney(m.amount, currency), m.count]) }}>
              <TrendChart data={monthly.data ?? []} currency={currency} onSelect={(m) => ctl.set({ preset: 'month', month: m, date_from: '', date_to: '' })} />
            </ChartCard>
          </div>
          <div className="mt-5 grid grid-cols-1 gap-5 lg:grid-cols-2">
            <ChartCard title="Top Merchants" subtitle="Where most of the money went"
              table={{ columns: ['Merchant', 'Amount', 'Transactions'], rows: (merchants.data?.top_by_spend ?? []).map((m) => [m.name, formatMoney(m.amount, currency), m.count]) }}>
              <HBars rows={merchantRows(merchants.data?.top_by_spend ?? [])} currency={currency} color="#257de0"
                onSelect={(id) => navigate(transactionsLink({ merchant_id: id }))} />
            </ChartCard>
            <ChartCard title="Daily Spending" subtitle="Select a day to see its transactions"
              table={{ columns: ['Day', 'Net', 'Transactions'], rows: (daily.data?.days ?? []).filter((d) => d.count).map((d) => [d.date, formatMoney(d.amount, currency), d.count]) }}>
              {daily.data && <DailyBars data={daily.data} currency={currency} onSelect={(d) => navigate(transactionsLink({ date_from: d, date_to: d }))} />}
            </ChartCard>
          </div>
          <div className="mt-5 grid grid-cols-1 gap-5 lg:grid-cols-[1.4fr_1fr]">
            <ChartCard title="Category Comparison" subtitle={o ? `${range.label} vs ${range.month ? new Date(o.previous_period.start).toLocaleDateString(undefined, { month: 'long' }) : 'the previous period'}` : undefined}
              table={{ columns: ['Category', 'This period', 'Previous', 'Change'], rows: (categories.data ?? []).map((c) => [c.name, formatMoney(c.amount, currency), formatMoney(c.previous_amount, currency), c.change_pct ? `${c.change_pct}%` : '—']) }}>
              <CategoryComparison data={categories.data ?? []} currency={currency} labels={['This period', 'Previous']} />
            </ChartCard>
            <ChartCard title="Spending by Card"
              table={{ columns: ['Card', 'Amount', 'Share'], rows: (cards.data ?? []).map((c) => [c.name, formatMoney(c.amount, currency), `${c.percentage}%`]) }}>
              <HBars rows={cardRows(cards.data ?? [])} currency={currency} color="#257de0"
                onSelect={(id) => id !== 'none' && ctl.set({ card_id: id })} />
            </ChartCard>
          </div>
        </>
      )}
    </>
  )
}

function Segmented<T extends number | string>({ value, options, onChange, suffix = '', label }: { value: T; options: T[]; onChange: (v: T) => void; suffix?: string; label: string }) {
  return (
    <div className="inline-flex rounded-lg border border-line p-0.5" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button key={String(o)} role="radio" aria-checked={o === value} onClick={() => onChange(o)}
          className={cn('h-7 min-w-9 rounded-md px-2 text-xs font-medium', o === value ? 'bg-brand-500 text-white' : 'text-muted hover:text-ink')}>
          {o}{suffix}
        </button>
      ))}
    </div>
  )
}

const TONES = {
  lavender: 'bg-tile-lavender border-brand-100 dark:border-transparent',
  mint: 'bg-tile-mint border-emerald-100 dark:border-transparent',
  peach: 'bg-tile-peach border-orange-100 dark:border-transparent',
  sky: 'bg-tile-sky border-sky-100 dark:border-transparent',
}

function StatTile({ tone, icon, iconTone, label, value, foot, small }: {
  tone: keyof typeof TONES; icon: ReactNode; iconTone: string; label: string; value: string; foot?: ReactNode; small?: boolean
}) {
  return (
    <div className={cn('min-w-0 rounded-2xl border p-5', TONES[tone])}>
      <div className={cn('mb-4 grid h-9 w-9 place-items-center rounded-lg bg-surface/80 shadow-sm', iconTone)}>{icon}</div>
      <p className="text-[14px] text-ink/80">{label}</p>
      <p className={cn('tabular mt-1 truncate font-bold tracking-tight', small ? 'text-[22px] leading-[39px]' : 'text-[26px]')} title={value}>{value}</p>
      {foot && <p className="mt-1 truncate text-[13px] text-muted">{foot}</p>}
    </div>
  )
}

function MiniStat({ label, value, link }: { label: string; value: string; link?: string }) {
  const body = (
    <>
      <dt className="truncate text-xs text-muted">{label}</dt>
      <dd className="tabular mt-0.5 truncate text-[15px] font-semibold">{value}</dd>
    </>
  )
  return link ? <Link to={link} className="block rounded-lg px-4 py-1.5 hover:bg-canvas">{body}</Link> : <div className="px-4 py-1.5">{body}</div>
}

function GettingStarted({ hasCards }: { hasCards: boolean }) {
  const steps = [
    { done: true, title: 'Create your account', body: 'Default categories are ready for you.' },
    { done: hasCards, title: 'Add a credit card', body: 'Only the last four digits — never the full number.', to: '/cards', cta: 'Add card' },
    { done: false, title: 'Import your first statement', body: 'PDF (even scanned), CSV or Excel. You review every row first.', to: '/upload', cta: 'Upload' },
  ]
  return (
    <section className="card p-6">
      <h2 className="text-[17px] font-semibold">Get started</h2>
      <ol className="mt-4 grid gap-3 md:grid-cols-3">
        {steps.map((s) => (
          <li key={s.title} className="flex items-center gap-4 rounded-xl border border-line p-4">
            <span className={cn('grid h-8 w-8 shrink-0 place-items-center rounded-full text-sm', s.done ? 'bg-emerald-500 text-white' : 'border-2 border-dashed border-line text-muted')}>
              {s.done ? <Check className="h-4 w-4" /> : <Upload className="h-3.5 w-3.5" />}
            </span>
            <div className="min-w-0 flex-1">
              <p className={cn('text-sm font-semibold', s.done && 'text-muted line-through decoration-1')}>{s.title}</p>
              <p className="text-[13px] text-muted">{s.body}</p>
            </div>
            {!s.done && s.to && <Link to={s.to} className="text-sm font-medium text-brand-500 hover:underline">{s.cta}</Link>}
          </li>
        ))}
      </ol>
    </section>
  )
}
