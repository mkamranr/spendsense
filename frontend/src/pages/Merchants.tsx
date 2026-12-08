import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Merge, Pencil, Plus, Search, Store } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { CategorySelect } from '../components/inputs'
import { MerchantDetail } from '../components/MerchantDetail'
import { PageHeader } from '../components/layout/AppLayout'
import { Badge, Button, EmptyState, Field, Modal, PageSpinner } from '../components/ui'
import { api } from '../lib/api'
import { cn, formatDate } from '../lib/format'
import { useCategoryIndex } from '../lib/queries'
import type { Merchant } from '../types'

type Dialog = { kind: 'rename' | 'merge' | 'alias'; m: Merchant } | { kind: 'category'; m: Merchant; categoryId: string | null } | null

export function MerchantsPage() {
  const qc = useQueryClient()
  const { index } = useCategoryIndex()
  const [search, setSearch] = useState('')
  const [q, setQ] = useState('')
  const [dialog, setDialog] = useState<Dialog>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [detail, setDetail] = useState<string | null>(null)
  useEffect(() => {
    const t = setTimeout(() => setQ(search), 250)
    return () => clearTimeout(t)
  }, [search])

  const merchants = useQuery({
    queryKey: ['merchants', q],
    queryFn: () => api<Merchant[]>(`/merchants${q ? `?q=${encodeURIComponent(q)}` : ''}`),
  })
  const refresh = () => ['merchants', 'transactions', 'overview', 'analytics', 'rules', 'statement-preview'].forEach((k) => qc.invalidateQueries({ queryKey: [k] }))

  const list = merchants.data ?? []

  return (
    <>
      <PageHeader title="Merchants" subtitle="SpendSense recognises merchants across messy bank descriptions. Set a category once and it applies everywhere." />
      {notice && (
        <div role="status" className="mb-4 flex items-center justify-between rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300">
          {notice}<button onClick={() => setNotice(null)} className="font-medium">Dismiss</button>
        </div>
      )}
      <label className="relative mb-4 block max-w-md">
        <span className="sr-only">Search merchants</span>
        <Search className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-muted" />
        <input className="input pl-9" placeholder="Search merchants or bank descriptions" value={search} onChange={(e) => setSearch(e.target.value)} />
      </label>

      {merchants.isLoading ? <PageSpinner /> : list.length === 0 ? (
        <div className="card">
          <EmptyState icon={<Store className="h-6 w-6" />} title={q ? 'No merchants match' : 'No merchants yet'}
            body={q ? 'Try a different search.' : 'Merchants appear here as soon as you upload a statement.'} />
        </div>
      ) : (
        <div className="card overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[880px] text-left text-sm">
              <thead className="border-b border-line bg-canvas/60 text-[13px] font-semibold">
                <tr>
                  <th className="px-5 py-3">Merchant</th>
                  <th className="w-[110px] px-3 py-3 text-right">Transactions</th>
                  <th className="w-[130px] px-3 py-3">Last seen</th>
                  <th className="w-[180px] px-3 py-3">Default</th>
                  <th className="w-[230px] px-3 py-3">Your category</th>
                  <th className="w-[110px] px-3 py-3"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {list.map((m) => {
                  const def = m.default_category_id ? index.get(m.default_category_id) : null
                  return (
                    <tr key={m.id} className="group">
                      <td className="px-5 py-3">
                        <div className="flex items-center gap-2">
                          <button onClick={() => setDetail(m.id)} className="font-medium hover:text-brand-500 hover:underline">{m.name}</button>
                          {m.is_builtin ? <Badge tone="brand">Known</Badge> : <Badge>From your statements</Badge>}
                          {m.country && <span className="text-xs text-muted">{m.country}</span>}
                        </div>
                        <p className="mt-0.5 truncate text-xs text-muted" title={m.aliases.join(', ')}>
                          {m.builtin_name && m.builtin_name !== m.name && `${m.builtin_name} · `}
                          Matches: {m.aliases.slice(0, 3).join(', ')}{m.aliases.length > 3 && ` +${m.aliases.length - 3}`}
                        </p>
                      </td>
                      <td className="tabular px-3 py-3 text-right">{m.transaction_count}</td>
                      <td className="px-3 py-3 text-muted">{formatDate(m.last_seen)}</td>
                      <td className="px-3 py-3">
                        {def ? <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ background: def.color }} />{def.name}</span> : <span className="text-muted">—</span>}
                      </td>
                      <td className="px-3 py-2">
                        <CategorySelect aria-label={`Category for ${m.name}`} className={cn('h-9', m.rule_category_id && 'border-brand-200')}
                          value={m.rule_category_id} placeholder={def ? 'Use default' : 'Not set'}
                          onChange={(categoryId) => setDialog({ kind: 'category', m, categoryId })} />
                      </td>
                      <td className="px-3 py-3">
                        <div className="flex justify-end gap-0.5">
                          <IconBtn label="Rename" onClick={() => setDialog({ kind: 'rename', m })}><Pencil className="h-4 w-4" /></IconBtn>
                          <IconBtn label="Add a bank description" onClick={() => setDialog({ kind: 'alias', m })}><Plus className="h-4 w-4" /></IconBtn>
                          {!m.is_builtin && <IconBtn label="Merge into another merchant" onClick={() => setDialog({ kind: 'merge', m })}><Merge className="h-4 w-4" /></IconBtn>}
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {detail && <MerchantDetail merchantId={detail} onClose={() => setDetail(null)} />}
      {dialog?.kind === 'category' && <CategoryDialog m={dialog.m} categoryId={dialog.categoryId} onClose={() => setDialog(null)} onDone={(n) => { refresh(); setNotice(`${dialog.m.name} updated. ${n} transaction${n === 1 ? '' : 's'} recategorized.`) }} />}
      {dialog?.kind === 'rename' && <RenameDialog m={dialog.m} onClose={() => setDialog(null)} onDone={refresh} />}
      {dialog?.kind === 'alias' && <AliasDialog m={dialog.m} onClose={() => setDialog(null)} onDone={(n) => { refresh(); setNotice(`Alias saved. ${n} existing transaction${n === 1 ? '' : 's'} now belong to ${dialog.m.name}.`) }} />}
      {dialog?.kind === 'merge' && <MergeDialog m={dialog.m} options={list} onClose={() => setDialog(null)} onDone={refresh} />}
    </>
  )
}

function IconBtn({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button onClick={onClick} title={label} aria-label={label} className="grid h-8 w-8 place-items-center rounded-lg text-muted hover:bg-canvas hover:text-ink">
      {children}
    </button>
  )
}

function CategoryDialog({ m, categoryId, onClose, onDone }: { m: Merchant; categoryId: string | null; onClose: () => void; onDone: (n: number) => void }) {
  const { index } = useCategoryIndex()
  const [existing, setExisting] = useState(true)
  const save = useMutation({
    mutationFn: () => api<{ changed: number }>(`/merchants/${m.id}/category`, { method: 'PUT', json: { category_id: categoryId, apply_to_existing: existing } }),
    onSuccess: (r) => { onDone(r.changed); onClose() },
  })
  return (
    <Modal open title={categoryId ? `Always categorize ${m.name} as ${index.get(categoryId)?.name}?` : `Remove your category for ${m.name}?`} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={save.isPending} onClick={() => save.mutate()}>Save</Button></>}>
      <p className="text-sm text-muted">
        {categoryId ? 'This saves a rule that beats the built-in default. Transactions you categorized by hand are never changed.' : `${m.name} will go back to its default category.`}
      </p>
      <label className="mt-4 flex items-center gap-2 text-sm">
        <input type="checkbox" className="h-4 w-4 accent-brand-500" checked={existing} onChange={(e) => setExisting(e.target.checked)} />
        Also update transactions already imported
      </label>
      {save.error && <p className="mt-3 text-sm text-red-600">{save.error.message}</p>}
    </Modal>
  )
}

function RenameDialog({ m, onClose, onDone }: { m: Merchant; onClose: () => void; onDone: () => void }) {
  const [name, setName] = useState(m.name)
  const save = useMutation({
    mutationFn: () => api(`/merchants/${m.id}`, { method: 'PUT', json: { name: name.trim() || null } }),
    onSuccess: () => { onDone(); onClose() },
  })
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate() }
  return (
    <Modal open title="Rename merchant" onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="rename-form" loading={save.isPending}>Save</Button></>}>
      <form id="rename-form" onSubmit={submit}>
        <Field label="Name" hint={m.is_builtin ? `Only changes how it appears for you. Leave empty to use “${m.builtin_name}”.` : undefined}>
          {(id) => <input id={id} className="input" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} autoFocus />}
        </Field>
      </form>
    </Modal>
  )
}

