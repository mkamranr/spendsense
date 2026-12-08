import { useMutation, useQuery } from '@tanstack/react-query'
import { Lightbulb, RefreshCw, Sparkles } from 'lucide-react'
import { useEffect, useState } from 'react'
import { CategoryDonut, ChartCard } from '../components/charts'
import { FilterBar } from '../components/FilterBar'
import { Button } from '../components/ui'
import { api } from '../lib/api'
import { useAnalyticsFilters } from '../lib/filters'
import { formatMoney } from '../lib/format'
import { useSeriesColor } from '../lib/theme'
import type { AIInsights, AIPreview, CategorySpend, ComparisonOut, Overview } from '../types'

/** Design screen 4 ("Insights" tab). Works without AI; AI adds a written summary. */
export function InsightsPanel({ onOpenAI }: { onOpenAI: () => void }) {
  const ctl = useAnalyticsFilters()
  const q = ctl.query()
  const overview = useQuery({ queryKey: ['overview', q], queryFn: () => api<Overview>(`/analytics/overview?${q}`) })
  const currency = overview.data?.currency ?? 'USD'
  const qc = ctl.query(overview.data ? { currency } : {})
  const categories = useQuery({ queryKey: ['analytics', 'categories', qc], queryFn: () => api<CategorySpend[]>(`/analytics/categories?${qc}`), enabled: !!overview.data })
  const comparison = useQuery({ queryKey: ['analytics', 'comparison', qc], queryFn: () => api<ComparisonOut>(`/analytics/comparison?${qc}`), enabled: !!overview.data })
  const gate = useQuery({ queryKey: ['ai', 'preview', qc], queryFn: () => api<AIPreview>(`/ai/preview?${qc}`), enabled: !!overview.data })
  const color = useSeriesColor()
  const [ai, setAi] = useState<AIInsights | null>(null)
  const [aiError, setAiError] = useState<string | null>(null)
  const generate = useMutation({
    mutationFn: (refresh: boolean) => api<AIInsights>(`/ai/insights?${qc}${refresh ? '&refresh=true' : ''}`, { method: 'POST' }),
    onSuccess: (r) => { setAi(r); setAiError(null) },
    onError: (e) => setAiError(e.message),
  })
  useEffect(() => { setAi(null); setAiError(null) }, [qc])

  const top = (categories.data ?? []).filter((c) => Number(c.amount) > 0).slice(0, 3)
  const allowed = gate.data?.insights.decision.allowed
  return (
    <>
      <FilterBar ctl={ctl} currencies={overview.data?.currencies ?? []} />
      <h2 className="mb-3 flex items-center gap-2 text-lg font-semibold"><Lightbulb className="h-5 w-5 text-amber-500" /> Key Insights</h2>
      {top.length === 0 ? (
        <div className="card p-6 text-sm text-muted">No spending in {ctl.range.label} yet.</div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-3">
          {top.map((c) => (
            <div key={c.name} className="card p-5">
              <span className="mb-3 block h-2.5 w-8 rounded-full" style={{ background: color(c.color) }} aria-hidden />
              <p className="font-semibold">{c.name}</p>
              <p className="mt-1 text-sm text-muted">{Number(c.percentage).toFixed(0)}% of your spending</p>
              <p className="tabular text-sm text-muted">({formatMoney(c.amount, currency)})</p>
              {c.change_pct !== null && <p className="mt-2 text-xs text-muted">{Number(c.change_pct) > 0 ? '+' : ''}{c.change_pct}% vs previous period</p>}
            </div>
          ))}
        </div>
      )}

      <div className="mt-5 grid gap-5 lg:grid-cols-[1.2fr_1fr]">
        <ChartCard title="Spending by Category">
          <CategoryDonut data={categories.data ?? []} total={overview.data?.net_spend ?? '0'} currency={currency} />
        </ChartCard>

        <section className="card flex flex-col bg-tile-lavender p-6">
          <h2 className="flex items-center gap-2 font-semibold"><Sparkles className="h-4 w-4 text-brand-500" /> {ai ? 'AI summary' : 'Observations'}</h2>
          {ai ? (
            <>
              <p className="mt-3 text-sm leading-relaxed">{ai.summary}</p>
              <ul className="mt-3 space-y-2">
                {ai.observations.map((o) => (
                  <li key={o.title + o.detail} className="rounded-lg bg-surface/80 px-3 py-2 text-sm"><span className="font-medium">{o.title}.</span> {o.detail}</li>
                ))}
              </ul>
              <p className="mt-auto pt-4 text-xs text-muted">
                Written by {ai.model} ({ai.provider}) from your totals only{ai.cached ? ', saved earlier' : ''}. Descriptive, not financial advice; check figures against the charts.
              </p>
              <Button variant="secondary" size="sm" className="mt-3 self-start" loading={generate.isPending} onClick={() => generate.mutate(true)}>
                <RefreshCw className="h-3.5 w-3.5" /> Regenerate
              </Button>
            </>
          ) : (
            <>
              {(comparison.data?.highlights ?? []).length ? (
                <ul className="mt-3 space-y-2">
                  {comparison.data!.highlights.map((h) => <li key={h} className="rounded-lg bg-surface/80 px-3 py-2 text-sm">{h}</li>)}
                </ul>
              ) : <p className="mt-3 text-sm text-muted">Not enough data for observations yet.</p>}
              <div className="mt-auto pt-5">
                {allowed ? (
                  <Button size="sm" loading={generate.isPending} onClick={() => generate.mutate(false)} disabled={top.length === 0}>
                    <Sparkles className="h-3.5 w-3.5" /> Write an AI summary
                  </Button>
                ) : (
                  <p className="text-sm text-muted">
                    {gate.data?.insights.decision.reason ?? 'AI insights are off.'}{' '}
                    <button onClick={onOpenAI} className="font-medium text-brand-500 hover:underline">Open LLM Settings</button>
                  </p>
                )}
                {aiError && <p className="mt-2 text-sm text-red-600">{aiError}</p>}
              </div>
            </>
          )}
        </section>
      </div>
    </>
  )
}
