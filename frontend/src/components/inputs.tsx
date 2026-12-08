import type { SelectHTMLAttributes } from 'react'
import { cn } from '../lib/format'
import { useCategoryTree, useCurrencies } from '../lib/queries'

type SelectProps = Omit<SelectHTMLAttributes<HTMLSelectElement>, 'onChange' | 'value'>

/** Every ISO 4217 currency, with the common ones (AED, USD, PKR, …) listed first. */
export function CurrencySelect({
  value,
  onChange,
  allowAuto,
  autoLabel = 'Detect automatically',
  className,
  ...rest
}: SelectProps & { value: string; onChange: (code: string) => void; allowAuto?: boolean; autoLabel?: string }) {
  const { data } = useCurrencies()
  const common = (data ?? []).filter((c) => c.common)
  const others = (data ?? []).filter((c) => !c.common)
  return (
    <select {...rest} className={cn('input', className)} value={value} onChange={(e) => onChange(e.target.value)}>
      {allowAuto && <option value="">{autoLabel}</option>}
      {!data && value && <option value={value}>{value}</option>}
      {common.length > 0 && (
        <optgroup label="Common">
          {common.map((c) => (
            <option key={c.code} value={c.code}>{`${c.code} — ${c.name}`}</option>
          ))}
        </optgroup>
      )}
      {others.length > 0 && (
        <optgroup label="All currencies">
          {others.map((c) => (
            <option key={c.code} value={c.code}>{`${c.code} — ${c.name}`}</option>
          ))}
        </optgroup>
      )}
    </select>
  )
}

/** Two-level category picker (group → subcategory). Hidden categories are left out unless selected. */
export function CategorySelect({
  value,
  onChange,
  className,
  placeholder = 'Uncategorized',
  ...rest
}: SelectProps & { value: string | null; onChange: (id: string | null) => void; placeholder?: string }) {
  const { data } = useCategoryTree()
  return (
    <select {...rest} className={cn('input', className)} value={value ?? ''} onChange={(e) => onChange(e.target.value || null)}>
      <option value="">{placeholder}</option>
      {(data ?? []).map((p) =>
        p.children.length ? (
          <optgroup key={p.id} label={p.name}>
            {[p, ...p.children]
              .filter((c) => c.is_active || c.id === value)
              .map((c) => (
                <option key={c.id} value={c.id}>
                  {c.id === p.id ? `${p.name} (general)` : c.name}
                </option>
              ))}
          </optgroup>
        ) : (
          (p.is_active || p.id === value) && (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          )
        ),
      )}
    </select>
  )
}
