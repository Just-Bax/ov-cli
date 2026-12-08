import {
  Check as CheckIcon,
  FolderSimple as GroupIcon,
  MagnifyingGlass as MagnifyingGlassIcon,
  Plus as PlusIcon,
  FolderSimpleDashed as UngroupIcon,
} from '@phosphor-icons/react'
import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import type { Instance, InstanceGroup } from '@shared/types.ts'
import { Button } from '@/components/common/ui'
import { api } from '@/lib/api'
import { cn } from '@/lib/cn'
import { useActiveIntoView, useEnterTransition } from '@/lib/hooks'
import { useLayer } from '@/lib/layers'

const GROUP_NAME_CHARS = 40

type Item =
  | { kind: 'group'; group: InstanceGroup; count: number }
  | { kind: 'create'; name: string }
  | { kind: 'none' }

function groupsOf(instances: Instance[]): { group: InstanceGroup; count: number }[] {
  const found = new Map<string, { group: InstanceGroup; count: number }>()
  for (const i of instances) {
    if (!i.group) continue
    const entry = found.get(i.group.id) ?? { group: i.group, count: 0 }
    entry.count += 1
    found.set(i.group.id, entry)
  }
  return [...found.values()].sort((a, b) => a.group.name.localeCompare(b.group.name))
}

function itemsFor(instance: Instance, instances: Instance[], query: string): Item[] {
  const name = query.trim().replace(/\s+/g, ' ')
  const needle = name.toLowerCase()
  const groups = groupsOf(instances).filter((g) => g.group.name.toLowerCase().includes(needle))
  const exact = groups.some((g) => g.group.name.toLowerCase() === needle)
  const matches: Item[] = groups
    .sort(
      (a, b) =>
        Number(b.group.name.toLowerCase().startsWith(needle)) -
        Number(a.group.name.toLowerCase().startsWith(needle)),
    )
    .map((g) => ({ kind: 'group', ...g }))

  return [
    ...matches,
    ...(name && !exact ? [{ kind: 'create', name } as const] : []),
    ...(!name && instance.group ? [{ kind: 'none' } as const] : []),
  ]
}

function actionLabel(item: Item | undefined): string {
  if (!item) return 'Move'
  if (item.kind === 'create') return 'Create and move'
  if (item.kind === 'none') return 'Remove from group'
  return 'Move'
}

function isCurrent(item: Item | undefined, instance: Instance): boolean {
  return item?.kind === 'group' && item.group.id === instance.group?.id
}

