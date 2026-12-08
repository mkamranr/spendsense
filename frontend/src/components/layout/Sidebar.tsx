import {
  ArrowLeftRight,
  ChartNoAxesColumn,
  CircleHelp,
  CreditCard,
  FileText,
  House,
  MessageCircleQuestion,
  Moon,
  Repeat,
  Settings,
  Sun,
  Tags,
  Store,
  Upload,
  X,
} from 'lucide-react'
import { NavLink } from 'react-router-dom'
import { cn } from '../../lib/format'
import { useTheme } from '../../lib/theme'
import { Logo } from '../ui'

export const NAV = [
  { to: '/', label: 'Dashboard', icon: House, end: true },
  { to: '/upload', label: 'Upload Statement', icon: Upload },
  { to: '/transactions', label: 'Transactions', icon: ArrowLeftRight },
  { to: '/cards', label: 'Credit Cards', icon: CreditCard },
  { to: '/categories', label: 'Categories', icon: Tags },
  { to: '/merchants', label: 'Merchants', icon: Store },
  { to: '/subscriptions', label: 'Subscriptions', icon: Repeat },
  { to: '/analytics', label: 'Analytics', icon: ChartNoAxesColumn },
  { to: '/reports', label: 'Reports', icon: FileText },
  { to: '/assistant', label: 'Ask', icon: MessageCircleQuestion },
  { to: '/settings', label: 'Settings', icon: Settings },
  { to: '/help', label: 'Help', icon: CircleHelp },
]

export function Sidebar({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { theme, setTheme } = useTheme()
  return (
    <>
      <div
        className={cn('fixed inset-0 z-30 bg-black/40 lg:hidden', open ? 'block' : 'hidden')}
        onClick={onClose}
        aria-hidden
      />
      <aside
        className={cn(
          'fixed inset-y-0 left-0 z-40 flex w-[244px] flex-col bg-gradient-to-b from-sidebar to-sidebar-deep text-white transition-transform lg:translate-x-0',
          open ? 'translate-x-0' : '-translate-x-full',
        )}
      >
        <div className="flex items-center justify-between px-6 pb-6 pt-6">
          <div className="flex items-center gap-2.5">
            <Logo className="h-7 w-7 text-white" />
            <span className="text-[19px] font-bold tracking-tight">SpendSense</span>
          </div>
          <button className="rounded p-1 text-white/70 lg:hidden" onClick={onClose} aria-label="Close menu">
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="flex-1 space-y-0.5 overflow-y-auto px-3" aria-label="Main">
          {NAV.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              onClick={onClose}
              className={({ isActive }) =>
                cn(
                  'flex items-center gap-3 rounded-[10px] px-3 py-2 text-[13.5px] font-medium transition-colors',
                  isActive ? 'bg-brand-500 text-white shadow-[0_4px_12px_-2px_rgba(91,79,224,0.6)]' : 'text-white/75 hover:bg-sidebar-hover hover:text-white',
                )
              }
            >
              <Icon className="h-[18px] w-[18px]" strokeWidth={2} />
              <span className="flex-1 whitespace-nowrap">{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="px-6 pb-6">
          <div className="inline-flex gap-1 rounded-full bg-white/5 p-1" role="group" aria-label="Theme">
            {(['light', 'dark'] as const).map((t) => {
              const Icon = t === 'light' ? Sun : Moon
              return (
                <button
                  key={t}
                  onClick={() => setTheme(t)}
                  aria-pressed={theme === t}
                  aria-label={`${t} theme`}
                  className={cn('grid h-8 w-8 place-items-center rounded-full transition-colors', theme === t ? 'bg-white/15 text-white' : 'text-white/50 hover:text-white')}
                >
                  <Icon className="h-4 w-4" />
                </button>
              )
            })}
          </div>
        </div>
      </aside>
    </>
  )
}
