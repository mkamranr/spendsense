import { ShieldCheck } from 'lucide-react'
import { useState, type FormEvent, type ReactNode } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { CurrencySelect } from '../components/inputs'
import { Button, Field, Logo } from '../components/ui'
import { ApiError } from '../lib/api'
import { useAuth } from '../lib/auth'

function AuthShell({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  return (
    <div className="grid min-h-full lg:grid-cols-[1fr_1.1fr]">
      <div className="hidden flex-col justify-between bg-gradient-to-br from-sidebar to-sidebar-deep p-12 text-white lg:flex">
        <div className="flex items-center gap-2.5">
          <Logo className="h-8 w-8 text-white" />
          <span className="text-xl font-bold">SpendSense</span>
        </div>
        <div>
          <p className="max-w-md text-[34px] font-bold leading-tight tracking-tight">
            Understand every dirham you spend — without giving your data away.
          </p>
          <ul className="mt-8 space-y-3 text-white/75">
            <li>Upload PDF, CSV or Excel statements</li>
            <li>Automatic categories you can correct and teach</li>
            <li>Optional local AI — nothing leaves your server</li>
          </ul>
        </div>
        <p className="flex items-center gap-2 text-sm text-white/60">
          <ShieldCheck className="h-4 w-4" /> Self-hosted. No trackers. No bank logins.
        </p>
      </div>
      <div className="flex items-center justify-center p-6">
        <div className="w-full max-w-sm">
          <div className="mb-8 flex items-center gap-2.5 lg:hidden">
            <Logo className="h-7 w-7 text-sidebar dark:text-white" />
            <span className="text-lg font-bold">SpendSense</span>
          </div>
          <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
          <p className="mt-1.5 text-muted">{subtitle}</p>
          <div className="mt-8">{children}</div>
        </div>
      </div>
    </div>
  )
}

export function LoginPage() {
  const { login, status } = useAuth()
  const navigate = useNavigate()
  const from = (useLocation().state as { from?: string } | null)?.from ?? '/'
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  if (status === 'authenticated') return <Navigate to={from} replace />

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await login(email, password)
      navigate(from, { replace: true })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not reach the server.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell title="Welcome back" subtitle="Sign in to see your spending.">
      <form onSubmit={submit} className="space-y-4">
        <Field label="Email">
          {(id) => <input id={id} className="input" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />}
        </Field>
        <Field label="Password">
          {(id) => (
            <input id={id} className="input" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
          )}
        </Field>
        {error && <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700 dark:bg-red-500/10 dark:text-red-300">{error}</p>}
        <Button type="submit" className="w-full" loading={busy}>
          Sign in
        </Button>
      </form>
      <p className="mt-6 text-center text-sm text-muted">
        New here?{' '}
        <Link to="/register" className="font-medium text-brand-500 hover:underline">
          Create an account
        </Link>
      </p>
    </AuthShell>
  )
}

export function RegisterPage() {
  const { register, status } = useAuth()
  const navigate = useNavigate()
  const [form, setForm] = useState({ full_name: '', email: '', password: '', default_currency: 'AED' })
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  if (status === 'authenticated') return <Navigate to="/" replace />
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value })

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    setErrors({})
    try {
      await register(form)
      navigate('/', { replace: true })
    } catch (err) {
      if (err instanceof ApiError) {
        setErrors(err.fieldErrors())
        if (err.code !== 'validation_error') setError(err.message)
      } else setError('Could not reach the server.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell title="Create your account" subtitle="Your data stays on this server.">
      <form onSubmit={submit} className="space-y-4">
        <Field label="Full name" error={errors.full_name}>
          {(id) => <input id={id} className="input" autoComplete="name" required value={form.full_name} onChange={set('full_name')} />}
        </Field>
        <Field label="Email" error={errors.email}>
          {(id) => <input id={id} className="input" type="email" autoComplete="email" required value={form.email} onChange={set('email')} />}
        </Field>
        <Field label="Password" error={errors.password} hint="At least 10 characters.">
          {(id) => (
            <input id={id} className="input" type="password" autoComplete="new-password" required minLength={10} value={form.password} onChange={set('password')} />
          )}
        </Field>
        <Field label="Default currency" error={errors.default_currency} hint="Used for your dashboard and new cards. You can change it later.">
          {(id) => <CurrencySelect id={id} value={form.default_currency} onChange={(c) => setForm({ ...form, default_currency: c })} />}
        </Field>
        {error && <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700 dark:bg-red-500/10 dark:text-red-300">{error}</p>}
        <Button type="submit" className="w-full" loading={busy}>
          Create account
        </Button>
      </form>
      <p className="mt-6 text-center text-sm text-muted">
        Already have an account?{' '}
        <Link to="/login" className="font-medium text-brand-500 hover:underline">
          Sign in
        </Link>
      </p>
    </AuthShell>
  )
}
