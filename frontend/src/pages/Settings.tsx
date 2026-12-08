import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChartNoAxesColumn, Cpu, SlidersHorizontal } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router-dom'
import { PageHeader } from '../components/layout/AppLayout'
import { CurrencySelect } from '../components/inputs'
import { Button, Field, Modal } from '../components/ui'
import { api, ApiError } from '../lib/api'
import { useAuth } from '../lib/auth'
import { cn } from '../lib/format'
import type { User } from '../types'
import { AISettingsPanel } from './AISettings'
import { InsightsPanel } from './Insights'

const TABS = [
  { id: 'insights', label: 'Insights', icon: ChartNoAxesColumn },
  { id: 'llm', label: 'LLM Settings', icon: Cpu },
  { id: 'general', label: 'General Settings', icon: SlidersHorizontal },
] as const

export function SettingsPage() {
  const [params, setParams] = useSearchParams()
  type TabId = (typeof TABS)[number]['id']
  const tab = (TABS.some((t) => t.id === params.get('tab')) ? params.get('tab') : 'insights') as TabId
  const setTab = (id: TabId) => setParams({ tab: id }, { replace: true })
  return (
    <>
      <PageHeader title="Settings" subtitle="Insights, optional AI and privacy, and your profile." />
      <div className="mb-6 flex gap-1 overflow-x-auto border-b border-line" role="tablist">
        {TABS.map(({ id, label, icon: Icon }) => (
          <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}
            className={cn('-mb-px flex items-center gap-2 whitespace-nowrap border-b-2 px-4 py-3 text-sm font-medium',
              tab === id ? 'border-brand-500 text-brand-500' : 'border-transparent text-muted hover:text-ink')}>
            <Icon className="h-4 w-4" /> {label}
          </button>
        ))}
      </div>
      {tab === 'general' && <GeneralSettings />}
      {tab === 'insights' && <InsightsPanel onOpenAI={() => setTab('llm')} />}
      {tab === 'llm' && <AISettingsPanel />}
    </>
  )
}

function GeneralSettings() {
  const { user, setUser } = useAuth()
  const [form, setForm] = useState({ full_name: user?.full_name ?? '', default_currency: user?.default_currency ?? 'AED', timezone: user?.timezone ?? '' })
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [saved, setSaved] = useState(false)

  const save = useMutation({
    mutationFn: () => api<User>('/users/me', { method: 'PATCH', json: form }),
    onSuccess: (u) => {
      setUser(u)
      setSaved(true)
      setTimeout(() => setSaved(false), 2500)
    },
    onError: (e) => e instanceof ApiError && setErrors(e.fieldErrors()),
  })

  const submit = (e: FormEvent) => {
    e.preventDefault()
    setErrors({})
    save.mutate()
  }

  return (
    <div className="grid max-w-3xl gap-5">
      <form onSubmit={submit} className="card p-6">
        <h2 className="font-semibold">Profile</h2>
        <p className="mt-1 text-sm text-muted">Signed in as {user?.email}</p>
        <div className="mt-5 grid gap-4 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <Field label="Full name" error={errors.full_name}>
              {(id) => <input id={id} className="input" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />}
            </Field>
          </div>
          <Field label="Default currency" error={errors.default_currency} hint="Shown first on your dashboard and used for new cards. Amounts are never converted.">
            {(id) => <CurrencySelect id={id} value={form.default_currency} onChange={(c) => setForm({ ...form, default_currency: c })} />}
          </Field>
          <Field label="Time zone" error={errors.timezone}>
            {(id) => <input id={id} className="input" value={form.timezone} onChange={(e) => setForm({ ...form, timezone: e.target.value })} />}
          </Field>
        </div>
        <div className="mt-5 flex items-center gap-3">
          <Button type="submit" loading={save.isPending}>Save changes</Button>
          {saved && <span className="text-sm text-emerald-600">Saved</span>}
        </div>
      </form>

      <AlertSettings />

      <DataPrivacySettings />
    </div>
  )
}

interface AlertSettingsData {
  enabled: boolean
  kinds: Record<string, boolean>
  kind_labels: Record<string, string>
  monthly_increase_pct: number
  category_increase_pct: number
  category_min_share_pct: number
  large_transaction_multiple: number
}

