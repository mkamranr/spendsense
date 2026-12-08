import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CreditCard as CardIcon, FileText, Pencil, Plus, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { PageHeader } from '../components/layout/AppLayout'
import { CurrencySelect } from '../components/inputs'
import { Badge, Button, EmptyState, Field, Modal, PageSpinner } from '../components/ui'
import { api, ApiError } from '../lib/api'
import { useAuth } from '../lib/auth'
import { ordinal } from '../lib/format'
import { CARD_NETWORKS, type CardInput, type CreditCard } from '../types'

const SWATCHES = ['#5B4FE0', '#2A2A5C', '#E5484D', '#F59E3D', '#30A46C', '#3E63DD', '#0EA5A4', '#1F2937']

export function CreditCardsPage() {
  const qc = useQueryClient()
  const cards = useQuery({ queryKey: ['cards'], queryFn: () => api<CreditCard[]>('/cards') })
  const [editing, setEditing] = useState<CreditCard | 'new' | null>(null)
  const [deleting, setDeleting] = useState<CreditCard | null>(null)

  const remove = useMutation({
    mutationFn: (id: string) => api(`/cards/${id}`, { method: 'DELETE' }),
    onSuccess: () => {
      setDeleting(null)
      qc.invalidateQueries({ queryKey: ['cards'] })
      qc.invalidateQueries({ queryKey: ['overview'] })
    },
  })

  return (
    <>
      <PageHeader
        title="Credit Cards"
        subtitle="Register the cards you want to track. SpendSense only stores the last four digits."
        actions={<Button onClick={() => setEditing('new')}><Plus className="h-4 w-4" /> Add card</Button>}
      />
      {cards.isLoading ? (
        <PageSpinner />
      ) : !cards.data?.length ? (
        <div className="card">
          <EmptyState
            icon={<CardIcon className="h-6 w-6" />}
            title="No cards yet"
            body="Add a card so uploaded statements can be matched to it and spending compared across cards."
            action={<Button onClick={() => setEditing('new')}><Plus className="h-4 w-4" /> Add your first card</Button>}
          />
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-3">
          {cards.data.map((c) => (
            <article key={c.id} className="card overflow-hidden">
              <div className="relative h-36 p-5 text-white" style={{ background: `linear-gradient(135deg, ${c.color} 0%, ${c.color}CC 60%, ${c.color}99 100%)` }}>
                <div className="flex items-start justify-between">
                  <div>
                    <p className="text-xs uppercase tracking-wider text-white/70">{c.bank_name}</p>
                    <p className="mt-0.5 font-semibold">{c.card_name}</p>
                  </div>
                  <span className="text-sm font-semibold italic text-white/90">{c.card_network}</span>
                </div>
                <p className="tabular absolute bottom-5 left-5 text-lg tracking-[0.2em]">•••• •••• •••• {c.last_four_digits}</p>
                {!c.is_active && <span className="absolute bottom-5 right-5 rounded bg-black/30 px-2 py-0.5 text-xs">Inactive</span>}
              </div>
              <div className="space-y-3 p-5">
                <div className="flex items-center justify-between">
                  <p className="font-semibold">{c.nickname || c.card_name}</p>
                  <Badge tone="brand">{c.currency}</Badge>
                </div>
                {c.source === 'statement' && (
                  <p className="flex items-center gap-1.5 text-xs text-muted">
                    <FileText className="h-3.5 w-3.5 shrink-0" /> Added from a statement. Edit it to check the name and details.
                  </p>
                )}
                <dl className="grid grid-cols-2 gap-2 text-[13px]">
                  <dt className="text-muted">Statement closes</dt>
                  <dd className="text-right">{c.statement_closing_day ? `${ordinal(c.statement_closing_day)} of month` : '—'}</dd>
                  <dt className="text-muted">Payment due</dt>
                  <dd className="text-right">{c.payment_due_day ? `${ordinal(c.payment_due_day)} of month` : '—'}</dd>
                </dl>
                <div className="flex gap-2 pt-1">
                  <Button variant="secondary" size="sm" onClick={() => setEditing(c)}><Pencil className="h-3.5 w-3.5" /> Edit</Button>
                  <Button variant="ghost" size="sm" onClick={() => setDeleting(c)}><Trash2 className="h-3.5 w-3.5" /> Delete</Button>
                </div>
              </div>
            </article>
          ))}
        </div>
      )}

      {editing && <CardForm card={editing === 'new' ? null : editing} onClose={() => setEditing(null)} />}

      <Modal
        open={!!deleting}
        title="Delete card?"
        onClose={() => setDeleting(null)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setDeleting(null)}>Cancel</Button>
            <Button variant="danger" loading={remove.isPending} onClick={() => deleting && remove.mutate(deleting.id)}>Delete card</Button>
          </>
        }
      >
        <p className="text-sm text-muted">
          <span className="font-medium text-ink">{deleting?.nickname || deleting?.card_name}</span> (•••• {deleting?.last_four_digits}) will be
          removed. If you only stopped using it, mark it inactive instead to keep its history.
        </p>
      </Modal>
    </>
  )
}

