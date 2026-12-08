import { UnlockForm } from '../components/UnlockStatement'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ArrowLeft, CircleAlert, CircleCheck, Copy, FileText, Info, LoaderCircle, MoreHorizontal, RefreshCw, Scale, Trash2, TriangleAlert,
} from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { SuggestedCategory, useCategoryChange } from '../components/categorize'
import { CategorySelect, CurrencySelect } from '../components/inputs'
import { PageHeader } from '../components/layout/AppLayout'
import { Badge, Button, Modal, PageSpinner } from '../components/ui'
import { api, ApiError, openFile } from '../lib/api'
import { cn, formatDate, formatMoney, TYPE_LABELS } from '../lib/format'
import { useCards } from '../lib/queries'
import { TRANSACTION_TYPES, type CategoryScope, type Statement, type Transaction } from '../types'
import { StatusChip } from './Upload'

interface Preview {
  statement: Statement
  transactions: Transaction[]
}
const PROCESSING = new Set(['uploaded', 'queued', 'extracting', 'normalizing', 'categorizing'])
const PAGE = 25
type Filter = 'all' | 'attention' | 'excluded'

const needsAttention = (t: Transaction) => !t.is_excluded && t.issues.some((i) => i.severity !== 'info')
const blocking = (t: Transaction) => !t.is_excluded && t.issues.some((i) => i.severity === 'error')