/** Spec §12: configure thresholds and disable notifications. */
function AlertSettings() {
  const qc = useQueryClient()
  const s = useQuery({ queryKey: ['notifications', 'settings'], queryFn: () => api<AlertSettingsData>('/notifications/settings') }).data
  const save = useMutation({
    mutationFn: (json: Partial<AlertSettingsData>) => api<AlertSettingsData>('/notifications/settings', { method: 'PUT', json }),
    onSuccess: (d) => qc.setQueryData(['notifications', 'settings'], d),
  })
  if (!s) return null
  const num = (key: 'monthly_increase_pct' | 'category_increase_pct' | 'large_transaction_multiple', label: string, suffix: string, min: number, max: number) => (
    <Field label={label}>
      {(id) => (
        <div className="flex items-center gap-2">
          <input id={id} type="number" min={min} max={max} className="input w-24" defaultValue={s[key]}
            onBlur={(e) => Number(e.target.value) !== s[key] && save.mutate({ [key]: Number(e.target.value) })} />
          <span className="text-sm text-muted">{suffix}</span>
        </div>
      )}
    </Field>
  )
  return (
    <section className="card p-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h2 className="font-semibold">Alerts</h2>
          <p className="mt-1 text-sm text-muted">Shown in the bell at the top of every page. Nothing is emailed or sent anywhere.</p>
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" className="h-4 w-4 accent-brand-500" checked={s.enabled} onChange={(e) => save.mutate({ enabled: e.target.checked })} /> On
        </label>
      </div>
      {s.enabled && (
        <>
          <div className="mt-4 grid gap-2 sm:grid-cols-2">
            {Object.entries(s.kind_labels).map(([k, label]) => (
              <label key={k} className="flex items-center gap-2 rounded-lg border border-line px-3 py-2 text-sm">
                <input type="checkbox" className="h-4 w-4 accent-brand-500" checked={s.kinds[k]} onChange={(e) => save.mutate({ kinds: { [k]: e.target.checked } })} />
                {label}
              </label>
            ))}
          </div>
          <div className="mt-4 grid gap-4 sm:grid-cols-3">
            {num('monthly_increase_pct', 'Month above previous by', '%', 1, 500)}
            {num('category_increase_pct', 'Category up by at least', '%', 1, 1000)}
            {num('large_transaction_multiple', 'Large = typical purchase ×', '×', 2, 50)}
          </div>
        </>
      )}
    </section>
  )
}

const RETENTION = [
  { value: '', label: 'Keep original files' },
  { value: '0', label: 'Delete right after import' },
  { value: '7', label: 'Delete 7 days after import' },
  { value: '30', label: 'Delete 30 days after import' },
  { value: '90', label: 'Delete 90 days after import' },
  { value: '180', label: 'Delete 180 days after import' },
  { value: '365', label: 'Delete 1 year after import' },
]

