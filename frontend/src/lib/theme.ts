import { useEffect, useState, useSyncExternalStore } from 'react'

type Theme = 'light' | 'dark'
const KEY = 'spendsense.theme'

function initial(): Theme {
  try {
    const saved = localStorage.getItem(KEY)
    if (saved === 'light' || saved === 'dark') return saved
  } catch {
    /* storage unavailable */
  }
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

export function useTheme() {
  const [theme, setTheme] = useState<Theme>(initial)
  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark')
    try {
      localStorage.setItem(KEY, theme)
    } catch {
      /* ignore */
    }
  }, [theme])
  return { theme, setTheme }
}

/** Re-renders when the `dark` class on <html> changes, so charts can re-step their colours. */
export function useIsDark(): boolean {
  return useSyncExternalStore(
    (cb) => {
      const obs = new MutationObserver(cb)
      obs.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] })
      return () => obs.disconnect()
    },
    () => document.documentElement.classList.contains('dark'),
  )
}

// The validated categorical palette (dataviz validator: light on #ffffff, dark on the app's
// dark surface). Dark mode uses the same hues re-stepped, not an automatic flip.
const DARK_STEP: Record<string, string> = {
  '#257de0': '#338ced', '#f47230': '#e76624', '#00b894': '#00a888', '#f2a600': '#d28e05',
  '#ee7fac': '#e24d8b', '#008a17': '#0aac23', '#6a4ce2': '#9887ef', '#ec4647': '#eb6263',
}
export const PALETTE = Object.keys(DARK_STEP)
export const NEUTRAL = '#9a9cab'
export const STATUS = { good: '#0aac23', warning: '#fbb315', serious: '#f18a59', critical: '#dc3c3d' }

export function seriesColor(hex: string, dark: boolean): string {
  return dark ? DARK_STEP[hex.toLowerCase()] ?? hex : hex
}

export function useSeriesColor() {
  const dark = useIsDark()
  return (hex: string) => seriesColor(hex, dark)
}
