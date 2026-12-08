import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BookOpenCheck, Pencil, Plus, RefreshCw, Trash2 } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { CategorySelect } from '../components/inputs'
import { Badge, Button, EmptyState, Field, Modal, PageSpinner } from '../components/ui'
import { api, ApiError } from '../lib/api'
import { cn, formatMoney } from '../lib/format'
import { useCategoryIndex } from '../lib/queries'
import { MATCH_TYPES, type MatchType, type Merchant, type Rule, type Transaction } from '../types'

const MATCH_LABELS: Record<MatchType, string> = {
  contains: 'Description contains', starts_with: 'Description starts with', ends_with: 'Description ends with',
  exact: 'Description is exactly', regex: 'Description matches regex', merchant: 'Merchant is', country: 'Merchant country is',
}

export function RulesPanel() {
  const qc = useQueryClient()
  const { index } = useCategoryIndex()
  const rules = useQuery({ queryKey: ['rules'], queryFn: () => api<Rule[]>('/rules') })
  const [editing, setEditing] = useState<Rule | 'new' | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const refresh = () => ['rules', 'transactions', 'overview', 'analytics', 'merchants', 'statement-preview'].forEach((k) => qc.invalidateQueries({ queryKey: [k] }))
  const rerun = useMutation({
    mutationFn: () => api<{ changed: number }>('/categorization/recategorize', { method: 'POST' }),
    onSuccess: (r) => { refresh(); setNotice(`Rules re-run. ${r.changed} transaction${r.changed === 1 ? '' : 's'} changed category; ones you set by hand were left alone.`) },
  })
  const toggle = useMutation({
    mutationFn: (r: Rule) => api(`/rules/${r.id}`, { method: 'PUT', json: { is_active: !r.is_active } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['rules'] }),
  })
  const remove = useMutation({
    mutationFn: (r: Rule) => api(`/rules/${r.id}`, { method: 'DELETE' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['rules'] }),
  })

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-2xl text-sm text-muted">
          Rules run before the built-in merchant database, lowest priority number first. Rules you create by correcting a transaction appear here too. A category you set by hand on a transaction always wins.
        </p>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={() => rerun.mutate()} loading={rerun.isPending}><RefreshCw className="h-4 w-4" /> Re-run on existing</Button>
          <Button onClick={() => setEditing('new')}><Plus className="h-4 w-4" /> New rule</Button>
        </div>
      </div>
      {notice && (
        <div role="status" className="mb-4 flex items-center justify-between rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300">
          {notice}<button onClick={() => setNotice(null)} className="font-medium">Dismiss</button>
        </div>
      )}
      {rules.isLoading ? <PageSpinner /> : !rules.data?.length ? (
        <div className="card">
          <EmptyState icon={<BookOpenCheck className="h-6 w-6" />} title="No rules yet"
            body="Create one here, or correct a transaction's category and choose “all future transactions”." />
        </div>
      ) : (
        <div className="card divide-y divide-line">
          {rules.data.map((r) => {
            const cat = index.get(r.category_id)
            return (
              <div key={r.id} className={cn('group flex flex-wrap items-center gap-3 px-5 py-3.5', !r.is_active && 'opacity-55')}>
                <span className="tabular w-10 text-xs text-muted" title="Priority">#{r.priority}</span>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">{r.rule_name}</p>
                  <p className="truncate text-[13px] text-muted">If {r.description}</p>
                </div>
                <span className="flex items-center gap-1.5 text-sm">
                  <span className="text-muted">→</span>
                  <span className="h-2.5 w-2.5 rounded-full" style={{ background: cat?.color }} />
                  {cat?.name ?? 'Deleted category'}
                </span>
                <span className="w-28 text-right text-xs text-muted">{r.match_count} transaction{r.match_count === 1 ? '' : 's'}</span>
                {r.source === 'correction' && <Badge>From a correction</Badge>}
                <label className="flex items-center gap-1.5 text-xs text-muted">
                  <input type="checkbox" className="h-4 w-4 accent-brand-500" checked={r.is_active} onChange={() => toggle.mutate(r)} aria-label="Active" /> Active
                </label>
                <button onClick={() => setEditing(r)} aria-label="Edit rule" className="grid h-8 w-8 place-items-center rounded-lg text-muted hover:bg-canvas hover:text-ink"><Pencil className="h-4 w-4" /></button>
                <button onClick={() => remove.mutate(r)} aria-label="Delete rule" className="grid h-8 w-8 place-items-center rounded-lg text-muted hover:bg-canvas hover:text-red-600"><Trash2 className="h-4 w-4" /></button>
              </div>
            )
          })}
        </div>
      )}
      {editing && <RuleForm rule={editing === 'new' ? null : editing} onClose={() => setEditing(null)} onSaved={refresh} />}
    </>
  )
}