/** Spec §17.4: retention of original files, delete all financial data, delete account. */
function DataPrivacySettings() {
  const qc = useQueryClient()
  const { user, setUser, logout } = useAuth()
  const current = user?.statement_retention_days == null ? '' : String(user.statement_retention_days)
  const [retention, setRetention] = useState(current)
  const [message, setMessage] = useState<string | null>(null)
  const [confirm, setConfirm] = useState<null | 'data' | 'account'>(null)

  const saveRetention = useMutation({
    mutationFn: () => api<{ statement_retention_days: number | null; files_deleted: number }>('/users/me/retention', {
      method: 'PUT', json: { statement_retention_days: retention === '' ? null : Number(retention) },
    }),
    onSuccess: (r) => {
      if (user) setUser({ ...user, statement_retention_days: r.statement_retention_days })
      qc.invalidateQueries({ queryKey: ['statements'] })
      setMessage(r.files_deleted ? `Saved. ${r.files_deleted} original file${r.files_deleted === 1 ? ' was' : 's were'} deleted now.` : 'Saved.')
    },
    onError: (e) => setMessage((e as ApiError).message),
  })

  return (
    <>
      <section className="card p-6">
        <h2 className="font-semibold">Data &amp; privacy</h2>
        <p className="mt-1 text-sm text-muted">
          SpendSense keeps the original statement file so you can view or re-process it. Extracted transactions are always kept until you delete them.
        </p>
        <div className="mt-5 flex flex-wrap items-start gap-3">
          <Field label="Original statement files" hint="Applies to statements you've already imported, too.">
            {(id) => (
              <select id={id} className="input w-72" value={retention} onChange={(e) => { setRetention(e.target.value); setMessage(null) }}>
                {RETENTION.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
              </select>
            )}
          </Field>
          <Button variant="secondary" className="sm:mt-[26px]" onClick={() => saveRetention.mutate()} loading={saveRetention.isPending} disabled={retention === current}>Save</Button>
        </div>
        {message && <p role="status" className="mt-2 text-sm text-muted">{message}</p>}
        <ul className="mt-4 space-y-1 text-xs text-muted">
          <li>• Statement passwords are never saved. Only the unlocked copy is kept, and it's covered by this setting.</li>
          <li>• A password-protected upload that is never unlocked is deleted after 7 days.</li>
          <li>• Generated reports and exports are deleted after 30 days. You can create them again at any time.</li>
        </ul>
      </section>

      <section className="card border-red-200 p-6 dark:border-red-500/30">
        <h2 className="font-semibold text-red-700 dark:text-red-400">Delete data</h2>
        <div className="mt-4 flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="text-sm">
            <p className="font-medium">Delete all financial data</p>
            <p className="text-muted">Statements and their files, transactions, cards, subscriptions, alerts, reports and AI insights. Your account, categories, rules and settings stay.</p>
          </div>
          <Button variant="danger" className="shrink-0" onClick={() => setConfirm('data')}>Delete financial data</Button>
        </div>
        <div className="mt-5 flex flex-col gap-4 border-t border-line pt-5 sm:flex-row sm:items-center sm:justify-between">
          <div className="text-sm">
            <p className="font-medium">Delete account</p>
            <p className="text-muted">Permanently removes your account and everything in it, including stored files.</p>
          </div>
          <Button variant="danger" className="shrink-0" onClick={() => setConfirm('account')}>Delete my account</Button>
        </div>
      </section>

      <PasswordConfirm
        open={confirm === 'data'}
        title="Delete all financial data?"
        text="Every statement, file, transaction, card, subscription, alert, report and AI insight will be permanently deleted. This can't be undone."
        action="Delete financial data"
        onClose={() => setConfirm(null)}
        run={(password) => api('/users/me/delete-financial-data', { method: 'POST', json: { password } })}
        onDone={() => { qc.invalidateQueries(); setConfirm(null); setMessage(null) }}
      />
      <PasswordConfirm
        open={confirm === 'account'}
        title="Delete your account?"
        text="Your account and all of its data and files will be permanently deleted. This can't be undone."
        action="Delete permanently"
        onClose={() => setConfirm(null)}
        run={(password) => api('/users/me', { method: 'DELETE', json: { password } })}
        onDone={() => logout()}
      />
    </>
  )
}

function PasswordConfirm({ open, title, text, action, onClose, run, onDone }: {
  open: boolean; title: string; text: string; action: string; onClose: () => void
  run: (password: string) => Promise<unknown>; onDone: () => void
}) {
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const close = () => { setPassword(''); setError(null); onClose() }
  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await run(password)
      setPassword('')
      onDone()
    } catch (err) {
      setError((err as ApiError).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal open={open} title={title} onClose={close}>
      <form onSubmit={submit}>
        <p className="text-sm text-muted">{text}</p>
        <label htmlFor="confirm-password" className="label mt-4">Your SpendSense password</label>
        <input id="confirm-password" type="password" className="input" autoComplete="current-password" value={password}
          onChange={(e) => setPassword(e.target.value)} autoFocus />
        {error && <p role="alert" className="mt-1.5 text-xs text-red-600">{error}</p>}
        <div className="mt-5 flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={close}>Cancel</Button>
          <Button type="submit" variant="danger" loading={busy} disabled={!password}>{action}</Button>
        </div>
      </form>
    </Modal>
  )
}
