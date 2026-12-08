import { useQuery } from '@tanstack/react-query'
import type { CategoryNode, CreditCard, Currency } from '../types'
import { api } from './api'

export function useCurrencies() {
  return useQuery({
    queryKey: ['currencies'],
    queryFn: () => fetch('/api/v1/currencies').then((r) => r.json() as Promise<Currency[]>),
    staleTime: Infinity,
  })
}

export function useCards() {
  return useQuery({ queryKey: ['cards'], queryFn: () => api<CreditCard[]>('/cards') })
}

export function useCategoryTree() {
  return useQuery({ queryKey: ['categories', 'tree'], queryFn: () => api<CategoryNode[]>('/categories/tree') })
}

/** id → { name, color, parentName } for quick lookups in tables. */
export function useCategoryIndex() {
  const tree = useCategoryTree()
  const index = new Map<string, { name: string; color: string; parent?: string }>()
  for (const p of tree.data ?? []) {
    index.set(p.id, { name: p.name, color: p.color })
    for (const c of p.children) index.set(c.id, { name: c.name, color: c.color, parent: p.name })
  }
  return { tree: tree.data ?? [], index }
}
