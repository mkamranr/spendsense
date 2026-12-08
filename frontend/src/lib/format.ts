export function cn(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(' ')
}

// ISO 4217 minor units (mirrors the backend registry). Browsers round some currencies
// such as PKR to whole units, which would hide real amounts on a statement.
const ZERO_DECIMALS = new Set(['BIF', 'CLP', 'DJF', 'GNF', 'ISK', 'JPY', 'KMF', 'KRW', 'PYG', 'RWF', 'UGX', 'VND', 'VUV', 'XAF', 'XOF', 'XPF'])
const THREE_DECIMALS = new Set(['BHD', 'IQD', 'JOD', 'KWD', 'LYD', 'OMR', 'TND'])
export const minorUnits = (c: string) => (ZERO_DECIMALS.has(c) ? 0 : THREE_DECIMALS.has(c) ? 3 : 2)

/** Formats with the currency's own precision (JPY 0, PKR 2, KWD 3). */
export function formatMoney(amount: string | number, currency: string, opts: { signed?: 'debit' | 'credit' } = {}): string {
  const n = Math.abs(typeof amount === 'string' ? Number(amount) : amount)
  let text: string
  try {
    const digits = minorUnits(currency)
    text = new Intl.NumberFormat(undefined, { style: 'currency', currency, minimumFractionDigits: digits, maximumFractionDigits: digits }).format(n)
  } catch {
    text = `${currency} ${n.toFixed(2)}`
  }
  const negative = typeof amount === 'string' ? amount.trim().startsWith('-') : amount < 0
  if (opts.signed === 'debit') return `\u2212${text}`
  if (opts.signed === 'credit') return `+${text}`
  return negative ? `\u2212${text}` : text
}

export function formatDate(iso: string | null, withYear = true): string {
  if (!iso) return '—'
  const [y, m, d] = iso.split('-').map(Number)
  return new Date(y, m - 1, d).toLocaleDateString(undefined, { day: 'numeric', month: 'short', ...(withYear ? { year: 'numeric' } : {}) })
}

export function formatBytes(n: number): string {
  return n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`
}

export const TYPE_LABELS: Record<string, string> = {
  purchase: 'Purchase', refund: 'Refund', reversal: 'Reversal', payment: 'Card payment', cash_advance: 'Cash advance',
  fee: 'Fee', interest: 'Interest', adjustment: 'Adjustment', unknown: 'Unknown',
}

export function monthLabel(d: Date): string {
  return d.toLocaleDateString(undefined, { month: 'long', year: 'numeric' })
}

export function toIsoDate(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

export function greeting(now = new Date()): string {
  const h = now.getHours()
  return h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening'
}

export function ordinal(n: number): string {
  const s = ['th', 'st', 'nd', 'rd']
  const v = n % 100
  return n + (s[(v - 20) % 10] || s[v] || s[0])
}