function RuleForm({ rule, onClose, onSaved }: { rule: Rule | null; onClose: () => void; onSaved: () => void }) {
  const [form, setForm] = useState({
    rule_name: rule?.rule_name ?? '',
    match_type: (rule?.match_type ?? 'contains') as MatchType,
    match_value: rule?.match_value ?? '',
    merchant_id: rule?.merchant_id ?? '',
    min_amount: rule?.min_amount ? String(Number(rule.min_amount)) : '',
    max_amount: rule?.max_amount ? String(Number(rule.max_amount)) : '',
    category_id: rule?.category_id ?? '',
    priority: rule?.priority ?? 100,
  })
  const [error, setError] = useState<string | null>(null)
  const merchants = useQuery({ queryKey: ['merchants', ''], queryFn: () => api<Merchant[]>('/merchants'), enabled: form.match_type === 'merchant' })

  const condition = {
    match_type: form.match_type,
    match_value: form.match_type === 'merchant' ? null : form.match_value,
    merchant_id: form.match_type === 'merchant' ? form.merchant_id || null : null,
    min_amount: form.min_amount || null,
    max_amount: form.max_amount || null,
  }
  const [preview, setPreview] = useState<{ count: number; samples: Transaction[] } | { error: string } | null>(null)
  const conditionKey = JSON.stringify(condition)
  useEffect(() => {
    const ready = condition.match_type === 'merchant' ? !!condition.merchant_id : !!condition.match_value?.trim()
    if (!ready) { setPreview(null); return }
    const t = setTimeout(() => {
      api<{ count: number; samples: Transaction[] }>('/rules/test', { method: 'POST', json: condition })
        .then(setPreview).catch((e: Error) => setPreview({ error: e.message }))
    }, 350)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conditionKey])

  const save = useMutation({
    mutationFn: () => {
      const json = { ...condition, rule_name: form.rule_name || null, category_id: form.category_id, priority: Number(form.priority) }
      return rule ? api(`/rules/${rule.id}`, { method: 'PUT', json }) : api('/rules', { method: 'POST', json })
    },
    onSuccess: () => { onSaved(); onClose() },
    onError: (e) => setError(e instanceof ApiError && e.code === 'validation_error' ? 'Check the highlighted values.' : e.message),
  })
  const submit = (e: FormEvent) => { e.preventDefault(); setError(null); save.mutate() }
  const set = <K extends keyof typeof form>(k: K, v: (typeof form)[K]) => setForm((f) => ({ ...f, [k]: v }))

  return (
    <Modal open wide title={rule ? 'Edit rule' : 'New rule'} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="rule-form" loading={save.isPending} disabled={!form.category_id}>Save rule</Button></>}>
      <form id="rule-form" onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
        <Field label="When">
          {(id) => (
            <select id={id} className="input" value={form.match_type} onChange={(e) => set('match_type', e.target.value as MatchType)}>
              {MATCH_TYPES.map((m) => <option key={m} value={m}>{MATCH_LABELS[m]}</option>)}
            </select>
          )}
        </Field>
        {form.match_type === 'merchant' ? (
          <Field label="Merchant">
            {(id) => (
              <select id={id} className="input" value={form.merchant_id} onChange={(e) => set('merchant_id', e.target.value)}>
                <option value="">Choose a merchant…</option>
                {(merchants.data ?? []).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
              </select>
            )}
          </Field>
        ) : (
          <Field label={form.match_type === 'country' ? 'Country code' : form.match_type === 'regex' ? 'Pattern' : 'Text'}
            hint={form.match_type === 'country' ? 'Two letters, e.g. AE or PK' : form.match_type === 'regex' ? 'Case-insensitive, max 200 characters' : 'Not case-sensitive. Also checked against the merchant name.'}>
            {(id) => <input id={id} className={cn('input', form.match_type === 'regex' && 'font-mono')} value={form.match_value} onChange={(e) => set('match_value', e.target.value)} />}
          </Field>
        )}
        <Field label="Amount at least" hint="Optional">
          {(id) => <input id={id} className="input" inputMode="decimal" value={form.min_amount} onChange={(e) => set('min_amount', e.target.value.replace(/[^0-9.]/g, ''))} />}
        </Field>
        <Field label="Amount at most" hint="Optional">
          {(id) => <input id={id} className="input" inputMode="decimal" value={form.max_amount} onChange={(e) => set('max_amount', e.target.value.replace(/[^0-9.]/g, ''))} />}
        </Field>
        <Field label="Then categorize as">
          {(id) => <CategorySelect id={id} value={form.category_id || null} placeholder="Choose a category…" onChange={(v) => set('category_id', v ?? '')} />}
        </Field>
        <Field label="Priority" hint="Lower numbers run first (1–999)">
          {(id) => <input id={id} type="number" min={1} max={999} className="input" value={form.priority} onChange={(e) => set('priority', Number(e.target.value))} />}
        </Field>
        <div className="sm:col-span-2">
          <Field label="Rule name" hint="Optional">
            {(id) => <input id={id} className="input" maxLength={120} value={form.rule_name} onChange={(e) => set('rule_name', e.target.value)} />}
          </Field>
        </div>
      </form>
      <div className="mt-5 rounded-xl border border-line bg-canvas/60 p-4 text-sm">
        {!preview ? <p className="text-muted">Fill in the condition to see which of your transactions it matches.</p>
          : 'error' in preview ? <p className="text-red-600">{preview.error}</p>
          : (
            <>
              <p className="font-medium">Matches {preview.count} of your transactions</p>
              <ul className="mt-2 space-y-1">
                {preview.samples.map((t) => (
                  <li key={t.id} className="flex justify-between gap-3 text-[13px] text-muted">
                    <span className="truncate">{t.original_description}</span>
                    <span className="tabular shrink-0">{t.amount ? formatMoney(t.amount, t.currency) : ''}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
      </div>
      {error && <p className="mt-3 text-sm text-red-600">{error}</p>}
    </Modal>
  )
}
