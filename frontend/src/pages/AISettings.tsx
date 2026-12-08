import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CircleAlert, CircleCheck, Cloud, Cpu, Eye, LoaderCircle, Lock, Server, ShieldCheck, Sparkles, Trash2 } from 'lucide-react'
import { useState, type FormEvent, type ReactNode } from 'react'
import { Badge, Button, Field, Modal } from '../components/ui'
import { api, ApiError } from '../lib/api'
import { cn } from '../lib/format'
import type { AIPreset, AIPreview, AIProvider, AISettings } from '../types'

const PRESET_ORDER = ['ollama', 'vllm', 'lmstudio', 'localai', 'openai', 'openrouter', 'custom']

export function AISettingsPanel() {
  const qc = useQueryClient()
  const settings = useQuery({ queryKey: ['ai', 'settings'], queryFn: () => api<AISettings>('/ai/settings') })
  const providers = useQuery({ queryKey: ['ai', 'providers'], queryFn: () => api<AIProvider[]>('/ai/providers') })
  const presets = useQuery({ queryKey: ['ai', 'presets'], queryFn: () => api<Record<string, AIPreset>>('/ai/presets'), staleTime: Infinity })
  const [notice, setNotice] = useState<{ tone: 'ok' | 'error'; text: string } | null>(null)
  const [consentFor, setConsentFor] = useState(false)
  const [editing, setEditing] = useState<AIProvider | string | null>(null) // provider, or a preset key for a new one
  const [showPreview, setShowPreview] = useState(false)

  const save = useMutation({
    mutationFn: (changes: Partial<AISettings> & { cloud_consent?: boolean }) => api<AISettings>('/ai/settings', { method: 'PUT', json: changes }),
    onSuccess: (s) => { qc.setQueryData(['ai', 'settings'], s); qc.invalidateQueries({ queryKey: ['ai', 'preview'] }) },
    onError: (e) => setNotice({ tone: 'error', text: e.message }),
  })
  const categorize = useMutation({
    mutationFn: () => api<{ sent: number; applied: number }>('/ai/categorize', { method: 'POST' }),
    onSuccess: (r) => {
      setNotice({ tone: 'ok', text: r.sent ? `AI suggested categories for ${r.applied} of ${r.sent} uncategorized transactions. Review them on the Transactions page.` : 'Nothing to do: every transaction already has a category.' })
      ;['transactions', 'overview', 'analytics', 'ai'].forEach((k) => qc.invalidateQueries({ queryKey: [k] }))
    },
    onError: (e) => setNotice({ tone: 'error', text: e.message }),
  })

  const s = settings.data
  const active = providers.data?.find((p) => p.is_enabled)
  if (!s || !providers.data || !presets.data) return <div className="grid h-40 place-items-center text-brand-500"><LoaderCircle className="h-6 w-6 animate-spin" /></div>
  const cloudBlocked = active?.effective_type === 'cloud' && s.privacy_level !== 'cloud'

  return (
    <div className="grid max-w-4xl gap-5">
      {notice && (
        <div role="status" className={cn('flex items-start gap-2 rounded-xl border px-4 py-3 text-sm', notice.tone === 'error'
          ? 'border-red-200 bg-red-50 text-red-700 dark:border-red-500/30 dark:bg-red-500/10 dark:text-red-300'
          : 'border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300')}>
          {notice.tone === 'error' ? <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" /> : <CircleCheck className="mt-0.5 h-4 w-4 shrink-0" />}
          <span className="flex-1">{notice.text}</span>
          <button onClick={() => setNotice(null)} className="font-medium">Dismiss</button>
        </div>
      )}

      <section className="card p-6">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 className="flex items-center gap-2 font-semibold"><Sparkles className="h-4 w-4 text-brand-500" /> Optional AI</h2>
            <p className="mt-1 max-w-xl text-sm text-muted">
              SpendSense works fully without AI. When on, a model you choose suggests categories for transactions the rules couldn't place and writes short insights. It never overrides a category you set.
            </p>
          </div>
          <Toggle label="Use AI" checked={s.ai_enabled} onChange={(v) => save.mutate({ ai_enabled: v })} />
        </div>
        {s.ai_enabled && (
          <div className="mt-5 grid gap-3 sm:grid-cols-2">
            <Toggle label="Categorize uncategorized transactions" checked={s.feature_categorization} onChange={(v) => save.mutate({ feature_categorization: v })} boxed />
            <Toggle label="Write spending insights" checked={s.feature_insights} onChange={(v) => save.mutate({ feature_insights: v })} boxed />
            <Toggle label="Suggest clean merchant names" checked={s.feature_merchant_names} onChange={(v) => save.mutate({ feature_merchant_names: v })} boxed />
            <Toggle label="Help the assistant understand questions" checked={s.feature_assistant} onChange={(v) => save.mutate({ feature_assistant: v })} boxed />
          </div>
        )}
        {s.ai_enabled && s.feature_categorization && active && (
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <Button variant="soft" size="sm" loading={categorize.isPending} onClick={() => categorize.mutate()}>
              <Sparkles className="h-3.5 w-3.5" /> Categorize uncategorized transactions now
            </Button>
            <span className="text-xs text-muted">New statements are done automatically during import.</span>
          </div>
        )}
      </section>

      <section className="card p-6">
        <h2 className="flex items-center gap-2 font-semibold"><ShieldCheck className="h-4 w-4 text-brand-500" /> Privacy</h2>
        <p className="mt-1 text-sm text-muted">What may leave this server, and where to. Statement files, card numbers, your name and email are never sent.</p>
        <fieldset className="mt-4 grid gap-2.5 sm:grid-cols-3">
          <legend className="sr-only">Where data may be sent</legend>
          <Choice icon={<Lock className="h-4 w-4" />} title="Never send data" body="AI features stay off." checked={s.privacy_level === 'never'} onSelect={() => save.mutate({ privacy_level: 'never' })} />
          <Choice icon={<Server className="h-4 w-4" />} title="Local AI only" body="Only to a model on this machine or your private network." recommended checked={s.privacy_level === 'local'} onSelect={() => save.mutate({ privacy_level: 'local' })} />
          <Choice icon={<Cloud className="h-4 w-4" />} title="Allow cloud AI" body="Also hosted APIs such as OpenAI or OpenRouter." checked={s.privacy_level === 'cloud'}
            onSelect={() => (s.privacy_level === 'cloud' ? undefined : setConsentFor(true))} />
        </fieldset>
        <div className="mt-5 grid gap-5 sm:grid-cols-2">
          <fieldset>
            <legend className="label">Transaction descriptions sent for categorization</legend>
            <Radio name="sharing" checked={s.description_sharing === 'anonymized'} onChange={() => save.mutate({ description_sharing: 'anonymized' })}
              title="Anonymized (recommended)" body="Cleaned merchant words only: no reference numbers, card digits or branch locations." />
            <Radio name="sharing" checked={s.description_sharing === 'full'} onChange={() => save.mutate({ description_sharing: 'full' })}
              title="Full description" body="The bank's text, with long numbers and emails still masked. Slightly more accurate." />
          </fieldset>
          <fieldset>
            <legend className="label">Insights</legend>
            <label className="flex gap-3 rounded-xl border border-line p-3 text-sm">
              <input type="checkbox" className="mt-0.5 h-4 w-4 accent-brand-500" checked={s.allow_aggregates} onChange={(e) => save.mutate({ allow_aggregates: e.target.checked })} />
              <span><span className="block font-medium">Allow aggregated figures</span>
                <span className="text-[13px] text-muted">Monthly totals by category, top merchant names and comparisons. No individual transactions.</span></span>
            </label>
          </fieldset>
        </div>
      </section>

      <section className="card p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 font-semibold"><Cpu className="h-4 w-4 text-brand-500" /> Provider</h2>
            <p className="mt-1 text-sm text-muted">Any OpenAI-compatible endpoint. Local models keep everything on your infrastructure.</p>
          </div>
          {active && <Button variant="secondary" size="sm" onClick={() => setShowPreview(true)}><Eye className="h-3.5 w-3.5" /> See exactly what's sent</Button>}
        </div>
        {providers.data.length > 0 && (
          <ul className="mt-4 space-y-2.5">
            {providers.data.map((p) => <ProviderRow key={p.id} p={p} onEdit={() => setEditing(p)} onNotice={setNotice} />)}
          </ul>
        )}
        {cloudBlocked && (
          <p className="mt-3 flex items-start gap-2 rounded-xl bg-amber-50 px-3 py-2.5 text-sm text-amber-800 dark:bg-amber-500/10 dark:text-amber-200">
            <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" /> {active?.provider_name} is a cloud service. Nothing will be sent to it unless you allow cloud AI above.
          </p>
        )}
        <p className="mb-2 mt-5 text-xs font-medium uppercase tracking-wide text-muted">{providers.data.length ? 'Add another' : 'Choose a provider'}</p>
        <div className="flex flex-wrap gap-2">
          {PRESET_ORDER.map((k) => {
            const p = presets.data[k]
            return (
              <button key={k} onClick={() => setEditing(k)} className="inline-flex items-center gap-1.5 rounded-lg border border-line px-3 py-2 text-sm hover:border-brand-200 hover:bg-canvas">
                {p.type === 'local' ? <Server className="h-3.5 w-3.5 text-muted" /> : <Cloud className="h-3.5 w-3.5 text-muted" />}{p.label}
              </button>
            )
          })}
        </div>
      </section>

      <ActivityLog />

      {editing && (
        <ProviderForm presets={presets.data} initial={typeof editing === 'string' ? null : editing} preset={typeof editing === 'string' ? editing : editing.preset}
          onClose={() => setEditing(null)} onSaved={(msg) => { setEditing(null); setNotice({ tone: 'ok', text: msg }) }} />
      )}
      {consentFor && (
        <Modal open title="Allow cloud AI?" onClose={() => setConsentFor(false)}
          footer={<><Button variant="secondary" onClick={() => setConsentFor(false)}>Cancel</Button>
            <Button onClick={() => { save.mutate({ privacy_level: 'cloud', cloud_consent: true }); setConsentFor(false) }}>I understand, allow</Button></>}>
          <div className="space-y-3 text-sm text-muted">
            <p>With a cloud provider, the following leaves this server and is processed under <span className="font-medium text-ink">that provider's</span> terms and privacy policy:</p>
            <ul className="list-disc space-y-1 pl-5">
              <li>For categorization: transaction descriptions ({s.description_sharing === 'anonymized' ? 'anonymized' : 'full, numbers masked'}), amounts and currency, for transactions your rules couldn't categorize.</li>
              <li>For insights, if allowed: aggregated totals by category and merchant.</li>
            </ul>
            <p>Never sent: statement files, card numbers, account numbers, dates, your name or email. You can withdraw this at any time.</p>
          </div>
        </Modal>
      )}
      {showPreview && <PreviewModal onClose={() => setShowPreview(false)} />}
    </div>
  )
}

function Toggle({ label, checked, onChange, boxed }: { label: string; checked: boolean; onChange: (v: boolean) => void; boxed?: boolean }) {
  return (
    <label className={cn('flex cursor-pointer items-center gap-3 text-sm', boxed && 'justify-between rounded-xl border border-line p-3')}>
      <span className={cn(!boxed && 'sr-only')}>{label}</span>
      <button type="button" role="switch" aria-checked={checked} aria-label={label} onClick={() => onChange(!checked)}
        className={cn('relative h-6 w-11 shrink-0 rounded-full transition-colors', checked ? 'bg-brand-500' : 'bg-line')}>
        <span className={cn('absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all', checked ? 'left-[22px]' : 'left-0.5')} />
      </button>
    </label>
  )
}

function Choice({ icon, title, body, checked, onSelect, recommended }: { icon: ReactNode; title: string; body: string; checked: boolean; onSelect: () => void; recommended?: boolean }) {
  return (
    <label className={cn('flex cursor-pointer flex-col gap-1 rounded-xl border p-3.5 transition-colors', checked ? 'border-brand-500 bg-brand-50/60 dark:bg-brand-500/10' : 'border-line hover:border-brand-200')}>
      <span className="flex items-center gap-2 text-sm font-medium">
        <input type="radio" name="privacy" className="h-4 w-4 accent-brand-500" checked={checked} onChange={onSelect} />{icon}{title}
        {recommended && <Badge tone="brand">Recommended</Badge>}
      </span>
      <span className="pl-6 text-[13px] text-muted">{body}</span>
    </label>
  )
}

function Radio({ name, checked, onChange, title, body }: { name: string; checked: boolean; onChange: () => void; title: string; body: string }) {
  return (
    <label className="mb-2 flex cursor-pointer gap-3 rounded-xl border border-line p-3 text-sm">
      <input type="radio" name={name} className="mt-0.5 h-4 w-4 accent-brand-500" checked={checked} onChange={onChange} />
      <span><span className="block font-medium">{title}</span><span className="text-[13px] text-muted">{body}</span></span>
    </label>
  )
}

function ProviderRow({ p, onEdit, onNotice }: { p: AIProvider; onEdit: () => void; onNotice: (n: { tone: 'ok' | 'error'; text: string }) => void }) {
  const qc = useQueryClient()
  const test = useMutation({
    mutationFn: () => api<{ ok: boolean; message: string; latency_ms: number | null; models: string[] }>(`/ai/providers/${p.id}/test`, { method: 'POST' }),
    onSuccess: (r) => { onNotice({ tone: r.ok ? 'ok' : 'error', text: r.message }); qc.invalidateQueries({ queryKey: ['ai', 'providers'] }) },
  })
  const toggle = useMutation({
    mutationFn: () => api(`/ai/providers/${p.id}`, { method: 'PUT', json: { is_enabled: !p.is_enabled } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['ai'] }),
  })
  const remove = useMutation({
    mutationFn: () => api(`/ai/providers/${p.id}`, { method: 'DELETE' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['ai'] }),
  })
  return (
    <li className={cn('flex flex-wrap items-center gap-3 rounded-xl border p-3.5', p.is_enabled ? 'border-brand-200 bg-brand-50/40 dark:bg-brand-500/5' : 'border-line')}>
      <span className="grid h-9 w-9 place-items-center rounded-lg bg-canvas text-muted">{p.effective_type === 'local' ? <Server className="h-4 w-4" /> : <Cloud className="h-4 w-4" />}</span>
      <div className="min-w-0 flex-1">
        <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
          {p.provider_name}
          <Badge tone={p.effective_type === 'local' ? 'green' : 'neutral'}>{p.effective_type === 'local' ? 'Local' : 'Cloud'}</Badge>
          {p.is_enabled && <Badge tone="brand">Active</Badge>}
          {p.last_test_ok === true && <span className="inline-flex items-center gap-1 text-xs text-emerald-600"><CircleCheck className="h-3.5 w-3.5" /> Connected</span>}
          {p.last_test_ok === false && <span className="inline-flex items-center gap-1 text-xs text-red-600"><CircleAlert className="h-3.5 w-3.5" /> Last test failed</span>}
        </p>
        <p className="truncate text-xs text-muted">{p.model_name} · {p.base_url}{p.has_api_key && ` · key ••••${p.api_key_hint}`}</p>
        {p.provider_type === 'local' && p.effective_type === 'cloud' && (
          <p className="text-xs text-amber-700 dark:text-amber-300">Labelled local, but this address is on the internet, so it's treated as cloud.</p>
        )}
      </div>
      <Button size="sm" variant="secondary" loading={test.isPending} onClick={() => test.mutate()}>Test</Button>
      <Button size="sm" variant="ghost" onClick={onEdit}>Edit</Button>
      <Button size="sm" variant="ghost" onClick={() => toggle.mutate()}>{p.is_enabled ? 'Disable' : 'Use this'}</Button>
      <button aria-label={`Delete ${p.provider_name}`} onClick={() => remove.mutate()} className="grid h-8 w-8 place-items-center rounded-lg text-muted hover:bg-canvas hover:text-red-600"><Trash2 className="h-4 w-4" /></button>
    </li>
  )
}

function ProviderForm({ presets, preset, initial, onClose, onSaved }: {
  presets: Record<string, AIPreset>; preset: string; initial: AIProvider | null; onClose: () => void; onSaved: (msg: string) => void
}) {
  const qc = useQueryClient()
  const p = presets[preset] ?? presets.custom
  const [form, setForm] = useState({
    provider_name: initial?.provider_name ?? p.label,
    provider_type: initial?.provider_type ?? p.type,
    base_url: initial?.base_url ?? p.base_url,
    model_name: initial?.model_name ?? '',
    api_key: '',
    temperature: initial?.configuration.temperature ?? 0.1,
    max_tokens: initial?.configuration.max_tokens ?? 800,
    timeout: initial?.configuration.timeout ?? 30,
    retries: initial?.configuration.retries ?? 1,
    verify_tls: initial?.configuration.verify_tls ?? true,
  })
  const [error, setError] = useState<string | null>(null)
  const set = <K extends keyof typeof form>(k: K, v: (typeof form)[K]) => setForm((f) => ({ ...f, [k]: v }))
  const save = useMutation({
    mutationFn: async () => {
      const configuration = { temperature: Number(form.temperature), max_tokens: Number(form.max_tokens), timeout: Number(form.timeout), retries: Number(form.retries), verify_tls: form.verify_tls }
      const json: Record<string, unknown> = { provider_name: form.provider_name, provider_type: form.provider_type, base_url: form.base_url, model_name: form.model_name, configuration }
      if (form.api_key) json.api_key = form.api_key
      const saved = initial
        ? await api<AIProvider>(`/ai/providers/${initial.id}`, { method: 'PUT', json })
        : await api<AIProvider>('/ai/providers', { method: 'POST', json: { ...json, preset, is_enabled: true } })
      const test = await api<{ ok: boolean; message: string }>(`/ai/providers/${saved.id}/test`, { method: 'POST' })
      return test
    },
    onSuccess: (t) => { qc.invalidateQueries({ queryKey: ['ai'] }); onSaved(t.ok ? `Saved. ${t.message}` : `Saved, but the connection test failed: ${t.message}`) },
    onError: (e) => setError(e instanceof ApiError && e.code === 'validation_error' ? Object.values(e.fieldErrors()).join(' ') || e.message : e.message),
  })
  const submit = (e: FormEvent) => { e.preventDefault(); setError(null); save.mutate() }

  return (
    <Modal open wide title={initial ? `Edit ${initial.provider_name}` : `Connect ${p.label}`} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="provider-form" loading={save.isPending}>Save &amp; test</Button></>}>
      <form id="provider-form" onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
        <Field label="Name">{(id) => <input id={id} className="input" required value={form.provider_name} onChange={(e) => set('provider_name', e.target.value)} />}</Field>
        <Field label="Runs" hint="SpendSense checks the address too: an internet address always counts as cloud.">
          {(id) => (
            <select id={id} className="input" value={form.provider_type} onChange={(e) => set('provider_type', e.target.value as 'local' | 'cloud')}>
              <option value="local">Locally (this machine or private network)</option>
              <option value="cloud">In the cloud</option>
            </select>
          )}
        </Field>
        <div className="sm:col-span-2">
          <Field label="Base URL" hint="The OpenAI-compatible endpoint, usually ending in /v1.">
            {(id) => <input id={id} className="input font-mono text-[13px]" required value={form.base_url} onChange={(e) => set('base_url', e.target.value)} />}
          </Field>
        </div>
        <Field label="Model" hint={p.model_hint}>{(id) => <input id={id} className="input" required value={form.model_name} onChange={(e) => set('model_name', e.target.value)} />}</Field>
        <Field label={p.needs_key ? 'API key' : 'API key (optional)'} hint={initial?.has_api_key ? `Saved key ends in ${initial.api_key_hint}; leave blank to keep it.` : 'Encrypted on the server and never shown again.'}>
          {(id) => <input id={id} type="password" autoComplete="off" className="input" required={p.needs_key && !initial?.has_api_key} value={form.api_key} onChange={(e) => set('api_key', e.target.value)} />}
        </Field>
        <details className="sm:col-span-2">
          <summary className="cursor-pointer text-sm font-medium text-brand-500">Advanced</summary>
          <div className="mt-3 grid gap-4 sm:grid-cols-5">
            <Field label="Temperature">{(id) => <input id={id} type="number" step="0.1" min={0} max={2} className="input" value={form.temperature} onChange={(e) => set('temperature', Number(e.target.value))} />}</Field>
            <Field label="Max tokens">{(id) => <input id={id} type="number" min={64} max={8192} className="input" value={form.max_tokens} onChange={(e) => set('max_tokens', Number(e.target.value))} />}</Field>
            <Field label="Timeout (s)">{(id) => <input id={id} type="number" min={3} max={300} className="input" value={form.timeout} onChange={(e) => set('timeout', Number(e.target.value))} />}</Field>
            <Field label="Retries">{(id) => <input id={id} type="number" min={0} max={3} className="input" value={form.retries} onChange={(e) => set('retries', Number(e.target.value))} />}</Field>
            <label className="flex items-end gap-2 pb-2 text-sm"><input type="checkbox" className="h-4 w-4 accent-brand-500" checked={form.verify_tls} onChange={(e) => set('verify_tls', e.target.checked)} />Verify TLS</label>
          </div>
        </details>
      </form>
      {error && <p className="mt-3 text-sm text-red-600">{error}</p>}
    </Modal>
  )
}

function PreviewModal({ onClose }: { onClose: () => void }) {
  const month = new Date().toISOString().slice(0, 8) + '01'
  const preview = useQuery({ queryKey: ['ai', 'preview', month], queryFn: () => api<AIPreview>(`/ai/preview?month=${month}`) })
  const [tab, setTab] = useState<'categorization' | 'insights'>('categorization')
  const d = preview.data
  return (
    <Modal open wide title="Exactly what would be sent" onClose={onClose}>
      {!d ? <LoaderCircle className="mx-auto h-6 w-6 animate-spin text-brand-500" /> : (
        <>
          <p className="text-sm text-muted">
            Built by the same code that sends real requests, from your latest transactions.{' '}
            {d.destination && <>Destination: <span className="font-medium text-ink">{d.destination.name}</span> ({d.destination.type}) · <span className="font-mono text-xs">{d.destination.base_url}</span></>}
          </p>
          <div className="my-3 flex gap-1" role="tablist">
            {(['categorization', 'insights'] as const).map((t) => (
              <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
                className={cn('rounded-lg px-3 py-1.5 text-sm font-medium', tab === t ? 'bg-brand-50 text-brand-600 dark:bg-brand-500/15 dark:text-brand-200' : 'text-muted')}>
                {t === 'categorization' ? 'Categorization' : 'Insights'}
              </button>
            ))}
          </div>
          <p className={cn('mb-2 flex items-center gap-1.5 text-sm', d[tab].decision.allowed ? 'text-emerald-700 dark:text-emerald-300' : 'text-amber-700 dark:text-amber-300')}>
            {d[tab].decision.allowed ? <CircleCheck className="h-4 w-4" /> : <CircleAlert className="h-4 w-4" />}
            {d[tab].decision.allowed ? 'Allowed by your current settings.' : `Not sent: ${d[tab].decision.reason}`}
          </p>
          <pre className="max-h-[360px] overflow-auto rounded-xl bg-canvas p-3 text-[12px] leading-relaxed">{JSON.stringify(d[tab].payload, null, 2)}</pre>
        </>
      )}
    </Modal>
  )
}

function ActivityLog() {
  const activity = useQuery({ queryKey: ['ai', 'activity'], queryFn: () => api<Record<string, string | number | boolean | null>[]>('/ai/activity') })
  if (!activity.data?.length) return null
  return (
    <section className="card p-6">
      <h2 className="font-semibold">Recent AI activity</h2>
      <p className="mt-1 text-sm text-muted">What was sent where, without the content itself.</p>
      <ul className="mt-3 divide-y divide-line text-sm">
        {activity.data.slice(0, 8).map((a, i) => (
          <li key={i} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2">
            <span className="w-36 text-xs text-muted">{new Date(String(a.at)).toLocaleString()}</span>
            <span className="font-medium">{{ categorize: 'Categorization', insights: 'Insights', test: 'Connection test' }[String(a.action)] ?? String(a.action)}</span>
            {a.sent !== undefined && <span className="text-muted">{String(a.sent)} sent · {String(a.applied)} applied</span>}
            {a.destination && <Badge>{String(a.destination)}</Badge>}
            <span className={cn('ml-auto text-xs', a.ok === false ? 'text-red-600' : 'text-muted')}>{a.ok === false ? `failed (${a.error ?? 'error'})` : a.latency_ms ? `${a.latency_ms} ms` : ''}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}