export function MoveToGroup({
  instance,
  instances,
  onClose,
  onChanged,
}: {
  instance: Instance | undefined
  instances: Instance[]
  onClose: () => void
  onChanged: (list: Instance[]) => void
}) {
  const shown = useEnterTransition(instance)
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()
  const list = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLInputElement>(null)

  const close = () => {
    if (busy) return
    setQuery('')
    setActive(0)
    setError(undefined)
    onClose()
  }

  useLayer(close, Boolean(instance))
  useActiveIntoView(list, active)

  useEffect(() => {
    if (!instance) return

    const current = itemsFor(instance, instances, '').findIndex((item) => isCurrent(item, instance))
    setActive(Math.max(0, current))
    const frame = requestAnimationFrame(() => input.current?.focus())
    return () => cancelAnimationFrame(frame)
  }, [instance])

  if (!instance) return null

  const items = itemsFor(instance, instances, query)
  const picked = items[Math.min(active, items.length - 1)]
  const tooLong = picked?.kind === 'create' && picked.name.length > GROUP_NAME_CHARS
  const blocked = !picked || isCurrent(picked, instance) || tooLong
  const name = instance.tenant ? `${instance.host} (${instance.tenant})` : instance.host

  const commit = async (item: Item | undefined) => {
    if (!item || isCurrent(item, instance) || busy) return

    const group =
      item.kind === 'group' ? item.group.name : item.kind === 'create' ? item.name : null
    const environment = group ? (instance.environment ?? 'production') : null
    setBusy(true)
    setError(undefined)
    try {
      onChanged(
        await api.groupInstance(
          instance.alias,
          group,
          environment,
          environment ? instance.environmentNumber : null,
        ),
      )
      setBusy(false)
      close()
    } catch (e) {
      setBusy(false)
      setError((e as Error).message)
    }
  }

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setActive((i) => Math.min(items.length - 1, i + 1))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActive((i) => Math.max(0, i - 1))
    } else if (e.key === 'Enter' && !blocked) {
      e.preventDefault()
      void commit(picked)
    }
  }

  return createPortal(
    <div
      className={cn(
        'fixed inset-0 z-[100] flex items-center justify-center bg-[#263238]/30 p-4 transition-opacity duration-(--duration-medium)',
        shown ? 'opacity-100' : 'opacity-0',
      )}
      onMouseDown={(e) => e.target === e.currentTarget && close()}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={`Move ${name} to a group`}
        className={cn(
          'modal-enter w-full max-w-[440px] rounded-2xl bg-white shadow-[0_20px_60px_rgba(38,50,56,0.25)]',
          shown ? 'translate-y-0 scale-100 opacity-100' : 'translate-y-3 scale-[0.98] opacity-0',
        )}
      >
        <div className="px-5 pt-5">
          <div className="text-fg truncate text-[15px] font-semibold">Move {name}</div>
          <div className="text-muted mt-0.5 text-[12.5px]">
            {instance.group ? `In ${instance.group.name} now.` : 'Not in a group now.'} Pick a
            group, or type a name to create one.
          </div>
          <label className="border-line-strong focus-within:border-brand mt-3.5 flex h-9 items-center gap-2 rounded-full border bg-white px-3.5">
            <MagnifyingGlassIcon className="text-faint size-3.5 shrink-0" />
            <input
              ref={input}
              value={query}
              onChange={(e) => {
                setQuery(e.target.value)
                setActive(0)
              }}
              onKeyDown={onKeyDown}
              placeholder="Find or create a group"
              className="placeholder:text-faint w-full bg-transparent text-[13px] outline-none"
            />
          </label>
        </div>
        <div
          ref={list}
          role="listbox"
          className="max-h-[248px] scrollbar-thin overflow-y-auto px-3 py-2"
        >
          {items.map((item, index) => {
            const on = index === active
            const current = isCurrent(item, instance)

            return (
              <button
                key={item.kind === 'group' ? item.group.id : item.kind}
                type="button"
                role="option"
                aria-selected={on}
                data-index={index}
                onMouseEnter={() => setActive(index)}
                onClick={() => void commit(item)}
                className={cn(
                  'flex h-9 w-full items-center gap-2.5 rounded-xl px-2.5 text-left text-[13px]',
                  on ? 'bg-brand-soft text-brand-strong' : 'text-fg',
                  current && 'cursor-default',
                )}
              >
                {item.kind === 'group' ? (
                  <>
                    <GroupIcon className={cn('size-4 shrink-0', on ? '' : 'text-muted')} />
                    <span className="min-w-0 flex-1 truncate">{item.group.name}</span>
                    <span className="text-faint shrink-0 text-[11.5px] tabular-nums">
                      {item.count === 1 ? '1 instance' : `${item.count} instances`}
                    </span>
                    <CheckIcon
                      className={cn('text-brand size-3.5 shrink-0', !current && 'invisible')}
                    />
                  </>
                ) : item.kind === 'create' ? (
                  <>
                    <PlusIcon className="size-4 shrink-0" />
                    <span className="min-w-0 flex-1 truncate">
                      Create <span className="font-semibold">{item.name}</span>
                    </span>
                    <span className="text-faint shrink-0 text-[11.5px]">new group</span>
                  </>
                ) : (
                  <>
                    <UngroupIcon className={cn('size-4 shrink-0', on ? '' : 'text-muted')} />
                    <span className="min-w-0 flex-1 truncate">No group</span>
                  </>
                )}
              </button>
            )
          })}
          {!items.length ? (
            <div className="text-faint px-2.5 py-2 text-[12.5px]">No groups yet. Type a name.</div>
          ) : null}
        </div>
        {error || tooLong ? (
          <div className="text-danger px-5 pb-1 text-[12px]">
            {tooLong ? `A group name has at most ${GROUP_NAME_CHARS} characters.` : error}
          </div>
        ) : null}
        <div className="border-line flex justify-end gap-2 border-t px-5 py-3.5">
          <Button variant="ghost" size="lg" disabled={busy} onClick={close}>
            Cancel
          </Button>
          <Button
            variant="primary"
            size="lg"
            busy={busy}
            disabled={blocked || busy}
            onClick={() => void commit(picked)}
          >
            {actionLabel(picked)}
          </Button>
        </div>
      </div>
    </div>,
    document.body,
  )
}