export function ReviewPage() {
  const { id } = useParams<{ id: string }>()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const key = ['statement-preview', id]
  const preview = useQuery({
    queryKey: key,
    queryFn: () => api<Preview>(`/statements/${id}/preview`),
    refetchInterval: (q) => (q.state.data && PROCESSING.has(q.state.data.statement.processing_status) ? 1000 : false),
  })
  const [filter, setFilter] = useState<Filter>('all')
  const [page, setPage] = useState(1)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [menu, setMenu] = useState(false)
  const [notice, setNotice] = useState<{ tone: 'error' | 'success'; text: string } | null>(null)

  const st = preview.data?.statement
  const rows = useMemo(() => preview.data?.transactions ?? [], [preview.data])
  const editable = st?.processing_status === 'awaiting_review'

  const replaceRow = (row: Transaction) =>
    qc.setQueryData<Preview>(key, (old) => old && { ...old, transactions: old.transactions.map((t) => (t.id === row.id ? row : t)) })

  const categoryChange = useCategoryChange(async (t: Transaction, category_id: string | null, category_scope: CategoryScope) => {
    try {
      const row = await api<Transaction>(`/statements/${id}/transactions/${t.id}`, { method: 'PATCH', json: { category_id, category_scope } })
      replaceRow(row)
      if (category_scope !== 'this') {
        qc.invalidateQueries({ queryKey: key })
        qc.invalidateQueries({ queryKey: ['rules'] })
        setNotice({ tone: 'success', text: `Saved a rule: ${row.merchant_name} → future transactions will use this category.` })
      }
    } catch (e) {
      setNotice({ tone: 'error', text: (e as Error).message })
    }
  })

  const refreshAll = () => {
    qc.invalidateQueries({ queryKey: ['statements'] })
    qc.invalidateQueries({ queryKey: ['overview'] })
    qc.invalidateQueries({ queryKey: ['analytics'] })
    qc.invalidateQueries({ queryKey: ['transactions'] })
  }

  const approve = useMutation({
    mutationFn: () => api<{ imported: number; excluded: number }>(`/statements/${id}/approve`, { method: 'POST', json: {} }),
    onSuccess: (r) => {
      setNotice({ tone: 'success', text: `Imported ${r.imported} transaction${r.imported === 1 ? '' : 's'}${r.excluded ? `; ${r.excluded} excluded row${r.excluded === 1 ? '' : 's'} kept for reference` : ''}.` })
      qc.invalidateQueries({ queryKey: key })
      refreshAll()
    },
    onError: (e) => {
      // Blocked rows are already explained inline; jump to them instead of repeating the message.
      if (e instanceof ApiError && e.details) setFilter('attention')
      else setNotice({ tone: 'error', text: e.message })
    },
  })
  const updateStatement = useMutation({
    mutationFn: (json: Record<string, unknown>) => api<Statement>(`/statements/${id}`, { method: 'PATCH', json }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
  })
  const reprocess = useMutation({
    mutationFn: () => api(`/statements/${id}/reprocess`, { method: 'POST' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
    onError: (e) => setNotice({ tone: 'error', text: e.message }),
  })
  const discard = useMutation({
    mutationFn: () => api(`/statements/${id}/discard-file`, { method: 'POST' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
  })
  const remove = useMutation({
    mutationFn: () => api(`/statements/${id}`, { method: 'DELETE' }),
    onSuccess: () => {
      refreshAll()
      navigate('/upload')
    },
  })

  useEffect(() => { setPage(1) }, [filter])

  if (preview.isLoading) return <PageSpinner />
  if (preview.error || !st) return <p className="text-muted">This statement could not be found.</p>

  const counts = {
    all: rows.length,
    attention: rows.filter(needsAttention).length,
    excluded: rows.filter((r) => r.is_excluded).length,
  }
  const visible = rows.filter((r) => (filter === 'all' ? true : filter === 'attention' ? needsAttention(r) : r.is_excluded))
  const shown = visible.slice((page - 1) * PAGE, page * PAGE)
  const pages = Math.max(1, Math.ceil(visible.length / PAGE))
  const toImport = rows.filter((r) => !r.is_excluded && r.review_status === 'pending').length
  const blocked = rows.filter(blocking).length

  return (
    <>
      <Link to="/upload" className="mb-3 inline-flex items-center gap-1.5 text-sm text-muted hover:text-ink">
        <ArrowLeft className="h-4 w-4" /> Statements
      </Link>
      <PageHeader
        title="Review & Categorize Transactions"
        subtitle={editable ? 'Please review the suggested categories. You can edit them if needed.' : st.original_filename}
        actions={
          <div className="flex items-center gap-2">
            {editable && (
              <Button onClick={() => approve.mutate()} loading={approve.isPending} disabled={toImport === 0 && counts.excluded === 0}>
                {toImport === 0 ? 'Finish review' : `Import ${toImport} transaction${toImport === 1 ? '' : 's'}`}
              </Button>
            )}
            <div className="relative">
              <Button variant="secondary" className="w-10 px-0" aria-label="More actions" onClick={() => setMenu((m) => !m)}>
                <MoreHorizontal className="h-4 w-4 shrink-0" />
              </Button>
              {menu && (
                <div className="card absolute right-0 z-30 mt-2 w-60 p-1.5" onMouseLeave={() => setMenu(false)}>
                  {st.has_file && <MenuItem icon={FileText} label="View original file" onClick={() => openFile(`/statements/${id}/file`)} />}
                  {st.processing_status !== 'completed' && st.processing_status !== 'password_required' && st.has_file && !PROCESSING.has(st.processing_status) && (
                    <MenuItem icon={RefreshCw} label="Process again" onClick={() => reprocess.mutate()} />
                  )}
                  {st.has_file && st.processing_status === 'completed' && (
                    <MenuItem icon={Trash2} label="Delete original file, keep transactions" onClick={() => discard.mutate()} />
                  )}
                  <MenuItem icon={Trash2} danger label="Delete statement and its transactions" onClick={() => setConfirmDelete(true)} />
                </div>
              )}
            </div>
          </div>
        }
      />

      <StatementBar st={st} onUpdate={(json) => updateStatement.mutate(json)} onCurrency={(currency) => updateStatement.mutate({ currency }, { onSuccess: () => reprocess.mutate() })} />

      {notice && (
        <div role="status" className={cn('mt-4 flex items-start gap-2 rounded-xl border px-4 py-3 text-sm',
          notice.tone === 'error' ? 'border-red-200 bg-red-50 text-red-700 dark:border-red-500/30 dark:bg-red-500/10 dark:text-red-300'
            : 'border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300')}>
          {notice.tone === 'error' ? <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" /> : <CircleCheck className="mt-0.5 h-4 w-4 shrink-0" />}
          <span className="flex-1">{notice.text}{notice.tone === 'success' && <> <Link to="/transactions" className="font-medium underline">View transactions</Link></>}</span>
          <button onClick={() => setNotice(null)} className="font-medium">Dismiss</button>
        </div>
      )}

      {st.processing_status === 'password_required' ? (
        <div className="card mx-auto mt-5 max-w-xl p-6">
          <UnlockForm statement={st} onUnlocked={() => qc.invalidateQueries({ queryKey: key })} autoFocus />
        </div>
      ) : PROCESSING.has(st.processing_status) ? (
        <div className="card mt-5 p-8 text-center">
          <LoaderCircle className="mx-auto h-8 w-8 animate-spin text-brand-500" />
          <p className="mt-3 font-medium">Reading your statement…</p>
          <div className="mx-auto mt-4 h-2 max-w-sm overflow-hidden rounded-full bg-line">
            <div className="h-full rounded-full bg-brand-500 transition-all" style={{ width: `${Math.max(5, st.progress)}%` }} />
          </div>
          <p className="mt-2 text-xs text-muted">Scanned PDFs take longer because each page is read with OCR.</p>
        </div>
      ) : st.processing_status === 'failed' ? (
        <div className="card mt-5 p-8 text-center">
          <CircleAlert className="mx-auto h-8 w-8 text-red-500" />
          <p className="mt-3 font-medium">We couldn't read this statement</p>
          <p className="mx-auto mt-1 max-w-lg text-sm text-muted">{st.error_message}</p>
          <div className="mt-5 flex justify-center gap-2">
            {st.has_file && <Button variant="secondary" onClick={() => reprocess.mutate()} loading={reprocess.isPending}><RefreshCw className="h-4 w-4" /> Try again</Button>}
            <Button variant="ghost" onClick={() => setConfirmDelete(true)}>Delete</Button>
          </div>
        </div>
      ) : (
        <>
          {st.warnings.length > 0 && editable && (
            <ul className="mt-4 space-y-2">
              {st.warnings.map((w) => (
                <li key={w} className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200">
                  <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" /> {w}
                </li>
              ))}
            </ul>
          )}
          {editable && blocked > 0 && (
            <p className="mt-4 flex items-center gap-2 text-sm text-red-600">
              <CircleAlert className="h-4 w-4" /> {blocked === 1 ? '1 row needs' : `${blocked} rows need`} a date or amount before importing — fix or exclude {blocked === 1 ? 'it' : 'them'}.
            </p>
          )}

          <div className="mt-5 flex gap-1" role="tablist">
            {(['all', 'attention', 'excluded'] as const).map((f) => (
              <button key={f} role="tab" aria-selected={filter === f} onClick={() => setFilter(f)}
                className={cn('rounded-lg px-3 py-1.5 text-sm font-medium', filter === f ? 'bg-brand-50 text-brand-600 dark:bg-brand-500/15 dark:text-brand-200' : 'text-muted hover:text-ink')}>
                {{ all: 'All', attention: 'Needs attention', excluded: 'Excluded' }[f]} <span className="tabular opacity-70">{counts[f]}</span>
              </button>
            ))}
          </div>

          <div className="card mt-3 overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[1120px] text-left text-sm">
                <thead className="border-b border-line bg-canvas/60 text-[13px] font-semibold text-ink">
                  <tr>
                    <th className="w-12 px-4 py-3"><span className="sr-only">Include</span></th>
                    <th className="w-[140px] px-3 py-3">Date</th>
                    <th className="px-3 py-3">Description</th>
                    <th className="w-[150px] px-3 py-3 text-right">Amount</th>
                    <th className="w-[160px] px-3 py-3">Type</th>
                    <th className="w-[190px] px-3 py-3">Suggested Category</th>
                    <th className="w-[200px] px-3 py-3">Your Category</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {shown.map((t) => (
                    <ReviewRow key={t.id} t={t} statementId={st.id} editable={editable} onSaved={replaceRow} onCategory={categoryChange.request} onError={(m) => setNotice({ tone: 'error', text: m })} />
                  ))}
                  {shown.length === 0 && (
                    <tr><td colSpan={7} className="px-4 py-10 text-center text-sm text-muted">Nothing here.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
            <div className="flex items-center justify-between border-t border-line px-5 py-3 text-sm text-muted">
              <span>Showing {visible.length ? (page - 1) * PAGE + 1 : 0}–{Math.min(page * PAGE, visible.length)} of {visible.length} transactions</span>
              <div className="flex gap-1">
                {Array.from({ length: pages }, (_, i) => i + 1).map((p) => (
                  <button key={p} onClick={() => setPage(p)} aria-current={p === page}
                    className={cn('h-8 min-w-8 rounded-lg border px-2 text-sm', p === page ? 'border-brand-200 bg-brand-50 font-semibold text-brand-600 dark:bg-brand-500/15 dark:text-brand-200' : 'border-line hover:bg-canvas')}>
                    {p}
                  </button>
                ))}
              </div>
            </div>
          </div>
        </>
      )}

      {categoryChange.dialog}
      <Modal open={confirmDelete} title="Delete this statement?" onClose={() => setConfirmDelete(false)}
        footer={<><Button variant="secondary" onClick={() => setConfirmDelete(false)}>Cancel</Button><Button variant="danger" loading={remove.isPending} onClick={() => remove.mutate()}>Delete</Button></>}>
        <p className="text-sm text-muted">
          The file and all {rows.length} transactions extracted from it will be permanently removed{st.processing_status === 'completed' ? ', including imported ones' : ''}.
        </p>
      </Modal>
    </>
  )
}

function MenuItem({ icon: Icon, label, onClick, danger }: { icon: typeof Trash2; label: string; onClick: () => void; danger?: boolean }) {
  return (
    <button onClick={onClick} className={cn('flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm hover:bg-canvas', danger ? 'text-red-600' : 'text-ink')}>
      <Icon className="h-4 w-4 shrink-0" /> {label}
    </button>
  )
}

function StatementBar({ st, onUpdate, onCurrency }: { st: Statement; onUpdate: (json: Record<string, unknown>) => void; onCurrency: (c: string) => void }) {
  const cards = useCards()
  const editable = st.processing_status === 'awaiting_review'
  const recon = st.reconciliation?.status
  const conf = st.extraction_confidence ? Math.round(Number(st.extraction_confidence) * 100) : null
  return (
    <section className="card grid gap-x-6 gap-y-4 p-5 sm:grid-cols-2 lg:grid-cols-5">
      <Fact label="Status"><StatusChip s={st} /></Fact>
      <Fact label="Card">
        {editable ? (
          <select aria-label="Card" className="input h-9" value={st.credit_card_id ?? ''} onChange={(e) => onUpdate({ credit_card_id: e.target.value || null })}>
            <option value="">No card</option>
            {(cards.data ?? []).map((c) => <option key={c.id} value={c.id}>{`${c.nickname || c.card_name} •••• ${c.last_four_digits}`}</option>)}
          </select>
        ) : (
          <span>{cards.data?.find((c) => c.id === st.credit_card_id)?.card_name ?? '—'}</span>
        )}
      </Fact>
      <Fact label="Period" hint={st.period_source === 'inferred' ? 'From transaction dates' : st.period_source === 'user' ? 'Set by you' : undefined}>
        {formatDate(st.statement_start_date)} – {formatDate(st.statement_end_date)}
      </Fact>
      <Fact label="Currency" hint={{ user: 'Set by you', document: 'From the statement', card: "From the card", default: 'Your default — check this' }[st.currency_source ?? 'default']}>
        {editable ? (
          <CurrencySelect aria-label="Statement currency" className="h-9" value={st.currency ?? ''} onChange={onCurrency} />
        ) : (
          <span className="font-semibold">{st.currency ?? '—'}</span>
        )}
      </Fact>
      <Fact label="Extraction check" hint={st.detected_bank ? `Detected bank: ${st.detected_bank}` : undefined}>
        <span className="flex flex-wrap items-center gap-1.5">
          {recon === 'match' && <Badge tone="green"><Scale className="h-3 w-3" /> Totals match</Badge>}
          {recon === 'mismatch' && <Badge><TriangleAlert className="h-3 w-3 text-amber-500" /> Totals differ</Badge>}
          {recon === 'unavailable' && <Badge>No totals printed</Badge>}
          {conf !== null && <Badge tone={conf >= 85 ? 'green' : 'neutral'}>{conf}% confidence</Badge>}
          {st.used_ocr && <Badge>OCR</Badge>}
        </span>
      </Fact>
    </section>
  )
}

function Fact({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0 text-sm">
      <p className="mb-1 text-xs font-medium uppercase tracking-wide text-muted">{label}</p>
      <div className="truncate">{children}</div>
      {hint && <p className="mt-0.5 text-xs text-muted">{hint}</p>}
    </div>
  )
}

function ReviewRow({ t, statementId, editable, onSaved, onCategory, onError }: {
  t: Transaction; statementId: string; editable: boolean; onSaved: (t: Transaction) => void
  onCategory: (t: Transaction, categoryId: string | null) => void; onError: (m: string) => void
}) {
  const [desc, setDesc] = useState(t.normalized_description || t.original_description)
  const [amount, setAmount] = useState(t.amount ?? '')
  const [date, setDate] = useState(t.transaction_date ?? '')
  const saving = useRef(false)
  useEffect(() => {
    setDesc(t.normalized_description || t.original_description)
    setAmount(t.amount ?? '')
    setDate(t.transaction_date ?? '')
  }, [t])

  async function save(json: Record<string, unknown>) {
    if (saving.current) return
    saving.current = true
    try {
      onSaved(await api<Transaction>(`/statements/${statementId}/transactions/${t.id}`, { method: 'PATCH', json }))
    } catch (e) {
      onError((e as Error).message)
    } finally {
      saving.current = false
    }
  }

  const visibleIssues = t.issues.filter((i) => i.code !== 'ocr' && i.code !== 'year_inferred')
  const cellInput = 'w-full rounded-md border border-transparent bg-transparent px-2 py-1.5 hover:border-line focus:border-brand-400 focus:bg-surface focus:outline-none'

  return (
    <tr className={cn('align-top', t.is_excluded && 'bg-canvas/50 text-muted')}>
      <td className="px-4 py-3">
        <input type="checkbox" className="mt-1.5 h-4 w-4 accent-brand-500" checked={!t.is_excluded} disabled={!editable}
          aria-label={t.is_excluded ? 'Include in import' : 'Exclude from import'} onChange={(e) => save({ is_excluded: !e.target.checked })} />
      </td>
      <td className="px-2 py-2">
        {editable ? (
          <input type="date" aria-label="Date" className={cn(cellInput, 'tabular', !t.transaction_date && 'border-red-300')} value={date}
            onChange={(e) => setDate(e.target.value)} onBlur={() => date && date !== t.transaction_date && save({ transaction_date: date })} />
        ) : (
          <span className="block px-2 py-1.5">{formatDate(t.transaction_date)}</span>
        )}
      </td>
      <td className="px-2 py-2">
        {editable ? (
          <input aria-label="Description" className={cn(cellInput, 'font-medium')} value={desc} onChange={(e) => setDesc(e.target.value)}
            onBlur={() => desc.trim() && desc !== (t.normalized_description || t.original_description) && save({ description: desc })} />
        ) : (
          <span className="block px-2 py-1.5 font-medium">{desc}</span>
        )}
        <div className="flex flex-wrap items-center gap-1.5 px-2">
          {t.merchant_name && <span className="text-xs text-muted">{t.merchant_name}</span>}
          {t.original_currency && t.original_amount && (
            <span className="text-xs text-muted">{formatMoney(t.original_amount, t.original_currency)}{t.exchange_rate && ` @ ${Number(t.exchange_rate).toFixed(4)}`}</span>
          )}
          {t.is_duplicate && <Badge><Copy className="h-3 w-3" /> Duplicate</Badge>}
          {visibleIssues.map((i) => (
            <span key={i.code} title={i.message} className={cn('inline-flex items-center gap-1 text-xs', i.severity === 'error' ? 'text-red-600' : i.severity === 'warning' ? 'text-amber-600' : 'text-muted')}>
              {i.severity === 'info' ? <Info className="h-3 w-3" /> : <TriangleAlert className="h-3 w-3" />} {i.message}
            </span>
          ))}
        </div>
      </td>
      <td className="px-2 py-2 text-right">
        {editable ? (
          <div className="flex items-center justify-end gap-1">
            <span className={cn('text-sm', t.direction === 'credit' ? 'text-emerald-600' : 'text-muted')}>{t.direction === 'credit' ? '+' : '−'}</span>
            <input inputMode="decimal" aria-label="Amount" className={cn(cellInput, 'tabular w-28 text-right', !t.amount && 'border-red-300')} value={amount}
              onChange={(e) => setAmount(e.target.value.replace(/[^0-9.]/g, ''))} onBlur={() => amount && amount !== t.amount && save({ amount })} />
          </div>
        ) : (
          <span className={cn('tabular block py-1.5', t.direction === 'credit' && 'text-emerald-600', t.is_excluded && 'line-through')}>
            {t.amount ? formatMoney(t.amount, t.currency, { signed: t.direction }) : '—'}
          </span>
        )}
        {editable && <span className="block pr-2 text-xs text-muted">{t.currency}</span>}
      </td>
      <td className="px-2 py-2">
        <select aria-label="Type" disabled={!editable} className="input h-9" value={t.transaction_type}
          onChange={(e) => save({ transaction_type: e.target.value })}>
          {TRANSACTION_TYPES.map((tt) => <option key={tt} value={tt}>{TYPE_LABELS[tt]}</option>)}
        </select>
      </td>
      <td className="px-3 py-2.5"><SuggestedCategory t={t} /></td>
      <td className="px-3 py-2">
        <CategorySelect aria-label="Category" disabled={!editable} className={cn('h-9', t.is_manually_categorized && 'border-brand-200')} value={t.category_id}
          onChange={(category_id) => onCategory(t, category_id)} />
      </td>
    </tr>
  )
}
