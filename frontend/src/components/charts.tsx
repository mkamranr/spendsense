import { Table2, TriangleAlert } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import {
  Bar, BarChart, CartesianGrid, Cell, Line, LineChart, Pie, PieChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { cn, formatMoney } from '../lib/format'
import { NEUTRAL, STATUS, useIsDark, useSeriesColor } from '../lib/theme'
import type { CardSpend, CategorySpend, DailyOut, MerchantSpend, MonthSpend } from '../types'

const AXIS = { fill: 'rgb(var(--muted))', fontSize: 12 }
const GRID = 'rgb(var(--line))'
const compact = (v: number) => new Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 1 }).format(v)
const monthShort = (ym: string) => { const [y, m] = ym.split('-').map(Number); return new Date(y, m - 1, 1).toLocaleDateString(undefined, { month: 'short' }) }
const monthLong = (ym: string) => { const [y, m] = ym.split('-').map(Number); return new Date(y, m - 1, 1).toLocaleDateString(undefined, { month: 'long', year: 'numeric' }) }

/** Card wrapper with a table view of the same numbers (accessibility; values never hover-only). */
export function ChartCard({ title, subtitle, action, table, children, className }: {
  title: string; subtitle?: ReactNode; action?: ReactNode; className?: string
  table?: { columns: string[]; rows: (string | number)[][] }; children: ReactNode
}) {
  const [asTable, setAsTable] = useState(false)
  return (
    <section className={cn('card flex flex-col p-6', className)}>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="text-[17px] font-semibold">{title}</h2>
          {subtitle && <p className="mt-0.5 text-[13px] text-muted">{subtitle}</p>}
        </div>
        <div className="flex items-center gap-2">
          {action}
          {table && (
            <button onClick={() => setAsTable((t) => !t)} aria-pressed={asTable} title="Show as table" aria-label={`Show ${title} as table`}
              className={cn('grid h-8 w-8 place-items-center rounded-lg border border-line text-muted hover:text-ink', asTable && 'bg-canvas text-ink')}>
              <Table2 className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>
      {asTable && table ? (
        <div className="max-h-[320px] overflow-auto">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-surface text-left text-xs text-muted">
              <tr>{table.columns.map((c, i) => <th key={c} className={cn('py-1.5 font-medium', i > 0 && 'text-right')}>{c}</th>)}</tr>
            </thead>
            <tbody className="divide-y divide-line">
              {table.rows.map((r, i) => (
                <tr key={i}>{r.map((v, j) => <td key={j} className={cn('py-1.5', j > 0 && 'tabular text-right')}>{v}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : children}
    </section>
  )
}

function TooltipBox({ title, rows }: { title: string; rows: { label: string; value: string; color?: string; dash?: boolean }[] }) {
  return (
    <div className="rounded-lg border border-line bg-surface px-3 py-2 text-sm shadow-card">
      <p className="mb-1 text-xs text-muted">{title}</p>
      {rows.map((r) => (
        <p key={r.label} className="flex items-center gap-2">
          {r.color && <span className="h-0.5 w-3 rounded" style={{ background: r.color, opacity: r.dash ? 0.6 : 1 }} />}
          <span className="tabular font-semibold">{r.value}</span>
          <span className="text-muted">{r.label}</span>
        </p>
      ))}
    </div>
  )
}

export function Empty({ children = 'No spending in this view.' }: { children?: ReactNode }) {
  return <div className="grid h-[220px] place-items-center text-sm text-muted">{children}</div>
}

// ---------------------------------------------------------------- trend

export function TrendChart({ data, currency, onSelect }: { data: MonthSpend[]; currency: string; onSelect?: (month: string) => void }) {
  const color = useSeriesColor()('#257de0')
  const points = data.map((d) => ({ ...d, v: Number(d.amount) }))
  if (!points.some((p) => p.v !== 0)) return <Empty>Your month-by-month trend appears after your first import.</Empty>
  return (
    <div className="h-[230px]">
      <ResponsiveContainer>
        <LineChart data={points} margin={{ left: 0, right: 12, top: 8 }} onClick={(e) => e?.activeLabel && onSelect?.(String(e.activeLabel))}>
          <CartesianGrid vertical={false} stroke={GRID} />
          <XAxis dataKey="month" tickFormatter={monthShort} axisLine={false} tickLine={false} tick={AXIS} interval="preserveStartEnd" padding={{ left: 12, right: 12 }} />
          <YAxis width={56} axisLine={false} tickLine={false} tick={AXIS} tickFormatter={compact} />
          <Tooltip cursor={{ stroke: GRID }} content={({ active, payload }) => active && payload?.[0] ? (
            <TooltipBox title={monthLong(String(payload[0].payload.month))} rows={[
              { label: 'net spend', value: formatMoney(payload[0].payload.amount, currency), color },
              { label: 'transactions', value: String(payload[0].payload.count) },
            ]} />
          ) : null} />
          <Line dataKey="v" stroke={color} strokeWidth={2} dot={{ r: 4, fill: color, stroke: 'rgb(var(--surface))', strokeWidth: 2 }}
            activeDot={{ r: 6, stroke: 'rgb(var(--surface))', strokeWidth: 2 }} isAnimationActive={false} cursor={onSelect ? 'pointer' : undefined} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}

// ---------------------------------------------------------------- donut

export function CategoryDonut({ data, total, currency, onSelect }: {
  data: CategorySpend[]; total: string; currency: string; onSelect?: (c: CategorySpend) => void
}) {
  const color = useSeriesColor()
  const slices = data.filter((d) => Number(d.amount) > 0)
  // A 9th+ slice is never a generated hue: fold the tail into "Others".
  const head = slices.slice(0, 7)
  const tail = slices.slice(7)
  const legend: CategorySpend[] = tail.length
    ? [...head, { category_id: null, name: 'Others', color: NEUTRAL, parent_name: null, amount: String(tail.reduce((s, r) => s + Number(r.amount), 0)),
        previous_amount: '0', change_pct: null, percentage: String(tail.reduce((s, r) => s + Number(r.percentage), 0)), count: tail.reduce((s, r) => s + r.count, 0) }]
    : head
  if (!legend.length) return <Empty>Import a statement to see where your money goes.</Empty>
  return (
    <div className="flex flex-col items-center gap-6 sm:flex-row">
      <div className="relative h-[200px] w-[200px] shrink-0">
        <ResponsiveContainer>
          <PieChart>
            <Pie data={legend.map((l) => ({ ...l, v: Number(l.amount) }))} dataKey="v" nameKey="name" innerRadius={64} outerRadius={92}
              stroke="rgb(var(--surface))" strokeWidth={2} isAnimationActive={false}
              onClick={(_, i) => legend[i].name !== 'Others' && onSelect?.(legend[i])} cursor={onSelect ? 'pointer' : undefined}>
              {legend.map((l) => <Cell key={l.name} fill={color(l.color)} />)}
            </Pie>
            <Tooltip content={({ active, payload }) => active && payload?.[0] ? (
              <TooltipBox title={String(payload[0].name)} rows={[
                { label: `· ${Number(payload[0].payload.percentage).toFixed(1)}%`, value: formatMoney(payload[0].payload.amount, currency), color: color(payload[0].payload.color) },
              ]} />
            ) : null} />
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 grid place-items-center text-center">
          <div>
            <p className="tabular text-[17px] font-bold">{formatMoney(total, currency)}</p>
            <p className="text-xs text-muted">Total</p>
          </div>
        </div>
      </div>
      <ul className="w-full space-y-1">
        {legend.map((c) => (
          <li key={c.name}>
            <button disabled={!onSelect || c.name === 'Others'} onClick={() => onSelect?.(c)}
              className="flex w-full items-center gap-3 rounded-md px-1.5 py-1 text-left text-[14px] enabled:hover:bg-canvas">
              <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: color(c.color) }} />
              <span className="flex-1 truncate">{c.name}</span>
              <span className="tabular text-muted">{formatMoney(c.amount, currency)}</span>
              <span className="tabular w-12 text-right font-medium">{Number(c.percentage).toFixed(1)}%</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

// ---------------------------------------------------------------- horizontal bars

export function HBars({ rows, currency, color, onSelect, valueLabel = 'spent' }: {
  rows: { key: string; label: string; amount: string; sub?: string; color?: string }[]
  currency: string; color: string; onSelect?: (key: string) => void; valueLabel?: string
}) {
  const step = useSeriesColor()
  if (!rows.length) return <Empty />
  const max = Math.max(...rows.map((r) => Math.abs(Number(r.amount))), 1)
  return (
    <ul className="space-y-2.5">
      {rows.map((r) => (
        <li key={r.key}>
          <button disabled={!onSelect} onClick={() => onSelect?.(r.key)} className="group w-full text-left" title={`${r.label}: ${formatMoney(r.amount, currency)} ${valueLabel}`}>
            <div className="mb-1 flex items-baseline justify-between gap-3 text-[13px]">
              <span className="truncate font-medium group-enabled:group-hover:text-brand-500">{r.label}{r.sub && <span className="ml-1.5 font-normal text-muted">{r.sub}</span>}</span>
              <span className="tabular shrink-0">{formatMoney(r.amount, currency)}</span>
            </div>
            <div className="h-2 rounded-full bg-canvas">
              <div className="h-2 rounded-full" style={{ width: `${Math.max(2, (Math.max(0, Number(r.amount)) / max) * 100)}%`, background: step(r.color ?? color) }} />
            </div>
          </button>
        </li>
      ))}
    </ul>
  )
}

export function merchantRows(data: MerchantSpend[]) {
  return data.map((m) => ({ key: m.merchant_id ?? m.name, label: m.name, amount: m.amount, sub: `${m.count}×` }))
}

export function cardRows(data: CardSpend[]) {
  return data.map((c) => ({ key: c.card_id ?? 'none', label: c.name, amount: c.amount, sub: c.last_four ? `••${c.last_four} · ${Number(c.percentage).toFixed(0)}%` : `${Number(c.percentage).toFixed(0)}%` }))
}

// ---------------------------------------------------------------- daily

export function DailyBars({ data, currency, onSelect }: { data: DailyOut; currency: string; onSelect?: (day: string) => void }) {
  const color = useSeriesColor()('#257de0')
  const dark = useIsDark()
  const points = data.days.map((d) => ({ ...d, v: Number(d.amount) }))
  const unusual = points.filter((p) => p.unusual)
  if (!points.some((p) => p.v !== 0)) return <Empty />
  const dayLabel = (iso: string) => { const [y, m, d] = iso.split('-').map(Number); return new Date(y, m - 1, d).toLocaleDateString(undefined, { day: 'numeric', month: 'short' }) }
  return (
    <>
      <div className="h-[210px]">
        <ResponsiveContainer>
          <BarChart data={points} margin={{ left: 0, right: 4, top: 8 }} barCategoryGap={2}
            onClick={(e) => e?.activeLabel && onSelect?.(String(e.activeLabel))}>
            <CartesianGrid vertical={false} stroke={GRID} />
            <XAxis dataKey="date" tickFormatter={(d) => String(Number(String(d).slice(8)))} axisLine={false} tickLine={false} tick={AXIS} interval="preserveStartEnd" minTickGap={12} />
            <YAxis width={52} axisLine={false} tickLine={false} tick={AXIS} tickFormatter={compact} />
            <ReferenceLine y={0} stroke={GRID} />
            <Tooltip cursor={{ fill: dark ? 'rgba(255,255,255,0.04)' : 'rgba(0,0,0,0.04)' }} content={({ active, payload }) => active && payload?.[0] ? (
              <TooltipBox title={dayLabel(String(payload[0].payload.date))} rows={[
                { label: payload[0].payload.unusual ? 'net · unusually high' : 'net', value: formatMoney(payload[0].payload.amount, currency) },
                { label: 'transactions', value: String(payload[0].payload.count) },
              ]} />
            ) : null} />
            <Bar dataKey="v" radius={[3, 3, 0, 0]} isAnimationActive={false} cursor={onSelect ? 'pointer' : undefined}>
              {points.map((p) => <Cell key={p.date} fill={p.unusual ? STATUS.serious : color} />)}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
        <span>Average day {formatMoney(data.average, currency)}</span>
        {unusual.length > 0 ? (
          <span className="inline-flex items-center gap-1.5">
            <TriangleAlert className="h-3.5 w-3.5" style={{ color: STATUS.serious }} />
            <span className="h-2 w-2 rounded-sm" style={{ background: STATUS.serious }} />
            Unusually high: {unusual.map((u) => `${dayLabel(u.date)} (${formatMoney(u.amount, currency)})`).join(', ')}
          </span>
        ) : data.threshold && <span>No unusually high days</span>}
      </div>
    </>
  )
}

// ---------------------------------------------------------------- current vs previous

export function CategoryComparison({ data, currency, labels }: { data: CategorySpend[]; currency: string; labels: [string, string] }) {
  const current = useSeriesColor()('#257de0')
  const rows = data.filter((d) => Number(d.amount) > 0 || Number(d.previous_amount) > 0).slice(0, 7)
  if (!rows.length) return <Empty />
  const points = rows.map((r) => ({ name: r.name, cur: Math.max(0, Number(r.amount)), prev: Math.max(0, Number(r.previous_amount)), change: r.change_pct, raw: r }))
  return (
    <>
      <div className="mb-3 flex gap-4 text-xs text-muted" aria-hidden>
        <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: current }} />{labels[0]}</span>
        <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: NEUTRAL }} />{labels[1]}</span>
      </div>
      <div style={{ height: Math.max(180, points.length * 44) }}>
        <ResponsiveContainer>
          <BarChart data={points} layout="vertical" margin={{ left: 0, right: 16 }} barGap={2} barCategoryGap="28%">
            <CartesianGrid horizontal={false} stroke={GRID} />
            <XAxis type="number" axisLine={false} tickLine={false} tick={AXIS} tickFormatter={compact} />
            <YAxis type="category" dataKey="name" width={130} axisLine={false} tickLine={false} tick={{ ...AXIS, fill: 'rgb(var(--ink))' }} />
            <Tooltip cursor={{ fill: 'rgba(127,127,127,0.06)' }} content={({ active, payload }) => active && payload?.[0] ? (
              <TooltipBox title={String(payload[0].payload.name)} rows={[
                { label: labels[0], value: formatMoney(payload[0].payload.raw.amount, currency), color: current },
                { label: labels[1], value: formatMoney(payload[0].payload.raw.previous_amount, currency), color: NEUTRAL },
                ...(payload[0].payload.change !== null ? [{ label: 'change', value: `${Number(payload[0].payload.change) > 0 ? '+' : ''}${payload[0].payload.change}%` }] : []),
              ]} />
            ) : null} />
            <Bar dataKey="cur" name={labels[0]} fill={current} radius={[0, 4, 4, 0]} isAnimationActive={false} />
            <Bar dataKey="prev" name={labels[1]} fill={NEUTRAL} radius={[0, 4, 4, 0]} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </>
  )
}

export function Sparkline({ values, color }: { values: number[]; color: string }) {
  const c = useSeriesColor()(color)
  return (
    <div className="h-8 w-28" aria-hidden>
      <ResponsiveContainer>
        <LineChart data={values.map((v, i) => ({ i, v }))} margin={{ top: 4, bottom: 4, left: 2, right: 2 }}>
          <Line dataKey="v" stroke={c} strokeWidth={1.75} dot={false} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}
