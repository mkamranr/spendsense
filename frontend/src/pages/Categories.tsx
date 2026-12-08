import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronRight, Eye, EyeOff, Merge, Pencil, Plus, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { PageHeader } from '../components/layout/AppLayout'
import { Badge, Button, Field, Modal, PageSpinner } from '../components/ui'
import { api, ApiError } from '../lib/api'
import { cn } from '../lib/format'
import type { Category, CategoryNode } from '../types'
import { RulesPanel } from './Rules'
import { NEUTRAL, PALETTE } from '../lib/theme'

// The validated categorical palette (fixed order) plus a neutral; see lib/theme.ts.
const COLORS = [...PALETTE, NEUTRAL]

type Dialog =
  | { kind: 'edit'; cat: Category | null; parentId?: string | null }
  | { kind: 'merge'; cat: Category }
  | { kind: 'delete'; cat: Category }
  | null

export function CategoriesPage() {
  const [tab, setTab] = useState<'categories' | 'rules'>(() => (window.location.hash === '#rules' ? 'rules' : 'categories'))
  return (
    <>
      <PageHeader title="Categories" subtitle="Organise your categories and the rules that fill them in automatically." />
      <div className="mb-6 flex gap-1 border-b border-line" role="tablist">
        {(['categories', 'rules'] as const).map((t) => (
          <button key={t} role="tab" aria-selected={tab === t} onClick={() => { setTab(t); window.history.replaceState(null, '', t === 'rules' ? '#rules' : '#') }}
            className={cn('-mb-px border-b-2 px-4 py-3 text-sm font-medium', tab === t ? 'border-brand-500 text-brand-500' : 'border-transparent text-muted hover:text-ink')}>
            {t === 'categories' ? 'Categories' : 'Rules'}
          </button>
        ))}
      </div>
      {tab === 'categories' ? <CategoryTree /> : <RulesPanel />}
    </>
  )
}