export function CardForm({ card, onClose, onSaved }: { card: CreditCard | null; onClose: () => void; onSaved?: (c: CreditCard) => void }) {
  const qc = useQueryClient()
  const { user } = useAuth()
  const [form, setForm] = useState<CardInput>(
    card ?? {
      bank_name: '', card_name: '', nickname: '', last_four_digits: '', card_network: 'Visa',
      currency: user?.default_currency ?? 'AED', color: '#5B4FE0', statement_closing_day: null,
      payment_due_day: null, is_active: true, notes: '',
    },
  )
  const [errors, setErrors] = useState<Record<string, string>>({})
  const save = useMutation({
    mutationFn: (data: CardInput) =>
      card ? api<CreditCard>(`/cards/${card.id}`, { method: 'PUT', json: data }) : api<CreditCard>('/cards', { method: 'POST', json: data }),
    onSuccess: (saved) => {
      qc.invalidateQueries({ queryKey: ['cards'] })
      qc.invalidateQueries({ queryKey: ['overview'] })
      onSaved?.(saved)
      onClose()
    },
    onError: (err) => err instanceof ApiError && setErrors(err.fieldErrors()),
  })

  const set = <K extends keyof CardInput>(k: K, v: CardInput[K]) => setForm((f) => ({ ...f, [k]: v }))
  const dayValue = (v: string) => (v === '' ? null : Number(v))
  const submit = (e: FormEvent) => {
    e.preventDefault()
    setErrors({})
    save.mutate({ ...form, nickname: form.nickname || null, notes: form.notes || null })
  }

  return (
    <Modal
      open
      wide
      title={card ? 'Edit card' : 'Add a credit card'}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="card-form" loading={save.isPending}>{card ? 'Save changes' : 'Add card'}</Button>
        </>
      }
    >
      <form id="card-form" onSubmit={submit} className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <Field label="Bank" error={errors.bank_name}>
          {(id) => <input id={id} className="input" required placeholder="e.g. ADCB" value={form.bank_name} onChange={(e) => set('bank_name', e.target.value)} />}
        </Field>
        <Field label="Card name" error={errors.card_name}>
          {(id) => <input id={id} className="input" required placeholder="e.g. TouchPoints Platinum" value={form.card_name} onChange={(e) => set('card_name', e.target.value)} />}
        </Field>
        <Field label="Nickname" error={errors.nickname} hint="Optional — how you refer to it.">
          {(id) => <input id={id} className="input" value={form.nickname ?? ''} onChange={(e) => set('nickname', e.target.value)} />}
        </Field>
        <Field label="Last four digits" error={errors.last_four_digits} hint="Never enter the full card number.">
          {(id) => (
            <input id={id} className="input tabular tracking-widest" required inputMode="numeric" maxLength={4} pattern="[0-9]{4}" placeholder="1234"
              value={form.last_four_digits} onChange={(e) => set('last_four_digits', e.target.value.replace(/\D/g, '').slice(0, 4))} />
          )}
        </Field>
        <Field label="Network" error={errors.card_network}>
          {(id) => (
            <select id={id} className="input" value={form.card_network} onChange={(e) => set('card_network', e.target.value as CardInput['card_network'])}>
              {CARD_NETWORKS.map((n) => <option key={n}>{n}</option>)}
            </select>
          )}
        </Field>
        <Field label="Card currency" error={errors.currency}>
          {(id) => <CurrencySelect id={id} value={form.currency} onChange={(c) => set('currency', c)} />}
        </Field>
        <Field label="Statement closing day" error={errors.statement_closing_day} hint="Optional, 1–31">
          {(id) => <input id={id} className="input" type="number" min={1} max={31} value={form.statement_closing_day ?? ''} onChange={(e) => set('statement_closing_day', dayValue(e.target.value))} />}
        </Field>
        <Field label="Payment due day" error={errors.payment_due_day} hint="Optional, 1–31">
          {(id) => <input id={id} className="input" type="number" min={1} max={31} value={form.payment_due_day ?? ''} onChange={(e) => set('payment_due_day', dayValue(e.target.value))} />}
        </Field>
        <div className="sm:col-span-2">
          <span className="label">Colour</span>
          <div className="flex flex-wrap gap-2">
            {SWATCHES.map((s) => (
              <button type="button" key={s} onClick={() => set('color', s)} aria-label={`Colour ${s}`} aria-pressed={form.color === s}
                className="h-8 w-8 rounded-full ring-offset-2 ring-offset-surface aria-pressed:ring-2 aria-pressed:ring-brand-500" style={{ background: s }} />
            ))}
          </div>
        </div>
        <Field label="Notes" error={errors.notes}>
          {(id) => <textarea id={id} className="input h-20 py-2 sm:col-span-2" value={form.notes ?? ''} onChange={(e) => set('notes', e.target.value)} />}
        </Field>
        <label className="flex items-center gap-2 self-end pb-2 text-sm">
          <input type="checkbox" className="h-4 w-4 accent-brand-500" checked={form.is_active} onChange={(e) => set('is_active', e.target.checked)} />
          Active card
        </label>
      </form>
      {save.error && !(save.error instanceof ApiError && save.error.code === 'validation_error') && (
        <p className="mt-4 text-sm text-red-600">{save.error.message}</p>
      )}
    </Modal>
  )
}
