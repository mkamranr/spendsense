import { useQueryClient } from '@tanstack/react-query'
import { Eye, EyeOff, LockKeyhole, ShieldCheck } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { api, ApiError } from '../lib/api'
import type { Statement } from '../types'
import { Button, Modal } from './ui'

/**
 * Asks for a protected statement's password. The password lives only in this
 * component's state: it isn't cached, stored or put in the URL, and it's cleared as
 * soon as it has been used. The server uses it once and never saves it either.
 */
export function UnlockForm({ statement, others = [], onUnlocked, onLater, autoFocus }: {
  statement: Statement
  others?: Statement[] // other locked statements the same password may open
  onUnlocked: (ids: string[]) => void
  onLater?: () => void
  autoFocus?: boolean
}) {
  const qc = useQueryClient()
  const [password, setPassword] = useState('')
  const [show, setShow] = useState(false)
  const [applyToOthers, setApplyToOthers] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const input = useRef<HTMLInputElement>(null)

  useEffect(() => {
    setPassword('')
    setError(null)
    if (autoFocus) input.current?.focus()
  }, [statement.id, autoFocus])
  useEffect(() => () => setPassword(''), [])

  const unlockOne = (id: string, pw: string) => api<Statement>(`/statements/${id}/unlock`, { method: 'POST', json: { password: pw } })

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!password || busy) return
    setBusy(true)
    setError(null)
    const pw = password
    try {
      await unlockOne(statement.id, pw)
      const opened = [statement.id]
      if (applyToOthers) {
        for (const o of others) {
          try {
            await unlockOne(o.id, pw)
            opened.push(o.id)
          } catch {
            /* a different password: it stays locked and is asked for next */
          }
        }
      }
      setPassword('')
      qc.invalidateQueries({ queryKey: ['statements'] })
      qc.invalidateQueries({ queryKey: ['statement'] })
      onUnlocked(opened)
    } catch (err) {
      setError((err as ApiError).message)
      input.current?.select()
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} autoComplete="off">
      <div className="flex items-start gap-3">
        <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-amber-50 text-amber-600 dark:bg-amber-500/10 dark:text-amber-300">
          <LockKeyhole className="h-5 w-5" />
        </span>
        <div className="min-w-0 text-sm">
          <p className="font-medium">
            <span className="break-all">{statement.original_filename}</span> is password-protected
          </p>
          <p className="mt-0.5 text-muted">
            Enter the password your bank gave you for this statement. Banks often use part of your date of birth, name or card number, as explained in the email the statement came with.
          </p>
        </div>
      </div>

      <label htmlFor="statement-password" className="label mt-4">Statement password</label>
      <div className="relative">
        <input
          ref={input}
          id="statement-password"
          name="statement-unlock-code"
          type={show ? 'text' : 'password'}
          className="input pr-10"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete="off"
          autoCapitalize="off"
          autoCorrect="off"
          spellCheck={false}
          maxLength={128}
          aria-invalid={!!error}
          aria-describedby="statement-password-help"
          data-lpignore="true"
          data-1p-ignore="true"
        />
        <button type="button" onClick={() => setShow((s) => !s)} className="absolute inset-y-0 right-0 grid w-10 place-items-center text-muted hover:text-ink"
          aria-label={show ? 'Hide password' : 'Show password'}>
          {show ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
        </button>
      </div>
      {error && <p role="alert" className="mt-1.5 text-xs text-red-600">{error}</p>}

      {others.length > 0 && (
        <label className="mt-3 flex items-center gap-2 text-sm">
          <input type="checkbox" checked={applyToOthers} onChange={(e) => setApplyToOthers(e.target.checked)} className="h-4 w-4 rounded border-line accent-brand-500" />
          Also try it on the other {others.length === 1 ? 'locked statement' : `${others.length} locked statements`}
        </label>
      )}

      <p id="statement-password-help" className="mt-4 flex items-start gap-2 rounded-xl bg-canvas px-3 py-2.5 text-xs text-muted">
        <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-brand-500" />
        The password is used once to unlock the file on this server and is never saved. SpendSense keeps an unlocked copy so you won't be asked again.
      </p>

      <div className="mt-5 flex justify-end gap-2">
        {onLater && <Button type="button" variant="ghost" onClick={onLater}>Later</Button>}
        <Button type="submit" loading={busy} disabled={!password}>Unlock statement</Button>
      </div>
    </form>
  )
}

/** Shown right after upload: one locked statement at a time. */
export function UnlockDialog({ queue, onUnlocked, onClose }: { queue: Statement[]; onUnlocked: (ids: string[]) => void; onClose: () => void }) {
  const [current, ...rest] = queue
  if (!current) return null
  return (
    <Modal open title={queue.length > 1 ? `Password needed (${queue.length} statements)` : 'Password needed'} onClose={onClose}>
      <UnlockForm statement={current} others={rest} onUnlocked={onUnlocked} onLater={onClose} autoFocus />
    </Modal>
  )
}
