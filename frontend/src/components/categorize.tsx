import { BookOpenCheck, Brain, Hand, Sparkles, Store, Type as TypeIcon } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { cn } from '../lib/format'
import { useCategoryIndex } from '../lib/queries'
import type { CategorizationSource, CategoryScope, Transaction } from '../types'
import { Button, Modal } from './ui'

export const SOURCE_LABELS: Record<CategorizationSource, { label: string; icon: typeof Store }> = {
  manual: { label: 'Set by you', icon: Hand },
  user_rule: { label: 'Your rule', icon: BookOpenCheck },
  learned: { label: 'Learned from you', icon: Brain },
  merchant: { label: 'Known merchant', icon: Store },
  keyword: { label: 'Keyword match', icon: TypeIcon },
  llm: { label: 'AI suggestion', icon: Sparkles },
}

export function confidenceLevel(c: string | null): { label: 'High' | 'Medium' | 'Low'; tone: string } | null {
  if (c === null) return null
  const n = Number(c)
  if (n >= 0.85) return { label: 'High', tone: 'text-emerald-700 bg-emerald-50 border-emerald-200 dark:bg-emerald-500/10 dark:text-emerald-300 dark:border-emerald-500/30' }
  if (n >= 0.6) return { label: 'Medium', tone: 'text-amber-700 bg-amber-50 border-amber-200 dark:bg-amber-500/10 dark:text-amber-300 dark:border-amber-500/30' }
  return { label: 'Low', tone: 'text-red-700 bg-red-50 border-red-200 dark:bg-red-500/10 dark:text-red-300 dark:border-red-500/30' }
}

/** Design's "Suggested Category" cell: the engine's pick, where it came from, and how sure it is. */
export function SuggestedCategory({ t }: { t: Transaction }) {
  const { index } = useCategoryIndex()
  if (t.transaction_type === 'payment') return <span className="text-xs text-muted">Not spending</span>
  if (!t.suggested_category_id || !t.suggestion_source) return <span className="text-sm text-muted">No suggestion</span>
  const cat = index.get(t.suggested_category_id)
  const src = SOURCE_LABELS[t.suggestion_source]
  const level = confidenceLevel(t.suggestion_confidence)
  const Icon = src.icon
  return (
    <div className="min-w-0">
      <p className="flex items-center gap-1.5 truncate text-sm font-medium">
        <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: cat?.color }} />
        <span className="truncate">{cat?.name ?? '—'}</span>
      </p>
      <p className="mt-0.5 flex items-center gap-1.5 text-xs text-muted" title={t.suggestion_reason ?? undefined}>
        <Icon className="h-3 w-3" /> {src.label}
        {level && <span className={cn('rounded-full border px-1.5 text-[10px] font-semibold', level.tone)}>{level.label}</span>}
      </p>
      {t.suggestion_source === 'llm' && t.suggestion_reason && (
        <p className="mt-0.5 truncate text-[11px] italic text-muted" title={t.suggestion_reason}>“{t.suggestion_reason}”</p>
      )}
    </div>
  )
}

/** When the user picks a new category, ask how far the change should reach (spec §8.4). */
export function useCategoryChange(apply: (t: Transaction, categoryId: string | null, scope: CategoryScope) => Promise<unknown> | void) {
  const [pending, setPending] = useState<{ t: Transaction; categoryId: string } | null>(null)
  const [scope, setScope] = useState<CategoryScope>('this')
  const [busy, setBusy] = useState(false)
  const { index } = useCategoryIndex()

  const request = (t: Transaction, categoryId: string | null) => {
    if (!categoryId || !t.merchant_id) return apply(t, categoryId, 'this')
    setScope('this')
    setPending({ t, categoryId })
  }

  const confirm = async () => {
    if (!pending) return
    setBusy(true)
    try {
      await apply(pending.t, pending.categoryId, scope)
    } finally {
      setBusy(false)
      setPending(null)
    }
  }

  const merchant = pending?.t.merchant_name ?? 'this merchant'
  const category = pending ? index.get(pending.categoryId)?.name : ''
  const options: { value: CategoryScope; title: string; body: ReactNode }[] = [
    { value: 'this', title: 'Only this transaction', body: 'Nothing else changes.' },
    { value: 'merchant_future', title: `All future transactions from ${merchant}`, body: <>Creates a rule. Rows from {merchant} still waiting for review are updated too; imported ones stay as they are.</> },
    { value: 'merchant_all', title: `All ${merchant} transactions`, body: 'Creates the same rule and also updates every transaction you already imported.' },
  ]

  const dialog = (
    <Modal open={!!pending} title={`Move to ${category}`} onClose={() => setPending(null)}
      footer={<><Button variant="secondary" onClick={() => setPending(null)}>Cancel</Button><Button loading={busy} onClick={confirm}>Apply</Button></>}>
      <fieldset className="space-y-2.5">
        <legend className="mb-3 text-sm text-muted">Apply this change to:</legend>
        {options.map((o) => (
          <label key={o.value} className={cn('flex cursor-pointer gap-3 rounded-xl border p-3.5 transition-colors', scope === o.value ? 'border-brand-500 bg-brand-50/60 dark:bg-brand-500/10' : 'border-line hover:border-brand-200')}>
            <input type="radio" name="scope" className="mt-1 h-4 w-4 accent-brand-500" checked={scope === o.value} onChange={() => setScope(o.value)} />
            <span>
              <span className="block text-sm font-medium">{o.title}</span>
              <span className="block text-[13px] text-muted">{o.body}</span>
            </span>
          </label>
        ))}
      </fieldset>
    </Modal>
  )
  return { request, dialog }
}