function AliasDialog({ m, onClose, onDone }: { m: Merchant; onClose: () => void; onDone: (n: number) => void }) {
  const [alias, setAlias] = useState('')
  const [method, setMethod] = useState<'prefix' | 'contains'>('prefix')
  const save = useMutation({
    mutationFn: () => api<{ rematched: number }>('/merchants/aliases', { method: 'POST', json: { merchant_id: m.id, alias, matching_method: method } }),
    onSuccess: (r) => { onDone(r.rematched); onClose() },
  })
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate() }
  return (
    <Modal open title={`Teach another spelling for ${m.name}`} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="alias-form" loading={save.isPending} disabled={alias.trim().length < 2}>Save</Button></>}>
      <form id="alias-form" onSubmit={submit} className="space-y-4">
        <Field label="Bank description" error={save.error?.message} hint="As it appears on your statement, e.g. “AMZN MKTP”.">
          {(id) => <input id={id} className="input uppercase" maxLength={120} value={alias} onChange={(e) => setAlias(e.target.value)} autoFocus />}
        </Field>
        <Field label="Match when the description">
          {(id) => (
            <select id={id} className="input" value={method} onChange={(e) => setMethod(e.target.value as 'prefix' | 'contains')}>
              <option value="prefix">starts with this text</option>
              <option value="contains">contains this text anywhere</option>
            </select>
          )}
        </Field>
      </form>
    </Modal>
  )
}

function MergeDialog({ m, options, onClose, onDone }: { m: Merchant; options: Merchant[]; onClose: () => void; onDone: () => void }) {
  const choices = options.filter((o) => o.id !== m.id)
  const [target, setTarget] = useState(choices[0]?.id ?? '')
  const save = useMutation({
    mutationFn: () => api(`/merchants/${m.id}/merge`, { method: 'POST', json: { target_id: target } }),
    onSuccess: () => { onDone(); onClose() },
  })
  return (
    <Modal open title={`Merge “${m.name}”`} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={save.isPending} disabled={!target} onClick={() => save.mutate()}>Merge</Button></>}>
      <p className="mb-4 text-sm text-muted">Use this when two names are really the same shop. Its transactions and bank descriptions move to the merchant you pick.</p>
      <Field label="Merge into" error={save.error?.message}>
        {(id) => (
          <select id={id} className="input" value={target} onChange={(e) => setTarget(e.target.value)}>
            {choices.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        )}
      </Field>
    </Modal>
  )
}
