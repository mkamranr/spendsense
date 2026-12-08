import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bell, CheckCheck, CircleAlert, Info } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../lib/api'
import { cn } from '../lib/format'
import { STATUS } from '../lib/theme'

interface Note {
  id: string
  kind: string
  severity: 'info' | 'warning'
  title: string
  body: string
  link: string | null
  read: boolean
  created_at: string
}

function ago(iso: string): string {
  const s = (Date.now() - new Date(iso).getTime()) / 1000
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.floor(s / 60)} min ago`
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`
  return new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
}

/** In-app notifications (spec §12): no email or push service needed. */
export function NotificationBell() {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  const data = useQuery({ queryKey: ['notifications'], queryFn: () => api<{ unread: number; items: Note[] }>('/notifications'), refetchInterval: 60_000 })
  const readOne = useMutation({ mutationFn: (id: string) => api(`/notifications/${id}/read`, { method: 'POST' }), onSuccess: () => qc.invalidateQueries({ queryKey: ['notifications'] }) })
  const readAll = useMutation({ mutationFn: () => api('/notifications/read-all', { method: 'POST' }), onSuccess: () => qc.invalidateQueries({ queryKey: ['notifications'] }) })
  useEffect(() => {
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false)
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [])
  const unread = data.data?.unread ?? 0
  const items = data.data?.items ?? []
  return (
    <div className="relative" ref={ref}>
      <button onClick={() => setOpen((o) => !o)} aria-label={`Notifications${unread ? `, ${unread} unread` : ''}`} aria-expanded={open}
        className="relative grid h-9 w-9 place-items-center rounded-full border border-line bg-surface text-muted hover:text-ink">
        <Bell className="h-[18px] w-[18px]" />
        {unread > 0 && (
          <span className="absolute -right-1 -top-1 grid h-[18px] min-w-[18px] place-items-center rounded-full bg-brand-500 px-1 text-[10px] font-bold text-white">
            {unread > 9 ? '9+' : unread}
          </span>
        )}
      </button>
      {open && (
        <div className="card absolute right-0 z-40 mt-2 w-[360px] max-w-[calc(100vw-2rem)] overflow-hidden">
          <div className="flex items-center justify-between border-b border-line px-4 py-3">
            <p className="font-semibold">Notifications</p>
            {unread > 0 && (
              <button onClick={() => readAll.mutate()} className="inline-flex items-center gap-1 text-xs font-medium text-brand-500 hover:underline">
                <CheckCheck className="h-3.5 w-3.5" /> Mark all read
              </button>
            )}
          </div>
          <ul className="max-h-[420px] divide-y divide-line overflow-y-auto">
            {items.length === 0 && <li className="px-4 py-8 text-center text-sm text-muted">Nothing yet. Alerts about your spending appear here.</li>}
            {items.map((n) => (
              <li key={n.id}>
                <button className={cn('flex w-full gap-3 px-4 py-3 text-left hover:bg-canvas', !n.read && 'bg-brand-50/40 dark:bg-brand-500/5')}
                  onClick={() => { if (!n.read) readOne.mutate(n.id); setOpen(false); if (n.link) navigate(n.link) }}>
                  {n.severity === 'warning'
                    ? <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" style={{ color: STATUS.serious }} aria-label="Alert" />
                    : <Info className="mt-0.5 h-4 w-4 shrink-0 text-brand-500" aria-label="Info" />}
                  <span className="min-w-0 flex-1">
                    <span className={cn('block text-sm', !n.read && 'font-semibold')}>{n.title}</span>
                    {n.body && <span className="mt-0.5 block text-[13px] text-muted">{n.body}</span>}
                    <span className="mt-1 block text-[11px] text-muted">{ago(n.created_at)}</span>
                  </span>
                  {!n.read && <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-brand-500" aria-label="Unread" />}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