function CategoryTree() {
  const qc = useQueryClient()
  const tree = useQuery({ queryKey: ['categories', 'tree'], queryFn: () => api<CategoryNode[]>('/categories/tree') })
  const [expanded, setExpanded] = useState<Set<string>>(new Set())
  const [dialog, setDialog] = useState<Dialog>(null)
  const [toast, setToast] = useState<string | null>(null)

  const refresh = () => qc.invalidateQueries({ queryKey: ['categories'] })
  const toggle = useMutation({
    mutationFn: (c: Category) => api(`/categories/${c.id}`, { method: 'PUT', json: { is_active: !c.is_active } }),
    onSuccess: refresh,
    onError: (e) => setToast(e.message),
  })

  const all = (tree.data ?? []).flatMap((n) => [n, ...n.children])
  const flip = (id: string) =>
    setExpanded((s) => {
      const next = new Set(s)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted">Rename, recolour, hide or merge categories. Default categories can't be deleted, but can be hidden.</p>
        <Button onClick={() => setDialog({ kind: 'edit', cat: null })}><Plus className="h-4 w-4" /> New category</Button>
      </div>
      {toast && (
        <div role="alert" className="mb-4 flex items-center justify-between rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700 dark:border-red-500/30 dark:bg-red-500/10 dark:text-red-300">
          {toast}
          <button onClick={() => setToast(null)} className="font-medium">Dismiss</button>
        </div>
      )}
      {tree.isLoading ? (
        <PageSpinner />
      ) : (
        <div className="card divide-y divide-line">
          {tree.data?.map((parent) => {
            const open = expanded.has(parent.id)
            return (
              <div key={parent.id}>
                <Row cat={parent} depth={0} open={open} hasChildren={parent.children.length > 0} onToggleOpen={() => flip(parent.id)}
                  onEdit={() => setDialog({ kind: 'edit', cat: parent })} onToggleActive={() => toggle.mutate(parent)}
                  onMerge={() => setDialog({ kind: 'merge', cat: parent })} onDelete={() => setDialog({ kind: 'delete', cat: parent })}
                  onAddChild={() => setDialog({ kind: 'edit', cat: null, parentId: parent.id })} count={parent.children.length} />
                {open && (
                  <div className="bg-canvas/50">
                    {parent.children.map((child) => (
                      <Row key={child.id} cat={child} depth={1}
                        onEdit={() => setDialog({ kind: 'edit', cat: child })} onToggleActive={() => toggle.mutate(child)}
                        onMerge={() => setDialog({ kind: 'merge', cat: child })} onDelete={() => setDialog({ kind: 'delete', cat: child })} />
                    ))}
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}

      {dialog?.kind === 'edit' && (
        <CategoryForm cat={dialog.cat} defaultParent={dialog.parentId ?? null} parents={tree.data ?? []} onClose={() => setDialog(null)} />
      )}
      {dialog?.kind === 'merge' && <MergeDialog cat={dialog.cat} options={all} onClose={() => setDialog(null)} />}
      {dialog?.kind === 'delete' && <DeleteDialog cat={dialog.cat} onClose={() => setDialog(null)} />}
    </>
  )
}

function Row({ cat, depth, open, hasChildren, count, onToggleOpen, onEdit, onToggleActive, onMerge, onDelete, onAddChild }: {
  cat: Category; depth: 0 | 1; open?: boolean; hasChildren?: boolean; count?: number
  onToggleOpen?: () => void; onEdit: () => void; onToggleActive: () => void; onMerge: () => void; onDelete: () => void; onAddChild?: () => void
}) {
  return (
    <div className={cn('group flex items-center gap-3 px-4 py-3 sm:px-5', depth === 1 && 'pl-12 sm:pl-14', !cat.is_active && 'opacity-55')}>
      {depth === 0 ? (
        <button onClick={onToggleOpen} disabled={!hasChildren} aria-label={open ? 'Collapse' : 'Expand'} aria-expanded={open}
          className="grid h-6 w-6 place-items-center rounded text-muted hover:bg-canvas disabled:invisible">
          <ChevronRight className={cn('h-4 w-4 transition-transform', open && 'rotate-90')} />
        </button>
      ) : null}
      <span className="h-3 w-3 shrink-0 rounded-full" style={{ background: cat.color }} />
      <div className="min-w-0 flex-1">
        <p className={cn('truncate text-[14px]', depth === 0 ? 'font-semibold' : 'font-medium')}>{cat.name}</p>
        {depth === 0 && !!count && <p className="text-xs text-muted">{count} subcategories</p>}
      </div>
      <div className="hidden gap-1.5 sm:flex">
        {cat.is_system ? <Badge>Default</Badge> : <Badge tone="brand">Custom</Badge>}
        {!cat.is_active && <Badge>Hidden</Badge>}
      </div>
      <div className="flex items-center justify-end gap-0.5 sm:w-[140px] sm:opacity-0 sm:transition-opacity sm:group-focus-within:opacity-100 sm:group-hover:opacity-100">
        {onAddChild && <IconBtn label="Add subcategory" onClick={onAddChild}><Plus className="h-4 w-4" /></IconBtn>}
        <IconBtn label="Edit" onClick={onEdit}><Pencil className="h-4 w-4" /></IconBtn>
        {cat.system_key !== 'other' && (
          <>
            <IconBtn label={cat.is_active ? 'Hide' : 'Show'} onClick={onToggleActive}>
              {cat.is_active ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </IconBtn>
            <IconBtn label="Merge into…" onClick={onMerge}><Merge className="h-4 w-4" /></IconBtn>
          </>
        )}
        {!cat.is_system && <IconBtn label="Delete" onClick={onDelete}><Trash2 className="h-4 w-4" /></IconBtn>}
      </div>
    </div>
  )
}

function IconBtn({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button onClick={onClick} title={label} aria-label={label} className="grid h-8 w-8 place-items-center rounded-lg text-muted hover:bg-canvas hover:text-ink">
      {children}
    </button>
  )
}

function CategoryForm({ cat, defaultParent, parents, onClose }: {
  cat: Category | null; defaultParent: string | null; parents: CategoryNode[]; onClose: () => void
}) {
  const qc = useQueryClient()
  const isParentWithChildren = !!cat && parents.some((p) => p.id === cat.id && p.children.length > 0)
  const [name, setName] = useState(cat?.name ?? '')
  const [parentId, setParentId] = useState<string | null>(cat ? cat.parent_id : defaultParent)
  const [color, setColor] = useState(cat?.color ?? parents.find((p) => p.id === defaultParent)?.color ?? COLORS[6])
  const [errors, setErrors] = useState<Record<string, string>>({})

  const save = useMutation({
    mutationFn: () => {
      const json = { name: name.trim(), parent_id: parentId, color }
      return cat ? api(`/categories/${cat.id}`, { method: 'PUT', json }) : api('/categories', { method: 'POST', json })
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['categories'] })
      onClose()
    },
    onError: (e) => e instanceof ApiError && setErrors(e.code === 'validation_error' ? e.fieldErrors() : { name: e.message }),
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    setErrors({})
    save.mutate()
  }

  return (
    <Modal open title={cat ? 'Edit category' : 'New category'} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="cat-form" loading={save.isPending}>Save</Button></>}>
      <form id="cat-form" onSubmit={submit} className="space-y-4">
        <Field label="Name" error={errors.name}>
          {(id) => <input id={id} className="input" required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} autoFocus />}
        </Field>
        <Field label="Parent" error={errors.parent_id} hint={isParentWithChildren ? 'Has subcategories, so it stays top-level.' : 'Leave empty for a top-level group.'}>
          {(id) => (
            <select id={id} className="input" disabled={isParentWithChildren} value={parentId ?? ''} onChange={(e) => setParentId(e.target.value || null)}>
              <option value="">— Top level —</option>
              {parents.filter((p) => p.id !== cat?.id).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          )}
        </Field>
        <div>
          <span className="label">Colour</span>
          <div className="flex flex-wrap gap-2">
            {COLORS.map((c) => (
              <button type="button" key={c} onClick={() => setColor(c)} aria-label={`Colour ${c}`} aria-pressed={color === c}
                className="h-7 w-7 rounded-full ring-offset-2 ring-offset-surface aria-pressed:ring-2 aria-pressed:ring-brand-500" style={{ background: c }} />
            ))}
          </div>
        </div>
      </form>
    </Modal>
  )
}

function MergeDialog({ cat, options, onClose }: { cat: Category; options: Category[]; onClose: () => void }) {
  const qc = useQueryClient()
  const choices = options.filter((o) => o.id !== cat.id && o.parent_id !== cat.id)
  const [target, setTarget] = useState(choices[0]?.id ?? '')
  const merge = useMutation({
    mutationFn: () => api(`/categories/${cat.id}/merge`, { method: 'POST', json: { target_id: target } }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['categories'] })
      onClose()
    },
  })
  return (
    <Modal open title={`Merge “${cat.name}”`} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={merge.isPending} disabled={!target} onClick={() => merge.mutate()}>Merge</Button></>}>
      <p className="mb-4 text-sm text-muted">
        Everything in <span className="font-medium text-ink">{cat.name}</span> moves to the category you pick, and {cat.name} is removed. Subcategories move with it.
      </p>
      <Field label="Merge into" error={merge.error?.message}>
        {(id) => (
          <select id={id} className="input" value={target} onChange={(e) => setTarget(e.target.value)}>
            {choices.map((c) => <option key={c.id} value={c.id}>{c.parent_id ? '   ' : ''}{c.name}</option>)}
          </select>
        )}
      </Field>
    </Modal>
  )
}

function DeleteDialog({ cat, onClose }: { cat: Category; onClose: () => void }) {
  const qc = useQueryClient()
  const del = useMutation({
    mutationFn: () => api(`/categories/${cat.id}`, { method: 'DELETE' }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['categories'] })
      onClose()
    },
  })
  return (
    <Modal open title="Delete category?" onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button variant="danger" loading={del.isPending} onClick={() => del.mutate()}>Delete</Button></>}>
      <p className="text-sm text-muted">
        <span className="font-medium text-ink">{cat.name}</span> will be deleted. Any subcategories become top-level. To keep its history together with another category, use Merge instead.
      </p>
      {del.error && <p className="mt-3 text-sm text-red-600">{del.error.message}</p>}
    </Modal>
  )
}
