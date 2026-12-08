import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronRight, CircleAlert, CircleCheck, CloudUpload, FileSpreadsheet, FileText, LoaderCircle, LockKeyhole, ShieldCheck, X } from 'lucide-react'
import { useEffect, useRef, useState, type DragEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { CurrencySelect } from '../components/inputs'
import { UnlockDialog } from '../components/UnlockStatement'
import { PageHeader } from '../components/layout/AppLayout'
import { Button, Field } from '../components/ui'
import { api, ApiError } from '../lib/api'
import { cn, formatBytes, formatDate } from '../lib/format'
import { useCards } from '../lib/queries'
import type { Statement } from '../types'
import { CardForm } from './CreditCards'

const ACCEPT = '.pdf,.csv,.xls,.xlsx'
const MAX = 10 * 1024 * 1024
const PROCESSING = new Set(['uploaded', 'queued', 'extracting', 'normalizing', 'categorizing'])

interface Pending {
  key: string
  name: string
  state: 'uploading' | 'error'
  message?: string
  existingId?: string
}

export function UploadPage() {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const cards = useCards()
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)
  const [cardId, setCardId] = useState('') // '' = detect the card from the statement
  const [currency, setCurrency] = useState('')
  const [showPeriod, setShowPeriod] = useState(false)
  const [period, setPeriod] = useState({ start: '', end: '' })
  const [pending, setPending] = useState<Pending[]>([])
  const [newCard, setNewCard] = useState(false)
  const [locked, setLocked] = useState<Statement[]>([]) // waiting for a password, in the order to ask

  const statements = useQuery({
    queryKey: ['statements'],
    queryFn: () => api<Statement[]>('/statements'),
    refetchInterval: (q) => (q.state.data?.some((s) => PROCESSING.has(s.processing_status)) ? 1200 : false),
  })

  const activeCards = (cards.data ?? []).filter((c) => c.is_active)
  const effectiveCard = cardId

  // Processing may add a card it found on a statement: refresh the card list when it's done.
  const settled = (statements.data ?? []).filter((s) => !PROCESSING.has(s.processing_status)).length
  useEffect(() => {
    qc.invalidateQueries({ queryKey: ['cards'] })
  }, [settled, qc])

  async function uploadFiles(files: FileList | File[]) {
    const list = Array.from(files)
    for (const file of list) {
      const key = `${file.name}-${file.size}-${Date.now()}`
      if (file.size > MAX) {
        setPending((p) => [...p, { key, name: file.name, state: 'error', message: 'Larger than the 10 MB limit.' }])
        continue
      }
      setPending((p) => [...p, { key, name: file.name, state: 'uploading' }])
      const body = new FormData()
      body.append('file', file)
      if (effectiveCard) body.append('credit_card_id', effectiveCard)
      if (currency) body.append('currency', currency)
      if (showPeriod && period.start && period.end) {
        body.append('period_start', period.start)
        body.append('period_end', period.end)
      }
      try {
        const st = await api<Statement>('/statements/upload', { method: 'POST', body })
        setPending((p) => p.filter((x) => x.key !== key))
        if (st.processing_status === 'password_required') setLocked((l) => [...l, st])
        qc.invalidateQueries({ queryKey: ['statements'] })
      } catch (err) {
        const e = err as ApiError
        const existingId = (e.details as { statement_id?: string } | undefined)?.statement_id
        setPending((p) => p.map((x) => (x.key === key ? { ...x, state: 'error', message: e.message, existingId } : x)))
      }
    }
  }

  const openLocked = (s: Statement) => {
    const others = (statements.data ?? []).filter((x) => x.processing_status === 'password_required' && x.id !== s.id)
    setLocked([s, ...others])
  }

  const onDrop = (e: DragEvent) => {
    e.preventDefault()
    setDragging(false)
    if (e.dataTransfer.files.length) uploadFiles(e.dataTransfer.files)
  }

  return (
    <>
      <PageHeader title="Upload Your Credit Card Statement" subtitle="Upload a PDF, CSV or Excel file, and we'll take care of the rest." />

      <section className="card p-6">
        <div
          onDragOver={(e) => {
            e.preventDefault()
            setDragging(true)
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          className={cn(
            'flex flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-12 text-center transition-colors',
            dragging ? 'border-brand-500 bg-brand-50 dark:bg-brand-500/10' : 'border-brand-200 dark:border-brand-500/30',
          )}
        >
          <CloudUpload className="h-14 w-14 text-brand-500" strokeWidth={1.5} />
          <p className="mt-4 text-lg font-medium">Drag &amp; drop your statement here</p>
          <p className="my-2 text-sm text-muted">or</p>
          <Button onClick={() => inputRef.current?.click()} className="px-6">Browse Files</Button>
          <input
            ref={inputRef}
            type="file"
            accept={ACCEPT}
            multiple
            className="sr-only"
            aria-label="Choose statement files"
            onChange={(e) => {
              if (e.target.files) uploadFiles(e.target.files)
              e.target.value = ''
            }}
          />
          <p className="mt-5 text-xs text-muted">Supported formats: PDF (including scanned and password-protected), CSV, XLS, XLSX • Max size: 10MB</p>
        </div>

        <div className="mt-6 grid gap-4 md:grid-cols-3">
          <Field label="Credit card" hint="SpendSense reads the card's last 4 digits from the statement and adds the card if it's new.">
            {(id) => (
              <select
                id={id}
                className="input"
                value={effectiveCard}
                onChange={(e) => (e.target.value === '__new' ? setNewCard(true) : setCardId(e.target.value))}
              >
                <option value="">Detect from the statement</option>
                {activeCards.map((c) => (
                  <option key={c.id} value={c.id}>{`${c.nickname || c.card_name} •••• ${c.last_four_digits}`}</option>
                ))}
                <option value="__new">+ Add a new card…</option>
              </select>
            )}
          </Field>
          <Field label="Statement currency" hint="Detected from the statement, then the card. Override only if detection is wrong.">
            {(id) => <CurrencySelect id={id} value={currency} onChange={setCurrency} allowAuto />}
          </Field>
          <div>
            <span className="label">Statement period</span>
            {showPeriod ? (
              <div className="flex items-center gap-2">
                <input type="date" aria-label="Period start" className="input" value={period.start} onChange={(e) => setPeriod({ ...period, start: e.target.value })} />
                <span className="text-muted">–</span>
                <input type="date" aria-label="Period end" className="input" value={period.end} onChange={(e) => setPeriod({ ...period, end: e.target.value })} />
              </div>
            ) : (
              <button onClick={() => setShowPeriod(true)} className="h-10 text-sm font-medium text-brand-500 hover:underline">
                Detected automatically — set manually
              </button>
            )}
          </div>
        </div>
      </section>

      <div className="mt-5 flex items-center gap-3 rounded-2xl border border-line bg-tile-lavender px-5 py-4 text-sm">
        <ShieldCheck className="h-5 w-5 shrink-0 text-brand-500" />
        <p className="text-ink/80">
          Statements are processed on this server and stored privately. Nothing is sent to an AI service. You review every transaction before it's imported.
        </p>
      </div>

      <section className="mt-7">
        <h2 className="mb-3 text-[15px] font-semibold">Recent Uploads</h2>
        <div className="space-y-2.5">
          {pending.map((p) => (
            <div key={p.key} className="card flex items-center gap-4 px-5 py-4">
              <FileIcon name={p.name} />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">{p.name}</p>
                <p className={cn('text-xs', p.state === 'error' ? 'text-red-600' : 'text-muted')}>
                  {p.state === 'uploading' ? 'Uploading…' : p.message}
                  {p.existingId && (
                    <Link to={`/statements/${p.existingId}`} className="ml-1 font-medium text-brand-500 hover:underline">Open it</Link>
                  )}
                </p>
              </div>
              {p.state === 'uploading' ? (
                <LoaderCircle className="h-4 w-4 animate-spin text-brand-500" />
              ) : (
                <button onClick={() => setPending((x) => x.filter((y) => y.key !== p.key))} aria-label="Dismiss" className="text-muted hover:text-ink">
                  <X className="h-4 w-4" />
                </button>
              )}
            </div>
          ))}
          {statements.data?.length === 0 && pending.length === 0 && (
            <p className="text-sm text-muted">No statements yet. Your uploads will appear here.</p>
          )}
          {statements.data?.map((s) => (
            <button
              key={s.id}
              onClick={() => (s.processing_status === 'password_required' ? openLocked(s) : navigate(`/statements/${s.id}`))}
              className="card flex w-full items-center gap-4 px-5 py-4 text-left transition-colors hover:border-brand-200"
            >
              <FileIcon name={s.original_filename} />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">{s.original_filename}</p>
                <p className="text-xs text-muted">
                  Uploaded on {formatDate(s.created_at.slice(0, 10))} • {formatBytes(s.file_size)}
                  {s.transaction_count > 0 && ` • ${s.transaction_count} transactions`}
                  {s.currency && ` • ${s.currency}`}
                  {s.password_protected && s.processing_status !== 'password_required' && ' • Unlocked'}
                </p>
              </div>
              <StatusChip s={s} />
              <ChevronRight className="h-4 w-4 text-muted" />
            </button>
          ))}
        </div>
      </section>

      <UnlockDialog
        queue={locked}
        onUnlocked={(ids) => setLocked((l) => l.filter((x) => !ids.includes(x.id)))}
        onClose={() => setLocked([])}
      />
      {newCard && <CardForm card={null} onClose={() => setNewCard(false)} onSaved={(c) => setCardId(c.id)} />}
    </>
  )
}

function FileIcon({ name }: { name: string }) {
  const pdf = name.toLowerCase().endsWith('.pdf')
  const Icon = pdf ? FileText : FileSpreadsheet
  return (
    <span className={cn('grid h-10 w-10 shrink-0 place-items-center rounded-lg', pdf ? 'bg-red-50 text-red-600 dark:bg-red-500/10' : 'bg-emerald-50 text-emerald-600 dark:bg-emerald-500/10')}>
      <Icon className="h-5 w-5" />
    </span>
  )
}

const LABELS: Record<string, string> = {
  uploaded: 'Uploaded', queued: 'Queued', extracting: 'Reading file', normalizing: 'Extracting', categorizing: 'Categorizing',
}

export function StatusChip({ s }: { s: Statement }) {
  const base = 'inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium'
  if (PROCESSING.has(s.processing_status))
    return (
      <span className={cn(base, 'border-brand-100 bg-brand-50 text-brand-600 dark:border-brand-500/30 dark:bg-brand-500/10 dark:text-brand-200')}>
        <LoaderCircle className="h-3.5 w-3.5 animate-spin" /> {LABELS[s.processing_status]} {s.progress}%
      </span>
    )
  if (s.processing_status === 'password_required')
    return (
      <span className={cn(base, 'border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300')}>
        <LockKeyhole className="h-3.5 w-3.5" /> Password needed
      </span>
    )
  if (s.processing_status === 'awaiting_review')
    return <span className={cn(base, 'border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300')}>Ready for review</span>
  if (s.processing_status === 'completed')
    return (
      <span className={cn(base, 'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300')}>
        <CircleCheck className="h-3.5 w-3.5" /> Imported
      </span>
    )
  return (
    <span className={cn(base, 'border-red-200 bg-red-50 text-red-700 dark:border-red-500/30 dark:bg-red-500/10 dark:text-red-300')}>
      <CircleAlert className="h-3.5 w-3.5" /> Failed
    </span>
  )
}
